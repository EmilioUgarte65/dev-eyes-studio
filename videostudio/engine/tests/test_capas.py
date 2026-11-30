# -*- coding: utf-8 -*-
"""Render real de las pistas libres (engine/capas.py): clips en V2+, máscaras, modos de fusión, capa de ajuste,
mate de pista, secuencia anidada y audio de las pistas A. Planes chicos (320x180) con colores sólidos para medir
píxeles exactos. ~30-60 s.

    python -m unittest videostudio.engine.tests.test_capas
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

from videostudio.engine.capas import dibujar_mascara
from videostudio.engine.render import render


def _ff(*a):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *a], check=True)


def _pixel(video, t, x, y):
    """(r, g, b) del píxel (x, y) del cuadro en t."""
    p = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", video, "-frames:v", "1", "-vf", f"format=rgb24,crop=1:1:{x}:{y}",
                        "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True)
    return tuple(p.stdout[:3])


def _rms_audio(video, a, b):
    p = subprocess.run(["ffmpeg", "-v", "info", "-ss", str(a), "-t", str(b - a), "-i", video, "-af", "volumedetect",
                        "-f", "null", "-"], capture_output=True, text=True)
    # ffmpeg 8 escribe el log desde varios hilos y a veces pega dos líneas («...pcm_s16lemean_volume: -20.1 dB»):
    # se busca el número con una expresión regular en vez de partir la línea
    m = re.search(r"mean_volume:\s*(-?inf|-?\d+(?:\.\d+)?)\s*dB", p.stderr)
    return float(m.group(1)) if m and "inf" not in m.group(1) else -99.0


class TestCapas(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="deveyes_capas_")
        cls.cache = os.path.join(cls.tmp, "cache")
        for nom, col in (("rojo", "red"), ("verde", "0x00FF00"), ("blanco", "white")):
            _ff("-f", "lavfi", "-i", f"color=c={col}:s=320x180:r=30:d=4", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
                "-shortest", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac",
                os.path.join(cls.tmp, nom + ".mp4"))
        _ff("-f", "lavfi", "-i", "sine=f=440:d=4:sample_rate=48000", "-ac", "2", os.path.join(cls.tmp, "tono.wav"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _render(self, extra, nombre):
        plan = {"formato": "deveyes/plan@1",
                "proyecto": {"ancho": 320, "alto": 180, "fps": 30, "fundido_entrada": 0, "fundido_salida": 0,
                             "codificacion": {"codec": "libx264", "calidad": 12, "codec_intermedio": "libx264", "calidad_intermedia": 10}},
                "fuentes": {"R": "rojo.mp4", "G": "verde.mp4", "W": "blanco.mp4", "T": "tono.wav"},
                "timeline": [{"tomas": [{"fuente": "R", "inicio": 0, "dur": 3}]}], **extra}
        ruta = os.path.join(self.tmp, nombre + ".plan.json")
        with open(ruta, "w", encoding="utf-8") as fh:
            json.dump(plan, fh)
        out = os.path.join(self.tmp, nombre + ".mp4")
        render(ruta, out, cache_dir=self.cache, log=lambda *a: None)
        return out

    def assertColor(self, px, esperado, tol=40, msg=""):
        self.assertTrue(all(abs(a - b) <= tol for a, b in zip(px, esperado)), f"{msg}: {px} != {esperado}")

    def test_mascara_pil(self):
        m = dibujar_mascara([{"tipo": "elipse", "x": 0.25, "y": 0.25, "w": 0.5, "h": 0.5}], 100, 100, 0)
        self.assertEqual((m.getpixel((50, 50)), m.getpixel((2, 2))), (255, 0))
        inv = dibujar_mascara([{"tipo": "rect", "x": 0.25, "y": 0.25, "w": 0.5, "h": 0.5, "invertir": True}], 100, 100, 0)
        self.assertEqual((inv.getpixel((50, 50)), inv.getpixel((2, 2))), (0, 255))
        anim = [{"tipo": "rect", "x": 0, "y": 0, "w": 0.2, "h": 1, "keyframes": [{"t": 0, "w": 0.2}, {"t": 1, "w": 1.0}]}]
        self.assertEqual((dibujar_mascara(anim, 100, 10, 0).getpixel((60, 5)), dibujar_mascara(anim, 100, 10, 1).getpixel((60, 5))), (0, 255))

    def test_clip_con_mascara_fusion_y_ajuste(self):
        out = self._render({"clips": [
            # verde en V2 con máscara rectangular en la mitad izquierda: fusión «multiplicar» (rojo × verde = negro)
            {"id": "g", "pista": 1, "fuente": "G", "inicio": 0, "en": 0.5, "dur": 2, "fusion": "multiplicar",
             "mascaras": [{"tipo": "rect", "x": 0, "y": 0, "w": 0.5, "h": 1}]},
            # capa de ajuste en blanco y negro de 1.5 a 2.5 s en la mitad… (sin máscara: todo el cuadro)
            {"id": "aj", "tipo": "ajuste", "pista": 3, "en": 2.0, "dur": 0.8, "ajuste": {"byn": True}}]}, "fusion")
        self.assertColor(_pixel(out, 0.2, 80, 90), (255, 0, 0), msg="antes del clip: rojo")
        self.assertColor(_pixel(out, 1.0, 60, 90), (0, 0, 0), msg="multiplicar dentro de la máscara")
        self.assertColor(_pixel(out, 1.0, 260, 90), (255, 0, 0), msg="fuera de la máscara no cambia")
        r, g, b = _pixel(out, 2.3, 260, 90)
        self.assertTrue(abs(r - g) < 25 and abs(g - b) < 25, f"blanco y negro: {(r, g, b)}")
        self.assertColor(_pixel(out, 2.9, 260, 90), (255, 0, 0), msg="después del ajuste")

    def test_opacidad_escala_y_mate(self):
        out = self._render({"clips": [
            {"id": "w", "pista": 1, "fuente": "W", "inicio": 0, "en": 0, "dur": 2, "escala": 0.5, "opacidad": 0.5},
            # mate: el clip verde se ve solo donde está el mate (una imagen blanca chica a la derecha) → alfa
            {"id": "mt", "pista": 2, "fuente": "W", "inicio": 0, "en": 0, "dur": 2, "escala": 0.25, "x": 100},
            {"id": "gv", "pista": 3, "fuente": "G", "inicio": 0, "en": 0, "dur": 2, "mate": {"clip": "mt", "tipo": "luma"}}]}, "mate")
        self.assertColor(_pixel(out, 1.0, 160, 90), (255, 128, 128), tol=45, msg="blanco al 50 % sobre rojo, al centro")
        self.assertColor(_pixel(out, 1.0, 20, 10), (255, 0, 0), msg="fuera del clip escalado")
        self.assertColor(_pixel(out, 1.0, 260, 90), (0, 255, 0), msg="dentro del mate luma: verde")
        self.assertColor(_pixel(out, 1.0, 300, 20), (255, 0, 0), msg="fuera del mate")

    def test_secuencia_anidada_y_audio_de_pista_a(self):
        out = self._render({"secuencias": [{"id": "s", "nombre": "Verde", "timeline": [{"tomas": [{"fuente": "G", "inicio": 0, "dur": 1}]}]}],
                            "clips": [{"id": "n", "tipo": "secuencia", "secuencia": "s", "pista": 1, "inicio": 0, "en": 1, "dur": 1},
                                      {"id": "a", "tipo": "audio", "pista": 1, "fuente": "T", "inicio": 0, "en": 1.5, "dur": 1,
                                       "volumen_kf": [{"t": 0, "v": 1}, {"t": 1, "v": 1}]}]}, "anidada")
        self.assertColor(_pixel(out, 1.5, 160, 90), (0, 255, 0), msg="la secuencia anidada se ve en su tiempo")
        self.assertColor(_pixel(out, 2.5, 160, 90), (255, 0, 0), msg="después, V1")
        self.assertLess(_rms_audio(out, 0.2, 1.2), -60)
        self.assertGreater(_rms_audio(out, 1.7, 2.3), -30)

    def test_plan_sin_clips_no_cambia(self):
        a = self._render({}, "clasico")
        b = self._render({"clips": []}, "clasico2")
        with open(os.path.splitext(a)[0] + ".render.json", encoding="utf-8") as f1, open(os.path.splitext(b)[0] + ".render.json", encoding="utf-8") as f2:
            self.assertEqual(json.load(f1)["clave_final"], json.load(f2)["clave_final"])


if __name__ == "__main__":
    unittest.main()
