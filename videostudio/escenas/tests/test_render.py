# -*- coding: utf-8 -*-
"""Pruebas del motor de escenas con navegador real (Edge headless vía Playwright).

- `TestHumo` (siempre que haya Edge + Playwright; ~10 s): un render diminuto por SwiftShader con borde
  semitransparente, cajas y alfa recto/premultiplicado.
- `TestPesadas` (solo con `DEVEYES_PRUEBAS_PESADAS=1`; varios minutos): determinismo (bytes idénticos, también entre
  1 y 2 navegadores), red bloqueada y registrada, eventos(), three.js con desenfoque de movimiento, modo dom, caché,
  «Cancelar» y velocidad 1080×1920 por GPU (≥ 10 c/s en el bucle).

    python -W ignore -m unittest videostudio.escenas.tests.test_render
    $env:DEVEYES_PRUEBAS_PESADAS="1"; python -W ignore -m unittest videostudio.escenas.tests.test_render
"""
from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
import threading
import time
import unittest

import numpy as np

from videostudio import escenas
from videostudio.escenas import capa as C

AQUI = os.path.dirname(os.path.abspath(__file__))
ELEMENTOS = os.path.join(AQUI, "elementos")
EJEMPLO = os.path.join(os.path.dirname(AQUI), "ejemplos", "demo_circulo")
PESADAS = os.environ.get("DEVEYES_PRUEBAS_PESADAS") == "1"


def _md5_cuadros(man) -> list[str]:
    return [hashlib.md5(b.tobytes()).hexdigest() for _, b in C.iterar(man, recto=True)]


@unittest.skipUnless(escenas.disponible(), "sin Edge/Chrome o sin Playwright")
class TestHumo(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="deveyes_s1_humo_")

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def test_borde_semitransparente(self):
        man = escenas.render(os.path.join(ELEMENTOS, "borde"), {}, W=64, H=64, fps=30, dur=0.1,
                             salida=os.path.join(self.d, "borde"), gpu="swiftshader", cache=False)
        self.assertEqual(man["formato"], "deveyes-capa/1")
        self.assertEqual((man["codec"], man["pix_fmt"], man["alfa"], man["n"]), ("ffv1", "bgra", "recto", 3))
        self.assertTrue(os.path.isfile(man["ruta"]))
        self.assertTrue(os.path.isfile(os.path.join(self.d, "borde", "capa.json")))
        b = C.leer_cuadro(man, 1, recto=True)
        self.assertEqual(list(b[15, 15]), [0, 0, 255, 255])             # rojo opaco
        self.assertEqual(int(b[15, 20, 3]), 128)                        # borde: la mitad de cobertura
        self.assertGreaterEqual(int(b[15, 20, 2]), 254)                 # ... y sigue ROJO (sin halo oscuro)
        self.assertEqual(int(b[20, 20, 3]), 64)                         # esquina: un cuarto
        self.assertEqual(list(b[50, 50]), [255, 0, 0, 128])             # azul al 50 %
        self.assertEqual(list(b[5, 5]), [0, 0, 0, 0])
        pm = C.leer_cuadro(man, 1)                                      # lectura premultiplicada
        np.testing.assert_allclose(pm[15, 20], [0.5, 0, 0, 0.5], atol=1.5 / 255)
        np.testing.assert_allclose(pm[20, 20], [0.25, 0, 0, 0.25], atol=1.5 / 255)
        np.testing.assert_allclose(pm[50, 50], [0, 0, 0.5, 0.5], atol=1.5 / 255)
        self.assertEqual(man["cajas"], [{"n0": 0, "n1": 2, "x": 0.1562, "y": 0.1562, "w": 0.1719, "h": 0.1719,
                                         "tipo": "grafico"}])
        self.assertEqual(man["gpu"]["modo"], "swiftshader")
        self.assertIn("SwiftShader", man["gpu"]["renderer"] or "")


@unittest.skipUnless(PESADAS and escenas.disponible(), "pesadas: define DEVEYES_PRUEBAS_PESADAS=1 (y Edge + Playwright)")
class TestPesadas(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="deveyes_s1_pesadas_")

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def _r(self, nombre, carpeta=None, **kw):
        base = dict(W=270, H=480, fps=30, dur=1.0, gpu="gpu", cache=False)
        base.update(kw)
        params = base.pop("params", {})
        return escenas.render(carpeta or os.path.join(ELEMENTOS, nombre), params,
                              salida=os.path.join(self.d, f"{nombre}_{len(os.listdir(self.d))}"), **base)

    def test_determinismo_bytes_identicos(self):
        for gpu in ("gpu", "swiftshader"):
            a = self._r("tres_d", gpu=gpu, dur=0.7)
            b = self._r("tres_d", gpu=gpu, dur=0.7)
            self.assertEqual(_md5_cuadros(a), _md5_cuadros(b), f"{gpu}: dos renders del mismo cuadro difieren")
        # tramos: 2 navegadores == 1 navegador (función pura de t)
        uno = self._r("tres_d", dur=0.7, trabajadores=1)
        dos = self._r("tres_d", dur=0.7, trabajadores=2)
        self.assertEqual(dos["medidas"]["trabajadores"], 2)
        self.assertEqual(_md5_cuadros(uno), _md5_cuadros(dos))
        # desde/hasta: la ventana reproduce los mismos cuadros
        ven = self._r("tres_d", dur=0.7, desde=0.3, hasta=0.5, trabajadores=1)
        self.assertEqual(ven["n"], 6)
        self.assertEqual(_md5_cuadros(ven), _md5_cuadros(uno)[9:15])

    def test_red_bloqueada_y_registrada(self):
        man = self._r("red", W=64, H=64, dur=0.1, gpu="swiftshader")
        tipos = [e["tipo"] for e in man["eventos"]]
        self.assertIn("bloqueado", tipos)                    # el fetch (que esquivó el chequeo estático) falló
        self.assertIn("img_bloqueada", tipos)                # la imagen fuera de /elemento/<id>/ también
        reg = "\n".join(man["registro"])
        self.assertIn("fetch bloqueado: https://ejemplo.invalid/fuga", reg)
        self.assertIn("[csp]", reg)
        self.assertTrue(any("/otra/ruta.png" in b for b in man["bloqueados"]), man["bloqueados"])
        self.assertEqual(int(C.leer_cuadro(man, 0, recto=True)[10, 10, 1]), 255)   # pintó verde: no hubo fuga

    def test_eventos_y_cajas(self):
        evs = escenas.eventos(EJEMPLO, {}, W=1080, H=1920, dur=1.0, gpu="swiftshader")
        self.assertEqual(evs, [{"t": 0.0, "tipo": "aparece", "fuerza": 2}, {"t": 0.5, "tipo": "golpe", "fuerza": 1}])
        man = self._r("tres_d", dur=1.0)
        self.assertEqual(man["eventos"], [{"t": 0.5, "tipo": "golpe", "fuerza": 3, "caja": [0.3, 0.4, 0.4, 0.2]}])
        self.assertEqual(man["cajas"], [{"n0": 15, "n1": 29, "x": 0.25, "y": 0.35, "w": 0.5, "h": 0.3, "tipo": "logo"}])

    def test_desenfoque_de_movimiento(self):
        con = self._r("tres_d", dur=0.4)
        sin = self._r("tres_d", dur=0.4, desenfoque=False)
        a_con = C.leer_cuadro(con, 8, recto=True)[..., 3]
        a_sin = C.leer_cuadro(sin, 8, recto=True)[..., 3]
        semi_con = int(((a_con > 0) & (a_con < 255)).sum())
        semi_sin = int(((a_sin > 0) & (a_sin < 255)).sum())
        self.assertGreater(semi_con, 3 * max(1, semi_sin), "el desenfoque debe dejar estela semitransparente")

    def test_modo_dom(self):
        man = self._r("dom", W=270, H=480, dur=1.0, gpu="gpu")
        self.assertEqual(man["modo"], "dom")
        a0 = C.leer_cuadro(man, 0, recto=True)
        a29 = C.leer_cuadro(man, 29, recto=True)
        caja = (slice(200, 240), slice(22, 248))                 # zona del título (animación CSS de opacidad)
        self.assertLess(float(a0[caja][..., 3].mean()), float(a29[caja][..., 3].mean()) * 0.2)
        self.assertGreater(float(a29[caja][..., 3].mean()), 40)
        otra = self._r("dom", W=270, H=480, dur=1.0, gpu="gpu")
        self.assertEqual(_md5_cuadros(man), _md5_cuadros(otra))
        self.assertEqual(man["cajas"][0]["tipo"], "texto")

    def test_cache_y_huella(self):
        sal = os.path.join(self.d, "cache_demo")
        a = escenas.render(EJEMPLO, {"texto": "A"}, W=64, H=64, fps=30, dur=0.2, salida=sal, gpu="swiftshader")
        t = time.perf_counter()
        b = escenas.render(EJEMPLO, {"texto": "A"}, W=64, H=64, fps=30, dur=0.2, salida=sal, gpu="swiftshader")
        self.assertTrue(b.get("reusado"))
        self.assertLess(time.perf_counter() - t, 2.0)
        c = escenas.render(EJEMPLO, {"texto": "B"}, W=64, H=64, fps=30, dur=0.2, salida=sal, gpu="swiftshader")
        self.assertFalse(c.get("reusado"))
        self.assertNotEqual(a["huella"], c["huella"])
        self.assertEqual(escenas.huella(EJEMPLO, {"texto": "B"}, W=64, H=64, fps=30, dur=0.2), c["huella"])

    def test_cancelar(self):
        from videostudio.engine import procesos
        errores = []

        def correr():
            procesos.iniciar("s1_cancelar")          # la tarea vive solo en el contexto de este hilo
            try:
                self._r("llena", W=540, H=960, dur=20.0, gpu="swiftshader", trabajadores=1)
            except Exception as ex:
                errores.append(ex)
        h = threading.Thread(target=correr)
        h.start()
        time.sleep(8)
        t = time.perf_counter()
        procesos.cancelar("s1_cancelar")
        h.join(30)
        try:
            self.assertFalse(h.is_alive())
            self.assertLess(time.perf_counter() - t, 10.0)
            self.assertTrue(errores and isinstance(errores[0], (procesos.Cancelado, escenas.EscenaError)), errores)
            import psutil
            fin = time.time() + 15
            while time.time() < fin:                    # ni Edge ni el driver de Playwright quedan vivos
                vivos = [c for c in psutil.Process().children(recursive=True)
                         if c.name().lower().startswith(("msedge", "node"))]
                if not vivos:
                    break
                time.sleep(0.5)
            self.assertEqual(vivos, [])
        finally:
            procesos.terminar("s1_cancelar")

    def test_velocidad_1080x1920_gpu(self):
        man = escenas.render(EJEMPLO, {}, W=1080, H=1920, fps=30, dur=3.0, salida=os.path.join(self.d, "vel"),
                             gpu="gpu", cache=False)
        m = man["medidas"]
        print(f"\n  1080×1920 2× GPU: bucle {m['cuadros_s_bucle']} c/s, total {m['cuadros_s']} c/s, {m['mb_s']} MB/s")
        self.assertIn("D3D11", man["gpu"]["renderer"] or "")
        self.assertGreaterEqual(m["cuadros_s_bucle"], 10.0)


if __name__ == "__main__":
    unittest.main()
