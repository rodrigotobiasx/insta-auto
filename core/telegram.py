"""Prévia no Telegram: o Rodrigo vê o post antes de sair e pode trocar o gancho
ou cancelar. Se ninguém responder, o post sai sozinho no horário."""
import json
import os

from .comum import RAIZ, http, ler_json, gravar_json, log, segredo


def ativo():
    return bool(segredo("TELEGRAM_BOT_TOKEN", obrigatorio=False) and segredo("TELEGRAM_CHAT_ID", obrigatorio=False))


def _api(metodo, **kw):
    url = f"https://api.telegram.org/bot{segredo('TELEGRAM_BOT_TOKEN')}/{metodo}"
    r = http("POST", url, **kw)
    if r.status_code != 200:
        log("Telegram", metodo, r.status_code, r.text[:300])
    return r.json() if r.headers.get("content-type", "").startswith("application/json") else {}


def mensagem(texto):
    if ativo():
        _api("sendMessage", data={"chat_id": segredo("TELEGRAM_CHAT_ID"), "text": texto[:4000],
                                  "disable_web_page_preview": "true"})


def enviar_previa(conta, post_id, pngs, post, opcoes, horario):
    if not ativo():
        return
    chat = segredo("TELEGRAM_CHAT_ID")
    arquivos, midias = {}, []
    for i, p in enumerate(pngs[:10]):
        nome = f"f{i}"
        arquivos[nome] = open(p, "rb")
        midias.append({"type": "photo", "media": f"attach://{nome}"})
    try:
        _api("sendMediaGroup", data={"chat_id": chat, "media": json.dumps(midias)}, files=arquivos)
    finally:
        for fh in arquivos.values():
            fh.close()
    linhas = [f"📌 {conta['handle']} · post {post_id}",
              f"Tema: {post.get('passagem')} — {post.get('tema')}",
              f"Ângulo: {post.get('angulo')}",
              f"Sai sozinho às {horario} se você não fizer nada.", "",
              "Ganchos (o 1 é o da capa):"]
    for n, (_, g) in enumerate(opcoes, 1):
        linhas.append(f"{n}. [{g['tag']}] " + " ".join(x.replace('*', '') for x in g["linhas"]))
    botoes = [[{"text": f"Usar gancho {n}", "callback_data": f"{post_id}|g{idx}"}]
              for n, (idx, _) in enumerate(opcoes, 1) if n > 1]
    botoes.append([{"text": "❌ Cancelar este post", "callback_data": f"{post_id}|cancelar"}])
    _api("sendMessage", data={"chat_id": chat, "text": "\n".join(linhas)[:4000],
                              "reply_markup": json.dumps({"inline_keyboard": botoes})})
    legenda = post["legenda_final"]
    _api("sendMessage", data={"chat_id": chat, "text": "Legenda:\n\n" + legenda[:3900]})


def decisoes():
    """Lê os botões apertados desde a última leitura. Retorna {post_id: 'cancelar' | índice do gancho}."""
    if not ativo():
        return {}
    estado_arq = os.path.join(RAIZ, "historico", "_telegram.json")
    estado = ler_json(estado_arq, {"offset": 0})
    r = _api("getUpdates", data={"offset": estado["offset"], "timeout": 0,
                                 "allowed_updates": json.dumps(["callback_query"])})
    out = {}
    chat = str(segredo("TELEGRAM_CHAT_ID"))
    for up in r.get("result", []):
        estado["offset"] = max(estado["offset"], up["update_id"] + 1)
        cq = up.get("callback_query")
        if not cq or str(cq.get("message", {}).get("chat", {}).get("id")) != chat:
            continue
        post_id, _, acao = cq.get("data", "").partition("|")
        if acao == "cancelar":
            out[post_id] = "cancelar"
        elif acao.startswith("g") and out.get(post_id) != "cancelar":
            out[post_id] = int(acao[1:])
        _api("answerCallbackQuery", data={"callback_query_id": cq["id"], "text": "Recebido ✅"})
    gravar_json(estado_arq, estado)
    return out
