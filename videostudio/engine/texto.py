# -*- coding: utf-8 -*-
"""PNG de overlays con Pillow: texto cinético (contorno + sombra difusa), imágenes redimensionadas y resplandor.

Además (30-sep-2026):
  * Texto avanzado (`_img_texto_av`): resplandor (glow), varias líneas con alineación e interlineado, espaciado
    entre letras, relleno en degradado y caja de fondo. Solo se usa si el spec trae alguno de esos campos o el
    texto tiene "\\n"; los demás textos siguen con `_img_texto` (mismo PNG y misma clave de caché).
  * Transformación estática (`spec["tf"]`: escala, opacidad, rotación) aplicada al PNG.
  * Keyframes (`spec["kf"]`): secuencia PNG (f_%05d.png) del tamaño del recuadro que envuelve todo el
    movimiento, con la animación de entrada/salida horneada con las mismas curvas que final.py.
"""
from __future__ import annotations

import json
import math
import os

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from .cache import Cache, clave, id_archivo

VERSION_TEXTO_AV = "txav1"   # súbelo si cambia el dibujo del texto avanzado
VERSION_KF = "kf1"           # súbelo si cambia el dibujo de las secuencias con keyframes
CAMPOS_AVANZADOS = ("resplandor", "alineacion", "interlineado", "espaciado", "degradado", "caja", "resaltar")
ANIMS_CLASICAS = ("fade", "punch", "slam", "slide", "ninguna")


# ====================================================================== texto clásico (sin cambios)
def _img_texto(spec: dict) -> Image.Image:
    txt, size = spec["texto"], spec["tamano"]
    font = ImageFont.truetype(spec["fuente"], size)
    stroke = spec["borde"]
    l, t, r, b = font.getbbox(txt, stroke_width=stroke)
    pad = size // 3
    W_, H_ = r - l + 2 * pad, b - t + 2 * pad
    img = Image.new("RGBA", (W_, H_), (0, 0, 0, 0))
    if spec["sombra"]:
        a = spec["sombra_alfa"]
        sh = Image.new("RGBA", (W_, H_), (0, 0, 0, 0))
        ImageDraw.Draw(sh).text((pad - l + size // 18, pad - t + size // 14), txt, font=font,
                                fill=(0, 0, 0, a), stroke_width=stroke, stroke_fill=(0, 0, 0, a))
        sh = sh.filter(ImageFilter.GaussianBlur(size // 18))
        img.alpha_composite(sh)
    ImageDraw.Draw(img).text((pad - l, pad - t), txt, font=font, fill=tuple(spec["color"]) + (255,),
                             stroke_width=stroke, stroke_fill=tuple(spec["borde_color"]) + (255,))
    return img


def usa_texto_avanzado(spec: dict) -> bool:
    return any(k in spec for k in CAMPOS_AVANZADOS) or "\n" in spec.get("texto", "")


# ====================================================================== texto avanzado
def _mascaras(spec: dict, solo_palabra: int | None = None):
    """Máscaras "L" de relleno y de silueta (relleno + contorno) en un lienzo holgado. Devuelve
    (relleno, silueta, bbox_tinta). Con `solo_palabra` = k dibuja solo la palabra k (contando en todas las líneas)
    en su lugar exacto: máscara del resaltado de la palabra activa."""
    size, stroke = spec["tamano"], spec["borde"]
    font = ImageFont.truetype(spec["fuente"], size)
    esp = float(spec.get("espaciado", 0) or 0)
    inter = float(spec.get("interlineado", 1.0) or 1.0)
    alin = spec.get("alineacion", "centro")
    lineas = spec["texto"].split("\n")
    asc, desc = font.getmetrics()
    lh = (asc + desc) * inter

    def ancho(ln):
        if not ln:
            return 0.0
        if not esp:
            return font.getlength(ln)
        return sum(font.getlength(c) for c in ln) + esp * (len(ln) - 1)
    anchos = [ancho(ln) for ln in lineas]
    wmax = max(anchos) if anchos else 0
    M = 2 * size + 2 * stroke
    Wc = int(math.ceil(wmax + 2 * M))
    Hc = int(math.ceil(lh * (len(lineas) - 1) + asc + desc + 2 * M))
    rell = Image.new("L", (Wc, Hc), 0)
    silu = Image.new("L", (Wc, Hc), 0)
    dr, ds = ImageDraw.Draw(rell), ImageDraw.Draw(silu)
    n_pal = 0
    for k, (ln, w) in enumerate(zip(lineas, anchos)):
        if not ln:
            continue
        x = M + {"izquierda": 0.0, "derecha": wmax - w}.get(alin, (wmax - w) / 2)
        y = M + k * lh
        if solo_palabra is not None:
            pals = ln.split(" ")
            for j, p in enumerate(pals):
                if p and n_pal == solo_palabra:
                    x1 = x + ancho(" ".join(pals[:j]) + (" " if j else ""))
                    if esp and j:
                        x1 += esp
                    if not esp:
                        dr.text((x1, y), p, font=font, fill=255)
                    else:
                        for c in p:
                            dr.text((x1, y), c, font=font, fill=255)
                            x1 += font.getlength(c) + esp
                if p:
                    n_pal += 1
            continue
        if not esp:
            dr.text((x, y), ln, font=font, fill=255)
            ds.text((x, y), ln, font=font, fill=255, stroke_width=stroke, stroke_fill=255)
            continue
        for c in ln:
            dr.text((x, y), c, font=font, fill=255)
            ds.text((x, y), c, font=font, fill=255, stroke_width=stroke, stroke_fill=255)
            x += font.getlength(c) + esp
    bbox = silu.getbbox() or (M, M, M + 1, M + 1)
    return rell, silu, bbox


def _degradado(tam, caja, d: dict) -> Image.Image:
    """Imagen RGB con un degradado lineal de d['desde'] a d['hasta'] con el ángulo dado, a lo largo de `caja`."""
    import numpy as np
    W_, H_ = tam
    x0, y0, x1, y1 = caja
    a = math.radians(float(d.get("angulo", 90)))
    dx, dy = math.cos(a), math.sin(a)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    L = abs((x1 - x0) * dx) + abs((y1 - y0) * dy) or 1.0
    xs = np.arange(W_, dtype=np.float32)[None, :]
    ys = np.arange(H_, dtype=np.float32)[:, None]
    p = np.clip(((xs - cx) * dx + (ys - cy) * dy) / L + 0.5, 0, 1)[..., None]
    c0 = np.array(d["desde"], dtype=np.float32)
    c1 = np.array(d["hasta"], dtype=np.float32)
    return Image.fromarray((c0 + (c1 - c0) * p).round().astype(np.uint8), "RGB")


def _con_alfa(color, mascara: Image.Image, factor: float = 1.0) -> Image.Image:
    capa = Image.new("RGBA", mascara.size, tuple(color) + (0,))
    capa.putalpha(mascara if factor >= 1 else mascara.point(lambda v: int(v * factor)))
    return capa


def _img_texto_av(spec: dict) -> Image.Image:
    size = spec["tamano"]
    rell, silu, (bx0, by0, bx1, by1) = _mascaras(spec)
    glow = spec.get("resplandor")
    caja = spec.get("caja")
    pad = size // 3
    if glow:
        pad = max(pad, int(math.ceil(glow["radio"] * 2.5)) + size // 10)
    if caja:
        pad = max(pad, int(math.ceil(caja["relleno"])) + size // 10)
    crop = (bx0 - pad, by0 - pad, bx1 + pad, by1 + pad)
    rell, silu = rell.crop(crop), silu.crop(crop)
    W_, H_ = silu.size
    tinta = (pad, pad, pad + bx1 - bx0, pad + by1 - by0)
    img = Image.new("RGBA", (W_, H_), (0, 0, 0, 0))
    if caja:                                                    # caja -> sombra -> resplandor -> contorno -> relleno
        r = caja["relleno"]
        m = Image.new("L", (W_, H_), 0)
        ImageDraw.Draw(m).rounded_rectangle((tinta[0] - r, tinta[1] - r, tinta[2] + r, tinta[3] + r),
                                            radius=caja["radio"], fill=int(round(255 * caja["opacidad"])))
        img.alpha_composite(_con_alfa(caja["color"], m))
    if spec["sombra"]:
        a = spec["sombra_alfa"]
        m = Image.new("L", (W_, H_), 0)
        m.paste(silu, (size // 18, size // 14))
        m = m.point(lambda v: v * a // 255).filter(ImageFilter.GaussianBlur(size // 18))
        img.alpha_composite(_con_alfa((0, 0, 0), m))
    if glow:
        m = silu.filter(ImageFilter.GaussianBlur(glow["radio"])) if glow["radio"] > 0 else silu
        capa = _con_alfa(glow["color"], m, glow["opacidad"])
        img.alpha_composite(capa)
        img.alpha_composite(capa)                               # dos pasadas: que se note
    img.alpha_composite(_con_alfa(spec["borde_color"], silu))
    if spec.get("degradado"):
        rgb = _degradado((W_, H_), tinta, spec["degradado"])
        capa = rgb.convert("RGBA")
        capa.putalpha(rell)
        img.alpha_composite(capa)
    else:
        img.alpha_composite(_con_alfa(spec["color"], rell))
    res = spec.get("resaltar")
    if res:                                                     # palabra activa (texto tipo reels)
        m, _, _ = _mascaras(spec, int(res.get("palabra", 0)))
        m = ImageChops.multiply(m.crop(crop), rell)
        img.alpha_composite(_con_alfa(res["color"], m))
    return img


# ====================================================================== imagen y resplandor
def _img_imagen(spec: dict) -> Image.Image:
    im = Image.open(spec["imagen"]).convert("RGBA")
    w = spec.get("ancho")
    if w:
        h = round(im.height * w / im.width)
        im = im.resize((w, h), Image.LANCZOS)
    return im


def _img_resplandor(spec: dict) -> Image.Image:
    gw, gh = spec["ancho"], spec["alto"]
    g = Image.new("L", (gw, gh), 0)
    ImageDraw.Draw(g).ellipse((spec["margen_x"], spec["margen_y"], gw - spec["margen_x"], gh - spec["margen_y"]),
                              fill=255)
    g = g.filter(ImageFilter.GaussianBlur(spec["desenfoque"]))
    glow = Image.new("RGBA", (gw, gh), (255, 255, 255, 0))
    op = spec["opacidad"]
    glow.putalpha(g.point(lambda v: int(v * op)))
    return glow


def imagen_base(tipo: str, spec: dict) -> Image.Image:
    """El overlay sin transformación (sin tf ni kf)."""
    if tipo == "texto":
        return _img_texto_av(spec) if usa_texto_avanzado(spec) else _img_texto(spec)
    if tipo == "imagen":
        return _img_imagen(spec)
    return _img_resplandor(spec)


# compatibilidad: funciones que escriben el archivo (las usaban otros módulos)
def _texto(spec: dict, out: str):
    imagen_base("texto", spec).save(out)


def _imagen(spec: dict, out: str):
    _img_imagen(spec).save(out)


def _resplandor(spec: dict, out: str):
    _img_resplandor(spec).save(out)


def medir(tipo: str, spec: dict) -> tuple[int, int]:
    """Tamaño (w, h) del PNG base del overlay (sin transformación)."""
    if tipo == "resplandor":
        return int(spec["ancho"]), int(spec["alto"])
    if tipo == "imagen":
        with Image.open(spec["imagen"]) as im:
            w0, h0 = im.size
        w = spec.get("ancho")
        return (int(w), int(round(h0 * w / w0))) if w else (w0, h0)
    return imagen_base(tipo, spec).size


# ====================================================================== transformaciones
def _opacar(im: Image.Image, a: float) -> Image.Image:
    if a >= 0.999:
        return im
    im = im.copy()
    im.putalpha(im.getchannel("A").point(lambda v: int(v * a + 0.5)))
    return im


def transformar(im: Image.Image, escala: float = 1.0, opacidad: float = 1.0, rotacion: float = 0.0,
                rapido: bool = False) -> Image.Image:
    """Escala (centro fijo), rotación horaria con expand y opacidad. `rapido`: una sola transformación afín
    bilineal (secuencias con keyframes)."""
    if rapido and abs(rotacion) > 1e-9:
        a = math.radians(rotacion)
        c, sn = math.cos(a), math.sin(a)
        ow, oh = _caja_rotada(im.width * escala, im.height * escala, rotacion)
        ow, oh = max(1, int(math.ceil(ow))), max(1, int(math.ceil(oh)))
        cix, ciy, cox, coy = im.width / 2, im.height / 2, ow / 2, oh / 2
        A, B, D, E = c / escala, sn / escala, -sn / escala, c / escala
        im = im.transform((ow, oh), Image.AFFINE, (A, B, cix - A * cox - B * coy, D, E, ciy - D * cox - E * coy),
                          resample=Image.BILINEAR)
        return _opacar(im, opacidad)
    if abs(escala - 1.0) > 1e-9:
        w, h = max(1, int(round(im.width * escala))), max(1, int(round(im.height * escala)))
        im = im.resize((w, h), Image.BICUBIC if rapido else Image.LANCZOS)
    if abs(rotacion) > 1e-9:
        im = im.rotate(-rotacion, resample=Image.BICUBIC, expand=True)
    return _opacar(im, opacidad)


def _caja_rotada(w: float, h: float, rot: float) -> tuple[float, float]:
    a = math.radians(rot)
    c, s = abs(math.cos(a)), abs(math.sin(a))
    return w * c + h * s, w * s + h * c


# ====================================================================== keyframes
def anim_estado(anim: str, t: float, dur: float, W: float) -> tuple[float, float, float]:
    """(escala, alfa, dx) de la anim de entrada/salida en t (s desde t_in), igual que final.py. Las anims de
    texto letra por letra se tratan como fade."""
    if anim == "ninguna":
        return 1.0, 1.0, 0.0
    if anim not in ANIMS_CLASICAS:
        anim = "fade"
    s, dx = 1.0, 0.0
    if anim == "punch":
        s = 1 + 0.45 * max(0.0, 1 - t / 0.14) ** 2
    elif anim == "slam":
        s = 1 + 1.1 * max(0.0, 1 - t / 0.18) ** 3
    elif anim == "slide":
        dx = round(700 * W / 1920, 3) * max(0.0, 1 - t / 0.25) ** 3
    fi = 0.06 if anim in ("punch", "slam") else 0.35
    fin = 0.35 if anim == "fade" else 0.12
    a = min(1.0, max(0.0, t / fi))
    st = max(0.0, dur - fin)
    if t > st:
        a *= min(1.0, max(0.0, 1 - (t - st) / fin))
    return s, a, dx


def n_cuadros_kf(k: dict) -> int:
    return max(1, int(math.ceil(k["dur"] * k["fps"] - 1e-6)))


def estado_kf(k: dict, f: int) -> tuple[float, float, float, float, float]:
    """(cx, cy, escala, opacidad, rotacion) del cuadro f de la secuencia."""
    from .plan import interpolar
    t = f / k["fps"]
    kfs = k["keyframes"]
    s_a, a_a, dx_a = anim_estado(k["anim"], t, k["dur"], k["lienzo"][0])
    cx = k["centro"][0] + interpolar(kfs, "dx", t, 0.0) + dx_a
    cy = k["centro"][1] + interpolar(kfs, "dy", t, 0.0)
    s = interpolar(kfs, "escala", t, k["escala"]) * s_a
    op = min(1.0, max(0.0, interpolar(kfs, "opacidad", t, k["opacidad"]))) * a_a
    rot = interpolar(kfs, "rotacion", t, k["rotacion"])
    return cx, cy, max(1e-3, s), op, rot


def recuadro_kf(k: dict, w0: float, h0: float) -> list:
    """[x0, y0, x1, y1] enteros: unión de los rectángulos transformados de todos los cuadros, recortada al
    cuadro de salida (lienzo)."""
    W, H = k["lienzo"]
    x0 = y0 = math.inf
    x1 = y1 = -math.inf
    for f in range(n_cuadros_kf(k)):
        cx, cy, s, op, rot = estado_kf(k, f)
        w, h = _caja_rotada(w0 * s, h0 * s, rot)
        x0, y0 = min(x0, cx - w / 2), min(y0, cy - h / 2)
        x1, y1 = max(x1, cx + w / 2), max(y1, cy + h / 2)
    x0, y0 = max(0, int(math.floor(x0)) - 2), max(0, int(math.floor(y0)) - 2)
    x1, y1 = min(int(W), int(math.ceil(x1)) + 2), min(int(H), int(math.ceil(y1)) + 2)
    if x1 - x0 < 2:
        x1 = x0 + 2
    if y1 - y0 < 2:
        y1 = y0 + 2
    return [x0, y0, x1, y1]


def generar_kf(tipo: str, spec: dict, carpeta: str) -> dict:
    """Escribe carpeta/f_%05d.png + listo.txt (json con n y recuadro). Devuelve ese json."""
    os.makedirs(carpeta, exist_ok=True)
    k = spec["kf"]
    base = imagen_base(tipo, {c: v for c, v in spec.items() if c != "kf"})
    rec = recuadro_kf(k, *base.size)
    x0, y0, x1, y1 = rec
    n = n_cuadros_kf(k)
    # cuadros únicos (los idénticos al anterior se copian) dibujados en paralelo: Pillow suelta el GIL
    unicos, copias, previo = [], [], None
    for f in range(n):
        est = estado_kf(k, f)
        firma = (round(est[0], 2), round(est[1], 2), round(est[2], 4), round(est[3], 3), round(est[4], 3))
        if firma == previo:
            copias.append((f, unicos[-1][0]))
        else:
            unicos.append((f, est))
        previo = firma

    def dibujar(item):
        f, (cx, cy, s, op, rot) = item
        lienzo = Image.new("RGBA", (x1 - x0, y1 - y0), (0, 0, 0, 0))
        if op > 0.002:
            im = transformar(base, s, op, rot, rapido=True)
            px, py = int(round(cx - im.width / 2 - x0)), int(round(cy - im.height / 2 - y0))
            lienzo.alpha_composite(im, (max(0, px), max(0, py)), (max(0, -px), max(0, -py)))
        lienzo.save(os.path.join(carpeta, f"f_{f:05d}.png"), compress_level=1)

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=max(1, min(8, (os.cpu_count() or 4)))) as ex:
        list(ex.map(dibujar, unicos))
    import shutil
    for f, origen in copias:
        shutil.copyfile(os.path.join(carpeta, f"f_{origen:05d}.png"), os.path.join(carpeta, f"f_{f:05d}.png"))
    info = {"n": n, "recuadro": rec}
    with open(os.path.join(carpeta, "listo.txt"), "w", encoding="utf-8") as fh:
        json.dump(info, fh)
    return info


# ====================================================================== entrada del motor
def png_overlay(ov, cache: Cache, fps: int = 30) -> tuple[str, bool]:
    """Devuelve (ruta_png, reusado).

    Con `anim` de texto animado (maquina, glitch_texto, contador, temblor, caida, subrayado, marco; ver
    videostudio/efectos/texto_fx.py) devuelve el patrón de una secuencia PNG (`.../f_%05d.png`) que la pasada
    final lee igual que un PNG estático con `-loop 1 -framerate fps`. Con keyframes (`spec["kf"]`) también
    devuelve una secuencia, y ajusta ov.x/ov.y al centro del recuadro real. Una `escena` animada
    (videostudio/animacion) se renderiza con el runtime JS en un navegador headless: secuencia de cuadro completo
    cacheada por hash de la escena."""
    if ov.tipo == "escena":
        from videostudio.animacion.render import secuencia_overlay
        return secuencia_overlay(ov.spec, cache.raiz)
    extra = []
    if ov.tipo == "texto":
        extra = [id_archivo(ov.spec["fuente"])]
    elif ov.tipo == "imagen":
        extra = [id_archivo(ov.spec["imagen"])]
    if "kf" in ov.spec:
        k = clave("pngkf", ov.tipo, ov.spec, extra, VERSION_KF,
                  VERSION_TEXTO_AV if ov.tipo == "texto" and usa_texto_avanzado(ov.spec) else None)
        carpeta = os.path.join(cache.raiz, "png", f"{k}_kf")
        patron = os.path.join(carpeta, "f_%05d.png")
        listo = os.path.join(carpeta, "listo.txt")
        info, hit = None, False
        if os.path.exists(listo):
            try:
                with open(listo, encoding="utf-8") as fh:
                    info = json.load(fh)
                hit = True
            except (OSError, ValueError):
                info = None
        if info is None:
            info = generar_kf(ov.tipo, ov.spec, carpeta)
        x0, y0, x1, y1 = info["recuadro"]
        ov.x, ov.y = (x0 + x1) / 2, (y0 + y1) / 2
        return patron, hit
    if ov.tipo == "texto" and ov.anim not in ANIMS_CLASICAS:
        from videostudio.efectos.texto_fx import ANIMS_TEXTO, VERSION_TEXTO, VERSION_TEXTO_AV_FX, generar
        if ov.anim in ANIMS_TEXTO:
            dur = round(ov.t_out - ov.t_in, 4)
            if usa_texto_avanzado(ov.spec):   # estilo avanzado letra por letra: clave propia (las básicas no cambian)
                k = clave("pngseq", ov.anim, ov.spec, [id_archivo(ov.spec["fuente"])], dur, fps, VERSION_TEXTO,
                          VERSION_TEXTO_AV_FX)
            else:
                k = clave("pngseq", ov.anim, ov.spec, [id_archivo(ov.spec["fuente"])], dur, fps, VERSION_TEXTO)
            carpeta = os.path.join(cache.raiz, "png", f"{k}_seq")
            patron = os.path.join(carpeta, "f_%05d.png")
            if os.path.exists(os.path.join(carpeta, "listo.txt")):
                return patron, True
            generar(ov.spec, ov.anim, dur, fps, carpeta)
            return patron, False
    if ov.tipo == "texto" and usa_texto_avanzado(ov.spec):
        k = clave("png", ov.tipo, ov.spec, extra, VERSION_TEXTO_AV)
    else:
        k = clave("png", ov.tipo, ov.spec, extra)          # clave de siempre
    out = cache.ruta("png", k, ".png")
    if os.path.exists(out):
        return out, True
    tmp = Cache.tmp_de(out)
    base = imagen_base(ov.tipo, {c: v for c, v in ov.spec.items() if c != "tf"})
    tf = ov.spec.get("tf")
    if tf:
        base = transformar(base, tf.get("escala", 1.0), tf.get("opacidad", 1.0), tf.get("rotacion", 0.0))
    base.save(tmp)
    Cache.publicar(tmp, out)
    return out, False
