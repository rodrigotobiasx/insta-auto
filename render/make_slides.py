#!/usr/bin/env python3
"""Gera os slides 2..N do carrossel (texto sobre recortes escurecidos da imagem de capa).

Uso: python3 -I make_slides.py IMAGEM_CAPA PASTA_SAIDA
"""
import json
import os
import re
import sys

from PIL import Image, ImageDraw, ImageFilter, ImageFont

FONTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "fonts")
W, H = 1080, 1350
ANTON = os.path.join(FONTS, "Anton-Regular.ttf")
MONT = os.path.join(FONTS, "Montserrat.ttf")
SERIF = os.path.join(FONTS, "CrimsonText-SemiBold.ttf")
SERIF_IT = os.path.join(FONTS, "CrimsonText-SemiBoldItalic.ttf")
DEJAVU = os.path.join(FONTS, "DejaVuSans-Bold.ttf")

WHITE = (255, 255, 255, 255)
GOLD = (255, 199, 44, 255)
RED = (200, 16, 36, 255)
TOTAL = 6
HANDLE = "@bibliaclara.br"

# cada slide: recorte (centro x, centro y, zoom) + conteudo
SLIDES = [
    dict(n=2, tag="CONTEXTO", crop=(561, 300, 1.7),
         title=["PAULO ESTAVA", "*ALERTANDO*", "UMA IGREJA"],
         body=["A igreja de Corinto estava sendo conquistada por falsos mestres.",
               "Paulo os chama de obreiros fraudulentos, que se disfarçavam de apóstolos de Cristo."],
         ref="2 CORÍNTIOS 11:13"),
    dict(n=3, tag="O DISFARCE", crop=(560, 560, 1.8),
         title=["O PRÓPRIO SATANÁS", "*SE DISFARÇA*", "DE ANJO DE LUZ"],
         body=["Não é preciso parecer mau para enganar.",
               "A aparência de luz pode esconder um engano."],
         ref="2 CORÍNTIOS 11:14"),
    dict(n=4, tag="SE PROTEJA", crop=(300, 640, 1.6),
         title=["3 FORMAS DE", "*NÃO SER*", "ENGANADO"],
         items=[("1", "Compare tudo com a Escritura", "Atos 17:11"),
                ("2", "Desconfie de “outro Jesus”", "2 Coríntios 11:4"),
                ("3", "Observe os frutos", "Mateus 7:16")]),
    dict(n=5, tag="A LIÇÃO", crop=(830, 520, 1.5),
         title=["QUEM CONHECE", "O TEXTO", "*RECONHECE* O ENGANO"],
         body=["Você só consegue comparar o que ouve com o que a Bíblia diz se souber o que a Bíblia diz."]),
    dict(n=6, tag="COMECE AQUI", crop=(561, 700, 1.05), last=True,
         title=["ENTENDA A BÍBLIA", "PELO *CONTEXTO*"],
         body=["Comece pelos 4 Evangelhos."],
         cta="COMENTE: EVANGELHOS"),
]


def mont(size, weight=700):
    f = ImageFont.truetype(MONT, size)
    try:
        f.set_variation_by_axes([weight])
    except Exception:
        pass
    return f


def crop_zoom(im, cx, cy, z):
    # centro em fracao da imagem (0 a 1); valores > 1 sao tratados como pixels
    if cx > 1 or cy > 1:
        cx, cy = cx / im.width, cy / im.height
    cx, cy = cx * im.width, cy * im.height
    cw, ch = im.width / z, im.height / z
    x0 = min(max(cx - cw / 2, 0), im.width - cw)
    y0 = min(max(cy - ch / 2, 0), im.height - ch)
    return im.crop((round(x0), round(y0), round(x0 + cw), round(y0 + ch))).resize((W, H), Image.LANCZOS)


def segs(line):
    out = []
    for p in re.split(r"(\*[^*]+\*)", line):
        if not p:
            continue
        out.append((p[1:-1], True) if p.startswith("*") and p.endswith("*") else (p, False))
    return out


def _greedy(text, font, maxw):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if font.getlength(t) <= maxw:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def wrap(text, font, maxw):
    """Quebra em linhas e equilibra o comprimento (evita palavra solta no fim)."""
    lines = _greedy(text, font, maxw)
    n = len(lines)
    if n < 2:
        return lines
    lo, hi = 200, int(maxw)
    while lo < hi:
        mid = (lo + hi) // 2
        if len(_greedy(text, font, mid)) <= n:
            hi = mid
        else:
            lo = mid + 1
    return _greedy(text, font, hi)


def spaced_width(text, font, sp):
    return sum(font.getlength(c) for c in text) + sp * (len(text) - 1)


def draw_spaced(d, x, y, text, font, fill, sp):
    for c in text:
        d.text((x, y), c, font=font, fill=fill, anchor="ls")
        x += font.getlength(c) + sp


CREAM = (243, 235, 221)


def palette(light):
    if light:
        return dict(INK=(32, 26, 22, 255), HL=(186, 20, 32, 255), BODY=(52, 44, 38, 255),
                    PILLF=(255, 250, 240, 210), PILLL=(32, 26, 22, 200), HANDLE=(32, 26, 22, 220),
                    CTAF=(186, 20, 32, 255), CTAT=(255, 255, 255, 255), NUMF=(186, 20, 32, 255), NUMT=(255, 255, 255, 255))
    return dict(INK=WHITE, HL=GOLD, BODY=(255, 255, 255, 245), PILLF=(0, 0, 0, 120), PILLL=(255, 255, 255, 190),
                HANDLE=(255, 255, 255, 200), CTAF=GOLD, CTAT=(10, 10, 10, 255), NUMF=GOLD, NUMT=(10, 10, 10, 255))


def background(src, spec):
    if spec.get("fundo") == "branco":
        return Image.new("RGBA", (W, H), (250, 250, 248, 255))
    if spec.get("fundo") == "preto":
        bg = Image.new("RGBA", (W, H), (11, 11, 11, 255))
        g = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        gd = ImageDraw.Draw(g)
        for r in range(0, 900, 6):  # leve brilho no centro
            a = int(18 * (1 - r / 900))
            gd.ellipse((W / 2 - r, H * 0.42 - r, W / 2 + r, H * 0.42 + r), outline=(40, 34, 22, a), width=6)
        return Image.alpha_composite(bg, g.filter(ImageFilter.GaussianBlur(40)))
    if spec.get("theme") == "light":
        crop = crop_zoom(src, *spec["crop"]).filter(ImageFilter.GaussianBlur(1.5))
        bg = Image.blend(Image.new("RGB", (W, H), CREAM), crop, 0.2)
        return bg.convert("RGBA")
    bg = crop_zoom(src, *spec["crop"]).filter(ImageFilter.GaussianBlur(6)).convert("RGBA")
    dark = Image.new("RGBA", (W, H), (0, 0, 0, 150))
    bg = Image.alpha_composite(bg, dark)
    g = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(g)
    for y in range(H):
        t = abs(y - H / 2) / (H / 2)  # vinheta vertical
        gd.line([(0, y), (W, y)], fill=(0, 0, 0, int(120 * t ** 2)))
    return Image.alpha_composite(bg, g)


def build(src, spec, out_path):
    light = spec.get("theme") == "light" or spec.get("fundo") == "branco"
    P = palette(light)
    base = background(src, spec)
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    top = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    td = ImageDraw.Draw(top)

    # --- bloco central: titulo + corpo/itens ---
    size = 112
    plain = [re.sub(r"\*", "", ln) for ln in spec["title"]]
    while size > 56 and max(ImageFont.truetype(ANTON, size).getlength(p) for p in plain) > 900:
        size -= 2
    f_title = ImageFont.truetype(ANTON, size)
    leading = round(size * 1.14)
    cap = -f_title.getbbox("H", anchor="ls")[1]
    title_h = cap + (len(spec["title"]) - 1) * leading

    f_body = ImageFont.truetype(SERIF, 46)
    body_lead = 58
    body_lines = []
    for para in spec.get("body", []):
        body_lines.append(wrap(para, f_body, 860))
    body_h = sum(len(p) * body_lead for p in body_lines) + 26 * max(len(body_lines) - 1, 0)

    items = spec.get("items", [])
    item_h = 150
    items_h = len(items) * item_h

    ref = spec.get("ref")
    ref_h = 60 if ref else 0
    cta = spec.get("cta")
    cta_h = 120 if cta else 0

    gap = 54
    content_h = title_h + gap + max(body_h, 0) + items_h + ref_h + cta_h
    y = (H - content_h) / 2 + 10 + cap  # baseline da primeira linha

    for i, ln in enumerate(spec["title"]):
        sg = segs(ln)
        total = sum(f_title.getlength(s) for s, _ in sg)
        x = (W - total) / 2
        yy = y + i * leading
        for s, hl in sg:
            sd.text((x, yy + 6), s, font=f_title, fill=(0, 0, 0, 255), anchor="ls")
            td.text((x, yy), s, font=f_title, fill=P["HL"] if hl else P["INK"], anchor="ls")
            x += f_title.getlength(s)
    y_after = y + (len(spec["title"]) - 1) * leading

    # linha dourada
    ly = y_after + 34
    td.line([(W / 2 - 60, ly), (W / 2 + 60, ly)], fill=P["HL"], width=4)
    cy = ly + 34 + 40  # baseline do primeiro paragrafo

    for pi, lines in enumerate(body_lines):
        for ln in lines:
            w = f_body.getlength(ln)
            sd.text(((W - w) / 2, cy + 3), ln, font=f_body, fill=(0, 0, 0, 255), anchor="ls")
            td.text(((W - w) / 2, cy), ln, font=f_body, fill=P["BODY"], anchor="ls")
            cy += body_lead
        cy += 26

    # itens numerados
    f_num = ImageFont.truetype(ANTON, 54)
    f_it = ImageFont.truetype(SERIF, 44)
    f_ref_s = mont(22, 600)
    for num, txt, rf in items:
        left = 120
        td.ellipse((left, cy - 50, left + 76, cy + 26), fill=P["NUMF"])
        td.text((left + 38, cy - 12), num, font=f_num, fill=P["NUMT"], anchor="mm")
        sd.text((left + 106, cy - 8 + 3), txt, font=f_it, fill=(0, 0, 0, 255), anchor="ls")
        td.text((left + 106, cy - 8), txt, font=f_it, fill=P["INK"], anchor="ls")
        draw_spaced(td, left + 106, cy + 28, rf.upper(), f_ref_s, P["HL"], 2)
        cy += item_h

    if ref:
        f_ref = mont(26, 700)
        rw = spaced_width(ref, f_ref, 3)
        draw_spaced(td, (W - rw) / 2, cy + 26, ref, f_ref, P["HL"], 3)
        cy += ref_h

    if cta:
        f_cta = ImageFont.truetype(ANTON, 50)
        cw = spaced_width(cta, f_cta, 3) + 80
        cx0 = (W - cw) / 2
        cy0 = cy + 6
        td.rounded_rectangle((cx0, cy0, cx0 + cw, cy0 + 96), radius=48, fill=P["CTAF"])
        draw_spaced(td, cx0 + 40, cy0 + 68, cta, f_cta, P["CTAT"], 3)

    # --- elementos fixos ---
    f_tag = ImageFont.truetype(ANTON, 38)
    tw = spaced_width(spec["tag"], f_tag, 3)
    pad_x, pad_y = 22, 12
    tag_h = -f_tag.getbbox("H", anchor="ls")[1] + pad_y * 2
    td.rounded_rectangle((44, 44, 44 + tw + pad_x * 2, 44 + tag_h), radius=5, fill=RED)
    draw_spaced(td, 44 + pad_x, 44 + tag_h - pad_y, spec["tag"], f_tag, WHITE, 3)

    f_pg = mont(26, 700)
    pg = f"{spec['n']}/{TOTAL}"
    td.text((W - 44, 44 + tag_h - pad_y), pg, font=f_pg, fill=P["HL"], anchor="rs")

    f_h = mont(24, 700)
    pill_h, pill_y1 = 48, H - 46
    pill_y0 = pill_y1 - pill_h
    if spec.get("last"):
        hw = f_h.getlength(spec.get("handle", HANDLE)) + 56
        hx0 = (W - hw) / 2
        td.rounded_rectangle((hx0, pill_y0, hx0 + hw, pill_y1), radius=pill_h // 2,
                             fill=P["PILLF"], outline=P["PILLL"], width=2)
        td.text((W / 2, (pill_y0 + pill_y1) / 2), spec.get("handle", HANDLE), font=f_h, fill=P["INK"], anchor="mm")
    else:
        td.text((44, (pill_y0 + pill_y1) / 2), spec.get("handle", HANDLE), font=mont(24, 600),
                fill=P["HANDLE"], anchor="lm")
        f_sw = mont(23, 600)
        f_ar = ImageFont.truetype(DEJAVU, 24)
        label = "Arraste para o lado"
        sw_w = f_sw.getlength(label)
        pw = round(sw_w + f_ar.getlength("→") + 10 + 56)
        px0 = W - 44 - pw
        td.rounded_rectangle((px0, pill_y0, px0 + pw, pill_y1), radius=pill_h // 2,
                             fill=P["PILLF"], outline=P["PILLL"], width=2)
        mid = (pill_y0 + pill_y1) // 2
        td.text((px0 + 28, mid), label, font=f_sw, fill=P["INK"], anchor="lm")
        td.text((px0 + 28 + sw_w + 10, mid), "→", font=f_ar, fill=P["HL"], anchor="lm")

    shadow = shadow.filter(ImageFilter.GaussianBlur(9))
    out = base
    if not light:
        out = Image.alpha_composite(out, shadow)
        out = Image.alpha_composite(out, shadow)
    out = Image.alpha_composite(out, top)
    out.convert("RGB").save(out_path, "PNG")


if __name__ == "__main__":
    src = Image.open(sys.argv[1]).convert("RGB")
    outdir = sys.argv[2]
    os.makedirs(outdir, exist_ok=True)
    slides = SLIDES
    if len(sys.argv) > 3:
        with open(sys.argv[3], encoding="utf-8") as fh:
            slides = json.load(fh)
        TOTAL = 1 + len(slides)
    for spec in slides:
        p = os.path.join(outdir, f"slide_{spec['n']}.png")
        build(src, spec, p)
        print("ok", p)
