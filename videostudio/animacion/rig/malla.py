# -*- coding: utf-8 -*-
"""Malla triangulada dentro del contorno: puntos del contorno (y de los huecos) + rejilla hexagonal interior
+ puntos sobre los huesos -> Delaunay (scipy) -> se quitan los triángulos que caen fuera de la máscara."""
from __future__ import annotations

import cv2
import numpy as np
from scipy.spatial import Delaunay


def _muestrear_contorno(c: np.ndarray, paso: float) -> np.ndarray:
    c = c.reshape(-1, 2).astype(float)
    if len(c) < 3:
        return c
    cerrado = np.vstack([c, c[:1]])
    seg = np.linalg.norm(np.diff(cerrado, axis=0), axis=1)
    s = np.concatenate([[0], np.cumsum(seg)])
    n = max(3, int(s[-1] / paso))
    t = np.linspace(0, s[-1], n, endpoint=False)
    return np.stack([np.interp(t, s, cerrado[:, 0]), np.interp(t, s, cerrado[:, 1])], 1)


def tapar_huecos(m: np.ndarray, area_max: float) -> np.ndarray:
    """Rellena huecos cerrados (no conectados al borde de la imagen) de área menor a area_max. La textura sigue
    siendo transparente ahí; solo cambia la malla (menos agujeros = pesos más suaves)."""
    inv = (m == 0).astype(np.uint8)
    n, et, stats, _ = cv2.connectedComponentsWithStats(np.pad(inv, 1, constant_values=1), connectivity=4)
    fondo = et[0, 0]  # el marco agregado toca todo el fondo exterior
    et = et[1:-1, 1:-1]
    out = m.copy()
    for i in range(1, n):
        if i != fondo and stats[i, cv2.CC_STAT_AREA] <= area_max:
            out[et == i] = 1
    return out


def triangular(mascara: np.ndarray, huesos: list | None = None, paso: float | None = None) -> dict:
    """Devuelve {"vertices": Nx2 float, "triangulos": Mx3 int, "paso": float}."""
    h, w = mascara.shape
    m = (mascara > 0).astype(np.uint8)
    area = float(m.sum())
    if paso is None:
        # ~600-1500 vértices según la forma
        paso = max(4.0, float(np.sqrt(area / 900.0)))
    borde = max(1, int(round(paso * 0.15)))
    ext = cv2.dilate(m, np.ones((2 * borde + 1, 2 * borde + 1), np.uint8))  # la malla cubre el antialias
    ext = tapar_huecos(ext, 0.03 * area)  # huecos chicos (contornos internos, ojos de letras) dentro de la malla
    contornos, _ = cv2.findContours(ext, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    pts = [_muestrear_contorno(c, paso * 0.6) for c in contornos if len(c) >= 3]
    dist = cv2.distanceTransform(ext, cv2.DIST_L2, 5)
    # rejilla hexagonal
    dy = paso * np.sqrt(3) / 2
    filas = np.arange(0, h, dy)
    gx, gy = [], []
    for i, y in enumerate(filas):
        xs = np.arange((paso / 2) * (i % 2), w, paso)
        gx.append(xs)
        gy.append(np.full_like(xs, y))
    G = np.stack([np.concatenate(gx), np.concatenate(gy)], 1)
    gi = np.clip(G.round().astype(int), 0, [w - 1, h - 1])
    G = G[dist[gi[:, 1], gi[:, 0]] > paso * 0.45]
    pts.append(G)
    if huesos:
        for b in huesos:
            a, c = np.array(b["inicio"], float), np.array(b["fin"], float)
            n = max(1, int(np.linalg.norm(c - a) / paso))
            L = a + (c - a) * np.linspace(0, 1, n + 1)[:, None]
            li = np.clip(L.round().astype(int), 0, [w - 1, h - 1])
            pts.append(L[ext[li[:, 1], li[:, 0]] > 0])
    P = np.vstack([p for p in pts if len(p)])
    # quita duplicados cercanos
    clave = np.round(P / (paso * 0.3)).astype(np.int64)
    _, uniq = np.unique(clave, axis=0, return_index=True)
    P = P[np.sort(uniq)]
    tri = Delaunay(P).simplices
    # triángulo válido si centroide y puntos medios de aristas están dentro de la máscara extendida
    def dentro(q):
        qi = np.clip(q.round().astype(int), 0, [w - 1, h - 1])
        return ext[qi[:, 1], qi[:, 0]] > 0
    A, B, C = P[tri[:, 0]], P[tri[:, 1]], P[tri[:, 2]]
    ok = dentro((A + B + C) / 3) & dentro((A + B) / 2) & dentro((B + C) / 2) & dentro((A + C) / 2)
    # y sin aristas larguísimas (puentes sobre huecos)
    lmax = np.maximum(np.maximum(np.linalg.norm(A - B, axis=1), np.linalg.norm(B - C, axis=1)),
                      np.linalg.norm(A - C, axis=1))
    ok &= lmax < paso * 3.0
    tri = tri[ok]
    usados = np.unique(tri)
    nuevo = -np.ones(len(P), int)
    nuevo[usados] = np.arange(len(usados))
    return {"vertices": P[usados], "triangulos": nuevo[tri], "paso": float(paso)}
