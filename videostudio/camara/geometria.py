# -*- coding: utf-8 -*-
"""Geometría de la cámara virtual: escala «cubrir», ventana visible, cobertura (la ventana nunca sale de la fuente),
matriz afín para `cv2.warpAffine` y cajas de la fuente llevadas a la salida.

Convenciones (contrato §3 G):
- `cx, cy`: centro de la ventana visible en la FUENTE, normalizado 0..1.
- `zoom`: relativo al ajuste «cubrir» (1.0 = la salida cubre la fuente con el mínimo recorte, cualquier aspecto).
- `rot`: grados; positivo = el contenido gira en sentido horario en pantalla.
- Coordenadas de área: el píxel i ocupa [i, i+1); la matriz trabaja en índices de píxel (centro en i), como OpenCV.

    from videostudio.camara import geometria as geo
    M = geo.matriz({"cx": 0.5, "cy": 0.4, "zoom": 1.2, "rot": 2.0}, (1280, 720), (1080, 1920))
"""
from __future__ import annotations

import math

import numpy as np


def escala_cubrir(src_wh, out_wh) -> float:
    """Píxeles de salida por píxel de fuente con zoom 1 («cubrir»)."""
    return max(float(out_wh[0]) / float(src_wh[0]), float(out_wh[1]) / float(src_wh[1]))


def zoom_minimo(rot_grados, src_wh, out_wh):
    """Zoom mínimo para que la ventana girada `rot` quepa en la fuente (vectorizado)."""
    Ws, Hs = float(src_wh[0]), float(src_wh[1])
    W, H = float(out_wh[0]), float(out_wh[1])
    sc = escala_cubrir(src_wh, out_wh)
    th = np.radians(np.asarray(rot_grados, dtype=np.float64))
    c, s = np.abs(np.cos(th)), np.abs(np.sin(th))
    # media extensión de la ventana (px de fuente) con zoom z:
    #   (W c + H s)/(2 sc z) <= Ws/2  y  (W s + H c)/(2 sc z) <= Hs/2
    zx = (W * c + H * s) / (sc * Ws)
    zy = (W * s + H * c) / (sc * Hs)
    return np.maximum(np.maximum(zx, zy), 1.0)


def limites_centro(zoom, rot_grados, src_wh, out_wh, margen_px: float = 0.0):
    """(xmin, xmax, ymin, ymax) normalizados para el centro de la ventana con ese zoom y giro (vectorizado)."""
    Ws, Hs = float(src_wh[0]), float(src_wh[1])
    W, H = float(out_wh[0]), float(out_wh[1])
    sc = escala_cubrir(src_wh, out_wh)
    z = np.asarray(zoom, dtype=np.float64)
    th = np.radians(np.asarray(rot_grados, dtype=np.float64))
    c, s = np.abs(np.cos(th)), np.abs(np.sin(th))
    ex = (W * c + H * s) / (2 * sc * z) + margen_px
    ey = (W * s + H * c) / (2 * sc * z) + margen_px
    return ex / Ws, 1 - ex / Ws, ey / Hs, 1 - ey / Hs


def matriz(tr: dict, src_wh, out_wh) -> np.ndarray:
    """Matriz afín 2×3 (índices de píxel de la FUENTE → índices de píxel de la SALIDA) para
    `cv2.warpAffine(fuente, M, out_wh)`. Con cx=cy=0.5, zoom 1, rot 0 y mismo tamaño da la identidad exacta."""
    Ws, Hs = float(src_wh[0]), float(src_wh[1])
    W, H = float(out_wh[0]), float(out_wh[1])
    s = escala_cubrir(src_wh, out_wh) * float(tr.get("zoom", 1.0))
    th = math.radians(float(tr.get("rot", 0.0)))
    c, si = math.cos(th), math.sin(th)
    R = np.array([[c, -si], [si, c]], np.float64) * s
    C = np.array([float(tr.get("cx", 0.5)) * Ws, float(tr.get("cy", 0.5)) * Hs])
    t = R @ (np.array([0.5, 0.5]) - C) + np.array([W / 2 - 0.5, H / 2 - 0.5])
    M = np.zeros((2, 3), np.float64)
    M[:, :2] = R
    M[:, 2] = t
    return M


def esquinas_en_fuente(tr: dict, src_wh, out_wh) -> np.ndarray:
    """Las 4 esquinas del cuadro de SALIDA (coordenadas de área) llevadas a la fuente (px de área). 4×2."""
    Ws, Hs = float(src_wh[0]), float(src_wh[1])
    W, H = float(out_wh[0]), float(out_wh[1])
    s = escala_cubrir(src_wh, out_wh) * float(tr.get("zoom", 1.0))
    th = math.radians(float(tr.get("rot", 0.0)))
    c, si = math.cos(th), math.sin(th)
    Rinv = np.array([[c, si], [-si, c]]) / s
    C = np.array([float(tr.get("cx", 0.5)) * Ws, float(tr.get("cy", 0.5)) * Hs])
    o = np.array([[0, 0], [W, 0], [0, H], [W, H]], np.float64) - np.array([W / 2, H / 2])
    return (Rinv @ o.T).T + C


def cubre(tr: dict, src_wh, out_wh, tol_px: float = 1e-6) -> bool:
    """True si la salida completa cae dentro de la fuente (ningún borde fuera)."""
    e = esquinas_en_fuente(tr, src_wh, out_wh)
    return bool((e[:, 0] >= -tol_px).all() and (e[:, 0] <= src_wh[0] + tol_px).all()
                and (e[:, 1] >= -tol_px).all() and (e[:, 1] <= src_wh[1] + tol_px).all())


def caja_a_salida(caja, cx, cy, zoom, rot, src_wh, out_wh):
    """Caja [x, y, w, h] normalizada en la FUENTE → caja envolvente normalizada en la SALIDA (recortada a 0..1), o
    None si queda fuera. Escalares."""
    Ws, Hs = float(src_wh[0]), float(src_wh[1])
    W, H = float(out_wh[0]), float(out_wh[1])
    s = escala_cubrir(src_wh, out_wh) * zoom
    th = math.radians(rot)
    c, si = math.cos(th), math.sin(th)
    x, y, w, h = caja
    pts = np.array([[x, y], [x + w, y], [x, y + h], [x + w, y + h]], np.float64) * np.array([Ws, Hs])
    d = pts - np.array([cx * Ws, cy * Hs])
    ox = s * (c * d[:, 0] - si * d[:, 1]) + W / 2
    oy = s * (si * d[:, 0] + c * d[:, 1]) + H / 2
    x0, x1 = max(0.0, ox.min() / W), min(1.0, ox.max() / W)
    y0, y1 = max(0.0, oy.min() / H), min(1.0, oy.max() / H)
    if x1 - x0 <= 1e-4 or y1 - y0 <= 1e-4:
        return None
    return [round(x0, 4), round(y0, 4), round(x1 - x0, 4), round(y1 - y0, 4)]


def desplazar_centro(cx, cy, dx_px, dy_px, zoom, rot, src_wh, out_wh):
    """Centro de ventana que mueve el CONTENIDO (dx, dy) px de salida (vectorizado): el contenido va a la derecha si
    la ventana va a la izquierda."""
    Ws, Hs = float(src_wh[0]), float(src_wh[1])
    s = escala_cubrir(src_wh, out_wh) * np.asarray(zoom, dtype=np.float64)
    th = np.radians(np.asarray(rot, dtype=np.float64))
    c, si = np.cos(th), np.sin(th)
    # R^{-1} (dx, dy) / s
    ux = (c * dx_px + si * dy_px) / s
    uy = (-si * dx_px + c * dy_px) / s
    return cx - ux / Ws, cy - uy / Hs


def centro_para_sujeto(sx, sy, px, py, zoom, rot, src_wh, out_wh):
    """Centro de ventana que pone el punto de fuente (sx, sy) en el punto de salida (px, py), todo normalizado."""
    W, H = float(out_wh[0]), float(out_wh[1])
    return desplazar_centro(sx, sy, (np.asarray(px) - 0.5) * W, (np.asarray(py) - 0.5) * H, zoom, rot, src_wh, out_wh)


def ventana(zoom, src_wh, out_wh):
    """(ancho, alto) normalizados de la ventana visible en la fuente con ese zoom (sin giro)."""
    sc = escala_cubrir(src_wh, out_wh)
    z = np.asarray(zoom, dtype=np.float64)
    return float(out_wh[0]) / (sc * z * float(src_wh[0])), float(out_wh[1]) / (sc * z * float(src_wh[1]))
