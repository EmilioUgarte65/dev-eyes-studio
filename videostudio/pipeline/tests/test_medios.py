# -*- coding: utf-8 -*-
"""Medios del proyecto: varias imágenes (antes la segunda se tomaba como logo y borraba la anterior), roles
editables, nota «¿Cómo te gustaría usarlo?», migración de proyectos viejos, medios_para_ia, resumen compacto,
imágenes en `fuentes`, logo del gusto, evento medio_actualizado y toma de imagen fija en el motor.

    python -m unittest videostudio.pipeline.tests.test_medios
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest

from PIL import Image

from videostudio.pipeline.proyecto import Proyecto, medios_para_ia, rol_por_extension, sugerir_rol


class TestMedios(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="deveyes_medios_")
        self.raiz = os.path.join(self.tmp, "proyectos")
        self.p = Proyecto.crear("Prueba medios", os.path.join(self.raiz, "pm"))
        self.f = {}
        for n, modo in (("logo_demo.png", "RGBA"), ("captura1.png", "RGB"), ("arte.jpg", "RGB"),
                        ("personaje.png", "RGBA")):
            self.f[n] = os.path.join(self.tmp, n)
            Image.new(modo, (64, 40), (200, 50, 50)).save(self.f[n])
        for n in ("a.mp4", "b.mp4", "musica.mp3", "voz_narracion.wav"):
            self.f[n] = os.path.join(self.tmp, n)
            with open(self.f[n], "wb") as fh:
                fh.write(b"x" * 10)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_varias_imagenes_no_son_logo(self):
        for n in ("captura1.png", "arte.jpg", "personaje.png"):
            self.p.agregar_medio(self.f[n])
        ms = self.p.medios(tipo="imagen")
        self.assertEqual(len(ms), 3)                                    # ninguna borra a la otra
        self.assertEqual({m["rol"] for m in ms}, {"imagen", "personaje"})  # ninguna es logo
        self.assertEqual(self.p.medios("logo"), [])
        self.assertNotIn("logo", self.p.cuestionario_para_claude())
        # el archivo con «logo» en el nombre se SUGIERE como logo (editable) y no toca a las demás
        m = self.p.agregar_medio(self.f["logo_demo.png"])
        self.assertEqual((m["rol"], m["rol_origen"]), ("logo", "sugerido"))
        self.assertEqual(len(self.p.medios(tipo="imagen")), 4)
        self.assertEqual(rol_por_extension("x.png"), "imagen")
        self.assertEqual(sugerir_rol("fondo_menu.jpg"), "fondo")
        self.assertIsNone(sugerir_rol("captura1.png"))

    def test_varios_videos_y_audios_con_roles(self):
        for n in ("a.mp4", "b.mp4", "musica.mp3", "voz_narracion.wav"):
            self.p.agregar_medio(self.f[n])
        self.assertEqual([m["rol"] for m in self.p.medios(tipo="video")], ["video", "video"])
        self.assertEqual([m["rol"] for m in self.p.medios(tipo="audio")], ["musica", "voz"])
        al = self.p.alias_medios()
        self.assertEqual([al[self.f[n]] for n in ("a.mp4", "b.mp4", "musica.mp3", "voz_narracion.wav")],
                         ["A", "B", "M1", "voz1"])
        m = self.p.agregar_medio(self.f["musica.mp3"], rol="efecto")   # re-agregar con rol = actualizar
        self.assertEqual(m["rol"], "efecto")

    def test_roles_y_nota_editables(self):
        self.p.agregar_medio(self.f["captura1.png"])
        self.p.agregar_medio(self.f["arte.jpg"])
        m = self.p.actualizar_medio(self.f["arte.jpg"], rol="logo", nota="  al final, grande  ")
        self.assertEqual(m["cambios"], {"rol": ["imagen", "logo"], "nota": ["", "al final, grande"]})
        self.assertEqual((m["rol"], m["nota"], m["rol_origen"]), ("logo", "al final, grande", "usuario"))
        self.assertEqual(self.p.actualizar_medio(self.f["arte.jpg"], nota="al final, grande")["cambios"], {})
        with self.assertRaises(ValueError):
            self.p.actualizar_medio(self.f["arte.jpg"], rol="musica")    # rol de otro tipo
        with self.assertRaises(KeyError):
            self.p.actualizar_medio(self.f["a.mp4"], rol="video")        # no está en el proyecto
        self.p.actualizar_medio(self.f["arte.jpg"], rol="marca de agua")  # sinónimo
        self.assertEqual(self.p.medios(tipo="imagen")[1]["rol"], "marca_agua")
        # persiste en disco
        with open(self.p.ruta("proyecto.json"), encoding="utf-8") as fh:
            d = json.load(fh)
        self.assertEqual((d["medios"][1]["rol"], d["medios"][1]["nota"]), ("marca_agua", "al final, grande"))

    def test_migracion_proyecto_viejo(self):
        viejo = {"formato": "deveyes/proyecto@1", "nombre": "viejo", "creado": "x", "modificado": "x",
                 "medios": [{"ruta": self.f["a.mp4"], "rol": "video", "nombre": "a.mp4", "bytes": 10},
                            {"ruta": self.f["musica.mp3"], "rol": "musica", "nombre": "musica.mp3", "bytes": 10},
                            {"ruta": self.f["arte.jpg"], "rol": "logo", "nombre": "arte.jpg", "bytes": 10}]}
        with open(self.p.ruta("proyecto.json"), "w", encoding="utf-8") as fh:
            json.dump(viejo, fh)
        ms = self.p.medios()
        self.assertEqual([(m["tipo"], m["rol"], m["nota"]) for m in ms],
                         [("video", "video", ""), ("audio", "musica", ""), ("imagen", "logo", "")])
        self.assertEqual(len(self.p.medios("video")), 1)                 # compatibilidad con pasos.analizar
        self.assertEqual(self.p.cuestionario_para_claude()["logo"], self.f["arte.jpg"].replace("\\", "/"))
        # agregar otra imagen a un proyecto viejo ya no borra su logo
        self.p.agregar_medio(self.f["captura1.png"])
        self.assertEqual([m["rol"] for m in self.p.medios(tipo="imagen")], ["logo", "imagen"])

    def test_medios_para_ia_y_resumen(self):
        for n in ("a.mp4", "musica.mp3", "logo_demo.png", "captura1.png"):
            self.p.agregar_medio(self.f[n])
        self.p.actualizar_medio(self.f["captura1.png"], nota="usar como fondo del cierre")
        self.p.actualizar_medio(self.f["a.mp4"], nota="solo los primeros 30 s")
        lst = medios_para_ia(self.p)
        self.assertEqual([m["alias"] for m in lst], ["A", "M1", "logo", "img1"])
        for k in ("alias", "tipo", "rol", "rol_texto", "nota", "nombre", "ruta", "duracion", "n_escenas", "bpm",
                  "res"):
            self.assertIn(k, lst[0])
        self.assertEqual(lst[3]["nota"], "usar como fondo del cierre")
        self.assertEqual(lst[3]["res"], "64x40")
        # resumen compacto: rol/nota en videos y las imágenes del proyecto (el análisis no las procesa)
        from videostudio.analysis.compacto import compactar
        an = {"v": "de-analisis/1", "carpeta_salida": self.p.carpeta, "medios": [
            {"id": "A", "tipo": "video", "nombre": "a.mp4", "ruta": self.f["a.mp4"], "dur": 60,
             "analisis": {"dur": 60, "w": 1920, "h": 1080, "fps": 30, "segmentos": [], "muertos": []}}]}
        c = compactar(an)
        self.assertEqual((c["videos"][0]["rol"], c["videos"][0]["nota"]), ("video", "solo los primeros 30 s"))
        imgs = {i["id"]: i for i in c["imagenes"]}
        self.assertEqual(imgs["logo"]["rol"], "logo")
        self.assertEqual(imgs["img1"]["nota"], "usar como fondo del cierre")
        self.assertIn("nota=", c["leyenda"])

    def test_imagenes_en_fuentes_y_logo_del_gusto(self):
        from videostudio.pipeline.gusto import _es_logo
        from videostudio.pipeline.integracion import preparar_plan
        for n in ("captura1.png", "logo_demo.png", "arte.jpg"):
            self.p.agregar_medio(self.f[n])
        cu = self.p.cuestionario_para_claude()
        self.assertEqual(cu["logo"], self.f["logo_demo.png"].replace("\\", "/"))
        self.assertEqual(set(cu["imagenes"]), {"img1", "img2"})
        plan = {"fuentes": {"logo": cu["logo"]}, "timeline": []}
        plan2, _ = preparar_plan(plan, {"medios": []}, cu)
        self.assertEqual(plan2["fuentes"]["img1"], self.f["captura1.png"].replace("\\", "/"))
        self.assertTrue(_es_logo(plan2, {"imagen": "logo"}))
        self.assertFalse(_es_logo(plan2, {"imagen": "img1"}))
        # sin imagen con rol logo: no hay logo (el gusto no pone apertura/cierre con logo)
        self.p.actualizar_medio(self.f["logo_demo.png"], rol="imagen")
        self.assertNotIn("logo", self.p.cuestionario_para_claude())

    def test_api_subir_varias_y_evento(self):
        from fastapi.testclient import TestClient
        from videostudio.app import server
        viejo = server.PROYECTOS_DEFECTO
        server.PROYECTOS_DEFECTO = self.raiz
        try:
            c = TestClient(server.app)
            pid = self.p.id
            otra = os.path.join(self.tmp, "otra")
            os.makedirs(otra)
            Image.new("RGB", (30, 30), (0, 0, 255)).save(os.path.join(otra, "captura1.png"))  # mismo nombre
            for ruta in (self.f["captura1.png"], os.path.join(otra, "captura1.png"), self.f["arte.jpg"]):
                with open(ruta, "rb") as fh:
                    r = c.post(f"/api/proyectos/{pid}/subir", files={"archivo": ("captura1.png" if "captura" in ruta
                                                                               else "arte.jpg", fh)})
                self.assertEqual(r.status_code, 200, r.text)
            ims = self.p.medios(tipo="imagen")
            self.assertEqual(len(ims), 3)                                 # el 2.º «captura1.png» no pisa al 1.º
            self.assertEqual([m["rol"] for m in ims], ["imagen"] * 3)
            r = c.patch(f"/api/proyectos/{pid}/medios", json={"ruta": ims[2]["ruta"], "rol": "logo",
                                                             "nota": "al final con el título"})
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(r.json()["rol"], "logo")
            self.assertEqual(c.patch(f"/api/proyectos/{pid}/medios", json={"ruta": ims[0]["ruta"], "rol": "voz"})
                             .status_code, 400)
            # evento pendiente para la conversación
            from videostudio.chat import Chat
            evs = [m for m in Chat(self.p).cargar()["mensajes"] if m.get("tipo_evento") == "medio_actualizado"]
            self.assertEqual(len(evs), 1)
            self.assertEqual(evs[0]["medio"]["rol"], "logo")
            self.assertIn("al final con el título", evs[0]["texto"])
        finally:
            server.PROYECTOS_DEFECTO = viejo


class TestTomaImagen(unittest.TestCase):
    """El motor acepta una toma cuya fuente es una imagen fija (Ken Burns) y un overlay de imagen cualquiera."""

    def test_render_toma_imagen(self):
        from videostudio.engine.render import render
        from videostudio.engine.video import es_imagen
        tmp = tempfile.mkdtemp(prefix="deveyes_tomaimg_")
        try:
            img = os.path.join(tmp, "foto.jpg")
            Image.new("RGB", (500, 700), (30, 160, 60)).save(img)
            self.assertTrue(es_imagen(img))
            plan = {"formato": "deveyes/plan@1",
                    "proyecto": {"ancho": 320, "alto": 180, "fps": 24,
                                 "codificacion": {"codec": "libx264", "codec_intermedio": "libx264"}},
                    "fuentes": {"img1": img},
                    "timeline": [{"id": "g", "tomas": [{"fuente": "img1", "inicio": 0, "dur": 1.5,
                                                        "zoom": [1.0, 1.2]}]}],
                    "overlays": [{"imagen": "img1", "ancho": 60, "t_in": 0.2, "t_out": 1.2, "pos": "centro"}]}
            ruta = os.path.join(tmp, "plan.json")
            with open(ruta, "w", encoding="utf-8") as fh:
                json.dump(plan, fh)
            out = os.path.join(tmp, "o.mp4")
            info = render(ruta, out, cache_dir=os.path.join(tmp, "cache"), jobs=1, log=lambda *a: None)
            self.assertAlmostEqual(info["duracion"], 1.5, places=1)
            dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                                        "csv=p=0", out], capture_output=True, text=True).stdout)
            self.assertAlmostEqual(dur, 1.5, delta=0.1)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
