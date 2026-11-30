# -*- coding: utf-8 -*-
"""Motor de render de Dev-eyes Studio (fase F0): lee un plan JSON (formato deveyes/plan@1) y produce el MP4.

Uso desde Python:
    from videostudio.engine import render, cargar_plan
    render("ejemplos/trailer_v2_1.plan.json", "salidas/trailer.mp4")
"""
from .plan import FORMATO, PlanError, cargar_plan  # noqa: F401


def render(*args, **kwargs):
    from .render import render as _r
    return _r(*args, **kwargs)
