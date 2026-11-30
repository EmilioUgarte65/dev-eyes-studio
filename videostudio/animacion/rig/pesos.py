# -*- coding: utf-8 -*-
"""Pesos de skinning. Dos métodos:

- "calor" (por defecto): difusión de calor de huesos (Baran y Popović 2007, "Automatic Rigging and Animation of
  3D Characters", el método de Pinocchio/Blender) sobre la malla 2D: para cada hueso i se resuelve
  (L + H) w_i = H p_i con L el laplaciano uniforme de la malla, H_jj = c / (d_j/paso)^2 (d_j = distancia al hueso
  más cercano) y p_ij = 1 si i es el hueso más cercano de j. Como la difusión va por las aristas de la malla, un
  brazo separado del torso por un hueco transparente no hereda el peso del torso.
- "distancia": w ∝ 1/d^4 (rápido, sin resolver sistemas).
Al final se dejan como mucho 4 huesos por vértice (lo que usa el skinning del actor) y se normaliza.
"""
from __future__ import annotations

import numpy as np
import scipy.sparse as sp
from scipy.sparse.linalg import factorized

MAX_INFLUENCIAS = 4


def dist_segmentos(P: np.ndarray, huesos: list) -> np.ndarray:
    """Distancias (N x B) de cada punto a cada hueso (segmento inicio-fin)."""
    D = np.empty((len(P), len(huesos)))
    for j, b in enumerate(huesos):
        a, c = np.array(b["inicio"], float), np.array(b["fin"], float)
        ab = c - a
        L2 = float(ab @ ab)
        t = np.zeros(len(P)) if L2 < 1e-9 else np.clip(((P - a) @ ab) / L2, 0, 1)
        D[:, j] = np.linalg.norm(P - (a + t[:, None] * ab), axis=1)
    return D


def laplaciano(n: int, tri: np.ndarray) -> sp.csr_matrix:
    i = np.concatenate([tri[:, 0], tri[:, 1], tri[:, 2], tri[:, 1], tri[:, 2], tri[:, 0]])
    j = np.concatenate([tri[:, 1], tri[:, 2], tri[:, 0], tri[:, 0], tri[:, 1], tri[:, 2]])
    A = sp.coo_matrix((np.ones(len(i)), (i, j)), shape=(n, n)).tocsr()
    A.data[:] = 1.0  # aristas repetidas cuentan una vez
    deg = np.asarray(A.sum(axis=1)).ravel()
    return (sp.diags(deg) - A).tocsc()


def recortar(W: np.ndarray, k: int = MAX_INFLUENCIAS, minimo: float = 0.01) -> tuple[np.ndarray, np.ndarray]:
    """W (N x B) -> (indices N x k, valores N x k) normalizados."""
    k = min(k, W.shape[1])
    idx = np.argsort(-W, axis=1)[:, :k]
    val = np.take_along_axis(W, idx, axis=1)
    val[val < minimo] = 0
    s = val.sum(1, keepdims=True)
    sin = s[:, 0] <= 0
    val[sin, 0], s[sin] = 1.0, 1.0
    val = val / s
    idx[val == 0] = 0
    return idx.astype(int), np.round(val, 4)


def radios(mascara: np.ndarray, huesos: list, minimo: float = 4.0) -> np.ndarray:
    """Grosor local de cada hueso: mediana de la transformada de distancia (px hasta el borde de la máscara) en
    el tramo central del hueso. El torso es grueso y el brazo delgado: normalizar la distancia por este radio
    evita que los huesos delgados pegados al cuerpo se coman los costados del torso."""
    import cv2
    dt = cv2.distanceTransform((mascara > 0).astype(np.uint8), cv2.DIST_L2, 5)
    h, w = dt.shape
    out = []
    for b in huesos:
        a, c = np.array(b["inicio"], float), np.array(b["fin"], float)
        q = a + (c - a) * np.linspace(0.2, 0.8, 9)[:, None]
        qi = np.clip(q.round().astype(int), 0, [w - 1, h - 1])
        v = dt[qi[:, 1], qi[:, 0]]
        v = v[v > 0]
        out.append(max(minimo, float(np.median(v)) if len(v) else minimo))
    return np.array(out)


def calcular(vertices: np.ndarray, triangulos: np.ndarray, huesos: list, paso: float,
             metodo: str = "calor", rigidez: float = 1.0, radio: np.ndarray | None = None,
             nitidez: float = 1.0) -> tuple[np.ndarray, np.ndarray]:
    P = np.asarray(vertices, float)
    D = dist_segmentos(P, huesos)
    if len(huesos) == 1:
        return np.zeros((len(P), 1), int), np.ones((len(P), 1))
    # distancia relativa al grosor de cada hueso (si se conoce), en la escala del grosor mediano
    if radio is not None and len(radio) == len(huesos):
        D = D / np.asarray(radio)[None, :] * float(np.median(radio))
    if metodo == "distancia":
        W = 1.0 / np.maximum(D / paso, 0.3) ** 4
        return recortar(W)
    n = len(P)
    cerca = D.argmin(1)
    dmin = np.maximum(D[np.arange(n), cerca] / paso, 0.5)
    h = rigidez / dmin ** 2
    L = laplaciano(n, np.asarray(triangulos, int))
    resolver = factorized((L + sp.diags(h)).tocsc())
    W = np.empty((n, len(huesos)))
    for j in range(len(huesos)):
        W[:, j] = resolver(h * (cerca == j))
    W = np.clip(W, 0, None)
    if nitidez != 1:  # >1: transiciones más cortas entre huesos (menos "tela" estirada en dibujos de una capa)
        W = W ** nitidez
    return recortar(W)
