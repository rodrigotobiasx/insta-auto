"""Transforma o post + imagem nos slides finais (PNG para prévia e JPEG para o Instagram)."""
import glob
import os
import subprocess
import sys

from PIL import Image

from .comum import RAIZ, gravar_json


def spec_render(post, conta, crops, capa_pos, gancho):
    tema = "light" if post.get("arte") == "claro" else "dark"
    fundo = conta.get("fundo_slides", "imagem")
    cover = {"tag": gancho["tag"], "ref": post.get("passagem", "").upper() if conta.get("exige_referencia", True) else "", "lines": [l.upper() for l in gancho["linhas"]]}
    if tema == "dark":
        cover.update({"layout": "center", "pos": capa_pos})
    slides = []
    for i, s in enumerate(post["slides"]):
        d = {"n": i + 2, "tag": s["tag"], "crop": crops[i] if i < len(crops) else [0.5, 0.5, 1.2],
             "title": s["titulo"], "body": [s["texto"]], "fundo": fundo}
        if s.get("ref"):
            d["ref"] = s["ref"]
        slides.append(d)
    cta = conta["cta"]
    slides.append({"n": len(slides) + 2, "tag": "COMECE AQUI", "crop": [0.5, 0.5, 1.05], "last": True,
                   "title": cta["titulo"], "body": [cta["texto"]], "cta": cta["botao"], "fundo": fundo})
    return {"theme": tema, "handle": conta["handle"], "cover": cover, "slides": slides}


def renderizar(imagem, spec, pasta):
    os.makedirs(pasta, exist_ok=True)
    caminho = os.path.join(pasta, "render.json")
    gravar_json(caminho, spec)
    for f in glob.glob(os.path.join(pasta, "slide_*")):
        os.remove(f)
    subprocess.run([sys.executable, os.path.join(RAIZ, "render", "carrossel.py"), imagem, caminho, pasta],
                   check=True)
    jpgs = []
    n = 1 + len(spec["slides"])
    for i in range(1, n + 1):
        png = os.path.join(pasta, f"slide_{i}.png")
        jpg = os.path.join(pasta, f"slide_{i}.jpg")
        Image.open(png).convert("RGB").save(jpg, "JPEG", quality=92, optimize=False)
        jpgs.append(jpg)
    return jpgs
