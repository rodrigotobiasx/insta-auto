#!/usr/bin/env python3
"""Aplica o padrao de post religioso (etiqueta, manchete, @, arraste) numa imagem 4:5.

Uso:
  python3 -I make_post.py IMAGEM_ENTRADA SAIDA.png \
      --tag "ALERTA" --ref "2 CORÍNTIOS 11:14" \
      --lines "O PIOR DEMÔNIO / *NÃO PARECE* / UM DEMÔNIO." \
      --handle "@bibliaclara.br"

Linhas separadas por " / ". Trecho entre *asteriscos* sai em dourado.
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
RED = (200, 16, 36, 255)


def mont(size, weight=700):
    f = ImageFont.truetype(MONT, size)
    try:
        f.set_variation_by_axes([weight])
    except Exception:
        pass
    return f


def cover(im, w, h):
    s = max(w / im.width, h / im.height)
    im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
    x = (im.width - w) // 2
    y = (im.height - h) // 2
    return im.crop((x, y, x + w, y + h))


def spaced_width(text, font, spacing):
    return sum(font.getlength(c) for c in text) + spacing * (len(text) - 1)


def draw_spaced(d, x, y, text, font, fill, spacing, anchor="ls"):
    for c in text:
        d.text((x, y), c, font=font, fill=fill, anchor=anchor)
        x += font.getlength(c) + spacing


def parse_segments(line):
    """'A *B* C' -> [('A ', False), ('B', True), (' C', False)]"""
    parts = re.split(r"(\*[^*]+\*)", line)
    out = []
    for p in parts:
        if not p:
            continue
        if p.startswith("*") and p.endswith("*"):
            out.append((p[1:-1], True))
        else:
            out.append((p, False))
    return out


def build(img_path, out_path, tag, ref, lines, handle, swipe):
    base = cover(Image.open(img_path).convert("RGB"), W, H).convert("RGBA")

    # escurece o terco inferior para a manchete ficar legivel
    grad = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grad)
    start = 640
    for y in range(start, H):
        t = (y - start) / (H - start)
        gd.line([(0, y), (W, y)], fill=(0, 0, 0, int(235 * (t ** 1.25))))
    base = Image.alpha_composite(base, grad)

    # tamanho da manchete: a linha mais larga ocupa no maximo 900 px
    plain = [re.sub(r"\*", "", ln) for ln in lines]
    size = 120
    while size > 60:
        f = ImageFont.truetype(ANTON, size)
        if max(f.getlength(p) for p in plain) <= 900:
            break
        size -= 2
    f_head = ImageFont.truetype(ANTON, size)
    leading = round(size * 1.14)
    cap = -f_head.getbbox("H", anchor="ls")[1]

    # camadas: sombra (desfocada) + texto nitido
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    top = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    td = ImageDraw.Draw(top)

    # pilula "Arraste para o lado"
    pill_h = 48
    pill_y1 = H - 46
    pill_y0 = pill_y1 - pill_h
    f_sw = mont(23, 600)
    f_arrow = ImageFont.truetype(DEJAVU, 24)
    sw_text_w = f_sw.getlength(swipe)
    arrow_w = f_arrow.getlength("→")
    pill_w = round(sw_text_w + arrow_w + 10 + 56)
    px0 = (W - pill_w) // 2
    td.rounded_rectangle((px0, pill_y0, px0 + pill_w, pill_y1), radius=pill_h // 2,
                         fill=(0, 0, 0, 120), outline=(255, 255, 255, 190), width=2)
    tx = px0 + 28
    cy = (pill_y0 + pill_y1) // 2
    td.text((tx, cy), swipe, font=f_sw, fill=(255, 255, 255, 235), anchor="lm")
    td.text((tx + sw_text_w + 10, cy), "→", font=f_arrow, fill=GOLD, anchor="lm")

    # manchete (de baixo para cima)
    last_base = pill_y0 - 36
    n = len(lines)
    first_base = last_base - (n - 1) * leading
    for i, ln in enumerate(lines):
        segs = parse_segments(ln)
        total = sum(f_head.getlength(s) for s, _ in segs)
        x = (W - total) / 2
        y = first_base + i * leading
        for s, hl in segs:
            sd.text((x, y + 6), s, font=f_head, fill=(0, 0, 0, 255), anchor="ls")
            td.text((x, y), s, font=f_head, fill=GOLD if hl else WHITE, anchor="ls")
            x += f_head.getlength(s)

    # pilula do @ acima da manchete
    f_h = mont(24, 700)
    h_w = f_h.getlength(handle)
    hp_h = 42
    hp_w = round(h_w + 44)
    hp_y1 = round(first_base - cap - size * 0.26 - 14)
    hp_y0 = hp_y1 - hp_h
    hx0 = (W - hp_w) // 2
    td.rounded_rectangle((hx0, hp_y0, hx0 + hp_w, hp_y1), radius=hp_h // 2,
                         fill=(0, 0, 0, 110), outline=(255, 255, 255, 200), width=2)
    td.text((W / 2, (hp_y0 + hp_y1) / 2), handle, font=f_h, fill=WHITE, anchor="mm")

    # etiqueta vermelha (canto superior esquerdo)
    f_tag = ImageFont.truetype(ANTON, 38)
    tag_sp = 3
    tw = spaced_width(tag, f_tag, tag_sp)
    pad_x, pad_y = 22, 12
    tag_h = -f_tag.getbbox("H", anchor="ls")[1] + pad_y * 2
    tx0, ty0 = 44, 44
    td.rounded_rectangle((tx0, ty0, tx0 + tw + pad_x * 2, ty0 + tag_h), radius=5, fill=RED)
    draw_spaced(td, tx0 + pad_x, ty0 + tag_h - pad_y, tag, f_tag, WHITE, tag_sp)

    # referencia biblica (canto superior direito)
    if ref:
        f_ref = mont(25, 700)
        r_sp = 2
        rw = spaced_width(ref, f_ref, r_sp)
        rx = W - 44 - rw
        ry = ty0 + tag_h - pad_y
        sd.text((rx, ry + 2), ref, font=f_ref, fill=(0, 0, 0, 255), anchor="ls")
        draw_spaced(td, rx, ry, ref, f_ref, GOLD, r_sp)

    shadow = shadow.filter(ImageFilter.GaussianBlur(9))
    out = Image.alpha_composite(base, shadow)
    out = Image.alpha_composite(out, shadow)  # sombra mais densa
    out = Image.alpha_composite(out, top)
    out.convert("RGB").save(out_path, "PNG")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("image")
    ap.add_argument("out")
    ap.add_argument("--tag", default="ALERTA")
    ap.add_argument("--ref", default="")
    ap.add_argument("--lines", required=True)
    ap.add_argument("--handle", default="@bibliaclara.br")
    ap.add_argument("--swipe", default="Arraste para o lado")
    a = ap.parse_args()
    build(a.image, a.out, a.tag, a.ref, [s.strip() for s in a.lines.split(" / ")], a.handle, a.swipe)
    print("ok", a.out)
