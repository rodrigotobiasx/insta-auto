"""Gera a arte. Padrão gratuito: Pollinations (FLUX). Se GEMINI_IMAGEM_PAGO=1,
usa o Nano Banana do Gemini (pago) e cai no Pollinations se falhar."""
import base64
import os
import random
import time
from urllib.parse import quote

from PIL import Image

from .comum import http, log, segredo

MODELO_GEMINI = os.environ.get("GEMINI_MODELO_IMAGEM", "gemini-3.1-flash-image")

FIXO = ("Vertical 4:5 portrait composition. The main characters are large, clearly visible, well lit and "
        "fill the upper two thirds of the frame, faces and action easy to read. The bottom fifth is simple "
        "ground with little detail. No text, no letters, no numbers, no readable symbols, no logo, "
        "no watermark, no frame, no gore.")


def _gemini(prompt, destino):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODELO_GEMINI}:generateContent"
    r = http("POST", url, headers={"x-goog-api-key": segredo("GEMINI_API_KEY"), "Content-Type": "application/json"},
             json={"contents": [{"parts": [{"text": prompt}]}],
                   "generationConfig": {"responseModalities": ["IMAGE"], "imageConfig": {"aspectRatio": "4:5"}}})
    if r.status_code != 200:
        raise RuntimeError(f"Gemini imagem {r.status_code}: {r.text[:300]}")
    for cand in r.json().get("candidates", []):
        for parte in cand.get("content", {}).get("parts", []):
            dado = parte.get("inlineData") or parte.get("inline_data")
            if dado and dado.get("data"):
                with open(destino, "wb") as fh:
                    fh.write(base64.b64decode(dado["data"]))
                return destino
    raise RuntimeError("Gemini não devolveu imagem")


def _pollinations(prompt, destino):
    params = {"width": 1080, "height": 1452, "model": os.environ.get("POLLINATIONS_MODELO", "flux"),
              "nologo": "true", "enhance": "false", "seed": random.randint(1, 10 ** 9)}
    headers = {}
    tok = segredo("POLLINATIONS_TOKEN", obrigatorio=False)
    if tok:
        headers["Authorization"] = f"Bearer {tok}"
    url = "https://image.pollinations.ai/prompt/" + quote(prompt[:1500])
    for tentativa in range(5):
        r = http("GET", url, params=params, headers=headers, timeout=240, tentativas=1)
        if r.status_code == 200 and r.headers.get("content-type", "").startswith("image"):
            with open(destino, "wb") as fh:
                fh.write(r.content)
            im = Image.open(destino).convert("RGB")
            if not tok:  # sem cadastro vem marca d'água no rodapé: corta a faixa de baixo
                im = im.crop((0, 0, im.width, int(im.height * 0.93)))
            im.save(destino, "JPEG", quality=95)
            return destino
        log("Pollinations", r.status_code, "- nova tentativa", r.text[:160].replace("\n", " "))
        if tentativa < 4:
            time.sleep(20)
    raise RuntimeError("Pollinations não gerou a imagem")


def gerar(prompt_cena, estilo, destino):
    prompt = f"{estilo.strip()} Scene: {prompt_cena.strip()} {FIXO}"
    if os.environ.get("GEMINI_IMAGEM_PAGO") == "1":
        try:
            return _gemini(prompt, destino)
        except Exception as e:
            log("Gemini imagem falhou, usando Pollinations:", e)
    destino = os.path.splitext(destino)[0] + ".jpg"
    _pollinations(prompt, destino)
    log("imagem gerada:", destino)
    return destino
