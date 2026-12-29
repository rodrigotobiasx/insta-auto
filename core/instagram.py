"""Publicação de carrossel pela API oficial (Instagram API with Instagram Login)
e guarda/renovação do token de acesso."""
import os
import time

from cryptography.fernet import Fernet

from .comum import RAIZ, http, log, segredo

VERSAO = os.environ.get("IG_API_VERSAO", "v25.0")
BASE = f"https://graph.instagram.com/{VERSAO}"


# ---------- token ----------

def _arquivo_token(conta_id):
    return os.path.join(RAIZ, "tokens", f"{conta_id}.enc")


def token(conta_id):
    """Usa o token renovado (criptografado no repositório); se não houver, o segredo inicial."""
    arq = _arquivo_token(conta_id)
    chave = segredo("TOKEN_KEY", obrigatorio=False)
    if chave and os.path.exists(arq):
        with open(arq, "rb") as fh:
            return Fernet(chave.encode()).decrypt(fh.read()).decode()
    return segredo(f"IG_TOKEN_{conta_id.upper()}")


def renovar_token(conta_id):
    atual = token(conta_id)
    r = http("GET", "https://graph.instagram.com/refresh_access_token",
             params={"grant_type": "ig_refresh_token", "access_token": atual})
    if r.status_code != 200:
        raise RuntimeError(f"Renovação do token falhou: {r.text[:400]}")
    novo = r.json()["access_token"]
    chave = segredo("TOKEN_KEY")
    os.makedirs(os.path.dirname(_arquivo_token(conta_id)), exist_ok=True)
    with open(_arquivo_token(conta_id), "wb") as fh:
        fh.write(Fernet(chave.encode()).encrypt(novo.encode()))
    log("token renovado para", conta_id, "- expira em", r.json().get("expires_in"), "s")


# ---------- publicação ----------

def _post(caminho, tok, dados):
    r = http("POST", f"{BASE}/{caminho}", data={**dados, "access_token": tok})
    if r.status_code != 200:
        raise RuntimeError(f"Instagram {caminho} {r.status_code}: {r.text[:500]}")
    return r.json()


def _esperar(container, tok, limite=300):
    fim = time.time() + limite
    while time.time() < fim:
        r = http("GET", f"{BASE}/{container}", params={"fields": "status_code", "access_token": tok})
        st = r.json().get("status_code")
        if st == "FINISHED":
            return
        if st in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Container {container} com status {st}: {r.text[:300]}")
        time.sleep(5)
    raise RuntimeError(f"Container {container} não ficou pronto a tempo.")


def usuario(tok):
    r = http("GET", f"{BASE}/me", params={"fields": "user_id,username", "access_token": tok})
    if r.status_code != 200:
        raise RuntimeError(f"Token inválido: {r.text[:300]}")
    return r.json()


def publicar_carrossel(conta_id, urls, legenda, rotulo_ia=True):
    tok = token(conta_id)
    ig_id = usuario(tok)["user_id"]
    filhos = []
    for u in urls:
        c = _post(f"{ig_id}/media", tok, {"image_url": u, "is_carousel_item": "true"})
        filhos.append(c["id"])
    for c in filhos:
        _esperar(c, tok)
    dados = {"media_type": "CAROUSEL", "children": ",".join(filhos), "caption": legenda}
    if rotulo_ia:
        dados["is_ai_generated"] = "true"
    try:
        carrossel = _post(f"{ig_id}/media", tok, dados)
    except RuntimeError as e:
        if rotulo_ia and "is_ai_generated" in str(e):
            log("API recusou o rótulo de IA; publicando sem ele")
            dados.pop("is_ai_generated")
            carrossel = _post(f"{ig_id}/media", tok, dados)
        else:
            raise
    _esperar(carrossel["id"], tok)
    pub = _post(f"{ig_id}/media_publish", tok, {"creation_id": carrossel["id"]})
    r = http("GET", f"{BASE}/{pub['id']}", params={"fields": "permalink", "access_token": tok})
    link = r.json().get("permalink", "") if r.status_code == 200 else ""
    log("publicado:", pub["id"], link)
    return pub["id"], link
