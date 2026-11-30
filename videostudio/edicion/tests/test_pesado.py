# -*- coding: utf-8 -*-
"""Prueba PESADA (whisper real, GPU si hay): solo con DEVEYES_PRUEBAS_PESADAS=1 y un audio con voz en
DEVEYES_EDICION_AUDIO_PRUEBA (no se guarda nada del audio fuera de una carpeta temporal).

    $env:DEVEYES_PRUEBAS_PESADAS="1"; $env:DEVEYES_EDICION_AUDIO_PRUEBA="C:\\...\\voz.wav"
    python -W ignore -m unittest videostudio.edicion.tests.test_pesado
"""
from __future__ import annotations

import os
import tempfile
import unittest

AUDIO = os.environ.get("DEVEYES_EDICION_AUDIO_PRUEBA", "")


@unittest.skipUnless(os.environ.get("DEVEYES_PRUEBAS_PESADAS") == "1" and os.path.isfile(AUDIO),
                     "prueba pesada: DEVEYES_PRUEBAS_PESADAS=1 y DEVEYES_EDICION_AUDIO_PRUEBA=<audio con voz>")
class TestWhisperReal(unittest.TestCase):
    def test_transcribir_y_cortar(self):
        from videostudio import edicion
        d = tempfile.mkdtemp(prefix="deveyes_pesado_")
        doc = edicion.transcribir(AUDIO, d, "A")
        self.assertGreater(len(doc["palabras"]), 5)
        self.assertTrue(all("prob" in w for w in doc["palabras"]))
        plan = {"formato": "deveyes/plan@1", "proyecto": {"fps": 30}, "fuentes": {"A": AUDIO},
                "edicion": {"medio": "A"}}
        p2 = edicion.expandir(plan, d)
        for t in p2["timeline"][0]["tomas"]:
            for c in (t["inicio"], t["inicio"] + t["dur"]):
                self.assertFalse(any(w["a"] + 1e-9 < c < w["b"] - 1e-9 for w in doc["palabras"]))
            self.assertGreaterEqual(t["dur"], 0.12)
        self.assertLessEqual(len(edicion.texto_para_ia(d)), 6000)
        edicion.liberar_modelo()


if __name__ == "__main__":
    unittest.main()
