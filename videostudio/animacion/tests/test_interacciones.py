# -*- coding: utf-8 -*-
"""Interacciones entre actores, personajes 3D en escenas, fondos creados como código, escenas independientes de la
resolución y la mano del pizarrón. Sin llamadas reales a Claude ni a proveedores de pago.

    python -m unittest videostudio.animacion.tests.test_interacciones
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import types
import unittest
from unittest import mock

from videostudio.animacion import compositor as C
from videostudio.animacion import escena as E
from videostudio.animacion import interacciones as I

AQUI = os.path.dirname(os.path.abspath(__file__))
NODE = shutil.which("node")
ARNES = os.path.join(AQUI, "runtime_node.mjs")
RIG_M = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(AQUI))), "assets", "rigs", "m-d40699", "rig.json")


def _node(esc, ts, tmp):
    ruta = os.path.join(tmp, "e.json")
    with open(ruta, "w", encoding="utf-8") as fh:
        json.dump(esc, fh)
    import subprocess
    p = subprocess.run([NODE, ARNES, ruta, ",".join(map(str, ts))], capture_output=True, text=True, timeout=120)
    if p.returncode:
        raise AssertionError(p.stderr)
    d = json.loads(p.stdout)
    return d, {f["t"]: {e["id"]: e for e in f["estado"]} for f in d["t"]}


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="deveyes_int_")
        cls.env = mock.patch.dict(os.environ, {"DEVEYES_FONDOS_DIR": os.path.join(cls.tmp, "fondos")})
        cls.env.start()

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()
        shutil.rmtree(cls.tmp, ignore_errors=True)


class TestLenguajeAlto(unittest.TestCase):
    def test_interpretar(self):
        r = I.interpretar("M le pasa la moneda a N y N celebra a los 6.5. Cuando M toca a N, N salta; "
                          "Leo y Nico chocan las manos en 2 s. N mira a M. Z persigue a M")
        self.assertEqual(r[0], {"tipo": "pasar_objeto", "de": "M", "a": "N", "objeto": "moneda", "t": 6.5,
                                "luego": [{"quien": "N", "hace": "celebrar"}]})
        self.assertEqual(r[1]["cuando"], {"colision": ["M", "N"]})
        self.assertEqual(r[1]["entonces"], [{"quien": "N", "hace": "saltar"}])
        self.assertEqual((r[2]["tipo"], r[2]["entre"], r[2]["t"]), ("chocar_manos", ["Leo", "Nico"], 2.0))
        self.assertEqual(r[3], {"mira": "N", "a": "M"})
        self.assertEqual(r[4]["tipo"], "persecucion")
        n = I.normalizar([{"tipo": "chocar", "de": "M", "a": "N"}, "M abraza a N"])
        self.assertEqual([x["tipo"] for x in n], ["chocar_manos", "abrazo"])
        self.assertEqual(n[0]["entre"], ["M", "N"])
        self.assertEqual([x["id"] for x in n], ["i1", "i2"])


class TestCompositorInteracciones(Base):
    def _g(self, ints, **kw):
        g = {"dur": 10, "fondo": "dia", "musica": "ninguna", "blips": False,
             "personajes": [{"id": "M", "lado": 0.25}, {"id": "N", "lado": 0.75}], "interacciones": ints}
        g.update(kw)
        return g

    def test_prediseñadas_validas_y_con_marcas(self):
        for tp in I.PREDISENADAS:
            r = C.componer(self._g([{"tipo": tp, "entre": ["M", "N"], "t": 1.5}]), carpeta=os.path.join(self.tmp, tp))
            esc = r["escena"]
            self.assertEqual(E.validar(esc), [], tp)
            self.assertEqual(len(esc["interacciones"]), 1, tp)
            self.assertEqual(esc["interacciones"][0]["entre"], ["M", "N"], tp)
            self.assertFalse(r["informe"]["avisos"], (tp, r["informe"]["avisos"]))

    def test_chocar_manos_acerca_y_suena(self):
        r = C.componer(self._g([{"tipo": "chocar_manos", "entre": ["M", "N"], "t": 2}]), carpeta=os.path.join(self.tmp, "c"))
        acts = {a["id"]: a for a in r["escena"]["actores"]}
        xm, xn = acts["M"]["keyframes"][-1]["x"], acts["N"]["keyframes"][-1]["x"]
        self.assertLess(abs(xn - xm), 1920 * 0.5)                      # caminaron uno hacia el otro
        self.assertTrue(any("sfx_palmada" in s["archivo"] for s in r["sonidos"]))
        self.assertTrue(any(a["tipo"] == "particulas" and a["id"].startswith("fx_int") for a in r["escena"]["actores"]))
        # siluetas sin brazos: saltan hacia la mano de la pareja
        self.assertTrue(any(c["tipo"] == "disparador" for c in acts["N"]["comportamientos"]))

    def test_pasar_objeto_parenting_y_arco(self):
        r = C.componer(self._g(["M le lanza la moneda a N"], ), carpeta=os.path.join(self.tmp, "p"))
        obj = next(a for a in r["escena"]["actores"] if a["id"].startswith("obj_"))
        tipos = [c["tipo"] for c in obj["comportamientos"]]
        self.assertEqual(tipos[:3], ["pegar", "arco", "pegar"])
        self.assertEqual(obj["comportamientos"][0]["objetivo"], "M")
        self.assertEqual(obj["comportamientos"][2]["objetivo"], "N")
        self.assertTrue(any("sfx_moneda" in s["archivo"] for s in r["sonidos"]))

    def test_reglas_colision_fin_y_globo(self):
        ints = [{"cuando": {"colision": ["M", "N"]}, "entonces": [{"sonido": "ding"}, {"camara": "temblor"}]},
                {"cuando": {"globo": "listo"}, "entonces": {"quien": "N", "hace": "saltar"}},
                {"cuando": {"fin": "M:caminar"}, "entonces": {"particulas": "chispas", "en": "M"}},
                {"cuando": {"colision": ["M", "nadie"]}, "entonces": {"sonido": "ding"}}]
        g = self._g(ints, acciones=[{"t": 1, "quien": "M", "hace": "caminar", "hacia": 0.7, "dur": 2}],
                    dialogos=[{"quien": "N", "texto": "¿Listo?", "t": 4}])
        r = C.componer(g, carpeta=os.path.join(self.tmp, "r"))
        ding = [s for s in r["sonidos"] if "sfx_ding" in s["archivo"]]
        self.assertEqual(len(ding), 1)
        self.assertTrue(1.0 < ding[0]["t"] < 3.0, ding)               # chocan mientras M camina
        cam = r["escena"]["camara"]["comportamientos"]
        self.assertTrue(any(c["tipo"] == "shake" and abs(c["en"][0] - ding[0]["t"]) < 1e-6 for c in cam))
        segs = [s for s in r["informe"]["acciones"] if s["quien"] == "N" and s["hace"] == "saltar"]
        self.assertTrue(segs and segs[0]["desde"] > 4.0)
        self.assertTrue(any(a["id"].startswith("fx_int") for a in r["escena"]["actores"]))
        self.assertTrue(any("nadie" in a for a in r["informe"]["avisos"]))
        self.assertEqual(len(r["escena"]["interacciones"]), 3)

    def test_miradas_seguimiento_y_pegar(self):
        ints = [{"mira": "N", "a": "M"}, {"sigue": "M", "a": "N", "desde": 2}, {"huye": "N", "de": "M"},
                {"pegar": "moneda", "a": "M", "hueso": "mano_d", "desde": 1}]
        r = C.componer(self._g(ints), carpeta=os.path.join(self.tmp, "m"))
        acts = {a["id"]: a for a in r["escena"]["actores"]}
        cn = {c["tipo"] for c in acts["N"]["comportamientos"]}
        self.assertTrue({"encarar", "huir"} <= cn)
        self.assertIn("perseguir", {c["tipo"] for c in acts["M"]["comportamientos"]})
        obj = next(a for a in r["escena"]["actores"] if a["id"].startswith("obj_"))
        self.assertEqual(obj["comportamientos"][0], {"tipo": "pegar", "objetivo": "M", "punto": "mano_d", "desde": 1.0})
        self.assertEqual(E.validar(r["escena"]), [])

    @unittest.skipUnless(os.path.isfile(RIG_M), "sin el rig de M")
    def test_rig_con_ik_y_3d(self):
        g = {"dur": 9, "fondo": "dia", "musica": "ninguna", "blips": False,
             "personajes": [{"id": "M", "rig": RIG_M, "lado": 0.3}, {"id": "Z", "modelo": "zorro", "lado": 0.72}],
             "acciones": [{"t": 7, "quien": "Z", "hace": "celebrar", "dur": 1.2}],
             "interacciones": [{"tipo": "chocar_manos", "entre": ["M", "Z"], "t": 1},
                               {"tipo": "pasar_objeto", "de": "M", "a": "Z", "t": 4.5}]}
        r = C.componer(g, carpeta=os.path.join(self.tmp, "3d"))
        acts = {a["id"]: a for a in r["escena"]["actores"]}
        self.assertEqual(acts["Z"]["tipo"], "modelo3d")
        self.assertIn("mano", acts["Z"]["params"]["puntos"])
        self.assertTrue(any(c.get("clip") == "Walk" for c in acts["Z"]["params"]["clips"]))   # acciones → clips 3D
        self.assertTrue(any(c["tipo"] == "disparador" for c in acts["Z"]["comportamientos"]))  # celebrar sin clip
        iks = acts["M"]["params"]["ik"]
        self.assertEqual(len(iks), 2)
        self.assertEqual(iks[0]["objetivo"], {"actor": "Z", "punto": "mano"})   # la mano va al hocico del zorro
        self.assertTrue(all(k["hueso"].startswith("mano_") and k["espacio"] == "escena" for k in iks))
        if not NODE:
            return
        ik0 = iks[0]
        t_ik = round((ik0["desde"] + ik0["hasta"]) / 2, 3)
        d, est = _node(r["escena"], [0.5, t_ik, t_ik, 8.5], self.tmp)
        self.assertEqual(d["errores"], [])
        self.assertEqual(d["t"][1]["hash"], d["t"][2]["hash"])        # determinista
        obj = next(k for k in est[t_ik] if k.startswith("obj_"))
        # durante el choque la mano (y la moneda pegada a ella) sube hacia el zorro
        self.assertLess(est[t_ik][obj]["y"], est[0.5][obj]["y"] - 40)


@unittest.skipUnless(NODE, "sin node")
class TestRuntimeInteracciones(Base):
    def test_reaccion_por_colision_pegar_y_encarar(self):
        esc = {"formato": "deveyes/escena@1", "ancho": 1000, "alto": 500, "duracion": 4, "actores": [
            {"id": "A", "tipo": "forma", "x": 100, "y": 300, "params": {"forma": "rect", "ancho": 100, "alto": 200},
             "keyframes": [{"t": 0, "x": 100, "ease": "lineal"}, {"t": 2, "x": 700}],
             "comportamientos": [{"tipo": "encarar", "objetivo": "B", "frente": -1}]},
            {"id": "B", "tipo": "forma", "x": 720, "y": 300, "params": {"forma": "rect", "ancho": 100, "alto": 200},
             "comportamientos": [{"tipo": "disparador", "accion": "saltar", "altura": 100, "dur": 0.5,
                                  "cuando": {"tipo": "colision", "a": "A", "b": "B"}}]},
            {"id": "c", "tipo": "forma", "params": {"forma": "circulo", "radio": 10},
             "comportamientos": [{"tipo": "pegar", "objetivo": "A", "punto": "cabeza"}]}]}
        self.assertEqual(E.validar(esc), [])
        d, est = _node(esc, [0.5, 1.5, 1.95, 1.95, 3.5], self.tmp)
        self.assertEqual(d["errores"], [])
        self.assertEqual(est[0.5]["B"]["y"], 300)
        self.assertEqual(est[1.5]["B"]["y"], 300)
        self.assertLess(est[1.95]["B"]["y"], 300)                     # saltó al chocar (cajas encogidas: t≈1.82)
        self.assertEqual(est[3.5]["B"]["y"], 300)
        self.assertAlmostEqual(est[0.5]["c"]["x"], est[0.5]["A"]["x"], delta=1)   # pegada a la cabeza de A
        self.assertLess(est[0.5]["c"]["y"], est[0.5]["A"]["y"])
        self.assertEqual(d["t"][2]["hash"], d["t"][3]["hash"])


class TestFondos(Base):
    SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1920 1080"><rect width="1920" height="1080" fill="#88c"/></svg>'

    def _llamar(self, prompt):
        return {"json": {"nombre": "Cielo de prueba", "suelo": 0.8, "paleta": ["#88c"],
                         "capas": [{"svg": self.SVG, "profundidad": 0}]}, "uso": {"salida": 10}, "modelo": "falso"}

    def test_crear_reusar_variante_y_usar_en_escena(self):
        from videostudio.animacion import fondos as F
        with mock.patch("videostudio.animacion.fondos.ia.vista_previa", return_value={"errores": []}):
            r = F.crear("cielo azul liso", tipo="svg", llamar=self._llamar)
            self.assertFalse(r["reusado"])
            self.assertTrue(F.crear("cielo azul liso", tipo="svg", llamar=lambda p: self.fail("no debe llamar"))["reusado"])
            v = F.variante(r["id"], "hazlo de noche", llamar=self._llamar)
        self.assertEqual(v["padre"], r["id"])
        self.assertEqual({x["id"] for x in F.listar()}, {r["id"], v["id"]})
        out = C.componer({"fondo": f"fondo:{r['id']}", "musica": "ninguna", "personajes": ["M"]}, carpeta=os.path.join(self.tmp, "f"))
        fondo = out["escena"]["actores"][0]
        self.assertEqual(fondo["tipo"], "fondo_codigo")
        self.assertIn("biblioteca de fondos", out["informe"]["usados"]["fondo"])

    def test_validacion_de_seguridad(self):
        from videostudio.animacion.fondos import FondoError, validar
        malos = [{"tipo": "pixel", "codigo": "function pintar(c,t,i){ fetch('x') }"},
                 {"tipo": "pixel", "codigo": "function pintar(c,t,i){ Math.random() }"},
                 {"tipo": "svg", "capas": [{"svg": '<svg xmlns="http://www.w3.org/2000/svg"><script>x</script></svg>'}]},
                 {"tipo": "shader", "codigo": "#version 300 es\nvec4 fondo(vec2 uv, float t){return vec4(1.0);}"},
                 {"tipo": "3d", "codigo": "function construir(T, e, i){ new T.TextureLoader() }"}]
        for f in malos:
            with self.assertRaises(FondoError):
                validar(f)
        self.assertEqual(validar({"tipo": "shader", "codigo": "vec4 fondo(vec2 uv, float t){return vec4(uv,0.5,1.0);}"})["tipo"], "shader")

    def test_fondo_imagen_sin_clave_no_gasta_y_gancho_generativo(self):
        from videostudio.animacion.fondos import imagen as FI
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": ""}), mock.patch.object(FI, "leer_clave", return_value=None):
            r = FI.generar("playa", confirmar=True)
        self.assertFalse(r["ok"])
        self.assertIn("clave", r["motivo"])
        self.assertGreater(r["estimacion"]["usd_estimado"], 0)
        # gancho: si existe la capa de proveedores del agente generativo, se usa ella (aquí, una falsa)
        from PIL import Image
        import io
        b = io.BytesIO()
        Image.new("RGB", (64, 36), (10, 20, 30)).save(b, "PNG")
        falso = types.ModuleType("videostudio.generativo.proveedores")
        falso.generar_imagen = lambda prompt, ancho, alto, **k: {"ok": True, "png": b.getvalue(), "usd": 0.01,
                                                                 "proveedor": "falso", "modelo": "x"}
        paquete = types.ModuleType("videostudio.generativo")
        paquete.proveedores = falso
        with mock.patch.dict(sys.modules, {"videostudio.generativo": paquete, "videostudio.generativo.proveedores": falso}):
            r = FI.generar("playa de noche", confirmar=True)
        self.assertTrue(r["ok"])
        from videostudio.animacion import fondos as F
        self.assertEqual(F.cargar(r["id"])["proveedor"], "falso")
        act = F.actor(r["id"], 1080, 1920)
        self.assertEqual(act["tipo"], "imagen")


class TestResolucionYPizarron(Base):
    def test_reescalar_a_vertical_y_globos_en_area_segura(self):
        r = C.componer({"musica": "ninguna", "personajes": [{"id": "M", "lado": "izq"}, {"id": "N", "lado": "der"}],
                        "dialogos": [["M", "Hola"]]}, ancho=1920, alto=1080, carpeta=os.path.join(self.tmp, "rs"))
        esc = r["escena"]
        gl = next(a for a in esc["actores"] if a["tipo"] == "globo")
        self.assertEqual(len(gl["params"]["area_segura"]), 4)
        v = E.reescalar(esc, 1080, 1920)
        self.assertEqual((v["ancho"], v["alto"]), (1080, 1920))
        m0 = next(a for a in esc["actores"] if a["id"] == "M")
        m1 = next(a for a in v["actores"] if a["id"] == "M")
        self.assertAlmostEqual(m1["x"] / 1080, m0["x"] / 1920, places=3)
        self.assertAlmostEqual(m1["y"] / 1920, m0["y"] / 1080, places=3)
        self.assertAlmostEqual(m1["params"]["alto"], m0["params"]["alto"] * 1080 / 1920, places=1)
        g1 = next(a for a in v["actores"] if a["tipo"] == "globo")
        x0, y0, x1, y1 = g1["params"]["area_segura"]
        self.assertTrue(0 < x0 < x1 <= 1080 and 0 < y0 < y1 <= 1920)
        self.assertLessEqual(g1["params"]["ancho_max"], x1 - x0)
        fondo = next(a for a in v["actores"] if a["id"] == "fondo")
        self.assertEqual((fondo["x"], fondo["y"]), (540, 960))
        # el motor la reescala sola si la escena es de otro formato
        err = []
        spec = E.spec_overlay({"escena": esc}, self.tmp, 1080, 1920, 30, 5, "o", err)
        self.assertEqual(spec["escena"]["ancho"], 1080)

    def test_tam_que_cabe(self):
        self.assertEqual(C._tam_que_cabe("hola", 44, 700, 300), 44)
        self.assertLess(C._tam_que_cabe("palabra " * 60, 44, 400, 200), 44)

    def test_pizarron_con_mano(self):
        from PIL import Image, ImageDraw
        from videostudio.animacion import aparicion as AP
        ruta = os.path.join(self.tmp, "logo.png")
        im = Image.new("RGBA", (200, 150), (0, 0, 0, 0))
        ImageDraw.Draw(im).ellipse((20, 20, 180, 130), outline=(0, 0, 0, 255), width=6)
        im.save(ruta)
        acts, _, _ = AP.actores(ruta, None, "como en pizarrón, con una mano que dibuja", x=500, y=300, ancho_img=400,
                                carpeta=os.path.join(self.tmp, "ap"))
        firma = next(a for a in acts if a["tipo"] == "firma")
        self.assertTrue(firma["params"]["mano"])
        acts, _, _ = AP.actores(ruta, "pizarron", None, x=500, y=300, ancho_img=400, carpeta=os.path.join(self.tmp, "ap"))
        self.assertNotIn("mano", next(a for a in acts if a["tipo"] == "firma")["params"])
        if NODE:
            esc = {"formato": "deveyes/escena@1", "ancho": 1000, "alto": 600, "actores": [
                {**next(a for a in acts if a["tipo"] == "firma"), "params": {**firma["params"]}}]}
            d, _ = _node(esc, [0.5, 1.0, 1.0], self.tmp)
            self.assertEqual(d["errores"], [])
            self.assertEqual(d["t"][1]["hash"], d["t"][2]["hash"])


if __name__ == "__main__":
    unittest.main()
