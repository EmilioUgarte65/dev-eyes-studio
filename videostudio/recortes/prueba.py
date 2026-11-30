# -*- coding: utf-8 -*-
"""Tira de prueba visual de los recortes: «texto detrás» en varios cuadros + un freeze sticker, y sus medidas.

    python -m videostudio.recortes prueba media/entrevista.mp4 --ss 10 --dur 4 --texto PENDIENTE --salida tira.jpg

La cámara es identidad (la de verdad la pone N): sirve para ver el recorte, no el encuadre final.
"""
from __future__ import annotations

import os

import numpy as np

FUENTES = [r"C:\Windows\Fonts\seguibl.ttf", r"C:\Windows\Fonts\ariblk.ttf", r"C:\Windows\Fonts\arialbd.ttf"]


def capa_texto(W: int, H: int, texto: str, *, y: float = 0.30, color=(255, 214, 10), borde=(20, 32, 70)) -> np.ndarray:
    """Texto gigante (RGBA premultiplicado float32) que ocupa ~92 % del ancho, centrado en `y` (0..1)."""
    from PIL import Image, ImageDraw, ImageFont
    fuente = next((f for f in FUENTES if os.path.isfile(f)), None)
    tam = int(H * 0.16)
    for _ in range(12):
        fnt = ImageFont.truetype(fuente, tam) if fuente else ImageFont.load_default()
        caja = ImageDraw.Draw(Image.new("L", (8, 8))).textbbox((0, 0), texto, font=fnt)
        if caja[2] - caja[0] <= 0.92 * W or not fuente:
            break
        tam = int(tam * 0.92)
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    cx = (W - (caja[2] - caja[0])) / 2 - caja[0]
    cy = y * H - (caja[3] + caja[1]) / 2
    d.text((cx, cy), texto, font=fnt, fill=color + (255,), stroke_width=max(2, tam // 14), stroke_fill=borde + (255,))
    a = np.asarray(im, np.float32) / 255.0
    a[..., :3] *= a[..., 3:4]
    return a


def componer(base_u8: np.ndarray, capa: np.ndarray) -> np.ndarray:
    b = base_u8.astype(np.float32) / 255.0
    out = capa[..., :3] + b * (1.0 - capa[..., 3:4])
    return np.clip(out * 255 + 0.5, 0, 255).astype(np.uint8)


def tira(ruta: str, ss: float, dur: float, cache_dir: str, salida: str, *, texto: str = "PENDIENTE",
         columnas: int = 4, t_freeze: float | None = None, estilo: dict | None = None, escala: float = 0.5) -> dict:
    """Escribe la tira (JPG) y devuelve las medidas: índice de video, índice del freeze, contorno y halo."""
    import cv2
    from . import freeze, lector, mascara, medidas, ocultar_tras_persona, preparar, sticker as stk
    from .sticker import componer_freeze
    info = lector.sondear(ruta)
    W, H = info["ancho"], info["alto"]
    idx = preparar(ruta, ss, dur, info["fps"], cache_dir)
    capa = capa_texto(W, H, texto)
    ts = [ss + dur * (i + 0.5) / columnas for i in range(columnas)]
    cols = []
    for t in ts:
        j = int(np.floor(t * info["fps"] + 1e-3))
        rgb = lector.leer_uno(ruta, j, info["fps"], (W, H))
        m = mascara(idx, t, tam=(W, H))
        cols.append(componer(rgb, ocultar_tras_persona(capa, m)))
    tf = t_freeze if t_freeze is not None else ss + dur / 2
    fz = freeze(ruta, tf, cache_dir)
    jf = int(np.floor(tf * info["fps"] + 1e-3))
    rgb = lector.leer_uno(ruta, jf, info["fps"], (W, H))
    mf = mascara(fz, tf, tam=(W, H))
    e = {"contorno": 10, "giro": -3}
    e.update(estilo or {})
    cols.append(componer_freeze(rgb, mf, e))
    # medidas del sticker: sin sombra, sin giro ni escala
    plano = stk(rgb, mf, {"contorno": e["contorno"], "sombra": 0, "giro": 0, "escala": 1.0})
    med = {"video": idx.get("medidas"), "alta": fz.get("medidas"),
           "contorno": medidas.contorno(plano, mf), "halo": medidas.halo(plano, mf, e["contorno"]),
           "franja": medidas.franja(plano, rgb, mf, e["contorno"])}
    hoja = np.hstack([cv2.copyMakeBorder(c, 0, 0, 0, 6, cv2.BORDER_CONSTANT, value=(30, 30, 30)) for c in cols])
    if escala != 1.0:
        hoja = cv2.resize(hoja, None, fx=escala, fy=escala, interpolation=cv2.INTER_AREA)
    os.makedirs(os.path.dirname(os.path.abspath(salida)), exist_ok=True)
    cv2.imwrite(salida, cv2.cvtColor(hoja, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 90])
    return med
