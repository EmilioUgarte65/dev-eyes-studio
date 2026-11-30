# -*- coding: utf-8 -*-
"""Regenera las miniaturas y muestras de 4 s de cada estilo: `python -m videostudio.movimiento.muestras_crear [estilo…]`."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile

from . import salida
from .catalogo import CATALOGO, MUESTRAS

COLORES = {"cinetico": ("#5B3DF5", "#FFD43B"), "hype": ("#E5261F", "#FFC400"), "geometrico": ("#1F5EFF", "#FF5C35"),
           "liquido": ("#7C3AED", "#FF6FB1"), "producto": ("#6C4DFF", "#FF7AB6"), "neon": ("#FF2D95", "#22D3EE"),
           "editorial": ("#B3261E", None), "cristal": ("#3B82F6", "#F472B6"), "datos": ("#10B981", "#38BDF8"),
           "vhs": ("#FF3D81", "#00E5FF"), "papel": ("#F4511E", "#2E7D6B"), "lujo": ("#0F3D3E", None),
           "comic": ("#FF3B30", "#FFD60A"), "brutal": ("#FF6AD5", "#B8F23A")}
TEXTO = {"cinetico": "Dilo *fuerte*", "liquido": "Fluye *suave*", "producto": "Míralo en *3D*", "neon": "Noche *eléctrica*",
         "editorial": "Una *buena* historia", "cristal": "Claro como *cristal*", "datos": "Los números *hablan*", "vhs": "Vuelve a *los 90*",
         "papel": "Hecho *a mano*", "lujo": "El arte de *lo mínimo*", "hype": "¡A *romperla*!", "comic": "¡Súper *oferta*!",
         "geometrico": "Orden y *ritmo*", "brutal": "Sin *miedo*"}
SEGUNDA = {"datos": {"valor": 92, "sufijo": "%", "etiqueta": "de avance"}, "producto": {"tipo": "imagen", "titulo": "En tu mano"},
           "hype": {"valor": 24, "sufijo": "h", "etiqueta": "para empezar"}, "comic": {"valor": 50, "prefijo": "-", "sufijo": "%", "etiqueta": "hoy"}}


def crear(ids=None) -> None:
    os.makedirs(MUESTRAS, exist_ok=True)
    for e in ids or CATALOGO:
        c, c2 = COLORES[e]
        p = {"estilo": e, "aspecto": "9:16", "titulo": e, "marca": {"nombre": CATALOGO[e]["nombre"], "color": c, **({"color2": c2} if c2 else {})},
             "escenas": [{"titulo": TEXTO[e], "dur": 2.0},
                         {**SEGUNDA.get(e, {"titulo": "Ideal para", "items": [x.strip().capitalize() for x in CATALOGO[e]["cuando"].split("(")[0].split(",")[:3]]}), "dur": 2.0}]}
        with open(os.path.join(MUESTRAS, e + ".jpg"), "wb") as fh:
            fh.write(salida.hoja(p, tiempos=[1.15], corto=360, cols=1, sinTiempo=True, max_kb=60, subs=8))
        with tempfile.TemporaryDirectory() as d:
            v = os.path.join(d, "v.mp4")
            salida.renderizar(p, v, "rapido", sonido=False)
            subprocess.run([salida._ffmpeg(), "-v", "error", "-nostdin", "-y", "-i", v, "-vf", "scale=360:640:flags=lanczos", "-c:v", "libx264", "-profile:v", "high",
                            "-preset", "slow", "-crf", "25", "-maxrate", "1500k", "-bufsize", "1500k", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                            os.path.join(MUESTRAS, e + ".mp4")], check=True, stdin=subprocess.DEVNULL)
        print(e, os.path.getsize(os.path.join(MUESTRAS, e + ".mp4")) // 1024, "KB", flush=True)
    salida.cerrar()


if __name__ == "__main__":
    crear(sys.argv[1:] or None)
