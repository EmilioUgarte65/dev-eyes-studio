# -*- coding: utf-8 -*-
"""Transcripción con un modelo FALSO (sin red, sin GPU): ventanas por tramo, sin duplicados, sin alucinaciones en
silencio, documento deveyes-palabras/1 en ia/palabras, caché, respaldo a CPU y liberación del modelo."""
from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest import mock

import numpy as np

from videostudio.edicion import audio as au
from videostudio.edicion import transcripcion as T

SR = 16000
TRAMOS = [(0.5, 1.5), (2.0, 3.2), (4.0, 4.4)]
GUION = [("Hola", 0.55, 0.9, 0.9), ("mundo,", 0.95, 1.4, 0.8), ("eh", 2.05, 2.3, 0.4), ("esto", 2.4, 2.7, 0.9),
         ("es", 2.75, 2.9, 0.9), ("prueba.", 2.95, 3.15, 0.85), ("fin", 4.02, 4.35, 0.9),
         ("Gracias", 5.2, 5.6, 0.3)]          # «Gracias»: alucinación en silencio


def _senal(dur=6.0):
    rng = np.random.default_rng(0)
    x = (rng.standard_normal(int(dur * SR)) * 1e-4).astype(np.float32)
    t = np.arange(len(x)) / SR
    for a, b in TRAMOS:
        m = (t >= a) & (t < b)
        x[m] += (0.3 * np.sin(2 * np.pi * 200 * t[m])).astype(np.float32)
    return x


class _ModeloFalso:
    """Devuelve las palabras del GUION que se cruzan con la ventana (tiempos relativos a la ventana)."""

    def __init__(self, x):
        self.x = x
        self.llamadas = 0

    def transcribe(self, seg, language=None, **kw):
        self.llamadas += 1
        cand = np.flatnonzero(self.x == seg[0])
        a = next(int(c) for c in cand if np.array_equal(self.x[c:c + 64], seg[:64])) / SR
        b = a + len(seg) / SR
        ws = [SimpleNamespace(start=max(0.0, p0 - a), end=min(b, p1) - a, word=" " + p, probability=pr)
              for p, p0, p1, pr in GUION if p1 > a and p0 < b]
        segs = [SimpleNamespace(no_speech_prob=0.1, avg_logprob=-0.3, compression_ratio=1.3, words=ws)]
        return iter(segs), SimpleNamespace(language=language or "es")


class TestTranscribirFalso(unittest.TestCase):
    def setUp(self):
        self.proy = tempfile.mkdtemp(prefix="deveyes_tr_")
        os.makedirs(os.path.join(self.proy, "media"))
        self.ruta = os.path.join(self.proy, "media", "voz.wav")
        with open(self.ruta, "wb") as fh:
            fh.write(b"0" * 64)
        self.x = _senal()
        self.modelo = _ModeloFalso(self.x)
        self.cache = tempfile.mkdtemp(prefix="deveyes_cache_")
        self.p = [mock.patch.dict(os.environ, {"DEVEYES_CACHE": self.cache, "DEVEYES_WHISPER_LIBERAR": "0"}),
                  mock.patch.object(au, "info_medio", return_value={"dur": 6.0, "audio": True, "video": False,
                                                                     "fps": None, "desfase_audio": 0.0}),
                  mock.patch.object(au, "audio_16k", return_value=self.x),
                  mock.patch.object(T, "_obtener_modelo", return_value=(self.modelo, "falso", "cpu", None)),
                  mock.patch.object(T, "_cuda_disponible", return_value=True),
                  mock.patch.dict(os.environ, {"DEVEYES_WHISPER_EDICION": "falso"}),
                  mock.patch("videostudio.analysis.vocabulario.cargar", return_value=[])]
        for p in self.p:
            p.start()

    def tearDown(self):
        for p in reversed(self.p):
            p.stop()

    def test_documento(self):
        fr = []
        doc = T.transcribir(self.ruta, self.proy, "A", progreso=lambda f, d: fr.append(f))
        f = os.path.join(self.proy, "ia", "palabras", "A.json")
        self.assertTrue(os.path.isfile(f))
        disco = json.load(open(f, encoding="utf-8"))
        self.assertEqual(disco["formato"], "deveyes-palabras/1")
        self.assertEqual(disco["medio"], "A")
        self.assertEqual(disco["ruta"], "media/voz.wav")
        ps = [w["p"] for w in doc["palabras"]]
        self.assertEqual(ps, ["Hola", "mundo,", "eh", "esto", "es", "prueba.", "fin"])   # sin duplicados ni «Gracias»
        self.assertEqual([w["i"] for w in doc["palabras"]], list(range(7)))
        self.assertEqual(doc["palabras"][2]["prob"], 0.4)
        self.assertIn(2, doc["muletillas"])
        self.assertTrue(all(w["hablante"] == "h1" for w in doc["palabras"]))
        for u, v in zip(doc["palabras"], doc["palabras"][1:]):
            self.assertLessEqual(u["b"], v["a"])
        self.assertAlmostEqual(doc["palabras"][0]["a"], 0.55, delta=0.04)
        self.assertEqual(len(doc["tramos_voz"]), 3)
        self.assertTrue(doc["silencios"])
        self.assertEqual([f["texto"] for f in doc["frases"]][0], "Hola mundo,")
        self.assertEqual(fr[-1], 1.0)
        self.assertEqual(fr, sorted(fr))
        self.assertEqual(self.modelo.llamadas, 3)              # una ventana por tramo
        n = self.modelo.llamadas
        T.transcribir(self.ruta, self.proy, "B")              # caché: no vuelve a llamar al modelo
        self.assertEqual(self.modelo.llamadas, n)
        self.assertTrue(os.path.isfile(os.path.join(self.proy, "ia", "palabras", "B.json")))

    def test_respaldo_no_se_guarda_en_cache(self):
        with mock.patch.object(T, "_obtener_modelo", return_value=(self.modelo, "small", "cpu", "GPU llena")):
            doc = T.transcribir(self.ruta, self.proy, "C", forzar=True)
            self.assertIn("GPU llena", doc["avisos"])
            n = self.modelo.llamadas
            T.transcribir(self.ruta, self.proy, "C")             # se vuelve a intentar con el modelo pedido
            self.assertGreater(self.modelo.llamadas, n)

    def test_sin_audio(self):
        with mock.patch.object(au, "info_medio", return_value={"dur": 3.0, "audio": False, "video": False}):
            doc = T.transcribir(self.ruta, self.proy, "S", forzar=True)
        self.assertEqual(doc["palabras"], [])
        self.assertIn("el medio no tiene audio", doc["avisos"])

    def test_no_existe(self):
        with self.assertRaises(FileNotFoundError):
            T.transcribir(os.path.join(self.proy, "nada.mp4"), self.proy, "Z")


class TestVentanas(unittest.TestCase):
    def test_trozos(self):
        tz = T.trozos_de([[0.5, 1.5], [1.7, 1.9], [4.0, 6.0]], 8.0)
        self.assertEqual(len(tz), 2)                          # el tramo corto se junta con el anterior
        self.assertEqual(tz[0][:2], (0.25, 2.15))
        self.assertEqual(tz[0][2], 0.0)
        self.assertAlmostEqual(tz[0][3], (1.9 + 4.0) / 2)
        self.assertEqual(tz[1][3], 8.0)
        self.assertEqual(T.trozos_de([], 3.0), [])


class TestModelo(unittest.TestCase):
    def setUp(self):
        T.liberar_modelo()

    def tearDown(self):
        T.liberar_modelo()

    def test_respaldo_cpu_si_falla_gpu(self):
        def cargar(nombre, disp):
            if disp == "cuda":
                raise RuntimeError("cublas64_12.dll not found")
            return f"modelo-{nombre}-{disp}"
        with mock.patch.object(T, "_cuda_disponible", return_value=True), \
                mock.patch.object(T, "_vram_libre_mb", return_value=None), mock.patch.object(T, "_cargar", cargar):
            m, nombre, disp, aviso = T._obtener_modelo()
        self.assertEqual((m, nombre, disp), ("modelo-small-cpu", "small", "cpu"))
        self.assertIn("GPU", aviso)

    def test_poca_vram(self):
        with mock.patch.object(T, "_cuda_disponible", return_value=True), \
                mock.patch.object(T, "_vram_libre_mb", return_value=400.0), \
                mock.patch.object(T, "_cargar", lambda n, d: f"{n}-{d}"):
            m, nombre, disp, aviso = T._obtener_modelo()
        self.assertEqual(disp, "cpu")
        self.assertIn("400 MB", aviso)

    def test_gpu_y_liberacion(self):
        with mock.patch.dict(os.environ, {"DEVEYES_WHISPER_LIBERAR": "0.05"}), \
                mock.patch.object(T, "_cuda_disponible", return_value=True), \
                mock.patch.object(T, "_vram_libre_mb", return_value=3000.0), \
                mock.patch.object(T, "_cargar", lambda n, d: f"{n}-{d}"):
            m, nombre, disp, aviso = T._obtener_modelo()
            self.assertEqual((m, disp, aviso), ("large-v3-turbo-cuda", "cuda", None))
            T._programar_liberacion()
            time.sleep(0.3)
        self.assertEqual(T._cargados, {})


if __name__ == "__main__":
    unittest.main()
