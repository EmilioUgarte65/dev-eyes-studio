# -*- coding: utf-8 -*-
"""Pruebas de capas `deveyes-capa/1` sin navegador: cajas, eventos, alfa recto <-> premultiplicado, FFV1 y huella.

    python -W ignore -m unittest videostudio.escenas.tests.test_capa
"""
from __future__ import annotations

import os
import shutil
import tempfile
import threading
import unittest

import numpy as np

from videostudio.escenas import capa as C
from videostudio.escenas import motor as M

EJEMPLO = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ejemplos", "demo_circulo")


class TestCajasEventos(unittest.TestCase):
    def test_limpiar_caja(self):
        self.assertEqual(C.limpiar_caja([0.1, 0.2, 0.3, 0.4]),
                         {"x": 0.1, "y": 0.2, "w": 0.3, "h": 0.4, "tipo": "grafico"})
        self.assertEqual(C.limpiar_caja({"x": 0, "y": 0, "w": 1, "h": 1, "tipo": "texto"})["tipo"], "texto")
        self.assertEqual(C.limpiar_caja({"x": 0, "y": 0, "w": 1, "h": 1, "tipo": "<b>"})["tipo"], "grafico")
        for mala in (None, "x", [1, 2], {"x": 0, "y": 0, "w": -1, "h": 1}, {"x": float("nan"), "y": 0, "w": 1, "h": 1},
                     {"x": 9, "y": 9, "w": 1, "h": 1}, {"x": True, "y": 0, "w": 1, "h": 1}):
            self.assertIsNone(C.limpiar_caja(mala), mala)

    def test_cajas_rle(self):
        c1 = {"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2, "tipo": "texto"}
        c2 = {"x": 0.5, "y": 0.5, "w": 0.1, "h": 0.1, "tipo": "logo"}
        por = {0: [c1], 1: [c1, c2], 2: [c1, c2], 4: [c1], "5": [c1]}
        r = C.cajas_rle(por, list(range(6)))
        self.assertIn({"n0": 0, "n1": 2, "x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2, "tipo": "texto"}, r)
        self.assertIn({"n0": 1, "n1": 2, "x": 0.5, "y": 0.5, "w": 0.1, "h": 0.1, "tipo": "logo"}, r)
        self.assertIn({"n0": 4, "n1": 5, "x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2, "tipo": "texto"}, r)
        self.assertEqual(len(r), 3)

    def test_eventos(self):
        evs = C.limpiar_eventos([{"t": 1.0, "tipo": "Golpe Fuerte!", "fuerza": 9, "caja": [0, 0, 0.5, 0.5]},
                                 {"t": 0.2, "tipo": "aparece"}, {"t": 5.0, "tipo": "fuera"}, {"tipo": "sin_t"},
                                 "basura", {"t": "1", "tipo": "x"}], dur=2.0)
        self.assertEqual([e["t"] for e in evs], [0.2, 1.0])
        self.assertEqual(evs[1]["tipo"], "golpe_fuerte_")
        self.assertEqual(evs[1]["fuerza"], 3)
        self.assertEqual(evs[0]["fuerza"], 1)
        self.assertEqual(evs[1]["caja"], [0.0, 0.0, 0.5, 0.5])
        self.assertEqual(C.limpiar_eventos("no lista", 1.0), [])


class TestAlfa(unittest.TestCase):
    def test_premultiplicado(self):
        bgra = np.array([[[0, 0, 255, 128], [255, 0, 0, 255], [10, 20, 30, 0]]], np.uint8)
        pm = C.a_premultiplicado(bgra)
        self.assertEqual(pm.dtype, np.float32)
        np.testing.assert_allclose(pm[0, 0], [128 / 255, 0, 0, 128 / 255], atol=1e-6)
        np.testing.assert_allclose(pm[0, 1], [0, 0, 1, 1], atol=1e-6)
        np.testing.assert_allclose(pm[0, 2], [0, 0, 0, 0], atol=1e-6)

    def test_bajada_premultiplicada_sin_halo(self):
        # 2×2 con dos píxeles rojos opacos y dos transparentes NEGROS: el promedio recto ingenuo daría rojo oscuro
        sup = np.zeros((2, 2, 4), np.uint8)
        sup[0, :] = [0, 0, 255, 255]
        pm = M._bajar_premult(sup, 1, 1)
        recto = np.frombuffer(M._a_recto_bgra(pm), np.uint8)
        # rojo (254-255) con alfa 0.5, sin halo oscuro (el promedio recto ingenuo daría 128 de rojo)
        self.assertEqual([int(recto[0]), int(recto[1]), int(recto[3])], [0, 0, 128])
        self.assertGreaterEqual(int(recto[2]), 254)
        lleno = C.a_premultiplicado(recto.reshape(1, 1, 4))
        np.testing.assert_allclose(lleno[0, 0], [0.5, 0, 0, 0.5], atol=1 / 255)


class TestCodificador(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="deveyes_s1_capa_")

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def test_ffv1_ida_y_vuelta_desordenado(self):
        W, H, n = 32, 16, 6
        cuadros = []
        for i in range(n):
            f = np.zeros((H, W, 4), np.uint8)
            f[..., 3] = (np.arange(W)[None, :] * 8 + i) % 256
            f[..., 2] = 255
            f[2:5, 2:5] = [i * 10, 20, 30, 77]
            cuadros.append(f)
        ruta = os.path.join(self.d, "capa.mkv")
        cod = C.Codificador(ruta, W, H, 30, list(range(n)))
        hilos = [threading.Thread(target=cod.escribir, args=(i, cuadros[i].tobytes())) for i in reversed(range(n))]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join(30)
        cod.cerrar()
        man = {"formato": C.FORMATO, "W": W, "H": H, "fps": 30.0, "n": n, "ruta": ruta}
        leidos = [b for _, b in C.iterar(man, recto=True)]
        self.assertEqual(len(leidos), n)
        for i in range(n):
            np.testing.assert_array_equal(leidos[i], cuadros[i])          # sin pérdida y en orden
        np.testing.assert_array_equal(C.leer_cuadro(man, 4, recto=True), cuadros[4])
        pm = C.leer_cuadro(man, 3)
        self.assertEqual(pm.shape, (H, W, 4))
        with self.assertRaises(IndexError):
            C.leer_cuadro(man, n)

    def test_cuadro_de_tamano_incorrecto(self):
        cod = C.Codificador(os.path.join(self.d, "x.mkv"), 8, 8, 30, [0])
        try:
            with self.assertRaises(ValueError):
                cod.escribir(0, b"123")
            with self.assertRaises(ValueError):
                cod.escribir(5, bytes(8 * 8 * 4))
        finally:
            cod.cerrar(ok=False)

    def test_unir_tramos(self):
        W, H = 16, 8
        partes = []
        for k in range(2):
            ruta = os.path.join(self.d, f"p{k}.mkv")
            cod = C.Codificador(ruta, W, H, 30, [k * 3 + i for i in range(3)])
            for i in range(3):
                cod.escribir(k * 3 + i, bytes([k * 3 + i]) * (W * H * 4))
            cod.cerrar()
            partes.append(ruta)
        final = os.path.join(self.d, "u.mkv")
        C.unir(partes, final)
        man = {"formato": C.FORMATO, "W": W, "H": H, "fps": 30.0, "n": 6, "ruta": final}
        self.assertEqual([int(b[0, 0, 0]) for _, b in C.iterar(man, recto=True)], [0, 1, 2, 3, 4, 5])


class TestMotorSinNavegador(unittest.TestCase):
    def test_medidas_css(self):
        self.assertEqual(M._medidas_css(1080, 1920), (1080, 1920))
        self.assertEqual(M._medidas_css(540, 960), (1080, 1920))
        self.assertEqual(M._medidas_css(1920, 1080), (1920, 1080))
        self.assertEqual(M._medidas_css(720, 1280), (1080, 1920))

    def test_trabajadores(self):
        self.assertEqual(M._trabajadores(30, None, "lienzo"), 1)
        self.assertEqual(M._trabajadores(600, None, "lienzo"), 2)
        self.assertEqual(M._trabajadores(600, 8, "lienzo"), 2)       # tope: 2 navegadores
        self.assertEqual(M._trabajadores(600, None, "dom"), 1)
        self.assertEqual(M._trabajadores(1, 2, "lienzo"), 1)

    def test_rutas_salida(self):
        d, a, j = M._rutas_salida(os.path.join("x", "y"))
        self.assertEqual((a, os.path.basename(j)), ("capa.mkv", "capa.json"))
        d, a, j = M._rutas_salida(os.path.join("x", "titulo.mkv"))
        self.assertEqual((a, os.path.basename(j)), ("titulo.mkv", "titulo.json"))

    def test_json_en_html(self):
        s = M._json_en_html({"texto": "</script><script>alert(1)</script>&"})
        self.assertNotIn("<", s)
        self.assertNotIn(">", s)
        self.assertNotIn("&", s)

    def _render(self, **kw):
        base = dict(W=64, H=64, fps=30, dur=1.0, desde=0.0, hasta=None, salida="", supermuestreo=2, trabajadores=None,
                    progreso=None, semilla=0, vista_previa=False, recursos=None, base_dir=None, gpu="auto",
                    desenfoque=True, obturador=0.8, max_subcuadros=8, timeout=None, puerto=None, modo=None)
        base.update(kw)
        params = base.pop("params", {})
        return M._Render(EJEMPLO, params, **base)

    def test_ventana_y_huella(self):
        r = self._render()
        self.assertEqual(r.n, 30)
        self.assertEqual(self._render(desde=0.5).n, 15)
        self.assertEqual(self._render(desde=0.2, hasta=0.4).n, 6)
        self.assertEqual(self._render(fps=24, dur=1.01).n, 25)
        h = r.huella()
        self.assertEqual(h, self._render().huella())
        self.assertNotEqual(h, self._render(params={"texto": "OTRO"}).huella())
        self.assertNotEqual(h, self._render(W=128).huella())
        self.assertNotEqual(h, self._render(semilla=3).huella())
        pv = self._render(vista_previa=True)
        self.assertEqual((pv.ss, pv.desenfoque), (1, False))
        self.assertEqual(r.params["color"], "#FFC400")             # defecto del manifest
        self.assertEqual(self._render(params={"texto": "X"}).params["texto"], "X")
        self.assertEqual(r.modo, "lienzo")

    def test_tiempos_invalidos(self):
        from videostudio.escenas import EscenaError
        for kw in ({"dur": 0}, {"fps": 0}, {"desde": 2.0}, {"hasta": 5.0}, {"W": 1}):
            with self.assertRaises(EscenaError):
                self._render(**kw)

    def test_recursos(self):
        d = tempfile.mkdtemp(prefix="deveyes_s1_rec_")
        try:
            png = os.path.join(d, "logo.png")
            with open(png, "wb") as fh:
                fh.write(b"\x89PNG\r\n\x1a\n")
            man = {"parametros": [{"id": "logo", "tipo": "imagen"}, {"id": "pantallas", "tipo": "fuentes"},
                                  {"id": "texto", "tipo": "texto"}]}
            serv, urls = M._recursos(EJEMPLO, man, {"logo": "logo.png", "pantallas": [png, png], "texto": "logo.png"},
                                     None, d)
            self.assertEqual(urls["logo"], "__recursos/logo")
            self.assertEqual(urls["pantallas"], ["__recursos/pantallas~0", "__recursos/pantallas~1"])
            self.assertNotIn("texto", urls)                      # un texto nunca se sirve como archivo
            self.assertEqual(serv["logo"], os.path.realpath(png))
            from videostudio.escenas import EscenaError
            with self.assertRaises(EscenaError):
                M._recursos(EJEMPLO, man, {"logo": "no_existe.png"}, None, d)
            with self.assertRaises(EscenaError):
                M._recursos(EJEMPLO, man, {"logo": os.path.join(d, "x.exe")}, None, d)
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_modo_dom_declarado(self):
        dom = os.path.join(os.path.dirname(os.path.abspath(__file__)), "elementos", "dom")
        self.assertEqual(M._modo_declarado(dom, {}, "escena.js"), "dom")
        self.assertEqual(M._modo_declarado(EJEMPLO, {}, "escena.js"), "lienzo")
        self.assertEqual(M._modo_declarado(EJEMPLO, {"modo": "dom"}, "escena.js"), "dom")


class TestBarrido(unittest.TestCase):
    def test_solo_perfiles_de_procesos_muertos(self):
        import psutil
        from videostudio.escenas import navegador as NV
        raiz = tempfile.mkdtemp(prefix="deveyes_s1_barrido_")
        try:
            def perfil(nombre, dueno=None, viejo=False):
                d = os.path.join(raiz, NV.PREFIJO + nombre)
                os.makedirs(os.path.join(d, "perfil_0"))
                if dueno is not None:
                    with open(os.path.join(d, NV.DUENO), "w", encoding="utf-8") as fh:
                        fh.write(str(dueno))
                if viejo:
                    t = os.path.getmtime(d) - 7 * 3600
                    os.utime(d, (t, t))
                return d
            muerto = 4_000_000
            while psutil.pid_exists(muerto):
                muerto += 7
            vivo = perfil("vivo", os.getpid())
            de_muerto = perfil("muerto", muerto)
            nuevo_sin = perfil("nuevo_sin_dueno")
            viejo_sin = perfil("viejo_sin_dueno", viejo=True)
            self.assertEqual(NV.barrer_huerfanos(raiz), 2)
            self.assertTrue(os.path.isdir(vivo))
            self.assertTrue(os.path.isdir(nuevo_sin))
            self.assertFalse(os.path.exists(de_muerto))
            self.assertFalse(os.path.exists(viejo_sin))
        finally:
            shutil.rmtree(raiz, ignore_errors=True)


class TestServidor(unittest.TestCase):
    def test_rutas_y_puerto(self):
        import urllib.error
        import urllib.request
        from videostudio.escenas.servidor import Servidor, Sesion
        recibidos = []
        ses = Sesion(id_url="demo", carpeta=EJEMPLO, pagina_de=lambda k, p: "<html></html>",
                     al_cuadro=lambda k, n, b: recibidos.append((k, n, bytes(b))), ancho=4, alto=2)
        with self.assertRaises(ValueError):
            Servidor(ses, 8765)
        srv = Servidor(ses, 0).iniciar()
        try:
            def get(ruta):
                try:
                    with urllib.request.urlopen(srv.base + ruta, timeout=10) as r:
                        return r.status, r.headers, r.read()
                except urllib.error.HTTPError as ex:
                    return ex.code, ex.headers, b""
            st, hd, cuerpo = get("/elemento/demo/escena.js")
            self.assertEqual(st, 200)
            self.assertIn("default-src 'none'", hd["Content-Security-Policy"])
            self.assertEqual(get("/elemento/demo/__motor/motor.js")[0], 200)
            self.assertEqual(get("/vendor/three/three.module.js")[0], 200)
            for mala in ("/elemento/demo/../__init__.py", "/elemento/demo/%2e%2e/__init__.py", "/elemento/otro/escena.js",
                         "/r?ruta=C:/Windows/win.ini", "/elemento/demo/__salida/x", "/vendor/three/../../render.html"):
                self.assertEqual(get(mala)[0], 404, mala)
            self.assertTrue(ses.rechazados)
            import zlib
            caja = bytes(range(2 * 1 * 4))
            co = zlib.compressobj(6, zlib.DEFLATED, -15)
            z = co.compress(caja) + co.flush()
            req = urllib.request.Request(srv.base + ses.salida + "cuadroz/0/7/2/1/2/1", data=z, method="POST")
            with urllib.request.urlopen(req, timeout=10) as r:
                self.assertEqual(r.status, 200)
            k, n, b = recibidos[-1]
            self.assertEqual((k, n), (0, 7))
            f = np.frombuffer(b, np.uint8).reshape(2, 4, 4)
            self.assertEqual(int(f[1, 2, 0]), 0)
            self.assertEqual(list(f[1, 3]), [4, 5, 6, 7])
            self.assertEqual(int(f[0].sum()), 0)
            req = urllib.request.Request(srv.base + "/elemento/demo/__salida/token_falso/vacio/0/1", data=b"", method="POST")
            with self.assertRaises(urllib.error.HTTPError):
                urllib.request.urlopen(req, timeout=10)
        finally:
            srv.cerrar()


if __name__ == "__main__":
    unittest.main()
