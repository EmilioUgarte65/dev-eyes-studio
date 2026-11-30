# -*- coding: utf-8 -*-
"""Medidas de la tira de prueba del Taller (funciones puras numpy). Escala de diferencias: 0..255.

    parpadeo(cuadros)                 diferencia media entre cuadros consecutivos con entrada fija
    parpadeo2(cuadros)                segunda diferencia (|f[n+1] - 2 f[n] + f[n-1]|): parpadeo sin contar movimiento suave
    recorte(img)                      % de píxeles saturados (algún canal >= 254) y aplastados (todos <= 1)
    nan_pct(img, img_entrada)         % de píxeles magenta puro (centinela de NaN/Inf del shader) que no venían en la entrada
    fuera_zona(alfa, zona)            % de la «tinta» (alfa) fuera del área segura
    sobre_caras(alfa, cajas)          alfa media dentro de las cajas de cara (0..1)
    halo(rgb_recto, alfa)             oscuridad del borde semitransparente vs el interior (1 = sin halo; < 0.6 = halo oscuro)
"""
from __future__ import annotations

import numpy as np


def _f(x) -> np.ndarray:
    return np.asarray(x, dtype=np.float32)


def reducir(img: np.ndarray, ancho: int = 270) -> np.ndarray:
    """Copia chica (para medir rápido y para la tira)."""
    import cv2
    h, w = img.shape[:2]
    if w <= ancho:
        return img
    alto = max(1, int(round(h * ancho / w)))
    return cv2.resize(img, (ancho, alto), interpolation=cv2.INTER_AREA)


def diferencia(a, b) -> float:
    return float(np.mean(np.abs(_f(a) - _f(b))))


def parpadeo(cuadros: list) -> float:
    if len(cuadros) < 2:
        return 0.0
    return float(np.mean([diferencia(a, b) for a, b in zip(cuadros, cuadros[1:])]))


def parpadeo2(cuadros: list) -> float:
    if len(cuadros) < 3:
        return 0.0
    v = []
    for a, b, c in zip(cuadros, cuadros[1:], cuadros[2:]):
        v.append(float(np.mean(np.abs(_f(c) - 2 * _f(b) + _f(a)))))
    return float(np.mean(v))


def recorte(img: np.ndarray) -> tuple[float, float]:
    """(% saturados, % aplastados)."""
    alto = np.any(img >= 254, axis=-1).mean() * 100
    bajo = np.all(img <= 1, axis=-1).mean() * 100
    return float(alto), float(bajo)


def nan_pct(img: np.ndarray, entrada: np.ndarray | None = None) -> float:
    m = (img[..., 0] == 255) & (img[..., 1] == 0) & (img[..., 2] == 255)
    if entrada is not None and entrada.shape == img.shape:
        m &= ~((entrada[..., 0] == 255) & (entrada[..., 1] == 0) & (entrada[..., 2] == 255))
    return float(m.mean() * 100)


def fuera_zona(alfa: np.ndarray, zona: tuple) -> float:
    """% de la masa de alfa fuera de la zona (x0, y0, x1, y1) en px del cuadro de `alfa`."""
    tot = float(alfa.sum())
    if tot <= 1e-6:
        return 0.0
    x0, y0, x1, y1 = (int(round(v)) for v in zona)
    dentro = float(alfa[max(0, y0):max(0, y1), max(0, x0):max(0, x1)].sum())
    return max(0.0, (tot - dentro) / tot * 100)


def sobre_caras(alfa: np.ndarray, cajas: list) -> float:
    """Alfa media dentro de las cajas normalizadas [x, y, w, h] (0..1). 0 si no hay cajas."""
    if not cajas:
        return 0.0
    H, W = alfa.shape[:2]
    vals = []
    for x, y, w, h in cajas:
        a = alfa[int(y * H):int((y + h) * H), int(x * W):int((x + w) * W)]
        if a.size:
            vals.append(float(a.mean()))
    return float(max(vals)) if vals else 0.0


def halo(rgb_recto: np.ndarray, alfa: np.ndarray) -> float | None:
    """Brillo de los píxeles de borde (0.05 < a < 0.5) dividido entre el de los opacos (a > 0.95). Un PNG/capa con
    color premultiplicado guardado como recto da bordes oscuros (< 0.6). None si no hay borde u opacos."""
    lum = (0.2126 * rgb_recto[..., 0] + 0.7152 * rgb_recto[..., 1] + 0.0722 * rgb_recto[..., 2]).astype(np.float32)
    borde = (alfa > 0.05) & (alfa < 0.5)
    opaco = alfa > 0.95
    if borde.sum() < 50 or opaco.sum() < 50:
        return None
    lo = float(lum[opaco].mean())
    if lo < 8:
        return None
    return float(lum[borde].mean() / lo)


def halo_pct(rgb_recto: np.ndarray, alfa: np.ndarray) -> float:
    """% de píxeles de borde (0.05 < a < 0.5) con menos de la mitad del brillo medio de lo opaco (halo oscuro)."""
    lum = (0.2126 * rgb_recto[..., 0] + 0.7152 * rgb_recto[..., 1] + 0.0722 * rgb_recto[..., 2]).astype(np.float32)
    borde = (alfa > 0.05) & (alfa < 0.5)
    opaco = alfa > 0.95
    if borde.sum() < 50 or opaco.sum() < 50:
        return 0.0
    lo = float(lum[opaco].mean())
    if lo < 8:
        return 0.0
    return float((lum[borde] < 0.5 * lo).mean() * 100)


def alfa_sucio_pct(alfa: np.ndarray) -> float:
    """% del cuadro con alfa residual casi invisible (0 < a < 0.02): «niebla» que ensucia la composición."""
    return float(((alfa > 0.0) & (alfa < 0.02)).mean() * 100)


def cara_sintetica(W: int, H: int) -> tuple[np.ndarray, list]:
    """Cuadro de prueba con una cara sintética (óvalo de piel, ojos, boca, pelo, fondo degradado) y su caja
    normalizada. Sin personas reales."""
    import cv2
    y = np.linspace(0, 1, H, dtype=np.float32)[:, None]
    img = np.zeros((H, W, 3), np.float32)
    img[..., 0] = 40 + 60 * y
    img[..., 1] = 70 + 50 * y
    img[..., 2] = 110 + 40 * (1 - y)
    img = img.astype(np.uint8)
    cx, cy, rx, ry = W // 2, int(H * 0.36), int(W * 0.17), int(H * 0.12)
    cv2.ellipse(img, (cx, cy + int(ry * 1.9)), (int(rx * 1.9), int(ry * 1.1)), 0, 180, 360, (60, 90, 160), -1)
    cv2.ellipse(img, (cx, cy - int(ry * 0.35)), (int(rx * 1.08), int(ry * 0.85)), 0, 180, 360, (45, 30, 25), -1)
    cv2.ellipse(img, (cx, cy), (rx, ry), 0, 0, 360, (224, 172, 140), -1)
    for s in (-1, 1):
        cv2.circle(img, (cx + s * int(rx * 0.4), cy - int(ry * 0.15)), max(2, rx // 9), (40, 30, 30), -1)
    cv2.ellipse(img, (cx, cy + int(ry * 0.45)), (int(rx * 0.35), max(2, ry // 10)), 0, 0, 180, (150, 60, 60), -1)
    caja = [(cx - rx) / W, (cy - ry) / H, 2 * rx / W, 2 * ry / H]
    return img, [caja]


def cubrir(img: np.ndarray, W: int, H: int) -> np.ndarray:
    """Escala y recorta al centro para cubrir W×H (como la cámara «cubrir»)."""
    import cv2
    h, w = img.shape[:2]
    s = max(W / w, H / h)
    nw, nh = max(W, int(round(w * s))), max(H, int(round(h * s)))
    r = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_CUBIC if s > 1 else cv2.INTER_AREA)
    x0, y0 = (nw - W) // 2, (nh - H) // 2
    return np.ascontiguousarray(r[y0:y0 + H, x0:x0 + W])


def tablero(W: int, H: int, lado: int = 24) -> np.ndarray:
    """Fondo de ajedrez gris (para ver la transparencia en la tira)."""
    yy, xx = np.mgrid[0:H, 0:W]
    t = ((xx // lado + yy // lado) % 2).astype(np.uint8)
    out = np.where(t[..., None] == 1, 96, 64).astype(np.uint8)
    return np.repeat(out, 3, axis=2)
