# -*- coding: utf-8 -*-
"""Pruebas de las novedades del motor (30-sep-2026): cuadros sin deriva, keyframes (API, cámara y overlays),
texto avanzado (glow...), transformaciones, orden por pista, normalizar_overlay y render por rango.

    python -m unittest videostudio.engine.tests.test_motor_f2
"""
import json
import math
import os
import shutil
import subprocess
import tempfile
import time
import unittest

from PIL import Image

from videostudio.engine import plan as P
from videostudio.engine.cache import Cache, clave, id_archivo
from videostudio.engine.plan import EASES, PlanError, cargar_plan, cuadro, interpolar, normalizar_overlay
from videostudio.engine.texto import png_overlay
from videostudio.engine.video import cuadros_transicion, filtro_toma, preparar_tomas

VENC = ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "30", "-pix_fmt", "yuv420p"]
FUENTE = os.path.join(P.FONTS_WIN, "seguibl.ttf")


def _probe_dur(ruta):
    p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", ruta],
                       capture_output=True, text=True)
    return float(json.loads(p.stdout)["format"]["duration"])


def _cuadros(ruta):
    p = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries",
                        "stream=nb_read_frames", "-of", "json", ruta], capture_output=True, text=True)
    return int(json.loads(p.stdout)["streams"][0]["nb_read_frames"])


class TestMotorF2(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="deveyes_f2_")
        cls.video = os.path.join(cls.tmp, "v.mp4")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=320x180:r=30:d=12",
                        "-c:v", "libx264", "-preset", "ultrafast", cls.video], check=True)
        cls.logo = os.path.join(cls.tmp, "logo.png")
        Image.new("RGBA", (200, 80), (255, 210, 63, 255)).save(cls.logo)
        cls.cache = Cache(os.path.join(cls.tmp, "cache"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _plan(self, **extra):
        d = {"formato": "deveyes/plan@1",
             "proyecto": {"ancho": 320, "alto": 180, "fps": 30, "fundido_salida": 0.5,
                          "codificacion": {"codec": "libx264", "codec_intermedio": "libx264"}},
             "fuentes": {"A": self.video, "logo": self.logo},
             "timeline": [{"tomas": [{"fuente": "A", "inicio": 0, "dur": 4}]}]}
        d.update(extra)
        return d

    def _cargar(self, data, nombre="plan.json"):
        ruta = os.path.join(self.tmp, nombre)
        with open(ruta, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False)
        return cargar_plan(ruta)

    def _timeline_025(self):
        serie = [["A", 0.5 * i] for i in range(7)]           # 7 x 0.25 s = 1.75 s = 52.5 cuadros
        return [{"id": "g0", "tomas": [{"serie": serie, "dur": 0.25}]},
                {"id": "g1", "transicion": {"tipo": "fade", "dur": 0.3}, "tomas": [{"serie": serie, "dur": 0.25}]},
                {"id": "g2", "tomas": [{"serie": serie, "dur": 0.25}, {"fuente": "A", "inicio": 5, "dur": 1.25}]}]

    # ------------------------------------------------------------------ 1. cuadros
    def test_cuadro(self):
        self.assertEqual(cuadro(8.0, 30), 240)
        self.assertEqual(cuadro(0.25, 30), 8)                 # media: hacia arriba
        self.assertEqual(cuadro(0.1 + 0.2, 30), 9)            # ruido de coma flotante
        self.assertEqual(cuadro(76.05, 30), 2282)
        self.assertEqual(cuadros_transicion(0.3, 30), 9)

    def test_cuadros_sin_deriva(self):
        plan, _ = self._cargar(self._plan(timeline=self._timeline_025()))
        grupos = preparar_tomas(plan, self.cache, VENC)
        tomas = [t for g in grupos for t in g]
        n_tr = cuadros_transicion(0.3, 30)
        self.assertEqual(sum(t.frames for t in tomas) - n_tr, cuadro(plan.total, 30))
        # sin deriva: el cuadro donde termina cada toma es el redondeo del tiempo acumulado
        acum, t_nom = 0, 0.0
        for gi, g in enumerate(grupos):
            for k, tt in enumerate(g):
                t_nom += tt.sh.d
                acum += tt.frames - (n_tr if (gi == 0 and k == len(g) - 1) else 0)
                self.assertEqual(acum, cuadro(t_nom, 30))
        self.assertEqual(sorted({t.frames for t in tomas if abs(t.sh.d - 0.25) < 1e-9 and t is not grupos[0][-1]}),
                         [7, 8])

    # ------------------------------------------------------------------ 2. interpolar / EASES
    def test_interpolar_y_eases(self):
        self.assertEqual(set(EASES), {"lineal", "entrada", "salida", "suave", "mantener"})
        self.assertAlmostEqual(EASES["entrada"](0.5), 0.25)
        self.assertAlmostEqual(EASES["salida"](0.5), 0.75)
        self.assertAlmostEqual(EASES["suave"](0.25), 0.15625)
        kf = [{"t": 1, "x": 0, "ease": "lineal"}, {"t": 3, "x": 10, "ease": "mantener"}, {"t": 4, "x": 20},
              {"t": 2, "y": 5}]
        self.assertEqual(interpolar(kf, "x", 0, 99), 0)       # antes del primero
        self.assertAlmostEqual(interpolar(kf, "x", 2, 99), 5)
        self.assertEqual(interpolar(kf, "x", 3.5, 99), 10)    # mantener
        self.assertEqual(interpolar(kf, "x", 9, 99), 20)      # después del último
        self.assertEqual(interpolar(kf, "y", 0, 99), 5)
        self.assertEqual(interpolar(kf, "z", 1, 7.5), 7.5)    # nadie la define
        kf2 = [{"t": 0, "v": 0}, {"t": 1, "v": 1}]             # ease por defecto: suave
        self.assertAlmostEqual(interpolar(kf2, "v", 0.25, 0), 0.15625)

    # ------------------------------------------------------------------ 5. keyframes de cámara
    def test_keyframes_toma(self):
        d = self._plan()
        d["timeline"][0]["tomas"][0].update(dur=1, zoom=[1.0, 1.1], keyframes=[
            {"t": 0, "zoom": 1.0, "ease": "lineal"}, {"t": 0.5, "zoom": 1.5, "pan_x": -1}, {"t": 1, "zoom": 1.2}])
        plan, _ = self._cargar(d)
        sh = plan.grupos[0].tomas[0]
        self.assertEqual(len(sh.kf), 3)
        fc = filtro_toma(sh, 1.0, 320, 180, 30)
        self.assertIn("if(lt(on,15),1+(0.5)*((on-0)/15)", fc)          # tramo lineal 0 -> 15 cuadros
        self.assertIn("(3-2*(", fc)                                     # ease suave del segundo tramo
        self.assertIn("(iw-iw/zoom)/2*(1+(if(lt(on,15),-1", fc)         # pan_x con un solo keyframe: constante
        # sin keyframes: filtro de siempre (sin 'if(lt(on')
        d2 = self._plan()
        plan2, _ = self._cargar(d2)
        self.assertIsNone(plan2.grupos[0].tomas[0].kf)
        self.assertNotIn("if(lt(on", filtro_toma(plan2.grupos[0].tomas[0], 1.0, 320, 180, 30))
        # ffmpeg acepta el filtro (1 s de toma renderizada)
        out = os.path.join(self.tmp, "kf_toma.mp4")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "0", "-t", "1.5", "-i", self.video, "-filter_complex", fc,
                        "-map", "[p0]", "-an", *VENC, out], check=True)
        self.assertEqual(_cuadros(out), 30)

    # ------------------------------------------------------------------ normalizar_overlay / pista
    def test_normalizar_overlay(self):
        d = self._plan(estilos={"x": {"tamano": 40, "resplandor": {"color": "#00FFFF"}}})
        ov = normalizar_overlay(d, {"texto": "HOLA", "estilo": "x", "t_in": 0, "t_out": 1, "pos": "centro"}, 0,
                                os.path.join(self.tmp, "plan.json"))
        self.assertEqual(ov.spec["resplandor"], {"color": (0, 255, 255), "radio": 40 / 6, "opacidad": 0.8})
        self.assertEqual(ov.y, 90)
        with self.assertRaises(PlanError) as cm:
            normalizar_overlay(d, {"texto": "HOLA", "estilo": "barrra", "t_in": 0}, 3)
        self.assertIn("plan.overlays[3].estilo", str(cm.exception))
        # sin campos nuevos: spec idéntico al de siempre (sin claves extra)
        ov2 = normalizar_overlay(d, {"texto": "HOLA", "t_in": 0, "t_out": 1})
        self.assertEqual(set(ov2.spec), {"texto", "fuente", "tamano", "color", "borde", "borde_color", "sombra",
                                         "sombra_alfa"})

    def test_orden_por_pista(self):
        ovs = [{"texto": "A", "t_in": 0, "t_out": 1, "pista": 2}, {"texto": "B", "t_in": 0, "t_out": 1},
               {"texto": "C", "t_in": 0, "t_out": 1, "pista": 3}, {"texto": "D", "t_in": 0, "t_out": 1, "pista": 1},
               {"texto": "E", "t_in": 0, "t_out": 1, "pista": 2}]
        d = self._plan(overlays=ovs)
        d["proyecto"]["marca_agua"] = {"imagen": "logo", "ancho": 50}
        plan, _ = self._cargar(d)
        self.assertEqual([o.spec.get("texto", "wm") for o in plan.overlays], ["B", "D", "A", "E", "C", "wm"])
        d["overlays"] = [dict(o) for o in ovs]
        for o in d["overlays"]:
            o.pop("pista", None)
        plan, _ = self._cargar(d)
        self.assertEqual([o.spec.get("texto", "wm") for o in plan.overlays], ["A", "B", "C", "D", "E", "wm"])

    # ------------------------------------------------------------------ 3. texto avanzado
    def test_texto_glow_y_avanzado(self):
        d = self._plan(estilos={"g": {"tamano": 60, "resplandor": {"color": "#FF00FF", "radio": 12}, "caja": {},
                                      "degradado": {"desde": "#FFFFFF", "hasta": "#FF0000"}, "espaciado": 6,
                                      "alineacion": "izquierda", "interlineado": 1.2}},
                       overlays=[{"texto": "GLOW\nDOS", "estilo": "g", "t_in": 0, "t_out": 1},
                                 {"texto": "SIMPLE", "tamano": 60, "t_in": 0, "t_out": 1}])
        plan, _ = self._cargar(d)
        ruta, _ = png_overlay(plan.overlays[0], self.cache, 30)
        im = Image.open(ruta)
        self.assertEqual(im.mode, "RGBA")
        self.assertGreater(im.height, 2 * 60)                            # dos líneas
        px = im.getpixel((25, im.height // 2))                            # fuera de la tinta: caja / halo
        self.assertGreater(px[3], 0)
        # un texto sin campos nuevos conserva la clave de siempre
        ov = plan.overlays[1]
        ruta2, _ = png_overlay(ov, self.cache, 30)
        esperado = clave("png", "texto", ov.spec, [id_archivo(ov.spec["fuente"])])
        self.assertEqual(os.path.basename(ruta2), esperado + ".png")

    # ------------------------------------------------------------------ 4. transformaciones
    def test_transformacion_estatica(self):
        d = self._plan(overlays=[{"imagen": "logo", "t_in": 0, "t_out": 1},
                                 {"imagen": "logo", "t_in": 0, "t_out": 1, "escala": 0.5, "rotacion": 90,
                                  "opacidad": 0.5}])
        plan, _ = self._cargar(d)
        self.assertNotIn("tf", plan.overlays[0].spec)
        self.assertEqual(plan.overlays[1].spec["tf"], {"escala": 0.5, "opacidad": 0.5, "rotacion": 90.0})
        r0, _ = png_overlay(plan.overlays[0], self.cache)
        r1, _ = png_overlay(plan.overlays[1], self.cache)
        self.assertEqual(Image.open(r0).size, (200, 80))
        im = Image.open(r1)
        self.assertEqual(im.size, (40, 100))                               # 100x40 rotado 90°
        self.assertEqual(im.getpixel((20, 50))[3], 128)
        self.assertEqual(plan.overlays[1].anim, "fade")                   # la anim sigue en final.py

    def test_keyframes_overlay_secuencia(self):
        kfs = [{"t": 0, "dx": -100, "escala": 0.5, "ease": "salida"}, {"t": 1, "dx": 100, "escala": 1.2, "rotacion": 20},
               {"t": 2, "opacidad": 0.3}]
        d = self._plan(overlays=[{"imagen": "logo", "t_in": 1, "t_out": 3.5, "anim": "slam", "keyframes": kfs,
                                  "alinear": "derecha", "linea": "l"}])
        plan, _ = self._cargar(d)
        ov = plan.overlays[0]
        self.assertEqual((ov.anim, ov.linea, ov.alinear), ("ninguna", None, "centro"))
        k = ov.spec["kf"]
        self.assertEqual((k["anim"], k["dur"], k["fps"], k["lienzo"]), ("slam", 2.5, 30, [320, 180]))
        x0, y0, x1, y1 = k["recuadro"]
        self.assertTrue(0 <= x0 < x1 <= 320 and 0 <= y0 < y1 <= 180)
        patron, hit = png_overlay(ov, self.cache, 30)
        self.assertFalse(hit)
        carpeta = os.path.dirname(patron)
        n = len([f for f in os.listdir(carpeta) if f.startswith("f_")])
        self.assertEqual(n, 75)                                           # 2.5 s x 30
        self.assertEqual(Image.open(os.path.join(carpeta, "f_00000.png")).size, (x1 - x0, y1 - y0))
        self.assertEqual(Image.open(os.path.join(carpeta, "f_00000.png")).getextrema()[3], (0, 0))  # fade in 0.06
        # opacidad: un solo keyframe (0.3) -> vale 0.3 en toda la secuencia
        self.assertEqual(Image.open(os.path.join(carpeta, "f_00030.png")).getextrema()[3][1], 77)
        self.assertEqual((ov.x, ov.y), ((x0 + x1) / 2, (y0 + y1) / 2))
        _, hit = png_overlay(ov, self.cache, 30)
        self.assertTrue(hit)

    def test_tiempo_keyframes_1080p(self):
        """Mide la secuencia de 3 s a 1920x1080 (texto que cruza la pantalla con escala y rotación)."""
        kfs = [{"t": 0, "dx": -700, "escala": 0.6, "rotacion": -10}, {"t": 3, "dx": 700, "escala": 1.4, "rotacion": 10}]
        d = self._plan(overlays=[{"texto": "OBRA MAESTRA", "estilo": "cumbre", "t_in": 0, "t_out": 3,
                                  "keyframes": kfs, "anim": "fade"}])
        d["proyecto"].update(ancho=1920, alto=1080)
        plan, _ = self._cargar(d)
        t = time.perf_counter()
        patron, _ = png_overlay(plan.overlays[0], Cache(os.path.join(self.tmp, "cache_1080")), 30)
        dt = time.perf_counter() - t
        print(f"\n   secuencia de keyframes 3 s @1920x1080 (90 cuadros): {dt:.2f} s")
        self.assertEqual(len([f for f in os.listdir(os.path.dirname(patron)) if f.startswith("f_")]), 90)

    # ------------------------------------------------------------------ 6. render por rango
    def test_render_rango(self):
        from videostudio.engine.render import render
        d = self._plan(timeline=self._timeline_025(),
                       overlays=[{"texto": "HOLA", "tamano": 40, "t_in": 1.0, "t_out": 3.0, "anim": "slam"},
                                 {"imagen": "logo", "ancho": 80, "t_in": 3.5, "t_out": 5.0,
                                  "keyframes": [{"t": 0, "dy": 40}, {"t": 1, "dy": -40}]}])
        ruta = os.path.join(self.tmp, "plan_rango.json")
        with open(ruta, "w", encoding="utf-8") as fh:
            json.dump(d, fh)
        cache = os.path.join(self.tmp, "cache_rango")
        full = render(ruta, os.path.join(self.tmp, "full.mp4"), cache_dir=cache, jobs=2, log=lambda *a: None,
                      preview=True)
        total = full["duracion"]
        self.assertEqual(_cuadros(full["salida"]), cuadro(total, 30))
        a, b = 1.5, 4.0
        info = render(ruta, os.path.join(self.tmp, "rango.mp4"), cache_dir=cache, jobs=2, log=lambda *a: None,
                      preview=True, rango=(a, b))
        self.assertEqual(info["rango"], [a, b])
        self.assertEqual(info["tomas_renderizadas"], 0)                   # todo desde la caché del render completo
        self.assertGreater(info["tomas_cache"], 0)
        self.assertAlmostEqual(_probe_dur(info["salida"]), b - a, delta=0.08)
        self.assertEqual(_cuadros(info["salida"]), cuadro(b - a, 30))
        # mismo cuadro que el render completo en el medio del rango (base desplazada correctamente)
        def cuadro_gris(ruta, t):
            p = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t}", "-i", ruta, "-frames:v", "1", "-vf",
                                "scale=32:18,format=gray", "-f", "rawvideo", "-"], capture_output=True)
            return list(p.stdout)
        x = cuadro_gris(full["salida"], 2.5)
        y = cuadro_gris(info["salida"], 2.5 - a)
        self.assertLess(sum(abs(i - j) for i, j in zip(x, y)) / len(x), 6)


if __name__ == "__main__":
    unittest.main()
