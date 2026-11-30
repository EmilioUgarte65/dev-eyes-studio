# -*- coding: utf-8 -*-
"""Pruebas del perfil de estilo: python -m unittest videostudio.estilo.tests.test_estilo"""
from __future__ import annotations

import os
import shutil
import tempfile
import unittest

from videostudio import estilo

PLAN = {
    "proyecto": {"ancho": 1080, "alto": 1920, "look": {"vineta": True}},
    "fuentes": {"A": "a.mp4", "m": "C:/musica/8bit_level.wav", "logo": "C:/x/LOGO TV.png"},
    "musica": {"fuente": "m", "bpm": 120},
    "colores": {"marca": "#FF3355"},
    "timeline": [
        {"tomas": [{"fuente": "A", "inicio": 1, "beats": 4, "efectos": ["bounce", {"efecto": "lut", "nombre": "neon_gamer"}]}]},
        {"transicion": {"tipo": "zoom_blur", "dur": 0.4}, "tomas": [{"fuente": "A", "inicio": 5, "beats": 2}]},
        {"transicion": "fade", "tomas": [{"serie": [["A", 9], ["A", 12]], "beats": 2, "efectos": ["usr.gameboy@1.0.0"]}]},
    ],
    "efectos": [{"efecto": "grano"}],
    "overlays": [{"texto": "SALTA", "estilo": "barra", "t_in": 1, "t_out": 2, "anim": "punch", "pos": "barra_inferior"},
                 {"texto": "COMBO", "color": "marca", "tamano": 150, "t_in": 3, "t_out": 4, "anim": "slam"},
                 {"texto": "SÍGUENOS", "estilo": "cierre", "t_in": 5, "t_out": 6},
                 {"imagen": "logo", "t_in": 5}],
}


class TestEstilo(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="deest_")
        self.viejo = os.environ.get("DEVEYES_ESTILO")
        os.environ["DEVEYES_ESTILO"] = os.path.join(self.tmp, "estilo.json")

    def tearDown(self):
        if self.viejo is None:
            os.environ.pop("DEVEYES_ESTILO", None)
        else:
            os.environ["DEVEYES_ESTILO"] = self.viejo
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_vacio(self):
        self.assertEqual(estilo.resumen_para_ia(), "")
        d = estilo.defaults_plantilla()
        self.assertEqual(d["color_acento"], "#FFD23F")
        self.assertEqual(d["formato"]["ancho"], 1920)

    def test_plan_y_resumen(self):
        for _ in range(3):
            self.assertTrue(estilo.registrar("plan_aceptado", {"plan": PLAN}))
        r = estilo.resumen()
        self.assertEqual(r["n_planes"], 3)
        self.assertEqual(r["formato"], "9:16")
        self.assertIn("zoom_blur", r["transiciones"])
        self.assertIn("bounce", r["efectos"])
        self.assertIn("neon_gamer", r["looks"])
        self.assertEqual(r["cierre"], "SÍGUENOS")
        self.assertEqual(r["logo"], "LOGO TV")
        self.assertEqual(r["musica"], ["8bit_level"])
        self.assertAlmostEqual(r["dur_toma"], 1.25, places=2)      # 2 + 1 + 1 + 1 s / 4 tomas
        self.assertIn("#FF3355", r["colores"])
        self.assertIn("usr.gameboy", r["plugins"])
        txt = estilo.resumen_para_ia()
        self.assertTrue(txt.startswith("Estilo del usuario"))
        self.assertLess(len(txt), 1450)                               # < 400 tokens
        self.assertLess(len(txt.split()), 300)
        d = estilo.defaults_plantilla()
        self.assertEqual(d["formato"]["alto"], 1920)
        self.assertEqual(d["transicion"]["tipo"], "zoom_blur")

    def test_deshacer_y_ajustes(self):
        estilo.registrar("plan_aceptado", PLAN)
        for _ in range(3):
            estilo.registrar("edicion_manual", {"antes": {"efectos": ["vhs", "bounce"]}, "despues": {"efectos": ["bounce"]}})
            estilo.registrar("deshacer", {"tipo": "transicion", "nombre": "glitch"})
            estilo.registrar("ajuste_ia", {"texto": "Hazlo más rápido y con más energía"})
        r = estilo.resumen()
        self.assertIn("vhs", r["efectos_evitados"])
        self.assertIn("glitch", r["transiciones_evitadas"])
        self.assertIn("hazlo más rápido y con más energía", r["frases"])
        self.assertIn("evita", estilo.resumen_para_ia())

    def test_pausa_manual_borrar_exportar(self):
        estilo.pausar(True)
        self.assertFalse(estilo.registrar("plan_aceptado", PLAN))
        self.assertEqual(estilo.resumen()["n_eventos"], 0)
        estilo.pausar(False)
        estilo.registrar("plan_aceptado", PLAN)
        estilo.editar({"tipografia": "Montserrat", "evitar": ["strobe"], "notas": "marca seria"})
        r = estilo.resumen()
        self.assertEqual(r["tipografia"], "Montserrat")
        self.assertIn("NUNCA: strobe", estilo.resumen_para_ia())
        with self.assertRaises(ValueError):
            estilo.editar({"inventado": 1})
        ruta = estilo.exportar(os.path.join(self.tmp, "exp.json"))
        estilo.borrar()
        self.assertEqual(estilo.resumen()["n_eventos"], 0)
        estilo.importar(ruta)
        self.assertEqual(estilo.resumen()["tipografia"], "Montserrat")
        estilo.importar(ruta, mezclar=True)
        self.assertEqual(estilo.resumen()["n_planes"], 2)


if __name__ == "__main__":
    unittest.main()
