#!/usr/bin/env python3
"""Gera o carrossel inteiro (capa + slides) a partir de uma imagem e um JSON.

Uso: python3 -I carrossel.py IMAGEM POST.json PASTA_SAIDA
Saída: PASTA_SAIDA/slide_1.png ... slide_N.png

No JSON:
  "theme": "light"            -> desenho claro (papel creme): capa e slides claros
  cover.layout: "center"      -> gancho grande (pos "bottom" ou "center") em arte escura
  cover sem layout            -> capa clássica (etiqueta no canto)
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    img, spec_path, outdir = sys.argv[1:4]
    os.makedirs(outdir, exist_ok=True)
    with open(spec_path, encoding="utf-8") as fh:
        spec = json.load(fh)

    cover = spec["cover"]
    theme = spec.get("theme", "dark")
    base_args = [img, os.path.join(outdir, "slide_1.png"),
                 "--tag", cover["tag"], "--ref", cover.get("ref", ""),
                 "--lines", " / ".join(cover["lines"]),
                 "--handle", spec.get("handle", "@bibliaclara.br")]
    if theme == "light":
        script = "make_cover_light.py"
        extra = ["--scale", str(cover.get("scale", 0.89)), "--yoff", str(cover.get("yoff", -30))]
    elif cover.get("layout") == "center":
        script = "make_cover_center.py"
        extra = ["--pos", cover.get("pos", "bottom")]
    else:
        script = "make_post.py"
        extra = []
    subprocess.run([sys.executable, "-I", os.path.join(HERE, script)] + base_args + extra, check=True)

    slides = spec["slides"]
    for s in slides:
        s.setdefault("theme", theme)
        s.setdefault("handle", spec.get("handle", "@bibliaclara.br"))
    slides_json = os.path.join(outdir, "_slides.json")
    with open(slides_json, "w", encoding="utf-8") as fh:
        json.dump(slides, fh, ensure_ascii=False)
    subprocess.run(
        [sys.executable, "-I", os.path.join(HERE, "make_slides.py"), img, outdir, slides_json],
        check=True)
    os.remove(slides_json)


if __name__ == "__main__":
    main()
