# -*- coding: utf-8 -*-
"""Cues (validar y resolver) y trozos de karaoke."""
from __future__ import annotations

import json
import os
import unittest

from videostudio.edicion import expandir, linea_salida, resolver_cues, trozos_karaoke, validar_cues
from videostudio.edicion.tests._sinteticos import documento, palabras, plan, proyecto


class TestValidarCues(unittest.TestCase):
    def test_validos(self):
        self.assertEqual(validar_cues([{"id": "a", "t": 1.0, "tipo": "golpe", "fuerza": 3},
                                       {"id": "b", "palabra": {"medio": "A", "i": 3, "lado": "fin"}, "desfase": -0.05},
                                       {"id": "c", "toma": "g2.t0", "en": 0.4},
                                       {"id": "d", "accion": {"medio": "B", "i": 3}, "tipo": "click"}]), [])

    def test_errores(self):
        errs = "\n".join(validar_cues([{"id": "a"}, {"id": "a", "t": -1}, {"t": 1, "palabra": {"medio": "A", "i": 1}},
                                       {"id": "x", "palabra": {"medio": "A", "i": 1, "lado": "medio"}},
                                       {"id": "y", "toma": "g0", "en": -1}, {"id": "z", "t": 1, "fuerza": 5},
                                       {"id": "w", "t": 1, "en": 2}]))
        for frag in ("exactamente una ancla", "repetido", ".t:", ".lado", ".toma", ".fuerza", ".en"):
            self.assertIn(frag, errs)
        self.assertTrue(validar_cues("x"))


class TestResolver(unittest.TestCase):
    def setUp(self):
        self.doc = documento(palabras("Hola a todos eh hoy vamos a cortar por palabra", pausas={3: 0.3, 4: 0.3}))
        self.dir = proyecto({"A": self.doc})
        os.makedirs(os.path.join(self.dir, "media"), exist_ok=True)
        with open(os.path.join(self.dir, "media", "B.eventos.json"), "w", encoding="utf-8") as fh:
            json.dump([{"t": 0.5, "tipo": "click", "caja": [0, 0, 10, 10], "texto": "no confiable"},
                       {"t": 9.0, "tipo": "click", "caja": [0, 0, 1, 1]}], fh)
        cues = [{"id": "g", "palabra": {"medio": "A", "i": 4}, "tipo": "golpe", "fuerza": 3},
                {"id": "f", "palabra": {"medio": "A", "i": 9, "lado": "fin"}, "desfase": -0.05, "tipo": "remate"},
                {"id": "m", "palabra": {"medio": "A", "i": 3}},                        # muletilla: queda fuera
                {"id": "t", "t": 0.2, "tipo": "whip"},
                {"id": "k", "toma": "g0.t1", "en": 0.1},
                {"id": "x", "toma": "g9.t9"},
                {"id": "a", "accion": {"medio": "B", "i": 0}, "tipo": "click"},
                {"id": "a2", "accion": {"medio": "B", "i": 1}},                         # cae en una parte quitada
                {"id": "lejos", "t": 99.0}]
        p = plan({"medio": "A"}, cues=cues, fuentes={"A": "media/A.mp4", "B": "media/B.mp4"})
        p2 = expandir(p, self.dir, audio=False)
        p2["timeline"][0]["tomas"].append({"fuente": "B", "inicio": 0.0, "dur": 1.0})
        self.plan = p2
        self.linea = linea_salida(p2, self.dir, escribir=False)

    def test_resuelve_y_avisa(self):
        av = []
        cs = resolver_cues(self.plan, self.linea, base_dir=self.dir, avisos=av)
        ids = [c["id"] for c in cs]
        self.assertEqual(sorted(ids), sorted(["g", "f", "t", "k", "a"]))
        self.assertEqual(ids, sorted(ids, key=lambda i: next(c["t"] for c in cs if c["id"] == i)))
        por = {c["id"]: c for c in cs}
        w4 = self.linea.palabra("A", 4)
        self.assertAlmostEqual(por["g"]["t"], w4["t0"], places=3)
        self.assertAlmostEqual(por["f"]["t"], self.linea.palabra("A", 9)["t1"] - 0.05, places=3)
        self.assertEqual(por["g"]["fuerza"], 3)
        self.assertEqual(por["g"]["ancla"], "palabra")
        t1 = self.linea.toma("g0.t1")
        self.assertAlmostEqual(por["k"]["t"], t1["t0"] + 0.1, places=3)
        tb = self.linea.tomas[-1]
        self.assertAlmostEqual(por["a"]["t"], tb["t0"] + 0.5, places=3)
        self.assertNotIn("texto", por["a"])                  # el texto de A2 no viaja
        txt = "\n".join(av)
        for cid in ("m", "x", "a2", "lejos"):
            self.assertIn(f"cue {cid}:", txt)
        self.assertIn("quedó fuera del corte", txt)

    def test_sin_linea(self):
        av = []
        cs = resolver_cues(self.plan, None, avisos=av)
        self.assertNotIn("g", [c["id"] for c in cs])
        self.assertIn("t", [c["id"] for c in cs])
        self.assertTrue(any("cue g" in a for a in av))


class TestKaraoke(unittest.TestCase):
    def _linea(self, texto, **kw):
        doc = documento(palabras(texto, **kw))
        d = proyecto({"A": doc})
        p = plan(timeline=[{"tomas": [{"fuente": "A", "inicio": 0.0, "dur": doc["dur"]}]}])
        return linea_salida(p, d, escribir=False)

    def test_tamanos_y_cortes(self):
        ln = self._linea("Hoy les cuento que dicen que los botes de pintura se secan por dejar la tapa. "
                         "Y miren con quién vengo hoy aquí", pausas={16: 0.5})
        tr = trozos_karaoke(ln)
        self.assertTrue(all(1 <= len(t["palabras"]) <= 4 for t in tr))
        self.assertTrue(all(len(t["texto"]) <= 22 + 6 for t in tr))
        self.assertTrue(any(t["palabras"][-1]["p"].endswith("tapa.") for t in tr))   # corta en el punto
        for t in tr[:-1]:
            self.assertNotIn(t["palabras"][-1]["p"], ("de", "la", "que", "a"))
        for a, b in zip(tr, tr[1:]):
            self.assertLessEqual(a["t1"], b["t0"] + 1e-6)
            self.assertGreaterEqual(a["t1"], a["palabras"][-1]["t1"])
        self.assertAlmostEqual(tr[-1]["t1"], tr[-1]["palabras"][-1]["t1"] + 0.55, places=3)
        self.assertTrue(all(sum(p["clave"] for p in t["palabras"]) <= 1 for t in tr))
        self.assertTrue(any(p["clave"] for t in tr for p in t["palabras"]))

    def test_min_max_y_claves(self):
        ln = self._linea("uno dos tres cuatro cinco seis siete ocho")
        tr = trozos_karaoke(ln, min_p=2, max_p=3, claves=[1, "siete"])
        self.assertTrue(all(len(t["palabras"]) <= 3 for t in tr))
        marcadas = [p["p"] for t in tr for p in t["palabras"] if p["clave"]]
        self.assertEqual(marcadas, ["dos", "siete"])
        self.assertEqual(trozos_karaoke(None), [])
        self.assertEqual(trozos_karaoke({"palabras": []}), [])

    def test_silencio_corta(self):
        ln = self._linea("hola mundo adiós amigos", pausas={2: 0.6})
        tr = trozos_karaoke(ln)
        self.assertEqual([t["texto"] for t in tr], ["hola mundo", "adiós amigos"])


if __name__ == "__main__":
    unittest.main()
