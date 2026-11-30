# -*- coding: utf-8 -*-
"""Reglas «cada vez que… haz…» con un análisis y un plan sintéticos (sin IA, sin video; ~1 s)."""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

ANALISIS = {"medios": [
    {"id": "A", "tipo": "video", "ruta": "C:/no_existe/a.mp4", "dur": 30,
     "contenido": {"etapas": {"voz": {"palabras": [[1.0, 1.3, "Hola"], [5.0, 5.4, "TV"], [9.0, 9.3, "te"],
                                                   [9.3, 9.6, "ve"], [12.0, 12.5, "eh"], [14.0, 14.4, "500"],
                                                   [16.0, 16.4, "jajaja"]],
                                      "muletillas": [[12.0, 12.5, "eh"]]},
                              "pose": {"gestos": [[20.0, 21.0, "levantar la mano", 0.8]]},
                              "cursor": {"clics": [{"t": 22.0, "x": 0.3, "y": 0.6, "conf": 0.8}]}}}},
    {"id": "M1", "tipo": "audio", "ruta": "C:/no_existe/m.wav", "analisis": {"beats": [0.5, 1.0, 1.5], "downbeats": [0.5]}}]}
PLAN = {"formato": "deveyes/plan@1", "proyecto": {"ancho": 1280, "alto": 720, "fps": 30, "duracion": 25},
        "fuentes": {"A": "C:/no_existe/a.mp4"}, "musica": {"bpm": 120},
        "timeline": [{"id": "g1", "tomas": [{"fuente": "A", "inicio": 0, "dur": 25}]}], "overlays": [], "sfx": []}


class TestReglas(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="deveyes_reglas_")
        self.env = mock.patch.dict(os.environ, {"DEVEYES_REGLAS_PLANTILLAS": os.path.join(self.tmp, "plantillas.json")})
        self.env.start()
        from videostudio.pipeline.proyecto import Proyecto
        self.p = Proyecto.crear("Reglas", carpeta=os.path.join(self.tmp, "p"))
        with open(self.p.ruta("analisis.json"), "w", encoding="utf-8") as fh:
            json.dump(ANALISIS, fh)
        self.p.guardar_version(json.loads(json.dumps(PLAN)), "generar")

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_palabra_con_variantes_sfx_y_logo(self):
        from videostudio import reglas
        r = reglas.crear(self.p, {"texto": "cada vez que diga TV pon un ding y el logo",
                                  "disparador": {"tipo": "palabra", "valor": "TV", "variantes": ["te ve"]},
                                  "acciones": [{"tipo": "sfx", "sonido": "ding"},
                                               {"tipo": "sticker", "imagen": "logo"}], "duracion": 1.5})
        self.assertEqual(r["n"], 2)
        self.assertEqual([c["t0"] for c in r["coincidencias"]], [5.0, 9.0])
        self.assertEqual(r["coincidencias"][0]["salida"], [[5.0, 5.4]])
        res = reglas.aplicar(self.p, validar=False)
        self.assertTrue(res["cambio"])
        plan = self.p.plan()
        sfx = [s for s in plan["sfx"] if s.get("_regla")]
        self.assertEqual(len(sfx), 2)
        self.assertTrue(os.path.isfile(sfx[0]["archivo"]))          # ding sintetizado (animacion.sonidos)
        logos = [o for o in plan["overlays"] if o.get("imagen") == "logo"]
        self.assertEqual([(o["t_in"], o["t_out"]) for o in logos], [(5.0, 6.5), (9.0, 10.5)])
        # descartar una y re-aplicar: queda una (y no se duplica lo anterior)
        reglas.decidir(self.p, r["id"], r["coincidencias"][1]["id"], "descartada")
        reglas.aplicar(self.p, validar=False)
        self.assertEqual(len([s for s in self.p.plan()["sfx"] if s.get("_regla")]), 1)
        # el estado se conserva al recalcular
        self.assertEqual(reglas.recalcular(self.p)["reglas"][0]["n_aprobadas"], 1)

    def test_cifra_texto_y_desfase(self):
        from videostudio import reglas
        reglas.crear(self.p, {"disparador": {"tipo": "palabra", "patron": r"^\d+([.,]\d+)?%?$"},
                              "acciones": [{"tipo": "texto", "texto": "{valor}", "tamano": 200}], "desfase": -0.2})
        reglas.aplicar(self.p, validar=False)
        t = [o for o in self.p.plan()["overlays"] if o.get("_regla")]
        self.assertEqual(t[0]["texto"], "500")
        self.assertAlmostEqual(t[0]["t_in"], 13.8)

    def test_cortar_muletillas_parte_la_toma(self):
        from videostudio import reglas
        reglas.crear(self.p, {"disparador": {"tipo": "muletilla"}, "acciones": [{"tipo": "cortar"}], "min_sep": 0})
        res = reglas.aplicar(self.p, validar=False)
        self.assertEqual(res["resumen"]["cortes"], 1)
        tomas = self.p.plan()["timeline"][0]["tomas"]
        self.assertEqual([(t["inicio"], t["dur"]) for t in tomas], [(0, 12.0), (12.5, 12.5)])
        self.assertFalse(reglas.aplicar(self.p, validar=False)["cambio"])   # re-aplicar no corta dos veces

    def test_gesto_clic_risa_y_beat(self):
        from videostudio import reglas
        g = reglas.crear(self.p, {"disparador": {"tipo": "gesto", "valor": "levantar la mano"},
                                  "acciones": [{"tipo": "efecto", "efecto": "crash_zoom"}]})
        c = reglas.crear(self.p, {"disparador": {"tipo": "clic"}, "acciones": [{"tipo": "camara"}]})
        r = reglas.crear(self.p, {"disparador": {"tipo": "risa"}, "acciones": [{"tipo": "sfx", "sonido": "whoosh"}]})
        b = reglas.crear(self.p, {"disparador": {"tipo": "downbeat"}, "acciones": [{"tipo": "flash"}]})
        self.assertEqual((g["n"], c["n"], b["n"]), (1, 1, 1))
        self.assertGreaterEqual(r["n"], 1)
        reglas.aplicar(self.p, validar=False)
        plan = self.p.plan()
        zp = [e for e in plan["efectos"] if e.get("efecto") == "zoom_punto"]
        self.assertEqual((zp[0]["x"], zp[0]["y"]), (0.3, 0.6))                # zoom al clic
        self.assertEqual(plan["flashes"][0]["t"], 0.5)

    def test_plantillas_y_validacion(self):
        from videostudio import reglas
        r = reglas.crear(self.p, {"disparador": {"tipo": "palabra", "valor": "TV"}, "acciones": ["ding"]})
        p = reglas.guardar_plantilla(self.p, r["id"], "Ding TV")
        self.assertEqual(reglas.plantillas()[0]["nombre"], "Ding TV")
        r2 = reglas.usar_plantilla(self.p, p["id"])
        self.assertEqual(r2["id"], "r2")
        with self.assertRaises(ValueError):
            reglas.normalizar({"disparador": {"tipo": "telepatia"}, "acciones": ["ding"]})
        with self.assertRaises(ValueError):
            reglas.normalizar({"disparador": {"tipo": "palabra", "valor": "x"}, "acciones": [{"tipo": "volar"}]})
        n = reglas.desde_texto("cuando diga hola pon confeti", llamar=lambda t: {"json": {
            "disparador": {"tipo": "palabra", "valor": "hola"}, "acciones": [{"tipo": "efecto", "efecto": "confeti"}]}})
        self.assertEqual(n["disparador"]["valor"], "hola")

    def test_musica_reeditada_en_compases(self):
        from videostudio.reglas.motor import _musica_a_salida
        plan = {"musica": {"fuente": "M1", "bpm": 120, "primer_beat": 0.05, "beats_por_compas": 4,
                           "tramos": [{"fuente": "M1", "compas_desde": 0, "compas_hasta": 2, "en_compas": 0},
                                      {"fuente": "M1", "compas_desde": 10, "compas_hasta": 12, "en_compas": 2}]}}
        self.assertEqual(_musica_a_salida(plan, 0.05, "M1"), [0.0])
        self.assertEqual(_musica_a_salida(plan, 20.05, "M1"), [4.0])          # compás 10 -> sale en el compás 2
        self.assertEqual(_musica_a_salida(plan, 10.0, "M1"), [])              # tramo que no se usa
        self.assertEqual(_musica_a_salida(plan, 0.05, "M2"), [])              # otra pista

    def test_quitar_todo(self):
        from videostudio import reglas
        reglas.crear(self.p, {"disparador": {"tipo": "palabra", "valor": "TV"}, "acciones": [{"tipo": "flash"}]})
        reglas.aplicar(self.p, validar=False)
        self.assertTrue(reglas.quitar_todo(self.p)["cambio"])
        self.assertFalse([f for f in self.p.plan().get("flashes", []) if f.get("_regla")])


if __name__ == "__main__":
    unittest.main()
