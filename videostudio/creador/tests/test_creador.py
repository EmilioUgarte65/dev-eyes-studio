# -*- coding: utf-8 -*-
"""Guion y autor de elementos, sin red ni tokens (Claude y el motor de dibujo son falsos)."""
import os
import sys
import types
import unittest
from unittest import mock

from videostudio.creador import autor, guion

GUION = {"concepto": "la luna sale temprano por culpa del café", "dur": 14, "aspecto": "9:16", "escenas": [
    {"voz": "[curious] Son las cinco… ¿y la luna ya salió?", "se_ve": "Caen banderines y se mecen; la luna se asoma tras el techo.",
     "elementos": ["banderines", "luna que guiña"]},
    {"voz": "[excited] Porque este viernes tu latte viene con otro.", "se_ve": "La taza tiembla y se parte en dos tazas llenas.",
     "elementos": ["taza con vapor", "Banderines"]},
    {"voz": "[laughing] ¿O los dos para ti? No juzgamos. Café Luna.", "se_ve": "Una clienta abraza las dos tazas; la luna bebe un sorbo.",
     "elementos": ["clienta"], "texto": "solo viernes"}]}


class GuionTest(unittest.TestCase):
    def test_bueno(self):
        self.assertEqual(guion.revisar(GUION), {"errores": [], "consejos": []})
        self.assertEqual([x["que"] for x in guion.elementos(GUION)], ["banderines", "luna que guiña", "taza con vapor", "clienta"])
        self.assertEqual(guion.elementos(GUION)[0]["escenas"], [1, 2])

    def test_plano(self):
        malo = {"concepto": "promo de la cafetería", "dur": 30, "escenas": [
            {"voz": "Bienvenidos a la cafetería con calidad y servicio para toda la familia", "se_ve": "Se muestra el logo del negocio",
             "texto": "calidad y servicio para toda la familia"},
            {"voz": "Ven.", "se_ve": "Aparece el texto con la promoción", "elementos": []}]}
        c = " ".join(guion.revisar(malo)["consejos"])
        for x in ("nada pasa", "no trae elementos", "repite la voz", "frase hecha", "gancho", "ajústalo"):
            self.assertIn(x, c)

    def test_pulir(self):
        malo = {**GUION, "escenas": [dict(GUION["escenas"][0], elementos=[f"latte {i}" for i in range(9)]), *GUION["escenas"][1:]]}
        c = guion.revisar(malo)["consejos"]
        self.assertTrue(any("un mismo personaje" in x for x in c))
        self.assertEqual(guion.pulir(malo, c, lambda *a: {"json": {"guion": GUION}})["escenas"], GUION["escenas"])
        self.assertIs(guion.pulir(malo, c, lambda *a: {"json": {"guion": {"escenas": []}}}), malo)

        def falla(*a):
            raise RuntimeError("sin red")
        self.assertIs(guion.pulir(malo, c, falla), malo)

    def test_incompleto(self):
        self.assertTrue(guion.revisar({})["errores"])
        self.assertTrue(guion.revisar({"concepto": "una idea con su giro", "escenas": [{"voz": "a"}, {"voz": "b"}]})["errores"])
        self.assertTrue(any("sin" in x or "ninguna" in x for x in guion.revisar(
            {"concepto": "una idea con su giro", "escenas": [dict(GUION["escenas"][0], voz=""), dict(GUION["escenas"][1], voz="")]})["consejos"]))
        self.assertIn("GUION PRIMERO", guion.prompt())


class AutorTest(unittest.TestCase):
    def setUp(self):
        self.E = types.SimpleNamespace(
            buscar=lambda t, n=6, **k: [], prompt_dibujo=lambda estilo=None: "FORMATO", validar=lambda d: [] if d.get("ok") else ["falta ok"],
            previa_imagen=lambda d, **k: b"jpg", medir=lambda d, **k: {}, guardados=[])
        self.E.guardar = lambda d, **k: self.E.guardados.append(d) or "usr.x@1"
        mv = types.ModuleType("videostudio.movimiento")
        mv.elementos = self.E
        p = mock.patch.dict(sys.modules, {"videostudio.movimiento": mv, "videostudio.movimiento.elementos": self.E})
        p.start()
        self.addCleanup(p.stop)
        self.msgs = []

    def _ia(self, *resp):
        it = iter(resp)

        def llamar(prompt, imagenes, esquema, etiqueta):
            self.msgs.append((etiqueta, prompt, list(imagenes)))
            return {"json": next(it), "costo_usd": 0.01}
        return llamar

    def test_dibuja_mira_y_corrige(self):
        ia = self._ia({"dibujo": {"ok": 1, "v": 1}}, {"puntaje": 5, "problemas": ["plano"], "dibujo": {"ok": 1, "v": 2}},
                      {"puntaje": 8.5, "problemas": [], "dibujo": None})
        r = autor.crear("piñata que se rompe", llamar=ia)
        self.assertTrue(r["ok"])
        self.assertEqual((r["ref"], r["puntaje"], r["rondas"]), ("usr.x@1", 8.5, 2))
        self.assertEqual(self.E.guardados, [{"ok": 1, "v": 2}])
        self.assertEqual(len(self.msgs[1][2]), 1)                        # la segunda llamada VE la hoja
        self.assertTrue(os.path.isfile(r["hoja"]))

    def test_error_de_formato_se_corrige(self):
        ia = self._ia({"dibujo": {}}, {"dibujo": {"ok": 1}}, {"puntaje": 9, "problemas": [], "dibujo": None})
        self.assertTrue(autor.crear("trompo", llamar=ia)["ok"])
        self.assertIn("falta ok", self.msgs[1][1])

    def test_se_queda_el_mejor_y_no_pasa_lo_malo(self):
        ia = self._ia({"dibujo": {"ok": 1, "v": 1}}, {"puntaje": 7, "problemas": [], "dibujo": {"ok": 1, "v": 2}},
                      {"puntaje": 6, "problemas": [], "dibujo": {"ok": 1, "v": 3}}, {"puntaje": 6.2, "problemas": [], "dibujo": None})
        r = autor.crear("faro", llamar=ia)
        self.assertEqual((r["ok"], r["puntaje"], self.E.guardados[0]["v"]), (True, 7.0, 1))
        ia = self._ia({"dibujo": {"ok": 1}}, {"puntaje": 3, "problemas": ["no se reconoce"], "dibujo": None})
        r = autor.crear("dragón", llamar=ia)
        self.assertFalse(r["ok"])
        self.assertIn("no se reconoce", r["problemas"])
        self.E.medir = lambda d, **k: {"ok": False, "problemas": ["vacío"]}
        ia = self._ia({"dibujo": {"ok": 1}}, {"puntaje": 9, "problemas": [], "dibujo": None})
        self.assertFalse(autor.crear("nada", llamar=ia)["ok"])

    def test_reusa_y_variante(self):
        self.E.buscar = lambda t, n=6, **k: [{"ref": "de.banderines@1", "parecido": 0.95}]
        r = autor.crear("banderines", llamar=self._ia())
        self.assertEqual((r["ref"], r["nuevo"]), ("de.banderines@1", False))
        ia = self._ia({"dibujo": {"ok": 1}}, {"puntaje": 9, "problemas": [], "dibujo": None})
        r = autor.crear("banderines", base={"ok": 1}, cambios="de papel picado", llamar=ia)
        self.assertTrue(r["nuevo"])
        self.assertIn("papel picado", self.msgs[0][1])

    def test_pedido_peligroso(self):
        for malo in ("", "x", "mira https://a.b", "<script>", "usa {código}", "C:\\Users", "a" * 500):
            with self.assertRaises(autor.PedidoInvalido):
                autor.crear(malo, llamar=self._ia())


if __name__ == "__main__":
    unittest.main()
