# -*- coding: utf-8 -*-
"""Edición por palabra (paquete F): la columna vertebral a la que se anclan karaoke, cues, golpes de cámara y audio.

    from videostudio import edicion
    pal = edicion.transcribir("media/entrevista.mp4", proyecto, "A")      # ia/palabras/A.json (deveyes-palabras/1)
    plan = edicion.expandir(plan_raw, base_dir)                         # "edicion" -> "timeline" (cortes finos)
    linea = edicion.linea_salida(plan, base_dir)                        # Linea (deveyes-linea/1) + ia/linea.json
    cues = edicion.resolver_cues(plan, linea)                           # [{id, t, tipo, fuerza, ancla, ...}]
    trozos = edicion.trozos_karaoke(linea, min_p=2, max_p=4)            # [{t0, t1, texto, palabras: [...]}]
    txt = edicion.texto_para_ia(proyecto)                               # transcripción compacta para el cerebro
    edicion.mapa(plan).a_salida("A", 12.3)                              # fuente -> salida (s) | None
    edicion.mapa(plan).a_fuente(4.2)                                    # salida -> ("A", t) | None

Documentación: docs/edicion.md. Fuente de verdad = palabras en tiempo de FUENTE por medio + el `timeline`; la línea de
salida es derivada (si se mueven tomas, karaoke y cues se mueven solos).
"""
from __future__ import annotations

from ._util import VERSION as VERSION_EDICION
from .cortes import cortar, expandir, validar
from .cues import resolver_cues, validar_cues
from .karaoke import trozos_karaoke
from .linea import FORMATO as FORMATO_LINEA
from .linea import Linea, Mapa, linea_salida, mapa, palabras_del_proyecto, tomas_de_plan
from .texto_ia import texto_para_ia
from .transcripcion import FORMATO as FORMATO_PALABRAS
from .transcripcion import liberar_modelo, transcribir

VERSION = VERSION_EDICION                # entra a la clave de caché de las tomas con karaoke (cuadro/toma.py)

__all__ = ["FORMATO_LINEA", "FORMATO_PALABRAS", "VERSION", "VERSION_EDICION", "Linea", "Mapa", "cortar", "expandir", "liberar_modelo",
           "linea_salida", "mapa", "palabras_del_proyecto", "resolver_cues", "texto_para_ia", "tomas_de_plan",
           "transcribir", "trozos_karaoke", "validar", "validar_cues"]
