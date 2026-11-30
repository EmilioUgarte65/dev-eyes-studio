# -*- coding: utf-8 -*-
"""H) TEXTO animado letra por letra: máquina de escribir, glitch, contador, temblor, letras que caen,
subrayado y marco animados.

Se genera una SECUENCIA de PNG (f_00000.png, ...) del mismo tamaño que el PNG estático más un margen, con
el texto en la misma posición final. `engine/texto.py` devuelve el patrón `.../f_%05d.png`, que la pasada
final lee igual que un PNG (`-loop 1 -framerate fps -t dur -i patrón`): el demuxer image2 reproduce la
secuencia. Cada letra se rasteriza una sola vez (con contorno y sombra) y luego se compone por cuadro.
"""
from __future__ import annotations

import math
import os
import random
import re

from PIL import Image, ImageDraw, ImageFilter, ImageFont

VERSION_TEXTO = "tx2"   # súbelo si cambia el dibujo de las animaciones (invalida las secuencias cacheadas)

ANIMS_TEXTO = {
    "maquina": "máquina de escribir: letra por letra con cursor que parpadea",
    "glitch_texto": "texto que aparece 'decodificándose' con RGB separado y franjas; ráfagas de glitch cada ~1 s",
    "contador": "el primer número del texto cuenta desde 0 (\"+2,500 PTS\", \"$1000\", \"99%\") y hace pop al llegar",
    "temblor": "cada letra tiembla sin parar (tensión, miedo, frío)",
    "caida": "las letras caen una por una desde arriba con rebote",
    "subrayado": "el texto con una barra que se dibuja debajo de izquierda a derecha",
    "marco": "un marco que se traza alrededor del texto",
}

SIMBOLOS = "#%&@$*+=?!<>/\\01"


def _ease_out(p):
    p = min(max(p, 0.0), 1.0)
    return 1 - (1 - p) ** 3


def _rebote(p):
    p = min(max(p, 0.0), 1.0)
    if p < 1 / 2.75:
        return 7.5625 * p * p
    if p < 2 / 2.75:
        p -= 1.5 / 2.75
        return 7.5625 * p * p + 0.75
    if p < 2.5 / 2.75:
        p -= 2.25 / 2.75
        return 7.5625 * p * p + 0.9375
    p -= 2.625 / 2.75
    return 7.5625 * p * p + 0.984375


class _Glifos:
    """Rasteriza el texto por letras con contorno y sombra, en las posiciones del texto completo."""

    def __init__(self, spec: dict, txt: str | None = None):
        self.spec = spec
        self.txt = spec["texto"] if txt is None else txt
        self.size = spec["tamano"]
        self.font = ImageFont.truetype(spec["fuente"], self.size)
        self.stroke = spec["borde"]
        l, t, r, b = self.font.getbbox(self.txt or " ", stroke_width=self.stroke)
        self.l, self.t = l, t
        self.pad = self.size // 3
        self.W = r - l + 2 * self.pad
        self.H = b - t + 2 * self.pad

    def tile(self, ch: str, color=None, sombra=True) -> Image.Image:
        """Imagen RGBA del tamaño del lienzo base con un solo carácter en (0, 0)-relativo."""
        font, st, size = self.font, self.stroke, self.size
        l, t, r, b = font.getbbox(ch, stroke_width=st)
        pad = self.pad
        w, h = max(1, r - l) + 2 * pad, self.H
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ox, oy = pad - l, self.pad - self.t
        if self.spec["sombra"] and sombra:
            a = self.spec["sombra_alfa"]
            sh = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            ImageDraw.Draw(sh).text((ox + size // 18, oy + size // 14), ch, font=font, fill=(0, 0, 0, a),
                                    stroke_width=st, stroke_fill=(0, 0, 0, a))
            im.alpha_composite(sh.filter(ImageFilter.GaussianBlur(max(1, size // 18))))
        col = tuple(color or self.spec["color"]) + (255,)
        ImageDraw.Draw(im).text((ox, oy), ch, font=font, fill=col, stroke_width=st,
                                stroke_fill=tuple(self.spec["borde_color"]) + (255,))
        return im, l

    def x_de(self, k: int) -> float:
        """x (en el lienzo base) donde empieza el carácter k."""
        return self.pad - self.l + self.font.getlength(self.txt[:k])


def _lienzo(W, H):
    return Image.new("RGBA", (W, H), (0, 0, 0, 0))


# ====================================================================== texto avanzado letra por letra
# Si el spec trae resplandor, degradado, caja, varias líneas, alineación, interlineado o espaciado
# (engine.texto.usa_texto_avanzado), las animaciones se dibujan con el mismo estilo que el PNG estático
# (engine.texto._img_texto_av): caja -> sombra -> resplandor -> contorno -> relleno (color o degradado).
VERSION_TEXTO_AV_FX = "fxav1"   # parte de la clave de caché de estas secuencias (engine/texto.py)


def _disposicion(spec: dict, txt: str, font):
    """Posición de cada carácter de `txt` (con "\\n") como en engine.texto._mascaras. Devuelve
    (items, lienzo, M): items[k] = (car, x, y, ancho, linea); lienzo = (Wc, Hc) holgado."""
    size, stroke = spec["tamano"], spec["borde"]
    esp = float(spec.get("espaciado", 0) or 0)
    inter = float(spec.get("interlineado", 1.0) or 1.0)
    alin = spec.get("alineacion", "centro")
    lineas = txt.split("\n")
    asc, desc = font.getmetrics()
    lh = (asc + desc) * inter

    def ancho(ln):
        if not ln:
            return 0.0
        return font.getlength(ln) if not esp else sum(font.getlength(c) for c in ln) + esp * (len(ln) - 1)
    anchos = [ancho(ln) for ln in lineas]
    wmax = max(anchos) if anchos else 0
    M = 2 * size + 2 * stroke
    items = []
    for n, (ln, w) in enumerate(zip(lineas, anchos)):
        x0 = M + {"izquierda": 0.0, "derecha": wmax - w}.get(alin, (wmax - w) / 2)
        y = M + n * lh
        x = x0
        for i, c in enumerate(ln):
            if not esp:
                x = x0 + font.getlength(ln[:i])
            wc = font.getlength(c)
            items.append((c, x, y, wc, n))
            if esp:
                x += wc + esp
        fin = x0 + w
        if n < len(lineas) - 1:
            items.append(("\n", fin, y, 0.0, n))
    Wc = int(math.ceil(wmax + 2 * M))
    Hc = int(math.ceil(lh * (len(lineas) - 1) + asc + desc + 2 * M))
    return items, (Wc, Hc), M


def _estilizar(spec: dict, rell: Image.Image, silu: Image.Image, fondo_caja, degradado_rgb) -> Image.Image:
    """Compone el texto con el orden del PNG estático a partir de las máscaras de relleno y silueta."""
    from videostudio.engine.texto import _con_alfa
    size = spec["tamano"]
    img = Image.new("RGBA", silu.size, (0, 0, 0, 0))
    if fondo_caja is not None:
        img.alpha_composite(fondo_caja)
    if spec["sombra"]:
        a = spec["sombra_alfa"]
        m = Image.new("L", silu.size, 0)
        m.paste(silu, (size // 18, size // 14))
        m = m.point(lambda v: v * a // 255).filter(ImageFilter.GaussianBlur(size // 18))
        img.alpha_composite(_con_alfa((0, 0, 0), m))
    glow = spec.get("resplandor")
    if glow:
        m = silu.filter(ImageFilter.GaussianBlur(glow["radio"])) if glow["radio"] > 0 else silu
        capa = _con_alfa(glow["color"], m, glow["opacidad"])
        img.alpha_composite(capa)
        img.alpha_composite(capa)
    img.alpha_composite(_con_alfa(spec["borde_color"], silu))
    if degradado_rgb is not None:
        capa = degradado_rgb.convert("RGBA")
        capa.putalpha(rell)
        img.alpha_composite(capa)
    else:
        img.alpha_composite(_con_alfa(spec["color"], rell))
    return img


def _glitch_rgb(can: Image.Image, r2: random.Random, size: int) -> Image.Image:
    """RGB separado y franjas desplazadas (igual que la versión básica)."""
    W, H = can.size
    out = _lienzo(W, H)
    s = max(2, size // 22)
    r_, g_, b_, a_ = can.split()
    rojo = Image.merge("RGBA", (r_, Image.new("L", r_.size, 0), Image.new("L", r_.size, 0), a_))
    azul = Image.merge("RGBA", (Image.new("L", r_.size, 0), Image.new("L", r_.size, 0), b_, a_))
    out.alpha_composite(rojo, (s, 0))
    out.alpha_composite(azul, (0, 0), (s, 0))
    out.alpha_composite(can)
    for _ in range(3):
        y0 = r2.randint(0, H - 4)
        hh = r2.randint(3, max(4, H // 7))
        dx = r2.randint(-size // 4, size // 4)
        franja = out.crop((0, y0, W, min(H, y0 + hh)))
        out.paste((0, 0, 0, 0), (0, y0, W, min(H, y0 + hh)))
        out.alpha_composite(franja, (max(0, dx), y0), (max(0, -dx), 0))
    return out


def _numero_contado(txt: str, m, t: float, dur: float) -> tuple[str, float]:
    """Texto con el número contando desde 0 y el factor del 'pop' al llegar (compartido por ambos caminos)."""
    num_txt = m.group(0)
    sep_miles = "," if ("," in num_txt and not re.search(r",\d{1,2}$", num_txt)) else (
        "." if re.search(r"\.\d{3}(?!\d)", num_txt) and "," not in num_txt else "")
    limpio = num_txt.replace(sep_miles, "") if sep_miles else num_txt
    dec_sep = "," if sep_miles == "." else "."
    limpio = limpio.replace(",", ".")
    try:
        objetivo = float(limpio)
    except ValueError:
        objetivo = 0.0
    decs = len(limpio.split(".")[1]) if "." in limpio else 0
    tc = min(1.3, 0.7 * dur)
    v = objetivo * _ease_out(t / tc)
    s_num = f"{v:,.{decs}f}"
    if sep_miles != ",":
        s_num = s_num.replace(",", "§").replace(".", dec_sep).replace("§", sep_miles)
    pop = 1.0 + 0.18 * max(0.0, 1 - (t - tc) / 0.15) if t >= tc else 1.0
    return txt[:m.start()] + s_num + txt[m.end():], pop


def _generar_av(spec: dict, anim: str, dur: float, fps: int, carpeta: str) -> int:
    from videostudio.engine.texto import _con_alfa, _degradado, _img_texto_av
    nf = int(math.ceil(dur * fps)) + 1
    txt = spec["texto"]
    size, stroke = spec["tamano"], spec["borde"]
    font = ImageFont.truetype(spec["fuente"], size)
    items, (Wc, Hc), M = _disposicion(spec, txt, font)
    # silueta completa -> recuadro de tinta (misma geometría que el PNG estático, más el margen de la animación)
    silu_full = Image.new("L", (Wc, Hc), 0)
    ds = ImageDraw.Draw(silu_full)
    for c, x, y, _w, _n in items:
        if c not in (" ", "\n"):
            ds.text((x, y), c, font=font, fill=255, stroke_width=stroke, stroke_fill=255)
    bx0, by0, bx1, by1 = silu_full.getbbox() or (M, M, M + 1, M + 1)
    glow, caja = spec.get("resplandor"), spec.get("caja")
    pad = size // 3
    if glow:
        pad = max(pad, int(math.ceil(glow["radio"] * 2.5)) + size // 10)
    if caja:
        pad = max(pad, int(math.ceil(caja["relleno"])) + size // 10)
    mx, my = int(size * 0.35), int(size * 0.9 if anim == "caida" else size * 0.35)
    ox, oy = bx0 - pad - mx, by0 - pad - my                 # origen del recorte en el lienzo holgado
    W, H = (bx1 - bx0) + 2 * (pad + mx), (by1 - by0) + 2 * (pad + my)
    tinta = (pad + mx, pad + my, pad + mx + bx1 - bx0, pad + my + by1 - by0)
    fondo_caja = None
    if caja:
        r = caja["relleno"]
        m = Image.new("L", (W, H), 0)
        ImageDraw.Draw(m).rounded_rectangle((tinta[0] - r, tinta[1] - r, tinta[2] + r, tinta[3] + r),
                                            radius=caja["radio"], fill=int(round(255 * caja["opacidad"])))
        fondo_caja = _con_alfa(caja["color"], m)
    deg = _degradado((W, H), tinta, spec["degradado"]) if spec.get("degradado") else None
    color_acento = (255, 210, 63) if tuple(spec["color"]) == (255, 255, 255) else (255, 255, 255)
    num = re.search(r"\d[\d.,]*", txt)

    def componer(visibles):
        """visibles: [(k, dx, dy, alfa, car)] -> RGBA estilizado del tamaño (W, H)."""
        rell = Image.new("L", (W, H), 0)
        silu = Image.new("L", (W, H), 0)
        dr, dsil = ImageDraw.Draw(rell), ImageDraw.Draw(silu)
        for k, dx, dy, alfa, car in visibles:
            c = car or items[k][0]
            if c in (" ", "\n") or alfa <= 0:
                continue
            p = (items[k][1] - ox + dx, items[k][2] - oy + dy)
            v = int(round(255 * min(1.0, alfa)))
            dr.text(p, c, font=font, fill=v)
            dsil.text(p, c, font=font, fill=v, stroke_width=stroke, stroke_fill=v)
        return _estilizar(spec, rell, silu, fondo_caja, deg)

    todos = [(k, 0.0, 0.0, 1.0, None) for k in range(len(items))]
    fijo = None
    for f in range(nf):
        t = f / fps
        if anim == "maquina":
            rate = min(0.06, 0.6 * dur / max(1, len(items)))
            vis = min(len(items), int(t / rate) + 1)
            can = componer([(k, 0.0, 0.0, 1.0, None) for k in range(vis)])
            if (t < rate * len(items) + 0.1) or (int(t / 0.4) % 2 == 0):
                if vis < len(items) and items[vis][0] != "\n":
                    cx, cy = items[vis][1], items[vis][2]
                else:
                    c, x, y, w, _n = items[vis - 1]
                    cx, cy = (x if c == "\n" else x + w), y
                cx, cy = cx - ox + size * 0.04, cy - oy
                asc, desc = font.getmetrics()
                ImageDraw.Draw(can).rectangle((cx, cy + size * 0.1, cx + max(4, size * 0.09), cy + asc + desc * 0.5),
                                              fill=tuple(spec["color"]) + (230,))
        elif anim == "glitch_texto":
            deco = t < 0.35
            if not (deco or (t % 1.15) < 0.12):
                fijo = fijo or componer(todos)
                can = fijo.copy()
            else:
                r2 = random.Random(f * 7919 + 13)
                vis = []
                for k, it in enumerate(items):
                    ch = None
                    if deco and it[0] not in (" ", "\n") and r2.random() < max(0.0, 1 - t / 0.35):
                        ch = r2.choice(SIMBOLOS)
                    vis.append((k, 0.0, 0.0, 1.0, ch))
                can = _glitch_rgb(componer(vis), r2, size)
        elif anim == "contador" and num:
            nuevo, pop = _numero_contado(txt, num, t, dur)
            im = _img_texto_av({**spec, "texto": nuevo})
            if pop != 1.0:
                im = im.resize((int(im.width * pop), int(im.height * pop)), Image.LANCZOS)
            can = _lienzo(W, H)
            x, y = (W - im.width) // 2, (H - im.height) // 2
            can.alpha_composite(im, (max(0, x), max(0, y)), (max(0, -x), max(0, -y)))
        elif anim == "temblor":
            r2 = random.Random((f // 2) * 31 + 7)
            a = max(2, size * 0.035)
            can = componer([(k, r2.uniform(-a, a), r2.uniform(-a, a), 1.0, None) for k in range(len(items))])
        elif anim == "caida":
            vis = []
            for k in range(len(items)):
                tk = t - k * 0.045
                if tk > 0:
                    dy = -(1 - _rebote(tk / 0.5)) * (my + size * 0.3)
                    vis.append((k, 0.0, dy, min(1.0, tk / 0.08), None))
            can = componer(vis)
        else:
            fijo = fijo or componer(todos)
            can = fijo.copy()
            d = ImageDraw.Draw(can)
            if anim == "subrayado":
                p = _ease_out((t - 0.1) / 0.35)
                if p > 0:
                    gros = max(6, size // 8)
                    x0 = tinta[0]
                    x1 = x0 + (tinta[2] - tinta[0]) * p
                    y0 = tinta[3] + gros * 0.4
                    bd = max(2, gros // 4)
                    d.rectangle((x0 + gros * 0.4, y0 + gros * 0.5, x1 + gros * 0.4, y0 + gros * 1.5), fill=(0, 0, 0, 150))
                    d.rectangle((x0 - bd, y0 - bd, x1 + bd, y0 + gros + bd), fill=tuple(spec["borde_color"]) + (255,))
                    d.rectangle((x0, y0, x1, y0 + gros), fill=color_acento + (255,))
            elif anim == "marco":
                p = _ease_out(t / 0.55)
                gros = max(4, size // 14)
                x0, y0, x1, y1 = mx * 0.45, my * 0.45, W - mx * 0.45, H - my * 0.45
                L = (2 * (x1 - x0) + 2 * (y1 - y0)) * p
                for (ax, ay), (bx, by) in [((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)),
                                           ((x0, y1), (x0, y0))]:
                    if L <= 0:
                        break
                    ln = math.hypot(bx - ax, by - ay)
                    q = min(1.0, L / ln)
                    d.line((ax, ay, ax + (bx - ax) * q, ay + (by - ay) * q), fill=color_acento + (255,), width=gros)
                    L -= ln
        can.save(os.path.join(carpeta, f"f_{f:05d}.png"), compress_level=1)
    return nf


def generar(spec: dict, anim: str, dur: float, fps: int, carpeta: str):
    """Escribe carpeta/f_%05d.png. Devuelve el patrón. Con estilo avanzado (resplandor, degradado, caja, varias
    líneas, alineación, interlineado o espaciado) usa `_generar_av`; si no, el dibujo básico de siempre."""
    os.makedirs(carpeta, exist_ok=True)
    from videostudio.engine.texto import usa_texto_avanzado
    if usa_texto_avanzado(spec):
        nf = _generar_av(spec, anim, dur, fps, carpeta)
        with open(os.path.join(carpeta, "listo.txt"), "w") as fh:
            fh.write(str(nf))
        return os.path.join(carpeta, "f_%05d.png")
    nf = int(math.ceil(dur * fps)) + 1
    txt = spec["texto"]
    g = _Glifos(spec)
    size = g.size
    mx, my = int(size * 0.35), int(size * 0.9 if anim == "caida" else size * 0.35)
    W, H = g.W + 2 * mx, g.H + 2 * my
    tiles = {}

    def tile(ch, color=None, sombra=True):
        k = (ch, tuple(color) if color else None, sombra)
        if k not in tiles:
            tiles[k] = g.tile(ch, color, sombra)
        return tiles[k]

    def pegar(can, k, dx=0.0, dy=0.0, alfa=1.0, ch=None, color=None):
        c = txt[k] if ch is None else ch
        if c == " ":
            return
        im, l = tile(c, color)
        if alfa < 1:
            im = im.copy()
            im.putalpha(im.getchannel("A").point(lambda v: int(v * alfa)))
        x = int(round(mx + g.x_de(k) + l - g.pad + dx))
        y = int(round(my + dy))
        can.alpha_composite(im, (max(0, x), max(0, y)), (max(0, -x), max(0, -y)))

    def completo(can, dx=0, dy=0):
        for k in range(len(txt)):
            pegar(can, k, dx, dy)

    color_acento = (255, 210, 63) if tuple(spec["color"]) == (255, 255, 255) else (255, 255, 255)
    # contador: número en el texto
    m = re.search(r"\d[\d.,]*", txt)
    for f in range(nf):
        t = f / fps
        can = _lienzo(W, H)
        if anim == "maquina":
            rate = min(0.06, 0.6 * dur / max(1, len(txt)))
            vis = min(len(txt), int(t / rate) + 1)
            for k in range(vis):
                pegar(can, k)
            if (t < rate * len(txt) + 0.1) or (int(t / 0.4) % 2 == 0):
                cx = mx + g.x_de(vis) + size * 0.04
                d = ImageDraw.Draw(can)
                d.rectangle((cx, my + g.pad * 0.9, cx + max(4, size * 0.09), my + g.H - g.pad * 0.9),
                            fill=tuple(spec["color"]) + (230,))
        elif anim == "glitch_texto":
            deco = t < 0.35
            rafaga = deco or (t % 1.15) < 0.12
            if not rafaga:
                completo(can)
            else:
                r2 = random.Random(f * 7919 + 13)
                base = _lienzo(W, H)
                for k in range(len(txt)):
                    ch = txt[k]
                    if deco and ch != " " and r2.random() < max(0.0, 1 - t / 0.35):
                        ch = r2.choice(SIMBOLOS)
                    im_ch = ch if ch != txt[k] else None
                    pegar(base, k, ch=im_ch or txt[k])
                s = max(2, size // 22)
                r_, g_, b_, a_ = base.split()
                rojo = Image.merge("RGBA", (r_, Image.new("L", r_.size, 0), Image.new("L", r_.size, 0), a_))
                azul = Image.merge("RGBA", (Image.new("L", r_.size, 0), Image.new("L", r_.size, 0), b_, a_))
                can.alpha_composite(rojo, (s, 0))
                can.alpha_composite(azul, (0, 0), (s, 0))
                can.alpha_composite(base)
                # franjas desplazadas
                for _ in range(3):
                    y0 = r2.randint(0, H - 4)
                    hh = r2.randint(3, max(4, H // 7))
                    dx = r2.randint(-size // 4, size // 4)
                    franja = can.crop((0, y0, W, min(H, y0 + hh)))
                    can.paste((0, 0, 0, 0), (0, y0, W, min(H, y0 + hh)))
                    can.alpha_composite(franja, (max(0, dx), y0), (max(0, -dx), 0))
        elif anim == "contador" and m:
            num_txt = m.group(0)
            sep_miles = "," if ("," in num_txt and not re.search(r",\d{1,2}$", num_txt)) else (
                "." if re.search(r"\.\d{3}(?!\d)", num_txt) and "," not in num_txt else "")
            limpio = num_txt.replace(sep_miles, "") if sep_miles else num_txt
            dec_sep = "," if sep_miles == "." else "."
            limpio = limpio.replace(",", ".")
            try:
                objetivo = float(limpio)
            except ValueError:
                objetivo = 0.0
            decs = len(limpio.split(".")[1]) if "." in limpio else 0
            tc = min(1.3, 0.7 * dur)
            v = objetivo * _ease_out(t / tc)
            s_num = f"{v:,.{decs}f}"
            if sep_miles != ",":
                s_num = s_num.replace(",", "§").replace(".", dec_sep).replace("§", sep_miles)
            nuevo = txt[:m.start()] + s_num + txt[m.end():]
            g2 = _Glifos(spec, nuevo)
            pop = 1.0 + 0.18 * max(0.0, 1 - (t - tc) / 0.15) if t >= tc else 1.0
            im = Image.new("RGBA", (g2.W, g2.H), (0, 0, 0, 0))
            for k, ch in enumerate(nuevo):
                if ch == " ":
                    continue
                ti, l = g2.tile(ch)
                im.alpha_composite(ti, (int(g2.x_de(k) + l - g2.pad), 0))
            if pop != 1.0:
                im = im.resize((int(im.width * pop), int(im.height * pop)), Image.LANCZOS)
            x = (W - im.width) // 2
            y = (H - im.height) // 2
            can.alpha_composite(im, (max(0, x), max(0, y)), (max(0, -x), max(0, -y)))
        elif anim == "temblor":
            r2 = random.Random((f // 2) * 31 + 7)
            a = max(2, size * 0.035)
            for k in range(len(txt)):
                pegar(can, k, r2.uniform(-a, a), r2.uniform(-a, a))
        elif anim == "caida":
            for k in range(len(txt)):
                tk = t - k * 0.045
                if tk <= 0:
                    continue
                p = tk / 0.5
                dy = -(1 - _rebote(p)) * (my + size * 0.3)
                pegar(can, k, 0, dy, alfa=min(1.0, tk / 0.08))
        elif anim == "subrayado":
            completo(can)
            p = _ease_out((t - 0.1) / 0.35)
            if p > 0:
                d = ImageDraw.Draw(can)
                gros = max(6, size // 8)
                x0 = mx + g.pad * 0.8
                x1 = x0 + (g.W - 1.6 * g.pad) * p
                y0 = my + g.H - g.pad * 1.1
                bd = max(2, gros // 4)
                d.rectangle((x0 + gros * 0.4, y0 + gros * 0.5, x1 + gros * 0.4, y0 + gros * 1.5), fill=(0, 0, 0, 150))
                d.rectangle((x0 - bd, y0 - bd, x1 + bd, y0 + gros + bd), fill=tuple(spec["borde_color"]) + (255,))
                d.rectangle((x0, y0, x1, y0 + gros), fill=color_acento + (255,))
        elif anim == "marco":
            completo(can)
            p = _ease_out(t / 0.55)
            d = ImageDraw.Draw(can)
            gros = max(4, size // 14)
            x0, y0 = mx * 0.45, my * 0.45
            x1, y1 = W - mx * 0.45, H - my * 0.45
            per = 2 * (x1 - x0) + 2 * (y1 - y0)
            L = per * p
            segs = [((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))]
            for (ax, ay), (bx, by) in segs:
                ln = math.hypot(bx - ax, by - ay)
                if L <= 0:
                    break
                q = min(1.0, L / ln)
                d.line((ax, ay, ax + (bx - ax) * q, ay + (by - ay) * q), fill=color_acento + (255,), width=gros)
                L -= ln
        else:
            completo(can)
        can.save(os.path.join(carpeta, f"f_{f:05d}.png"), compress_level=1)
    with open(os.path.join(carpeta, "listo.txt"), "w") as fh:
        fh.write(str(nf))
    return os.path.join(carpeta, "f_%05d.png")
