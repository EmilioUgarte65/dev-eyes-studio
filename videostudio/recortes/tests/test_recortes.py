# -*- coding: utf-8 -*-
"""Pruebas de los recortes (paquete H) con imágenes y videos SINTÉTICOS: sin red, sin modelos, sin personas reales.

El segmentador de MediaPipe se sustituye por uno falso y determinista (lo claro = persona, con ruido por cuadro) para
probar la tubería completa: lectura exacta de cuadros, filtro temporal, guided filter, caché e índice.

    python -W ignore -m unittest videostudio.recortes.tests.test_recortes
"""
from __future__ import annotations

import importlib
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest import mock

import numpy as np

from videostudio import recortes
from videostudio.recortes import esquema, lector, medidas, modelos, refinar as rf, video

st = importlib.import_module("videostudio.recortes.sticker")   # recortes.sticker es la FUNCIÓN (API del contrato)

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _ffmpeg():
    from videostudio.engine import ffmpeg as ff
    return ff.FFMPEG


def _video_sintetico(ruta, *, w=160, h=288, fps=30, dur=1.5, expr=None):
    """Disco claro que se mueve sobre fondo oscuro (o la expresión de luminancia que se pase)."""
    lum = expr or "if(lte((X-(50+N*1.5))^2+(Y-150)^2\\,45^2)\\,215\\,35)"
    cmd = [_ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=black:s={w}x{h}:r={fps}:d={dur}",
           "-vf", f"geq=lum='{lum}':cb=128:cr=128", "-c:v", "libx264", "-crf", "8", "-pix_fmt", "yuv420p", ruta]
    subprocess.run(cmd, check=True, capture_output=True, creationflags=_NO_WINDOW)


class SegFalso:
    """Imita a modelos.Segmentador: probabilidad = luminancia normalizada, borroneada (como un modelo de 256) y con
    ruido que cambia por cuadro (semilla = suma de la imagen: determinista)."""

    def __init__(self, nombre="selfie"):
        self.nombre = nombre

    def persona(self, rgb):
        import cv2
        g = cv2.cvtColor(np.ascontiguousarray(rgb[..., :3]), cv2.COLOR_RGB2GRAY).astype(np.float32)
        p = np.clip((g - 70.0) / 90.0, 0, 1)
        p = cv2.GaussianBlur(p, (0, 0), max(1.0, 0.02 * max(p.shape)))
        rng = np.random.default_rng(int(g.sum()) % (2 ** 32))
        ruido = cv2.GaussianBlur(rng.normal(0, 0.12, p.shape).astype(np.float32), (0, 0), 1.0)
        return np.clip(p + ruido * (p > 0.05) * (p < 0.95), 0, 1).astype(np.float32)

    def cerrar(self):
        return None

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return None


def _disco(W, H, cx, cy, r):
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    d = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
    return np.clip(r + 0.5 - d, 0, 1).astype(np.float32)


class TestEsquema(unittest.TestCase):
    def test_valido(self):
        spec = {"recorte": True, "calidad": "video",
                "freeze": [{"cue": "c_no", "dur": 0.5, "estilo": "sticker", "contorno": 10, "giro": -4,
                            "color_contorno": "#FFFFFF", "sombra_desfase": [4, 8]}],
                "pip": [{"t": 3.0, "dur": 2.0, "zona": "arriba", "forma": "redondeada", "escala": 0.35}]}
        self.assertEqual(recortes.validar(spec, "p"), [])
        self.assertEqual(recortes.validar(None, "p"), [])

    def test_errores(self):
        e = recortes.validar({"recortar": True}, "p")
        self.assertTrue(any("recortar" in x for x in e))
        e = recortes.validar({"freeze": [{"dur": 0.5}]}, "p")
        self.assertTrue(any("ancla" in x for x in e))
        e = recortes.validar({"freeze": [{"cue": "a", "t": 1, "dur": 0.5}]}, "p")
        self.assertTrue(any("exactamente un ancla" in x for x in e))
        e = recortes.validar({"freeze": [{"cue": "a", "dur": 0.5, "contorno": 99, "estilo": "raro",
                                          "color_contorno": "blanco"}]}, "p")
        self.assertEqual(len(e), 3)
        e = recortes.validar({"pip": [{"en": 1.0, "dur": 1, "zona": [0, 0, 1], "forma": "estrella"}]}, "p")
        self.assertEqual(len(e), 2)
        self.assertTrue(recortes.validar([], "p"))
        self.assertTrue(recortes.validar({"recorte": "si"}, "p"))

    def test_avisos(self):
        self.assertTrue(esquema.avisos({"freeze": [{"cue": "a", "dur": 1, "contorno": 20}]}))
        self.assertFalse(esquema.avisos({"freeze": [{"cue": "a", "dur": 1, "contorno": 10}]}))


class TestRefinar(unittest.TestCase):
    def test_guiado_pega_al_borde(self):
        H, W = 120, 160
        img = np.zeros((H, W, 3), np.uint8)
        img[:, 80:] = (200, 180, 160)
        p = np.zeros((H, W), np.float32)
        p[:, 76:] = 1.0                      # el modelo se equivocó 4 px y además está borroso
        import cv2
        p = cv2.GaussianBlur(p, (0, 0), 4)
        q = rf.guiado_rapido(img, p, r=4, eps=1e-4, s=2)
        fila = q[60]
        # el salto 0.5 queda en el borde real de la imagen (±1 px) y es más nítido que la entrada
        x05 = int(np.argmax(fila > 0.5))
        self.assertLessEqual(abs(x05 - 80), 1)
        self.assertGreater(fila[84] - fila[76], p[60, 84] - p[60, 76])

    def test_limpiar(self):
        a = np.zeros((200, 200), np.float32)
        a[40:160, 40:160] = 1.0
        a[91:93, 91:93] = 0.0                # hoyo diminuto encerrado (se tapa siempre)
        a[5:9, 190:194] = 1.0                # isla lejana
        b = rf.limpiar(a)
        self.assertEqual(b[92, 92], 1.0)
        self.assertEqual(b[6, 191], 0.0)
        self.assertEqual(b[100, 100], 1.0)

    def test_limpiar_dos_personas(self):
        a = np.zeros((200, 300), np.float32)
        a[50:180, 20:110] = 1.0
        a[60:180, 180:260] = 1.0             # segunda persona, más chica pero grande
        b = rf.limpiar(a)
        self.assertEqual(b[100, 220], 1.0)

    def test_parpadeo(self):
        g = [np.full((64, 64), 100, np.uint8)] * 3
        a = [_disco(64, 64, 32, 32, 20)] * 3
        r = rf.parpadeo(g, a, alinear=False)
        self.assertEqual(r["banda_media"], 0.0)
        self.assertEqual(r["cuadro_media"], 0.0)


class TestSticker(unittest.TestCase):
    W, H = 720, 1080

    def setUp(self):
        self.m = _disco(self.W, self.H, 360, 520, 200)
        yy, xx = np.mgrid[0:self.H, 0:self.W]
        self.img = np.dstack([(xx * 255 // self.W), (yy * 255 // self.H), np.full_like(xx, 90)]).astype(np.uint8)

    def test_contorno_y_sin_halo(self):
        for c in (6, 10, 14):
            capa = recortes.sticker(self.img, self.m, {"contorno": c, "sombra": 0})
            med = medidas.contorno(capa, self.m)
            self.assertAlmostEqual(med["ancho_px1080_p50"], c, delta=1.6, msg=med)
            h = medidas.halo(capa, self.m, c)
            self.assertLess(h["alfa_fuera"], 0.01, h)
        f = medidas.franja(capa, self.img, self.m, 10)
        self.assertLess(f["dif_blanco_media"], 0.08, f)

    def test_premultiplicado(self):
        capa = recortes.sticker(self.img, self.m, {"contorno": 10, "giro": -6, "escala": 1.05})
        self.assertEqual(capa.shape, (self.H, self.W, 4))
        self.assertEqual(capa.dtype, np.float32)
        self.assertLessEqual(float((capa[..., :3] - capa[..., 3:4]).max()), 1e-5)
        self.assertGreaterEqual(float(capa.min()), 0.0)

    def test_giro_alrededor_de_la_persona(self):
        base = recortes.sticker(self.img, self.m, {"contorno": 10, "sombra": 0})
        gir = recortes.sticker(self.img, self.m, {"contorno": 10, "sombra": 0, "giro": 10})
        cy0, cx0 = np.argwhere(base[..., 3] > 0.5).mean(0)
        cy1, cx1 = np.argwhere(gir[..., 3] > 0.5).mean(0)
        self.assertLess(abs(cx0 - cx1) + abs(cy0 - cy1), 3.0)
        self.assertGreater(float(np.abs(base - gir).mean()), 0.001)

    def test_borde_del_cuadro_sin_contorno(self):
        m = np.zeros((self.H, self.W), np.float32)
        m[700:, 200:520] = 1.0               # persona cortada por abajo
        capa = recortes.sticker(self.img, m, {"contorno": 10, "sombra": 0})
        # en la última fila solo hay persona + contorno lateral, no una franja blanca a lo ancho
        fila = capa[-1, :, 3]
        self.assertLess(float((fila > 0.5).sum()), (520 - 200) + 2 * 10 * self.W / 1080 + 6)

    def test_sin_mascara_es_opaco(self):
        capa = recortes.sticker(self.img, None, {})
        self.assertTrue(np.all(capa[..., 3] == 1.0))
        np.testing.assert_allclose(capa[..., :3], self.img / 255.0, atol=1e-6)

    def test_sombra_debajo(self):
        capa = recortes.sticker(self.img, self.m, {"contorno": 10, "sombra": 0.6, "sombra_desfase": [0, 20]})
        # justo debajo del contorno hay sombra (alfa parcial), arriba no
        y_abajo = 520 + 200 + int(10 * 720 / 1080) + 8
        y_arriba = 520 - 200 - int(10 * 720 / 1080) - 8
        self.assertGreater(capa[y_abajo, 360, 3], 0.05)
        self.assertLess(capa[y_arriba, 360, 3], capa[y_abajo, 360, 3])

    def test_ocultar_tras_persona(self):
        capa = np.ones((self.H, self.W, 4), np.float32)
        out = recortes.ocultar_tras_persona(capa, self.m, suavizar=0)
        self.assertEqual(float(out[520, 360, 3]), 0.0)
        self.assertEqual(float(out[10, 10, 3]), 1.0)

    def test_freeze_y_pip(self):
        f = recortes.componer_freeze(self.img, self.m, {"contorno": 10}, t_local=0.05)
        self.assertEqual(f.shape, self.img.shape)
        self.assertEqual(f.dtype, np.uint8)
        self.assertLess(float(f[20, 20].mean()), float(self.img[20, 20].mean()))      # fondo apagado
        f0 = recortes.componer_freeze(self.img, None, {})
        self.assertEqual(f0.shape, self.img.shape)
        p = recortes.pip(self.img, self.m, {"forma": "redondeada", "escala": 0.3})
        self.assertEqual(p.shape[2], 4)
        self.assertEqual(float(p[0, 0, 3]), 0.0)                                       # esquina redondeada
        self.assertAlmostEqual(float(p[p.shape[0] // 2, p.shape[1] // 2, 3]), 1.0)
        c = recortes.pip(self.img, None, {"forma": "circulo", "escala": 0.2})
        self.assertEqual(float(c[0, 0, 3]), 0.0)
        s = recortes.pip(self.img, self.m, {"forma": "persona", "escala": 0.4})
        self.assertEqual(s.shape[2], 4)

    def test_curva_pop(self):
        self.assertAlmostEqual(st.curva_pop(0.0, 0.2), 0.9, places=5)
        self.assertEqual(st.curva_pop(0.3, 0.2), 1.0)
        self.assertGreater(max(st.curva_pop(t / 100, 0.2) for t in range(20)), 1.0)


class TestIndice(unittest.TestCase):
    def setUp(self):
        import cv2
        self.dir = tempfile.mkdtemp(prefix="deveyes_h_")
        self.idx = {"formato": recortes.FORMATO_INDICE, "fps": 30.0, "ancho": 8, "alto": 6, "carpeta": self.dir,
                    "clave": "k", "metodo": "x", "cuadros": {}}
        for j, v in ((10, 0), (12, 200), (13, 255)):
            n = f"m_{j:06d}.png"
            cv2.imwrite(os.path.join(self.dir, n), np.full((6, 8), v, np.uint8))
            self.idx["cuadros"][str(j)] = n

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_cuadros_y_mezcla(self):
        self.assertAlmostEqual(float(recortes.mascara_cuadro(self.idx, 12)[0, 0]), 200 / 255, places=5)
        self.assertAlmostEqual(float(recortes.mascara_cuadro(self.idx, 11)[0, 0]), 100 / 255, places=5)  # mezcla
        self.assertAlmostEqual(float(recortes.mascara_cuadro(self.idx, 3)[0, 0]), 0.0)                   # extremo
        self.assertAlmostEqual(float(recortes.mascara_cuadro(self.idx, 99)[0, 0]), 1.0)

    def test_tiempo_a_cuadro(self):
        # t = 12/30 exacto (con error de coma flotante) es el cuadro 12; t un poco antes es el 11
        self.assertAlmostEqual(float(recortes.mascara(self.idx, 0.4)[0, 0]), 200 / 255, places=5)
        self.assertAlmostEqual(float(recortes.mascara(self.idx, 0.39)[0, 0]), 100 / 255, places=5)
        m = recortes.mascara(self.idx, 0.4, tam=(16, 12))
        self.assertEqual(m.shape, (12, 16))
        self.assertEqual(m.dtype, np.float32)

    def test_vacio(self):
        v = {"formato": recortes.FORMATO_INDICE, "cuadros": {}, "n": 0}
        self.assertIsNone(recortes.mascara(v, 1.0))
        self.assertEqual(recortes.mascara(v, 1.0, tam=(4, 3)).shape, (3, 4))
        self.assertEqual(float(recortes.mascara(v, 1.0, tam=(4, 3)).max()), 0.0)

    def test_huella(self):
        self.assertEqual(recortes.huella(self.idx)[-1], "k")
        self.assertNotEqual(recortes.huella(self.idx), recortes.huella(dict(self.idx, clave="otra")))


class TestLectorYTuberia(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp(prefix="deveyes_h_")
        cls.num = os.path.join(cls.dir, "numeros.mp4")       # cada cuadro N con gris 3N: se reconoce por su media
        _video_sintetico(cls.num, w=64, h=64, dur=2.0, expr="20+3*N")
        cls.disco = os.path.join(cls.dir, "disco.mp4")
        _video_sintetico(cls.disco)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def test_sondear(self):
        info = lector.sondear(self.disco)
        self.assertEqual((info["ancho"], info["alto"]), (160, 288))
        self.assertAlmostEqual(info["fps"], 30.0)
        self.assertEqual(info["n_cuadros"], 45)

    def test_leer_cuadro_exacto(self):
        """La trampa de la v2 (-ss k/fps + 0.001 da el cuadro k+1): aquí leer(j0..) da exactamente j0."""
        ref = [float(im.mean()) for _, im in lector.leer(self.num, 0, 59, 30.0, (64, 64))]
        self.assertEqual(len(ref), 60)
        for j0 in (1, 17, 30, 44):
            got = [(j, float(im.mean())) for j, im in lector.leer(self.num, j0, j0 + 3, 30.0, (64, 64))]
            self.assertEqual([j for j, _ in got], list(range(j0, j0 + 4)))
            for j, v in got:
                self.assertAlmostEqual(v, ref[j], delta=0.6, msg=f"cuadro {j}")
        self.assertIsNotNone(lector.leer_uno(self.num, 59, 30.0, (64, 64)))

    def _preparar(self, cache, **kw):
        with mock.patch.object(modelos, "Segmentador", SegFalso), \
                mock.patch.object(modelos, "disponible", lambda nombre="selfie": True):
            return recortes.preparar(self.disco, 0.2, 0.8, 30, cache, **kw)

    def test_preparar_completo_y_cache(self):
        cache = os.path.join(self.dir, "cache")
        t = time.perf_counter()
        idx = self._preparar(cache)
        t1 = time.perf_counter() - t
        self.assertEqual(idx["formato"], "deveyes-mascaras/1")
        self.assertEqual((idx["ancho"], idx["alto"]), (160, 288))
        self.assertEqual(idx["j0"], 6 - recortes.MARGEN)
        self.assertEqual(idx["n"], idx["j1"] - idx["j0"] + 1)
        self.assertTrue(os.path.isfile(os.path.join(idx["carpeta"], "indice.json")))
        with open(os.path.join(idx["carpeta"], "indice.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["clave"], idx["clave"])
        # la máscara sigue al disco (IoU alto) en coordenadas de fuente
        for j in (8, 15, 24):
            m = recortes.mascara_cuadro(idx, j)
            ref = _disco(160, 288, 50 + j * 1.5, 150, 45) > 0.5
            iou = float(((m > 0.5) & ref).sum() / max(1, ((m > 0.5) | ref).sum()))
            self.assertGreater(iou, 0.9, f"cuadro {j}: IoU {iou:.3f}")
        self.assertIn("parpadeo_cuadro_media", idx["medidas"])
        # segunda vez: de la caché, sin recalcular
        t = time.perf_counter()
        idx2 = self._preparar(cache)
        self.assertEqual(idx2["carpeta"], idx["carpeta"])
        self.assertLess(time.perf_counter() - t, max(0.5, t1 / 2))
        # sin restos temporales ni candados
        resto = [n for n in os.listdir(os.path.join(cache, "recortes")) if ".tmp" in n or n.endswith(".lock")]
        self.assertEqual(resto, [])

    def test_estabilidad_temporal(self):
        """Con la imagen quieta, el ruido por cuadro del modelo casi no llega a la máscara."""
        quieto = os.path.join(self.dir, "quieto.mp4")
        _video_sintetico(quieto, dur=1.0, expr="if(lte((X-80)^2+(Y-150)^2\\,45^2)\\,215\\,35)+mod(N\\,2)")
        cuadros = [rgb.copy() for _, rgb in lector.leer(quieto, 0, 29, 30.0, (160, 288))]

        def correr():
            with mock.patch.object(modelos, "Segmentador", SegFalso):
                p = video.Procesador((160, 288))
                out = [p.paso(rgb) for rgb in cuadros]
            return float(np.mean([np.abs(out[k] - out[k - 1]).mean() for k in range(5, len(out))]))

        con = correr()
        with mock.patch.object(video, "ALFA_1", 0.0), mock.patch.object(video, "ALFA_2", 0.0):
            sin = correr()
        self.assertLess(con, sin * 0.7, (con, sin))
        # determinista: la misma secuencia da lo mismo
        self.assertEqual(con, correr())

    def test_alta_y_freeze(self):
        cache = os.path.join(self.dir, "cache_alta")
        from videostudio.recortes import matting
        with mock.patch.object(modelos, "Segmentador", SegFalso), \
                mock.patch.object(modelos, "disponible", lambda nombre="selfie": True), \
                mock.patch.object(matting, "USAR_MATTING", os.environ.get("DEVEYES_PRUEBAS_PESADAS") == "1"):
            fz = recortes.freeze(self.disco, 0.5, cache)
        self.assertEqual(fz["calidad"], "alta")
        self.assertEqual(fz["n"], 1)
        self.assertEqual(list(fz["cuadros"]), ["15"])
        m = recortes.mascara(fz, 0.5)
        ref = _disco(160, 288, 50 + 15 * 1.5, 150, 45) > 0.5
        iou = float(((m > 0.5) & ref).sum() / max(1, ((m > 0.5) | ref).sum()))
        self.assertGreater(iou, 0.9)

    def test_sin_modelo_es_neutro(self):
        with mock.patch.object(modelos, "disponible", lambda nombre="selfie": False):
            idx = recortes.preparar(self.disco, 0, 1, 30, os.path.join(self.dir, "c2"))
        self.assertEqual(idx["n"], 0)
        self.assertEqual(idx["metodo"], "ninguno")
        self.assertTrue(idx["avisos"])
        self.assertIsNone(recortes.mascara(idx, 0.5))
        idx = recortes.preparar(os.path.join(self.dir, "no_existe.mp4"), 0, 1, 30, self.dir)
        self.assertEqual(idx["n"], 0)

    def test_calidad_invalida(self):
        with self.assertRaises(ValueError):
            recortes.preparar(self.disco, 0, 1, 30, self.dir, calidad="ultra")


if __name__ == "__main__":
    unittest.main()
