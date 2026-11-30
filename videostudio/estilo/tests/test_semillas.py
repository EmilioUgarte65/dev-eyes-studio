# -*- coding: utf-8 -*-
"""Semillas de gustos del perfil de estilo (estilo/semillas/*.json): sembrar sin pisar lo que el perfil ya tiene,
idempotente, por perfil, y el endpoint POST /api/estilo/sembrar. Nunca toca el perfil real (DEVEYES_ESTILO o
DEVEYES_PERFILES_DIR en una carpeta temporal).

    python -W ignore -m unittest videostudio.estilo.tests.test_semillas
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

from videostudio.estilo import perfil as E
from videostudio.estilo.tests.test_estilo import PLAN


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="desem_")
        self.env = mock.patch.dict(os.environ, {"DEVEYES_ESTILO": os.path.join(self.tmp, "estilo.json")})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestSemillas(Base):
    def test_semilla_promos_epicas_valida(self):
        s = E.leer_semilla("promos_epicas")
        self.assertEqual(s["formato"], E.FORMATO)
        self.assertTrue(set(s["manual"]) <= set(E.MANUAL))
        m = s["manual"]
        self.assertEqual((m["formato"], m["duracion"]), ("9:16", 15))
        self.assertTrue(any("PRESENTA" in x for x in m["evitar"]))
        self.assertTrue(any("campanitas" in x for x in m["evitar"]))
        # lo que ve la IA no se corta: «NUNCA: …» muestra 160 caracteres y las notas 200
        self.assertLessEqual(len(", ".join(m["evitar"])), 160)
        self.assertLessEqual(len(m["notas"]), 200)
        # efectos y transición existen en el motor (las plantillas sin IA los usan tal cual)
        import videostudio.efectos  # noqa: F401 - registra los efectos
        from videostudio.efectos.nucleo import REGISTRO
        from videostudio.efectos.transiciones import TRANSICIONES
        for e in m["efectos"]:
            self.assertIn(e, REGISTRO, e)
        self.assertIn(m["transicion"], TRANSICIONES)
        self.assertIn("promos_epicas", [x["id"] for x in E.semillas()])
        for malo in ("../estilo", "PROMOS_EPICAS", "no_existe"):
            with self.assertRaises(ValueError):
                E.leer_semilla(malo)

    def test_sembrar_perfil_vacio_e_idempotente(self):
        r = E.sembrar()
        self.assertFalse(r["ya_sembrada"])
        self.assertEqual(r["aplicadas"]["formato"], "9:16")
        d1 = E.cargar()
        self.assertEqual(d1["manual"]["duracion"], 15)
        self.assertEqual(d1["semillas"]["promos_epicas"]["version"], 1)
        txt = E.resumen_para_ia()
        self.assertIn("NUNCA: campanitas", txt)
        self.assertIn("formato 9:16 ~15 s", txt)
        self.assertIn("Gancho urgente", txt)
        # otra vez: no cambia nada (ni la fecha de actualizado)
        r2 = E.sembrar()
        self.assertTrue(r2["ya_sembrada"])
        self.assertEqual(r2["aplicadas"], {})
        self.assertEqual(E.cargar(), d1)
        # forzada: con las mismas reglas de no pisar, tampoco cambia los gustos
        r3 = E.sembrar(forzar=True)
        self.assertEqual(r3["aplicadas"], {})
        self.assertEqual(E.cargar()["manual"], d1["manual"])

    def test_no_pisa_lo_manual_ni_lo_aprendido(self):
        for _ in range(2):
            E.registrar("plan_aceptado", {"plan": PLAN})            # aprendió: 9:16, zoom_blur, bounce, ...
        E.editar({"tipografia": "Montserrat", "duracion": 30, "evitar": ["strobe"], "notas": "marca seria"})
        r = E.sembrar()
        m = E.cargar()["manual"]
        self.assertEqual(m["duracion"], 30)                         # fijado a mano: se queda
        self.assertEqual(m["notas"], "marca seria")
        self.assertEqual(m["tipografia"], "Montserrat")
        self.assertEqual(m["evitar"][0], "strobe")                  # evitar se une, no se reemplaza
        self.assertIn("latidos", m["evitar"])
        self.assertNotIn("transicion", m)                           # ya aprendió zoom_blur de sus planes
        self.assertNotIn("efectos", m)                              # ya aprendió bounce, lut...
        self.assertNotIn("formato", m)                              # ya aprendió 9:16
        self.assertEqual(r["omitidas"]["duracion"], "ya lo tenía fijado a mano")
        self.assertEqual(r["omitidas"]["transicion"], "ya lo aprendió de sus videos")
        self.assertEqual(set(r["aplicadas"]), {"evitar"})        # todo lo demás ya lo tenía o lo aprendió
        self.assertEqual(E.resumen()["transiciones"][0], "zoom_blur")
        self.assertEqual(E.resumen()["n_planes"], 2)                # lo aprendido sigue intacto

    def test_por_perfil(self):
        os.environ.pop("DEVEYES_ESTILO", None)
        # todo en la carpeta temporal: perfiles y carpetas de proyectos (crear un perfil también crea la suya)
        with mock.patch.dict(os.environ, {"DEVEYES_PERFILES_DIR": os.path.join(self.tmp, "perfiles"),
                                          "DEVEYES_PROYECTOS": os.path.join(self.tmp, "proyectos"),
                                          "DEVEYES_PERFIL": "principal"}):
            from videostudio import perfiles
            otro = perfiles.crear("Pruebas")["id"]
            E.sembrar(otro)
            self.assertEqual(E.cargar(otro)["manual"]["formato"], "9:16")
            self.assertEqual(E.cargar()["manual"], {})              # el activo (principal) no se tocó
            self.assertTrue(os.path.isfile(E.ruta(otro)))
            with self.assertRaises(ValueError):
                E.sembrar("no-existe")
            self.assertFalse(os.path.isdir(os.path.join(self.tmp, "perfiles", "no-existe")))

    def test_musica_manual_es_lista(self):
        E.editar({"musica": "épica"})                               # el panel la guarda como texto
        self.assertEqual(E.resumen()["musica"][0], "épica")
        self.assertIn("música: épica", E.resumen_para_ia())        # antes salía «é, p, i, c, a»
        self.assertEqual(E.defaults_plantilla()["musica"], "épica")


class TestApi(Base):
    def test_post_sembrar(self):
        try:
            from fastapi import FastAPI
            from fastapi.testclient import TestClient
        except Exception as ex:  # noqa: BLE001 - sin fastapi/httpx instalados no hay API que probar
            self.skipTest(f"sin fastapi: {ex}")
        from videostudio.estilo.api import router
        app = FastAPI()
        app.include_router(router)
        c = TestClient(app)
        self.assertIn("promos_epicas", [s["id"] for s in c.get("/api/estilo/semillas").json()["semillas"]])
        r = c.post("/api/estilo/sembrar", json={})
        self.assertEqual(r.status_code, 200)
        j = r.json()
        self.assertFalse(j["sembrado"]["ya_sembrada"])
        self.assertEqual(j["manual"]["formato"], "9:16")
        self.assertIn("promos_epicas", j["semillas"])
        self.assertTrue(c.post("/api/estilo/sembrar", json={"semilla": "promos_epicas"}).json()["sembrado"]["ya_sembrada"])
        self.assertEqual(c.post("/api/estilo/sembrar", json={"semilla": "../x"}).status_code, 400)
        with open(E.ruta(), encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["manual"]["duracion"], 15)


if __name__ == "__main__":
    unittest.main()
