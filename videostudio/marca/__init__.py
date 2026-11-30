# -*- coding: utf-8 -*-
"""Kit de marca y plantillas de proyecto (docs/marca.md).

    from videostudio import marca
    marca.kit_actual()                 # kit del perfil activo (o de la empresa) con rutas absolutas, o None
    marca.kit_proyecto(carpeta)        # kit con el que se creó un proyecto (<proyecto>\\marca.json)
    marca.resumen_para_ia()            # texto corto para la sesión de Claude ('' si no hay kit)
    marca.aplicar_a_proyecto(proy)     # lo llama la app al crear un proyecto nuevo
    marca.desde_programa(carpeta, proy)  # marca del programa capturado -> <proyecto>\\marca.json (tarea «programa»)
    marca.plantillas.listar() / aplicar_a_proyecto(proy, id) / rellenar() / armar() / guardar_desde_plan()
"""
from . import plantillas  # noqa: F401
from .kit import (aplicar_a_proyecto, desde_programa, fuente_instalada, kit_actual, kit_proyecto, leer,  # noqa: F401
                  resumen_para_ia, tiene_contenido)
