#!/usr/bin/env python3
"""Capa para desenhos claros (papel creme): o desenho fica em cima e o gancho
entra no espaço livre do papel, embaixo, sem escurecer nada.

Uso:
  python3 -I make_cover_light.py IMAGEM SAIDA.png --tag "..." --ref "..." \
      --lines "LINHA 1 / *LINHA EM DESTAQUE*" [--scale 0.89] [--yoff -30]
"""
import argparse
import os
import re

from PIL import Image, ImageDraw, ImageFilter, ImageFont

FONTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "fonts")
W, H = 1080, 1350
ANTON = os.path.join(FONTS, "Anton-Regular.ttf")
MONT = os.path.join(FONTS, "Montserrat.ttf")
DEJAVU = os.path.join(FONTS, "DejaVuSans-Bold.ttf")

INK = (32, 26, 22, 255)
RED = (186, 20, 32, 255)
WHITE = (255, 255, 255, 255)


def mont(size, weight=700):
    f = ImageFont.truetype(MONT, size)
    try:
        f.set_variation_by_axes([weight])
    except Exception:
        pass
    return f


def segs(line):
    out = []
    for p in re.split(r"(\*[^*]+\*)", line):
        if p:
            out.append((p[1:-1], True) if p.startswith("*") and p.endswith("*") else (p, False))
    return out


def spaced_width(text, font, sp):
    return sum(font.getlength(c) for c in text) + sp * (len(text) - 1)


def draw_spaced(d, x, y, text, font, fill, sp):
    for c in text:
        d.text((x, y), c, font=font, fill=fill, anchor="ls")
        x += font.getlength(c) + sp


def paper_color(im):
    px = []
    for x, y in [(5, 5), (im.width - 6, 5), (5, im.height - 6), (im.width - 6, im.height - 6),
                 (im.width // 2, im.height - 6)]:
        px.append(im.getpixel((x, y)))
    return tuple(sum(c[i] for c in px) // len(px) for i in range(3))


def build(img_path, out_path, tag, ref, lines, handle, swipe, scale, yoff):
    src = Image.open(img_path).convert("RGB")
    paper = paper_color(src)
    canvas = Image.new("RGB", (W, H), paper)

    # desenho em cima, com borda suave para fundir no papel
    dw = round(W * scale)
    dh = round(src.height * dw / src.width)
    draw_im = src.resize((dw, dh), Image.LANCZOS)
    mask = Image.new("L", (dw, dh), 0)
    feather = 40
    ImageDraw.Draw(mask).rectangle((feather, feather, dw - feather, dh - feather), fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(feather / 2))
    canvas.paste(draw_im, ((W - dw) // 2, yoff), mask)
    base = canvas.convert("RGBA")

    top = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    td = ImageDraw.Draw(top)

    # bloco do gancho, ancorado acima do rodapé
    plain = [re.sub(r"\*", "", ln) for ln in lines]
    size = 104
    while size > 60:
        f = ImageFont.truetype(ANTON, size)
        if max(f.getlength(p) for p in plain) <= 960:
            break
        size -= 2
    f_head = ImageFont.truetype(ANTON, size)
    leading = round(size * 1.1)
    cap = -f_head.getbbox("H", anchor="ls")[1]

    f_tag = ImageFont.truetype(ANTON, 52)
    tag_sp = 4
    tag_w = spaced_width(tag, f_tag, tag_sp)
    tag_cap = -f_tag.getbbox("H", anchor="ls")[1]
    pad_x, pad_y = 30, 16
    tag_h = tag_cap + pad_y * 2
    gap = 30

    block_h = tag_h + gap + cap + (len(lines) - 1) * leading
    top_y = H - 118 - block_h

    bx0 = (W - (tag_w + pad_x * 2)) / 2
    td.rounded_rectangle((bx0 + 6, top_y + 6, bx0 + tag_w + pad_x * 2 + 6, top_y + tag_h + 6),
                         radius=6, fill=(32, 26, 22, 255))  # sombra "carimbo"
    td.rounded_rectangle((bx0, top_y, bx0 + tag_w + pad_x * 2, top_y + tag_h), radius=6, fill=RED)
    draw_spaced(td, bx0 + pad_x, top_y + tag_h - pad_y, tag, f_tag, WHITE, tag_sp)

    y0 = top_y + tag_h + gap + cap
    for i, ln in enumerate(lines):
        sg = segs(ln)
        x = (W - sum(f_head.getlength(s) for s, _ in sg)) / 2
        y = y0 + i * leading
        for s, hl in sg:
            td.text((x, y), s, font=f_head, fill=RED if hl else INK, anchor="ls")
            x += f_head.getlength(s)

    if ref:
        f_ref = mont(26, 700)
        rw = spaced_width(ref, f_ref, 3)
        draw_spaced(td, W - 44 - rw, 74, ref, f_ref, RED, 3)

    pill_h, pill_y1 = 48, H - 46
    pill_y0 = pill_y1 - pill_h
    mid = (pill_y0 + pill_y1) // 2
    td.text((44, mid), handle, font=mont(24, 600), fill=(32, 26, 22, 220), anchor="lm")
    f_sw = mont(23, 600)
    f_ar = ImageFont.truetype(DEJAVU, 24)
    sw_w = f_sw.getlength(swipe)
    pw = round(sw_w + f_ar.getlength("→") + 10 + 56)
    px0 = W - 44 - pw
    td.rounded_rectangle((px0, pill_y0, px0 + pw, pill_y1), radius=pill_h // 2,
                         fill=(255, 250, 240, 210), outline=(32, 26, 22, 200), width=2)
    td.text((px0 + 28, mid), swipe, font=f_sw, fill=INK, anchor="lm")
    td.text((px0 + 28 + sw_w + 10, mid), "→", font=f_ar, fill=RED, anchor="lm")

    Image.alpha_composite(base, top).convert("RGB").save(out_path, "PNG")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("image")
    ap.add_argument("out")
    ap.add_argument("--tag", required=True)
    ap.add_argument("--ref", default="")
    ap.add_argument("--lines", required=True)
    ap.add_argument("--handle", default="@bibliaclara.br")
    ap.add_argument("--swipe", default="Arraste para o lado")
    ap.add_argument("--scale", type=float, default=0.89)
    ap.add_argument("--yoff", type=int, default=-30)
    a = ap.parse_args()
    build(a.image, a.out, a.tag, a.ref, [s.strip() for s in a.lines.split(" / ")],
          a.handle, a.swipe, a.scale, a.yoff)
    print("ok", a.out)
