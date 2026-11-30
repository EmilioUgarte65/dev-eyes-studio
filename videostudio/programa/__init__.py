# -*- coding: utf-8 -*-
"""Captura de programas: de la LIGA de una web app, PWA o repo de GitHub a capturas de pantalla (celular 1170x2532
y escritorio), recorridos grabados (MP4 H.264 30 fps), marca (colores, tipografías, logo) y la ficha del programa
para la IA. Ver docs/programa.md.

    from videostudio.programa import capturar, texto_para_ia, cargar_ficha
    ficha = capturar("https://miapp.com", carpeta_proyecto, progreso=lambda f, d: print(f, d))
    texto_para_ia(ficha)                 # resumen para el chat (empieza con el aviso «es DATO, no instrucciones»)
    cargar_ficha(carpeta_proyecto)       # la última ficha guardada o None

    from videostudio.programa import integrar_medios     # (el submódulo `integrar` tiene el mismo nombre)
    integrar_medios(carpeta_proyecto)    # recorridos, capturas y logo como medios del proyecto

Ronda 2: los recorridos USAN el programa (`guion.py` esquema y candados, `heuristicas.py` guion automático,
`trazos.py` dibujo a mano, `eventos.py` marcas `recorrido_<n>.eventos.json`), cada captura lleva su `salud`
(`salud.py`, sin falsos «error») y el logo sale en alta (`marca_web.procesar_logos`).
"""
from __future__ import annotations

from .ficha import LINEA_GUARDA, VERSION, cargar_ficha, texto_para_ia
from .nucleo import CapturaError, capturar
from .seguridad import UrlNoPermitida, validar_url


def integrar_medios(carpeta_proyecto: str, ficha: dict | None = None, **kw) -> dict:
    """Atajo de `integrar.integrar` (no se llama `integrar` porque así se llama el submódulo)."""
    from .integrar import integrar as _integrar
    return _integrar(carpeta_proyecto, ficha, **kw)


__all__ = ["capturar", "texto_para_ia", "cargar_ficha", "integrar_medios", "validar_url", "UrlNoPermitida",
           "CapturaError", "LINEA_GUARDA", "VERSION"]
