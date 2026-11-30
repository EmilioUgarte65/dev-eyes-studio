# -*- coding: utf-8 -*-
"""Pruebas de la música anclada (ronda 2, aditivo): `generar_musica(..., entrada=, golpe_final=)` y
`elegir_rejilla(..., fase=, exactos=)`. Sin estos parámetros todo sale igual que antes.

    python -W ignore -m unittest videostudio.musica_original.tests.test_anclada
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest

import numpy as np

from videostudio.musica_original import dsp, elegir_rejilla, generar_musica
from videostudio.musica_original.tests.test_musica import _arranque

SR = 48000


class TestAnclada(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="mo_anclada_")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_rejilla_sin_anclas_no_cambia(self):
        g = [0.0, 1.37, 2.5, 3.1]
        rango = (110, 140, 125)
        a = elegir_rejilla(g, rango)
        b = elegir_rejilla(g, rango, fase=None, exactos=())
        self.assertEqual((a[0].bpm, a[0].fase, a[1]), (b[0].bpm, b[0].fase, b[1]))

    def test_rejilla_anclada_cae_exacto(self):
        rej, err = elegir_rejilla([2.0], (110, 140, 125), fase=1.37, exactos=[9.81])
        self.assertAlmostEqual(rej.fase, 1.37)
        n = (9.81 - 1.37) / rej.spb
        self.assertAlmostEqual(n, round(n), places=6)
        self.assertTrue(110 - 0.5 <= rej.bpm <= 140 + 0.5)

    def test_entrada_y_golpe_final_exactos(self):
        r = generar_musica(os.path.join(self.tmp, "a.wav"), duracion=8.0, estilo="energetica", entrada=1.37,
                           golpe_final=6.9, semilla=4)
        self.assertEqual(r["final_t"], 6.9)
        self.assertEqual(r["entrada"], 1.37)
        self.assertIn(1.37, r["compases"])                       # la entrada es un tiempo fuerte
        y = dsp.leer_audio(r["ruta"])
        self.assertEqual(y.shape[0], int(round(8.0 * SR)))
        self.assertLess(abs(_arranque(y, 1.37) - 1.37), 0.020)    # tiempo fuerte ±20 ms (§9.1 M)
        self.assertLess(abs(_arranque(y, 6.9) - 6.9), 1 / 30)
        with open(r["beats_json"], encoding="utf-8") as fh:
            bj = json.load(fh)
        self.assertEqual(bj["entrada"], 1.37)
        self.assertEqual(bj["final"]["t"], 6.9)
        tail = y[int(7.9 * SR):]
        self.assertLess(float(np.abs(tail).max()), 0.05)          # caída natural: nada sostenido al final

    def test_pre_entrada_silencio(self):
        r = generar_musica(os.path.join(self.tmp, "b.wav"), duracion=5.0, estilo="juego", entrada=1.0,
                           golpe_final=4.0, pre_entrada="silencio", semilla=1)
        y = dsp.leer_audio(r["ruta"])
        self.assertLess(float(np.abs(y[: int(0.99 * SR)]).max()), 1e-4)
        self.assertGreater(float(np.abs(y[int(1.0 * SR):int(1.1 * SR)]).max()), 0.05)

    def test_errores(self):
        with self.assertRaises(ValueError):
            generar_musica(os.path.join(self.tmp, "c.wav"), duracion=3.0, entrada=2.8)
        with self.assertRaises(ValueError):
            generar_musica(os.path.join(self.tmp, "c.wav"), duracion=3.0, entrada=1.0, golpe_final=0.5)
        with self.assertRaises(ValueError):
            generar_musica(os.path.join(self.tmp, "c.wav"), duracion=3.0, entrada=1.0, pre_entrada="otra")


if __name__ == "__main__":
    unittest.main()
