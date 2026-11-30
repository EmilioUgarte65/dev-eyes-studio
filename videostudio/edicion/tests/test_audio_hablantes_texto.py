# -*- coding: utf-8 -*-
"""Audio (energía, tramos, cruces por cero, ffmpeg real chico), hablantes por tono y texto para la IA."""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

import numpy as np

from videostudio.edicion import analisis as an
from videostudio.edicion import audio as au
from videostudio.edicion import hablantes, texto_para_ia
from videostudio.edicion.tests._sinteticos import documento, palabras, proyecto

SR = 16000


def _tono(f0, dur, amp=0.3):
    t = np.arange(int(dur * SR)) / SR
    return sum(amp / k * np.sin(2 * np.pi * f0 * k * t) for k in (1, 2, 3)).astype(np.float32)


class TestAudio(unittest.TestCase):
    def test_energia_y_tramos(self):
        x = np.zeros(SR * 3, dtype=np.float32) + 1e-5
        x[int(0.5 * SR):int(1.2 * SR)] = _tono(200, 0.7)
        x[int(1.3 * SR):int(1.6 * SR)] = _tono(200, 0.3)       # 0.1 s de silencio: no separa
        x[int(2.2 * SR):int(2.25 * SR)] = _tono(200, 0.05)     # < 0.08 s: se descarta
        db = au.energia_db(x)
        self.assertEqual(len(db), 300)
        tr = au.tramos_voz(db)
        self.assertEqual(len(tr), 1)
        self.assertAlmostEqual(tr[0][0], 0.5, delta=0.02)
        self.assertAlmostEqual(tr[0][1], 1.6, delta=0.02)
        self.assertTrue(-45.0 <= au.umbral_voz(db) <= -30.0)
        self.assertEqual(au.tramos_voz(np.zeros(0)), [])
        m = au.minimo_energia(db, 1.15, 1.4)
        self.assertTrue(1.19 <= m <= 1.31)

    def test_cruce_cero(self):
        x = _tono(100, 0.5, amp=0.5)
        t = au.cruce_cero(x, 0.1023)
        self.assertLessEqual(abs(t - 0.1023), 0.005)
        i = int(t * SR)
        self.assertTrue(np.signbit(x[i]) != np.signbit(x[i + 1]) or abs(x[i]) < 1e-3)
        self.assertEqual(au.cruce_cero(x, 0.1023, lim=(0.1023, 0.1023)), 0.1023)
        self.assertEqual(au.cruce_cero(np.ones(1000, np.float32), 0.02), 0.02)

    @unittest.skipUnless(shutil.which("ffmpeg"), "sin ffmpeg")
    def test_ffmpeg_audio_y_planos(self):
        d = tempfile.mkdtemp(prefix="deveyes_au_")
        wav, mp4 = os.path.join(d, "a.wav"), os.path.join(d, "v.mp4")
        ff = [shutil.which("ffmpeg"), "-hide_banner", "-v", "error", "-y"]
        subprocess.run(ff + ["-f", "lavfi", "-i", "sine=frequency=300:duration=1.5", "-ar", "48000", wav], check=True)
        subprocess.run(ff + ["-f", "lavfi", "-i", "color=red:s=64x64:d=1:r=30", "-f", "lavfi", "-i",
                             "color=blue:s=64x64:d=1:r=30", "-filter_complex", "[0][1]concat=n=2:v=1[v]", "-map",
                             "[v]", "-pix_fmt", "yuv420p", mp4], check=True)
        with mock.patch.dict(os.environ, {"DEVEYES_CACHE": d}):
            x = au.audio_16k(wav)
            self.assertAlmostEqual(len(x) / SR, 1.5, delta=0.02)
            self.assertEqual(len(au.audio_16k(wav)), len(x))           # desde la caché
            info = au.info_medio(mp4)
            self.assertFalse(info["audio"])
            self.assertAlmostEqual(info["fps"], 30.0)
            pl = au.cambios_de_plano(mp4, info=info)
            self.assertEqual(len(pl), 1)
            self.assertAlmostEqual(pl[0], 1.0, delta=0.04)
            with self.assertRaises(au.AudioError):
                au.audio_16k(mp4, info=info)


class TestHablantes(unittest.TestCase):
    def _armar(self, f0s):
        trozos, pal, t = [], [], 0.2
        for j, f0 in enumerate(f0s):
            trozos.append(np.zeros(int(0.3 * SR), np.float32))
            trozos.append(_tono(f0, 1.0))
            t += 0.3
            pal.append({"i": 2 * j, "p": "uno", "a": t, "b": t + 0.45})
            pal.append({"i": 2 * j + 1, "p": "dos.", "a": t + 0.5, "b": t + 0.95})
            t += 1.0
        x = np.concatenate([np.zeros(int(0.2 * SR), np.float32)] + trozos)
        return x, pal, an.frases(pal)

    def test_dos_voces(self):
        x, pal, fr = self._armar([120, 220, 125, 215, 118, 225])
        hs, info = hablantes.asignar(x, pal, fr)
        self.assertEqual(info["n"], 2)
        self.assertEqual(hs[0], "h1")
        self.assertEqual(hs[2], "h2")
        self.assertEqual(hs[4], "h1")

    def test_una_voz(self):
        x, pal, fr = self._armar([200, 205, 198, 202, 201])
        hs, info = hablantes.asignar(x, pal, fr)
        self.assertEqual(info["n"], 1)
        self.assertEqual(set(hs), {"h1"})
        self.assertEqual(hablantes.asignar(None, [], []), ([], {"n": 1, "metodo": "ninguno"}))


class TestTextoIA(unittest.TestCase):
    def test_dos_minutos_caben(self):
        rng = np.random.default_rng(1)
        voc = ["pintura", "bote", "pared", "juego", "trabajo", "ayuda", "pantalla", "ventas", "que",
               "el", "la", "de", "y", "muy", "para", "nosotros", "todos", "días", "rápido", "eh"]
        txt = " ".join(rng.choice(voc, size=380)) + "."
        pal = palabras(txt, t0=0.3, dur=0.22, hueco=0.08, pausas={k: 0.5 for k in range(0, 380, 25)})
        doc = documento(pal)
        self.assertGreater(doc["palabras"][-1]["b"], 110)
        d = proyecto({"A": doc})
        t = texto_para_ia(d)
        self.assertLessEqual(len(t), 6000)
        self.assertIn("A#0", t)
        self.assertIn("(eh·", t)
        self.assertIn("·5 ", t)
        corto = texto_para_ia(d, max_chars=800)
        self.assertLessEqual(len(corto), 800)
        self.assertIn("ia/palabras/A.json", corto)

    def test_repetidas_y_vacio(self):
        pal = palabras("vamos a ver vamos a ver algo", pausas={3: 0.4}, probs={0: 0.5, 1: 0.5, 2: 0.5})
        d = proyecto({"A": documento(pal)})
        self.assertIn("Repetidas: A#0–2 ≈ A#3–5 (mejor A#3–5)", texto_para_ia(d))
        self.assertEqual(texto_para_ia(tempfile.mkdtemp()), "")


if __name__ == "__main__":
    unittest.main()
