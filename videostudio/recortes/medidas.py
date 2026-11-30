# -*- coding: utf-8 -*-
"""Medidas de calidad de los recortes (las de los criterios §9.1 H del contrato; las usan pruebas y el crítico).

    from videostudio.recortes import medidas
    medidas.contorno(capa_sin_sombra, mascara)   # {"ancho_px1080_p50", "p10", "p90"}
    medidas.halo(capa_sin_sombra, mascara, 10)   # fracción de alfa > 0.02 fuera de la máscara dilatada
"""
from __future__ import annotations

import numpy as np


def _binaria(m, W, H):
    import cv2
    m = np.asarray(m, np.float32)
    if m.shape != (H, W):
        m = cv2.resize(m, (W, H), interpolation=cv2.INTER_LINEAR)
    return (m >= 0.5).astype(np.uint8)


def contorno(capa: np.ndarray, mascara) -> dict:
    """Ancho del contorno de un sticker SIN giro ni escala: distancia de la orilla exterior (alfa ≥ 0.5) a la
    silueta de la persona, en px@1080. Se ignoran los 3 px junto al borde del cuadro."""
    import cv2
    H, W = capa.shape[:2]
    b = _binaria(mascara, W, H)
    a = (capa[..., 3] >= 0.5).astype(np.uint8)
    orilla = a & (1 - cv2.erode(a, np.ones((3, 3), np.uint8)))
    orilla[:3, :] = orilla[-3:, :] = 0
    orilla[:, :3] = orilla[:, -3:] = 0
    orilla &= (1 - b)
    d = cv2.distanceTransform((1 - b).astype(np.uint8), cv2.DIST_L2, 5)
    v = d[orilla > 0]
    if v.size == 0:
        return {"ancho_px1080_p50": 0.0, "p10": 0.0, "p90": 0.0, "n": 0}
    f = 1080.0 / min(W, H)
    return {"ancho_px1080_p50": round(float(np.median(v)) * f, 2), "p10": round(float(np.percentile(v, 10)) * f, 2),
            "p90": round(float(np.percentile(v, 90)) * f, 2), "n": int(v.size)}


def halo(capa: np.ndarray, mascara, contorno_px1080: float, *, holgura_px1080: float = 3.0) -> dict:
    """Fracción de píxeles con alfa > 0.02 (y de alfa intermedio 0.02–0.98) FUERA de la silueta dilatada
    `contorno + holgura` (sin halo: ~0). Medir sin sombra ni giro."""
    import cv2
    H, W = capa.shape[:2]
    b = _binaria(mascara, W, H)
    r = (contorno_px1080 + holgura_px1080) * min(W, H) / 1080.0
    k = max(3, int(round(r)) * 2 + 1)
    zona = cv2.dilate(b, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    fuera = zona == 0
    a = capa[..., 3][fuera]
    if a.size == 0:
        return {"alfa_fuera": 0.0, "alfa_intermedio_fuera": 0.0}
    return {"alfa_fuera": round(float((a > 0.02).mean()), 5),
            "alfa_intermedio_fuera": round(float(((a > 0.02) & (a < 0.98)).mean()), 5)}


def franja(capa: np.ndarray, img_u8: np.ndarray, mascara, contorno_px1080: float) -> dict:
    """Contaminación junto a la silueta: en el anillo de 2 px por FUERA de la persona (que debe verse del color del
    contorno), diferencia media con el blanco. Un halo del fondo (oscuro o de color) la sube."""
    import cv2
    H, W = capa.shape[:2]
    b = _binaria(mascara, W, H)
    anillo = cv2.dilate(b, np.ones((5, 5), np.uint8)) & (1 - b)
    sobre_blanco = capa[..., :3] + (1.0 - capa[..., 3:4])          # componer sobre blanco
    v = sobre_blanco[anillo > 0]
    if v.size == 0:
        return {"dif_blanco_media": 0.0}
    return {"dif_blanco_media": round(float(np.abs(1.0 - v).mean()), 4)}
