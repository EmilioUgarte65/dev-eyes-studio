# -*- coding: utf-8 -*-
"""Pruebas de voz con medios sintéticos (ffmpeg + numpy). ~20-40 s.

    python -W ignore -m unittest videostudio.voz.tests.test_voz

La separación con Demucs es lenta en CPU: solo corre con DEVEYES_TEST_DEMUCS=1.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest

import numpy as np
import soundfile as sf

TMP = tempfile.mkdtemp(prefix="deveyes_voz_test_")
os.environ["DEVEYES_CACHE_VOZ"] = os.path.join(TMP, "cache_voz")

from videostudio.voz import util  # noqa: E402

util.CACHE_VOZ = os.environ["DEVEYES_CACHE_VOZ"]

from videostudio.voz.sincro import correlacionar, sincronizar  # noqa: E402
from videostudio.voz.util import decodificar, fusionar, restar  # noqa: E402
from videostudio.voz.vad import detectar_voz  # noqa: E402

SR = 48000
FRASES = [[1.0, 2.6], [4.0, 5.2], [7.3, 9.0]]  # tramos de "voz" sintética
DUR = 10.0


def ffmpeg(*a):
    subprocess.run(["ffmpeg", "-hide_banner", "-v", "error", "-y", *map(str, a)], check=True)


def voz_sintetica(sr=SR, frases=FRASES, dur=DUR, semilla=0):
    """Pseudo-voz: armónicos de f0 variable (110-190 Hz) con formantes y sílabas a ~4 Hz."""
    rng = np.random.default_rng(semilla)
    t = np.arange(int(dur * sr)) / sr
    x = np.zeros_like(t)
    for a, b in frases:
        m = (t >= a) & (t < b)
        tt = t[m] - a
        f0 = 150 + 40 * np.sin(2 * np.pi * 0.7 * tt + rng.uniform(0, 6))
        fase = 2 * np.pi * np.cumsum(f0) / sr
        s = sum((1 / k) * np.sin(k * fase) * (1.6 if 3 <= k <= 6 else 1.0) * (1.3 if 12 <= k <= 16 else 1.0)
                for k in range(1, 25))
        silabas = 0.55 + 0.45 * np.abs(np.sin(np.pi * 4.2 * tt))
        env = np.minimum(1, np.minimum(tt, (b - a) - tt) / 0.02)
        x[m] = s * silabas * env
    return (0.25 * x / (np.abs(x).max() + 1e-9)).astype(np.float32)


def fondo_sintetico(sr=SR, dur=DUR, semilla=1):
    """'Juego': ruido rosa suave + tono de bajo (no voz)."""
    rng = np.random.default_rng(semilla)
    n = int(dur * sr)
    w = np.fft.irfft(np.fft.rfft(rng.normal(0, 1, n)) / np.sqrt(np.arange(n // 2 + 1) + 1), n)
    t = np.arange(n) / sr
    y = w / np.abs(w).max() * 0.05 + 0.03 * np.sin(2 * np.pi * 55 * t)
    return y.astype(np.float32)


def setUpModule():
    os.makedirs(TMP, exist_ok=True)
    v, f = voz_sintetica(), fondo_sintetico()
    sf.write(os.path.join(TMP, "voz.wav"), v, SR, subtype="FLOAT")
    sf.write(os.path.join(TMP, "fondo.wav"), f, SR, subtype="FLOAT")
    # video de 10 s con cuadro numerado (testsrc) y 2 pistas: 0 = juego, 1 = micro
    ffmpeg("-f", "lavfi", "-i", f"testsrc2=s=320x180:r=30:d={DUR}", "-i", os.path.join(TMP, "fondo.wav"),
           "-i", os.path.join(TMP, "voz.wav"), "-map", "0:v", "-map", "1:a", "-map", "2:a", "-c:v", "libx264",
           "-preset", "ultrafast", "-c:a", "aac", "-b:a", "192k", "-shortest", os.path.join(TMP, "dos_pistas.mp4"))
    # audio que arranca 0.5 s después que el video (start_time del stream de audio = 0.5)
    ffmpeg("-f", "lavfi", "-i", f"testsrc2=s=160x90:r=30:d={DUR}", "-itsoffset", "0.5", "-i",
           os.path.join(TMP, "voz.wav"), "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "ultrafast",
           "-c:a", "aac", os.path.join(TMP, "audio_tarde.mp4"))


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


class TestUtil(unittest.TestCase):
    def test_intervalos(self):
        self.assertEqual(fusionar([[0, 1], [1.2, 2], [5, 6]], 0.3), [[0, 2], [5, 6]])
        self.assertEqual(restar([[0, 10]], [[2, 3], [5, 6]]), [[0, 2], [3, 5], [6, 10]])


class TestVAD(unittest.TestCase):
    def _err(self, tr):
        self.assertEqual(len(tr), len(FRASES), tr)
        return max(max(abs(a - x), abs(b - y)) for (a, b), (x, y) in zip(tr, FRASES))

    def test_energia_limpia(self):
        x = decodificar(os.path.join(TMP, "voz.wav"), 16000, alinear=False)
        self.assertLess(self._err(detectar_voz(x, 16000, metodo="energia", pad=0)), 0.12)

    def test_energia_con_fondo(self):
        x = decodificar(os.path.join(TMP, "dos_pistas.mp4"), 16000, pista=1)
        x = x + decodificar(os.path.join(TMP, "dos_pistas.mp4"), 16000, pista=0) * 0.5
        self.assertLess(self._err(detectar_voz(x, 16000, metodo="energia", pad=0)), 0.15)

    def test_webrtc(self):
        try:
            import webrtcvad  # noqa: F401
        except ImportError:
            self.skipTest("webrtcvad no instalado")
        x = decodificar(os.path.join(TMP, "voz.wav"), 16000, alinear=False)
        self.assertLess(self._err(detectar_voz(x, 16000, metodo="webrtc", pad=0)), 0.15)

    def test_auto_no_falla(self):
        x = decodificar(os.path.join(TMP, "voz.wav"), 16000, alinear=False)
        tr, m = detectar_voz(x, 16000, devolver_metodo=True)
        self.assertIn(m, ("silero", "webrtc", "energia"))
        self.assertIsInstance(tr, list)


class TestPistasYSincro(unittest.TestCase):
    def test_listar_y_elegir(self):
        from videostudio.voz.pistas import elegir_pista_voz, listar_pistas, perfil_pistas
        self.assertEqual(len(listar_pistas(os.path.join(TMP, "dos_pistas.mp4"))), 2)
        pp = perfil_pistas(os.path.join(TMP, "dos_pistas.mp4"), metodo_vad="energia")
        el = elegir_pista_voz(pp)
        self.assertEqual(el["pista"], 1)
        self.assertFalse(el["separar"])

    def test_alineacion_audio_tardio(self):
        # el audio del contenedor empieza en 0.5 s: la voz decodificada debe quedar en frase+0.5
        x = decodificar(os.path.join(TMP, "audio_tarde.mp4"), 8000)
        ref = decodificar(os.path.join(TMP, "voz.wav"), 8000, alinear=False)
        r = correlacionar(x, ref, 8000, max_desfase=1.0)
        self.assertAlmostEqual(r["desfase_s"], 0.5, delta=0.002)

    def test_correlacion_exacta(self):
        v = voz_sintetica(8000)
        f = fondo_sintetico(8000)
        k = int(1.37 * 8000)
        ext = v[k:] + 0.2 * f[k:] + np.random.default_rng(3).normal(0, 0.003, len(v) - k).astype(np.float32)
        r = correlacionar(v + f, ext, 8000)
        self.assertAlmostEqual(r["desfase_s"], 1.37, delta=0.0005)
        self.assertGreater(r["confianza"], 1.5)

    def test_sincronizar_archivos(self):
        # externo en m4a a 44.1 kHz que empieza 0.8 s ANTES que el video (desfase -0.8)
        v = voz_sintetica()
        pre = voz_sintetica(frases=[[0.1, 0.6]], dur=0.8, semilla=5)
        ext = np.concatenate([pre, v]) + np.random.default_rng(2).normal(0, 0.002, len(v) + len(pre))
        sf.write(os.path.join(TMP, "ext.wav"), ext.astype(np.float32), SR, subtype="FLOAT")
        ffmpeg("-i", os.path.join(TMP, "ext.wav"), "-ar", 44100, "-c:a", "aac", os.path.join(TMP, "ext.m4a"))
        r = sincronizar(os.path.join(TMP, "dos_pistas.mp4"), os.path.join(TMP, "ext.m4a"), pista_video=1)
        self.assertAlmostEqual(r["desfase_ms"], -800, delta=1.0)


class TestLimpiar(unittest.TestCase):
    def test_afftdn_sin_retardo(self):
        from videostudio.voz.limpiar import limpiar_voz
        out = limpiar_voz(os.path.join(TMP, "voz.wav"), reduccion="afftdn", normalizar=True, pasa_altos=False)
        r = correlacionar(decodificar(out, 8000, alinear=False),
                          decodificar(os.path.join(TMP, "voz.wav"), 8000, alinear=False), 8000, max_desfase=0.2)
        self.assertLess(abs(r["desfase_s"]), 0.0006)


class TestSchemaYMapeo(unittest.TestCase):
    RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

    def _plan(self, voz, extra_tomas=True):
        tomas = [{"fuente": "A", "inicio": 6.9, "dur": 2.3},           # frase 3 primero
                 {"fuente": "A", "inicio": 0.8, "dur": 2.0}]           # luego frase 1
        if extra_tomas:
            tomas += [{"fuente": "A", "inicio": 3.9, "dur": 1.0, "velocidad": 2.0},   # acelerada: sin voz
                      {"fuente": "A", "inicio": 3.9, "dur": 1.5, "voz": False}]       # voz apagada
        p = {"formato": "deveyes/plan@1",
             "proyecto": {"ancho": 320, "alto": 180, "fps": 30, "fundido_entrada": 0, "fundido_salida": 0},
             "fuentes": {"A": os.path.join(TMP, "dos_pistas.mp4")},
             "timeline": [{"tomas": tomas[:2]}, {"transicion": {"tipo": "fade", "dur": 0.3}, "tomas": tomas[2:] or
                                                 [{"negro": True, "dur": 1.0}]}],
             "mezcla": {"fundido_salida": 0.1, "lufs": -16}}
        if voz is not None:
            p["voz"] = voz
        ruta = os.path.join(TMP, "plan_voz.json")
        with open(ruta, "w", encoding="utf-8") as fh:
            json.dump(p, fh)
        return ruta

    def test_ejemplo_trailer_sigue_validando(self):
        from videostudio.engine.plan import validar_schema
        with open(os.path.join(self.RAIZ, "ejemplos", "trailer_v2_1.plan.json"), encoding="utf-8") as fh:
            self.assertEqual(validar_schema(json.load(fh)), [])

    def test_schema_voz(self):
        from videostudio.engine.plan import validar_schema
        base = {"formato": "deveyes/plan@1", "proyecto": {}, "fuentes": {"A": "a.mp4"},
                "timeline": [{"tomas": [{"fuente": "A", "inicio": 0, "dur": 1, "voz": False}]}]}
        ok = dict(base, voz={"fuentes": {"A": {"pista": 1, "separar": False}}, "velocidad": "atempo",
                             "original": {"modo": "resto", "volumen": 0.5},
                             "continua": [{"fuente": "A", "desde": 1, "hasta": 3, "en": 0}],
                             "ducking": {"modo": "sidechain", "reduccion_db": 10}})
        self.assertEqual(validar_schema(ok), [])
        mal = dict(base, voz={"duking": {}})
        self.assertTrue(any("duking" in e for e in validar_schema(mal)))

    def test_colocaciones(self):
        from videostudio.engine.plan import cargar_plan
        from videostudio.voz.mapeo import colocaciones, fuente_a_salida
        plan, _ = cargar_plan(self._plan({"fuentes": {"A": {"pista": 1, "separar": False}}}))
        col = colocaciones(plan)
        self.assertEqual([round(c["t"], 3) for c in col], [0.0, 2.3, 4.3, 5.3])
        self.assertIs(col[3]["voz"], False)
        # la frase 3 de la fuente [7.3, 9.0] cae en la salida en [0.4, 2.1] (toma 0 empieza en 6.9)
        self.assertEqual(fuente_a_salida(col, os.path.join(TMP, "dos_pistas.mp4"), [[7.3, 9.0]])[0], [0.4, 2.1])

    def _render_audio(self, voz):
        from videostudio.engine.audio import _tramos_voz_plan, render_audio
        from videostudio.engine.cache import Cache
        from videostudio.engine.plan import cargar_plan
        plan, _ = cargar_plan(self._plan(voz))
        wav, _ = render_audio(plan, Cache(os.path.join(TMP, "cache_render")), log=lambda *a: None)
        return plan, _tramos_voz_plan(plan, log=lambda *a: None), decodificar(wav, 8000, alinear=False)

    def test_voz_sincronizada_en_salida(self):
        plan, v, out = self._render_audio({"fuentes": {"A": {"pista": 1, "separar": False, "limpiar": False}}})
        ref = decodificar(os.path.join(TMP, "voz.wav"), 8000, alinear=False)
        self.assertEqual(len(v["piezas_voz"]), 2)  # la acelerada y la de voz:false no llevan voz
        for src, ss, t, d, vel in v["piezas_voz"]:
            a = out[int(t * 8000):int((t + d) * 8000)]
            b = ref[int(ss * 8000):int((ss + d) * 8000)]
            r = correlacionar(a, b, 8000, max_desfase=0.1)
            self.assertLess(abs(r["desfase_s"]), 0.001, (t, r))       # < 1 ms (1 cuadro = 33 ms)
        # la toma acelerada (4.3-5.3) y la de voz:false (5.3-6.8) quedan en silencio
        self.assertLess(np.sqrt(np.mean(out[int(4.4 * 8000):int(6.7 * 8000)] ** 2)), 1e-3)

    def test_voz_continua_y_original(self):
        voz = {"fuentes": {"A": {"pista": 1, "separar": False, "limpiar": False}}, "sincronizada": False,
               "continua": [{"fuente": "A", "desde": 3.9, "hasta": 5.3, "en": 0.5}],
               "original": {"modo": "resto", "volumen": 1.0}}
        plan, v, out = self._render_audio(voz)
        self.assertEqual(v["piezas_voz"], [])
        self.assertEqual(len(v["continua"]), 1)
        ref = decodificar(os.path.join(TMP, "voz.wav"), 8000, alinear=False)
        a = out[int(0.5 * 8000):int(1.9 * 8000)]
        r = correlacionar(a, ref[int(3.9 * 8000):int(5.3 * 8000)], 8000, max_desfase=0.1)
        self.assertLess(abs(r["desfase_s"]), 0.001)
        self.assertGreater(r["confianza"], 1.5)

    def test_sin_voz_misma_clave(self):
        """Un plan sin 'voz' produce el mismo filtro que antes (retrocompatible)."""
        from videostudio.engine.audio import _tramos_voz_plan
        from videostudio.engine.plan import cargar_plan
        plan, _ = cargar_plan(self._plan(None))
        plan.raw.pop("voz", None)
        self.assertIsNone(_tramos_voz_plan(plan))


class TestCompactoYSubtitulos(unittest.TestCase):
    def test_compactar(self):
        from videostudio.voz.analisis import compactar_voz
        tr = [[i * 2.0, i * 2.0 + 1.2] for i in range(200)]
        c = compactar_voz({"tramos": tr, "pistas": [{}], "origen": "pista 1", "voz_s": 240})
        self.assertLessEqual(len(c["voz"]), 60)
        self.assertLess(len(json.dumps(c)), 1500)
        self.assertIsNone(compactar_voz({"tramos": []}))

    def test_srt(self):
        from videostudio.voz.subtitulos import a_srt, agrupar
        pal = [[0.0, 0.3, "hola"], [0.35, 0.7, "a"], [0.75, 1.2, "todos"], [3.0, 3.4, "adiós"]]
        cues = agrupar(pal)
        self.assertEqual([c[2] for c in cues], ["hola a todos", "adiós"])
        self.assertIn("00:00:03,000 --> 00:00:03,400", a_srt(cues))


@unittest.skipUnless(os.environ.get("DEVEYES_TEST_DEMUCS") == "1", "separación lenta: DEVEYES_TEST_DEMUCS=1")
class TestSeparacion(unittest.TestCase):
    def test_separa_y_conserva_alineacion(self):
        from videostudio.voz.separar import separar
        mix = os.path.join(TMP, "mix.wav")
        sf.write(mix, voz_sintetica() + fondo_sintetico(), SR, subtype="FLOAT")
        s = separar(mix, 0, trozo_s=4.0, solape_s=1.0)  # trozos pequeños: prueba las costuras
        v = decodificar(s["voz"], 8000, alinear=False)
        r = correlacionar(v, decodificar(os.path.join(TMP, "voz.wav"), 8000, alinear=False), 8000, max_desfase=0.1)
        self.assertLess(abs(r["desfase_s"]), 0.001)


if __name__ == "__main__":
    unittest.main()
