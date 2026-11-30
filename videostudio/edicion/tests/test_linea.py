# -*- coding: utf-8 -*-
"""Línea de salida derivada del timeline y mapa fuente <-> salida (ida y vuelta ±1 cuadro)."""
from __future__ import annotations

import json
import os
import time
import unittest

from videostudio.edicion import expandir, linea_salida, mapa, tomas_de_plan
from videostudio.edicion.linea import Linea
from videostudio.edicion.tests._sinteticos import documento, palabras, plan, proyecto


def _doc():
    return documento(palabras("uno dos tres cuatro cinco seis siete ocho nueve diez", t0=0.4))


class TestTomas(unittest.TestCase):
    def test_refs_series_beats_y_negro(self):
        p = plan(timeline=[{"id": "intro", "tomas": [{"negro": True, "dur": 1.0},
                                                       {"serie": [["A", 0.0], ["A", 3.0]], "dur": 0.5}]},
                           {"tomas": [{"fuente": "A", "inicio": 2.0, "beats": 2}],
                            "transicion": {"tipo": "fade", "dur": 0.3}}], musica={"bpm": 120})
        ts = tomas_de_plan(p)
        self.assertEqual([t["ref"] for t in ts], ["intro.t0", "intro.t1", "intro.t2", "g1.t0"])
        self.assertEqual([round(t["t0"], 3) for t in ts], [0.0, 1.0, 1.5, 2.0])
        self.assertAlmostEqual(ts[-1]["t1"], 3.0)      # 2 beats a 120 bpm; la transición no corre nada
        self.assertTrue(ts[0]["negro"])


class TestLinea(unittest.TestCase):
    def setUp(self):
        self.doc = _doc()
        self.dir = proyecto({"A": self.doc})
        self.pal = self.doc["palabras"]

    def test_palabras_en_salida_y_archivo(self):
        p = plan(timeline=[{"tomas": [{"fuente": "A", "inicio": self.pal[5]["a"] - 0.05, "dur": 1.0},
                                      {"fuente": "A", "inicio": self.pal[0]["a"] - 0.05, "dur": 0.7}]}])
        ln = linea_salida(p, self.dir)
        self.assertIsInstance(ln, Linea)
        self.assertEqual([w["i"] for w in ln.palabras[:3]], [5, 6, 7])
        self.assertAlmostEqual(ln.palabras[0]["t0"], 0.05, places=3)
        self.assertEqual(ln.palabras[0]["toma"], "g0.t0")
        self.assertEqual(ln.cortes, [1.0])
        self.assertEqual(ln.palabra("A", 0)["toma"], "g0.t1")
        self.assertIsNone(ln.palabra("A", 9))
        self.assertAlmostEqual(ln.dur, 1.7)
        f = os.path.join(self.dir, "ia", "linea.json")
        d = json.load(open(f, encoding="utf-8"))
        self.assertEqual(d["formato"], "deveyes-linea/1")
        self.assertEqual(len(d["palabras"]), len(ln.palabras))
        m0 = os.stat(f).st_mtime_ns
        time.sleep(0.02)
        linea_salida(p, self.dir)
        self.assertEqual(os.stat(f).st_mtime_ns, m0)         # misma línea: no se reescribe
        self.assertEqual(ln.en(0.0, 0.2)[0]["i"], 5)

    def test_palabra_en_el_borde_se_recorta(self):
        w = self.pal[3]
        p = plan(timeline=[{"tomas": [{"fuente": "A", "inicio": w["a"] + 0.05, "dur": 0.5}]}])
        ln = linea_salida(p, self.dir, escribir=False)
        self.assertEqual(ln.palabras[0]["i"], 3)             # su centro cae dentro
        self.assertEqual(ln.palabras[0]["t0"], 0.0)

    def test_no_entran_palabras_que_no_se_oyen(self):
        base = {"fuente": "A", "inicio": 0.3, "dur": 1.0}
        for extra in ({"velocidad": 2.0}, {"congelar": True}, {"voz": False},
                      {"rampa": {"v1": 1.0, "v2": 0.5, "cambio": 0.3}}):
            ln = linea_salida(plan(timeline=[{"tomas": [{**base, **extra}]}]), self.dir, escribir=False)
            self.assertEqual(ln.palabras, [], extra)
        ln = linea_salida(plan(timeline=[{"tomas": [{**base, "velocidad": 2.0}]}], voz={"velocidad": "atempo"}),
                          self.dir, escribir=False)
        self.assertTrue(ln.palabras)
        self.assertLess(ln.palabras[1]["t0"] - ln.palabras[0]["t0"], self.pal[1]["a"] - self.pal[0]["a"])

    def test_claves_y_silencios(self):
        p = plan(timeline=[{"tomas": [{"fuente": "A", "inicio": 0.0, "dur": 6.0}]}],
                 edicion={"medio": "A", "claves": [2]},
                 cues=[{"id": "c", "palabra": {"medio": "A", "i": 4}, "tipo": "golpe"}])
        ln = linea_salida(p, self.dir, escribir=False)
        self.assertEqual([w["i"] for w in ln.palabras if w["clave"]], [2, 4])
        self.assertEqual(ln.silencios[0][0], 0.0)
        self.assertEqual(ln.silencios[-1][1], 6.0)

    def test_fuente_por_ruta(self):
        p = plan(timeline=[{"tomas": [{"fuente": "media/A.mp4", "inicio": 0.0, "dur": 2.0}]}], fuentes={})
        self.assertTrue(linea_salida(p, self.dir, escribir=False).palabras)

    def test_sin_timeline(self):
        self.assertIsNone(linea_salida(plan({"medio": "A"}), self.dir))

    def test_medio_sin_palabras_avisa(self):
        ln = linea_salida(plan(timeline=[{"tomas": [{"fuente": "B", "inicio": 0, "dur": 1}]}],
                               fuentes={"B": "b.mp4"}), self.dir, escribir=False)
        self.assertTrue(ln.avisos)


class TestMapa(unittest.TestCase):
    def test_ida_y_vuelta_un_cuadro(self):
        doc = documento(palabras("Hola a todos. eh Hoy vamos a ver cómo se corta un video", pausas={3: 0.3, 4: 0.3,
                                                                                                   9: 0.8}))
        d = proyecto({"A": doc})
        p2 = expandir(plan({"medio": "A"}), d, audio=False)
        mp = mapa(p2)
        fps = 30
        dur = sum(t["dur"] for t in p2["timeline"][0]["tomas"])
        peor = 0.0
        for n in range(int(dur * fps)):
            t = n / fps
            m, ts = mp.a_fuente(t)
            peor = max(peor, abs(mp.a_salida(m, ts) - t))
        self.assertLessEqual(peor, 1.0 / fps)
        for w in doc["palabras"]:
            ts = mp.a_salida("A", w["a"])
            if ts is not None:
                self.assertLessEqual(abs(mp.a_fuente(ts)[1] - w["a"]), 1.0 / fps)
        self.assertIsNone(mp.a_salida("A", doc["palabras"][3]["a"] + 0.02))   # la muletilla quedó fuera

    def test_velocidad_rampa_negro(self):
        p = plan(timeline=[{"tomas": [{"negro": True, "dur": 1.0}, {"fuente": "A", "inicio": 10.0, "dur": 2.0,
                                                                     "velocidad": 2.0},
                                      {"fuente": "A", "inicio": 20.0, "dur": 2.0,
                                       "rampa": {"v1": 1.0, "v2": 0.5, "cambio": 1.0}}]}])
        mp = mapa(p)
        self.assertIsNone(mp.a_fuente(0.5))
        self.assertEqual(mp.a_fuente(2.0), ("A", 12.0))
        self.assertAlmostEqual(mp.a_salida("A", 13.0), 2.5)
        self.assertAlmostEqual(mp.a_salida("A", 21.25), 3.0 + 1.0 + 0.5)
        self.assertEqual(mp.a_fuente(4.5), ("A", 21.25))
        self.assertIsNone(mp.a_salida("A", 15.0))
        self.assertTrue(mp.mismo_medio("A", "A"))


if __name__ == "__main__":
    unittest.main()
