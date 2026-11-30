# -*- coding: utf-8 -*-
"""Perfiles de análisis por tipo de video: línea de tiempo (CLIP simulado + OCR), tramos, segmentos anotados,
mapa compacto, voz (muletillas, silencios, frases), ambiente (aplausos) y caché de etapas. Sin modelos reales
salvo las pruebas marcadas (OCR y CLIP), que se saltan si no están instalados."""
from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import tempfile
import unittest
import wave
from unittest import mock

import numpy as np

from videostudio.analysis import compactar, a_texto, tokens_aprox
from videostudio.analysis.perfiles import CHIPS, FAMILIAS, PERFILES, familia_de, hay_metraje, perfil_de, plantilla_de
from videostudio.analysis.perfiles.base import normalizar


def _txt_ortogonal(grupos):
    """Embedding de texto de la etiqueta k = e_k (así un cuadro e_k es 'la etiqueta k' con p≈1)."""
    return np.eye(len(grupos), 16, dtype=np.float32)


class TestRegistro(unittest.TestCase):
    def test_perfiles_y_legado(self):
        self.assertEqual([c for c, _ in CHIPS], ["videojuego", "marketing", "app", "producto", "entrevista",
                                                 "tutorial", "educativo", "evento", "ejecutiva", "entretenimiento",
                                                 "memes", "redes", "otro"])
        self.assertEqual(plantilla_de("educativo"), "explicativo")         # ronda 2: una plantilla por familia
        self.assertTrue(perfil_de("memes").preguntas and perfil_de("marketing").preguntas)
        self.assertEqual(perfil_de("epico").id, "videojuego")
        self.assertEqual(perfil_de("ejecutivo").id, "ejecutiva")
        self.assertIsNone(perfil_de(None))
        self.assertEqual(plantilla_de("videojuego"), "epico")
        self.assertEqual(plantilla_de("entrevista"), "entrevista")
        self.assertEqual(plantilla_de("comercial"), "comercial")
        self.assertEqual({p: plantilla_de(p) for p in ("producto", "tutorial", "evento", "ejecutiva", "entretenimiento",
                                                         "memes", "redes", "marketing", "otro")},
                         {"producto": "producto", "tutorial": "tutorial", "evento": "evento", "ejecutiva": "ejecutivo",
                          "entretenimiento": "reel", "memes": "anuncio", "redes": "reel", "marketing": "comercial",
                          "otro": "comercial"})
        self.assertEqual(plantilla_de("app"), "app")                  # promo de app: plantilla propia (no épica)
        self.assertEqual(plantilla_de("raro"), "epico")
        # toda plantilla de perfil existe como plantilla del plan (brain/prompts/plan_<x>.md, con sus marcadores)
        from videostudio.brain.planificador import DIR_PROMPTS, PLANTILLAS
        for p in PERFILES.values():   # interfaz común
            self.assertTrue(p.etapas and p.etiquetas and p.chip and p.plantilla in PLANTILLAS, p.id)
            self.assertTrue(os.path.isfile(os.path.join(DIR_PROMPTS, PLANTILLAS[p.plantilla] + ".md")), p.id)
            self.assertTrue(any(e.clase == "evitar" for e in p.etiquetas))
            for r in p.reglas_ocr:
                self.assertIn(r.etiqueta, p.por_id)
        self.assertEqual(len({p.chip for p in PERFILES.values()}), len(PERFILES))   # chips distintos

    def test_familia_de(self):
        """Familia de plantilla: brief.familia manda; sin videos ni fotos, teaser (corto) o explicativo (largo); si no,
        la del perfil. Toda familia tiene su plantilla del plan con sus marcadores."""
        from videostudio.brain.planificador import DIR_PROMPTS, PLANTILLAS
        self.assertEqual(set(FAMILIAS), set(PLANTILLAS))
        for f in FAMILIAS:
            ruta = os.path.join(DIR_PROMPTS, PLANTILLAS[f] + ".md")
            self.assertTrue(os.path.isfile(ruta), f)
        con_video = {"medios": [{"id": "A", "tipo": "video", "ruta": "C:/v/a.mp4"}]}
        sin_nada = {"medios": [{"id": "M1", "tipo": "audio", "ruta": "C:/m/m.wav"},
                               {"id": "logo", "tipo": "imagen", "ruta": "C:/l/logo.png"}]}
        self.assertEqual(familia_de({"tipo_video": "entrevista"}, con_video), "entrevista")
        self.assertEqual(familia_de({"tipo_video": "entrevista"}), "entrevista")             # sin análisis: el perfil
        self.assertEqual(familia_de({"tipo_video": "marketing"}, sin_nada), "teaser")         # desde cero, corto
        self.assertEqual(familia_de({"tipo_video": "marketing", "duracion_s": 15}, sin_nada), "teaser")
        self.assertEqual(familia_de({"tipo_video": "educativo", "duracion_s": 60}, sin_nada), "explicativo")
        self.assertEqual(familia_de({"tipo_video": "memes", "duracion_s": 60}, sin_nada), "explicativo")
        self.assertEqual(familia_de({"tipo_video": "videojuego"}, sin_nada), "epico")         # no necesita metraje
        self.assertEqual(familia_de({"tipo_video": "app"}, sin_nada), "app")
        self.assertEqual(familia_de({"tipo_video": "producto", "familia": "teaser"}, con_video), "teaser")
        self.assertEqual(familia_de({"tipo_video": "producto", "familia": "raro"}, con_video), "producto")
        self.assertEqual(familia_de({"tipo_video": "comercial"}, {"v": "de-analisis-llm/1", "videos": [{"id": "A"}]}),
                         "comercial")
        # una foto de producto cuenta como metraje; el logo (por id, rol o ruta del brief) no
        self.assertTrue(hay_metraje({"medios": [{"id": "img1", "tipo": "imagen", "ruta": "C:/x/p.png"}]}))
        self.assertFalse(hay_metraje({"medios": [{"id": "img1", "tipo": "imagen", "ruta": "C:/x/l.png"}]},
                                     {"logo": "C:/x/l.png"}))
        self.assertTrue(hay_metraje(None))

    def test_perfil_app(self):
        """Grabaciones de pantalla de un programa: OCR + cursor, pantallas fijas útiles; evita cargas, vacías y
        errores (por CLIP y por OCR); los avisos tipo toast solo valen alrededor de la lectura."""
        p = perfil_de("app")
        self.assertEqual(p.id, "app")
        self.assertTrue({"vision", "ocr", "cursor"} <= set(p.etapas))
        self.assertTrue(p.estatico_util)
        self.assertIn("cursor", p.extras)
        self.assertTrue(p.preguntas and any("url_programa" in q for q in p.preguntas))
        evitar = {e.id for e in p.etiquetas if e.clase == "evitar"}
        self.assertTrue({"pantalla de carga", "pantalla vacía", "error o página caída"} <= evitar)
        self.assertEqual(p.evento_ocr([["Cargando...", .9, .05, .5, .5]]), "pantalla de carga")
        self.assertEqual(p.evento_ocr([["404", .9, .2, .5, .4], ["Página no encontrada", .9, .05, .5, .6]]),
                         "error o página caída")
        # un campo "Contraseña" suelto no basta para decir que es el inicio de sesión; con el correo sí
        self.assertIsNone(p.evento_ocr([["Contraseña", .9, .03, .5, .5]]))
        self.assertEqual(p.evento_ocr([["Correo electrónico", .9, .03, .5, .4], ["Contraseña", .9, .03, .5, .5]]),
                         "formulario o inicio de sesión")
        self.assertEqual(p.evento_ocr([["¡Cambios guardados!", .9, .03, .5, .9]]), "notificación o aviso")
        self.assertIsNone(p.evento_ocr([["¡Cambios guardados!", .9, .03, .5, .9]], dist=3.0))   # momentáneo
        self.assertEqual(p.evento_ocr([["Empieza gratis", .9, .04, .5, .7]]), "botón o llamado a la acción")
        self.assertIsNone(p.evento_ocr([["Ventas de la semana", .9, .04, .5, .1]]))

    def test_normalizar_ocr(self):
        self.assertEqual(normalizar("¡Nivel 3-1!"), "NIVEL31")
        p = perfil_de("videojuego")
        self.assertEqual(p.evento_ocr([["ELIGE UNO", .9, .06, .5, .1]]), "abrir sobre o cartas")
        self.assertEqual(p.evento_ocr([["NIUEL TERMINADO", .9, .05, .5, .3], ["SOBRE", .9, .04, .2, .5]]),
                         "nivel completado")
        self.assertEqual(p.evento_ocr([["SALTAR EN 10", .9, .03, .9, .9]]), "anuncio o video real")
        # el HUD pequeño "NIVEL 1-7" no es inicio de nivel; el título grande sí
        self.assertIsNone(p.evento_ocr([["NIVEL 1-7", .9, .03, .1, .05]]))
        self.assertEqual(p.evento_ocr([["NIUEL 1-7", .9, .08, .5, .5]]), "inicio de nivel")
        # decorar pide 2 pistas: un botón "DECORAR"/"QUITAR" suelto no basta
        self.assertIsNone(p.evento_ocr([["QUITAR", .9, .04, .8, .5]]))
        self.assertEqual(p.evento_ocr([["CUARTO", .9, .04, .2, .1], ["DESHACER", .9, .04, .6, .1]]), "decorar casa")


class TestMapa(unittest.TestCase):
    """Video simulado de 60 s: 0-20 saltando, 20-30 anuncio, 30-42 sobres (+OCR), 42-60 saltando."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="deveyes_perf_")
        p = perfil_de("videojuego")
        self.p = p
        ids = [e.id for e in p.etiquetas if e.prompts]
        orden = ["personaje saltando"] * 20 + ["anuncio o video real"] * 10 + ["abrir sobre o cartas"] * 12 \
            + ["personaje saltando"] * 18
        emb = np.zeros((60, 16), np.float16)
        for i, e in enumerate(orden):
            emb[i, ids.index(e)] = 1
        emb[25, :] = 0
        emb[25, ids.index("menú")] = 1          # parpadeo de 1 s dentro del anuncio: lo quita la moda
        f = os.path.join(self.tmp, "emb.npy")
        np.save(f, emb)
        self.cont = {"etapas": {"vision": {"emb": f, "fps": 1.0, "n": 60},
                                "ocr": {"fps": 1.0, "n": 60, "muestras": [[31.0, [["ELIGE UNO", .95, .06, .5, .1]]],
                                                                         [50.0, [["COMBO x7", .9, .06, .5, .1]]]]}}}
        segs = []
        for k, t in enumerate(range(0, 60, 5)):
            segs.append({"id": f"A#{k + 1:03d}", "t0": float(t), "t1": float(t + 5), "punt": 0.5, "mov": 0.5,
                         "pico": t + 2.0, "muerto": None, "nit": 0.5})
        self.medio = {"id": "A", "nombre": "juego.mp4", "tipo": "video", "dur": 60.0, "ruta": "x.mp4",
                      "analisis": {"dur": 60.0, "w": 1920, "h": 1080, "fps": 30, "segmentos": segs, "muertos": []}}
        self.pat = mock.patch("videostudio.analysis.etapas.vision.embeber_textos", _txt_ortogonal)
        self.pat.start()

    def tearDown(self):
        self.pat.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_tramos_lineas_y_segmentos(self):
        r = self.p.aplicar(self.medio, self.cont)
        lineas = r["lineas"]
        self.assertTrue(any(l.startswith("20-30 anuncio o video real") and l.endswith("EVITAR") for l in lineas), lineas)
        sob = next(l for l in lineas if "abrir sobre o cartas" in l)
        self.assertTrue(sob.startswith("30-42"), sob)
        self.assertIn("«ELIGE UNO»", sob)
        # el combo (contador del HUD) no parte el juego: queda como evidencia del tramo y como evento de la API
        self.assertRegex(lineas[-1], r"^42-60 personaje saltando \.\d\d «COMBO x7»$")
        self.assertNotIn("menú", " ".join(lineas))                          # parpadeo filtrado
        segs = {s["id"]: s for s in self.medio["analisis"]["segmentos"]}
        self.assertEqual(segs["A#005"]["evitar"], "anuncio o video real")    # 20-25
        self.assertLess(segs["A#005"]["punt"], 0.05)
        self.assertEqual(segs["A#007"]["etq"], "abrir sobre o cartas")       # 30-35
        self.assertGreater(segs["A#007"]["punt"], segs["A#001"]["punt"])     # contenido clave pesa más
        self.assertEqual(r["resumen"]["abrir sobre o cartas"], 1)

    def test_compacto_con_mapa(self):
        r = self.p.aplicar(self.medio, self.cont)
        self.medio["contenido"] = {"perfil": "videojuego", "lineas": r["lineas"], "tramos": r["tramos"]}
        comp = compactar({"medios": [self.medio]})
        v = comp["videos"][0]
        self.assertEqual(comp["perfil"], "videojuego")
        self.assertEqual(v["mapa"], r["lineas"])
        self.assertNotIn("A#005", [s[0] for s in v["seg"]])                 # los segmentos EVITAR no van
        self.assertIn("mapa=", comp["leyenda"])
        self.assertLess(tokens_aprox(json.dumps(v["mapa"], ensure_ascii=False)), 120)

    def test_estaticos_utiles_en_ejecutiva(self):
        self.medio["analisis"]["segmentos"][0]["muerto"] = "estatico"
        self.medio["analisis"]["muertos"] = [{"t0": 0, "t1": 5, "tipo": "estatico"}]
        perfil_de("ejecutiva").aplicar(self.medio, {"etapas": {}})
        s = self.medio["analisis"]["segmentos"][0]
        self.assertIsNone(s["muerto"])
        self.assertTrue(s["fija"])
        self.assertEqual(self.medio["analisis"]["muertos"], [])


class TestVoz(unittest.TestCase):
    def test_muletillas_silencios_frases(self):
        from videostudio.analysis.etapas.voz import mejores_frases, muletillas, silencios
        pal = [[0.5, 0.8, "Hola,"], [0.9, 1.2, "eh"], [1.5, 1.9, "bienvenidos"], [5.0, 5.3, "este"],
               [5.6, 6.0, "producto"], [6.1, 6.4, "es"], [6.5, 7.0, "increíble."]]
        mul = muletillas(pal)
        self.assertEqual([m[2] for m in mul], ["eh", "este"])
        sil = silencios(pal, 9.0, 0.7)
        self.assertEqual(sil, [[1.9, 5.0], [7.0, 9.0]])
        segs = [{"t0": 0.5, "t1": 1.9, "texto": "Hola, eh bienvenidos"},
                {"t0": 5.0, "t1": 11.0, "texto": "Este producto es increíble y lo usamos todos los días."}]
        fr = mejores_frases(segs, pal)
        self.assertEqual(len(fr), 1)
        self.assertTrue(fr[0][2].startswith("Este producto"))


class TestRegeneracion(unittest.TestCase):
    def test_mismo_nivel_dos_veces_es_regeneracion(self):
        from videostudio.analysis.perfiles.videojuego import regeneraciones

        def t(e, a, b, ocr=(), clase="accion"):
            return {"etq": e, "t0": a, "t1": b, "i0": a, "i1": b, "ocr": list(ocr), "clase": clase, "conf": .9}
        tr = [t("inicio de nivel", 14, 17, ["NIVEL 1-7"], "clave"), t("personaje saltando", 17, 20),
              t("inicio de nivel", 20, 22, ["NIUEL 1-7"], "clave"), t("personaje saltando", 22, 60),
              t("inicio de nivel", 60, 62, ["NIVEL 2-1"], "clave")]
        out = regeneraciones(tr)
        self.assertEqual([(r["etq"], r["t0"], r["t1"]) for r in out],
                         [("regeneración de nivel", 14, 26), ("personaje saltando", 26, 60), ("inicio de nivel", 60, 62)])


class TestEventos(unittest.TestCase):
    """API de disparadores para las reglas automáticas."""

    def setUp(self):
        pal = [[1.0, 1.3, "Hola"], [1.4, 1.6, "somos"], [1.7, 1.9, "te"], [2.0, 2.2, "ve,"], [2.3, 2.6, "Grupo"],
               [2.7, 3.0, "TV."], [8.0, 8.2, "TV"], [8.3, 8.5, "otra"], [8.6, 8.7, "eh"]]
        self.an = {"medios": [
            {"id": "A", "tipo": "video", "analisis": {"cortes": [5.0]},
             "contenido": {"tramos": [{"etq": "combo", "t0": 10, "t1": 12, "conf": .9, "clase": "clave", "fuente": "ocr"}],
                           "etapas": {"voz": {"palabras": pal, "segmentos": [{"t0": 1, "t1": 3, "texto": "Hola somos te ve"}],
                                              "muletillas": [[8.6, 8.7, "eh"]], "silencios": [[3.0, 8.0]]},
                                      "ocr": {"muestras": [[10.0, [["COMBO x7", .9, .06, .5, .1]]], [14.0, []]]},
                                      "ambiente": {"aplausos": [[20, 24]], "golpes": [[30.5, 18.0]], "picos": [[21, 9]]},
                                      "caras": {"cada": 2, "muestras": [[0, []], [2, [[.5, .4, .1, .3, .9]]],
                                                                        [4, [[.5, .4, .1, .3, .9]]], [6, []]]}}}},
            {"id": "M1", "tipo": "audio", "analisis": {"beats": [0.5, 1.0], "downbeats": [0.5]}}]}

    def test_eventos_por_tipo(self):
        from videostudio.analysis.eventos import TIPOS, eventos
        evs = eventos(self.an)
        tipos = {e["tipo"] for e in evs}
        nuevos = {"gesto", "cursor", "clic", "risa", "objeto"}      # etapas pose/cursor y CLIP: test_pendientes
        self.assertTrue(set(TIPOS) - nuevos <= tipos, set(TIPOS) - nuevos - tipos)
        p = eventos(self.an, ("persona",))
        self.assertEqual((p[0]["t0"], p[0]["t1"], p[0]["plano"]), (2.0, 6.0, "primer plano"))
        self.assertEqual(eventos(self.an, ("ocr",))[0]["t1"], 14.0)       # vale hasta la siguiente lectura
        self.assertEqual(len(eventos(self.an, ("beat",), "M1")), 2)

    def test_buscar(self):
        from videostudio.analysis.eventos import buscar
        h = buscar(self.an, {"tipo": "palabra", "valor": "TV", "variantes": ["te ve"], "min_sep": 0.5})
        self.assertEqual([x["t0"] for x in h], [1.7, 2.7, 8.0])            # multi-palabra, sin puntuación
        self.assertEqual(len(buscar(self.an, {"tipo": "palabra", "valor": "TV", "min_sep": 10})), 1)
        self.assertEqual(buscar(self.an, {"tipo": "ocr", "valor": "combo"})[0]["t0"], 10.0)
        self.assertEqual(buscar(self.an, {"tipo": "escena", "valor": "combo"})[0]["t1"], 12.0)
        self.assertEqual(buscar(self.an, {"tipo": "golpe"})[0]["t0"], 30.5)
        self.assertEqual(buscar(self.an, {"tipo": "gesto", "valor": "saltar"}), [])   # pendiente (pose)


def _wav(ruta, x, sr=16000):
    with wave.open(ruta, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())


class TestAmbiente(unittest.TestCase):
    def test_aplausos_y_picos(self):
        from videostudio.analysis.etapas.ambiente import analizar_ambiente
        sr = 16000
        rng = np.random.default_rng(1)
        t = np.arange(40 * sr) / sr
        x = 0.01 * np.sin(2 * math.pi * 220 * t)                      # fondo tonal bajo
        x[10 * sr:14 * sr] += 0.4 * rng.standard_normal(4 * sr)       # "aplausos": ruido ancho 10-14 s
        x[30 * sr:31 * sr] += 0.6 * np.sin(2 * math.pi * 120 * t[:sr])  # golpe tonal fuerte (pico, no aplauso)
        tmp = tempfile.mkdtemp(prefix="deveyes_amb_")
        try:
            f = os.path.join(tmp, "a.wav")
            _wav(f, x)
            r = analizar_ambiente(f, {"hop": 0.25})
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        self.assertTrue(any(a <= 11 and b >= 13 for a, b in r["aplausos"]), r)
        self.assertFalse(any(a >= 29 and b <= 32 for a, b in r["aplausos"]), r)
        self.assertTrue(any(9 <= p <= 15 for p, _ in r["picos"]) and any(29 <= p <= 32 for p, _ in r["picos"]), r)
        self.assertTrue(any(29.9 <= t <= 30.1 for t, _ in r["golpes"]), r["golpes"])   # golpe al inicio del tono


def _hay(mod):
    try:
        __import__(mod)
        return True
    except Exception:
        return False


@unittest.skipUnless(_hay("rapidocr_onnxruntime") and shutil.which("ffmpeg"), "sin rapidocr o ffmpeg")
class TestEtapasReales(unittest.TestCase):
    """Video sintético de 12 s: 0-6 s pantalla con 'NIVEL 3' grande, 6-12 s 'ELIGE UNO'. OCR real + caché."""

    @classmethod
    def setUpClass(cls):
        import cv2
        cls.tmp = tempfile.mkdtemp(prefix="deveyes_etapas_")
        cls.ruta = os.path.join(cls.tmp, "juego.mp4")
        vw = cv2.VideoWriter(os.path.join(cls.tmp, "raw.avi"), cv2.VideoWriter_fourcc(*"MJPG"), 10, (640, 360))
        for i in range(120):
            im = np.full((360, 640, 3), (60, 30, 20) if i < 60 else (20, 60, 90), np.uint8)
            cv2.putText(im, "NIVEL 3" if i < 60 else "ELIGE UNO", (120, 200), cv2.FONT_HERSHEY_SIMPLEX, 2.2,
                        (255, 255, 255), 5)
            cv2.circle(im, (50 + 4 * (i % 60), 300), 12, (0, 200, 255), -1)
            vw.write(im)
        vw.release()
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", os.path.join(cls.tmp, "raw.avi"), "-pix_fmt", "yuv420p",
                        cls.ruta], check=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_ocr_y_cache(self):
        from videostudio.analysis.etapas import analizar_contenido
        medio = {"id": "A", "ruta": self.ruta, "dur": 12.0, "meta": {"video": {"w": 640, "h": 360}},
                 "analisis": {"crop": None}}
        with mock.patch.dict(os.environ, {"DEVEYES_OCR": "rapidocr"}), \
                mock.patch("videostudio.analysis.etapas.vision.disponible", lambda: False):   # sin CLIP: OCR cada 2 s
            c1 = analizar_contenido(medio, ("ocr",), self.tmp, log=lambda *_: None)
            c2 = analizar_contenido(medio, ("ocr",), self.tmp, log=lambda *_: None)
        textos = " ".join(normalizar(t[0]) for _, ts in c1["etapas"]["ocr"]["muestras"] for t in ts)
        self.assertIn("NIVEL3", textos)
        self.assertIn("ELIGEUNO", textos)
        self.assertEqual(c2["desde_cache"], ["ocr"])
        self.assertEqual(c2["etapas"]["ocr"]["muestras"], c1["etapas"]["ocr"]["muestras"])
        ev = perfil_de("videojuego").evento_ocr(c1["etapas"]["ocr"]["muestras"][-1][1])
        self.assertEqual(ev, "abrir sobre o cartas")


if __name__ == "__main__":
    unittest.main()
