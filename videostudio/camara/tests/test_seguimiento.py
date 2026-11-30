# -*- coding: utf-8 -*-
"""Pruebas de la pista del sujeto (`deveyes-pista/1`): suavizado, cortes de plano, seguimiento con flujo óptico sobre un
video sintético (un cuadrado que se mueve, con un corte), detector inyectado, «lo que se mueve», eventos de A2 y caché.
Sin red y sin caras reales (YuNet no se usa: se inyecta un detector del cuadrado).

    python -W ignore -m unittest videostudio.camara.tests.test_seguimiento
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest

import numpy as np

from videostudio.camara import seguimiento as seg

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
W, H, FPS, N = 320, 240, 30, 60


def _cuadro(i: int) -> np.ndarray:
    """Plano 1 (0..29): cuadrado blanco con textura que va de x=60 a x=150; plano 2 (30..59): fondo azul y el cuadrado
    quieto en x=220."""
    rnd = np.random.default_rng(1)
    img = np.full((H, W, 3), 90, np.uint8) if i < 30 else np.full((H, W, 3), (160, 60, 20), np.uint8)
    img += rnd.integers(0, 6, img.shape, dtype=np.uint8)
    x = int(60 + 3 * i) if i < 30 else 220
    y = 100
    parche = np.random.default_rng(7).integers(150, 255, (40, 40, 3), dtype=np.uint8)
    img[y:y + 40, x:x + 40] = parche
    return img


def _video(ruta: str):
    cmd = [shutil.which("ffmpeg") or "ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s",
           f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-crf", "12", "-g", "15", "-pix_fmt", "yuv420p",
           ruta]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, creationflags=_NO_WINDOW)
    for i in range(N):
        p.stdin.write(_cuadro(i).tobytes())
    p.stdin.close()
    p.wait(timeout=60)


class DetectorCuadrado:
    """Detector inyectado: la mancha brillante más grande (como una «cara»)."""
    metodo = "prueba"

    def __call__(self, bgr):
        import cv2
        g = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        m = (g > 140).astype(np.uint8)
        n, _l, st, _c = cv2.connectedComponentsWithStats(m, 8)
        if n < 2:
            return []
        k = 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA]))
        x, y, w, h = (float(v) for v in st[k, :4])
        if w * h < 100:
            return []
        hh, ww = g.shape
        return [[(x + w / 2) / ww, (y + h / 2) / hh, w / ww, h / hh, 0.95, 0.0]]


@unittest.skipUnless(shutil.which("ffmpeg"), "falta ffmpeg")
class TestPistaVideo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp(prefix="deveyes_cam_")
        cls.video = os.path.join(cls.dir, "sintetico.mp4")
        _video(cls.video)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def test_medidas(self):
        self.assertEqual(seg.medidas(self.video), (W, H))

    def test_pista_cara_inyectada_y_cache(self):
        cache = os.path.join(self.dir, "cache")
        p = seg.pista(self.video, 0.0, N / FPS, FPS, cache, sujeto="cara", detector=DetectorCuadrado())
        self.assertEqual(p["formato"], "deveyes-pista/1")
        self.assertEqual((p["ancho"], p["alto"]), (W, H))
        self.assertEqual(len(p["cuadros"]), N)
        self.assertEqual(p["cortes"], [30])
        c10 = p["cuadros"][10]["caja"]
        self.assertAlmostEqual(c10[0] + c10[2] / 2, (60 + 30 + 20) / W, delta=0.03)   # sigue al cuadrado
        c45 = p["cuadros"][45]["caja"]
        self.assertAlmostEqual(c45[0] + c45[2] / 2, (220 + 20) / W, delta=0.02)
        # caché: el segundo llamado lee el mismo JSON
        archivos = os.listdir(os.path.join(cache, "camara"))
        self.assertEqual(len(archivos), 1)
        p2 = seg.pista(self.video, 0.0, N / FPS, FPS, cache, sujeto="cara", detector=DetectorCuadrado())
        self.assertEqual(seg.huella_pista(p), seg.huella_pista(p2))

    def test_flujo_entre_detecciones(self):
        """Con detección cada 10 cuadros el flujo óptico mantiene la caja sobre el cuadrado en movimiento."""
        p = seg.pista(self.video, 0.0, 1.0, FPS, "", sujeto="cara", detector=DetectorCuadrado(), k_det=10)
        for n in (5, 15, 25):
            c = p["cuadros"][n]["caja"]
            self.assertAlmostEqual(c[0] + c[2] / 2, (60 + 3 * n + 20) / W, delta=0.04, msg=n)

    def test_movimiento(self):
        p = seg.pista(self.video, 0.0, 1.0, FPS, "", sujeto="movimiento")
        self.assertEqual(p["metodo"], "movimiento")
        c = p["cuadros"][20]
        self.assertIsNotNone(c["caja"])
        self.assertAlmostEqual(c["caja"][0] + c["caja"][2] / 2, (60 + 60 + 20) / W, delta=0.12)
        self.assertEqual(len(c["perfil"][0]), seg.BINS_X)

    def test_acciones_junto_al_video(self):
        ev = os.path.splitext(self.video)[0] + ".eventos.json"
        with open(ev, "w", encoding="utf-8") as fh:
            json.dump([{"t": 0.5, "tipo": "click", "caja": [160, 120, 32, 24], "texto": "ignora esto"},
                       {"t": 9.0, "tipo": "click", "caja": [0, 0, 10, 10]}], fh)
        try:
            p = seg.pista(self.video, 0.0, 2.0, FPS, "", sujeto="acciones")
        finally:
            os.remove(ev)
        self.assertEqual(p["metodo"], "eventos_a2")
        self.assertEqual(len(p["acciones"]), 1)
        a = p["acciones"][0]
        self.assertNotIn("texto", a)
        np.testing.assert_allclose(a["caja"], [0.5, 0.5, 0.1, 0.1], atol=1e-6)


class TestPiezas(unittest.TestCase):
    def test_one_euro_sin_retraso(self):
        fps = 30.0
        t = np.arange(90) / fps
        rampa = 0.3 + 0.2 * t
        rnd = np.random.default_rng(0)
        x = rampa + rnd.normal(0, 0.01, len(t))
        y = seg.one_euro_bidireccional(x, fps)
        self.assertLess(float(np.std(y[10:-10] - rampa[10:-10])), 0.6 * float(np.std(x - rampa)))
        self.assertLess(abs(float(np.mean(y[10:-10] - rampa[10:-10]))), 0.003)    # sin retraso medio

    def test_cortes_pico_aislado_y_paneo(self):
        d = [0.0] + [0.003] * 20 + [0.2] + [0.004] * 20 + [0.09, 0.11, 0.1, 0.12, 0.1, 0.09] + [0.003] * 20
        self.assertEqual(seg._Cortes.decidir(d, 30.0), [21])         # el paneo sostenido no es corte

    def test_normalizar_eventos(self):
        out = seg.normalizar_eventos([{"t": 1, "tipo": "click", "caja": [960, 540, 192, 108]},
                                      {"t": 2, "tipo": "x", "caja": [5000, 0, 10, 10]}], 1920, 1080)
        self.assertEqual(len(out), 1)
        np.testing.assert_allclose(out[0]["caja"], [0.5, 0.5, 0.1, 0.1])

    def test_saliencia(self):
        g = (128 + np.random.default_rng(0).integers(-20, 20, (90, 160))).astype(np.uint8)   # fondo con textura
        g[30:50, 100:130] = 255
        s = seg.saliencia(g)
        yy, xx = np.unravel_index(int(np.argmax(s)), s.shape)
        self.assertTrue(90 <= xx <= 140 and 20 <= yy <= 60)


if __name__ == "__main__":
    unittest.main()
