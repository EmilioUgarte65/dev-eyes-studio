# -*- coding: utf-8 -*-
"""Historial de versiones del proyecto: actualizar_version reescribe una versión en su lugar.

    python -m unittest videostudio.pipeline.tests.test_proyecto
"""
import json
import os
import shutil
import tempfile
import unittest

from videostudio.pipeline.proyecto import Proyecto


def _leer(p):
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


class TestProyecto(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="deveyes_proy_")
        self.p = Proyecto.crear("Prueba", os.path.join(self.tmp, "p"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_actualizar_version(self):
        v1 = self.p.guardar_version({"v": 1}, "generar")
        v2 = self.p.guardar_version({"v": 2}, "ajuste", nota="a")
        # versión actual (2): índice, historial y plan.json
        e = self.p.actualizar_version(2, {"v": 22}, nota="b", editor=True)
        self.assertEqual((e["n"], e["archivo"], e["nota"], e["editor"], e["accion"]), (2, v2["archivo"], "b", True, "ajuste"))
        self.assertEqual(self.p.plan(), {"v": 22})
        h = _leer(self.p.ruta("plan.history", v2["archivo"]))
        self.assertEqual((h["plan"], h["nota"]), ({"v": 22}, "b"))
        idx = _leer(self.p.ruta("plan.history", "indice.json"))
        self.assertEqual(idx["actual"], 2)
        self.assertEqual(len(idx["versiones"]), 2)
        self.assertEqual(idx["versiones"][1]["nota"], "b")
        # versión que no es la actual: plan.json no cambia
        self.p.actualizar_version(1, {"v": 11})
        self.assertEqual(self.p.plan(), {"v": 22})
        self.assertEqual(self.p.version(1)["plan"], {"v": 11})
        self.assertEqual(self.p.version(1)["archivo"], v1["archivo"])
        with self.assertRaises(KeyError):
            self.p.actualizar_version(9, {})


if __name__ == "__main__":
    unittest.main()
