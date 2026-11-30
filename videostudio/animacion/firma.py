# -*- coding: utf-8 -*-
"""Firmas animadas: imagen (PNG/JPG escaneado o foto), texto manuscrito o SVG → trazos vectoriales ordenados.

Imagen: normaliza el fondo (papel con sombras) → binariza (Otsu) → limpia → esqueletiza (scikit-image) →
recorre el grafo del esqueleto (extremos y cruces) → une tramos por continuidad de dirección → ordena de
izquierda a derecha y por cercanía → suaviza y simplifica (RDP). Cada punto lleva el grosor local del trazo
(transformada de distancia), así el actor "firma" dibuja con la presión aproximada del original.

    from videostudio.animacion import firma
    datos = firma.desde_imagen("firma.jpg")     # {"formato", "ancho", "alto", "trazos": [[[x, y, grosor], …], …]}
"""
from __future__ import annotations

import io
import math
import os
import re

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

FORMATO = "deveyes/firma@1"
FUENTES_MANUSCRITAS = ["segoesc.ttf", "Inkfree.ttf", "LHANDW.TTF", "BRUSHSCI.TTF", "segoepr.ttf"]
V8 = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]


# ------------------------------------------------------------------ binarización
def _gris(im: Image.Image) -> np.ndarray:
    im = ImageOps.exif_transpose(im)
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        fondo = Image.new("RGBA", im.size, (255, 255, 255, 255))
        im = Image.alpha_composite(fondo, im)
    return np.asarray(im.convert("L"), dtype=np.float32)


def binarizar(gris: np.ndarray, umbral: float | None = None) -> np.ndarray:
    """True = tinta. Divide por el fondo estimado (cierre morfológico grande) para quitar sombras y viñeteo."""
    import cv2
    k = max(15, (min(gris.shape) // 12) | 1)
    fondo = cv2.morphologyEx(gris, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    fondo = cv2.GaussianBlur(fondo, (0, 0), k / 4)
    norm = np.clip(gris / np.maximum(fondo, 1), 0, 1)
    norm = cv2.GaussianBlur(norm, (0, 0), 0.8)
    if umbral is None:
        try:
            from skimage.filters import threshold_otsu
            umbral = float(threshold_otsu(norm))
        except ImportError:        # sin scikit-image: Otsu de OpenCV (mismo criterio, en 8 bits)
            u8 = np.clip(norm * 255, 0, 255).astype(np.uint8)
            umbral = float(cv2.threshold(u8, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[0]) / 255
        except ValueError:
            umbral = 0.6
        umbral = min(umbral, 0.82)          # papel limpio: Otsu se va muy arriba
    return norm < umbral


def _quitar_chicos(mask: np.ndarray, min_area: int) -> np.ndarray:
    import cv2
    n, lab, st, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    ok = np.zeros(n, bool)
    ok[1:] = st[1:, cv2.CC_STAT_AREA] >= min_area
    return ok[lab]


def limpiar(tinta: np.ndarray, min_area: int = 24) -> np.ndarray:
    """Quita motas (componentes chicos) y rellena huequitos dentro del trazo."""
    tinta = _quitar_chicos(tinta, min_area)
    huecos = ~tinta & ~_quitar_chicos(~tinta, 13)
    return tinta | huecos


# ------------------------------------------------------------------ grafo del esqueleto
def _vecinos(sk, y, x):
    H, W = sk.shape
    for dy, dx in V8:
        yy, xx = y + dy, x + dx
        if 0 <= yy < H and 0 <= xx < W and sk[yy, xx]:
            yield yy, xx


def _tramos(sk: np.ndarray) -> list[list[tuple[int, int]]]:
    """Descompone el esqueleto en tramos entre nodos (extremos o cruces) + ciclos sueltos."""
    pix = set(zip(*np.nonzero(sk)))
    grado = {p: sum(1 for _ in _vecinos(sk, *p)) for p in pix}
    nodos = {p for p, g in grado.items() if g != 2}
    usados = set()   # aristas (p, q) ya recorridas
    tramos = []

    def caminar(a, b):
        camino = [a, b]
        usados.add((a, b)); usados.add((b, a))
        prev, cur = a, b
        while cur not in nodos:
            sig = None
            for q in _vecinos(sk, *cur):
                if q != prev and (cur, q) not in usados:
                    sig = q
                    break
            if sig is None:
                break
            usados.add((cur, sig)); usados.add((sig, cur))
            camino.append(sig)
            prev, cur = cur, sig
        return camino

    for n in sorted(nodos, key=lambda p: (p[1], p[0])):
        for q in _vecinos(sk, *n):
            if (n, q) not in usados:
                tramos.append(caminar(n, q))
    for p in sorted(pix - nodos, key=lambda p: (p[1], p[0])):   # ciclos (todos de grado 2)
        for q in _vecinos(sk, *p):
            if (p, q) not in usados:
                c = caminar(p, q)
                if len(c) > 2:
                    tramos.append(c)
    return tramos


def _dir(camino, desde_inicio=True, n=6):
    pts = camino[:n + 1] if desde_inicio else camino[::-1][:n + 1]
    (y0, x0), (y1, x1) = pts[0], pts[-1]
    return math.atan2(y1 - y0, x1 - x0)


def _unir(tramos, max_giro=math.radians(65)):
    """Une tramos que se tocan en un cruce si la dirección continúa (como la pluma)."""
    tramos = [list(t) for t in tramos if len(t) >= 2]
    por_nodo = {}
    for i, t in enumerate(tramos):
        por_nodo.setdefault(t[0], []).append(i)
        por_nodo.setdefault(t[-1], []).append(i)
    libre = set(range(len(tramos)))
    trazos = []
    # empezar por extremos de grado 1 más a la izquierda
    orden = sorted(range(len(tramos)), key=lambda i: min(tramos[i][0][1], tramos[i][-1][1]))
    for i0 in orden:
        if i0 not in libre:
            continue
        libre.discard(i0)
        t = tramos[i0]
        if t[-1][1] < t[0][1]:
            t = t[::-1]
        trazo = list(t)
        while True:
            fin = trazo[-1]
            ang = _dir(trazo, desde_inicio=False)
            ang = math.atan2(-math.sin(ang), -math.cos(ang))   # dirección de avance al final
            mejor, mejor_d = None, max_giro
            for j in por_nodo.get(fin, []):
                if j not in libre:
                    continue
                c = tramos[j] if tramos[j][0] == fin else tramos[j][::-1]
                d = abs((_dir(c) - ang + math.pi) % (2 * math.pi) - math.pi)
                if d < mejor_d:
                    mejor, mejor_d = (j, c), d
            if not mejor:
                break
            libre.discard(mejor[0])
            trazo += mejor[1][1:]
        trazos.append(trazo)
    return trazos


def _rdp(pts: np.ndarray, eps: float) -> np.ndarray:
    if len(pts) < 3:
        return pts
    a, b = pts[0, :2], pts[-1, :2]
    ab = b - a
    n = np.hypot(*ab)
    v = pts[:, :2] - a
    d = np.abs(ab[0] * v[:, 1] - ab[1] * v[:, 0]) / n if n > 1e-9 else np.hypot(v[:, 0], v[:, 1])
    i = int(np.argmax(d))
    if d[i] > eps:
        return np.vstack([_rdp(pts[:i + 1], eps)[:-1], _rdp(pts[i:], eps)])
    return np.vstack([pts[0], pts[-1]])


def _ordenar(trazos: list[np.ndarray]) -> list[np.ndarray]:
    """De izquierda a derecha, pero entre los próximos candidatos elige el más cercano a la pluma."""
    pend = sorted(trazos, key=lambda t: t[:, 0].min())
    out, pluma = [], None
    while pend:
        cand = pend[:4]
        if pluma is None:
            elegido = cand[0]
        else:
            def costo(t):
                d = min(np.hypot(*(t[0, :2] - pluma)), np.hypot(*(t[-1, :2] - pluma)))
                return d + max(0.0, t[:, 0].min() - pend[0][:, 0].min()) * 1.5
            elegido = min(cand, key=costo)
        pend = [t for t in pend if t is not elegido]
        t = elegido
        if pluma is not None and np.hypot(*(t[-1, :2] - pluma)) < np.hypot(*(t[0, :2] - pluma)) and t[-1, 0] <= t[0, 0] + 20:
            t = t[::-1]
        out.append(t)
        pluma = t[-1, :2]
    return out


def _zhang_suen(img: np.ndarray) -> np.ndarray:
    """Esqueleto por Zhang-Suen (respaldo si no está scikit-image)."""
    sk = np.pad(img.astype(np.uint8), 1)
    while True:
        cambio = False
        for paso in (0, 1):
            P = [np.roll(np.roll(sk, -dy, 0), -dx, 1) for dy, dx in
                 ((-1, 0), (-1, 1), (0, 1), (1, 1), (1, 0), (1, -1), (0, -1), (-1, -1))]
            B = sum(P)
            A = sum(((P[i] == 0) & (P[(i + 1) % 8] == 1)).astype(np.uint8) for i in range(8))
            if paso == 0:
                c = (P[0] * P[2] * P[4] == 0) & (P[2] * P[4] * P[6] == 0)
            else:
                c = (P[0] * P[2] * P[6] == 0) & (P[0] * P[4] * P[6] == 0)
            quitar = (sk == 1) & (B >= 2) & (B <= 6) & (A == 1) & c
            if quitar.any():
                sk[quitar] = 0
                cambio = True
        if not cambio:
            return sk[1:-1, 1:-1].astype(bool)


def esqueleto(tinta: np.ndarray) -> np.ndarray:
    try:
        from skimage.morphology import skeletonize
        return skeletonize(tinta)
    except ImportError:
        return _zhang_suen(tinta)


def vectorizar(tinta: np.ndarray, suavizado: int = 2, eps: float = 0.9, min_largo: float = 8.0) -> list:
    import cv2
    dist = cv2.distanceTransform(tinta.astype(np.uint8), cv2.DIST_L2, 5)
    sk = esqueleto(tinta)
    grosor_med = float(np.median(dist[sk])) if sk.any() else 2.0
    tramos = _tramos(sk)
    # podar espuelas: tramos cortos que terminan en un extremo libre
    grado_fin = {}
    for t in tramos:
        for p in (t[0], t[-1]):
            grado_fin[p] = grado_fin.get(p, 0) + 1
    podados = [t for t in tramos if not (len(t) < grosor_med * 2.5 and (grado_fin[t[0]] == 1) != (grado_fin[t[-1]] == 1))]
    trazos = []
    for c in _unir(podados):
        a = np.array([(x, y, 2 * max(0.75, dist[y, x])) for y, x in c], dtype=np.float64)
        if len(a) >= 5 and suavizado > 0:
            k = 2 * suavizado + 1
            ker = np.ones(k) / k
            for j in range(3):
                col = np.pad(a[:, j], suavizado, mode="edge")
                a[1:-1, j] = np.convolve(col, ker, mode="valid")[1:-1]
        largo = float(np.sum(np.hypot(*np.diff(a[:, :2], axis=0).T))) if len(a) > 1 else 0
        if largo < min_largo:
            continue
        trazos.append(_rdp(a, eps))
    return _ordenar(trazos)


def desde_array(tinta: np.ndarray, margen: int = 12, **kw) -> dict:
    ys, xs = np.nonzero(tinta)
    if not len(xs):
        return {"formato": FORMATO, "ancho": tinta.shape[1], "alto": tinta.shape[0], "trazos": []}
    x0, y0 = max(0, xs.min() - margen), max(0, ys.min() - margen)
    x1, y1 = min(tinta.shape[1], xs.max() + margen + 1), min(tinta.shape[0], ys.max() + margen + 1)
    rec = tinta[y0:y1, x0:x1]
    trazos = vectorizar(rec, **kw)
    return {"formato": FORMATO, "ancho": int(x1 - x0), "alto": int(y1 - y0),
            "trazos": [[[round(float(x), 1), round(float(y), 1), round(float(w), 2)] for x, y, w in t] for t in trazos],
            "n_trazos": len(trazos), "n_puntos": int(sum(len(t) for t in trazos))}


def desde_imagen(src, max_lado: int = 1400, umbral: float | None = None, min_area: int = 24, **kw) -> dict:
    """src = ruta, bytes o PIL.Image."""
    if isinstance(src, (bytes, bytearray)):
        im = Image.open(io.BytesIO(src))
    elif isinstance(src, Image.Image):
        im = src
    else:
        im = Image.open(src)
    im.load()
    g = _gris(im)
    esc = min(1.0, max_lado / max(g.shape))
    if esc < 1:
        g = np.asarray(Image.fromarray(g.astype(np.uint8)).resize((round(g.shape[1] * esc), round(g.shape[0] * esc)),
                                                                   Image.LANCZOS), dtype=np.float32)
    tinta = limpiar(binarizar(g, umbral), min_area)
    return desde_array(tinta, **kw)


def fuente_manuscrita(nombre: str | None = None) -> str:
    base = r"C:\Windows\Fonts"
    for f in ([nombre] if nombre else []) + FUENTES_MANUSCRITAS:
        if not f:
            continue
        p = f if os.path.isabs(f) else os.path.join(base, f)
        if os.path.isfile(p):
            return p
    raise FileNotFoundError("no se encontró una fuente manuscrita (Segoe Script, Ink Free, Lucida Handwriting...)")


def imagen_texto(texto: str, fuente: str | None = None, tamano: int = 200, inclinar: float = 0.0) -> Image.Image:
    f = ImageFont.truetype(fuente_manuscrita(fuente), tamano)
    x0, y0, x1, y1 = f.getbbox(texto)
    pad = tamano // 3
    im = Image.new("L", (x1 - x0 + 2 * pad, y1 - y0 + 2 * pad), 255)
    ImageDraw.Draw(im).text((pad - x0, pad - y0), texto, font=f, fill=0)
    if inclinar:
        im = im.transform(im.size, Image.AFFINE, (1, inclinar, -inclinar * im.height / 2, 0, 1, 0), fillcolor=255)
    return im


def desde_texto(texto: str, fuente: str | None = None, tamano: int = 200, **kw) -> dict:
    """Firma a partir de texto con una fuente manuscrita del sistema (mismo pipeline que una imagen)."""
    d = desde_imagen(imagen_texto(texto, fuente, tamano, inclinar=0.12), **kw)
    d["texto"] = texto
    return d


def desde_svg(svg: str) -> dict:
    """Extrae los `d` de los <path> (y convierte polyline/line) para el actor firma (`params.svg`)."""
    ds = re.findall(r"<path[^>]*?\sd\s*=\s*\"([^\"]+)\"", svg, re.I | re.S)
    for pts in re.findall(r"<polyline[^>]*?points\s*=\s*\"([^\"]+)\"", svg, re.I | re.S):
        nums = re.findall(r"-?\d*\.?\d+(?:e-?\d+)?", pts)
        if len(nums) >= 4:
            ds.append("M" + " L".join(f"{nums[i]} {nums[i + 1]}" for i in range(0, len(nums) - 1, 2)))
    for m in re.finditer(r"<line[^>]*>", svg, re.I):
        at = dict(re.findall(r"(x1|y1|x2|y2)\s*=\s*\"([^\"]+)\"", m.group(0)))
        if len(at) == 4:
            ds.append(f"M{at['x1']} {at['y1']} L{at['x2']} {at['y2']}")
    vb = re.search(r"viewBox\s*=\s*\"([^\"]+)\"", svg)
    ancho = alto = None
    if vb:
        v = [float(x) for x in re.split(r"[\s,]+", vb.group(1).strip())]
        if len(v) == 4:
            ancho, alto = v[2], v[3]
    return {"formato": FORMATO, "svg": [" ".join(d.split()) for d in ds], "ancho": ancho, "alto": alto}


def firma_de_prueba(salida: str, texto: str = "Carlos Méndez", tamano: int = 190) -> str:
    """Genera una 'foto' de firma: manuscrita, tinta azul, papel con sombra, leve giro y ruido (JPG)."""
    im = imagen_texto(texto, "segoesc.ttf", tamano, inclinar=0.18)
    W, H = im.width + 200, im.height + 160
    papel = np.full((H, W, 3), (236, 232, 222), np.float32)
    yy, xx = np.mgrid[0:H, 0:W]
    papel *= (1 - 0.18 * (xx / W)[..., None]) * (1 - 0.10 * (yy / H)[..., None])      # sombra
    tinta = 1 - np.asarray(im, np.float32) / 255
    tin = np.zeros((H, W), np.float32)
    tin[80:80 + im.height, 100:100 + im.width] = tinta
    tin = np.asarray(Image.fromarray((tin * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.1)), np.float32) / 255
    azul = np.array((28, 42, 120), np.float32)
    img = papel * (1 - tin[..., None]) + azul * tin[..., None]
    rng = np.random.default_rng(7)
    img += rng.normal(0, 5, img.shape)
    out = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).rotate(-2.5, resample=Image.BICUBIC, expand=True,
                                                                         fillcolor=(236, 232, 222))
    os.makedirs(os.path.dirname(os.path.abspath(salida)), exist_ok=True)
    out.save(salida, quality=88)
    return salida


def vista_previa(datos: dict, salida: str, escala: float = 1.0) -> str:
    """PNG de control: trazos numerados en colores (orden de dibujo)."""
    W, H = int(datos["ancho"] * escala), int(datos["alto"] * escala)
    im = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(im)
    cols = [(220, 40, 60), (40, 120, 220), (30, 160, 80), (200, 120, 20), (140, 60, 200)]
    for i, t in enumerate(datos.get("trazos", [])):
        c = cols[i % len(cols)]
        for a, b in zip(t, t[1:]):
            d.line([(a[0] * escala, a[1] * escala), (b[0] * escala, b[1] * escala)], fill=c, width=max(1, int(a[2] * escala)))
        d.text((t[0][0] * escala + 3, t[0][1] * escala - 12), str(i + 1), fill=c)
    im.save(salida)
    return salida
