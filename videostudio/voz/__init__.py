# -*- coding: utf-8 -*-
"""Voz del micrófono en Dev-eyes Studio: detectar, separar, quitar, sincronizar y subtitular.

    from videostudio.voz import listar_pistas, detectar_voz, separar, sincronizar, preparar_voz
Ver docs/voz.md. Dependencias opcionales en requirements-voz.txt (todo tiene respaldo sin ellas,
salvo la separación, que necesita Demucs).
"""
from .analisis import analizar_voz_fuente, compactar_voz, integrar_en_analisis
from .fuente import preparar_voz
from .pistas import elegir_pista_voz, extraer_pista, listar_pistas, perfil_pistas
from .separar import separar
from .sincro import correlacionar, sincronizar
from .util import VozError
from .vad import detectar_voz, metodos_disponibles

__all__ = ["listar_pistas", "perfil_pistas", "elegir_pista_voz", "extraer_pista", "detectar_voz",
           "metodos_disponibles", "separar", "sincronizar", "correlacionar", "preparar_voz",
           "analizar_voz_fuente", "compactar_voz", "integrar_en_analisis", "VozError"]
