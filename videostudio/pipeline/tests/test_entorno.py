# -*- coding: utf-8 -*-
"""Variables de Ajustes que leen el cerebro y el motor: DEVEYES_ESFUERZO_AJUSTE, DEVEYES_IDIOMA, DEVEYES_ENCODER y
DEVEYES_ESCALA_PREVIEW (config.aplicar_entorno las pone al arrancar y al guardar)."""
import os
import unittest
from unittest import mock

from videostudio.brain import planificador as pl
from videostudio.engine import ffmpeg as ff
import importlib

R = importlib.import_module("videostudio.engine.render")   # el paquete exporta la función render con ese nombre


class TestEntorno(unittest.TestCase):
    def _ajustar(self, env: dict, esfuerzo=None):
        vistos = {}

        def falso(prompt, adj, schema, modelo, **kw):
            vistos["esfuerzo"], vistos["prompt"] = kw.get("esfuerzo"), prompt
            return {"json": {"patch": [], "resumen": "nada"}, "uso": {}, "modelo": "x", "duracion_s": 0,
                    "costo_usd": 0}
        with mock.patch.dict(os.environ, env), mock.patch.object(pl, "ejecutar_claude", falso), \
                mock.patch.object(pl, "_meta", lambda res, extra=None: {"costo_usd": 0}):
            pl.ajustar_plan({"proyecto": {}}, "textos más grandes", None, devolver_detalle=True, esfuerzo=esfuerzo)
        return vistos

    def test_esfuerzo_de_ajuste(self):
        self.assertEqual(self._ajustar({"DEVEYES_ESFUERZO_AJUSTE": ""})["esfuerzo"], "low")
        self.assertEqual(self._ajustar({"DEVEYES_ESFUERZO_AJUSTE": "high"})["esfuerzo"], "high")
        self.assertEqual(self._ajustar({"DEVEYES_ESFUERZO_AJUSTE": "high"}, esfuerzo="medium")["esfuerzo"], "medium")

    def test_idioma(self):
        with mock.patch.dict(os.environ, {"DEVEYES_IDIOMA": "es"}):
            self.assertEqual(pl.nota_idioma(), "")
        self.assertIn("inglés", self._ajustar({"DEVEYES_IDIOMA": "en"})["prompt"])
        self.assertNotIn("# Idioma", self._ajustar({"DEVEYES_IDIOMA": "es"})["prompt"])

    def test_encoder(self):
        with mock.patch.object(ff, "nvenc_disponible", lambda: True):
            with mock.patch.dict(os.environ, {"DEVEYES_ENCODER": "cpu"}):
                self.assertEqual(ff.resolver_codec("auto"), "libx264")
                self.assertEqual(ff.resolver_codec("h264_nvenc"), "libx264")
            with mock.patch.dict(os.environ, {"DEVEYES_ENCODER": "nvenc"}):
                self.assertEqual(ff.resolver_codec("libx264"), "h264_nvenc")
            with mock.patch.dict(os.environ, {"DEVEYES_ENCODER": "auto"}):
                self.assertEqual(ff.resolver_codec("auto"), "h264_nvenc")
                self.assertEqual(ff.resolver_codec("libx264"), "libx264")
        with mock.patch.object(ff, "nvenc_disponible", lambda: False), \
                mock.patch.dict(os.environ, {"DEVEYES_ENCODER": "nvenc"}):
            self.assertEqual(ff.resolver_codec("auto"), "libx264")

    def test_escala_preview(self):
        for v, esperado in (("", 0.5), ("0.33", 0.33), ("0.75", 0.75), ("x", 0.5), ("5", 1.0)):
            with mock.patch.dict(os.environ, {"DEVEYES_ESCALA_PREVIEW": v}):
                self.assertAlmostEqual(R.escala_preview(), esperado)


if __name__ == "__main__":
    unittest.main()
