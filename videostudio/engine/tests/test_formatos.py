# -*- coding: utf-8 -*-
"""Formatos: texto que siempre cabe (bbox real del PNG contra el área segura en 16:9, 9:16, 1:1 y 4:5, también
letra por letra), zonas seguras y posiciones por plataforma, letterbox solo en horizontal, palabra resaltada y
"Crear versión para…" (sin render, ≈5 s).

    python -m unittest videostudio.engine.tests.test_formatos
"""
import glob
import json
import os
import shutil
import subprocess
import tempfile
import unittest

from PIL import Image

from videostudio.engine import formatos as F
from videostudio.engine.plan import cargar_plan
from videostudio.engine.texto import imagen_base

LARGO = "ESTE TEXTO ES DEMASIADO LARGO PARA UNA SOLA LÍNEA: ERES MI POWER-UP FAVORITO DE TODOS LOS NIVELES"
FORMATOS = {"16:9": (1920, 1080), "9:16": (1080, 1920), "1:1": (1080, 1080), "4:5": (1080, 1350)}


class TestFormatos(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="deveyes_formatos_")
        cls.video = os.path.join(cls.tmp, "v.mp4")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=640x260:r=30:d=4",
                        "-c:v", "libx264", "-preset", "ultrafast", cls.video], check=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _plan(self, W, H, overlays, **pr):
        return {"formato": "deveyes/plan@1", "proyecto": {"ancho": W, "alto": H, "fps": 30, **pr},
                "fuentes": {"A": self.video}, "timeline": [{"tomas": [{"fuente": "A", "inicio": 0, "dur": 3}]}],
                "overlays": overlays}

    def _cargar(self, data):
        ruta = os.path.join(self.tmp, "plan.json")
        with open(ruta, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False)
        return cargar_plan(ruta)

    def _caja(self, ov, im, W, umbral):
        a = F.bbox_tinta(im, umbral)
        self.assertIsNotNone(a)
        cx = ov.x if ov.x is not None else W / 2
        x0, y0 = cx - im.width / 2, ov.y - im.height / 2
        return x0 + a[0], y0 + a[1], x0 + a[2], y0 + a[3]

    def _dentro(self, caja, rect, msg, tol=2):
        self.assertGreaterEqual(caja[0], rect[0] - tol, msg)
        self.assertGreaterEqual(caja[1], rect[1] - tol, msg)
        self.assertLessEqual(caja[2], rect[2] + tol, msg)
        self.assertLessEqual(caja[3], rect[3] + tol, msg)

    # ------------------------------------------------------------------ texto que siempre cabe
    def test_texto_largo_nunca_sale(self):
        casos = [dict(estilo="frase", pos="tercio_inferior"), dict(estilo="clave", pos="centro"),
                 dict(estilo="barra", pos="barra_inferior"), dict(estilo="reels", pos="subtitulos"),
                 dict(estilo="subtitulo", pos="abajo"), dict(tamano=300, pos="arriba")]
        for nom, (W, H) in FORMATOS.items():
            segura = F.area_segura(W, H)
            ovs = [{"texto": LARGO, "t_in": 0, "t_out": 2, **c} for c in casos]
            ovs.append({"texto": "SUPERCALIFRAGILISTICOESPIALIDOSO", "tamano": 260, "t_in": 0, "t_out": 2})
            plan, avisos = self._cargar(self._plan(W, H, ovs))
            for ov in plan.overlays:
                im = imagen_base("texto", ov.spec)
                msg = f"{nom} {ov.ref}: {ov.spec['texto']!r} {ov.spec['tamano']} px"
                self._dentro(self._caja(ov, im, W, 128), segura, msg)                 # tinta sólida: área segura
                self._dentro(self._caja(ov, im, W, 0), (0, 0, W, H), msg, tol=0)       # nada fuera del cuadro
                self.assertGreaterEqual(ov.spec["tamano"], 16, msg)
                n_lin = ov.spec["texto"].count("\n") + 1
                self.assertLessEqual(n_lin, 3, msg)

    def test_texto_que_cabe_no_cambia(self):
        plan, _ = self._cargar(self._plan(1920, 1080, [{"texto": "SALTA", "estilo": "barra", "t_in": 0, "t_out": 1,
                                                          "pos": "barra_inferior"}], letterbox={"alto_imagen": 780}))
        ov = plan.overlays[0]
        self.assertEqual(ov.spec["texto"], "SALTA")
        self.assertEqual(ov.spec["tamano"], 130)
        self.assertEqual(ov.y, (150 + 780 + 1080) / 2)

    def test_lineas_balanceadas_sin_viuda(self):
        from PIL import ImageFont
        font = ImageFont.truetype(os.path.join(r"C:\Windows\Fonts", "seguibl.ttf"), 100)
        lin, _ = F.partir_balanceado(font, "ERES MI POWER-UP FAVORITO".split(), 2)
        self.assertEqual(len(lin), 2)
        self.assertTrue(all(len(l.split()) >= 1 for l in lin))
        lin, _ = F.partir_balanceado(font, "UNO DOS TRES CUATRO CINCO".split(), 2)
        self.assertGreater(len(lin[-1].split()), 1)

    def test_demasiado_largo_avisa(self):
        texto = " ".join(["PALABRA"] * 40)
        plan, avisos = self._cargar(self._plan(1080, 1920, [{"texto": texto, "estilo": "clave", "t_in": 0,
                                                              "t_out": 2}]))
        self.assertTrue(any("demasiado largo" in a for a in avisos), avisos)
        im = imagen_base("texto", plan.overlays[0].spec)
        self._dentro(self._caja(plan.overlays[0], im, 1080, 0), (0, 0, 1080, 1920), "cuadro", tol=0)

    def test_letra_por_letra_cabe(self):
        from videostudio.efectos.texto_fx import generar
        for nom, (W, H) in FORMATOS.items():
            plan, _ = self._cargar(self._plan(W, H, [{"texto": LARGO, "estilo": "frase", "t_in": 0, "t_out": 1,
                                                        "anim": "maquina", "pos": "tercio_inferior"}]))
            ov = plan.overlays[0]
            carpeta = os.path.join(self.tmp, f"seq_{W}x{H}")
            generar(ov.spec, ov.anim, 1.0, 10, carpeta)
            ultimo = sorted(glob.glob(os.path.join(carpeta, "f_*.png")))[-1]
            with Image.open(ultimo) as im:
                im = im.convert("RGBA")
                self._dentro(self._caja(ov, im, W, 128), F.area_segura(W, H), f"{nom} máquina")

    # ------------------------------------------------------------------ plataformas y posiciones
    def test_posiciones_verticales_fuera_de_la_interfaz(self):
        for plat in ("vertical", "tiktok", "reels", "shorts"):
            pos = F.posiciones(1080, 1920, 1920, 0, plat)
            x0, y0, x1, y1 = F.area_segura(1080, 1920, plat)
            for k in ("barra_inferior", "tercio_inferior", "abajo", "subtitulos", "arriba", "barra_superior"):
                self.assertTrue(y0 < pos[k] < y1, f"{plat}.{k}")
            for z in F.zonas_px(1080, 1920, plat):
                if z["rect"][0] < 1 and z["rect"][2] > 1000:           # zona a todo lo ancho (abajo o arriba)
                    self.assertFalse(z["rect"][1] <= pos["barra_inferior"] <= z["rect"][3], f"{plat} {z['nombre']}")
        self.assertEqual(F.nombre_plataforma(1080, 1350), "instagram_4x5")
        self.assertEqual(F.nombre_plataforma(1080, 1080), "instagram_1x1")
        self.assertEqual(F.nombre_plataforma(1920, 1080), "youtube")
        self.assertEqual(F.nombre_plataforma(1080, 1920, "tiktok"), "tiktok")

    def test_letterbox_solo_horizontal(self):
        plan, avisos = self._cargar(self._plan(1080, 1920, [], letterbox={"alto_imagen": 780}))
        self.assertEqual(plan.VH, 1920)
        self.assertTrue(any("letterbox" in a for a in avisos))

    def test_resaltar_palabra(self):
        plan, _ = self._cargar(self._plan(1080, 1920, [
            {"texto": "ERES MI POWER-UP", "estilo": "reels", "t_in": 0, "t_out": 1, "resaltar": {"palabra": -1}},
            {"texto": "ERES MI POWER-UP", "estilo": "reels", "t_in": 0, "t_out": 1, "resaltar": {"palabra": 2}}]))
        a, b = (imagen_base("texto", ov.spec) for ov in plan.overlays)
        self.assertEqual(a.size, b.size)                       # misma geometría: la pieza resaltada encaja encima
        amarillo = sum(1 for p in b.getdata() if p[3] > 200 and p[0] > 200 and p[1] > 150 and p[2] < 120)
        self.assertGreater(amarillo, 500)
        self.assertEqual(sum(1 for p in a.getdata() if p[3] > 200 and p[0] > 200 and p[2] < 120), 0)

    # ------------------------------------------------------------------ crear versión para…
    def test_crear_version(self):
        from videostudio.pipeline.formatos import crear_version, dividir_frase
        self.assertEqual(dividir_frase("EL MISMO NIVEL DOS VECES", 3), ["EL MISMO NIVEL", "DOS VECES"])
        d = self._plan(1920, 1080, [
            {"texto": "CONSTRUYE TU PROPIA LEYENDA HOY", "estilo": "frase", "pos": "barra_inferior", "t_in": 0,
             "t_out": 2.5, "anim": "fade"},
            {"texto": "DOS VECES", "estilo": "clave", "pos": "centro", "t_in": 2.5, "t_out": 3, "anim": "slam"},
            {"texto": "¿LISTO PARA", "estilo": "frase", "pos": "barra_inferior", "linea": "x", "t_in": 0, "t_out": 3},
            {"texto": "LA OBRA?", "estilo": "frase", "pos": "barra_inferior", "linea": "x", "t_in": 0.5, "t_out": 3}],
            letterbox={"alto_imagen": 780})
        d["timeline"][0]["tomas"][0]["movimiento"] = "push"
        for fmt, (W, H) in (("9:16", (1080, 1920)), ("1:1", (1080, 1080)), ("4:5", (1080, 1350))):
            n, cambios = crear_version(d, fmt)
            self.assertEqual((n["proyecto"]["ancho"], n["proyecto"]["alto"]), (W, H))
            self.assertNotIn("letterbox", n["proyecto"])
            toma = n["timeline"][0]["tomas"][0]
            self.assertEqual(toma["efectos"][0]["efecto"], "reencuadre")
            self.assertLessEqual(toma["intensidad"], 0.4)
            plan, _ = self._cargar(n)
            for ov in plan.overlays:
                im = imagen_base("texto", ov.spec)
                self._dentro(self._caja(ov, im, W, 128), F.area_segura(W, H), f"{fmt} {ov.spec['texto']!r}")
            if fmt == "9:16":
                textos = [o["texto"] for o in n["overlays"] if "resaltar" not in o or o["resaltar"]["palabra"] == -1]
                self.assertIn("CONSTRUYE TU PROPIA", textos)          # 5 palabras -> 2 pantallas
                self.assertTrue(all(o.get("pos") != "barra_inferior" for o in n["overlays"]))
                self.assertTrue(any(o.get("resaltar", {}).get("palabra", -1) >= 0 for o in n["overlays"]))
                self.assertFalse(any(o.get("linea") for o in n["overlays"]))
        self.assertEqual(d["proyecto"]["ancho"], 1920)                 # el original no cambia


if __name__ == "__main__":
    unittest.main()
