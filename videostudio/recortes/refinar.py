# -*- coding: utf-8 -*-
"""Refinado de máscaras: guided filter rápido a color, limpieza, flujo óptico DIS y medidas de parpadeo.

Portado y aligerado de los recortes de la entrevista v2 (`_trabajo/v2/recortes/_scripts/refinar.py`): allí el guided
filter iba a resolución completa (13 filtros de caja por cuadro); aquí es el «fast guided filter» (He y Sun, 2015):
los coeficientes se calculan a 1/s de resolución y solo la combinación final `A·I + b` va a resolución completa.

    from videostudio.recortes import refinar as rf
    q = rf.guiado_rapido(rgb_u8, prob, r=4, eps=1e-3, s=4)    # borde pegado a los bordes reales de la imagen
    a = rf.limpiar(q)                                         # sin islas sueltas ni hoyos chicos
"""
from __future__ import annotations

import numpy as np


# --------------------------------------------------------------------------------------------- guided filter
def _caja(x, r):
    import cv2
    return cv2.boxFilter(x, -1, (2 * r + 1, 2 * r + 1), borderType=cv2.BORDER_REFLECT)


def coeficientes_guiado(I, p, r: int, eps: float):
    """Coeficientes (A0, A1, A2, b) del guided filter con guía a color. I float32 h×w×3 0..1, p float32 h×w."""
    mI = [_caja(I[..., c], r) for c in range(3)]
    mp = _caja(p, r)
    cov = [_caja(I[..., c] * p, r) - mI[c] * mp for c in range(3)]
    v = {}
    for i in range(3):
        for j in range(i, 3):
            v[i, j] = _caja(I[..., i] * I[..., j], r) - mI[i] * mI[j] + (eps if i == j else 0.0)
    a11, a12, a13, a22, a23, a33 = v[0, 0], v[0, 1], v[0, 2], v[1, 1], v[1, 2], v[2, 2]
    c11 = a22 * a33 - a23 * a23
    c12 = a13 * a23 - a12 * a33
    c13 = a12 * a23 - a13 * a22
    c22 = a11 * a33 - a13 * a13
    c23 = a12 * a13 - a11 * a23
    c33 = a11 * a22 - a12 * a12
    det = a11 * c11 + a12 * c12 + a13 * c13
    det = np.where(np.abs(det) < 1e-12, np.float32(1e-12), det)
    A0 = (c11 * cov[0] + c12 * cov[1] + c13 * cov[2]) / det
    A1 = (c12 * cov[0] + c22 * cov[1] + c23 * cov[2]) / det
    A2 = (c13 * cov[0] + c23 * cov[1] + c33 * cov[2]) / det
    b = mp - A0 * mI[0] - A1 * mI[1] - A2 * mI[2]
    return [_caja(A0, r), _caja(A1, r), _caja(A2, r), _caja(b, r)]


def guiado_rapido(rgb, p, r: int = 4, eps: float = 1e-3, s: int = 4) -> np.ndarray:
    """Guided filter rápido. `rgb` uint8 (o float 0..1) H×W×3 de guía; `p` float32 (cualquier tamaño: se lleva a
    1/s de H×W). Radio `r` en píxeles de la resolución reducida (radio efectivo r·s). Devuelve float32 H×W 0..1."""
    import cv2
    H, W = rgb.shape[:2]
    h, w = max(1, H // s), max(1, W // s)
    I_full = rgb.astype(np.float32) / 255.0 if rgb.dtype == np.uint8 else rgb.astype(np.float32)
    I_low = cv2.resize(I_full, (w, h), interpolation=cv2.INTER_AREA)
    p_low = cv2.resize(p.astype(np.float32), (w, h), interpolation=cv2.INTER_AREA)
    A0, A1, A2, b = coeficientes_guiado(I_low, p_low, r, eps)
    up = lambda x: cv2.resize(x, (W, H), interpolation=cv2.INTER_LINEAR)  # noqa: E731
    q = up(A0) * I_full[..., 0] + up(A1) * I_full[..., 1] + up(A2) * I_full[..., 2] + up(b)
    return np.clip(q, 0.0, 1.0, out=q).astype(np.float32, copy=False)


def contraste(a, lo: float = 0.2, hi: float = 0.8) -> np.ndarray:
    """Endurece el borde blando del modelo (smoothstep lo..hi) sin volverlo binario."""
    t = np.clip((a - lo) / (hi - lo), 0.0, 1.0)
    return (t * t * (3.0 - 2.0 * t)).astype(np.float32)


# --------------------------------------------------------------------------------------------- limpieza
def limpiar(a, *, rel_min: float = 0.12, hoyo_max: float = 0.0015, lejos: float = 0.03) -> np.ndarray:
    """Deja la(s) persona(s): componentes ≥ `rel_min` del mayor (sirve con dos personas), borra lo que esté lejos
    (> `lejos` del lado corto) de ellas y tapa hoyos chicos encerrados (< `hoyo_max` del cuadro) si el modelo dudaba
    ahí. No toca huecos reales brazo–torso (grandes o que tocan el borde)."""
    import cv2
    a = np.asarray(a, np.float32)
    b = (a > 0.5).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(b, connectivity=8)
    if n <= 1:
        return a
    areas = st[1:, cv2.CC_STAT_AREA]
    mayor = float(areas.max())
    keep = np.zeros(n, bool)
    keep[1:] = areas >= rel_min * mayor
    persona = keep[lab].astype(np.uint8)
    h, w = a.shape
    rad = max(3, int(lejos * min(h, w)))
    zona = cv2.dilate(persona, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * rad + 1, 2 * rad + 1)))
    out = a * zona
    out[(lab > 0) & ~keep[lab]] = 0.0
    inv = (1 - persona).astype(np.uint8)
    n2, lab2, st2, _ = cv2.connectedComponentsWithStats(inv, connectivity=4)
    lim = hoyo_max * h * w
    for i in range(1, n2):
        x, y, ww, hh, area = st2[i]
        if x == 0 or y == 0 or x + ww >= w or y + hh >= h or area >= lim:
            continue
        m = lab2 == i
        if area < lim * 0.15 or float(out[m].mean()) > 0.15:
            out[m] = 1.0
    return out


def solidificar(a, umbral: float = 0.3, radio: int = 6) -> np.ndarray:
    """El interior de zonas GRUESAS se vuelve opaco (manos movidas, palmas); lo delgado (mechones) no se toca."""
    import cv2
    core = (a > umbral).astype(np.uint8)
    core = cv2.erode(core, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * radio + 1, 2 * radio + 1)))
    core = cv2.GaussianBlur(core.astype(np.float32), (0, 0), radio / 2.5)
    return np.maximum(a, core)


def recortar_halo(a, k: float = 0.03) -> np.ndarray:
    """Quita el velo casi transparente (trae color del fondo)."""
    return np.clip((a - k) / (1.0 - k), 0.0, 1.0).astype(np.float32)


def banda(a, ancho: int) -> np.ndarray:
    """Banda (bool) alrededor del contorno 0.5 más la zona blanda del modelo."""
    import cv2
    b = (a > 0.5).astype(np.uint8)
    ker = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * ancho + 1, 2 * ancho + 1))
    bd = cv2.dilate(b, ker) - cv2.erode(b, ker)
    return (bd > 0) | ((a > 0.03) & (a < 0.97))


def caja_persona(a, umbral: float = 0.4):
    """(x0, y0, x1, y1) en píxeles de la máscara, o None si no hay persona."""
    ys, xs = np.where(a > umbral)
    if len(xs) == 0:
        return None
    return int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1


# --------------------------------------------------------------------------------------------- flujo
class Flujo:
    """Flujo óptico DIS (OpenCV) entre grises chicos. `calc(dst, src)` = flujo para traer `src` a la geometría de
    `dst`. Una instancia por hilo/proceso."""

    def __init__(self, preset: str = "fast"):
        import cv2
        p = {"ultrafast": cv2.DISOPTICAL_FLOW_PRESET_ULTRAFAST, "fast": cv2.DISOPTICAL_FLOW_PRESET_FAST,
             "medium": cv2.DISOPTICAL_FLOW_PRESET_MEDIUM}[preset]
        self._dis = cv2.DISOpticalFlow_create(p)
        self._malla = {}

    def calc(self, g_dst, g_src) -> np.ndarray:
        return self._dis.calc(g_dst, g_src, None)

    def traer(self, img, f) -> np.ndarray:
        import cv2
        h, w = f.shape[:2]
        if (h, w) not in self._malla:
            gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
            self._malla = {(h, w): (gx, gy)}
        gx, gy = self._malla[(h, w)]
        return cv2.remap(img, gx + f[..., 0], gy + f[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


# --------------------------------------------------------------------------------------------- medidas
def parpadeo(grises: list, alfas: list, *, alinear: bool = True, ancho_banda: int = 8) -> dict:
    """Parpadeo de una secuencia de máscaras (misma resolución que los grises uint8):
    - `banda`: media de |a_k − a_{k−1}| (alineado con flujo si `alinear`) dentro de la banda del contorno — la medida
      de la entrevista v2 (allí 0.029–0.035 después de suavizar);
    - `cuadro`: media de |a_k − a_{k−1}| en todo el cuadro (sin alinear).
    Devuelve medias y máximos."""
    fl = Flujo("medium") if alinear else None
    vb, vc = [], []
    for k in range(1, len(alfas)):
        a1 = np.asarray(alfas[k], np.float32)
        a0 = np.asarray(alfas[k - 1], np.float32)
        vc.append(float(np.abs(a1 - a0).mean()))
        prev = fl.traer(a0, fl.calc(grises[k], grises[k - 1])) if fl else a0
        m = banda(a1, ancho_banda)
        if m.any():
            vb.append(float(np.abs(a1 - prev)[m].mean()))
    f = lambda v: (round(float(np.mean(v)), 5), round(float(np.max(v)), 5)) if v else (0.0, 0.0)  # noqa: E731
    (bm, bx), (cm, cx) = f(vb), f(vc)
    return {"banda_media": bm, "banda_max": bx, "cuadro_media": cm, "cuadro_max": cx, "pares": len(vc)}
