# -*- coding: utf-8 -*-
"""Kit de marca y plantillas de proyecto. python -m unittest videostudio.marca.tests.test_marca"""
from __future__ import annotations

import json
import os
import subprocess
import unittest

from videostudio.ajustes.tests.aislar import Aislado

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def medios_de_prueba(d: str) -> dict:
    """Video de 2 s, imagen PNG y audio WAV generados con ffmpeg."""
    os.makedirs(d, exist_ok=True)
    r = {"video": os.path.join(d, "toma.mp4"), "imagen": os.path.join(d, "foto.png"),
         "audio": os.path.join(d, "musica.wav"), "logo": os.path.join(d, "logo.png")}
    ff = ["ffmpeg", "-y", "-v", "error"]
    subprocess.run(ff + ["-f", "lavfi", "-i", "testsrc=size=320x240:rate=30:duration=2", "-pix_fmt", "yuv420p", r["video"]],
                   check=True, creationflags=NO_WINDOW)
    subprocess.run(ff + ["-f", "lavfi", "-i", "color=c=orange:size=320x320", "-frames:v", "1", r["imagen"]], check=True, creationflags=NO_WINDOW)
    subprocess.run(ff + ["-f", "lavfi", "-i", "color=c=white:size=200x80", "-frames:v", "1", r["logo"]], check=True, creationflags=NO_WINDOW)
    subprocess.run(ff + ["-f", "lavfi", "-i", "sine=frequency=440:duration=3", r["audio"]], check=True, creationflags=NO_WINDOW)
    return r


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ais = Aislado().__enter__()
        cls.m = medios_de_prueba(os.path.join(cls.ais.tmp, "medios"))
        from fastapi.testclient import TestClient
        from videostudio.app import server
        cls.c = TestClient(server.app)

    @classmethod
    def tearDownClass(cls):
        cls.ais.__exit__(None, None, None)


class TestKit(Base):
    def test_kit_por_perfil_y_empresa(self):
        from videostudio.marca import kit
        self.assertIsNone(kit.kit_actual())
        kit.agregar_archivo("empresa", "logo", self.m["logo"])
        kit.editar("empresa", {"nombre": "TV", "colores": {"primario": "#f5b82e"}})
        k = kit.kit_actual()
        self.assertEqual((k["origen"], k["colores"]["primario"]), ("empresa", "#F5B82E"))
        self.assertTrue(os.path.isfile(k["logo"]["ruta"]))
        kit.editar("perfil", {"colores": {"acento": "#ff3355"}, "textos": {"cierre": "SÍGUENOS"}})
        kit.agregar_archivo("perfil", "musica", self.m["audio"])
        self.assertEqual(kit.kit_actual()["origen"], "perfil")             # auto: el del perfil manda
        kit.poner_origen("empresa")
        self.assertEqual(kit.kit_actual()["origen"], "empresa")
        kit.poner_origen("auto")
        with self.assertRaises(ValueError):
            kit.agregar_archivo("perfil", "lut", self.m["audio"])          # extensión equivocada
        with self.assertRaises(ValueError):
            kit.editar("perfil", {"colores": {"acento": "rojo"}})
        txt = kit.resumen_para_ia()
        self.assertIn("#FF3355", txt)
        self.assertIn("música de marca", txt)

    def test_proyecto_nuevo_usa_el_kit(self):
        from videostudio.marca import kit
        kit.agregar_archivo("perfil", "logo", self.m["logo"])
        kit.editar("perfil", {"colores": {"acento": "#00AAFF"}, "textos": {"cierre": "VISÍTANOS"}})
        r = self.c.post("/api/proyectos", json={"nombre": "Con marca"})
        self.assertEqual(r.status_code, 200, r.text)
        carpeta = r.json()["carpeta"]
        with open(os.path.join(carpeta, "proyecto.json"), encoding="utf-8") as fh:
            medios = json.load(fh)["medios"]
        self.assertIn("logo", [m["rol"] for m in medios])
        with open(os.path.join(carpeta, "cuestionario.json"), encoding="utf-8") as fh:
            cu = json.load(fh)
        self.assertEqual((cu["color_principal"], cu["texto_cierre"]), ("#00AAFF", "VISÍTANOS"))
        self.assertTrue(os.path.isfile(os.path.join(carpeta, "marca.json")))
        g = self.c.get("/api/marca").json()
        self.assertEqual(g["activo"], "perfil")


class TestPlantillas(Base):
    def test_incluidas_validan(self):
        from videostudio.engine.plan import validar_schema
        from videostudio.marca import plantillas as P
        ids = [p["id"] for p in P.listar()]
        for pid in ("de.reel_producto", "de.testimonio", "de.anuncio_promocion"):
            self.assertIn(pid, ids)
            pl = P.obtener(pid)
            hu = {h["id"]: (self.m["audio"] if h["tipo"] == "audio" else self.m["video"]) for h in pl["huecos"]}
            plan = P.construir_plan(pl, hu, pl["textos"], None)
            self.assertEqual(validar_schema(plan), [], pid)
            self.assertLessEqual(max(t["dur"] for g in plan["timeline"] for t in g["tomas"]), 2.0)  # recortado al medio

    def test_flujo_completo_y_guardar_como_plantilla(self):
        c = self.c
        r = c.post("/api/plantillas/de.reel_producto/proyecto", json={"nombre": "Mi reel"})
        self.assertEqual(r.status_code, 200, r.text)
        pid = r.json()["id"]
        st = c.get(f"/api/proyectos/{pid}/plantilla").json()["plantilla"]
        self.assertEqual(st["faltan"], ["P1", "P2", "P3", "P4"])
        self.assertEqual(c.post(f"/api/proyectos/{pid}/plantilla/armar?preview=false").status_code, 400)
        r = c.put(f"/api/proyectos/{pid}/plantilla/hueco", json={"hueco": "P1", "ruta": self.m["audio"]})
        self.assertEqual(r.status_code, 400)                                # un audio no va en un hueco de video
        for h, k in (("P1", "video"), ("P2", "imagen"), ("P3", "video"), ("P4", "imagen")):
            r = c.put(f"/api/proyectos/{pid}/plantilla/hueco", json={"hueco": h, "ruta": self.m[k]})
            self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["listo"])
        c.put(f"/api/proyectos/{pid}/plantilla/textos", json={"textos": {"producto": "TERMO TV", "precio": "$249"}})
        r = c.post(f"/api/proyectos/{pid}/plantilla/armar?preview=false")
        self.assertEqual(r.status_code, 200, r.text)
        plan = c.get(f"/api/proyectos/{pid}/plan").json()
        plan = plan.get("plan", plan)
        textos = [o.get("texto") for o in plan["overlays"]]
        self.assertIn("TERMO TV", textos)
        self.assertIn("$249", textos)
        self.assertEqual(plan["proyecto"]["ancho"], 1080)
        # guardar un tramo como plantilla nueva (F3) y crear otro proyecto con ella
        r = c.post(f"/api/proyectos/{pid}/guardar_plantilla", json={"nombre": "Mi apertura", "desde": 0, "hasta": 3})
        self.assertEqual(r.status_code, 200, r.text)
        nueva = r.json()
        self.assertEqual(nueva["id"], "usr.mi_apertura")
        self.assertGreaterEqual(nueva["huecos"], 1)
        r = c.post("/api/plantillas/usr.mi_apertura/proyecto", json={"nombre": "Otra"})
        pid2 = r.json()["id"]
        st = c.get(f"/api/proyectos/{pid2}/plantilla").json()["plantilla"]
        for h in st["huecos"]:
            if not h.get("opcional"):
                r = c.put(f"/api/proyectos/{pid2}/plantilla/hueco",
                          json={"hueco": h["id"], "ruta": self.m["imagen" if h["tipo"] == "imagen" else "video"]})
                self.assertEqual(r.status_code, 200, r.text)
        self.assertIn("Foto final del producto", [h["titulo"] for h in st["huecos"]])
        r = c.post(f"/api/proyectos/{pid2}/plantilla/armar?preview=false")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(c.delete("/api/plantillas/de.testimonio").status_code, 400)
        self.assertEqual(c.delete("/api/plantillas/usr.mi_apertura").status_code, 200)


if __name__ == "__main__":
    unittest.main()
