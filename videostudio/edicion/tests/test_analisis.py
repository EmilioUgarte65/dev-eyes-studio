# -*- coding: utf-8 -*-
"""Análisis de palabras: orden sin solapes, muletillas, repeticiones (mejor toma), frases y silencios."""
from __future__ import annotations

import unittest

from videostudio.edicion import analisis as an
from videostudio.edicion.tests._sinteticos import palabras


class TestOrdenar(unittest.TestCase):
    def test_sin_solapes_y_monotono(self):
        pal = [{"p": "dos", "a": 0.5, "b": 0.9}, {"p": "uno", "a": 0.1, "b": 0.6}, {"p": "tres", "a": 0.85, "b": 1.2},
               {"p": " ", "a": 2.0, "b": 2.1}]
        ws = an.ordenar(pal)
        self.assertEqual([w["p"] for w in ws], ["uno", "dos", "tres"])
        self.assertEqual([w["i"] for w in ws], [0, 1, 2])
        for u, v in zip(ws, ws[1:]):
            self.assertLessEqual(u["b"], v["a"])
            self.assertLess(u["a"], u["b"])

    def test_conserva_indices(self):
        ws = an.ordenar([{"i": 7, "p": "x", "a": 1.0, "b": 1.2}, {"i": 3, "p": "y", "a": 0.2, "b": 0.4}],
                        renumerar=False)
        self.assertEqual([w["i"] for w in ws], [3, 7])


class TestMuletillas(unittest.TestCase):
    def test_fuertes_este_y_o_sea(self):
        pal = palabras("eh hola este juego es este… bueno o sea genial", pausas={6: 0.4, 7: 0.4})
        mul = an.muletillas(pal)
        self.assertIn(0, mul)            # eh
        self.assertNotIn(2, mul)         # «este juego»: demostrativo
        self.assertIn(5, mul)            # «este…»
        self.assertIn(6, mul)            # «bueno» suelto entre pausas
        self.assertIn(7, mul)
        self.assertIn(8, mul)            # o sea

    def test_debil_pegada_no_cuenta(self):
        pal = palabras("bueno vamos a empezar")
        self.assertEqual(an.muletillas(pal), [])


class TestRepeticiones(unittest.TestCase):
    def test_repeticion_exacta_con_pausa(self):
        pal = palabras("vamos a ver vamos a ver cómo se corta", pausas={3: 0.35}, probs={0: 0.5, 1: 0.6, 2: 0.55})
        rep = an.repeticiones(pal)
        self.assertEqual(len(rep), 2)
        t1, t2 = rep
        self.assertEqual((t1["i0"], t1["i1"], t2["i0"], t2["i1"]), (0, 2, 3, 5))
        self.assertTrue(t2["mejor"])           # mayor prob media
        self.assertEqual(an.quitar_por_repeticiones(rep), {0, 1, 2})

    def test_gana_la_primera_si_tiene_mas_prob(self):
        pal = palabras("vamos a ver vamos a ver cómo se corta", pausas={3: 0.35}, probs={3: 0.4, 4: 0.5, 5: 0.45})
        rep = an.repeticiones(pal)
        self.assertTrue(rep[0]["mejor"])
        # se queda la primera toma y lo que siguió a la segunda («cómo se corta»)
        self.assertEqual(an.quitar_por_repeticiones(rep), {3, 4, 5})

    def test_abandono_con_cola(self):
        pal = palabras("para pintar la pared ro para pintar la pared roja hoy", pausas={5: 0.4},
                       duraciones={4: 0.1}, probs={4: 0.3})
        rep = an.repeticiones(pal)
        self.assertEqual(len(rep), 2)
        self.assertEqual((rep[0]["i0"], rep[0]["i1"], rep[0]["comun_i1"]), (0, 4, 3))
        self.assertEqual((rep[1]["i0"], rep[1]["i1"]), (5, 8))
        self.assertTrue(rep[1]["mejor"])
        self.assertEqual(an.quitar_por_repeticiones(rep), {0, 1, 2, 3, 4})

    def test_retorica_sin_pausa_no_cuenta(self):
        pal = palabras("es un bote de pintura porque eso es un bote de pintura muy bueno")
        self.assertEqual(an.repeticiones(pal), [])

    def test_enfatica_no_es_tartamudeo(self):
        pal = palabras("no no no me van a ganar", pausas={1: 0.2, 2: 0.2})
        self.assertEqual(an.repeticiones(pal), [])

    def test_muletilla_en_medio_no_estorba(self):
        pal = palabras("el juego eh el juego ayuda", pausas={2: 0.3, 3: 0.3})
        mul = an.muletillas(pal)
        rep = an.repeticiones(pal, muletillas=mul)
        self.assertEqual(len(rep), 2)
        self.assertEqual((rep[0]["i0"], rep[1]["i0"]), (0, 3))

    def test_energia_desempata(self):
        import numpy as np
        pal = palabras("hola mundo hola mundo y más", pausas={2: 0.3})
        db = np.full(500, -30.0, dtype=np.float32)
        db[int(pal[0]["a"] * 100):int(pal[1]["b"] * 100)] = -12.0      # la primera toma suena más fuerte
        rep = an.repeticiones(pal, db=db)
        self.assertTrue(rep[0]["mejor"])


class TestFrasesSilencios(unittest.TestCase):
    def test_frases(self):
        pal = palabras("Hola a todos. Hoy vamos a ver algo nuevo y luego otra cosa", pausas={7: 0.8})
        fr = an.frases(pal)
        self.assertEqual([(f["i0"], f["i1"]) for f in fr], [(0, 2), (3, 6), (7, 12)])
        self.assertEqual(fr[0]["texto"], "Hola a todos.")

    def test_silencios(self):
        pal = palabras("uno dos tres", t0=1.0, pausas={2: 0.6})
        s = an.silencios(pal, dur=4.0)
        self.assertEqual(s[0], [0.0, 1.0])
        self.assertTrue(any(b - a >= 0.6 for a, b in s[1:-1]))
        self.assertEqual(s[-1][1], 4.0)
        self.assertEqual(an.silencios([], dur=2.0, tramos=[[0.5, 1.0]]), [[0.0, 0.5], [1.0, 2.0]])


if __name__ == "__main__":
    unittest.main()
