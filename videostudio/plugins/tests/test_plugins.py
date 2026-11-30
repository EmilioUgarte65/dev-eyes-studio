# -*- coding: utf-8 -*-
"""Pruebas del sistema de plugins: manifest, sandbox, parámetros animables, versionado, .defx, gl-transitions y
enganche con el motor. Render real (1 s por motor): DEVEYES_PLUGINS_RENDER=1.

    python -m unittest videostudio.plugins.tests.test_plugins
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
import zipfile

from videostudio.plugins import biblioteca as bib
from videostudio.plugins import integracion as I
from videostudio.plugins import motores
from videostudio.plugins import params as P
from videostudio.plugins import sandbox
from videostudio.plugins.manifest import PluginError, validar_manifest

RENDER = os.environ.get("DEVEYES_PLUGINS_RENDER") == "1"


def man(**kw):
    m = {"formato": "defx/1", "id": "usr.prueba", "version": "1.0.0", "nombre": "Prueba", "categoria": "Color",
         "tipo": "efecto", "motor": "ffmpeg", "descripcion": "prueba", "autor": "test", "licencia": "MIT",
         "parametros": [{"id": "sat", "tipo": "num", "min": 0, "max": 3, "defecto": 1.5}]}
    m.update(kw)
    return m


FF = "eq=saturation='{sat}':eval=frame"
GL_EF = "uniform float fuerza; // = 0.5\nvec4 efecto(vec2 uv){ vec4 c=getColor(uv); return vec4(mix(c.rgb,1.0-c.rgb,fuerza*golpe),1.0); }\n"
GL_TR = "uniform float suave; // = 0.1\nvec4 transition(vec2 uv){ return mix(getFromColor(uv), getToColor(uv), smoothstep(progress-suave, progress+suave, uv.x)); }\n"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="defx_test_")
        self._env = {k: os.environ.get(k) for k in ("DEVEYES_PLUGINS_PERSONAL", "DEVEYES_PERFILES_DIR", "DEVEYES_PLUGINS_EMPRESA",
                                                     "DEVEYES_PLUGINS_CONFIG", "DEVEYES_ESTILO", "DEVEYES_PLUGINS_BORRADORES")}
        os.environ["DEVEYES_PLUGINS_PERSONAL"] = os.path.join(self.tmp, "personal")
        os.environ["DEVEYES_PERFILES_DIR"] = os.path.join(self.tmp, "perfiles")
        os.environ["DEVEYES_PLUGINS_CONFIG"] = os.path.join(self.tmp, "plugins.json")
        os.environ["DEVEYES_ESTILO"] = os.path.join(self.tmp, "estilo.json")
        os.environ["DEVEYES_PLUGINS_BORRADORES"] = os.path.join(self.tmp, "borradores")
        os.environ.pop("DEVEYES_PLUGINS_EMPRESA", None)
        bib._CACHE.clear()
        I._EFECTOS.clear()

    def tearDown(self):
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        bib._CACHE.clear()
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestManifest(Base):
    def test_valido(self):
        self.assertEqual(validar_manifest(man()), [])

    def test_errores(self):
        self.assertTrue(any("id" in e for e in validar_manifest(man(id="Mal Id"))))
        self.assertTrue(any("version" in e for e in validar_manifest(man(version="1.0"))))
        self.assertTrue(any("motor" in e for e in validar_manifest(man(tipo="texto", motor="glsl"))))
        self.assertTrue(any("reservado" in e for e in validar_manifest(man(parametros=[{"id": "desde", "defecto": 1}]))))
        self.assertTrue(any("rango" in e for e in validar_manifest(man(parametros=[{"id": "x", "min": 0, "max": 1, "defecto": 5}]))))
        self.assertTrue(any("enum" in e for e in validar_manifest(man(parametros=[{"id": "x", "tipo": "enum", "defecto": "a"}]))))


class TestSandbox(Base):
    def test_ffmpeg_ok(self):
        self.assertEqual(sandbox.validar_filtro_ffmpeg("split[a][b];[b]gblur=sigma=4[c];[a][c]blend=all_mode=screen"),
                         ["split", "gblur", "blend"])

    def test_ffmpeg_peligrosos(self):
        malos = ["movie=C\\:/x.mp4[m];[m]null", "amovie=a.wav", "sendcmd=f=cmd.txt,eq", "zmq,eq", "[0:v]eq=1",
                 "drawtext=textfile=secreto.txt", "lut3d=file=x.cube", "frei0r=filter_name=x", "eq=gamma=1,movie=a.mp4",
                 "subtitles=a.srt", "curves=psfile=a.acv", "eq=contrast=1;[1:v]null", "concat=n=2", "select=1,eq",
                 "eq=brightness=0.1\neq", "hue=h='1'[x];[x]ladspa=f=x"]
        for m in malos:
            with self.assertRaises(PluginError, msg=m):
                sandbox.validar_filtro_ffmpeg(m)

    def test_expr_xfade(self):
        sandbox.validar_expr_xfade("if(gt(X/W,{progreso}),A,B)")
        for m in ["A';movie=x", "A[0]", "system(1)", "A\\B"]:
            with self.assertRaises(PluginError, msg=m):
                sandbox.validar_expr_xfade(m)

    def test_glsl(self):
        self.assertIn("fuerza", sandbox.validar_glsl(GL_EF, "efecto"))
        for m in ["#include <x>\n" + GL_EF, "uniform sampler2D t;\n" + GL_EF, "//!HOOK MAIN\n" + GL_EF, "void main(){}"]:
            with self.assertRaises(PluginError, msg=m[:20]):
                sandbox.validar_glsl(m, "efecto")

    def test_js(self):
        sandbox.validar_js("const c=['#fff','#000'];\nfunction dibujar(ctx,t,p,info){ctx.fillStyle=c[0];ctx.fillRect(0,0,9,9);}")
        for m in ["fetch('x')", "eval('1')", "self.postMessage(1)", "new Function('x')", "ctx['constructor']",
                  "importScripts('x')", "globalThis.a=1", "(()=>1).constructor", "`${1}`"]:
            with self.assertRaises(PluginError, msg=m):
                sandbox.validar_js(f"function dibujar(ctx,t,p,info){{ {m}; }}")


class TestParams(Base):
    def test_resolver(self):
        m = man()
        self.assertEqual(P.resolver(m, {})["sat"], 1.5)
        with self.assertRaises(PluginError):
            P.resolver(m, {"sta": 1})
        with self.assertRaises(PluginError):
            P.resolver(m, {"sat": 9})
        v = P.resolver(m, {"sat": {"kf": [[0, 0], [1, 2, "suave"]]}})["sat"]
        self.assertEqual(P.evaluar(v, 0.5), 1.0)
        self.assertEqual(P.evaluar(v, 5), 2)
        b = P.resolver(m, {"sat": {"al_beat": True, "base": 0.5, "pico": 2}})["sat"]
        self.assertAlmostEqual(P.evaluar(b, 0.0, [0.0]), 2.0)
        self.assertAlmostEqual(P.evaluar(b, 3.0, [0.0]), 0.5, places=3)

    def test_expresiones(self):
        v = {"kf": [(0.0, 0.0, "lineal"), (1.0, 1.0, "lineal")]}
        e = P.expr_ffmpeg(v, "t", 2.0)
        self.assertIn("lt(t,2)", e)
        g = P.expr_glsl(v, "tiempo", 0.0)
        self.assertIn("tiempo<1.0", g)
        seg = motores.segmento_ffmpeg(man(), FF, {"sat": v}, VW=640, VH=360, fps=30, s=1 / 3, a=1.0, b=2.0, dur=3.0,
                                      golpes=[], beats_por_param={}, prefijo="pg1")
        self.assertIn("overlay=enable='between(t,1,", seg)
        self.assertIn("[pg1_o]", seg)


class TestBiblioteca(Base):
    def test_versionado(self):
        p1 = bib.guardar(man(), FF, "personal", probar=False)
        self.assertEqual(p1.ref, "usr.prueba@1.0.0")
        self.assertEqual(bib.guardar(man(), FF, "personal", probar=False).huella, p1.huella)   # idempotente
        with self.assertRaises(PluginError) as cm:
            bib.guardar(man(), "eq=saturation='{sat}*2'", "personal", probar=False)
        self.assertIn("sube la versión", str(cm.exception))
        p2 = bib.guardar(man(version="1.1.0"), "eq=saturation='{sat}*2'", "personal", probar=False)
        self.assertEqual(bib.cargar("usr.prueba").version, "1.1.0")
        self.assertEqual(bib.cargar("usr.prueba@1.0.0").codigo, FF)             # el proyecto viejo sigue igual
        self.assertNotEqual(p1.huella, p2.huella)
        plan = {"timeline": [{"tomas": [{"efectos": ["usr.prueba", {"efecto": "usr.prueba@1.0.0"}]}],
                              "transicion": None}], "efectos": [{"efecto": "usr.prueba"}]}
        cambios = I.fijar_versiones(plan)
        self.assertEqual(len(cambios), 2)
        self.assertEqual(plan["timeline"][0]["tomas"][0]["efectos"][0], "usr.prueba@1.1.0")
        self.assertEqual(plan["timeline"][0]["tomas"][0]["efectos"][1]["efecto"], "usr.prueba@1.0.0")
        self.assertEqual(I.refs_en_plan(plan), ["usr.prueba@1.0.0", "usr.prueba@1.1.0"])

    def test_defx(self):
        bib.guardar(man(), FF, "personal", probar=False)
        z = bib.exportar("usr.prueba@1.0.0", os.path.join(self.tmp, "x"))
        self.assertTrue(z.endswith(".defx"))
        bib.borrar("usr.prueba", "personal")
        self.assertEqual(bib.versiones("usr.prueba"), [])
        inst = bib.importar(z, "personal", probar=False)
        self.assertEqual([p.ref for p in inst], ["usr.prueba@1.0.0"])
        malo = os.path.join(self.tmp, "malo.defx")
        with zipfile.ZipFile(malo, "w") as zz:
            zz.writestr("../../evil/1.0.0/manifest.json", "{}")
        with self.assertRaises(PluginError):
            bib.importar(malo, "personal", probar=False)

    def test_empresa(self):
        emp = os.path.join(self.tmp, "empresa")
        os.makedirs(emp)
        bib.guardar_config({"empresa": emp})
        self.assertIn(("empresa", emp), bib.raices())
        bib.guardar(man(id="emp.logo_pulso"), FF, "empresa", probar=False)
        self.assertEqual(bib.cargar("emp.logo_pulso").origen, "empresa")

    def test_rechaza_codigo_peligroso(self):
        with self.assertRaises(PluginError):
            bib.guardar(man(), "movie=a.mp4", "personal", probar=False)
        with self.assertRaises(PluginError):
            bib.guardar(man(), "eq=saturation='{noexiste}'", "personal", probar=False)
        with self.assertRaises(PluginError):   # uniform sin parámetro en el manifest
            bib.guardar(man(motor="glsl", parametros=[]), GL_EF, "personal", probar=False)


class TestGlTransitions(Base):
    def test_incluidas(self):
        gl = [p for p in bib.listar("transicion") if p["id"].startswith("gl.")]
        self.assertGreaterEqual(len(gl), 20)
        for p in gl:
            self.assertEqual(p["licencia"], "MIT")
            m = bib.cargar(p["ref"]).manifest
            self.assertIn("gl-transitions", m["origen"])
        self.assertTrue(os.path.isfile(os.path.join(bib.INCLUIDA, "_licencias", "gl-transitions-LICENSE.txt")))

    def test_convertir(self):
        from videostudio.plugins.importar_gl import a_plugin
        t = {"name": "demo", "author": "Ana <a@b.c>", "license": "MIT", "paramsTypes": {"dir": "vec2", "n": "int"},
             "defaultParams": {"dir": [1, 0], "n": 3},
             "glsl": "uniform vec2 dir; // = vec2(1.0,0.0)\nuniform int n; // = 3\nvec4 transition(vec2 uv){return mix(getFromColor(uv),getToColor(uv),progress);}"}
        m, c = a_plugin(t, ("demo", "Demo", "X", "d"))
        self.assertEqual(m["autor"], "Ana")
        self.assertEqual(validar_manifest(m), [])
        motores.compilar_prueba(bib.normalizar(m) if hasattr(bib, "normalizar") else __import__(
            "videostudio.plugins.manifest", fromlist=["normalizar"]).normalizar(m), c)


class TestMotor(Base):
    def test_buscar_efecto_en_nucleo(self):
        from videostudio.efectos.nucleo import buscar
        bib.guardar(man(), FF, "personal", probar=False)
        ef = buscar("usr.prueba@1.0.0")
        self.assertEqual(ef.nombre, "usr.prueba@1.0.0")
        self.assertIs(buscar("usr.prueba@1.0.0"), ef)
        with self.assertRaises(Exception):
            buscar("usr.noexiste")

    def test_validar_plan_con_plugin(self):
        from videostudio.efectos import validar_plan
        bib.guardar(man(), FF, "personal", probar=False)
        self.assertEqual(validar_plan({"efectos": [{"efecto": "usr.prueba", "sat": 2}], "timeline": []}), [])

    def test_transiciones(self):
        tr = I.fijar_transiciones([None, ("fade", 0.4), ("gl.circulo?smoothness=0.2", 0.5), ("de.barrido_diagonal", 0.5)])
        self.assertEqual(tr[1], ("fade", 0.4))
        self.assertTrue(tr[2][0].startswith("defx:gl.circulo@1.0.0#"))
        self.assertTrue(tr[3][0].startswith("custom:expr='"))
        f = I.filtro_transicion("x1", "2:v", tr[2], 3.0, 30, 1280, 720, "x2", self.tmp)
        if motores.libplacebo_disponible():
            self.assertIn("libplacebo", f)
            self.assertIn("xfade=transition=custom:expr='B':duration=0.500000:offset=3.000000[x2]", f)
        self.assertIsNone(I.filtro_transicion("x1", "2:v", ("fade", 0.4), 3.0, 30, 1280, 720, "x2", self.tmp))
        with self.assertRaises(PluginError):
            I.fijar_transiciones([("gl.circulo?noexiste=1", 0.5)])

    def test_shader_webgl_y_libplacebo(self):
        m = bib.cargar("gl.cubo").manifest
        c = bib.cargar("gl.cubo").codigo
        w = motores.glsl_webgl(m, c)
        self.assertIn("uniform sampler2D de_from", w)
        lp = motores.glsl_libplacebo_transicion(m, c, {"persp": 0.7, "unzoom": 0.3, "reflection": 0.4, "floating": 3.0}, 18, 30, 16 / 9)
        self.assertIn("//!HOOK MAIN", lp)
        self.assertNotIn("uniform float persp", lp)

    @unittest.skipUnless(RENDER, "DEVEYES_PLUGINS_RENDER=1 para renderizar")
    def test_render_tres_motores(self):
        from videostudio.plugins.prueba import render_muestra
        for mm, cod in ((man(), FF), (man(motor="glsl", parametros=[{"id": "fuerza", "defecto": 0.5, "min": 0, "max": 1}]), GL_EF),
                        (man(tipo="transicion", motor="glsl", parametros=[{"id": "suave", "defecto": 0.1, "min": 0, "max": 1}]), GL_TR),
                        (man(tipo="generador", motor="js", parametros=[]),
                         "function dibujar(ctx,t,p,info){ctx.fillStyle='#f00';ctx.fillRect(0,0,info.W*info.progreso,20);}")):
            out = os.path.join(self.tmp, f"{mm['motor']}_{mm['tipo']}.mp4")
            info = render_muestra(mm, cod, out, W=320, H=180)
            self.assertTrue(os.path.getsize(out) > 1000, mm["motor"])
            self.assertGreater(info["dur"], 0.9)


if __name__ == "__main__":
    unittest.main()
