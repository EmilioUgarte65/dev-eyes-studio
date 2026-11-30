"""Mosaicos (contact sheets) JPG de baja resolución: una celda por segmento con su id y tiempo.

Se generan desde las miniaturas que ya guardó el análisis (no vuelven a decodificar el video).
Una hoja de 4x4 celdas de 240 px pesa ~40-70 KB y cuesta del orden de 500-700 tokens de imagen,
así que el LLM solo las mira si hace falta (se adjuntan con la herramienta Read).
"""
from __future__ import annotations

import os

import numpy as np
from PIL import Image, ImageDraw, ImageFont

CELDA_ANCHO = 240
COLUMNAS = 4
FILAS = 4


def _fuente(tam: int):
    for nombre in ("seguisb.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(nombre, tam)
        except OSError:
            continue
    return ImageFont.load_default()


def _mini_cercana(minis: list, t: float) -> np.ndarray:
    tiempos = np.array([m[0] for m in minis])
    return minis[int(np.argmin(np.abs(tiempos - t)))][1]


def generar_mosaicos(segmentos: list[dict], minis: list, carpeta: str, prefijo: str,
                     incluir_muertos: bool = False) -> list[str]:
    """Crea las hojas y anota en cada segmento `mos` = [n_hoja, n_celda] (base 1). Devuelve rutas."""
    if not minis or not segmentos:
        return []
    os.makedirs(carpeta, exist_ok=True)
    h0, w0 = minis[0][1].shape[:2]
    cw = CELDA_ANCHO
    ch = max(24, int(round(cw * h0 / w0)))
    banda = 18
    fuente = _fuente(13)
    elegidos = [s for s in segmentos if incluir_muertos or not s.get("muerto")]
    por_hoja = COLUMNAS * FILAS
    rutas = []
    for n_hoja, k in enumerate(range(0, len(elegidos), por_hoja), 1):
        grupo = elegidos[k:k + por_hoja]
        filas = (len(grupo) + COLUMNAS - 1) // COLUMNAS
        hoja = Image.new("RGB", (COLUMNAS * cw, filas * (ch + banda)), (16, 16, 16))
        dib = ImageDraw.Draw(hoja)
        for j, s in enumerate(grupo):
            t = s.get("pico", (s["t0"] + s["t1"]) / 2)
            bgr = _mini_cercana(minis, t)
            img = Image.fromarray(bgr[..., ::-1]).resize((cw, ch), Image.BILINEAR)
            x, y = (j % COLUMNAS) * cw, (j // COLUMNAS) * (ch + banda)
            hoja.paste(img, (x, y + banda))
            dib.text((x + 3, y + 1), f"{s['id']}  {s['t0']:.1f}-{s['t1']:.1f}s",
                     fill=(255, 210, 63), font=fuente)
            s["mos"] = [n_hoja, j + 1]
        ruta = os.path.join(carpeta, f"{prefijo}_{n_hoja:02d}.jpg")
        hoja.save(ruta, "JPEG", quality=70, optimize=True)
        rutas.append(ruta)
    return rutas
