"""Detección de cara (boca, ojos, cejas) en fotos y dibujos → especificación `de-cara` + parche sin rasgos.

- Fotos e ilustraciones: MediaPipe Face Landmarker (478 puntos; Apache-2.0, modelo `face_landmarker.task` de
  ~3.7 MB en `.cache/caras/`, CPU con XNNPACK, ~0.05 s por imagen tras cargar).
- Pixel art (Leo y Nico): se intenta MediaPipe sobre la cabeza ampliada ×3 (funciona con caras de frente o 3/4); si no
  hay cara (perfil), heurística por color: piel → componente de la cara → rasgos = píxeles no-piel con piel arriba
  y abajo (boca en el tercio inferior, ojo en la mitad superior, cejas encima del ojo).
- Ajuste manual: `ajustar(spec, {"boca": {"x":…, "y":…}, …})` (lo llama el editor al arrastrar) y se rehace el parche.

Todas las coordenadas van en px de la IMAGEN (para un rig: px de rig.json = px de su textura).
"""
from __future__ import annotations

import base64
import io
import json
import os

import numpy as np

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.abspath(os.path.join(AQUI, "..", "..", ".."))
MODELO = os.path.join(RAIZ, ".cache", "caras", "face_landmarker.task")
URL_MODELO = ("https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/"
              "face_landmarker.task")
DIR_CARAS = os.path.join(RAIZ, "assets", "caras")
FORMATO = "de-cara"

# índices de MediaPipe Face Mesh (478 puntos con iris)
LAB_EXT = [61, 185, 40, 39, 37, 0, 267, 269, 270, 409, 291, 375, 321, 405, 314, 17, 84, 181, 91, 146]
LAB_INT_SUP = [78, 191, 80, 81, 82, 13, 312, 311, 310, 415, 308]
LAB_INT_INF = [78, 95, 88, 178, 87, 14, 317, 402, 318, 324, 308]
OJO_D = {"sup": [33, 246, 161, 160, 159, 158, 157, 173, 133], "inf": [33, 7, 163, 144, 145, 153, 154, 155, 133], "iris": 468}
OJO_I = {"sup": [362, 398, 384, 385, 386, 387, 388, 466, 263], "inf": [362, 382, 381, 380, 374, 373, 390, 249, 263], "iris": 473}
CEJA_D = [70, 63, 105, 66, 107]
CEJA_I = [336, 296, 334, 293, 300]
MEJILLAS = [50, 280, 101, 330]

def modelo_disponible(descargar: bool = True) -> bool:
    if os.path.isfile(MODELO):
        return True
    if not descargar:
        return False
    try:
        import urllib.request
        os.makedirs(os.path.dirname(MODELO), exist_ok=True)
        urllib.request.urlretrieve(URL_MODELO, MODELO + ".tmp")
        os.replace(MODELO + ".tmp", MODELO)
        return True
    except Exception:
        return False


def _landmarker():
    """Detector nuevo por llamada (se cierra con `with`): la detección es rara y así no queda nada vivo al salir."""
    from mediapipe.tasks.python import BaseOptions, vision
    op = vision.FaceLandmarkerOptions(base_options=BaseOptions(model_asset_path=MODELO), num_faces=1,
                                      min_face_detection_confidence=0.25, min_face_presence_confidence=0.25)
    return vision.FaceLandmarker.create_from_options(op)


def landmarks(rgb: np.ndarray) -> np.ndarray | None:
    """Imagen RGB uint8 (H, W, 3) → puntos (478, 2) en px, o None si no hay cara (o no hay MediaPipe)."""
    try:
        import mediapipe as mp
        if not modelo_disponible():
            return None
        with _landmarker() as lm:
            r = lm.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb[..., :3])))
    except Exception:
        return None
    if not r.face_landmarks:
        return None
    h, w = rgb.shape[:2]
    return np.array([[p.x * w, p.y * h] for p in r.face_landmarks[0]], dtype=np.float64)


# ------------------------------------------------------------------ utilidades
def _cargar(img) -> np.ndarray:
    from PIL import Image
    if isinstance(img, np.ndarray):
        a = img
    else:
        with Image.open(img) as im:
            a = np.asarray(im.convert("RGBA"))
    if a.shape[2] == 3:
        a = np.dstack([a, np.full(a.shape[:2], 255, np.uint8)])
    return a


def _sobre_blanco(a: np.ndarray) -> np.ndarray:
    al = a[..., 3:4].astype(np.float32) / 255
    return (a[..., :3] * al + 255 * (1 - al)).astype(np.uint8)


def _hex(c) -> str:
    c = [int(round(float(x))) for x in c[:3]]
    return "#%02x%02x%02x" % tuple(max(0, min(255, x)) for x in c)


def _linea_boca(tono) -> str:
    """Color de la línea de la boca: la piel muy oscurecida y cálida (no el contorno azul del pelo o los lentes)."""
    t = np.asarray(tono, np.float64)
    return _hex([t[0] * 0.45, t[1] * 0.24, t[2] * 0.22])


def _mediana(px: np.ndarray, defecto=(230, 180, 140)):
    return np.median(px, axis=0) if len(px) else np.array(defecto, np.float64)


def _caja(pts) -> list[float]:
    p = np.asarray(pts, np.float64)
    return [float(p[:, 0].min()), float(p[:, 1].min()), float(p[:, 0].max()), float(p[:, 1].max())]


def bloque_px(a: np.ndarray, region=None) -> float:
    """Tamaño de bloque del pixel art (px de imagen por "píxel" del dibujo; puede ser fraccionario si el sprite se
    reescaló) por autocorrelación de los bordes de color. 1 = no es pixel art (foto o ilustración suave)."""
    rgb = a[..., :3].astype(np.int32)
    if region:
        x0, y0, x1, y1 = [int(v) for v in region]
        rgb = rgb[max(0, y0):y1, max(0, x0):x1]
    if rgb.shape[0] < 32 or rgb.shape[1] < 32:
        return 1.0
    picos = []
    for eje in (1, 0):
        e = (np.abs(np.diff(rgb, axis=eje)).sum(axis=2) > 60).sum(axis=1 - eje).astype(np.float64)
        e -= e.mean()
        den = float((e * e).sum())
        if den <= 0:
            continue
        ac = np.array([(e[:-L] * e[L:]).sum() / den for L in range(1, 26)])   # ac[i] = lag i+1
        for i in range(2, 23):
            if ac[i] >= ac[i - 1] and ac[i] >= ac[i + 1] and ac[i] - ac[1:i].min() > 0.1 and ac[i] > 0.25:
                d = ac[i - 1] - 2 * ac[i] + ac[i + 1]
                off = 0.5 * (ac[i - 1] - ac[i + 1]) / d if d < 0 else 0.0
                picos.append(i + 1 + off)
                break
    if not picos:
        return 1.0
    return round(float(np.mean(picos)), 2)


# ------------------------------------------------------------------ desde landmarks
def _spec_landmarks(L: np.ndarray, a: np.ndarray, estilo: str) -> dict:
    rgb = a[..., :3]
    h, w = rgb.shape[:2]

    def muestra(idx, r=3):
        px = []
        for i in idx:
            x, y = int(round(L[i, 0])), int(round(L[i, 1]))
            px.append(rgb[max(0, y - r):y + r + 1, max(0, x - r):x + r + 1].reshape(-1, 3))
        return np.concatenate(px) if px else np.zeros((0, 3))
    piel = _mediana(muestra(MEJILLAS))
    labio = _mediana(muestra(LAB_EXT[1:10] + LAB_EXT[11:], 1))
    ext = L[LAB_EXT]
    c1, c2 = L[61], L[291]
    centro = (L[13] + L[14]) / 2
    ancho = float(np.hypot(*(c2 - c1)))
    ang = float(np.degrees(np.arctan2(c2[1] - c1[1], c2[0] - c1[0])))
    cx0, cy0, cx1, cy1 = _caja(ext)
    boca = {"x": float(centro[0]), "y": float(centro[1]), "ancho": ancho, "alto": float(cy1 - cy0), "angulo": ang,
            "comisuras": [c1.tolist(), c2.tolist()], "contorno": ext.round(1).tolist(),
            "labio_sup": L[LAB_INT_SUP].round(1).tolist(), "labio_inf": L[LAB_INT_INF].round(1).tolist(),
            "menton": L[152].round(1).tolist(), "nariz": L[2].round(1).tolist()}
    ojos = []
    for O in (OJO_D, OJO_I):
        sup, inf = L[O["sup"]], L[O["inf"]]
        x0, y0, x1, y1 = _caja(np.vstack([sup, inf]))
        iris = L[O["iris"]]
        r = float(np.hypot(*(L[O["iris"] + 1] - iris))) if O["iris"] + 1 < len(L) else (x1 - x0) * 0.2
        ojos.append({"x": (x0 + x1) / 2, "y": (y0 + y1) / 2, "ancho": x1 - x0, "alto": max(1.0, y1 - y0),
                     "iris": iris.round(1).tolist(), "r": round(r, 2), "parpado_sup": sup.round(1).tolist(),
                     "parpado_inf": inf.round(1).tolist()})
    ojos.sort(key=lambda o: o["x"])
    cejas = []
    for C in (CEJA_D, CEJA_I):
        P = L[C]
        x0, y0, x1, y1 = _caja(P)
        cejas.append({"x": (x0 + x1) / 2, "y": (y0 + y1) / 2, "ancho": x1 - x0, "alto": max(2.0, y1 - y0) + 4,
                      "puntos": P.round(1).tolist()})
    cejas.sort(key=lambda o: o["x"])
    fx0, fy0, fx1, fy1 = _caja(L)
    spec = {"formato": FORMATO, "version": 1, "estilo": estilo, "metodo": "mediapipe", "imagen": [w, h],
            "cara": [fx0, fy0, fx1, fy1], "boca": boca, "ojos": ojos, "cejas": cejas,
            "paleta": {"piel": _hex(piel), "labio": _hex(labio), "interior": "#4a1418", "dientes": "#f4f1ea",
                       "lengua": "#c8505a", "contorno": _hex(np.clip(labio * 0.45, 0, 255)), "rubor": "#ff7a8a",
                       "blanco_ojo": "#f6f6f2", "pupila": "#1c1410", "ceja": _hex(_mediana(muestra(CEJA_D + CEJA_I, 1)))},
            "confianza": 0.9}
    return spec


# ------------------------------------------------------------------ heurística para pixel art
def _mascara_piel(rgb: np.ndarray, alfa: np.ndarray) -> np.ndarray:
    r, g, b = [rgb[..., i].astype(np.int32) for i in range(3)]
    mx = np.maximum(np.maximum(r, g), b)
    vmin = np.minimum(np.minimum(r, g), b)
    s = (mx - vmin) / np.maximum(mx, 1)
    return (alfa > 128) & (r > 150) & (r >= g) & (g > b) & (r - b > 45) & (s > 0.12) & (s < 0.62) & (mx > 140)


def _spec_pixel(a: np.ndarray, caja, frente: float, bloque: int) -> dict:
    from scipy import ndimage as ndi
    x0, y0, x1, y1 = [int(round(v)) for v in caja]
    H, W = a.shape[:2]
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
    sub = a[y0:y1, x0:x1]
    rgb, al = sub[..., :3], sub[..., 3]
    piel = _mascara_piel(rgb, al)
    lab, n = ndi.label(piel)
    if n == 0:
        raise ValueError("no se encontró piel en la cabeza")
    tam = ndi.sum(piel, lab, range(1, n + 1))
    cara = lab == (int(np.argmax(tam)) + 1)
    ys, xs = np.nonzero(cara)
    fx0, fy0, fx1, fy1 = xs.min(), ys.min(), xs.max(), ys.max()
    fw, fh = fx1 - fx0 + 1, fy1 - fy0 + 1
    b = max(1, int(round(bloque)))
    # rasgo = no-piel con piel arriba y abajo (o a los lados) a ≤ 3 bloques, dentro de la caja de la cara
    k = 3 * b
    def desplaz(m, dy, dx):
        out = np.zeros_like(m)
        ys0, ys1 = max(0, dy), m.shape[0] + min(0, dy)
        xs0, xs1 = max(0, dx), m.shape[1] + min(0, dx)
        out[ys0:ys1, xs0:xs1] = m[ys0 - dy:ys1 - dy, xs0 - dx:xs1 - dx]
        return out
    arriba = np.zeros_like(cara); abajo = np.zeros_like(cara); izq = np.zeros_like(cara); der = np.zeros_like(cara)
    for d in range(1, k + 1):
        arriba |= desplaz(cara, d, 0); abajo |= desplaz(cara, -d, 0)
        izq |= desplaz(cara, 0, d); der |= desplaz(cara, 0, -d)
    rasgo = (~cara) & (al > 128) & ((arriba & abajo) | (izq & der))
    rasgo[:fy0, :] = False; rasgo[fy1 + 1:, :] = False; rasgo[:, :fx0] = False; rasgo[:, fx1 + 1:] = False
    lr, nr = ndi.label(rasgo, structure=np.ones((3, 3)))
    fuera = ndi.binary_dilation(al <= 128, iterations=b + 1)
    comps = []
    for i, sl in enumerate(ndi.find_objects(lr), 1):
        if sl is None:
            continue
        m = lr[sl] == i
        area = int(m.sum())
        if area < max(2, b * b // 2):
            continue
        cy, cx = (sl[0].start + sl[0].stop - 1) / 2, (sl[1].start + sl[1].stop - 1) / 2
        oscuro = float(rgb[sl][m].mean())
        comps.append({"x0": sl[1].start, "y0": sl[0].start, "x1": sl[1].stop, "y1": sl[0].stop, "cx": cx, "cy": cy,
                      "area": area, "osc": oscuro, "borde": bool((fuera[sl] & m).any())})
    frente = 1 if frente >= 0 else -1
    fr = (lambda c: (c["cx"] - fx0) / fw if frente > 0 else (fx1 - c["cx"]) / fw)   # 0 = nuca, 1 = cara
    ojos_c = [c for c in comps if fy0 + 0.12 * fh <= c["cy"] <= fy0 + 0.62 * fh and c["osc"] < 170 and not c["borde"]]
    ojo = max(ojos_c, key=lambda c: fr(c) * 2 + (170 - c["osc"]) / 170) if ojos_c else None
    ey = ojo["cy"] if ojo else fy0 + 0.4 * fh
    boca_c = [c for c in comps if ey + 0.18 * fh <= c["cy"] <= fy1 - 0.02 * fh and c is not ojo]
    boca = max(boca_c, key=lambda c: c["area"] * (0.5 + fr(c)) * (0.4 if c["borde"] else 1)) if boca_c else None
    if ojo is None:
        ojo = {"x0": fx0 + fw * (0.55 if frente > 0 else 0.3), "y0": ey - b, "x1": fx0 + fw * (0.7 if frente > 0 else 0.45), "y1": ey + b}
        ojo.update(cx=(ojo["x0"] + ojo["x1"]) / 2, cy=ey)
    if boca is None:
        bx = ojo["cx"] + frente * 0.08 * fw
        boca = {"x0": bx - 2 * b, "x1": bx + 2 * b, "y0": ey + 0.45 * fh - b / 2, "y1": ey + 0.45 * fh + b / 2}
        boca.update(cx=bx, cy=ey + 0.45 * fh)
    piel_px = rgb[cara]
    tono = _mediana(piel_px)
    # contorno: el color oscuro más común junto a la cara
    borde = ndi.binary_dilation(cara, iterations=max(1, b // 2)) & ~cara & (al > 128)
    osc = rgb[borde]
    osc = osc[osc.sum(axis=1) < 200] if len(osc) else osc
    contorno = _mediana(osc, (30, 20, 20))
    def caja_rel(c, pad=0):
        return [x0 + c["x0"] - pad, y0 + c["y0"] - pad, x0 + c["x1"] + pad, y0 + c["y1"] + pad]
    bx0, by0, bx1, by1 = caja_rel(boca)
    ox0, oy0, ox1, oy1 = caja_rel(ojo)
    ojo_rgb = rgb[ojo["y0"]:ojo["y1"], ojo["x0"]:ojo["x1"]].reshape(-1, 3) if "osc" in ojo else np.zeros((0, 3))
    pupila = ojo_rgb[ojo_rgb.sum(axis=1) < 260] if len(ojo_rgb) else ojo_rgb
    claro = ojo_rgb[ojo_rgb.min(axis=1) > 200] if len(ojo_rgb) else ojo_rgb
    ojos = [{"x": (ox0 + ox1) / 2, "y": (oy0 + oy1) / 2, "ancho": max(ox1 - ox0, 2 * b), "alto": max(oy1 - oy0, 2 * b),
             "iris": [(ox0 + ox1) / 2, (oy0 + oy1) / 2], "r": max(b * 0.6, (ox1 - ox0) * 0.3)}]
    # cejas: componente oscura justo encima del ojo (o una dibujada por código)
    ceja_c = [c for c in comps if c is not ojo and c["cy"] < ojo["cy"] - 0.5 * b and c["cy"] > ojo["cy"] - 0.25 * fh
              and abs(c["cx"] - ojo["cx"]) < 0.2 * fw and c["osc"] < 150]
    if ceja_c:
        cc = max(ceja_c, key=lambda c: c["area"])
        cx0_, cy0_, cx1_, cy1_ = caja_rel(cc)
        cejas = [{"x": (cx0_ + cx1_) / 2, "y": (cy0_ + cy1_) / 2, "ancho": cx1_ - cx0_, "alto": max(cy1_ - cy0_, b)}]
    else:
        cejas = [{"x": ojos[0]["x"], "y": oy0 - 1.5 * b, "ancho": ojos[0]["ancho"] + b, "alto": b, "codigo": True}]
    spec = {"formato": FORMATO, "version": 1, "estilo": "pixel", "metodo": "heuristica",
            "imagen": [int(a.shape[1]), int(a.shape[0])], "cara": [x0 + float(fx0), y0 + float(fy0), x0 + float(fx1), y0 + float(fy1)],
            "bloque": float(bloque), "frente": frente,
            "boca": {"x": (bx0 + bx1) / 2, "y": (by0 + by1) / 2, "ancho": max(bx1 - bx0, 3 * b), "alto": max(by1 - by0, b),
                     "angulo": 0.0},
            "ojos": ojos, "cejas": cejas,
            "paleta": {"piel": _hex(tono), "sombra": _hex(tono * 0.86), "contorno": _hex(contorno), "boca": _linea_boca(tono), "interior": "#5a1a22",
                       "dientes": "#fbfaf4", "lengua": "#d0555e", "labio": _hex(tono * 0.8), "rubor": "#ff8090",
                       "blanco_ojo": _hex(_mediana(claro, (246, 246, 240))), "pupila": _hex(_mediana(pupila, (30, 22, 20))),
                       "ceja": _hex(contorno)},
            "confianza": 0.5 if ("osc" in boca and "osc" in ojo) else 0.25}
    return spec


def _spec_pixel_landmarks(L, a, bloque, frente) -> dict:
    """Pixel art con landmarks de MediaPipe: cajas por rasgo alineadas a la rejilla del dibujo."""
    s = _spec_landmarks(L, a, "pixel")
    s["bloque"], s["frente"] = float(bloque), (1 if frente >= 0 else -1)
    # ojos en pixel art: los landmarks marcan el contorno; la caja se agranda a un mínimo de 2 bloques
    for o in s["ojos"]:
        o["ancho"], o["alto"] = max(o["ancho"], 2 * bloque), max(o["alto"], 2 * bloque)
    s["boca"]["alto"] = max(s["boca"]["alto"], bloque)
    x0, y0, x1, y1 = [int(v) for v in s["cara"]]
    sub = a[max(0, y0):y1, max(0, x0):x1]
    m = _mascara_piel(sub[..., :3], sub[..., 3])
    if m.any():
        tono = np.median(sub[..., :3][m], axis=0)
        s["paleta"].update(piel=_hex(tono), sombra=_hex(tono * 0.86), labio=_hex(tono * 0.8), boca=_linea_boca(tono))
        osc = sub[..., :3][(sub[..., 3] > 128) & (sub[..., :3].astype(int).sum(axis=2) < 200)]
        if len(osc):
            s["paleta"].update(contorno=_hex(np.median(osc, axis=0)), ceja=_hex(np.median(osc, axis=0)))
    for k in ("labio_sup", "labio_inf", "contorno"):
        s["boca"].pop(k, None)
    return s


# ------------------------------------------------------------------ parche (rasgos borrados)
def _rects(spec: dict, pad: float) -> list[tuple[int, int, int, int]]:
    out = []
    b = spec["boca"]
    out.append((b["x"] - b["ancho"] / 2 - pad, b["y"] - b["alto"] / 2 - pad, b["x"] + b["ancho"] / 2 + pad, b["y"] + b["alto"] / 2 + pad))
    for o in spec.get("ojos", []):
        out.append((o["x"] - o["ancho"] / 2 - pad, o["y"] - o["alto"] / 2 - pad, o["x"] + o["ancho"] / 2 + pad, o["y"] + o["alto"] / 2 + pad))
    for c in spec.get("cejas", []):
        if not c.get("codigo"):
            out.append((c["x"] - c["ancho"] / 2 - pad, c["y"] - c["alto"] / 2 - pad, c["x"] + c["ancho"] / 2 + pad, c["y"] + c["alto"] / 2 + pad))
    return [tuple(int(round(v)) for v in r) for r in out]


def parche(a: np.ndarray, spec: dict) -> tuple[np.ndarray, list[int]]:
    """Recorte de la cara con boca, ojos y cejas borrados (relleno con la piel vecina; en fotos cv2.inpaint).
    Devuelve (RGBA, [x, y] de su esquina en la imagen)."""
    from scipy import ndimage as ndi
    b = int(round(spec.get("bloque") or 1))
    pad = max(2, b) if spec["estilo"] == "pixel" else 3
    rs = _rects(spec, pad)
    x0 = max(0, min(r[0] for r in rs) - 4 * pad); y0 = max(0, min(r[1] for r in rs) - 4 * pad)
    x1 = min(a.shape[1], max(r[2] for r in rs) + 4 * pad); y1 = min(a.shape[0], max(r[3] for r in rs) + 4 * pad)
    sub = a[y0:y1, x0:x1].copy()
    borrar = np.zeros(sub.shape[:2], bool)
    for r in rs:
        borrar[max(0, r[1] - y0):max(0, r[3] - y0), max(0, r[0] - x0):max(0, r[2] - x0)] = True
    if spec["estilo"] == "pixel":
        piel = _mascara_piel(sub[..., :3], sub[..., 3])
        lab, n = ndi.label(piel)
        if n:
            tam = ndi.sum(piel, lab, range(1, n + 1))
            cara = lab == (int(np.argmax(tam)) + 1)
        else:
            cara = piel
        llena = ndi.binary_fill_holes(cara | borrar & ndi.binary_dilation(cara, iterations=2 * max(1, b)))
        borrar &= llena                          # no se borra el contorno de la silueta ni el fondo
        conocido = cara & ~borrar
        if conocido.any():
            _, (iy, ix) = ndi.distance_transform_edt(~conocido, return_indices=True)
            sub[borrar] = sub[iy[borrar], ix[borrar]]
    else:
        import cv2
        rgb = np.ascontiguousarray(sub[..., :3][..., ::-1])
        rgb = cv2.inpaint(rgb, borrar.astype(np.uint8) * 255, 5, cv2.INPAINT_TELEA)
        sub[..., :3] = rgb[..., ::-1]
    # el parche solo se dibuja donde se borró (y un borde suave de 1 bloque): el resto es transparente
    m = ndi.binary_dilation(borrar, iterations=1).astype(np.float32)
    sub[..., 3] = (np.minimum(sub[..., 3].astype(np.float32), m * 255)).astype(np.uint8)
    return sub, [int(x0), int(y0)]


def _png_b64(a: np.ndarray) -> str:
    from PIL import Image
    buf = io.BytesIO()
    Image.fromarray(a).save(buf, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


# ------------------------------------------------------------------ API
def detectar(imagen, estilo: str = "auto", caja=None, frente: float = 1.0, con_parche: bool = True) -> dict:
    """Imagen (ruta o RGBA) → spec `de-cara` (boca, ojos, cejas, paleta, parche). `caja` = región de la cabeza
    [x0, y0, x1, y1] (para pixel art o imágenes de cuerpo entero); `estilo` = auto | foto | ilustrada | pixel."""
    a = _cargar(imagen)
    H, W = a.shape[:2]
    caja = [int(v) for v in caja] if caja is not None else [0, 0, W, H]
    caja = [max(0, caja[0]), max(0, caja[1]), min(W, caja[2]), min(H, caja[3])]
    sub = _sobre_blanco(a[caja[1]:caja[3], caja[0]:caja[2]])
    b = bloque_px(a)
    if estilo == "auto":
        estilo = "pixel" if b >= 2.5 else "foto"
    esc = 3 if (estilo == "pixel" or max(sub.shape[:2]) < 360) else 1
    if esc > 1:
        from PIL import Image
        sub = np.asarray(Image.fromarray(sub).resize((sub.shape[1] * esc, sub.shape[0] * esc),
                                                     Image.NEAREST if estilo == "pixel" else Image.LANCZOS))
    L = landmarks(sub)
    if L is not None:
        L = L / esc + np.array([caja[0], caja[1]])
    if estilo == "pixel":
        spec = None
        if L is not None:
            spec = _spec_pixel_landmarks(L, a, b, frente)
            # sanidad: la boca debe caer sobre la cara (piel cerca)
            bx, by = int(spec["boca"]["x"]), int(spec["boca"]["y"])
            r3 = int(3 * b)
            ven = a[max(0, by - r3):by + r3, max(0, bx - r3):bx + r3]
            if not _mascara_piel(ven[..., :3], ven[..., 3]).any():
                spec = None
        if spec is None:
            spec = _spec_pixel(a, caja, frente, b)
    else:
        if L is None:
            raise ValueError("no se detectó ninguna cara en la imagen (colócala a mano con ajustar())")
        spec = _spec_landmarks(L, a, estilo)
        spec["bloque"] = 1
    spec["caja_busqueda"] = caja
    if con_parche:
        p, xy = parche(a, spec)
        spec["parche"] = {"x": xy[0], "y": xy[1], "png": _png_b64(p)}
    return spec


def ajustar(spec: dict, cambios: dict, imagen=None) -> dict:
    """Ajuste manual (arrastrar en el editor): `cambios` = {"boca": {x, y, ancho, alto}, "ojos": [{x, y, …}, …],
    "cejas": [...], "paleta": {...}, "estilo": …}. Rehace el parche si se pasa la imagen."""
    s = json.loads(json.dumps(spec))
    for k, v in (cambios or {}).items():
        if k in ("ojos", "cejas") and isinstance(v, list):
            for i, d in enumerate(v):
                if i < len(s.get(k, [])):
                    s[k][i].update(d or {})
                else:
                    s.setdefault(k, []).append(dict(d))
        elif isinstance(v, dict) and isinstance(s.get(k), dict):
            s[k].update(v)
        else:
            s[k] = v
    s["manual"] = True
    if imagen is not None:
        p, xy = parche(_cargar(imagen), s)
        s["parche"] = {"x": xy[0], "y": xy[1], "png": _png_b64(p)}
    return s


def caja_cabeza(rig: dict) -> list[float] | None:
    """Caja de la cabeza a partir del hueso "cabeza" del rig (cuello → coronilla)."""
    for h in rig.get("huesos", []):
        if h["nombre"] == "cabeza":
            (ix, iy), (fx, fy) = h["inicio"], h["fin"]
            L = float(np.hypot(fx - ix, fy - iy))
            cx, cy = (ix + fx) / 2, (iy + fy) / 2
            r = L * 0.62
            return [cx - r, cy - r, cx + r, cy + r]
    return None


def cara_para_rig(rig_json: str, guardar: bool = True, estilo: str = "auto", forzar: bool = False) -> dict:
    """Detecta la cara de un rig (rig.json + textura) y la guarda en assets/caras/<id>.cara.json (con caché)."""
    with open(rig_json, encoding="utf-8") as f:
        rig = json.load(f)
    rid = rig.get("id") or os.path.basename(os.path.dirname(rig_json))
    destino = os.path.join(DIR_CARAS, f"{rid}.cara.json")
    if guardar and not forzar and os.path.isfile(destino):
        with open(destino, encoding="utf-8") as f:
            return json.load(f)
    tex = os.path.join(os.path.dirname(rig_json), rig.get("textura") or "textura.png")
    caja = caja_cabeza(rig)
    if estilo == "auto" and rig.get("pixelado"):
        estilo = "pixel"
    spec = detectar(tex, estilo=estilo, caja=caja, frente=float(rig.get("frente", 1)))
    spec.update(rig=rid, hueso="cabeza")
    if guardar:
        guardar_spec(spec, destino)
    return spec


def guardar_spec(spec: dict, destino: str) -> str:
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    tmp = destino + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(spec, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, destino)
    return destino


__all__ = ["detectar", "ajustar", "cara_para_rig", "caja_cabeza", "landmarks", "bloque_px", "parche", "guardar_spec",
           "modelo_disponible", "MODELO", "DIR_CARAS"]
