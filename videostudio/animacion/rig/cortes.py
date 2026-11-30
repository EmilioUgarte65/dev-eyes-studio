# -*- coding: utf-8 -*-
"""Cortes de malla entre partes que no deben arrastrarse entre sí (antebrazo pegado al torso, guante pegado al
muslo, pierna izquierda pegada a la derecha).

En un dibujo de una sola capa, un brazo que toca el cuerpo comparte vértices con él; al levantarlo se estira una
"tela" entre ambos. Aquí cada triángulo toma su hueso dominante y, si un vértice lo comparten triángulos de huesos
incompatibles, se duplica (una copia por grupo) y cada copia conserva solo los pesos de su grupo. No se borra
ningún triángulo: en reposo se ve igual; al moverse, las partes se separan limpias.

Compatibles: el mismo hueso, padre-hijo directo, o dos huesos que no son de extremidad (sin sufijo _i/_d ni cola).
"""
from __future__ import annotations

import numpy as np


def _es_miembro(nombre: str) -> bool:
    return nombre.endswith(("_i", "_d")) or nombre.startswith("cola_")


def compatibles(huesos: list) -> np.ndarray:
    n = len(huesos)
    idx = {b["nombre"]: i for i, b in enumerate(huesos)}
    C = np.eye(n, dtype=bool)
    for i, b in enumerate(huesos):
        p = idx.get(b.get("padre"))
        if p is not None:
            C[i, p] = C[p, i] = True
    miembro = np.array([_es_miembro(b["nombre"]) for b in huesos])
    C |= (~miembro[:, None]) & (~miembro[None, :])
    return C


def cortar(V: np.ndarray, T: np.ndarray, I: np.ndarray, W: np.ndarray, huesos: list):
    """V (N,2), T (M,3), I/W (N,4). Devuelve (V2, T2, I2, W2, n_duplicados)."""
    C = compatibles(huesos)
    nb = len(huesos)
    # hueso dominante por triángulo (suma de pesos de sus 3 vértices)
    acc = np.zeros((len(T), nb))
    for c in range(3):
        v = T[:, c]
        for j in range(I.shape[1]):
            np.add.at(acc, (np.arange(len(T)), I[v, j]), W[v, j])
    dom = acc.argmax(1)
    # por vértice: dominantes de sus triángulos
    inc: dict[int, set] = {}
    for t, tri in enumerate(T):
        for v in tri:
            inc.setdefault(int(v), set()).add(int(dom[t]))
    V2, I2, W2 = [*V], [*I], [*W]
    T2 = T.copy()
    copia: dict[tuple[int, int], int] = {}  # (vértice, grupo) -> índice nuevo
    grupo_de: dict[tuple[int, int], int] = {}
    dups = 0
    for v, bs in inc.items():
        if len(bs) < 2:
            continue
        # componentes de compatibilidad entre los huesos que tocan el vértice
        bs = sorted(bs)
        comp = {b: b for b in bs}

        def raiz(x):
            while comp[x] != x:
                x = comp[x]
            return x
        for a in bs:
            for b in bs:
                if a < b and C[a, b]:
                    comp[raiz(b)] = raiz(a)
        grupos = {}
        for b in bs:
            grupos.setdefault(raiz(b), []).append(b)
        if len(grupos) < 2:
            continue
        # el grupo con más peso en el vértice se queda el original
        peso_g = {g: sum(W[v, j] for j in range(I.shape[1]) if any(C[I[v, j], b] for b in m)) for g, m in grupos.items()}
        orden = sorted(grupos, key=lambda g: -peso_g[g])
        for k, g in enumerate(orden):
            miembros = grupos[g]
            permitido = np.array([any(C[I[v, j], b] for b in miembros) for j in range(I.shape[1])])
            w = np.where(permitido, W[v], 0.0)
            ii = I[v].copy()
            if w.sum() <= 1e-6:
                ii, w = np.array([miembros[0], 0, 0, 0]), np.array([1.0, 0, 0, 0])
            w = w / w.sum()
            if k == 0:
                I2[v], W2[v] = ii, w
                nuevo = v
            else:
                nuevo = len(V2)
                V2.append(V[v].copy()); I2.append(ii); W2.append(w)
                dups += 1
            for b in miembros:
                grupo_de[(v, b)] = nuevo
    if dups:
        for t, tri in enumerate(T):
            for c, v in enumerate(tri):
                nv = grupo_de.get((int(v), int(dom[t])))
                if nv is not None:
                    T2[t, c] = nv
    return np.array(V2), T2, np.array(I2, int), np.round(np.array(W2), 4), dups
