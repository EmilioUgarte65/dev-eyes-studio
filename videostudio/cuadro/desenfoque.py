# -*- coding: utf-8 -*-
"""Desenfoque de movimiento: direccional (whip), de zoom (crash zoom) y por subcuadros (promedio de k instantes del
obturador). Funciones puras (no editan la entrada).

    from videostudio.cuadro import desenfoque
    out = desenfoque.direccional(img, angulo=0.0, fuerza=0.04)     # whip horizontal de 4 % del lado corto
    out = desenfoque.zoom(img, (0.5, 0.45), 0.06)                  # crash zoom hacia (x, y) normalizados
    out = desenfoque.subcuadros(lambda nf: render(nf), n=12, k=4)  # promedio de 4 subcuadros alrededor de n

Unidades: `fuerza` = largo del barrido como fracción del lado corto del cuadro (0.04 a 1080 = 43 px). `angulo` en
grados (0 = horizontal, 90 = vertical). Imágenes uint8 o float32, 3 o 4 canales.
"""
from __future__ import annotations

import functools
import math


@functools.lru_cache(maxsize=32)
def _kernel_linea(largo: int, angulo: float):
    import cv2
    import numpy as np
    k = np.zeros((largo, largo), np.float32)
    c = (largo - 1) / 2.0
    dx, dy = math.cos(math.radians(angulo)), math.sin(math.radians(angulo))
    for i in range(largo * 3):
        s = (i / (largo * 3 - 1) - 0.5) * (largo - 1)
        x, y = c + dx * s, c + dy * s
        cv2.circle(k, (int(round(x * 8)), int(round(y * 8))), 4, 1.0, -1, lineType=cv2.LINE_AA, shift=3)
    return k / max(float(k.sum()), 1e-6)


def direccional(img, angulo: float, fuerza: float):
    """Barrido direccional. fuerza ≤ 0 (o < 2 px) → el MISMO arreglo."""
    import cv2
    H, W = img.shape[:2]
    largo = int(round(abs(float(fuerza)) * min(W, H)))
    if largo < 2:
        return img
    largo |= 1
    a = float(angulo) % 180.0
    if a < 1e-3 or abs(a - 180.0) < 1e-3:
        return cv2.blur(img, (largo, 1), borderType=cv2.BORDER_REFLECT)
    if abs(a - 90.0) < 1e-3:
        return cv2.blur(img, (1, largo), borderType=cv2.BORDER_REFLECT)
    if largo > 25:   # barrido largo en ángulo: se achica hasta un núcleo de ~25 px (el barrido esconde la pérdida)
        d = max(2, min(8, int(math.ceil(largo / 25.0))))
        peq = cv2.resize(img, (max(2, W // d), max(2, H // d)), interpolation=cv2.INTER_AREA)
        b = cv2.filter2D(peq, -1, _kernel_linea(largo // d | 1, a), borderType=cv2.BORDER_REFLECT)
        return cv2.resize(b, (W, H), interpolation=cv2.INTER_LINEAR)
    return cv2.filter2D(img, -1, _kernel_linea(largo, a), borderType=cv2.BORDER_REFLECT)


def zoom(img, centro, fuerza: float, n: int = 6):
    """Desenfoque radial de zoom hacia `centro` (x, y normalizados): promedio de n escalas 1..1+fuerza."""
    import cv2
    import numpy as np
    f = float(fuerza)
    if f <= 0.002:
        return img
    H, W = img.shape[:2]
    cx, cy = float(centro[0]) * W, float(centro[1]) * H
    acc = img.astype(np.float32)
    for i in range(1, n):
        s = 1.0 + f * i / (n - 1)
        M = np.float32([[s, 0, (1 - s) * cx], [0, s, (1 - s) * cy]])
        acc += cv2.warpAffine(img, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT).astype(np.float32)
    acc /= n
    if img.dtype == np.uint8:
        return np.clip(acc + 0.5, 0, 255).astype(np.uint8)
    return acc.astype(img.dtype)


def offsets(k: int, obturador: float = 0.5) -> list[float]:
    """Instantes (en cuadros, relativos a n) de k subcuadros con obturador de 180° (0.5 cuadro), centrados."""
    k = max(1, int(k))
    if k == 1:
        return [0.0]
    return [((j + 0.5) / k - 0.5) * obturador for j in range(k)]


def subcuadros(fn, n, k: int, obturador: float = 0.5):
    """Promedio de fn(n + d) para k subcuadros d (ver `offsets`). k ≤ 1 → fn(n). Conserva el tipo de fn."""
    import numpy as np
    ds = offsets(k, obturador)
    if len(ds) == 1:
        return fn(n)
    acc, tipo = None, None
    for d in ds:
        im = fn(n + d)
        tipo = im.dtype
        acc = im.astype(np.float32) if acc is None else acc + im
    acc /= len(ds)
    if tipo == np.uint8:
        return np.clip(acc + 0.5, 0, 255).astype(np.uint8)
    return acc.astype(tipo)
