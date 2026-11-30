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
           "ilustrado": ("#C8553D", "#F2B95E"), "caricatura": ("#4F46E5", "#FFB020"), "comic": ("#FF3B30", "#FFD60A"), "brutal": ("#FF6AD5", "#B8F23A")}
TEXTO = {"cinetico": "Dilo *fuerte*", "liquido": "Fluye *suave*", "producto": "Míralo en *3D*", "neon": "Noche *eléctrica*",
         "editorial": "Una *buena* historia", "cristal": "Claro como *cristal*", "datos": "Los números *hablan*", "vhs": "Vuelve a *los 90*",
         "papel": "Hecho *a mano*", "lujo": "El arte de *lo mínimo*", "hype": "¡A *romperla*!", "comic": "¡Súper *oferta*!",
         "ilustrado": "Un *cuento*", "caricatura": "¡Qué *gag*!", "geometrico": "Orden y *ritmo*", "brutal": "Sin *miedo*"}
PRIMERA = {"ilustrado": {"tipo": "escena", "titulo": "Un *cuento*", "zona": "pie", "escenario": {"nombre": "calle", "hora": "atardecer"}, "elementos": [{"tipo": "fachada_tienda", "x": 0.5, "y": 0.55, "escala": 2, "capa": "atras", "entra": "nada"}, {"tipo": "banderines", "x": 0.5, "y": 0.16, "ancho": 1.1, "capa": "frente", "en": -0.3}, {"tipo": "persona_ana", "x": 0.26, "y": 0.63, "escala": 1.2, "accion": [{"hace": "saluda", "en": 0.5}]}]},
           "caricatura": {"tipo": "escena", "titulo": "¡Qué *gag*!", "zona": "tercio", "escenario": "fiesta", "elementos": [{"tipo": "persona_beto", "x": 0.36, "y": 0.62, "escala": 1.9, "accion": [{"hace": "celebra", "en": 0.5}]}, {"tipo": "caja_regalo", "x": 0.72, "y": 0.72, "escala": 0.9, "accion": [{"hace": "abre", "en": 0.5}]}]}}
SEGUNDA = {"datos": {"valor": 92, "sufijo": "%", "etiqueta": "de avance"}, "producto": {"tipo": "imagen", "titulo": "En tu mano"},
           "hype": {"valor": 24, "sufijo": "h", "etiqueta": "para empezar"}, "comic": {"valor": 50, "prefijo": "-", "sufijo": "%", "etiqueta": "hoy"}}


def crear(ids=None) -> None:
    os.makedirs(MUESTRAS, exist_ok=True)
    for e in ids or CATALOGO:
        c, c2 = COLORES[e]
        p = {"estilo": e, "aspecto": "9:16", "titulo": e, "marca": {"nombre": CATALOGO[e]["nombre"], "color": c, **({"color2": c2} if c2 else {})},
             "elementos_auto": False, "voz": False, "escenas": [{**PRIMERA.get(e, {"titulo": TEXTO[e]}), "dur": 2.0},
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
