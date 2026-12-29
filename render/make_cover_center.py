#!/usr/bin/env python3
"""Capa com o gancho no CENTRO da imagem (faixa vermelha grande + manchete).

Uso:
  python3 -I make_cover_center.py IMAGEM SAIDA.png \
      --tag "VOCÊ LEU ERRADO" --ref "MARCOS 5" \
      --lines "A HISTÓRIA DOS PORCOS / *NÃO É SOBRE PORCOS.*"
Trecho entre *asteriscos* sai em dourado.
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

WHITE = (255, 255, 255, 255)
GOLD = (255, 199, 44, 255)
RED = (205, 18, 38, 255)


def mont(size, weight=700):
    f = ImageFont.truetype(MONT, size)
    try:
        f.set_variation_by_axes([weight])
    except Exception:
        pass
    return f


def cover_fit(im, w, h):
    s = max(w / im.width, h / im.height)
    im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
    x, y = (im.width - w) // 2, (im.height - h) // 2
    return im.crop((x, y, x + w, y + h))


def segs(line):
    out = []
    for p in re.split(r"(\*[^*]+\*)", line):
        if not p:
            continue
        out.append((p[1:-1], True) if p.startswith("*") and p.endswith("*") else (p, False))
    return out


def spaced_width(text, font, sp):
    return sum(font.getlength(c) for c in text) + sp * (len(text) - 1)


def draw_spaced(d, x, y, text, font, fill, sp):
    for c in text:
        d.text((x, y), c, font=font, fill=fill, anchor="ls")
        x += font.getlength(c) + sp


def build(img_path, out_path, tag, ref, lines, handle, swipe, pos="bottom"):
    base = cover_fit(Image.open(img_path).convert("RGB"), W, H).convert("RGBA")

    # --- tamanhos do bloco central ---
    plain = [re.sub(r"\*", "", ln) for ln in lines]
    size = 106 if pos == "bottom" else 134
    while size > 70:
        f = ImageFont.truetype(ANTON, size)
        if max(f.getlength(p) for p in plain) <= 940:
            break
        size -= 2
    f_head = ImageFont.truetype(ANTON, size)
    leading = round(size * 1.12)
    cap = -f_head.getbbox("H", anchor="ls")[1]

    f_tag = ImageFont.truetype(ANTON, 70)
    tag_sp = 5
    tag_w = spaced_width(tag, f_tag, tag_sp)
    tag_cap = -f_tag.getbbox("H", anchor="ls")[1]
    pad_x, pad_y = 40, 20
    tag_h = tag_cap + pad_y * 2
    gap = 46

    block_h = tag_h + gap + cap + (len(lines) - 1) * leading
    if pos == "bottom":
        top = H - 122 - block_h
    else:
        top = H * 0.57 - block_h / 2

    # --- escurecimento: geral + faixa forte atras do bloco ---
    over = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(over)
    if pos == "bottom":
        # degrade so na area do texto; o resto da arte fica intacto
        g0 = top - 110
        for y in range(int(max(g0, 0)), H):
            t = (y - g0) / (H - g0)
            od.line([(0, y), (W, y)], fill=(0, 0, 0, int(215 * t ** 1.3)))
    else:
        band_c = top + block_h / 2
        half = block_h / 2 + 230
        for y in range(H):
            t = abs(y - band_c) / half
            a = 35 + int(120 * max(0.0, 1 - t) ** 0.9)
            od.line([(0, y), (W, y)], fill=(0, 0, 0, min(a, 165)))
    base = Image.alpha_composite(base, over)

    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    topl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    td = ImageDraw.Draw(topl)

    # faixa vermelha centralizada
    bx0 = (W - (tag_w + pad_x * 2)) / 2
    by0 = top
    sd.rounded_rectangle((bx0, by0 + 8, bx0 + tag_w + pad_x * 2, by0 + tag_h + 8), radius=8, fill=(0, 0, 0, 255))
    td.rounded_rectangle((bx0, by0, bx0 + tag_w + pad_x * 2, by0 + tag_h), radius=8, fill=RED,
                         outline=(255, 255, 255, 235), width=3)
    draw_spaced(td, bx0 + pad_x, by0 + tag_h - pad_y, tag, f_tag, WHITE, tag_sp)

    # manchete
    y0 = top + tag_h + gap + cap
    for i, ln in enumerate(lines):
        sg = segs(ln)
        total = sum(f_head.getlength(s) for s, _ in sg)
        x = (W - total) / 2
        y = y0 + i * leading
        for s, hl in sg:
            sd.text((x, y + 7), s, font=f_head, fill=(0, 0, 0, 255), anchor="ls")
            td.text((x, y), s, font=f_head, fill=GOLD if hl else WHITE, anchor="ls")
            x += f_head.getlength(s)

    # referencia (canto superior direito)
    if ref:
        f_ref = mont(26, 700)
        rw = spaced_width(ref, f_ref, 3)
        rx, ry = W - 44 - rw, 74
        td.rounded_rectangle((rx - 18, ry - 34, rx + rw + 18, ry + 14), radius=24, fill=(0, 0, 0, 150))
        draw_spaced(td, rx, ry, ref, f_ref, GOLD, 3)

    # rodape: @ a esquerda, "Arraste" a direita
    pill_h, pill_y1 = 48, H - 46
    pill_y0 = pill_y1 - pill_h
    mid = (pill_y0 + pill_y1) // 2
    td.text((44, mid), handle, font=mont(24, 600), fill=(255, 255, 255, 210), anchor="lm")
    f_sw = mont(23, 600)
    f_ar = ImageFont.truetype(DEJAVU, 24)
    sw_w = f_sw.getlength(swipe)
    pw = round(sw_w + f_ar.getlength("→") + 10 + 56)
    px0 = W - 44 - pw
    td.rounded_rectangle((px0, pill_y0, px0 + pw, pill_y1), radius=pill_h // 2,
                         fill=(0, 0, 0, 120), outline=(255, 255, 255, 190), width=2)
    td.text((px0 + 28, mid), swipe, font=f_sw, fill=(255, 255, 255, 235), anchor="lm")
    td.text((px0 + 28 + sw_w + 10, mid), "→", font=f_ar, fill=GOLD, anchor="lm")

    shadow = shadow.filter(ImageFilter.GaussianBlur(10))
    out = Image.alpha_composite(base, shadow)
    out = Image.alpha_composite(out, shadow)
    out = Image.alpha_composite(out, topl)
    out.convert("RGB").save(out_path, "PNG")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("image")
    ap.add_argument("out")
    ap.add_argument("--tag", required=True)
    ap.add_argument("--ref", default="")
    ap.add_argument("--lines", required=True)
    ap.add_argument("--handle", default="@bibliaclara.br")
    ap.add_argument("--swipe", default="Arraste para o lado")
    ap.add_argument("--pos", default="bottom", choices=["bottom", "center"])
    a = ap.parse_args()
    build(a.image, a.out, a.tag, a.ref, [s.strip() for s in a.lines.split(" / ")], a.handle, a.swipe, a.pos)
    print("ok", a.out)
