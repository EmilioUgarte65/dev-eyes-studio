# -*- coding: utf-8 -*-
"""GESTOS con pose (rtmlib/RTMPose, Apache-2.0; el mismo modelo que el auto-rig y el mocap): levantar la mano,
aplaudir, saltar y señalar. Local; se corre SOLO cuando una regla lo pide (es la etapa más pesada: ~5 cuadros/s).

Clasificación con reglas geométricas sobre COCO-17 (y crece hacia abajo; T = largo del torso hombro-cadera):
    levantar la mano  muñeca por encima de la nariz (o del hombro - 0.35 T) >= 0.4 s
    aplaudir          muñecas juntas (< 0.5 del ancho de hombros) y separándose >= 2 veces en 1.6 s
    saltar            la cadera sube > 0.18 T y baja en <= 1.0 s
    señalar           brazo estirado (codo > 150°) y muñeca lejos del hombro a lo ancho (> 0.8 T) >= 0.5 s
Entrega {"gestos": [[t0, t1, "levantar la mano", conf], ...], "fps", "n", "tiempo_s"} (s del archivo fuente).
"""
from __future__ import annotations

import time

import numpy as np

NARIZ, HOM_I, HOM_D, CODO_I, CODO_D, MUN_I, MUN_D, CAD_I, CAD_D = 0, 5, 6, 7, 8, 9, 10, 11, 12
GESTOS = ("levantar la mano", "aplaudir", "saltar", "señalar")


def _runs(mask: np.ndarray, fps: float, minimo: float) -> list[tuple[float, float]]:
    out, i, n = [], 0, len(mask)
    while i < n:
        if mask[i]:
            j = i
            while j + 1 < n and mask[j + 1]:
                j += 1
            if (j - i + 1) / fps >= minimo:
                out.append((i / fps, (j + 1) / fps))
            i = j + 1
        else:
            i += 1
    return out


def _angulo(a, b, c) -> np.ndarray:
    v1, v2 = a - b, c - b
    cos = (v1 * v2).sum(-1) / (np.linalg.norm(v1, axis=-1) * np.linalg.norm(v2, axis=-1) + 1e-6)
    return np.degrees(np.arccos(np.clip(cos, -1, 1)))


def clasificar(puntos: np.ndarray, puntajes: np.ndarray, fps: float, umbral: float = 0.3) -> list[list]:
    """puntos (N,17,2), puntajes (N,17) -> [[t0, t1, gesto, conf]]."""
    P, S = np.asarray(puntos, float), np.asarray(puntajes, float)
    if len(P) < 3:
        return []
    ok = lambda *ks: np.all(S[:, ks] > umbral, axis=1)  # noqa: E731
    hom = (P[:, HOM_I] + P[:, HOM_D]) / 2
    cad = (P[:, CAD_I] + P[:, CAD_D]) / 2
    T = np.median(np.linalg.norm(cad - hom, axis=1)[ok(HOM_I, HOM_D, CAD_I, CAD_D)] if ok(HOM_I, HOM_D, CAD_I, CAD_D).any() else [100.0])
    ancho_h = np.linalg.norm(P[:, HOM_I] - P[:, HOM_D], axis=1)
    out = []
    # levantar la mano
    for mun, h in ((MUN_I, HOM_I), (MUN_D, HOM_D)):
        arriba = ok(mun, h) & ((P[:, mun, 1] < P[:, NARIZ, 1]) & ok(NARIZ) | (P[:, mun, 1] < P[:, h, 1] - 0.35 * T))
        out += [[a, b, "levantar la mano", 0.8] for a, b in _runs(arriba, fps, 0.4)]
    # aplaudir: oscilación de la distancia entre muñecas con mínimos cerca
    d = np.linalg.norm(P[:, MUN_I] - P[:, MUN_D], axis=1) / (ancho_h + 1e-6)
    valido = ok(MUN_I, MUN_D, HOM_I, HOM_D)
    junt = valido & (d < 0.5)
    golpes = [i for i in range(1, len(d) - 1) if junt[i] and d[i] <= d[i - 1] and d[i] <= d[i + 1]
              and (d[i - 1] - d[i] > 0.08 or d[i + 1] - d[i] > 0.08)]
    k = 0
    while k < len(golpes):
        j = k
        while j + 1 < len(golpes) and (golpes[j + 1] - golpes[j]) / fps <= 0.8:
            j += 1
        if j - k + 1 >= 2:
            out.append([golpes[k] / fps, (golpes[j] + 1) / fps, "aplaudir", min(0.9, 0.5 + 0.1 * (j - k + 1))])
        k = j + 1
    # saltar: la cadera sube respecto de su mediana móvil
    if ok(CAD_I, CAD_D).sum() > 5:
        y = cad[:, 1].copy()
        v = ok(CAD_I, CAD_D)
        y[~v] = np.interp(np.flatnonzero(~v), np.flatnonzero(v), y[v]) if (~v).any() else y[~v]
        w = max(3, int(fps * 2) | 1)
        pad = np.pad(y, w // 2, mode="edge")
        base = np.array([np.median(pad[i:i + w]) for i in range(len(y))])
        alto = (base - y) > 0.18 * T
        out += [[a, b, "saltar", 0.75] for a, b in _runs(alto, fps, 1 / fps) if b - a <= 1.0]
    # señalar
    for h, c, m in ((HOM_I, CODO_I, MUN_I), (HOM_D, CODO_D, MUN_D)):
        v = ok(h, c, m)
        ang = _angulo(P[:, h], P[:, c], P[:, m])
        lejos = np.abs(P[:, m, 0] - P[:, h, 0]) > 0.8 * T
        nivel = (P[:, m, 1] > P[:, h, 1] - 0.4 * T) & (P[:, m, 1] < cad[:, 1])
        out += [[a, b, "señalar", 0.7] for a, b in _runs(v & (ang > 150) & lejos & nivel, fps, 0.5)]
    out.sort(key=lambda g: g[0])
    return [[round(a, 2), round(b, 2), g, c] for a, b, g, c in out]


def analizar_pose(medio: dict, params: dict, log=print) -> dict:
    t0 = time.perf_counter()
    from videostudio.animacion.rig import mocap
    log(f"  contenido: pose para gestos ({params['fps']} cuadros/s, RTMPose)")
    est = mocap.estimar_video(medio["ruta"], fps_objetivo=params["fps"], max_lado=params.get("max_lado", 640))
    g = clasificar(est["puntos"], est["puntajes"], est["fps"])
    return {"gestos": g, "fps": round(est["fps"], 3), "n": est["n"], "tiempo_s": round(time.perf_counter() - t0, 2)}
