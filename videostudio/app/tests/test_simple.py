# -*- coding: utf-8 -*-
"""Pruebas del modo Simple del editor (static/editor_simple.js y los endpoints /simple/ de server.py).

    python -m unittest videostudio.app.tests.test_simple

Medios sintéticos (ffmpeg lavfi) en una carpeta temporal; no toca los proyectos reales ni llama a la IA.
"""
import os
import re
import shutil
import subprocess
import tempfile
import unittest

from videostudio.editor import modelo as M
from videostudio.editor.operaciones import OPS, aplicar

ESTATICOS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static")


def _leer(nombre: str) -> str:
    with open(os.path.join(ESTATICOS, nombre), encoding="utf-8") as fh:
        return fh.read()


def _ffmpeg(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


class InicioSimple(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        from videostudio.app import editor_api, server
        from videostudio.pipeline.proyecto import Proyecto
        cls.tmp = tempfile.mkdtemp(prefix="deveyes_simple_")
        cls.mods = [(m, m.PROYECTOS_DEFECTO) for m in (server, editor_api)]
        for m, _ in cls.mods:
            m.PROYECTOS_DEFECTO = cls.tmp
        cls.Proyecto, cls.c = Proyecto, TestClient(server.app)
        r = lambda n: os.path.join(cls.tmp, n)
        _ffmpeg("-f", "lavfi", "-i", "testsrc2=s=320x180:d=2:r=30", "-f", "lavfi", "-i", "sine=d=2", "-shortest", r("ancho.mp4"))
        _ffmpeg("-f", "lavfi", "-i", "testsrc2=s=180x320:d=2:r=30", r("alto.mp4"))
        _ffmpeg("-f", "lavfi", "-i", "color=red:s=200x100", "-frames:v", "1", r("foto.png"))
        with open(r("roto.mp4"), "wb") as fh:
            fh.write(b"nada")

    @classmethod
    def tearDownClass(cls):
        for m, v in cls.mods:
            m.PROYECTOS_DEFECTO = v
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _proy(self, nombre, *archivos):
        p = self.Proyecto.crear(nombre, os.path.join(self.tmp, nombre))
        rutas = [os.path.join(self.tmp, a) for a in archivos]
        for x in rutas:
            p.agregar_medio(x)
        return p, rutas

    def _inicio(self, p, rutas):
        return self.c.post(f"/api/proyectos/{p.id}/simple/inicio", json={"rutas": rutas})

    def test_primer_corte(self):
        p, rutas = self._proy("uno", "ancho.mp4", "alto.mp4", "foto.png")
        r = self._inicio(p, rutas)
        self.assertEqual(r.status_code, 200, r.text)
        plan = p.plan()
        self.assertEqual((plan["proyecto"]["ancho"], plan["proyecto"]["alto"]), (1920, 1080))
        a, b, f = plan["timeline"][0]["tomas"]
        self.assertAlmostEqual(a["dur"], 1.95, delta=0.1)
        self.assertNotIn("efectos", a)                                        # misma forma que el cuadro
        self.assertEqual(b["efectos"][0]["modo"], "fondo")                    # otra forma: entero, sobre fondo
        self.assertEqual((f["dur"], f["inicio"]), (3.0, 0))
        self.assertEqual(list(plan["voz"]["fuentes"]), [a["fuente"]])         # solo el que tiene audio, sin separar voz
        self.assertFalse(plan["voz"]["fuentes"][a["fuente"]]["separar"])
        self.assertEqual(self.c.get(f"/api/proyectos/{p.id}/editor").json()["errores"], [])

    def test_vertical_si_el_primer_video_es_vertical(self):
        p, rutas = self._proy("dos", "foto.png", "alto.mp4")
        self.assertEqual(self._inicio(p, rutas).status_code, 200)
        self.assertEqual((p.plan()["proyecto"]["ancho"], p.plan()["proyecto"]["alto"]), (1080, 1920))
        self.assertNotIn("voz", p.plan())

    def test_no_reemplaza_un_video_que_ya_existe(self):
        p, rutas = self._proy("tres", "ancho.mp4")
        self.assertEqual(self._inicio(p, rutas).status_code, 200)
        antes = p.plan()
        self.assertEqual(self._inicio(p, rutas).status_code, 409)
        self.assertEqual(p.plan(), antes)

    def test_archivos_danados_o_ajenos(self):
        p, rutas = self._proy("cuatro", "roto.mp4")
        self.assertEqual(self._inicio(p, rutas).status_code, 400)
        self.assertIsNone(p.plan())
        ajeno = os.path.join(self.tmp, "ancho.mp4")                            # existe, pero no es de este proyecto
        self.assertEqual(self.c.post(f"/api/proyectos/{p.id}/simple/medidas", json={"rutas": [ajeno]}).json()["medidas"], [])
        self.assertEqual(self._inicio(p, [ajeno]).status_code, 400)

    def test_medidas(self):
        p, rutas = self._proy("cinco", "ancho.mp4", "alto.mp4", "foto.png")
        ms = self.c.post(f"/api/proyectos/{p.id}/simple/medidas", json={"rutas": rutas}).json()["medidas"]
        self.assertEqual([(m["ancho"], m["alto"], m["audio"]) for m in ms], [(320, 180, True), (180, 320, False), (200, 100, False)])


class OperacionesDeSimple(unittest.TestCase):
    """Los lotes que arma editor_simple.js, sobre un plan con contenido que solo se edita en Avanzado."""

    def plan(self):
        return {"formato": "deveyes/plan@1", "proyecto": {"ancho": 1920, "alto": 1080, "fps": 30},
                "fuentes": {"A": "a.mp4", "B": "b.mp4"},
                "timeline": [{"id": "g1", "tomas": [
                    {"fuente": "A", "inicio": 0, "dur": 3, "keyframes": [{"t": 0, "zoom": 1.2}], "color": {"exposicion": 0.2}},
                    {"fuente": "B", "inicio": 1, "dur": 2}, {"fuente": "A", "inicio": 5, "dur": 4}]}],
                "overlays": [{"id": "t", "texto": "HOLA", "t_in": 3.5, "t_out": 4.5},
                             {"id": "k", "texto": "ANIM", "t_in": 0, "t_out": 1, "keyframes": [{"t": 0, "dx": 5}]}],
                "clips": [{"id": "c", "tipo": "video", "fuente": "A", "en": 0, "dur": 1, "pista": 1}]}

    def test_mover_clip_lleva_su_texto(self):
        p, info = aplicar(self.plan(), {"op": "lote", "desc": "mover clip", "ops": [
            {"op": "lista_props", "lista": "overlays", "i": 0, "props": {"t_in": 0.5, "t_out": 1.5}},
            {"op": "lista_props", "lista": "overlays", "i": 1, "props": {"t_in": 2, "t_out": 3}},
            {"op": "toma_mover", "g": 0, "k": 1, "a_g": 0, "a_k": 0}]})
        self.assertEqual([t["dur"] for t in p["timeline"][0]["tomas"]], [2, 3, 4])
        self.assertEqual(info["sel"], {"tipo": "toma", "g": 0, "k": 0})

    def test_entrada_suave_en_clip_intermedio(self):
        p, _ = aplicar(self.plan(), {"op": "lote", "ops": [
            {"op": "grupo_dividir", "g": 0, "k": 1},
            {"op": "grupo_props", "g": 1, "props": {"transicion": {"tipo": "fade", "dur": 0.5}}}]})
        self.assertEqual(M.vista(p)["grupos"][1]["transicion"], {"tipo": "fade", "dur": 0.5})
        self.assertEqual(M.total(p), 9)

    def test_lo_avanzado_queda_intacto(self):
        ini = self.plan()
        p = ini
        for op in ({"op": "toma_borrar", "g": 0, "k": 2, "ripple": True}, {"op": "toma_duplicar", "g": 0, "k": 1, "ripple": True},
                   {"op": "toma_velocidad", "g": 0, "k": 1, "velocidad": 2, "mantener_fuente": True, "ripple": True},
                   {"op": "lista_nuevo", "lista": "overlays", "item": {"texto": "x", "t_in": 0, "t_out": 1, "estilo": "titulo"}},
                   {"op": "seccion_props", "seccion": "proyecto.look", "props": {"contraste": 1.1, "saturacion": None, "brillo": None, "vineta": None}}):
            p, _ = aplicar(p, op)
        self.assertEqual(p["timeline"][0]["tomas"][0], ini["timeline"][0]["tomas"][0])
        self.assertEqual(p["overlays"][1], ini["overlays"][1])
        self.assertEqual(p["clips"], ini["clips"])


class ArchivosDeSimple(unittest.TestCase):
    def test_solo_usa_operaciones_que_existen(self):
        usadas = set(re.findall(r'op: "([a-z_]+)"', _leer("editor_simple.js"))) - {"lote"}
        self.assertTrue(usadas)
        self.assertEqual(usadas - set(OPS), set())

    def test_no_guarda_el_plan_por_su_cuenta(self):
        js = _leer("editor_simple.js")
        self.assertNotIn("editor/op", js)
        self.assertNotIn("editor/plan", js)
        self.assertNotRegex(js, r"E\.plan\s*=[^=]")

    def test_estilos_y_transiciones_existen_en_el_motor(self):
        from videostudio.editor.catalogo import catalogo
        c, js = catalogo(), _leer("editor_simple.js")
        lista = lambda n: re.findall(r'\["([^"]+)", ', re.search(r"const %s = (\[\[.*?\]\]);" % n, js, re.S).group(1))
        self.assertLessEqual(set(lista("ESTILOS")), set(c["base"]["estilos"]))
        self.assertLessEqual(set(lista("TRANS")), {t["nombre"] for t in c["transiciones"]})

    def test_css_solo_toca_simple(self):
        """En Avanzado nada cambia: toda regla que toque piezas del editor va bajo body.modo-simple."""
        for linea in _leer("simple.css").splitlines():
            for pieza in ("#de-izq", "#tl", ".de-der", ".transporte", "#de-mid", ".visor-caja", "#btn-ia", ".toasts"):
                if re.search(re.escape(pieza) + r"(?![\w-])", linea.split("{")[0]):
                    self.assertIn("body.modo-simple", linea, linea[:120])

    def test_se_carga_y_se_puede_elegir(self):
        self.assertIn('"editor_simple.js"', _leer("editor.js"))
        html = _leer("index.html")
        self.assertIn('href="simple.css"', html)
        for m in ("simple", "avanzado"):
            self.assertIn(f'data-elegir="{m}"', html)
            self.assertIn(f'data-modo="{m}"', html)
        self.assertNotRegex(_leer("app.js"), r"\nponerModo\(modoActual\(\)\);")   # al arrancar no se guarda lo que nadie eligió


if __name__ == "__main__":
    unittest.main()
