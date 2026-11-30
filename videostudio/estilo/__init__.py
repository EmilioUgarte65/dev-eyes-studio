# -*- coding: utf-8 -*-
"""Perfil de ESTILO del usuario (docs/estilo.md): un archivo por perfil (<perfil>/estilo.json) que aprende solo
de lo que hace la persona y se usa para que la IA proponga en su estilo y para que las plantillas sin IA partan de
sus preferencias.

    from videostudio import estilo
    estilo.registrar("plan_aceptado", {"plan": plan})      # lo llaman el pipeline, el editor y el chat
    estilo.resumen_para_ia()                               # < 400 tokens para inyectar en la sesión de Claude
    estilo.defaults_plantilla()                            # valores para plantillas sin IA
    estilo.resumen() / editar({...}) / pausar(True) / borrar() / exportar(ruta) / importar(ruta)
    estilo.sembrar(semilla="promos_epicas")                    # gustos de promos épicas sin pisar lo del perfil (docs/estilo.md §6)
    estilo.semillas() / leer_semilla("promos_epicas")
"""
from .perfil import (FORMATO, MANUAL, borrar, cargar, defaults_plantilla, editar, exportar, importar,  # noqa: F401
                     leer_semilla, olvidar, pausar, registrar, resumen, resumen_para_ia, ruta, sembrar, semillas)
