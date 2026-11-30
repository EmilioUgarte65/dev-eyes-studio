# -*- coding: utf-8 -*-
"""Revisión en la red local, versiones, aprobaciones, historial por perfil, .deproj y recuperación.
python -m unittest videostudio.colab.tests.test_colab"""
from __future__ import annotations

import json
import os
import shutil
import socket
import unittest
import urllib.error
import urllib.request

from videostudio.ajustes.tests.aislar import Aislado
from videostudio.marca.tests.test_marca import medios_de_prueba


def _puerto_libre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Base(unittest.TestCase):
    def setUp(self):
        self.ais = Aislado().__enter__()
        self.m = medios_de_prueba(os.path.join(self.ais.tmp, "medios"))
        from fastapi.testclient import TestClient
        from videostudio.app import server
        self.c = TestClient(server.app)
        r = self.c.post("/api/proyectos", json={"nombre": "Colab"})
        self.pid, self.carpeta = r.json()["id"], r.json()["carpeta"]
        from videostudio.pipeline.proyecto import Proyecto
        self.p = Proyecto(self.carpeta)

    def tearDown(self):
        from videostudio.colab import revision
        revision.SERVIDOR.detener()
        self.ais.__exit__(None, None, None)

    def render_falso(self):
        os.makedirs(self.p.ruta("salidas"), exist_ok=True)
        shutil.copy(self.m["video"], self.p.salida(False))


class TestRevision(Base):
    def test_versiones_enlace_comentarios_aprobacion_e_historial(self):
        c, pid = self.c, self.pid
        self.assertEqual(c.post(f"/api/proyectos/{pid}/revision").status_code, 400)   # sin render
        self.render_falso()
        e = c.post(f"/api/proyectos/{pid}/revision", json={"nota": "primer corte"}).json()
        self.assertEqual(e["version"], "V001")
        self.assertIsNone(e["url"])                                                 # servidor LAN apagado
        tok = e["token"]
        r = c.post(f"/api/revision/{tok}/comentarios", json={"t": 1.25, "texto": "Más grande el logo"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["autor"], "Principal")                            # desde la app = perfil
        self.assertEqual(c.post(f"/api/revision/{tok}/aprobar", json={"estado": "cambios"}).status_code, 200)
        info = c.get(f"/api/revision/{tok}/info").json()
        self.assertEqual(info["comentarios"][0]["t"], 1.25)
        self.assertEqual(info["aprobacion"]["estado"], "cambios")
        self.assertEqual(c.get(f"/api/revision/{tok}/video").status_code, 200)
        self.assertEqual(c.get("/api/revision/token_que_no_existe_123/info").status_code, 404)
        # segunda versión y comparación
        v2 = c.post(f"/api/proyectos/{pid}/versiones_video", json={"nota": "v2"}).json()
        ids = [v["id"] for v in c.get(f"/api/proyectos/{pid}/versiones_video").json()["versiones"]]
        self.assertEqual(ids, ["V001", v2["id"], "final"])
        self.assertEqual(c.get(f"/api/proyectos/{pid}/versiones_video/V002").status_code, 200)
        self.assertEqual(c.get(f"/api/proyectos/{pid}/versiones_video/..%5Cx").status_code, 404)
        # aprobación desde la app y en la lista de Inicio
        c.post(f"/api/proyectos/{pid}/aprobacion", json={"estado": "aprobado", "nota": "listo"})
        p = next(x for x in c.get("/api/proyectos").json()["proyectos"] if x["id"] == pid)
        self.assertEqual(p["aprobacion"], "aprobado")
        # historial: quién cambió qué (middleware + acciones de colab)
        c.put(f"/api/proyectos/{pid}/nombre", json={"nombre": "Colab 2"})
        h = c.get(f"/api/proyectos/{pid}/historial_cambios").json()["cambios"]
        acciones = [x["accion"] for x in h]
        self.assertIn("renombró el proyecto", acciones)
        self.assertIn("aprobó el video (listo para publicar)", acciones)
        self.assertIn("creó un enlace de revisión", acciones)
        self.assertTrue(all(x.get("perfil") == "principal" for x in h if x["accion"] == "renombró el proyecto"))
        # desactivar el enlace
        c.delete(f"/api/proyectos/{pid}/revision/{tok}")
        self.assertEqual(c.get(f"/api/revision/{tok}/info").status_code, 404)

    def test_servidor_red_local_solo_sirve_revision(self):
        from videostudio.colab import revision
        self.render_falso()
        tok = self.c.post(f"/api/proyectos/{self.pid}/revision").json()["token"]
        puerto = _puerto_libre()
        self.assertEqual(self.c.post("/api/colab/servidor", json={"activo": True, "puerto": puerto}).status_code, 400)
        r = self.c.post("/api/colab/servidor", json={"activo": True, "puerto": puerto, "confirmado": True})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["activo"])
        base = f"http://127.0.0.1:{puerto}"
        html = urllib.request.urlopen(f"{base}/r/{tok}", timeout=5).read().decode("utf-8")
        self.assertIn("revision", html.lower())
        info = json.loads(urllib.request.urlopen(f"{base}/r/{tok}/info", timeout=5).read())
        self.assertEqual(info["version"]["id"], "V001")
        req = urllib.request.Request(f"{base}/r/{tok}/comentarios", method="POST",
                                     data=json.dumps({"t": 0.5, "texto": "<b>hola</b>", "autor": "Cliente"}).encode(),
                                     headers={"Content-Type": "application/json"})
        self.assertEqual(json.loads(urllib.request.urlopen(req, timeout=5).read())["autor"], "Cliente")
        for ruta in ("/api/proyectos", "/api/perfiles", "/index.html", f"/r/{tok}/video?v=final"):
            with self.assertRaises(urllib.error.HTTPError, msg=ruta):
                urllib.request.urlopen(base + ruta, timeout=5)
        self.assertIn(f"/r/{tok}", revision.url_lan(tok))
        self.assertFalse(self.c.post("/api/colab/servidor", json={"activo": False}).json()["activo"])


class TestDeproj(Base):
    def test_exportar_e_importar_con_medios_externos(self):
        from videostudio.colab import deproj
        from videostudio.pipeline.proyecto import Proyecto
        self.p.agregar_medio(self.m["video"])
        plan = {"formato": "deveyes/plan@1", "proyecto": {"ancho": 320, "alto": 240, "duracion": 1},
                "fuentes": {"A": {"ruta": self.m["video"]}, "logo": os.path.join(self.carpeta, "media", "x.png")},
                "timeline": [{"tomas": [{"fuente": "A", "inicio": 0, "dur": 1}]}]}
        self.p.guardar_version(plan, "prueba")
        destino = os.path.join(self.ais.tmp, "export", "colab.deproj")
        info = deproj.exportar(self.p, destino)
        self.assertEqual(info["externos"], 1)
        os.remove(self.m["video"])                                       # en "otra PC" el original no existe
        r = deproj.importar(destino, os.environ["DEVEYES_PROYECTOS"])
        self.assertEqual(r["nombre"], "Colab 2")
        q = Proyecto(r["carpeta"])
        nueva = q.plan()["fuentes"]["A"]["ruta"]
        self.assertTrue(os.path.isfile(nueva), nueva)
        self.assertTrue(nueva.startswith(r["carpeta"]))
        self.assertTrue(q.plan()["fuentes"]["logo"].startswith(r["carpeta"]))
        self.assertTrue(os.path.isfile(q.medios()[0]["ruta"]))
        # un zip con rutas peligrosas se rechaza
        import zipfile
        malo = os.path.join(self.ais.tmp, "malo.deproj")
        with zipfile.ZipFile(malo, "w") as z:
            z.writestr("deproj.json", json.dumps({"formato": deproj.FORMATO, "nombre": "x"}))
            z.writestr("proyecto/proyecto.json", "{}")
            z.writestr("../fuera.txt", "x")
        with self.assertRaises(ValueError):
            deproj.importar(malo, os.environ["DEVEYES_PROYECTOS"])
        # por la API (subida)
        with open(destino, "rb") as fh:
            r = self.c.post("/api/deproj/subir", files={"archivo": ("colab.deproj", fh, "application/zip")})
        self.assertEqual(r.status_code, 200, r.text)


class TestRecuperacion(Base):
    def test_latido_autoguardado_cierre_inesperado_y_restaurar(self):
        from videostudio.colab import recuperacion
        c, pid = self.c, self.pid
        plan = {"formato": "deveyes/plan@1", "proyecto": {"ancho": 320, "alto": 240, "duracion": 1},
                "fuentes": {"A": self.m["imagen"]}, "timeline": [{"tomas": [{"fuente": "A", "inicio": 0, "dur": 1}]}]}
        self.p.guardar_version(plan, "uno")
        r = c.post(f"/api/proyectos/{pid}/latido", json={"sesion": "s1"}).json()
        self.assertIsNotNone(r["punto"])
        self.assertEqual(c.get("/api/recuperacion").json()["pendientes"], [])  # sesión viva en este servidor
        plan2 = dict(plan, titulo="cambio que se perdería")
        self.p.guardar_version(plan2, "dos")
        # cierre inesperado: la sesión quedó abierta y era de otro proceso del servidor
        ses = json.load(open(self.p.ruta("colab", "sesion.json"), encoding="utf-8"))
        ses["servidor"] = "otro"
        json.dump(ses, open(self.p.ruta("colab", "sesion.json"), "w", encoding="utf-8"))
        with open(self.p.ruta("estado.json"), "w", encoding="utf-8") as fh:
            json.dump({"tarea": "preview", "inicio": "2026-10-05T10:00:00", "fin": None, "pasos": []}, fh)
        pend = c.get("/api/recuperacion").json()["pendientes"]
        self.assertEqual(len(pend), 1)
        self.assertTrue(pend[0]["cierre_inesperado"])
        self.assertEqual(pend[0]["tarea_interrumpida"]["tarea"], "preview")
        punto = pend[0]["puntos"][0]["archivo"]
        r = c.post(f"/api/proyectos/{pid}/recuperar", json={"archivo": punto})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.p.plan().get("titulo"), None)                     # volvió al punto guardado
        self.assertEqual([v["accion"] for v in self.p.historial()][-1], "recuperado")
        pend = c.get("/api/recuperacion").json()["pendientes"]          # la tarea a medias sigue para «Retomar»
        self.assertEqual((len(pend), pend[0]["cierre_inesperado"]), (1, False))
        c.post(f"/api/proyectos/{pid}/recuperar/descartar")
        self.assertEqual(c.get("/api/recuperacion").json()["pendientes"], [])
        self.assertEqual(json.load(open(self.p.ruta("estado.json"), encoding="utf-8"))["ok"], False)
        self.assertEqual(c.post(f"/api/proyectos/{pid}/recuperar", json={"archivo": "..\\x.json"}).status_code, 400)
        # cierre limpio (sendBeacon) y métricas
        c.post(f"/api/proyectos/{pid}/latido", json={"sesion": "s2"})
        c.post(f"/api/proyectos/{pid}/cerrar", content=json.dumps({"sesion": "s2"}))
        self.assertTrue(json.load(open(self.p.ruta("colab", "sesion.json"), encoding="utf-8"))["cerrado"])
        recuperacion.sumar_metrica(self.p, "tiempo_activo_s", 120)
        r = c.post(f"/api/proyectos/{pid}/funciono", json={"valor": True, "nota": "muchas vistas"}).json()
        self.assertTrue(r["estilo_actualizado"])
        m = c.get(f"/api/proyectos/{pid}/metricas").json()
        self.assertEqual(m["tiempo_activo_min"], 2.0)
        self.assertTrue(m["funciono"]["valor"])
        from videostudio import estilo
        self.assertEqual(estilo.resumen()["n_funcionaron"], 1)


if __name__ == "__main__":
    unittest.main()
