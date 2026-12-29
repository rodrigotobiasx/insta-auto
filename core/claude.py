"""Modelo de texto. Padrão: Gemini (plano gratuito da API).
Se existir o segredo ANTHROPIC_API_KEY, usa o Claude."""
import base64
import os

from .comum import extrair_json, http, log, segredo

MODELOS_GEMINI = [m for m in [os.environ.get("GEMINI_MODELO_TEXTO")] if m] + [
    "gemini-3.5-flash", "gemini-3.6-flash", "gemini-3.7-flash", "gemini-3.5-flash-lite"]
_modelo_ok = None
_lentos = set()  # modelos que falharam nesta execução vão para o fim da fila
MODELO_CLAUDE = os.environ.get("CLAUDE_MODELO", "claude-sonnet-5-5")


def _usa_claude():
    return bool(segredo("ANTHROPIC_API_KEY", obrigatorio=False))


def _claude(sistema, blocos, max_tokens):
    conteudo = []
    for b in blocos:
        if b["type"] == "text":
            conteudo.append(b)
        else:
            conteudo.append({"type": "image", "source": {"type": "base64", "media_type": b["mime"], "data": b["data"]}})
    r = http("POST", "https://api.anthropic.com/v1/messages", headers={
        "x-api-key": segredo("ANTHROPIC_API_KEY"), "anthropic-version": "2023-06-01",
        "content-type": "application/json"}, json={
        "model": MODELO_CLAUDE, "max_tokens": max_tokens, "system": sistema,
        "messages": [{"role": "user", "content": conteudo}]})
    if r.status_code != 200:
        raise RuntimeError(f"Claude API {r.status_code}: {r.text[:500]}")
    return "".join(p.get("text", "") for p in r.json().get("content", []) if p.get("type") == "text")


def _gemini(sistema, blocos, max_tokens):
    partes = []
    for b in blocos:
        if b["type"] == "text":
            partes.append({"text": b["text"]})
        else:
            partes.append({"inline_data": {"mime_type": b["mime"], "data": b["data"]}})
    global _modelo_ok
    corpo = {"system_instruction": {"parts": [{"text": sistema}]},
             "contents": [{"role": "user", "parts": partes}],
             "generationConfig": {"maxOutputTokens": max_tokens, "temperature": 0.9}}
    erros = []
    ordem = sorted(dict.fromkeys(([_modelo_ok] if _modelo_ok else []) + MODELOS_GEMINI), key=lambda m: m in _lentos)
    for modelo in ordem:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent"
        try:
            r = http("POST", url, headers={"x-goog-api-key": segredo("GEMINI_API_KEY"),
                                           "Content-Type": "application/json"}, json=corpo, tentativas=1, timeout=90)
        except RuntimeError as e:  # 503/429 persistente: tenta o próximo modelo
            erros.append(f"{modelo}: {str(e)[:200]}")
            _lentos.add(modelo)
            log("Gemini", modelo, "falhou, indo para o próximo:", str(e)[-120:])
            continue
        if r.status_code == 200:
            _modelo_ok = modelo
            break
        erros.append(f"{modelo}: {r.status_code} {r.text[:200]}")
        if r.status_code not in (400, 403, 404, 429):
            break
    else:
        raise RuntimeError("Nenhum modelo Gemini respondeu: " + " | ".join(erros))
    if r.status_code != 200:
        raise RuntimeError("Gemini texto: " + " | ".join(erros))
    cands = r.json().get("candidates", [])
    return "".join(p.get("text", "") for c in cands for p in c.get("content", {}).get("parts", []))


def perguntar(sistema, conteudo, max_tokens=8000):
    blocos = [{"type": "text", "text": conteudo}] if isinstance(conteudo, str) else conteudo
    if _usa_claude():
        return _claude(sistema, blocos, max_tokens)
    return _gemini(sistema, blocos, max(max_tokens, 16000))


def perguntar_json(sistema, conteudo, **kw):
    ultimo = None
    for _ in range(3):
        txt = perguntar(sistema, conteudo, **kw)
        try:
            return extrair_json(txt)
        except Exception as e:
            ultimo = e
    raise RuntimeError(f"Modelo não devolveu JSON válido: {ultimo}")


def bloco_imagem(caminho):
    with open(caminho, "rb") as fh:
        dados = base64.b64encode(fh.read()).decode()
    return {"type": "image", "mime": "image/png" if caminho.lower().endswith(".png") else "image/jpeg", "data": dados}
