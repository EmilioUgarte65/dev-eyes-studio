# -*- coding: utf-8 -*-
"""Pruebas del motor sin renderizar (≈2 s): schema fusionado, recorte asimétrico, estilos predefinidos,
validación de efectos y filtros de la pasada final.

    python -m unittest videostudio.engine.tests.test_engine
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest

from videostudio.engine import plan as P
from videostudio.engine import recorte as R
from videostudio.engine.final import filtro_final
from videostudio.engine.plan import PlanError, cargar_plan
from videostudio.engine.video import filtro_toma


def _plan_base(video):
    return {
        "formato": "deveyes/plan@1",
        "proyecto": {"ancho": 640, "alto": 360, "fps": 30},
        "fuentes": {"A": video},
        "timeline": [{"tomas": [{"fuente": "A", "inicio": 0, "dur": 1}]}],
    }


class TestMotor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="deveyes_engine_")
        cls.video = os.path.join(cls.tmp, "v.mp4")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=2",
                        "-c:v", "libx264", "-preset", "ultrafast", cls.video], check=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _cargar(self, data):
        ruta = os.path.join(self.tmp, "plan.json")
        with open(ruta, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False)
        return cargar_plan(ruta)

    # ------------------------------------------------------------------ schema
    def test_schema_tiene_efectos_fusionados(self):
        from videostudio.efectos.esquema import esta_fusionado
        with open(P.SCHEMA_PATH, encoding="utf-8") as fh:
            s = json.load(fh)
        self.assertIn("efecto", s["$defs"])
        self.assertIn("efectos", s["properties"])
        self.assertIn("maquina", s["$defs"]["overlay"]["properties"]["anim"]["enum"])
        self.assertTrue(esta_fusionado(s), "plan.schema.json no está al día con el registro de efectos: "
                                           "python -m videostudio.efectos schema")

    # ------------------------------------------------------------------ recorte
    def test_recorte_normalizar_y_filtro(self):
        self.assertEqual(R.normalizar(4), 4)
        self.assertEqual(R.normalizar([4, 4, 4, 4]), 4)          # igual al entero: misma clave de caché
        self.assertEqual(R.normalizar([2, 10, 6, 0]), (2, 10, 6, 0))
        self.assertEqual(R.normalizar("300:160:10:12"), "300:160:10:12")
        self.assertEqual(R.filtro(4), "crop=iw-8:ih-8:4:4")      # idéntico al filtro clásico
        self.assertEqual(R.filtro((2, 10, 6, 0)), "crop=iw-8:ih-10:2:10")
        self.assertEqual(R.filtro("300:160:10:12"), "crop=300:160:10:12")
        self.assertEqual(R.tamano(320, 180, (2, 10, 6, 0)), (312, 170))
        self.assertEqual(R.bordes("300:160:10:12", 320, 180), (10, 12, 10, 8))
        self.assertEqual(R.desde_crop({"w": 312, "h": 170, "x": 2, "y": 10}, 320, 180), [2, 10, 6, 0])
        self.assertEqual(R.desde_crop({"w": 312, "h": 172, "x": 4, "y": 4}, 320, 180), 4)
        for malo in (-1, [1, 2, 3], "1:2:3", True):
            with self.assertRaises(ValueError):
                R.normalizar(malo)

    def test_recorte_asimetrico_en_el_plan(self):
        d = _plan_base(self.video)
        d["fuentes"]["A"] = {"ruta": self.video, "recorte": [2, 10, 6, 0]}
        plan, _ = self._cargar(d)
        sh = plan.grupos[0].tomas[0]
        self.assertEqual(sh.recorte, (2, 10, 6, 0))
        self.assertIn("crop=iw-8:ih-10:2:10,", filtro_toma(sh, 1.0, 640, 360, 30))
        d["fuentes"]["A"]["recorte"] = "300:160:10:12"
        plan, _ = self._cargar(d)
        self.assertIn("crop=300:160:10:12,", filtro_toma(plan.grupos[0].tomas[0], 1.0, 640, 360, 30))
        d["fuentes"]["A"]["recorte"] = 4
        plan, _ = self._cargar(d)
        self.assertIn("crop=iw-8:ih-8:4:4,", filtro_toma(plan.grupos[0].tomas[0], 1.0, 640, 360, 30))
        d["fuentes"]["A"]["recorte"] = "300x160"
        with self.assertRaises(PlanError):
            self._cargar(d)

    # ------------------------------------------------------------------ estilos predefinidos
    def test_estilos_predefinidos(self):
        d = _plan_base(self.video)
        d["overlays"] = [{"texto": "SALTA", "estilo": "barra", "t_in": 0, "t_out": 1},
                         {"texto": "DOS VECES", "estilo": "clave", "t_in": 0, "t_out": 1},
                         {"texto": "PROPIO", "estilo": "barra", "t_in": 0, "t_out": 1}]
        d["estilos"] = {}
        plan, _ = self._cargar(d)
        # tamaños relativos al formato (30-sep-2026): los de 1920x1080 escalados por el alto
        f = d["proyecto"]["alto"] / 1080
        self.assertEqual(plan.overlays[0].spec["tamano"], round(130 * f))
        self.assertEqual(plan.overlays[1].spec["tamano"], round(250 * f))
        self.assertEqual(plan.overlays[1].spec["color"], (0xFF, 0xD2, 0x3F))     # "acento" por defecto
        self.assertTrue(plan.overlays[0].spec["fuente"].lower().endswith("seguibl.ttf"))
        # lo que declara el plan tiene prioridad (planes existentes no cambian)
        d["estilos"] = {"barra": {"tamano": 90, "color": "#FF0000"}}
        d["colores"] = {"acento": "#00FF00"}
        plan, _ = self._cargar(d)
        self.assertEqual(plan.overlays[0].spec["tamano"], 90)
        self.assertEqual(plan.overlays[1].spec["color"], (0, 255, 0))
        d["overlays"][0]["estilo"] = "barrra"
        with self.assertRaises(PlanError) as cm:
            self._cargar(d)
        self.assertIn("barra", str(cm.exception))

    # ------------------------------------------------------------------ validación de efectos
    def test_validar_llama_a_efectos(self):
        d = _plan_base(self.video)
        d["timeline"][0]["tomas"][0]["efectos"] = [{"efecto": "crash_zoom", "fuersa": 0.2}]
        with self.assertRaises(PlanError) as cm:
            self._cargar(d)
        self.assertIn("fuerza", str(cm.exception))
        d["timeline"][0]["tomas"][0]["efectos"] = [{"efecto": "crash_zoom", "fuerza": 0.2}, "impacto"]
        self._cargar(d)

    # ------------------------------------------------------------------ pasada final
    def test_anims_de_texto_sin_fundido_de_entrada(self):
        d = _plan_base(self.video)
        d["overlays"] = [{"texto": "HOLA", "t_in": 0, "t_out": 1, "anim": "maquina"},
                         {"texto": "HOLA", "t_in": 0, "t_out": 1, "anim": "punch"}]
        plan, _ = self._cargar(d)
        _, fc = filtro_final(plan, ["a.png", "b.png"])
        cad_maquina = [c for c in fc if c.endswith("[o0]")][0]
        cad_punch = [c for c in fc if c.endswith("[o1]")][0]
        self.assertNotIn("fade=in", cad_maquina)
        self.assertIn("fade=out", cad_maquina)
        self.assertIn("fade=in:st=0:d=0.06:alpha=1,fade=out", cad_punch)
        # el reloj del fundido va un cuadro adelantado: el primer cuadro ya no sale con alfa 0
        self.assertIn(f"setpts=PTS+1/({plan.fps}*TB),fade=in", cad_punch)
        self.assertNotIn("setpts=PTS+1/", cad_maquina)

    def test_render_pasa_fps_a_png_overlay(self):
        import importlib
        import inspect
        mod = importlib.import_module("videostudio.engine.render")
        self.assertRegex(inspect.getsource(mod.render), r"png_overlay([^)]*, cache, plan.fps)")


if __name__ == "__main__":
    unittest.main()
