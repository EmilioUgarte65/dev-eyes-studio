# -*- coding: utf-8 -*-
"""Pipeline de punta a punta de Dev-eyes Studio.

    from videostudio.pipeline import Proyecto, ejecutar
    p = Proyecto.crear("Tráiler prueba")
    p.agregar_medio(r"C:/.../gameplay.mp4")          # ruta local, no se copia
    p.guardar_cuestionario({...})
    ejecutar(p, "generar")                            # análisis -> plan (Claude) -> validación -> preview
    ejecutar(p, "ajustar", instruccion="baja los textos")
    p.deshacer()
    ejecutar(p, "final")
"""
from .integracion import preparar_plan, reparar_plan, validar_plan_con_analisis, validar_todo  # noqa: F401
from .pasos import Reporte, ejecutar  # noqa: F401
from .proyecto import PROYECTOS_DEFECTO, Proyecto  # noqa: F401
