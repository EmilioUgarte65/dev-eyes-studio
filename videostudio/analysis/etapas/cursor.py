# -*- coding: utf-8 -*-
"""Cursor y clics en grabaciones de pantalla (tutoriales), local y ligero (numpy + OpenCV).

Método: cuadros en gris a 5 cuadros/s y 640 px. Entre dos cuadros, si lo que cambió es UNA mancha chica y compacta
(<= ~1.5 % del ancho y del alto, < 0.4 % del área), es el cursor moviéndose: su centro es la posición. Un CLIC es
un cursor que se detiene (>= 0.2 s quieto) seguido de un cambio de pantalla más grande (un menú, un diálogo o una
página que se abre) en <= 1.5 s, o un cambio local alrededor de donde quedó el cursor (botón que se hunde).
Entrega:
    {"movimientos": [[t0, t1, [[t, x, y], ...]]], "clics": [{"t", "x", "y", "conf"}], "fps", "tiempo_s"}
x, y en fracción del cuadro (0-1). Sirve para zoom al clic, seguir el cursor y reglas "cada clic, haz…".
"""
from __future__ import annotations

import time

import numpy as np


def _mancha(diff: np.ndarray, umbral: int = 28):
    import cv2
    m = (diff > umbral).astype(np.uint8)
    n_px = int(m.sum())
    if n_px == 0:
        return None, 0.0
    area = n_px / m.size
    if area > 0.004:
        return None, area
    n, _lab, stats, cent = cv2.connectedComponentsWithStats(m, 8)
    if n < 2:
        return None, area
    k = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    w, h = stats[k, cv2.CC_STAT_WIDTH], stats[k, cv2.CC_STAT_HEIGHT]
    H, W = m.shape
    if w > 0.06 * W or h > 0.08 * H:   # el cursor y su rastro entre dos cuadros caben en ~6 % del ancho
        return None, area
    return (float(cent[k][0] / W), float(cent[k][1] / H)), area


def detectar(cuadros, fps: float) -> dict:
    """`cuadros`: iterable de cuadros BGR o gris (mismo tamaño), a `fps` cuadros/s."""
    import cv2
    prev = None
    pos = []          # (t, x, y) del cursor cuando se movió
    cambios = []      # (t, área) de cambios grandes
    for i, c in enumerate(cuadros):
        g = c if c.ndim == 2 else cv2.cvtColor(c, cv2.COLOR_BGR2GRAY)
        if prev is not None:
            d = cv2.absdiff(g, prev)
            p, area = _mancha(d)
            t = i / fps
            if p:
                pos.append((t, p[0], p[1]))
            elif area > 0.02:
                cambios.append((t, area))
        prev = g
    # movimientos: tramos de posiciones seguidas (huecos <= 0.6 s)
    movs = []
    for t, x, y in pos:
        if movs and t - movs[-1][1] <= 0.6:
            movs[-1][1] = t
            movs[-1][2].append([round(t, 2), round(x, 3), round(y, 3)])
        else:
            movs.append([t, t, [[round(t, 2), round(x, 3), round(y, 3)]]])
    clics = []
    for k, (a, b, pts) in enumerate(movs):
        sig = movs[k + 1][0] if k + 1 < len(movs) else 1e9
        quieto = sig - b
        if quieto < 0.2:
            continue
        x, y = pts[-1][1], pts[-1][2]
        grande = next((tc for tc, _ar in cambios if b < tc <= b + 1.5), None)
        if grande is not None:
            clics.append({"t": round(grande - 1 / fps, 2), "x": x, "y": y, "conf": 0.8})
    # sin cambios grandes: un cursor que se detiene sobre algo y luego hay un cambio mediano también cuenta poco
    movs = [[round(a, 2), round(b + 1 / fps, 2), pts] for a, b, pts in movs if len(pts) >= 2]
    return {"movimientos": movs, "clics": clics, "fps": fps}


def analizar_cursor(medio: dict, params: dict, log=print) -> dict:
    from .. import ffutil
    from .pasada_visual import _tam
    t0 = time.perf_counter()
    ancho, alto, crop = _tam(medio, int(params.get("ancho", 640)))
    log(f"  contenido: cursor y clics ({params['fps']} cuadros/s)")
    r = detectar(ffutil.frames_bajos(medio["ruta"], ancho, params["fps"], alto, crop), params["fps"])
    r["tiempo_s"] = round(time.perf_counter() - t0, 2)
    return r
