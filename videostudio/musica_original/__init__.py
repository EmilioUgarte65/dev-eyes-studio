# -*- coding: utf-8 -*-
"""Música y efectos ORIGINALES sintetizados en código (numpy; numba opcional). Nada se descarga.

Lo que aprendimos en nuestros videos de referencia, empaquetado para Dev-eyes Studio:
- `generar_musica(...)`: música en la rejilla del montaje, con un impacto en cada corte, subida que termina EXACTO en
  el golpe principal y un final corto que se apaga solo. Escribe el WAV y su `.beats.json` (mismo esquema que el
  análisis de música de VideoStudio) para que el motor corte sobre ella como sobre cualquier pista subida.
- `generar_sfx(...)`: whoosh, swish, golpe, impacto, riser, pop, clic de UI, notificación, éxito, el «check»
  aprobado, glitch, cristal corto, confeti…
- `mezclar(...)`: pre-mezcla con agache por bandas bajo la voz, niveles por LUFS y limitador con anticipación.

Reglas del usuario que se cumplen aquí: música de principio a fin sin huecos; cada acción con su sonido; nunca mudo;
nada de campanitas, coros o fanfarrias al final, ni latidos, ni frenones de cinta.

    python -m videostudio.musica_original demo <carpeta>
    python -m videostudio.musica_original musica --dur 14.5 --estilo juego --golpes 0,3.2,7.5,12 salida.wav
    python -m videostudio.musica_original sfx check salida.wav
"""
from __future__ import annotations

from .estilos import ESTILOS, lista as lista_estilos
from .mezcla import agachar, curva_agache, mezclar
from .musica import FINALES, TIPOS_SECCION, elegir_rejilla, generar_musica, musica_en_carpeta, ruta_beats
from .sfx import SFX, ancla_sfx, generar_sfx, nombre_sfx, params_sfx, sfx_en_carpeta, sintetizar_sfx

__all__ = ["generar_musica", "generar_sfx", "mezclar", "musica_en_carpeta", "sfx_en_carpeta", "sintetizar_sfx",
           "ancla_sfx", "params_sfx", "nombre_sfx", "lista_estilos", "elegir_rejilla", "ruta_beats", "agachar",
           "curva_agache", "ESTILOS", "SFX", "FINALES", "TIPOS_SECCION"]
