# -*- coding: utf-8 -*-
"""Pruebas del catálogo de efectos.

    python -m unittest videostudio.efectos.tests.test_efectos            # rápidas (generación de filtros)
    set DEVEYES_FX_RENDER=1 && python -m unittest videostudio.efectos.tests.test_efectos   # + render corto por efecto

La prueba de render usa un clip sintético de 480x196 (testsrc2 escalado con vecino más cercano) y solo la etapa de
tomas del motor, con el schema fusionado en un archivo temporal.
"""
import os
import unittest

from videostudio.efectos import PRESETS, REGISTRO, TRANSICIONES, catalogo_llm, validar_plan
from videostudio.efectos.catalogo import publicos
from videostudio.efectos.compilar import Compilacion
from videostudio.efectos.esquema import fragmento, fusionar
from videostudio.efectos.integracion import expandir, rejilla_beats
from videostudio.efectos.nucleo import Ctx, EfectoError, Inst, ease, golpes, resolver_params, ventanas
from videostudio.engine.plan import Toma


def _toma(**kw):
    base = dict(d=2.0, src="x.mp4", ss=10.0, ref="plan.timeline[0].tomas[0]")
    base.update(kw)
    return Toma(**base)


def _compilar(ef_nombre, params=None, dur=2.0, negro=False, beats=True):
    ef = REGISTRO[ef_nombre]
    p = resolver_params(ef, params or {}, "prueba")
    ctx = Ctx(VW=480, VH=196, fps=30, dur=dur, t0=0.0, s=0.25, ref="t", cache_dir=os.path.join(
        os.environ.get("TEMP", "."), "deveyes_fx_unit"), negro=negro, src=None if negro else "x.mp4",
        beats=[(k * 0.5, k) for k in range(int(dur * 2) + 1)] if beats else [])
    comp = Compilacion(ctx, [Inst(ef, p, 0.0, dur, "toma")]).aplicar()
    return comp, ctx


class TestNucleo(unittest.TestCase):
    def test_registro_completo(self):
        nombres = {e.nombre for e in publicos()}
        self.assertGreaterEqual(len(nombres), 55)
        for cat in ("camara", "tiempo", "estilo", "color", "distorsion", "particulas"):
            self.assertTrue(any(e.categoria == cat for e in publicos()), cat)
        for e in publicos():
            self.assertTrue(e.desc and e.costo in ("bajo", "medio", "alto"), e.nombre)

    def test_params_defaults_y_errores(self):
        p = resolver_params(REGISTRO["crash_zoom"], {"fuerza": 0.5}, "x")
        self.assertEqual(p["fuerza"], 0.5)
        self.assertEqual(p["ataque"], 0.09)
        with self.assertRaises(EfectoError) as cm:
            resolver_params(REGISTRO["crash_zoom"], {"fuersa": 1}, "x")
        self.assertIn("fuerza", str(cm.exception))
        with self.assertRaises(EfectoError):
            resolver_params(REGISTRO["lut"], {"nombre": "inexistente"}, "x")
        with self.assertRaises(EfectoError):
            resolver_params(REGISTRO["bounce"], {"fuerza": -1}, "x")

    def test_easing_y_golpes(self):
        for c in ("lineal", "ease_in", "ease_out", "ease_in_out", "back", "elastico", "rebote", "expo"):
            self.assertIn("0.5", ease(c, "0.5") + "0.5")
        g = golpes([0.0, 0.5, 1.0, 1.5, 2.0, 2.5], "T", 8)
        self.assertIn("mod(", g)          # forma periódica compacta
        self.assertIn("between", ventanas([0.3], "t", 0.1))

    def test_expandir_presets(self):
        lst = expandir(["impacto", {"preset": "climax_gamer", "desde": 1, "intensidad": 0.5}], "p")
        nombres = [e.nombre for e, _, _ in lst]
        self.assertIn("crash_zoom", nombres)
        self.assertIn("chispas", nombres)
        self.assertIn("lut", nombres)
        for e, ps, d in lst:
            resolver_params(e, ps, d)
        with self.assertRaises(EfectoError):
            expandir(["impacte"], "p")

    def test_validar_plan(self):
        data = {"efectos": [{"efecto": "vhs", "desde": 1, "hasta": 2}],
                "timeline": [{"tomas": [{"efectos": [{"efecto": "bounce", "fuerza": "mucho"}]}]}]}
        errs = validar_plan(data)
        self.assertEqual(len(errs), 1)
        self.assertIn("número", errs[0])

    def test_catalogo_y_schema(self):
        cat = catalogo_llm()
        for e in publicos():
            self.assertIn(e.nombre, cat)
        for k in list(PRESETS) + list(TRANSICIONES):
            self.assertIn(k, cat)
        base = {"properties": {}, "$defs": {"tomaBase": {"properties": {}}, "grupo": {"properties": {"transicion": {}}},
                                             "overlay": {"properties": {"anim": {"enum": []}}}}}
        s = fusionar(base, fragmento())
        self.assertIn("efecto", s["$defs"])
        self.assertIn("efectos", s["$defs"]["tomaBase"]["properties"])
        self.assertIn("maquina", s["$defs"]["overlay"]["properties"]["anim"]["enum"])


class TestFiltros(unittest.TestCase):
    """Cada efecto con sus defaults genera una cadena válida (sin ejecutar ffmpeg)."""

    def test_todos_generan(self):
        for e in publicos():
            params = dict(e.ejemplo or {})
            params.pop("efecto", None)
            if e.nombre in ("seguir", "reencuadre", "pip", "pantalla_dividida"):
                continue          # necesitan un archivo real (seguimiento / segunda entrada)
            comp, _ = _compilar(e.nombre, params)
            f = comp.filtro(_toma(), 2.0, 480, 196, 30)
            self.assertTrue(f.startswith("[0:v]") and f.endswith("[p0]"), e.nombre)
            self.assertEqual(f.count("'") % 2, 0, f"comillas desbalanceadas en {e.nombre}")

    def test_camara_en_zoompan(self):
        comp, _ = _compilar("bounce", {"fuerza": 0.1}, dur=4.0)
        f = comp.filtro(_toma(d=4.0), 4.0, 480, 196, 30)
        self.assertIn("zoompan=z='", f)
        self.assertIn("mod(", f)

    def test_keyframes_de_camara_con_efectos(self):
        kf = [{"t": 0.0, "zoom": 1.0, "pan_x": -0.5}, {"t": 1.0, "zoom": 1.6, "pan_x": 0.5, "ease": "lineal"}]
        comp, _ = _compilar("bounce", {"fuerza": 0.1}, dur=2.0)
        f = comp.filtro(_toma(kf=kf), 2.0, 480, 196, 30)
        self.assertIn("if(lt(on,30)", f)          # tramo del keyframe a 1 s (30 cuadros)
        self.assertIn("1.6", f)
        self.assertIn("*(1+0.1*", f)               # el rebote del efecto sigue encima
        comp2, _ = _compilar("bounce", {"fuerza": 0.1}, dur=2.0)
        self.assertNotIn("if(lt(on,", comp2.filtro(_toma(), 2.0, 480, 196, 30))   # sin keyframes: igual que antes

    def test_texto_animado_con_estilo_avanzado(self):
        import tempfile
        from PIL import Image
        from videostudio.efectos.texto_fx import generar
        fuente = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "arialbd.ttf")
        if not os.path.isfile(fuente):
            self.skipTest("sin arialbd.ttf")
        spec = {"texto": "HOLA\nMUNDO", "tamano": 40, "fuente": fuente, "borde": 2, "borde_color": [0, 0, 0],
                "color": [255, 255, 255], "sombra": False, "sombra_alfa": 0,
                "resplandor": {"radio": 6, "color": [0, 200, 255], "opacidad": 0.8},
                "caja": {"relleno": 10, "radio": 6, "opacidad": 1.0, "color": [200, 0, 0]},
                "degradado": {"desde": [255, 255, 0], "hasta": [0, 255, 0], "angulo": 90}}
        with tempfile.TemporaryDirectory() as d:
            for anim in ("maquina", "caida", "glitch_texto", "contador", "subrayado", "temblor", "marco"):
                c = os.path.join(d, anim)
                generar(spec, anim, 0.8, 30, c)
                ult = Image.open(os.path.join(c, "f_00020.png")).convert("RGBA")
                opacos = {p[:3] for p in ult.getdata() if p[3] == 255}
                self.assertIn((200, 0, 0), opacos, anim)                                    # caja
                self.assertTrue(any(g > 200 and b < 60 for _, g, b in opacos), anim)       # relleno en degradado
                self.assertFalse((255, 255, 255) in opacos and anim != "marco", anim)       # no el blanco básico

    def test_rotacion_agranda_zoompan(self):
        comp, _ = _compilar("dutch", {"grados": -8})
        f = comp.filtro(_toma(), 2.0, 480, 196, 30)
        self.assertIn("rotate=a=", f)
        self.assertNotIn("s=480x196", f)

    def test_negro_con_particulas(self):
        comp, _ = _compilar("chispas", {"t": 0.2}, negro=True)
        f = comp.filtro(_toma(negro=True, src=None), 2.0, 480, 196, 30)
        self.assertTrue(f.startswith("color=black"))
        self.assertEqual(len(comp.entradas), 1)

    def test_tiempo_ajusta_fuente(self):
        comp, _ = _compilar("boomerang")
        self.assertLess(comp.segundos_fuente(_toma(), 2.5), 1.5)
        comp, _ = _compilar("slowmo_suave", {"velocidad": 0.5})
        self.assertIn("minterpolate", comp.filtro(_toma(), 2.0, 480, 196, 30))
        self.assertAlmostEqual(comp.segundos_fuente(_toma(), 2.5), 1.25)

    def test_transiciones(self):
        from videostudio.efectos.transiciones import resolver_transicion
        for k in TRANSICIONES:
            xf, cola, cabeza = resolver_transicion(k, 0.4)
            self.assertTrue(xf == "fade" or xf.startswith("custom:expr='"), k)
            for nom, ps in cola + cabeza:
                resolver_params(REGISTRO[nom], ps, k)


class TestRejilla(unittest.TestCase):
    def test_beats_desde_tramos(self):
        class P:
            raw = {"musica": {"bpm": 120, "primer_beat": 0.05}}
            total = 6.0

        class Tr:
            def __init__(self, a, b, en):
                self.a, self.b, self.en = a, b, en
        P.tramos = [Tr(10.05, 14.05, 0.0), Tr(40.05, 42.05, 4.0)]
        bs, per, bpc = rejilla_beats(P)
        ts = [t for t, _ in bs]
        self.assertAlmostEqual(per, 0.5)
        self.assertEqual(ts[:3], [0.0, 0.5, 1.0])
        self.assertIn(4.0, ts)


@unittest.skipUnless(os.environ.get("DEVEYES_FX_RENDER"), "render corto por efecto: DEVEYES_FX_RENDER=1")
class TestRender(unittest.TestCase):
    """Render real (etapa de tomas) de 2 s por efecto y por transición sobre un clip sintético."""

    @classmethod
    def setUpClass(cls):
        from videostudio.efectos.tests.util import TMP, clip_sintetico
        cls.src = clip_sintetico(os.path.join(TMP, "clip.mp4"))

    def _render(self, **kw):
        from videostudio.efectos.tests.util import plan_efecto, render_tomas_de
        tomas, s = render_tomas_de(plan_efecto(self.src, **kw))
        for t in tomas:
            self.assertTrue(os.path.getsize(t.out) > 1000)
        return s

    def test_cada_efecto(self):
        for e in sorted(publicos(), key=lambda x: x.nombre):
            item = dict(e.ejemplo or {})
            item["efecto"] = e.nombre
            for k in ("fuente", "fuentes", "inicios"):
                item.pop(k, None)
            if e.nombre == "pip":
                item["inicio"] = 2
            with self.subTest(efecto=e.nombre):
                self._render(efectos_toma=[item])

    def test_cada_transicion(self):
        for k in TRANSICIONES:
            with self.subTest(transicion=k):
                self._render(transicion={"tipo": k, "dur": 0.4})

    def test_presets(self):
        for k in PRESETS:
            with self.subTest(preset=k):
                self._render(efectos_toma=[k])


if __name__ == "__main__":
    unittest.main()
