# -*- coding: utf-8 -*-
import os
import tempfile
import unittest
from unittest import mock

from videostudio import lienzo
from videostudio.lienzo import objetos
from videostudio.lienzo.tests.test_lienzo import EJ, G

COD = """const ROJO = "#f00";
function diente(U, X, Y) { U.circ(X, Y, 9, ROJO); }
// objeto: engrane rojo que gira
function engrane(U, X, Y, s, o = {}) { const { giro = 0 } = o; U.circ(X, Y, s, ROJO); const t = "}"; diente(U, X + s, Y); /* } */ }
// objeto: usa la película
function malo(U, X, Y, s) { cuadro(U.x, 0, U); }
function suelto(U, X, Y) { U.circ(X, Y, 5, "#000"); }
function cuadro(x, T, U) { U.fondo("#fff"); engrane(U, 540, 900, 300); suelto(U, 1, 1); }
"""


class ObjetosTest(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        for q in (mock.patch.object(objetos, "carpeta", lambda: os.path.join(t.name, "objetos")), mock.patch.object(objetos, "miniatura", lambda o, p: b"jpg")):
            q.start()
            self.addCleanup(q.stop)

    def test_extrae_con_lo_que_usa(self):
        o = objetos.extraer(COD)
        self.assertEqual([x["nombre"] for x in o], ["engrane"])
        for x in ("function engrane", "function diente", "const ROJO"):
            self.assertIn(x, o[0]["codigo"])
        self.assertNotIn("suelto", o[0]["codigo"])
        self.assertEqual(lienzo.validar(o[0]["codigo"] + "\nfunction cuadro(){}"), [])
        self.assertEqual([x["nombre"] for x in objetos.extraer(EJ)], ["latte"])      # el ejemplo enseña el formato que se guarda
        self.assertEqual(objetos.extraer("// objeto: roto\nfunction a(U, X) { {"), [])

    def test_guarda_reusa_y_borra(self):
        self.assertEqual(objetos.guardar_de(COD, G), ["engrane@1"])
        self.assertEqual(objetos.guardar_de(COD, G), ["engrane@1"])                  # no se duplica
        self.assertEqual(objetos.guardar_de(COD.replace("9, ROJO", "10, ROJO"), G), ["engrane@2"])
        g = {**G, "escenas": [{"voz": "a", "elementos": ["engrane rojo que gira"]}]}
        self.assertIn("function engrane", objetos.referencia(g))
        self.assertEqual(objetos.referencia({**G, "escenas": [{"voz": "a", "elementos": ["pastel de bodas"]}]}), "")
        self.assertTrue(objetos.ruta_miniatura("engrane@1"))
        for malo in ("../../x", "engrane@1/../y", "C:\\x", ""):
            self.assertIsNone(objetos.ruta_miniatura(malo))
            self.assertFalse(objetos.borrar(malo))
        self.assertTrue(objetos.borrar("engrane@1"))
        self.assertEqual(len(objetos.lista()), 1)

    def test_lo_peligroso_o_vacio_no_se_guarda(self):
        self.assertEqual(objetos.guardar_de(COD.replace('U.circ(X, Y, 9, ROJO)', 'fetch("x")'), G), [])
        with mock.patch.object(objetos, "miniatura", lambda o, p: None):
            self.assertEqual(objetos.guardar_de(COD, G), [])


@unittest.skipUnless(os.environ.get("DEVEYES_PRUEBAS_PESADAS") == "1", "define DEVEYES_PRUEBAS_PESADAS=1")
class MiniaturaTest(unittest.TestCase):
    def test_se_dibuja_sola(self):
        pal = G["direccion"]["paleta"]
        self.assertGreater(len(objetos.miniatura(objetos.extraer(EJ)[0], pal)), 3000)
        self.assertIsNone(objetos.miniatura({"nombre": "a", "descripcion": "vacío", "codigo": "function a(U){}"}, pal))
        self.assertIsNone(objetos.miniatura({"nombre": "a", "descripcion": "roto", "codigo": "function a(U){U.nada()}"}, pal))


if __name__ == "__main__":
    unittest.main()
