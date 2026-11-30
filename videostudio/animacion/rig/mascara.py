# -*- coding: utf-8 -*-
"""Máscara de la figura: carga la imagen, quita el fondo y recorta la figura (o un cuadro de una hoja de sprites).

Orden para quitar el fondo:
  1. Si el PNG ya trae alfa útil (hay píxeles transparentes), se usa tal cual.
  2. Si no, rembg (MIT) con el modelo `isnet-general-use` (se baja la 1.ª vez, ~170 MB) si está instalado.
  3. Si rembg no está: relleno por inundación desde los bordes con el color de fondo dominante (sirve para
     fondos lisos: dibujos escaneados, capturas con fondo blanco, etc.).
"""
from __future__ import annotations

import numpy as np
from PIL import Image

try:  # cv2 viene en requirements-analisis (opencv-python)
    import cv2
except Exception:  # pragma: no cover
    cv2 = None

_SESIONES_REMBG: dict = {}


def cargar_rgba(ruta_o_bytes) -> np.ndarray:
    """Imagen (ruta, bytes o PIL) como arreglo HxWx4 uint8."""
    if isinstance(ruta_o_bytes, (bytes, bytearray)):
        import io
        im = Image.open(io.BytesIO(ruta_o_bytes))
    elif isinstance(ruta_o_bytes, Image.Image):
        im = ruta_o_bytes
    else:
        im = Image.open(ruta_o_bytes)
    return np.array(im.convert("RGBA"))


def tiene_alfa_util(rgba: np.ndarray) -> bool:
    a = rgba[..., 3]
    return float((a < 200).mean()) > 0.01


def _fondo_por_inundacion(rgba: np.ndarray, tolerancia: int = 28) -> np.ndarray:
    """Alfa 0/255 quitando el color de fondo conectado a los bordes (fondos lisos)."""
    rgb = rgba[..., :3].astype(np.int16)
    h, w = rgb.shape[:2]
    borde = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]])
    colores, cuentas = np.unique(borde // 8, axis=0, return_counts=True)
    fondo = colores[cuentas.argmax()] * 8 + 4
    parecido = (np.abs(rgb - fondo).max(axis=2) <= tolerancia).astype(np.uint8)
    if cv2 is None:
        return np.where(parecido > 0, 0, 255).astype(np.uint8)
    n, etiquetas = cv2.connectedComponents(parecido, connectivity=4)
    en_borde = np.unique(np.concatenate([etiquetas[0], etiquetas[-1], etiquetas[:, 0], etiquetas[:, -1]]))
    en_borde = en_borde[en_borde > 0]
    es_fondo = np.isin(etiquetas, en_borde) & (parecido > 0)
    return np.where(es_fondo, 0, 255).astype(np.uint8)


def quitar_fondo(rgba: np.ndarray, metodo: str = "auto") -> tuple[np.ndarray, str]:
    """Devuelve (rgba con alfa de la figura, método usado). metodo: auto | alfa | rembg | inundacion."""
    if metodo in ("auto", "alfa") and tiene_alfa_util(rgba):
        return rgba, "alfa"
    if metodo in ("auto", "rembg"):
        try:
            from rembg import new_session, remove
            ses = _SESIONES_REMBG.get("isnet")
            if ses is None:
                ses = _SESIONES_REMBG["isnet"] = new_session("isnet-general-use")
            out = np.array(remove(Image.fromarray(rgba), session=ses).convert("RGBA"))
            return out, "rembg:isnet-general-use"
        except Exception:
            if metodo == "rembg":
                raise
    out = rgba.copy()
    out[..., 3] = _fondo_por_inundacion(rgba)
    return out, "inundacion"


def celdas(alfa: np.ndarray, umbral: int = 16) -> list[tuple[int, int, int, int]]:
    """Cuadros de una hoja de sprites: grupos de columnas con contenido separados por columnas vacías.
    Devuelve bboxes (x0, y0, x1, y1) exclusivos, de izquierda a derecha."""
    col = (alfa > umbral).any(axis=0)
    cajas = []
    x = 0
    w = len(col)
    min_hueco = max(4, w // 200)
    while x < w:
        if not col[x]:
            x += 1
            continue
        x0 = x
        vacias = 0
        while x < w and vacias < min_hueco:
            vacias = vacias + 1 if not col[x] else 0
            x += 1
        x1 = x - vacias
        filas = np.nonzero((alfa[:, x0:x1] > umbral).any(axis=1))[0]
        if len(filas):
            cajas.append((x0, int(filas[0]), x1, int(filas[-1]) + 1))
    # descarta motas (menos del 5 % del área de la mayor)
    if cajas:
        areas = [(c[2] - c[0]) * (c[3] - c[1]) for c in cajas]
        mayor = max(areas)
        cajas = [c for c, a in zip(cajas, areas) if a >= 0.05 * mayor]
    return cajas


def limpiar(mascara: np.ndarray, min_rel: float = 0.01) -> np.ndarray:
    """Quita componentes pequeñas (ruido); conserva huecos reales (letras, asas)."""
    m = (mascara > 0).astype(np.uint8)
    if cv2 is None:
        return m
    n, et, stats, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    if n <= 2:
        return m
    areas = stats[1:, cv2.CC_STAT_AREA]
    grande = areas.max()
    keep = np.zeros(n, np.uint8)
    keep[1:] = (areas >= min_rel * grande).astype(np.uint8)
    return keep[et]


def preparar(rgba: np.ndarray, cuadro: int | None = None, max_lado: int = 1024, margen: float = 0.04,
             metodo_fondo: str = "auto") -> dict:
    """Quita fondo, elige el cuadro, recorta con margen y escala. Devuelve textura RGBA (alfa = máscara),
    máscara 0/1, y datos del recorte (en píxeles de la imagen original)."""
    rgba, metodo = quitar_fondo(rgba, metodo_fondo)
    alfa = rgba[..., 3]
    if cuadro is None:  # imagen completa = una figura (no se parte como hoja de sprites)
        ys, xs = np.nonzero(alfa > 16)
        if not len(xs):
            raise ValueError("La imagen no tiene figura (todo transparente o no se pudo quitar el fondo)")
        cajas = [(int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)]
    else:
        cajas = celdas(alfa)
    if not cajas:
        raise ValueError("La imagen no tiene figura (todo transparente o no se pudo quitar el fondo)")
    idx = 0 if cuadro is None else max(0, min(int(cuadro), len(cajas) - 1))
    x0, y0, x1, y1 = cajas[idx]
    pad = int(round(max(x1 - x0, y1 - y0) * margen))
    H, W = alfa.shape
    ex0, ey0, ex1, ey1 = x0 - pad, y0 - pad, x1 + pad, y1 + pad  # margen aunque la figura toque el borde de la foto
    x0, y0, x1, y1 = max(0, ex0), max(0, ey0), min(W, ex1), min(H, ey1)
    rec = rgba[y0:y1, x0:x1].copy()
    borde = (y0 - ey0, ey1 - y1, x0 - ex0, ex1 - x1)
    # si hay más cuadros, borra lo que no sea del cuadro elegido dentro del recorte
    if len(cajas) > 1:
        cx0, cy0, cx1, cy1 = cajas[idx]
        solo = np.zeros(rec.shape[:2], bool)
        solo[max(0, cy0 - y0):cy1 - y0, max(0, cx0 - x0):cx1 - x0] = True
        rec[..., 3] = np.where(solo, rec[..., 3], 0)
    if any(borde):
        rec = np.pad(rec, ((borde[0], borde[1]), (borde[2], borde[3]), (0, 0)))
        x0, y0 = ex0, ey0
    escala = min(1.0, max_lado / max(rec.shape[0], rec.shape[1]))
    from .piezas import es_pixel_art
    bloque = es_pixel_art(rec)
    if bloque and escala < 1.0:  # pixel art: escala entera de sus píxeles, sin suavizar (bordes nítidos)
        nativo = 1.0 / bloque
        k = max(1, int(escala / nativo))
        escala = k * nativo
    if escala < 1.0:
        im = Image.fromarray(rec).resize((max(1, round(rec.shape[1] * escala)), max(1, round(rec.shape[0] * escala))),
                                         Image.NEAREST if bloque else Image.LANCZOS)
        rec = np.array(im)
    masc = limpiar(rec[..., 3] > 127)
    rec[..., 3] = np.where(masc > 0, rec[..., 3], 0)
    return {"textura": rec, "mascara": masc, "recorte": [int(x0), int(y0), int(x1), int(y1)],
            "escala": float(escala), "cuadro": idx, "cuadros": len(cajas), "fondo": metodo}


def sobre_blanco(rgba: np.ndarray) -> np.ndarray:
    """RGB (uint8) compuesto sobre blanco, para los modelos de pose."""
    f = rgba[..., 3:4].astype(np.float32) / 255.0
    return (rgba[..., :3].astype(np.float32) * f + 255.0 * (1 - f)).astype(np.uint8)
