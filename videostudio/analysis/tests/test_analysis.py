"""Pruebas del análisis con medios sintéticos generados con ffmpeg/numpy (≈15 s en total).

    python -m unittest videostudio.analysis.tests.test_analysis
"""
import json
import os
import subprocess
import tempfile
import unittest
import wave

import numpy as np

from videostudio.analysis import analizar, audio, compacto, ffutil


def _ffmpeg(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


class TestAnalisis(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="deveyes_test_")
        # video: 4 s testsrc (movimiento) | 3 s color fijo (estático) | 4 s mandelbrot | 2 s negro,
        # con barras negras arriba/abajo (letterbox) para probar cropdetect
        cls.video = os.path.join(cls.tmp, "sintetico.mp4")
        _ffmpeg("-f", "lavfi", "-i", "testsrc2=s=640x280:r=30:d=4",
                "-f", "lavfi", "-i", "color=c=0x3366aa:s=640x280:r=30:d=3",
                "-f", "lavfi", "-i", "mandelbrot=s=640x280:r=30,trim=duration=4",
                "-f", "lavfi", "-i", "color=c=black:s=640x280:r=30:d=2",
                "-filter_complex",
                "[0][1][2][3]concat=n=4:v=1:a=0,pad=640:360:0:40:black,format=yuv420p[v]",
                "-map", "[v]", "-c:v", "libx264", "-preset", "ultrafast", "-g", "30", cls.video)
        # música: clics a 128 BPM con el primer beat en 0.30 s y acento (grave) cada 4 beats
        cls.bpm, cls.b0 = 128.0, 0.30
        sr, dur = 22050, 24.0
        y = np.zeros(int(sr * dur), np.float32)
        t = np.arange(int(0.05 * sr)) / sr
        for k, tb in enumerate(np.arange(cls.b0, dur, 60 / cls.bpm)):
            i = int(tb * sr)
            f = 60.0 if k % 4 == 0 else 1000.0
            amp = 0.9 if k % 4 == 0 else 0.4
            y[i:i + t.size] += (amp * np.sin(2 * np.pi * f * t) * np.exp(-t * 60)).astype(np.float32)[: y.size - i]
        cls.wav = os.path.join(cls.tmp, "clics.wav")
        with wave.open(cls.wav, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
            w.writeframes((np.clip(y, -1, 1) * 32767).astype(np.int16).tobytes())
        cls.salida = os.path.join(cls.tmp, "proy", "analisis.json")
        cls.res = analizar([cls.video, cls.wav], cls.salida, log=lambda *a: None)

    def test_video(self):
        v = self.res["medios"][0]
        self.assertEqual(v["id"], "A")
        a = v["analisis"]
        self.assertGreaterEqual(a["n_escenas"], 3)
        self.assertIsNotNone(a["crop"], "debió detectar las barras negras")
        self.assertLessEqual(a["crop"]["h"], 290)
        tipos = {m["tipo"] for m in a["muertos"]}
        self.assertIn("negro", tipos)
        self.assertIn("estatico", tipos)
        vivos = [s for s in a["segmentos"] if not s["muerto"]]
        self.assertTrue(vivos and all(s["punt"] > 0 for s in vivos))
        self.assertTrue(all(os.path.isfile(p) for p in a["mosaicos"]))

    def test_audio(self):
        m = self.res["medios"][1]["analisis"]
        self.assertAlmostEqual(m["bpm"], self.bpm, delta=0.5)
        periodo = 60 / self.bpm
        self.assertAlmostEqual(m["primer_beat"], self.b0, delta=0.03)
        # el downbeat (acento grave) cae en el beat 0 del patrón
        self.assertAlmostEqual((m["primer_downbeat"] - self.b0) % (4 * periodo), 0, delta=0.05)

    def test_compacto_y_cache(self):
        with open(self.res["_salida_llm"], encoding="utf-8") as f:
            c = json.load(f)
        self.assertEqual(c["videos"][0]["id"], "A")
        self.assertTrue(all(len(s) >= 6 for s in c["videos"][0]["seg"]))
        self.assertLess(compacto.tokens_aprox(compacto.a_texto(c)), 1500)
        r2 = analizar([self.video, self.wav], self.salida, log=lambda *a: None)
        self.assertTrue(all(m.get("desde_cache") for m in r2["medios"]))

    def test_peine_numpy(self):
        """El respaldo sin librosa también encuentra el BPM."""
        y = ffutil.audio_mono(self.wav, audio.SR)
        env, _ = audio._onsets_numpy(y, audio.SR)
        bpm, fase, _ = audio._peine(env, audio.SR / audio.HOP, audio._bpm_inicial(env, audio.PARAMS_AUDIO))
        self.assertAlmostEqual(bpm, self.bpm, delta=0.5)


if __name__ == "__main__":
    unittest.main()
