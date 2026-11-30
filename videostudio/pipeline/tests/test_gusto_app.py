# -*- coding: utf-8 -*-
"""Reglas duras del tipo «promo de app» en el gusto determinista (pipeline/gusto.py), sin LLM ni render:
sin negro ni «PRESENTA» al inicio, golpe en t = 0, cierre de máximo 3 s, teaser de máximo 15 s, logo nunca
agrandado, contorno grueso, nada de campanitas ni latidos al final, fundidos cortos; los demás tipos no cambian.

    python -W ignore -m unittest videostudio.pipeline.tests.test_gusto_app
"""
from __future__ import annotations

import copy
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

from videostudio.pipeline import gusto as G
from videostudio.pipeline.gusto import MARCA, aplicar_gusto, es_teaser
from videostudio.pipeline.integracion import tomas_planas, total_timeline


def _ff(*a):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *a], check=True)


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="deveyes_gapp_")
        cls.logo = os.path.join(cls.tmp, "logo.png")
        from PIL import Image
        Image.new("RGBA", (400, 160), (40, 200, 120, 255)).save(cls.logo)    # logo de 400 px de ancho

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        self.env = mock.patch.dict(os.environ, {"DEVEYES_ESTILO": os.path.join(self.tmp, "estilo.json")})
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def plan(self, negro=2.0, cierre=3.0, medio=4, logo_t=None, ancho=1080, alto=1920):
        """Plan como lo escribiría la IA con vicios épicos: negro inicial + «TV PRESENTA», gancho de 1.5 s, una
        serie de `medio` tomas de 1 s (2 beats a 120 bpm) y una toma final de `cierre` s."""
        tl = []
        if negro:
            tl.append({"id": "apertura", "tomas": [{"negro": True, "dur": negro}]})
        tl += [{"id": "gancho", "tomas": [{"fuente": "A", "inicio": 10.0, "dur": 1.5}]},
               {"id": "medio", "transicion": "fade",
                "tomas": [{"serie": [["A" if i % 2 else "B", 20.0 + 6 * i] for i in range(medio)], "beats": 2}]},
               {"id": "cierre", "tomas": [{"fuente": "B", "inicio": 96.5, "dur": cierre}]}]
        p = {"formato": "deveyes/plan@1",
             "proyecto": {"ancho": ancho, "alto": alto, "fps": 30},
             "fuentes": {"A": "C:/x/a.mp4", "B": "C:/x/b.mp4", "M1": "C:/x/m.wav", "logo": self.logo},
             "musica": {"fuente": "M1", "bpm": 120.0, "primer_beat": 0.05, "beats_por_compas": 4,
                        "tramos": [{"compas_desde": 0, "compas_hasta": 30, "en_compas": 0}]},
             "timeline": tl,
             "overlays": [{"texto": "ACME PRESENTA", "t_in": 0.5, "t_out": negro or 1.0, "pos": "centro"},
                          {"texto": "¡MIRA!", "estilo": "clave", "anim": "slam", "t_in": negro, "t_out": negro + 1.5,
                           "pos": "centro"}],
             "sfx": [{"tipo": "whoosh", "t": negro + 1.3}]}
        total = total_timeline(p)
        p["proyecto"]["duracion"] = total
        if logo_t is not None:
            p["overlays"].append({"imagen": "logo", "t_in": logo_t, "t_out": "fin", "anim": "slam", "pos": "centro"})
        return p

    def gusto(self, plan, **cuest):
        return aplicar_gusto(plan, None, {"tipo_video": "app", **cuest})


class TestReglasApp(Base):
    def test_sin_negro_ni_presenta_y_golpe_en_cero(self):
        p = self.plan(negro=2.0, logo_t=8.0)                       # 2 + 1.5 + 4 + 3 = 10.5 s
        g, cambios = self.gusto(p, tipo_pieza="teaser")
        self.assertFalse(any(t.get("negro") for _, t, _ in tomas_planas(g)))
        self.assertAlmostEqual(total_timeline(g), 8.5, places=3)
        self.assertEqual(g["proyecto"]["duracion"], 8.5)
        self.assertNotIn("transicion", g["timeline"][0])           # el primer grupo no entra desde nada
        self.assertFalse(any("PRESENTA" in o.get("texto", "") for o in g["overlays"]))
        mira = next(o for o in g["overlays"] if o.get("texto") == "¡MIRA!")
        self.assertEqual((mira["t_in"], mira["t_out"]), (0.0, 1.5))   # todo se recorrió 2 s
        logo = next(o for o in g["overlays"] if o.get("imagen") == "logo")
        self.assertEqual(logo["t_in"], 6.0)
        # la música se recorrió con la imagen: el segundo 0 del video suena lo que antes sonaba en el 2
        tr = g["musica"]["tramos"][0]
        self.assertAlmostEqual(tr["desde"], 0.05 + 2.0, places=3)
        self.assertEqual(tr["en"], 0.0)
        # golpe de sonido en t = 0, zoom de golpe en la primera toma y sin fundido de entrada
        self.assertTrue(any(s.get("t") == 0.0 and s.get("tipo") == "golpe" for s in g["sfx"]))
        self.assertTrue(any(s.get("tipo") == "whoosh" and abs(s["t"] - 1.3) < 1e-6 for s in g["sfx"]))
        self.assertEqual(g["timeline"][0]["tomas"][0]["efectos"][0]["efecto"], "crash_zoom")
        self.assertEqual(g["proyecto"]["fundido_entrada"], 0)
        self.assertIn(MARCA, g)
        self.assertTrue(any("sin negro" in c for c in cambios))
        # nada del gusto épico
        self.assertFalse(any(str(o.get("id", "")).startswith("auto_apertura") for o in g["overlays"]))
        self.assertNotIn("letterbox", g["proyecto"])
        self.assertNotIn("marca_agua", g["proyecto"])

    def test_escena_compuesta_en_negro_no_se_quita(self):
        p = self.plan(negro=0, logo_t=6.0)
        p["timeline"] = [{"tomas": [{"negro": True, "dur": 8.0}]}]   # todo el video es una escena compuesta
        p["proyecto"]["duracion"] = 8.0
        p["overlays"].append({"guion": {"preset": "presentacion"}, "t_in": 0, "t_out": 8, "pista": 2})
        g, _ = self.gusto(p)
        self.assertAlmostEqual(total_timeline(g), 8.0, places=3)
        self.assertTrue(g["timeline"][0]["tomas"][0]["negro"])

    def test_cierre_de_mas_de_3_s_se_recorta(self):
        p = self.plan(negro=0, cierre=6.0, logo_t=8.0)             # 1.5 + 4 + 6 = 11.5 s; el logo cae en 8
        p["overlays"].append({"texto": "ESTE LUNES", "estilo": "cierre", "t_in": 11.0, "t_out": "fin",
                              "pos": "tercio_inferior"})
        g, cambios = self.gusto(p, tipo_pieza="teaser")
        self.assertAlmostEqual(total_timeline(g), 8.0 + G.CIERRE_APP, places=3)
        self.assertEqual(g["proyecto"]["duracion"], 10.5)
        self.assertFalse(any(o.get("texto") == "ESTE LUNES" for o in g["overlays"]))   # caía después del final
        tr = g["musica"]["tramos"][0]
        self.assertEqual(tr["en"], 0.0)                            # la música no salta: solo termina antes
        self.assertAlmostEqual(tr["desde"], 0.05, places=3)
        self.assertTrue(any("cierre recortado" in c for c in cambios))

    def test_teaser_de_mas_de_15_s(self):
        p = self.plan(negro=0, medio=16, cierre=2.5)               # 1.5 + 16 + 2.5 = 20 s, sin logo de cierre
        p["sfx"].append({"tipo": "boom", "t": 16.0})                # el remate, 1.5 s antes del cierre
        g, cambios = self.gusto(p, tipo_pieza="teaser")
        self.assertAlmostEqual(total_timeline(g), 15.0, places=3)
        self.assertEqual(g["proyecto"]["duracion"], 15.0)
        # el gancho no se tocó y el remate se quedó (recorrido 5 s)
        self.assertEqual(g["timeline"][0]["tomas"][0], {"fuente": "A", "inicio": 10.0, "dur": 1.5,
                                                        "efectos": g["timeline"][0]["tomas"][0]["efectos"]})
        self.assertTrue(any(s.get("tipo") == "boom" and abs(s["t"] - 11.0) < 1e-6 for s in g["sfx"]))
        # la app puso el logo de cierre (2.5 s antes del final, al beat), con boom y sin agrandarlo
        logo = next(o for o in g["overlays"] if o.get("id") == "auto_cierre_logo")
        self.assertAlmostEqual(logo["t_in"], 12.5, places=3)
        self.assertNotIn("ancho", logo)                            # 400 px nativos caben: no se toca
        self.assertTrue(any(s.get("tipo") == "boom" and abs(s["t"] - 12.5) < 0.35 for s in g["sfx"]))
        self.assertTrue(any(t.get("desenfoque") for t in g["timeline"][-1]["tomas"]))
        # los cortes siguen en beats enteros: se quitaron 5 s = 10 beats; ninguna toma quedó a medias
        self.assertTrue(all(abs(d / 0.5 - round(d / 0.5)) < 1e-6 for _, _, d in tomas_planas(g)))
        self.assertTrue(any("teaser de 20.0 s" in c for c in cambios))
        # tráiler: no hay tope de 15 s
        g2, _ = self.gusto(self.plan(negro=0, medio=16, cierre=2.5), tipo_pieza="trailer")
        self.assertAlmostEqual(total_timeline(g2), 20.0, places=3)

    def test_logo_nunca_se_agranda(self):
        p = self.plan(negro=0, logo_t=6.0)
        p["overlays"][-1]["ancho"] = 1150
        p["overlays"].append({"imagen": "logo", "t_in": 1.0, "t_out": 2.0, "escala": 2.0, "pos": "arriba"})
        p["proyecto"]["marca_agua"] = {"imagen": "logo", "ancho": 600, "desde": 1, "hasta": 5}
        g, cambios = self.gusto(p)
        anchos = [o.get("ancho") for o in g["overlays"] if o.get("imagen") == "logo"]
        self.assertEqual(sorted(anchos), [200, 400])               # 1150 -> 400 nativos; escala 2 -> 200
        self.assertEqual(g["proyecto"]["marca_agua"]["ancho"], 400)
        self.assertTrue(any("nunca se agranda" in c for c in cambios))

    def test_sonidos_del_final_y_fundidos(self):
        p = self.plan(negro=0, logo_t=6.0)                         # 8.5 s; el logo cae en 6
        p["sfx"] += [{"archivo": "C:/sfx/victoria_8bit.wav", "t": 7.5},
                     {"archivo": "C:/sfx/latido.wav", "t": 3.0},
                     {"archivo": "C:/sfx/logo_landing.wav", "t": 6.0},     # «landing» no es «ding»
                     {"archivo": "C:/sfx/campanita.wav", "t": 2.0},        # campanita lejos del final: se queda
                     {"tipo": "riser", "t": 6.5}, {"tipo": "whoosh", "t": 5.8}]
        p["proyecto"]["fundido_salida"] = 1.3
        p["mezcla"] = {"fundido_salida": 2.5, "lufs": -14}
        g, _ = self.gusto(p)
        nombres = [os.path.basename(s.get("archivo", "")) or s.get("tipo") for s in g["sfx"]]
        self.assertNotIn("victoria_8bit.wav", nombres)
        self.assertNotIn("latido.wav", nombres)
        self.assertIn("logo_landing.wav", nombres)
        self.assertIn("campanita.wav", nombres)
        self.assertFalse(any(s.get("tipo") == "riser" for s in g["sfx"]))   # nada sube después del logo
        self.assertTrue(any(s.get("tipo") == "whoosh" and s["t"] == 5.8 for s in g["sfx"]))
        self.assertLessEqual(g["proyecto"]["fundido_salida"], G.APP_FUNDIDO_VIDEO)
        self.assertLessEqual(g["mezcla"]["fundido_salida"], G.APP_FUNDIDO_AUDIO)
        self.assertEqual(g["mezcla"]["lufs"], -14)

    def test_contorno_grueso(self):
        g, _ = self.gusto(self.plan(negro=0, logo_t=6.0))
        e = g["estilos"]["clave"]
        self.assertGreaterEqual(e["borde"], round(G.CONTORNO_APP * e["tamano"]))

    def test_idempotente(self):
        g, _ = self.gusto(self.plan(negro=2.0, medio=16), tipo_pieza="teaser")
        g2, c2 = self.gusto(g, tipo_pieza="teaser")
        self.assertEqual(g2, g)
        self.assertFalse([c for c in c2 if c.startswith("app:")])

    def test_kit_de_marca_sin_intro_ni_outro(self):
        intro = os.path.join(self.tmp, "intro.mp4")
        with open(intro, "wb") as fh:
            fh.write(b"x")
        kit = {"colores": {"acento": "#FF0055"}, "intro": {"ruta": intro, "dur": 1.0},
               "outro": {"ruta": intro, "dur": 1.0}}
        with mock.patch.object(G, "kit_de", lambda carpeta: kit):
            g, _ = aplicar_gusto(self.plan(negro=0, logo_t=6.0), None, {"tipo_video": "app"}, carpeta=self.tmp)
            g2, _ = aplicar_gusto(self.plan(negro=0, logo_t=6.0), None, {"tipo_video": "producto"}, carpeta=self.tmp)
        self.assertEqual(g["colores"]["acento"], "#FF0055")
        self.assertFalse(any(x.get("id") in ("auto_intro", "auto_outro") for x in g["timeline"]))
        self.assertTrue(any(x.get("id") == "auto_intro" for x in g2["timeline"]))   # los otros tipos, como antes

    def test_otros_tipos_no_cambian(self):
        for tipo in ("producto", "entrevista", "tutorial", "marketing"):
            with self.subTest(tipo=tipo):
                p = self.plan(negro=2.0, medio=16)
                g, cambios = aplicar_gusto(copy.deepcopy(p), None, {"tipo_video": tipo, "tipo_pieza": "teaser"})
                self.assertFalse([c for c in cambios if c.startswith("app:")])
                self.assertTrue(g["timeline"][0]["tomas"][0].get("negro"))      # el negro sigue ahí
                self.assertAlmostEqual(total_timeline(g), total_timeline(p), places=3)

    def test_es_teaser(self):
        self.assertTrue(es_teaser({}))
        self.assertTrue(es_teaser({"tipo_pieza": "teaser", "duracion_s": 30}))
        self.assertTrue(es_teaser({"tipo_pieza": "promo"}))
        self.assertFalse(es_teaser({"tipo_pieza": "promo", "duracion_s": 30}))
        self.assertFalse(es_teaser({"tipo_pieza": "trailer"}))
        self.assertFalse(es_teaser({"tipo_pieza": "presentacion", "notas": "un teaser largo"}))
        self.assertTrue(es_teaser({"duracion_s": 45, "notas": "es el teaser del lunes"}))
        self.assertFalse(es_teaser({"duracion_s": 60}))
        self.assertFalse(es_teaser({"objetivo_promo": "tutorial_corto"}))
        self.assertTrue(es_teaser({"duracion_s": 12}))


class TestFamiliaTeaserYClavesNuevas(Base):
    """Ronda 2: la familia teaser (también desde cero) lleva las reglas duras de la promo, y esas reglas entienden
    graficos, cues, luz, cuadro y audio_pro."""

    def desde_cero(self, durs=(1.2, 2.6, 2.6, 3.2, 2.6, 2.8), logo_t=12.2):
        """Teaser sin metraje como lo escribe plan_teaser.md: tomas negras + fondo + textos + logo de la Biblioteca."""
        tl = [{"id": f"g{i}", "tomas": [{"negro": True, "dur": d}]} for i, d in enumerate(durs)]
        total = round(sum(durs), 3)
        return {"formato": "deveyes/plan@1",
                "proyecto": {"ancho": 1080, "alto": 1920, "fps": 30, "duracion": total, "fundido_entrada": 0},
                "fuentes": {"logo": self.logo}, "timeline": tl, "cuadro": {"todas": True, "defectos": {"grano": 0.1}},
                "cues": [{"id": "c_gancho", "t": 0.0, "tipo": "golpe", "fuerza": 3},
                         {"id": "c_remate", "t": 9.6, "tipo": "remate", "fuerza": 3},
                         {"id": "c_logo", "t": logo_t, "tipo": "logo", "fuerza": 3}],
                "graficos": [{"id": "fondo", "elemento": "de.fondo_rayos@1.0.0", "t_in": 0, "t_out": "fin",
                              "plano": "fondo"},
                             {"id": "gancho", "elemento": "de.texto_slam@1.0.0", "t_in": 0, "dur": 1.2,
                              "plano": "texto", "params": {"texto": "¡YA!"}},
                             {"id": "remate", "elemento": "de.texto_slam@1.0.0", "t_in": 9.6, "dur": 2.0,
                              "plano": "texto", "params": {"texto": "¡LISTO!"}},
                             {"id": "logo", "elemento": "de.pieza_logo_final@1.0.0", "cue": "c_logo",
                              "dur": round(total - logo_t, 3), "plano": "delante", "params": {"logo": "logo"}}],
                "luz": {"eventos": [{"t": 0.1, "efecto": "flash", "fuerza": 2, "dur": 0.1},
                                    {"t": 9.6, "efecto": "flash", "fuerza": 3, "dur": 0.12}]},
                "audio_pro": {"sfx": {"bus": "auto"}}, "critico": {"vueltas": 2, "umbral": 8.0}}

    def test_desde_cero_no_se_quita_el_negro_ni_se_duplica_el_logo(self):
        p = self.desde_cero()
        for cuest in ({"tipo_video": "marketing", "familia": "teaser"}, {"tipo_video": "app"}):
            with self.subTest(cuest=cuest):
                g, cambios = aplicar_gusto(copy.deepcopy(p), None, cuest)
                self.assertAlmostEqual(total_timeline(g), 15.0, places=3)         # el negro con gráficos ES el video
                self.assertFalse(any(isinstance(o, dict) and o.get("imagen") == "logo"
                                     for o in g.get("overlays") or []))           # el logo de graficos cuenta
                self.assertFalse(any(isinstance(s, dict) and s.get("t", 1) <= 0.12 for s in g.get("sfx") or []))
                self.assertIn("campanita", g["audio_pro"]["sfx"]["prohibidos_al_final"])
                self.assertEqual(g["proyecto"]["fundido_entrada"], 0)

    def test_marketing_sin_metraje_es_teaser(self):
        """Sin videos ni fotos (solo el logo), marketing cae en la familia teaser y recibe las reglas duras."""
        an = {"medios": [{"id": "logo", "tipo": "imagen", "ruta": self.logo}]}
        g, cambios = aplicar_gusto(self.desde_cero(durs=(1.2, 2.6, 2.6, 3.2, 2.6, 5.8), logo_t=12.2), an,
                                   {"tipo_video": "marketing", "logo": self.logo})
        self.assertTrue(any(c.startswith("app:") for c in cambios))
        self.assertLessEqual(total_timeline(g), 15.0 + 1e-6)

    def test_teaser_largo_recorre_graficos_cues_y_luz(self):
        p = self.desde_cero(durs=(1.2, 2.6, 2.6, 6.2, 2.6, 2.8), logo_t=15.2)   # 18 s: sobran 3 s del medio
        for x in [c for c in p["cues"] if c["id"] == "c_remate"] + [p["luz"]["eventos"][1]]:
            x["t"] = 13.6                                           # el remate, en los 2 s antes del cierre
        p["graficos"][2]["t_in"] = 13.6
        p["cues"].append({"id": "c_medio", "t": 11.0, "tipo": "golpe"})   # cae en lo que se quita
        g, cambios = aplicar_gusto(p, None, {"tipo_video": "producto", "familia": "teaser"})
        self.assertLessEqual(total_timeline(g), 15.0 + 1e-6)
        cues = {c["id"]: c["t"] for c in g["cues"]}
        self.assertEqual(cues["c_gancho"], 0.0)                     # el gancho no se toca
        self.assertNotIn("c_medio", cues)                           # lo quitado se va
        self.assertAlmostEqual(cues["c_logo"], 12.2, places=2)      # lo de después se recorre
        self.assertAlmostEqual(cues["c_remate"], 10.6, places=2)
        self.assertAlmostEqual(g["graficos"][2]["t_in"], 10.6, places=2)
        self.assertAlmostEqual(g["luz"]["eventos"][1]["t"], 10.6, places=2)
        self.assertEqual(g["graficos"][0]["t_out"], "fin")
        self.assertTrue(any("recortado" in c for c in cambios))

    def test_firma_larga_en_graficos_se_recorta(self):
        g, cambios = aplicar_gusto(self.desde_cero(durs=(1.2, 2.6, 2.6, 3.2, 2.6, 1.8), logo_t=10.0), None,
                                   {"tipo_video": "app"})               # logo en 10.0 de 14.0 s: firma de 4 s
        self.assertAlmostEqual(total_timeline(g), 12.5, places=3)       # 10.0 + 2.5
        self.assertTrue(any("cierre recortado" in c for c in cambios))

    def test_negro_inicial_sin_graficos_si_se_quita(self):
        p = self.plan(negro=2.0, medio=4, logo_t=None)
        p["graficos"] = [{"id": "t", "elemento": "de.texto_slam@1.0.0", "t_in": 3.0, "dur": 1.0, "plano": "texto",
                          "params": {"texto": "HOLA"}}]
        g, _ = aplicar_gusto(p, None, {"tipo_video": "app"})
        self.assertFalse(g["timeline"][0]["tomas"][0].get("negro"))
        self.assertAlmostEqual(g["graficos"][0]["t_in"], 1.0, places=3)  # el negro se quitó y el gráfico se recorrió

    def test_cuadro_no_recibe_crash_zoom(self):
        p = self.plan(negro=0, medio=4, logo_t=6.0)
        p["cuadro"] = {"todas": True, "defectos": {"camara": {"modo": "sujeto", "sujeto": "acciones"}}}
        g, _ = aplicar_gusto(p, None, {"tipo_video": "app"})
        self.assertNotIn("efectos", g["timeline"][0]["tomas"][0])       # la cámara la manda cuadro.camara
        g2, _ = aplicar_gusto(self.plan(negro=0, medio=4, logo_t=6.0), None, {"tipo_video": "app"})
        self.assertIn("efectos", g2["timeline"][0]["tomas"][0])         # sin cuadro, como antes

    def test_familias_nuevas_sin_reglas_de_app(self):
        for fam in ("entrevista", "reel", "evento", "producto", "tutorial", "explicativo", "anuncio"):
            with self.subTest(familia=fam):
                p = self.plan(negro=2.0, medio=16)
                g, cambios = aplicar_gusto(copy.deepcopy(p), None, {"tipo_video": "otro", "familia": fam})
                self.assertFalse([c for c in cambios if c.startswith("app:")])
                self.assertAlmostEqual(total_timeline(g), total_timeline(p), places=3)


@unittest.skipUnless(shutil.which("ffmpeg"), "sin ffmpeg")
class TestValidaConMotor(Base):
    """El plan recortado por las reglas sigue siendo válido para el motor (schema + efectos) y para el análisis."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.va, cls.vb = os.path.join(cls.tmp, "a.mp4"), os.path.join(cls.tmp, "b.mp4")
        for v in (cls.va, cls.vb):
            _ff("-f", "lavfi", "-i", "testsrc2=s=160x90:r=10:d=200", "-c:v", "libx264", "-preset", "ultrafast", v)
        cls.mus = os.path.join(cls.tmp, "m.wav")
        _ff("-f", "lavfi", "-i", "anullsrc=r=22050:cl=mono", "-t", "1", cls.mus)

    def test_valida(self):
        from videostudio.pipeline.integracion import preparar_plan, validar_todo

        def segs(p):
            return [{"id": f"{p}#{i:03d}", "t0": i * 6.0, "t1": i * 6.0 + 5.9, "punt": 0.8, "mov": 0.5,
                     "pico": i * 6.0 + 2.0} for i in range(33)]
        an = {"medios": [
            {"id": "A", "tipo": "video", "ruta": self.va, "nombre": "a.mp4", "dur": 200.0,
             "analisis": {"segmentos": segs("A"), "muertos": [], "w": 160, "h": 90, "dur": 200.0, "crop": None}},
            {"id": "B", "tipo": "video", "ruta": self.vb, "nombre": "b.mp4", "dur": 200.0,
             "analisis": {"segmentos": segs("B"), "muertos": [], "w": 160, "h": 90, "dur": 200.0, "crop": None}},
            {"id": "M1", "tipo": "audio", "ruta": self.mus, "nombre": "m.wav", "dur": 180.0,
             "analisis": {"bpm": 120.0, "primer_beat": 0.05, "primer_downbeat": 0.05, "beats_por_compas": 4,
                          "dur": 180.0, "compas_s": 2.0, "secciones": [], "golpes": [], "silencios": []}}]}
        cu = {"tipo_video": "app", "tipo_pieza": "teaser", "formato": "9:16", "nombre": "Mi App", "logo": self.logo}
        p = self.plan(negro=2.0, medio=16, cierre=4.0)
        del p["fuentes"]                                          # como la IA: las fuentes las pone la app
        p, _ = preparar_plan(p, an, cu)
        g, _ = aplicar_gusto(p, an, cu)
        self.assertLessEqual(total_timeline(g), 15.0 + 1e-6)
        errores, _avisos = validar_todo(g, an, cu, self.tmp)
        self.assertEqual(errores, [])


if __name__ == "__main__":
    unittest.main()
