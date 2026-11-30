# -*- coding: utf-8 -*-
"""Ajustes de Dev-eyes Studio: configuración por usuario (%APPDATA%\\DevEyesStudio\\config.json), estado de
dependencias, instalación con salida en vivo y asistente de Claude Code CLI.

    from videostudio.ajustes import config
    config.aplicar_entorno()   # traduce la configuración a las variables DEVEYES_* que leen los módulos
"""
from . import config  # noqa: F401
