# -*- coding: utf-8 -*-
import io
import os
import unittest
from unittest import mock

from videostudio import lienzo, movimiento as mv
from videostudio.lienzo import maqueta
from videostudio.lienzo.tests.test_lienzo import EJ, G

COD = "function toma(x, i, U) { U.fondo(U.pal[i]); U.circ(U.cx, U.cy, 300, U.pal[3 - i]); }"


class MaquetaTest(unittest.TestCase):
    def test_valida(self):
        self.assertEqual(maqueta.validar(COD), [])
        for malo in (None, "", "function cuadro(){}", COD + "\nfunction cuadro(){}", "function toma(){window.x}", "function toma(){Math.random()}"):
            self.assertTrue(maqueta.validar(malo), malo)
        self.assertEqual(mv.validar(maqueta.pieza(G, COD)), [])
        self.assertIn("function toma", maqueta.prompt())

    def test_mira_corrige_y_ensena_la_corregida(self):
        resp = iter([{"codigo": COD}, {"puntaje": 6, "problemas": ["a"], "codigo": COD + "//2"}, {"puntaje": 7, "problemas": ["b"], "codigo": COD + "//3"}])
        with mock.patch.object(maqueta, "imagen", return_value=b"jpg"), mock.patch.object(maqueta, "revisada", return_value=(b"jpg", [])):
            r = maqueta.crear(G, llamar=lambda t, i, e, et: {"json": next(resp)})
        self.assertTrue(r["codigo"].endswith("//3"))

    def test_un_cambio_es_una_llamada(self):
        resp = iter([{"codigo": COD + "//azul"}])
        with mock.patch.object(maqueta, "imagen", return_value=b"jpg"), mock.patch.object(maqueta, "revisada", return_value=(b"jpg", [])):
            self.assertTrue(maqueta.crear(G, codigo=COD, cambios="azul", llamar=lambda t, i, e, et: {"json": next(resp)})["codigo"].endswith("azul"))

    def test_la_pelicula_anima_lo_autorizado(self):
        pedidos = []

        def llamar(t, i, e, et):
            pedidos.append(t)
            return {"json": {"codigo": EJ} if not i else {"puntaje": 9, "problemas": [], "codigo": None}}
        with mock.patch.object(lienzo, "_hoja", return_value=(b"jpg", [])), mock.patch.object(mv, "preparar_voz"):
            lienzo.crear(G, maqueta=COD, musica=False, llamar=llamar)
        self.assertIn("MOCK-UP YA AUTORIZADO", pedidos[0])
        self.assertIn(COD, pedidos[0])


@unittest.skipUnless(os.environ.get("DEVEYES_PRUEBAS_PESADAS") == "1", "define DEVEYES_PRUEBAS_PESADAS=1")
class DibujaTest(unittest.TestCase):
    def test_un_cuadro_por_escena(self):
        from PIL import Image
        im = Image.open(io.BytesIO(maqueta.imagen(G, COD))).convert("RGB")
        n = len(G["escenas"])
        cols = {im.getpixel((int(im.width * (i + .5) / n), int(im.height * .1))) for i in range(n)}
        self.assertEqual(len(cols), n)


if __name__ == "__main__":
    unittest.main()
