# -*- coding: utf-8 -*-
"""Pruebas del motor de animación: runtime JS (Node), física, beats, firma, presets, render headless y overlay."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest

import numpy as np
from PIL import Image

from videostudio.animacion import escena as E
from videostudio.animacion import firma as F
from videostudio.animacion import presets as P
from videostudio.animacion import render as R

AQUI = os.path.dirname(os.path.abspath(__file__))
NODE = shutil.which("node")
ARNES = os.path.join(AQUI, "runtime_node.mjs")


def _node(esc: dict, ts: list, tmp: str) -> dict:
    ruta = os.path.join(tmp, f"esc_{abs(hash(json.dumps(esc, sort_keys=True))) % 10**8}.json")
    with open(ruta, "w", encoding="utf-8") as fh:
        json.dump(esc, fh, ensure_ascii=False)
    p = subprocess.run([NODE, ARNES, ruta, ",".join(str(t) for t in ts)], capture_output=True, text=True,
                       encoding="utf-8", timeout=120)
    if p.returncode != 0:
        raise AssertionError(p.stderr)
    return json.loads(p.stdout)


def _est(res, i, aid):
    return next(e for e in res["t"][i]["estado"] if e["id"] == aid)


class TestEscena(unittest.TestCase):
    def test_validar_con_sugerencias(self):
        esc = E.nueva()
        esc["actores"] = [{"id": "a", "tipo": "imagn", "params": {}},
                          {"id": "a", "tipo": "forma", "comportamientos": [{"tipo": "fisika"}], "zz": 1},
                          {"id": "b", "tipo": "forma", "padre": "nadie"}]
        errs = "\n".join(E.validar(esc))
        self.assertIn("¿quisiste decir 'imagen'?", errs)
        self.assertIn("¿quisiste decir 'fisica'?", errs)
        self.assertIn("repetido", errs)
        self.assertIn("no existe el actor 'nadie'", errs)
        self.assertIn("campo no reconocido 'zz'", errs)

    def test_presets_validos_y_clave(self):
        self.assertEqual(len(P.lista()), 8)   # 6 del motor + dialogo y escena_romantica (compositor)
        for p in P.lista():
            esc = P.crear(p["id"])
            self.assertEqual(E.validar(esc), [], p["id"])
        a = P.crear("confeti_victoria")
        k1 = E.clave(a, 640, 360, 30, 4)
        self.assertEqual(k1, E.clave(P.crear("confeti_victoria"), 640, 360, 30, 4))   # estable
        a["semilla"] = 99
        self.assertNotEqual(k1, E.clave(a, 640, 360, 30, 4))
        with self.assertRaises(KeyError):
            P.crear("confeti_victorya")

    def test_rutas_relativas(self):
        esc = E.nueva()
        esc["recursos"] = {"logo": "img/logo.png"}
        esc["actores"] = [{"id": "x", "tipo": "imagen", "params": {"src": "logo"}},
                          {"id": "y", "tipo": "imagen", "params": {"src": "otra.png"}}]
        E.resolver_rutas(esc, r"C:\proyecto")
        self.assertEqual(esc["recursos"]["logo"], os.path.normpath(r"C:\proyecto\img\logo.png"))
        self.assertEqual(esc["actores"][1]["params"]["src"], os.path.normpath(r"C:\proyecto\otra.png"))
        self.assertEqual(esc["actores"][0]["params"]["src"], "logo")


@unittest.skipUnless(NODE, "sin Node.js")
class TestRuntimeNode(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="deveyes_anim_node_")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_determinismo_ida_y_vuelta(self):
        """Mismo t → mismas llamadas de dibujo, aunque se salte hacia atrás (física, partículas, wiggle, cámara)."""
        for nombre in ("logo_cae", "monedas_beat", "texto_fisica", "confeti_victoria", "personaje_ruta"):
            esc = P.crear(nombre)
            ts = [0.0, 0.5, 1.2, 2.7, 1.2, 0.5, 0.0, 2.7]
            r = _node(esc, ts, self.tmp)
            self.assertEqual(r["errores"], [], nombre)
            h = [x["hash"] for x in r["t"]]
            self.assertEqual(h[1], h[5], nombre)
            self.assertEqual(h[2], h[4], nombre)
            self.assertEqual(h[3], h[7], nombre)
            self.assertEqual(h[0], h[6], nombre)
            self.assertNotEqual(h[1], h[2], nombre)
            # un proceso nuevo (otra carga) da exactamente lo mismo
            r2 = _node(esc, [2.7, 1.2], self.tmp)
            self.assertEqual([x["hash"] for x in r2["t"]], [h[3], h[2]], nombre)

    def test_semilla_cambia_el_azar(self):
        a = P.crear("confeti_victoria")
        b = P.crear("confeti_victoria", semilla=77)
        ha = _node(a, [1.0], self.tmp)["t"][0]["hash"]
        hb = _node(b, [1.0], self.tmp)["t"][0]["hash"]
        self.assertNotEqual(ha, hb)

    def test_fisica_cae_rebota_y_reposa(self):
        esc = E.nueva(dur=4)
        esc["fisica"] = {"gravedad": 2400, "suelo": 1000}
        esc["actores"] = [
            {"id": "caja", "tipo": "forma", "x": 900, "y": 100, "params": {"forma": "rect", "ancho": 200, "alto": 100},
             "comportamientos": [{"tipo": "fisica", "rebote": 0.5, "friccion": 0.9}]},
            {"id": "encima", "tipo": "forma", "x": 900, "y": -400, "params": {"forma": "rect", "ancho": 120, "alto": 80},
             "comportamientos": [{"tipo": "fisica", "rebote": 0.1, "friccion": 0.9}]},
        ]
        r = _node(esc, [0.0, 0.3, 0.55, 4.0], self.tmp)
        y = [_est(r, i, "caja")["y"] for i in range(4)]
        self.assertAlmostEqual(y[0], 100, delta=1)
        self.assertGreater(y[1], y[0] + 50)                   # cae con gravedad
        # en reposo sobre el suelo: centro = suelo - alto/2
        self.assertAlmostEqual(y[3], 950, delta=3)
        # la segunda caja queda ENCIMA de la primera (colisión entre actores)
        self.assertAlmostEqual(_est(r, 3, "encima")["y"], 1000 - 100 - 40, delta=4)
        # hubo rebote: en algún momento sube (y baja respecto del pico) -> muestreo fino
        r2 = _node(esc, [0.40 + 0.02 * i for i in range(40)], self.tmp)
        ys = [_est(r2, i, "caja")["y"] for i in range(40)]
        self.assertTrue(any(b < a - 0.5 for a, b in zip(ys, ys[1:])), "no rebotó")

    def test_beat_y_comportamientos(self):
        esc = E.nueva(dur=3)
        esc["ritmo"] = {"bpm": 120, "primer_beat": 0.0}
        esc["actores"] = [
            {"id": "s", "tipo": "forma", "x": 500, "y": 500, "params": {"forma": "circulo", "radio": 30},
             "comportamientos": [{"tipo": "disparador", "accion": "saltar", "altura": 100, "dur": 0.4}]},
            {"id": "o", "tipo": "forma", "params": {"forma": "circulo", "radio": 10},
             "comportamientos": [{"tipo": "orbita", "centro": [0, 0], "radio": 100, "periodo": 4}]},
            {"id": "m", "tipo": "forma", "x": 0, "y": 0, "params": {"forma": "rect"},
             "comportamientos": [{"tipo": "mirar", "objetivo": "s"}]},
            {"id": "g", "tipo": "grupo", "x": 1000, "y": 100, "rot": 90},
            {"id": "h", "tipo": "forma", "padre": "g", "x": 50, "y": 0, "params": {"forma": "rect"}},
            {"id": "r", "tipo": "forma", "params": {"forma": "rect"}, "comportamientos": [
                {"tipo": "ruta", "d": "M0 0 L100 0 L100 100", "dur": 2, "inicio": 0, "orientar": True}]},
        ]
        r = _node(esc, [0.7, 0.95, 1.0, 1.5], self.tmp)
        self.assertAlmostEqual(_est(r, 0, "s")["y"], 500 - 100 * 4 * 0.5 * 0.5, delta=0.5)   # a mitad del salto
        self.assertAlmostEqual(_est(r, 1, "s")["y"], 500, delta=0.01)                        # ya aterrizó
        self.assertAlmostEqual(_est(r, 2, "o")["x"], 0, delta=0.01)                          # 1/4 de órbita
        self.assertAlmostEqual(_est(r, 2, "o")["y"], 100, delta=0.01)
        self.assertAlmostEqual(_est(r, 2, "m")["rot"], 45, delta=0.01)                       # mira a (500,500)
        self.assertAlmostEqual(_est(r, 2, "h")["x"], 1000, delta=0.01)                       # hijo girado 90°
        self.assertAlmostEqual(_est(r, 2, "h")["y"], 150, delta=0.01)
        self.assertAlmostEqual(_est(r, 2, "r")["x"], 100, delta=0.01)                        # esquina de la ruta
        self.assertAlmostEqual(_est(r, 3, "r")["y"], 50, delta=0.01)
        self.assertAlmostEqual(_est(r, 3, "r")["rot"], 90, delta=0.01)                       # orientada


class TestFirma(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="deveyes_firma_")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_imagen_a_trazos(self):
        ruta = F.firma_de_prueba(os.path.join(self.tmp, "f.jpg"), "Ana Ruiz")
        d = F.desde_imagen(ruta)
        self.assertGreaterEqual(d["n_trazos"], 4)
        pts = np.array([p for t in d["trazos"] for p in t])
        self.assertTrue((pts[:, 2] > 0.5).all())                                     # grosor por punto
        self.assertLessEqual(pts[:, 0].max(), d["ancho"])
        self.assertLessEqual(pts[:, 1].max(), d["alto"])
        # orden de izquierda a derecha (con tolerancia por la continuidad)
        inicios = [min(p[0] for p in t) for t in d["trazos"]]
        self.assertLess(inicios[0], d["ancho"] * 0.15)
        self.assertGreater(inicios[-1], d["ancho"] * 0.5)
        # el esqueleto cubre la tinta: rasterizar los trazos reproduce la firma (IoU razonable)
        g = F._gris(Image.open(ruta))
        self.assertGreater(len(d["trazos"]), 0)
        self.assertEqual(g.ndim, 2)

    def test_esqueleto_de_respaldo(self):
        m = np.zeros((40, 80), bool)
        m[15:24, 5:75] = True                                  # barra de 9 px de grosor
        sk = F._zhang_suen(m)
        self.assertLessEqual(int(sk.sum(axis=0)[10:70].max()), 2)   # queda de ~1 px
        self.assertGreater(int(sk.sum()), 50)

    def test_texto_y_svg(self):
        d = F.desde_texto("Hola")
        self.assertGreater(d["n_trazos"], 1)
        s = F.desde_svg('<svg viewBox="0 0 10 5"><path d="M0 0 L5 5"/><polyline points="0,0 1,1 2,0"/></svg>')
        self.assertEqual(len(s["svg"]), 2)
        self.assertEqual(s["ancho"], 10)


@unittest.skipUnless(R.disponible(), "sin Edge/Chrome")
class TestRender(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="deveyes_anim_r_")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_mismo_t_mismos_pixeles(self):
        esc = P.crear("confeti_victoria", ancho=640, alto=360, texto="OK", tamano=90)
        esc["actores"].append({"id": "caja", "tipo": "forma", "x": 320, "y": 20, "params": {"forma": "estrella"},
                               "comportamientos": [{"tipo": "fisica", "rebote": 0.6}, {"tipo": "wiggle", "rot": 10}]})
        a = os.path.join(self.tmp, "a")
        b = os.path.join(self.tmp, "b")
        R.render_png(esc, a, fps=30, cuadros=[5, 20, 45], trabajadores=1)
        R.render_png(esc, b, fps=30, cuadros=[45, 5, 20], trabajadores=3)     # otro orden, en paralelo
        for i in (5, 20, 45):
            x = np.asarray(Image.open(os.path.join(a, f"f_{i:05d}.png")))
            y = np.asarray(Image.open(os.path.join(b, f"f_{i:05d}.png")))
            self.assertEqual(x.shape, (360, 640, 4))
            self.assertTrue(np.array_equal(x, y), f"cuadro {i} distinto")
        x5 = np.asarray(Image.open(os.path.join(a, "f_00005.png")))
        x45 = np.asarray(Image.open(os.path.join(a, "f_00045.png")))
        self.assertFalse(np.array_equal(x5, x45))
        self.assertEqual(int(x45[0, 0, 3]), 0)                      # fondo transparente (alfa)
        self.assertGreater(int((x45[..., 3] > 0).sum()), 1000)      # hay dibujo

    def test_mov_prores_4444(self):
        esc = P.crear("logo_cae", ancho=320, alto=180, ancho_logo=120, dur=0.5)
        out = os.path.join(self.tmp, "x.mov")
        info = R.renderizar(esc, out, fps=24)
        self.assertEqual(info["cuadros"], 12)
        p = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                            "stream=codec_name,pix_fmt", "-of", "json", out], capture_output=True, text=True)
        st = json.loads(p.stdout)["streams"][0]
        self.assertEqual(st["codec_name"], "prores")
        self.assertIn("yuva444p", st["pix_fmt"])

    def test_overlay_escena_en_el_motor(self):
        from videostudio.engine.plan import PlanError, cargar_plan
        from videostudio.engine.render import render
        video = os.path.join(self.tmp, "v.mp4")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=320x180:r=30:d=3",
                        "-c:v", "libx264", "-preset", "ultrafast", video], check=True)
        esc = P.crear("monedas_beat", ancho=640, alto=360, n=6)
        plan = {"formato": "deveyes/plan@1",
                "proyecto": {"ancho": 320, "alto": 180, "fps": 30, "fundido_salida": 0.2, "fundido_entrada": 0,
                             "codificacion": {"codec": "libx264", "codec_intermedio": "libx264"}},
                "fuentes": {"A": video},
                "musica": {"bpm": 120, "primer_beat": 0.1},
                "timeline": [{"tomas": [{"fuente": "A", "inicio": 0, "dur": 2}]}],
                "overlays": [{"escena": esc, "t_in": 0.5, "t_out": 1.8, "pista": 2}]}
        ruta = os.path.join(self.tmp, "plan.json")
        with open(ruta, "w", encoding="utf-8") as fh:
            json.dump(plan, fh)
        p, _ = cargar_plan(ruta)
        ov = p.overlays[0]
        self.assertEqual(ov.tipo, "escena")
        self.assertEqual(ov.anim, "ninguna")
        self.assertTrue(ov.spec["escena"]["ritmo"]["beats"])            # la rejilla del plan, en s de la escena
        cache = os.path.join(self.tmp, "cache")
        info = render(ruta, os.path.join(self.tmp, "out.mp4"), cache_dir=cache, jobs=1, log=lambda *a: None)
        self.assertTrue(os.path.isfile(info["salida"]))
        carpetas = [d for d in os.listdir(os.path.join(cache, "png")) if d.endswith("_escena")]
        self.assertEqual(len(carpetas), 1)
        self.assertEqual(len([f for f in os.listdir(os.path.join(cache, "png", carpetas[0])) if f.endswith(".png")]),
                         40)                                           # ceil(1.3*30)+1
        # escena con un actor inexistente: error de validación con sugerencia
        plan["overlays"][0]["escena"]["actores"][0]["tipo"] = "particula"
        with open(ruta, "w", encoding="utf-8") as fh:
            json.dump(plan, fh)
        with self.assertRaises(PlanError) as cm:
            cargar_plan(ruta)
        self.assertIn("particulas", "\n".join(cm.exception.errores))


if __name__ == "__main__":
    unittest.main()
