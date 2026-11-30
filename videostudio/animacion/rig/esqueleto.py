# -*- coding: utf-8 -*-
"""Esqueletos 2D: humanoide (COCO-17), cuadrúpedo (AP-10K) y cadena por eje medial para objetos.

Un hueso es {"nombre", "padre" (nombre o None), "inicio": [x, y], "fin": [x, y]} en píxeles de la textura.
La lista va ordenada con los padres antes que los hijos. La rotación de un hueso gira alrededor de `inicio`.
"""
from __future__ import annotations

import numpy as np


def _p(v) -> list:
    return [round(float(v[0]), 2), round(float(v[1]), 2)]


def hueso(nombre, padre, a, b) -> dict:
    return {"nombre": nombre, "padre": padre, "inicio": _p(a), "fin": _p(b)}


def rayo_hasta_borde(mascara: np.ndarray, p, d, max_pasos: int = 4000) -> np.ndarray:
    """Avanza desde p en la dirección d mientras siga dentro de la máscara; devuelve el último punto dentro."""
    h, w = mascara.shape
    d = np.asarray(d, float)
    n = np.linalg.norm(d)
    if n < 1e-9:
        return np.asarray(p, float)
    d = d / n
    q = np.asarray(p, float)
    ultimo = q.copy()
    fuera = 0
    for _ in range(max_pasos):
        q = q + d
        x, y = int(round(q[0])), int(round(q[1]))
        if not (0 <= x < w and 0 <= y < h):
            break
        if mascara[y, x]:
            ultimo = q.copy()
            fuera = 0
        else:
            fuera += 1
            if fuera > 6:  # tolera huecos de contorno de 1-6 px
                break
    return ultimo


# ---------------------------------------------------------------- humanoide
def humanoide(k: np.ndarray, mascara: np.ndarray) -> tuple[list, dict]:
    k = np.asarray(k, float)
    mh = (k[11] + k[12]) / 2
    ms = (k[5] + k[6]) / 2
    alto = np.linalg.norm(ms - mh)
    frente = 1.0 if (k[0, 0] - ms[0]) >= -0.02 * alto else -1.0
    ancho_h = abs(k[5, 0] - k[6, 0])
    de_frente = ancho_h > 0.5 * alto and abs(k[0, 0] - ms[0]) < 0.2 * ancho_h  # vista frontal
    cabeza_fin = rayo_hasta_borde(mascara, k[0], k[0] - ms)
    if np.linalg.norm(cabeza_fin - ms) > 0.9 * alto:  # el pelo o un sombrero no alargan la cabeza sin fin
        cabeza_fin = ms + (cabeza_fin - ms) / np.linalg.norm(cabeza_fin - ms) * 0.9 * alto
    pelvis_fin = mh + (ms - mh) * 0.18
    H = [hueso("pelvis", None, mh, pelvis_fin),
         hueso("torso", "pelvis", mh, ms),
         hueso("cabeza", "torso", ms, cabeza_fin)]
    for lado, (h_, c_, m_) in {"i": (5, 7, 9), "d": (6, 8, 10)}.items():
        mano = rayo_hasta_borde(mascara, k[m_], k[m_] - k[c_])
        ante = float(np.linalg.norm(k[m_] - k[c_])) or 1.0
        lm = float(np.linalg.norm(mano - k[m_]))
        if lm < 0.1 * alto or lm > 0.5 * ante:  # la mano mide ~1/3 del antebrazo (el rayo puede cruzar el cuerpo)
            mano = k[m_] + (k[m_] - k[c_]) * 0.35
        H += [hueso(f"brazo_{lado}", "torso", k[h_], k[c_]),
              hueso(f"antebrazo_{lado}", f"brazo_{lado}", k[c_], k[m_]),
              hueso(f"mano_{lado}", f"antebrazo_{lado}", k[m_], mano)]
    for lado, (c_, r_, t_) in {"i": (11, 13, 15), "d": (12, 14, 16)}.items():
        largo_pie = 0.28 * alto
        base = k[t_] + np.array([0, 0.25 * largo_pie])
        if de_frente:  # de frente el pie apunta hacia abajo y un poco hacia afuera
            afuera = np.sign(k[t_, 0] - mh[0]) or 1.0
            punta = k[t_] + np.array([0.25 * afuera, 1.0]) * 0.45 * largo_pie
        else:
            punta = rayo_hasta_borde(mascara, base, [frente, 0.15])
            if np.linalg.norm(punta - base) < 0.3 * largo_pie:
                punta = base + np.array([frente * largo_pie, 0])
        H += [hueso(f"muslo_{lado}", "pelvis", k[c_], k[r_]),
              hueso(f"pierna_{lado}", f"muslo_{lado}", k[r_], k[t_]),
              hueso(f"pie_{lado}", f"pierna_{lado}", k[t_], punta)]
    ys = np.nonzero(mascara.any(axis=1))[0]
    ancla = [float(mh[0]), float(ys[-1]) if len(ys) else float(max(k[15, 1], k[16, 1]))]
    return H, {"frente": frente, "ancla": ancla, "vista": "frente" if de_frente else None}


# ---------------------------------------------------------------- cuadrúpedo (AP-10K)
def cuadrupedo(k: np.ndarray, mascara: np.ndarray) -> tuple[list, dict]:
    k = np.asarray(k, float)
    cola0, cuello = k[4], k[3]
    frente = 1.0 if cuello[0] >= cola0[0] else -1.0
    cabeza_fin = rayo_hasta_borde(mascara, k[2], k[2] - cuello)
    medio = (cola0 + cuello) / 2
    H = [hueso("lomo", None, medio, cuello),
         hueso("grupa", "lomo", medio, cola0),
         hueso("cabeza", "lomo", cuello, cabeza_fin)]
    fin_cola = rayo_hasta_borde(mascara, cola0, cola0 - cuello)
    if np.linalg.norm(fin_cola - cola0) > 0.08 * np.linalg.norm(cuello - cola0):
        a = cola0
        for i in range(3):
            b = cola0 + (fin_cola - cola0) * (i + 1) / 3
            H.append(hueso(f"cola_{i + 1}", "grupa" if i == 0 else f"cola_{i}", a, b))
            a = b
    patas = {"del_i": (5, 6, 7, "lomo"), "del_d": (8, 9, 10, "lomo"),
             "tras_i": (11, 12, 13, "grupa"), "tras_d": (14, 15, 16, "grupa")}
    for n, (a, b, c, padre) in patas.items():
        H += [hueso(f"muslo_{n}", padre, k[a], k[b]), hueso(f"pata_{n}", f"muslo_{n}", k[b], k[c])]
    ys = np.nonzero(mascara.any(axis=1))[0]
    ancla = [float(medio[0]), float(ys[-1]) if len(ys) else float(k[[7, 10, 13, 16], 1].max())]
    return H, {"frente": frente, "ancla": ancla}


# ---------------------------------------------------------------- objetos: eje medial
def zhang_suen(img: np.ndarray) -> np.ndarray:
    """Adelgazamiento de Zhang-Suen (1984) vectorizado en numpy. img 0/1."""
    img = (img > 0).astype(np.uint8).copy()
    while True:
        cambio = False
        for paso in (0, 1):
            P = np.pad(img, 1)
            p2, p3, p4 = P[:-2, 1:-1], P[:-2, 2:], P[1:-1, 2:]
            p5, p6, p7 = P[2:, 2:], P[2:, 1:-1], P[2:, :-2]
            p8, p9 = P[1:-1, :-2], P[:-2, :-2]
            vec = [p2, p3, p4, p5, p6, p7, p8, p9, p2]
            B = sum(v.astype(np.int16) for v in vec[:8])
            A = sum(((vec[i] == 0) & (vec[i + 1] == 1)).astype(np.int16) for i in range(8))
            if paso == 0:
                c1, c2 = p2 * p4 * p6, p4 * p6 * p8
            else:
                c1, c2 = p2 * p4 * p8, p2 * p6 * p8
            m = (img == 1) & (B >= 2) & (B <= 6) & (A == 1) & (c1 == 0) & (c2 == 0)
            if m.any():
                img[m] = 0
                cambio = True
        if not cambio:
            return img


def _camino_mas_largo(esq: np.ndarray) -> np.ndarray:
    """Diámetro del grafo de píxeles del esqueleto (dos BFS). Devuelve Nx2 (x, y)."""
    ys, xs = np.nonzero(esq)
    if len(xs) < 2:
        return np.stack([xs, ys], 1).astype(float)
    idx = {(int(x), int(y)): i for i, (x, y) in enumerate(zip(xs, ys))}
    vecinos = [(dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy]

    def bfs(s):
        prev = {s: None}
        cola = [s]
        for u in cola:
            x, y = xs[u], ys[u]
            for dx, dy in vecinos:
                v = idx.get((int(x + dx), int(y + dy)))
                if v is not None and v not in prev:
                    prev[v] = u
                    cola.append(v)
        return cola[-1], prev

    a, _ = bfs(0)
    b, prev = bfs(a)
    camino = []
    u = b
    while u is not None:
        camino.append((xs[u], ys[u]))
        u = prev[u]
    return np.array(camino, float)


def _remuestrear(pts: np.ndarray, n: int) -> np.ndarray:
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    s = np.concatenate([[0], np.cumsum(seg)])
    if s[-1] <= 0:
        return np.repeat(pts[:1], n, axis=0)
    t = np.linspace(0, s[-1], n)
    return np.stack([np.interp(t, s, pts[:, 0]), np.interp(t, s, pts[:, 1])], 1)


def _suavizar(pts: np.ndarray, r: int) -> np.ndarray:
    if len(pts) < 2 * r + 2:
        return pts
    ker = np.ones(2 * r + 1) / (2 * r + 1)
    pad = np.concatenate([np.repeat(pts[:1], r, 0), pts, np.repeat(pts[-1:], r, 0)])
    return np.stack([np.convolve(pad[:, 0], ker, "valid"), np.convolve(pad[:, 1], ker, "valid")], 1)


def eje_principal(mascara: np.ndarray, n: int) -> np.ndarray:
    """Línea central por rebanadas perpendiculares al eje principal (PCA): n puntos."""
    ys, xs = np.nonzero(mascara)
    P = np.stack([xs, ys], 1).astype(float)
    c = P.mean(0)
    _, _, vt = np.linalg.svd(P - c, full_matrices=False)
    u = vt[0]
    if abs(u[0]) >= abs(u[1]):
        u = u if u[0] > 0 else -u
    else:
        u = u if u[1] > 0 else -u
    t = (P - c) @ u
    lo, hi = np.percentile(t, 0.5), np.percentile(t, 99.5)
    bordes = np.linspace(lo, hi, n + 1)
    pts = []
    for i in range(n):
        sel = (t >= bordes[i]) & (t <= bordes[i + 1])
        pts.append(P[sel].mean(0) if sel.any() else c + u * (bordes[i] + bordes[i + 1]) / 2)
    pts = np.array(pts)
    # extremos: del centro de la primera/última rebanada al borde real
    ini = c + u * lo + (pts[0] - (c + u * (bordes[0] + bordes[1]) / 2))
    fin = c + u * hi + (pts[-1] - (c + u * (bordes[-2] + bordes[-1]) / 2))
    return np.vstack([ini, pts[1:-1] if n > 2 else pts[:0], fin]) if n >= 2 else np.vstack([ini, fin])


def eje_medial(mascara: np.ndarray, n_puntos: int, metodo: str = "auto") -> tuple[np.ndarray, str]:
    """Puntos (n_puntos x 2) del eje medial. metodo: auto | medial | principal."""
    h, w = mascara.shape
    if metodo in ("auto", "medial"):
        f = min(1.0, 220 / max(h, w))
        import cv2
        peq = cv2.resize(mascara.astype(np.uint8), (max(2, int(w * f)), max(2, int(h * f))),
                         interpolation=cv2.INTER_NEAREST)
        peq = cv2.morphologyEx(peq, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))  # tapa grietas finas
        camino = _camino_mas_largo(zhang_suen(peq)) / f
        if len(camino) >= 4:
            camino = _suavizar(camino, max(1, len(camino) // 25))
            largo = np.linalg.norm(np.diff(camino, axis=0), axis=1).sum()
            ys, xs = np.nonzero(mascara)
            P = np.stack([xs, ys], 1).astype(float)
            _, _, vt = np.linalg.svd(P - P.mean(0), full_matrices=False)
            ext = np.ptp(P @ vt[0])
            cubre = np.ptp(camino @ vt[0]) / max(ext, 1)
            delgado = len(xs) / max(ext, 1) ** 2 < 0.1  # colas, tentáculos, ramas; no logotipos anchos
            if metodo == "medial" or (delgado and cubre > 0.75 and largo < 1.6 * ext):
                return _remuestrear(camino, n_puntos), "medial"
    return eje_principal(mascara, n_puntos), "principal"


def cadena(mascara: np.ndarray, n_huesos: int = 6, raiz: str = "auto", metodo: str = "auto") -> tuple[list, dict]:
    """Cadena de n huesos a lo largo del eje medial. raiz: auto | izquierda | derecha | arriba | abajo | centro."""
    n_huesos = max(1, int(n_huesos))
    ys, xs = np.nonzero(mascara)
    ancho, alto = np.ptp(xs) + 1, np.ptp(ys) + 1
    if raiz == "auto":
        raiz = "izquierda" if ancho >= alto else "abajo"
    if raiz == "centro":
        n_huesos += n_huesos % 2  # par: mitad a cada lado
    pts, usado = eje_medial(mascara, n_huesos + 1, metodo)
    clave = {"izquierda": lambda p: p[0], "derecha": lambda p: -p[0],
             "arriba": lambda p: p[1], "abajo": lambda p: -p[1]}
    if raiz in clave and clave[raiz](pts[-1]) < clave[raiz](pts[0]):
        pts = pts[::-1]
    H = []
    if raiz == "centro":
        m = len(pts) // 2
        c = pts[m]
        H.append(hueso("centro", None, c, c + (pts[m + 1] - c) * 0.25))
        for lado, seq in (("a", pts[m:]), ("b", pts[m::-1])):
            padre = "centro"
            for i in range(len(seq) - 1):
                nombre = f"seg_{lado}{i + 1}"
                H.append(hueso(nombre, padre, seq[i], seq[i + 1]))
                padre = nombre
        ancla = [float(c[0]), float(c[1])]
    else:
        padre = None
        for i in range(len(pts) - 1):
            nombre = f"seg_{i + 1}"
            H.append(hueso(nombre, padre, pts[i], pts[i + 1]))
            padre = nombre
        ancla = [float(pts[0][0]), float(pts[0][1])]
    return H, {"raiz": raiz, "eje": usado, "ancla": ancla}
