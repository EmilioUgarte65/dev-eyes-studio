# -*- coding: utf-8 -*-
"""Editor manual de la línea de tiempo (lado del servidor).

    from videostudio.editor import aplicar, vista, subplan
    nuevo, info = aplicar(plan, {"op": "toma_dividir", "t": 12.5})
    v = vista(nuevo)                      # grupos/tomas/overlays/efectos/música/sfx/voz en segundos de salida

Módulos: modelo (vista calculada, tolerante), operaciones (ediciones puras sobre el dict del plan), guardado
(validación con el motor + historial), medios (cuadros, miniaturas, forma de onda), texto_vivo (PNG de textos
con el código del motor), rango (sub-plan para la vista previa de un rango) y catalogo (efectos, presets,
transiciones y animaciones desde el registro y el schema). La API HTTP está en videostudio/app/editor_api.py.
"""
from .modelo import vista, total  # noqa: F401
from .operaciones import OpError, aplicar  # noqa: F401
from .rango import subplan  # noqa: F401
