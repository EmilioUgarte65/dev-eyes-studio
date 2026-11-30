# -*- coding: utf-8 -*-
"""Catálogo de efectos de Dev-eyes Studio (cámara, tiempo, estilo/glitch, color, distorsión, partículas,
transiciones y texto animado), sincronizables al beat.

Uso en el plan (ver docs/efectos.md):
    toma:   {"fuente": "B", "inicio": 12, "beats": 4, "efectos": ["impacto", {"efecto": "bounce", "fuerza": 0.05}]}
    grupo:  {"tomas": [...], "efectos": [{"efecto": "lut", "nombre": "neon_gamer"}]}
    global: "efectos": [{"efecto": "vhs", "desde": 20, "hasta": 26}]
    transición: "transicion": {"tipo": "zoom_blur", "dur": 0.4}

API:
    REGISTRO / PRESETS / TRANSICIONES      registro de efectos, presets y transiciones
    catalogo_llm()                         catálogo corto para el prompt del LLM (generado del registro)
    validar_plan(data) -> [errores]        valida los efectos de un plan crudo
"""
from .nucleo import VERSION, REGISTRO, EfectoError  # noqa: F401
from . import catalogo as _catalogo  # noqa: F401  (registra todo)
from .catalogo import catalogo_llm, tabla_docs  # noqa: F401
from .integracion import validar_plan, validar_lista  # noqa: F401
from .presets import PRESETS  # noqa: F401
from .transiciones import TRANSICIONES  # noqa: F401
from .texto_fx import ANIMS_TEXTO  # noqa: F401
