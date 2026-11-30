# -*- coding: utf-8 -*-
"""Pruebas de la elección de tomas: python -m unittest videostudio.voces.tests.test_tomas
Sin red y sin whisper: las tomas son señales sintéticas (numpy) y el «oído» es un transcriptor falso que responde
según la duración de la voz de cada toma. ffmpeg sí se usa (recorte de silencios y loudnorm)."""
from __future__ import annotations

import os
import shutil
import tempfile
import unittest
import uuid
from unittest import mock

import numpy as np

TMP = tempfile.mkdtemp(prefix="deveyes_tomas_test_")
os.environ["DEVEYES_PERFILES_DIR"] = os.path.join(TMP, "perfiles")
os.environ["DEVEYES_CACHE_VOCES"] = os.path.join(TMP, "cache")
os.environ["DEVEYES_CONFIG"] = os.path.join(TMP, "ajustes", "config.json")
os.environ["DEVEYES_FISH_RESPALDO"] = ""
os.environ["DEVEYES_VOCES_PRUEBA"] = "1"
os.environ.pop("DEVEYES_FISH_KEY", None)

from videostudio.voces import tomas as T  # noqa: E402
from videostudio.voces.util import VocesError, leer_wav  # noqa: E402

SR = 44100


def voz_sintetica(dur=1.0, sr=SR, f0=(190.0, 300.0), antes=0.4, despues=0.4, cortada=False, hueco=None, pico=0.5):
    """Señal parecida a voz: armónicos con el tono subiendo y sílabas (4 por segundo), con silencio antes y después.
    cortada=True: termina de golpe en plena sílaba (sin cola). hueco=s: silencio a la mitad."""
    t = np.arange(int(dur * sr)) / sr
    f = np.linspace(f0[0], f0[1], len(t))
    fase = 2 * np.pi * np.cumsum(f) / sr
    x = sum(np.sin(k * fase) / k for k in range(1, 10)) * (0.6 + 0.4 * np.sin(2 * np.pi * 4 * t))
    x *= np.minimum(1, t / 0.01)
    if not cortada:
        x *= np.minimum(1, (t[-1] - t) / 0.06)
    x = pico * x / np.max(np.abs(x))
    if hueco:
        m = len(x) // 2
        x = np.concatenate([x[:m] * np.minimum(1, (t[m - 1] - t[:m]) / 0.02), np.zeros(int(hueco * sr)),
                            x[m:] * np.minimum(1, (t[m:] - t[m]) / 0.02)])
    ruido = lambda s: 1e-4 * np.random.default_rng(1).standard_normal(int(s * sr))  # noqa: E731
    return np.concatenate([ruido(antes), x, ruido(0.0 if cortada else despues)]).astype(np.float32)


class FalsoGen:
    """generar(texto, velocidad) que devuelve, en orden, las señales de `specs`."""

    def __init__(self, specs, error=None):
        self.specs, self.error, self.llamadas = specs, error, []
        self.clave = "falso-" + uuid.uuid4().hex

    def __call__(self, texto, velocidad):
        self.llamadas.append((texto, velocidad))
        if self.error:
            raise VocesError(self.error)
        return voz_sintetica(**self.specs[(len(self.llamadas) - 1) % len(self.specs)]), SR


class FalsoOido:
    """Transcriptor falso: elige el texto «oído» por la duración de la voz de la toma. Con palabras=True reparte las
    palabras a lo largo del audio."""

    def __init__(self, por_dur):
        self.por_dur = por_dur          # [(dur_voz, texto_oido, logprob)]
        self.llamadas = []

    def __call__(self, x16, palabras=False):
        d = T.medir(x16, 16000)["dur"]
        _, texto, lp = min(self.por_dur, key=lambda e: abs(e[0] - d))
        self.llamadas.append((round(d, 2), palabras))
        ws = []
        if palabras:
            w = texto.split()
            total = len(x16) / 16000
            ws = [[p, round(i * total / len(w), 3), round((i + 1) * total / len(w), 3)] for i, p in enumerate(w)]
        return {"texto": texto, "logprob": lp, "palabras": ws}


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def carpeta():
    return tempfile.mkdtemp(dir=TMP)


class TestTexto(unittest.TestCase):
    def test_formas_y_parecido(self):
        f = T.formas_objetivo("[excited] ¡Atrápalo en TV Foco!", {"TV Foco": "te ve foco"})
        self.assertIn(["atrapalo", "en", "tv", "foco"], f)
        self.assertIn(["atrapalo", "en", "te", "ve", "foco"], f)
        self.assertGreaterEqual(T.parecido("Atrápalo en te ve foco.", f), 0.99)
        self.assertLess(T.parecido("Atrápalo en Teme Cheque Foco", f), 0.85)
        # siglas deletreadas aunque no se pase marca_fonetica
        self.assertGreaterEqual(T.parecido("Esto es pe ce", T.formas_objetivo("Esto es PC")), 0.99)
        self.assertEqual(T.limpiar_etiquetas("[excited] [shouting] ¡Aguas!"), "¡Aguas!")

    def test_alinear_guion(self):
        oidas = [["Atrápalo", 0.0, 0.5], ["en", 0.5, 0.6], ["te", 0.6, 0.8], ["ve", 0.8, 1.0], ["foco.", 1.0, 1.3]]
        p = T.alinear_guion("[excited] ¡Atrápalo en TV Foco!", oidas)
        self.assertEqual([w for w, _, _ in p], ["¡Atrápalo", "en", "TV", "Foco!"])
        self.assertEqual(p[2][1:], [0.6, 1.0])
        self.assertEqual(p[3][1:], [1.0, 1.3])
        # una palabra que whisper no oyó se mete en el hueco entre sus vecinas
        p = T.alinear_guion("uno dos tres", [["uno", 0.0, 0.3], ["tres", 0.7, 1.0]])
        self.assertEqual(p[1][1:], [0.3, 0.7])


class TestMedir(unittest.TestCase):
    def test_cola_hueco_y_duracion(self):
        x = T.remuestrear(voz_sintetica(1.0), SR, 16000)
        m = T.medir(x, 16000)
        self.assertAlmostEqual(m["dur"], 1.0, delta=0.06)
        self.assertLess(m["cola_db"], T.COLA_MAX_DB)
        self.assertLess(m["hueco"], 0.1)
        m = T.medir(T.remuestrear(voz_sintetica(1.0, cortada=True), SR, 16000), 16000)
        self.assertGreaterEqual(m["cola_db"], T.COLA_MAX_DB)
        m = T.medir(T.remuestrear(voz_sintetica(1.0, hueco=0.6), SR, 16000), 16000)
        self.assertAlmostEqual(m["hueco"], 0.6, delta=0.06)

    def test_tono(self):
        try:
            import librosa  # noqa: F401
        except ImportError:
            self.skipTest("sin librosa")
        sube = T.tono_st(T.remuestrear(voz_sintetica(1.2, f0=(160.0, 320.0)), SR, 16000))
        plano = T.tono_st(T.remuestrear(voz_sintetica(1.2, f0=(220.0, 220.0)), SR, 16000))
        self.assertGreater(sube, T.TONO_MIN_ST)
        self.assertLess(plano, T.TONO_MIN_ST)


class TestEleccion(unittest.TestCase):
    TEXTO = "[excited] ¡Atrápalo en TV Foco!"
    MARCA = {"TV Foco": "te ve foco"}

    def test_elige_la_que_se_entiende_y_limpia(self):
        gen = FalsoGen([{"dur": 1.0}, {"dur": 1.3}, {"dur": 1.6, "cortada": True}])
        oido = FalsoOido([(1.0, "Excited. Atrápalo en Teme Cheque Foco.", -0.2),      # lee la etiqueta y dice mal la marca
                          (1.3, "¡Atrápalo en te ve foco!", -0.4),          # buena (forma fonética)
                          (1.6, "¡Atrápalo en TV Foco!", -0.1)])              # se entiende, pero corta la última sílaba
        r = T.mejores_tomas(self.TEXTO, gen, n=3, marca_fonetica=self.MARCA, transcriptor=oido, tono=False,
                            carpeta=carpeta())
        self.assertEqual(len(gen.llamadas), 3)
        self.assertEqual([v for _, v in gen.llamadas], [1.0, 1.1, 1.0])         # 1 redacción × 2 velocidades
        self.assertEqual(r["validas"], 1)
        self.assertEqual(r["elegida"]["oido"], "¡Atrápalo en te ve foco!")
        self.assertEqual(r["velocidad"], 1.1)
        f = {t["oido"]: t["fallas"] for t in r["tomas"]}
        self.assertIn("leyo_etiqueta", f["Excited. Atrápalo en Teme Cheque Foco."])
        self.assertIn("no_se_entiende", f["Excited. Atrápalo en Teme Cheque Foco."])
        self.assertEqual(f["¡Atrápalo en TV Foco!"], ["cola_cortada"])
        self.assertIsNone(r["aviso"])
        self.assertEqual(r["criterio"], "whisper")
        # salida: 48 kHz, sin el silencio de 0.4 s (quedan 60–80 ms de aire) y a −16 LUFS
        y, sr = leer_wav(r["ruta"])
        self.assertEqual(sr, 48000)
        self.assertGreater(r["dur"], 1.3)
        self.assertLess(r["dur"], 1.3 + 0.2)
        inicio = np.flatnonzero(np.abs(y) > 10 ** (-50 / 20))[0] / sr
        self.assertLess(inicio, 0.1)
        self.assertIsNotNone(r["lufs"])
        self.assertAlmostEqual(r["lufs"], -16.0, delta=1.0)
        # palabras para amarrar los textos en pantalla
        self.assertEqual([w for w, _, _ in r["palabras"]], ["¡Atrápalo", "en", "te", "ve", "foco!"])
        self.assertEqual([w for w, _, _ in r["palabras_guion"]], ["¡Atrápalo", "en", "TV", "Foco!"])
        ts = [x for _, a, b in r["palabras_guion"] for x in (a, b)]
        self.assertEqual(ts, sorted(ts))
        self.assertTrue(oido.llamadas[-1][1])                                    # la final se oyó con palabras
        self.assertTrue(os.path.isfile(os.path.join(r["carpeta"], "tomas.json")))

    def test_hueco_del_video(self):
        gen = FalsoGen([{"dur": 1.6}, {"dur": 0.9}])
        oido = FalsoOido([(1.6, "¡Atrápalo en TV Foco!", -0.05), (0.9, "¡Atrápalo en TV Foco!", -0.6)])
        r = T.mejores_tomas(self.TEXTO, gen, n=2, hueco_s=1.2, transcriptor=oido, tono=False, carpeta=carpeta())
        self.assertAlmostEqual(r["elegida"]["dur"], 0.9, delta=0.06)            # la otra suena mejor pero no cabe
        self.assertIn("no_cabe", next(t for t in r["tomas"] if t["dur"] > 1.2)["fallas"])

    def test_entonacion_y_redacciones(self):
        gen = FalsoGen([{"dur": 1.0}, {"dur": 1.4}])
        oido = FalsoOido([(1.0, "¿Se lo queda?", -0.1), (1.4, "¡Se lo queda!", -0.3)])
        r = T.mejores_tomas("[shouting] ¡Se lo queda!", gen, n=2, velocidades=(1.0,),
                            redacciones=["[excited] [shouting] ¡Se lo queda!"], transcriptor=oido, tono=False,
                            carpeta=carpeta())
        self.assertEqual([t for t, _ in gen.llamadas], ["[shouting] ¡Se lo queda!", "[excited] [shouting] ¡Se lo queda!"])
        self.assertEqual(r["elegida"]["oido"], "¡Se lo queda!")
        self.assertEqual(r["texto_motor"], "[excited] [shouting] ¡Se lo queda!")
        self.assertEqual(r["texto"], "¡Se lo queda!")

    def test_ninguna_valida_usa_la_menos_mala(self):
        gen = FalsoGen([{"dur": 1.0, "cortada": True}, {"dur": 1.4, "hueco": 0.6}])
        oido = FalsoOido([(1.0, "Atrápalo en TV Foco", -0.2), (2.0, "nada que ver", -0.2)])
        r = T.mejores_tomas(self.TEXTO, gen, n=2, transcriptor=oido, tono=False, carpeta=carpeta())
        self.assertEqual(r["validas"], 0)
        self.assertEqual(r["elegida"]["fallas"], ["cola_cortada"])
        self.assertIn("Ninguna toma", r["aviso"])

    def test_sin_whisper_por_duracion_y_nivel(self):
        gen = FalsoGen([{"dur": 1.0, "pico": 0.05}, {"dur": 1.0, "pico": 0.5}, {"dur": 1.8}])
        r = T.mejores_tomas("Hola, esto es una prueba.", gen, n=3, hueco_s=1.5, transcriptor=None, tono=False,
                            carpeta=carpeta())
        self.assertEqual(r["criterio"], "duracion_y_nivel")
        self.assertIn("faster-whisper", r["aviso"])
        self.assertEqual(r["tiempos"], "estimados")
        self.assertEqual(r["toma"], r["tomas"][1]["toma"])                      # la de más nivel que sí cabe
        self.assertEqual([w for w, _, _ in r["palabras"]], ["Hola,", "esto", "es", "una", "prueba."])

    def test_cache_de_tomas(self):
        d = carpeta()
        gen = FalsoGen([{"dur": 1.0}, {"dur": 1.2}])
        oido = FalsoOido([(1.0, "Hola a todos", -0.2), (1.2, "Hola a todos", -0.3)])
        T.mejores_tomas("Hola a todos", gen, n=2, transcriptor=oido, tono=False, carpeta=d)
        T.mejores_tomas("Hola a todos", gen, n=2, transcriptor=oido, tono=False, carpeta=d)
        self.assertEqual(len(gen.llamadas), 2)                                   # la segunda vez no se pide nada
        T.mejores_tomas("Hola a todos", gen, n=3, transcriptor=oido, tono=False, carpeta=d)
        self.assertEqual(len(gen.llamadas), 3)                                   # solo la que faltaba

    def test_generador_que_falla(self):
        gen = FalsoGen([{"dur": 1.0}], error="Fish Audio rechazó la llave (401)")
        with self.assertRaises(VocesError) as cm:
            T.mejores_tomas("Hola", gen, n=6, transcriptor=None, tono=False, carpeta=carpeta())
        self.assertEqual(len(gen.llamadas), 2)                                   # no insiste con las 6
        self.assertIn("401", str(cm.exception))
        with self.assertRaises(VocesError):
            T.mejores_tomas("[excited]", gen, transcriptor=None)


class TestConPerfil(unittest.TestCase):
    """voz_con_tomas con el motor sintético «prueba» (sin red): mismo formato que voces.voz y servible por la API."""

    def test_voz_con_tomas_y_api(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from videostudio.voces.api import router
        from videostudio.voces.nucleo import resultado
        voz = {"motor": "prueba", "voz": "grave"}
        r = T.voz_con_tomas("Hola, somos el equipo.", voz, n=2, transcriptor=None)
        self.assertFalse(r["desde_cache"])
        self.assertEqual([p["texto"] for p in r["palabras"]], ["Hola,", "somos", "el", "equipo."])
        self.assertEqual(r["sr"], 48000)
        self.assertEqual(r["tomas"]["total"], 2)
        self.assertEqual(resultado(r["id"])["texto"], "Hola, somos el equipo.")
        self.assertTrue(os.path.isfile(r["ruta"] + ".procedencia.json"))
        self.assertTrue(T.voz_con_tomas("Hola, somos el equipo.", voz, n=2, transcriptor=None)["desde_cache"])
        app = FastAPI()
        app.include_router(router)
        c = TestClient(app)
        with mock.patch.object(T, "transcriptor_whisper", lambda modelo="small": None):
            j = c.post("/api/voces/tomas", json={"texto": "Otra frase de prueba.", "voz": voz, "n": 2}).json()
        self.assertEqual(c.get(j["url"]).content[:4], b"RIFF")
        self.assertEqual(j["tomas"]["criterio"], "duracion_y_nivel")
        self.assertEqual(c.post("/api/voces/tomas", json={"texto": "", "voz": voz}).status_code, 400)


if __name__ == "__main__":
    unittest.main()
