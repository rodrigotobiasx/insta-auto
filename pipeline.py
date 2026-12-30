#!/usr/bin/env python3
"""Piloto automático de Instagram.

  python pipeline.py preparar   -> cria o próximo post de cada conta ativa e manda a prévia
  python pipeline.py publicar   -> publica os posts preparados (respeitando o Telegram)
  python pipeline.py renovar    -> renova os tokens do Instagram
  python pipeline.py testar     -> roda tudo localmente sem APIs (MODO_TESTE=1)
"""
import json
import os
import shutil
import subprocess
import sys
import time
import unicodedata
from datetime import datetime, timedelta, timezone

from core import gerar_post, imagem, instagram, montar, telegram
from core.comum import (RAIZ, carregar_conta, contas_ativas, gravar_json, http, ler_json, log,
                        teste)

BRT = timezone(timedelta(hours=-3))
HORARIO = os.environ.get("HORARIO_PUBLICACAO", "19:30")
EXTERNAS = ("bitbrowser", "buffer")  # a nuvem só prepara; quem publica é o PC ou o Buffer


# ---------- utilidades ----------

def hist_arq(conta_id):
    return os.path.join(RAIZ, "historico", f"{conta_id}.json")


def fila_dir(conta_id, post_id=""):
    return os.path.join(RAIZ, "fila", conta_id, post_id)


def git(*args, checar=True):
    return subprocess.run(["git", *args], cwd=RAIZ, check=checar, capture_output=True, text=True)


def salvar_no_repo(msg):
    if teste() or not os.environ.get("GITHUB_ACTIONS"):
        return
    git("config", "user.name", "insta-auto")
    git("config", "user.email", "insta-auto@users.noreply.github.com")
    git("add", "-A")
    if git("diff", "--cached", "--quiet", checar=False).returncode == 0:
        return
    git("commit", "-m", msg)
    for _ in range(3):
        if git("push", checar=False).returncode == 0:
            return
        git("pull", "--rebase", checar=False)
    raise RuntimeError("Não consegui salvar no repositório (git push).")


def url_publica(caminho):
    rel = os.path.relpath(caminho, RAIZ).replace(os.sep, "/")
    repo = os.environ.get("GITHUB_REPOSITORY", "usuario/repo")
    ramo = os.environ.get("GITHUB_REF_NAME", "main")
    return f"https://raw.githubusercontent.com/{repo}/{ramo}/{rel}"


def esperar_urls(urls, limite=240):
    fim = time.time() + limite
    pendentes = list(urls)
    while pendentes and time.time() < fim:
        pendentes = [u for u in pendentes if http("HEAD", u).status_code != 200]
        if pendentes:
            time.sleep(10)
    if pendentes:
        raise RuntimeError(f"Imagens ainda não estão públicas: {pendentes[:2]}")


def escolher_angulo(conta, historico):
    angulos = conta["angulos"]
    recentes = [h["angulo"] for h in historico[-3:]]
    ultimo = historico[-1]["angulo"] if historico else None
    nomes = [a["nome"] for a in angulos]
    ini = (nomes.index(ultimo) + 1) if ultimo in nomes else 0
    for k in range(len(angulos)):
        a = angulos[(ini + k) % len(angulos)]
        if a["nome"] not in recentes:
            return a
    return angulos[ini % len(angulos)]


def legenda_final(post, conta):
    tags = []
    for t in conta.get("hashtags_base", []) + post.get("hashtags", []):
        t = "#" + t.lstrip("#").replace(" ", "")
        chave = unicodedata.normalize("NFKD", t.lower()).encode("ascii", "ignore")
        if chave not in [unicodedata.normalize("NFKD", x.lower()).encode("ascii", "ignore") for x in tags]:
            tags.append(t)
    fim = "\n\n".join([conta["cta"]["legenda"], f"Siga {conta['handle']}", " ".join(tags[:10])])
    corpo = post["legenda"].strip()
    limite = 2200 - len(fim) - 4  # limite de legenda do Instagram
    if len(corpo) > limite:
        corpo = corpo[:limite].rsplit("\n", 1)[0]
    return corpo + "\n\n" + fim


def opcoes_gancho(post):
    g = post["ganchos"]
    esc = max(0, min(int(post.get("gancho_escolhido", 0)), len(g) - 1))
    outros = [i for i in (10, 11, 12, 1, 2) if i < len(g) and i != esc]
    return [(esc, g[esc])] + [(i, g[i]) for i in outros[:2]]


# ---------- etapas ----------

def valido(p):
    try:
        ok = (len(p["ganchos"]) >= 1 and all(g.get("tag") and g.get("linhas") for g in p["ganchos"])
              and 3 <= len(p["slides"]) and all(s.get("titulo") and s.get("texto") for s in p["slides"])
              and p.get("legenda") and p.get("prompt_imagem"))
    except (KeyError, TypeError):
        return False
    return bool(ok)


def ajustar(p):
    p["slides"] = p["slides"][:7]  # capa + 7 + CTA = 9 (limite do Instagram é 10)
    for s in p["slides"]:
        if isinstance(s["titulo"], str):
            s["titulo"] = [s["titulo"]]
    for g in p["ganchos"]:
        if isinstance(g["linhas"], str):
            g["linhas"] = [g["linhas"]]
    return p


def entradas_manuais():
    """O que foi digitado ao rodar o workflow na mão (vazio quando é agendado)."""
    try:
        with open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8") as fh:
            return json.load(fh).get("inputs") or {}
    except (KeyError, OSError, ValueError):
        return {}


def foto_do_banco(conta_id):
    """Foto de fotos/<conta>/ menos usada até agora (None se a conta não tem banco de fotos)."""
    pasta = os.path.join(RAIZ, "fotos", conta_id)
    if not os.path.isdir(pasta):
        return None
    fotos = sorted(f for f in os.listdir(pasta) if f.lower().endswith((".jpg", ".jpeg", ".png")))
    if not fotos:
        return None
    arq = os.path.join(pasta, "uso.json")
    uso = ler_json(arq, {})
    escolhida = min(fotos, key=lambda f: uso.get(f, ""))  # nunca usada primeiro, depois a mais antiga
    uso[escolhida] = datetime.now(BRT).isoformat()
    gravar_json(arq, uso)
    log("foto do banco:", escolhida)
    return os.path.join(pasta, escolhida)


def gerar_imagem_checada(post, conta, destino, prompt_cena=None):
    """Gera a capa e pede para a IA conferir; até 3 tentativas, fica com a melhor."""
    foto = None if prompt_cena else foto_do_banco(conta["id"])
    if foto:
        from PIL import Image
        Image.open(foto).convert("RGB").save(destino, "JPEG", quality=95)
        return destino
    from core.claude import bloco_imagem, perguntar_json
    cena = prompt_cena or post["prompt_imagem"]
    estilo = conta["estilos_arte"].get(post.get("arte", "escuro"), conta["estilos_arte"]["escuro"])
    criterio = conta.get("criterio_imagem") or (
        "Nota alta só se a cena descrita aparece claramente, "
        "os personagens principais estão visíveis e iluminados, nada moderno ou fora de época "
        "(óculos, roupas atuais, papel impresso), sem texto/letras e sem marca d'água.")
    melhor, nota_melhor = None, -1
    for tent in range(3):
        try:
            caminho = imagem.gerar(cena, estilo, destino.replace(".jpg", f"_t{tent}.jpg"))
        except Exception as e:  # gerador fora do ar: não joga o texto fora
            log("não consegui gerar a imagem:", e)
            break
        try:
            r = perguntar_json(
                "Você avalia a capa de um post de Instagram. Responda só JSON em <json></json>: "
                '{"nota": 0-10, "problema": "..."}. ' + criterio,
                [bloco_imagem(caminho), {"type": "text", "text": "Cena pedida: " + cena}], max_tokens=600)
            nota = float(r.get("nota", 0))
            log(f"imagem tentativa {tent + 1}: nota {nota} - {r.get('problema', '')}")
        except Exception as e:
            log("não consegui avaliar a imagem:", e)
            nota = 5
        if nota > nota_melhor:
            melhor, nota_melhor = caminho, nota
        if nota >= 7:
            break
    if nota_melhor < 5:  # nenhuma tentativa prestou: capa só com texto, fundo preto
        log("imagens fracas; usando capa com fundo preto")
        from PIL import Image
        melhor = melhor or destino.replace(".jpg", "_t0.jpg")
        Image.new("RGB", (1080, 1350), (11, 11, 11)).save(melhor, "JPEG", quality=95)
    shutil.copy(melhor, destino)
    for t in range(3):
        try:
            os.remove(destino.replace(".jpg", f"_t{t}.jpg"))
        except OSError:
            pass
    return destino


def marcar_pronto(h, post, conta, pasta):
    n = len(post["slides"]) + 2
    h.update({"status": "pronto", "legenda": post["legenda_final"],
              "slides": [url_publica(os.path.join(pasta, f"slide_{i}.jpg")) for i in range(1, n + 1)],
              "pronto_em": datetime.now(BRT).isoformat()})


def criar_post_revisado(conta, angulo, historico):
    rev = {}
    for tentativa in range(2):
        post = gerar_post.criar(conta, angulo, historico)
        if not valido(post):
            log("post fora do formato, gerando de novo")
            continue
        rev = gerar_post.revisar(post, conta)
        if rev.get("aprovado"):
            final = rev.get("post") if valido(rev.get("post")) else post
            final["revisao"] = rev.get("problemas", [])
            return ajustar(final)
        log("revisão reprovou o post:", rev.get("problemas"))
    raise RuntimeError("Dois posts seguidos reprovados: " + "; ".join(rev.get("problemas", []) or ["formato inválido"]))


def preparar(conta_id, publicar_apos=None, forcar=False):
    conta = carregar_conta(conta_id)
    historico = ler_json(hist_arq(conta_id), [])
    if not forcar and any(h["status"] == "preparado" for h in historico):
        log(conta_id, "já tem post preparado esperando; pulando")
        return
    angulo = escolher_angulo(conta, historico)
    agora = datetime.now(BRT)
    post_id = f"{conta_id}-{agora:%Y%m%d-%H%M%S}"
    pasta = fila_dir(conta_id, post_id)
    os.makedirs(pasta, exist_ok=True)
    log(conta_id, "ângulo:", angulo["nome"])

    if teste():
        post = ler_json(os.path.join(RAIZ, "exemplos", "post_exemplo.json"), None)
        shutil.copy(os.path.join(RAIZ, "exemplos", "arte_exemplo.jpg"), os.path.join(pasta, "base.jpg"))
        base = os.path.join(pasta, "base.jpg")
    else:
        post = criar_post_revisado(conta, angulo, historico)
        post["arte"] = angulo["arte"]
        base = gerar_imagem_checada(post, conta, os.path.join(pasta, "base.jpg"))

    post["angulo"] = angulo["nome"]
    post["arte"] = angulo["arte"]
    post["id"] = post_id
    post["base"] = os.path.basename(base)
    if teste():
        crops, pos = [s.get("crop", [0.5, 0.4, 1.6]) for s in post["slides"]], "bottom"
    elif conta.get("fundo_slides") in ("preto", "branco"):
        crops, pos = [[0.5, 0.5, 1.2]] * len(post["slides"]), "bottom"
    else:
        crops, pos = gerar_post.escolher_recortes(base, post["slides"])
    post["crops"], post["capa_pos"] = crops, pos
    post["legenda_final"] = legenda_final(post, conta)

    opcoes = opcoes_gancho(post)
    spec = montar.spec_render(post, conta, crops, pos, opcoes[0][1])
    montar.renderizar(base, spec, pasta)
    post["gancho_usado"] = opcoes[0][0]
    gravar_json(os.path.join(pasta, "post.json"), post)

    novo = {"id": post_id, "data": agora.isoformat(), "passagem": post.get("passagem"),
            "tema": post.get("tema"), "angulo": angulo["nome"], "status": "preparado",
            **({"publicar_apos": publicar_apos} if publicar_apos else {})}
    if conta.get("publicacao") in EXTERNAS and not telegram.ativo():
        marcar_pronto(novo, post, conta, pasta)
    historico.append(novo)
    gravar_json(hist_arq(conta_id), historico)
    salvar_no_repo(f"preparado {post_id}")

    pngs = [os.path.join(pasta, f"slide_{i}.png") for i in range(1, len(spec["slides"]) + 2)]
    telegram.enviar_previa(conta, post_id, pngs, post, opcoes, HORARIO)
    log("preparado:", post_id)


def publicar_conta(conta_id, decisoes):
    conta = carregar_conta(conta_id)
    historico = ler_json(hist_arq(conta_id), [])
    for h in historico:
        if h["status"] != "preparado":
            continue
        pasta = fila_dir(conta_id, h["id"])
        post = ler_json(os.path.join(pasta, "post.json"), None)
        if not post:
            h["status"] = "erro"
            continue
        dec = decisoes.get(h["id"])
        if dec == "cancelar":
            h["status"] = "cancelado"
            telegram.mensagem(f"🚫 Post {h['id']} cancelado.")
            continue
        if isinstance(dec, int) and 0 <= dec < len(post["ganchos"]) and dec != post.get("gancho_usado"):
            spec = montar.spec_render(post, conta, post["crops"], post["capa_pos"], post["ganchos"][dec])
            montar.renderizar(os.path.join(pasta, post["base"]), spec, pasta)
            post["gancho_usado"] = dec
            gravar_json(os.path.join(pasta, "post.json"), post)
            log("gancho trocado para", dec)
        n = len(post["slides"]) + 2
        jpgs = [os.path.join(pasta, f"slide_{i}.jpg") for i in range(1, n + 1)]
        salvar_no_repo(f"slides finais {h['id']}")
        urls = [url_publica(j) for j in jpgs]
        if conta.get("publicacao", "api") in EXTERNAS:
            # o PC do Rodrigo publica pelo BitBrowser (local/publicar_local.py)
            h.update({"status": "pronto", "slides": urls, "legenda": post["legenda_final"],
                      "pronto_em": datetime.now(BRT).isoformat()})
            quem = "O Buffer" if conta["publicacao"] == "buffer" else "O seu PC (BitBrowser aberto)"
            telegram.mensagem(f"📦 Post {h['id']} pronto. {quem} publica em {conta['handle']}.")
            continue
        if teste():
            log("TESTE: publicaria", len(urls), "imagens:", urls[0])
            h["status"], h["link"] = "publicado", "teste"
            continue
        try:
            esperar_urls(urls)
            media_id, link = instagram.publicar_carrossel(conta_id, urls, post["legenda_final"],
                                                          conta.get("rotulo_ia", True))
            h.update({"status": "publicado", "media_id": media_id, "link": link,
                      "publicado_em": datetime.now(BRT).isoformat()})
            telegram.mensagem(f"✅ Publicado em {conta['handle']}: {link}")
        except Exception as e:
            h["tentativas"] = h.get("tentativas", 0) + 1
            if h["tentativas"] >= 3:
                h["status"] = "erro"
            telegram.mensagem(f"⚠️ Falha ao publicar {h['id']} ({h['tentativas']}/3): {str(e)[:500]}")
            log("erro ao publicar:", e)
    gravar_json(hist_arq(conta_id), historico)


def refazer_imagem(post_id, prompt_cena):
    conta_id = post_id.rsplit("-", 2)[0]
    conta = carregar_conta(conta_id)
    pasta = fila_dir(conta_id, post_id)
    post = ler_json(os.path.join(pasta, "post.json"), None)
    if not post:
        raise RuntimeError(f"post {post_id} não encontrado")
    post["arte"] = "escuro"
    base = gerar_imagem_checada(post, conta, os.path.join(pasta, "base.jpg"), prompt_cena or None)
    if conta.get("fundo_slides") in ("preto", "branco"):
        crops, pos = [[0.5, 0.5, 1.2]] * len(post["slides"]), "bottom"
    else:
        crops, pos = gerar_post.escolher_recortes(base, post["slides"])
    post.update({"base": os.path.basename(base), "crops": crops, "capa_pos": pos,
                 "prompt_imagem": prompt_cena or post["prompt_imagem"]})
    spec = montar.spec_render(post, conta, crops, pos, post["ganchos"][post.get("gancho_usado", 0)])
    montar.renderizar(base, spec, pasta)
    gravar_json(os.path.join(pasta, "post.json"), post)
    historico = ler_json(hist_arq(conta_id), [])
    for h in historico:
        if h["id"] == post_id and h["status"] in ("preparado", "pronto") and conta.get("publicacao") in EXTERNAS:
            marcar_pronto(h, post, conta, pasta)
    gravar_json(hist_arq(conta_id), historico)
    salvar_no_repo(f"imagem refeita {post_id}")
    log("imagem refeita:", post_id)


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "testar"
    if cmd == "refazer_imagem":
        for item in os.environ.get("REFAZER", "").split("||"):
            if "::" in item:
                pid, pr = item.split("::", 1)
                refazer_imagem(pid.strip(), pr.strip())
        return
    contas = [sys.argv[2]] if len(sys.argv) > 2 else contas_ativas()
    if cmd == "testar":
        os.environ["MODO_TESTE"] = "1"
        cmd_list = ["preparar", "publicar"]
    else:
        cmd_list = [cmd]
    falhas = []
    if not teste():
        from core.comum import segredo
        if not segredo("GEMINI_API_KEY", obrigatorio=False) and not segredo("ANTHROPIC_API_KEY", obrigatorio=False):
            log("Ainda sem GEMINI_API_KEY: nada a fazer até a configuração terminar.")
            return
        prontas = [c for c in contas if carregar_conta(c).get("publicacao") in EXTERNAS
                   or segredo(f"IG_TOKEN_{c.upper()}", obrigatorio=False)
                   or os.path.exists(os.path.join(RAIZ, "tokens", f"{c}.enc"))]
        for c in set(contas) - set(prontas):
            log(c, "ainda sem token do Instagram: pulando")
        contas = prontas
    for c in cmd_list:
        if c == "preparar":
            qtd = max(1, int(os.environ.get("QTD") or 1))
            horarios = [x.strip() for x in (os.environ.get("HORARIOS") or "").split(",") if x.strip()]
            # pedido manual (qtd/horarios digitados no workflow) vale mais que o yaml
            manual = entradas_manuais()
            hrs_manual = [x.strip() for x in (manual.get("horarios") or "").split(",") if x.strip()]
            for conta in contas:
              pausa_ate = str(carregar_conta(conta).get("pausar_geracao_ate") or "")
              if pausa_ate and not manual.get("qtd") and datetime.now().strftime("%Y-%m-%d") <= pausa_ate:
                  log(conta, f"geração automática pausada até {pausa_ate} (posts da série manual)")
                  continue
              qtd_conta = int(manual.get("qtd") or carregar_conta(conta).get("posts_por_dia") or qtd)
              for k in range(qtd_conta):
                apos = None
                hrs = hrs_manual or carregar_conta(conta).get("horarios") or horarios
                if k < len(hrs):
                    hh, mm = str(hrs[k]).split(":")
                    apos = datetime.now(BRT).replace(hour=int(hh), minute=int(mm), second=0, microsecond=0).isoformat()
                try:
                    preparar(conta, apos, forcar=qtd_conta > 1)
                except Exception as e:
                    falhas.append(f"{conta}: {e}")
                    telegram.mensagem(f"⚠️ Não consegui preparar o post de {conta}: {str(e)[:500]}")
        elif c == "publicar":
            dec = telegram.decisoes()
            for conta in contas:
                try:
                    publicar_conta(conta, dec)
                except Exception as e:
                    falhas.append(f"{conta}: {e}")
            salvar_no_repo("publicação")
        elif c == "renovar":
            for conta in contas:
                try:
                    instagram.renovar_token(conta)
                except Exception as e:
                    falhas.append(f"{conta}: {e}")
                    telegram.mensagem(f"⚠️ Token de {conta} não renovou: {str(e)[:300]}")
            salvar_no_repo("tokens renovados")
    if falhas:
        log("FALHAS:", *falhas)
        sys.exit(1)


if __name__ == "__main__":
    main()
