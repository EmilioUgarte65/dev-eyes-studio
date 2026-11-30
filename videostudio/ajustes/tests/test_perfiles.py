# -*- coding: utf-8 -*-
"""Pruebas de perfiles: crear/editar/borrar, PIN, activar (carpeta de proyectos, ajustes de IA y variables),
migración con respaldo sin mover proyectos, preferencias, API y métricas. python -m unittest videostudio.ajustes.tests.test_perfiles"""
from __future__ import annotations

import json
import os
import unittest
import zipfile

from .aislar import Aislado


class Base(unittest.TestCase):
    def setUp(self):
        self.ais = Aislado().__enter__()
        self.tmp = self.ais.tmp

    def tearDown(self):
        self.ais.__exit__(None, None, None)


class TestPerfiles(Base):
    def test_crear_editar_pin_activar_borrar(self):
        from videostudio import perfiles
        from videostudio.pipeline import proyecto as pp
        self.assertEqual([p["id"] for p in perfiles.listar()], ["principal"])
        ana = perfiles.crear("Ana Gómez", avatar="🎨", pin="1234")
        self.assertEqual(ana["id"], "ana_gomez")
        self.assertTrue(ana["tiene_pin"])
        self.assertNotIn("pin", ana)
        with self.assertRaises(ValueError):
            perfiles.crear("ana gómez")          # nombre repetido
        with self.assertRaises(ValueError):
            perfiles.crear("Beto", pin="12")      # PIN corto
        with self.assertRaises(PermissionError):
            perfiles.activar("ana_gomez", "0000")
        p = perfiles.activar("ana_gomez", "1234")
        self.assertEqual(p["id"], "ana_gomez")
        self.assertEqual(os.environ["DEVEYES_PERFIL"], "ana_gomez")
        esperado = os.path.join(self.tmp, "proyectos_ana_gomez")
        self.assertEqual(os.path.normcase(pp.PROYECTOS_DEFECTO), os.path.normcase(esperado))
        self.assertTrue(os.path.isdir(esperado))
        # proyectos separados por perfil
        pp.Proyecto.crear("De Ana")
        self.assertEqual([d["id"] for d in pp.Proyecto.listar()], ["De_Ana"])
        perfiles.activar("principal")
        self.assertEqual(pp.Proyecto.listar(), [])
        # editar: quitar el PIN exige el actual
        with self.assertRaises(PermissionError):
            perfiles.editar("ana_gomez", {"pin": ""}, "9999")
        self.assertFalse(perfiles.editar("ana_gomez", {"pin": "", "color": "#112233"}, "1234")["tiene_pin"])
        # borrar conservando proyectos: el perfil va a respaldos y los proyectos se quedan
        info = perfiles.borrar("ana_gomez", conservar_proyectos=True)
        self.assertTrue(os.path.isdir(info["perfil_respaldado_en"]))
        self.assertTrue(os.path.isfile(os.path.join(esperado, "De_Ana", "proyecto.json")))
        self.assertEqual([p["id"] for p in perfiles.listar()], ["principal"])
        with self.assertRaises(ValueError):
            perfiles.borrar("principal")

    def test_borrar_sin_conservar_va_a_papelera(self):
        from videostudio import perfiles
        from videostudio.pipeline.proyecto import Proyecto
        perfiles.crear("Beto")
        perfiles.activar("beto")
        Proyecto.crear("X")
        info = perfiles.borrar("beto", conservar_proyectos=False)
        self.assertEqual(perfiles.id_actual(), "principal")
        self.assertFalse(info["proyectos_conservados"])
        self.assertTrue(os.path.isfile(os.path.join(info["proyectos_en_papelera"], "X", "proyecto.json")))

    def test_ajustes_de_ia_por_perfil(self):
        from videostudio import perfiles
        from videostudio.ajustes import config
        config.guardar({"modelo": "opus", "encoder": "cpu"})          # principal -> config.json global
        self.assertEqual(os.environ["DEVEYES_MODELO"], "opus")
        perfiles.crear("Caro")
        perfiles.activar("caro")
        self.assertEqual(config.cargar()["modelo"], "opus")            # hereda lo global
        config.guardar({"modelo": "haiku", "proveedor": "chatgpt", "encoder": "nvenc"})
        self.assertEqual(os.environ["DEVEYES_MODELO"], "haiku")
        self.assertEqual(perfiles.ajustes("caro")["modelo"], "haiku")
        with open(config.ruta(), encoding="utf-8") as fh:
            g = json.load(fh)
        self.assertEqual(g["modelo"], "opus")                          # el global no cambió
        self.assertEqual(g["encoder"], "nvenc")                        # lo no personal sí es global
        perfiles.activar("principal")
        self.assertEqual(os.environ["DEVEYES_MODELO"], "opus")
        self.assertEqual(config.cargar()["proveedor"], "claude")

    def test_migracion_respalda_y_no_mueve_proyectos(self):
        from videostudio import perfiles
        from videostudio.pipeline.proyecto import Proyecto
        Proyecto.crear("Viejo", os.path.join(os.environ["DEVEYES_PROYECTOS"], "Viejo"))
        os.makedirs(os.path.join(self.tmp, "appdata"), exist_ok=True)
        with open(os.path.join(self.tmp, "appdata", "config.json"), "w", encoding="utf-8") as fh:
            json.dump({"modelo": "sonnet"}, fh)
        r = perfiles.iniciar()
        self.assertEqual(r["activo"], "principal")
        resp = r["migracion"]["respaldo"]
        self.assertTrue(os.path.isfile(resp), resp)
        with zipfile.ZipFile(resp) as z:
            nombres = z.namelist()
        self.assertIn("appdata/config.json", nombres)
        self.assertIn("proyectos/Viejo/proyecto.json", nombres)
        self.assertTrue(os.path.isfile(os.path.join(os.environ["DEVEYES_PROYECTOS"], "Viejo", "proyecto.json")))
        self.assertEqual(perfiles.leer("principal")["nombre"], "Principal")
        self.assertIsNone(perfiles.iniciar()["migracion"])             # una sola vez

    def test_iniciar_respeta_pin(self):
        from videostudio import perfiles
        perfiles.migrar_a_principal()
        perfiles.crear("Dani", pin="4321")
        perfiles._guardar_general({"ultimo": "dani"})
        self.assertEqual(perfiles.iniciar()["activo"], "principal")    # con PIN no se abre solo
        self.assertTrue(perfiles.estado_seleccion()["requiere_seleccion"])

    def test_prefs_y_recientes(self):
        from videostudio import perfiles
        perfiles.guardar_prefs({"espacio": {"panel": 320}, "favoritos": {"efectos": ["glitch"]}})
        for v in ("a", "b", "a"):
            perfiles.registrar_reciente("proyectos", v)
        pr = perfiles.prefs()
        self.assertEqual(pr["espacio"]["panel"], 320)
        self.assertEqual([x["v"] for x in pr["recientes"]["proyectos"]], ["a", "b"])


class TestApi(Base):
    def test_api_perfiles_y_metricas(self):
        from fastapi.testclient import TestClient
        from videostudio.app import server
        c = TestClient(server.app)
        r = c.post("/api/perfiles", json={"nombre": "Equipo", "pin": "5555"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(c.post("/api/perfiles/equipo/activar", json={"pin": "1"}).status_code, 403)
        self.assertEqual(c.post("/api/perfiles/equipo/activar", json={"pin": "5555"}).json()["id"], "equipo")
        r = c.post("/api/proyectos", json={"nombre": "Reel uno"})
        self.assertEqual(r.status_code, 200, r.text)
        lista = c.get("/api/proyectos").json()
        self.assertEqual(lista["perfil"]["id"], "equipo")
        self.assertEqual([p["id"] for p in lista["proyectos"]], ["Reel_uno"])
        c.put("/api/perfiles/actual/prefs", json={"espacio": {"x": 1}})
        self.assertEqual(c.get("/api/perfiles/actual").json()["prefs"]["espacio"], {"x": 1})
        m = c.get("/api/metricas").json()
        self.assertEqual(m["total"]["proyectos"], 1)
        self.assertEqual({p["id"] for p in m["por_perfil"]}, {"principal", "equipo"})
        r = c.post("/api/perfiles/equipo/borrar", json={"confirmar": "otro"})
        self.assertEqual(r.status_code, 400)
        r = c.post("/api/perfiles/equipo/borrar", json={"confirmar": "Equipo", "pin": "5555"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(c.get("/api/perfiles").json()["activo"], "principal")


class TestMetricas(unittest.TestCase):
    def test_estimacion(self):
        from videostudio.ajustes.metricas import estimar
        plan = {"proyecto": {"duracion": 60}, "timeline": [{"tomas": [{}] * 30}], "overlays": [{}] * 10}
        e = estimar(plan, tiempo_activo_s=600)
        self.assertEqual(e["manual_min"], 15 + 40 + 22.5 + 10)
        self.assertEqual(e["ahorrado_min"], round(87.5 - 10, 1))
        self.assertEqual(estimar(None, 100)["ahorrado_min"], 0)


if __name__ == "__main__":
    unittest.main()
