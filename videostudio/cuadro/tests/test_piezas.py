# -*- coding: utf-8 -*-
"""Las piezas compuestas (biblioteca incluida) se expanden con inicio y fin: sin eso, generar el video tronaba."""
import json
import os
import tempfile
import unittest

from videostudio import semilla
from videostudio.cuadro.contexto import PlanCuadro
from videostudio.engine.plan import cargar_plan


class PiezasTest(unittest.TestCase):
    def test_todas_las_piezas_tienen_inicio_y_fin(self):
        piezas = [i for i in semilla.ids() if ".pieza_" in i]
        self.assertGreaterEqual(len(piezas), 3)
        for pid in piezas:
            for tiempo in ({"t_in": 0.5, "dur": 1.5}, {"t_in": 1.0, "t_out": "fin"}):
                plan = {"formato": "deveyes/plan@1", "proyecto": {"ancho": 1080, "alto": 1920, "fps": 30}, "fuentes": {},
                        "timeline": [{"tomas": [{"negro": True, "dur": 3.0}]}],
                        "graficos": [{"id": "x", "elemento": f"{pid}@1.0.0", "plano": "delante", **tiempo}]}
                with tempfile.TemporaryDirectory() as d:
                    r = os.path.join(d, "plan.json")
                    with open(r, "w", encoding="utf-8") as f:
                        json.dump(plan, f)
                    pc = PlanCuadro(cargar_plan(r)[0])
                self.assertTrue(pc.graficos, pid)
                for g in pc.graficos:
                    self.assertLess(g["t_in"], g["t_out"], (pid, g))
                    self.assertLessEqual(g["t_out"], 3.0 + 1e-6, (pid, g))


if __name__ == "__main__":
    unittest.main()
