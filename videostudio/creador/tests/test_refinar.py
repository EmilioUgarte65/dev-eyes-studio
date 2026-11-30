# -*- coding: utf-8 -*-
import unittest

from videostudio.creador import refinar
from videostudio.creador.tests.test_creador import GUION

IDEA = {"brief": {"personajes": False, "aspecto": "1:1"}, "elegida": 0, "preguntas": [{"pregunta": "a"}, {"pregunta": "b"}, {"pregunta": "c"}],
        "ideas": [{"idea": "floja", "puntos": {"claridad": 2, "sorpresa": 1}}, {"idea": "eclipse", "puntos": {"claridad": 5, "sorpresa": 5}}, {"idea": "z"}],
        "direccion": {"tipo": "ilustrado", "paleta": ["#112233", "rojo"], "motivo": "círculo"}}


def ia(*resp):
    it = iter(resp)
    return lambda t, i, e, et: {"json": next(it)}


class RefinarTest(unittest.TestCase):
    def test_elige_la_mejor_y_sin_personajes(self):
        r = refinar.refinar("2x1", llamar=ia(IDEA, {"guion": dict(GUION)}))
        self.assertEqual(r["elegida"], 1)                        # la que mejor se calificó, no la que dijo
        self.assertEqual((r["direccion"]["tipo"], r["direccion"]["estilo"], r["direccion"]["paleta"]), ("grafico", "geometrico", ["#112233"]))
        self.assertEqual(len(r["preguntas"]), 2)
        self.assertEqual((r["guion"]["estilo"], r["guion"]["aspecto"]), ("geometrico", GUION["aspecto"]))

    def test_personajes_solo_si_los_pide(self):
        r = refinar.pensar("un cuento", personajes=True, llamar=ia(IDEA))
        self.assertEqual(r["direccion"]["tipo"], "ilustrado")

    def test_guion_malo_se_corrige_o_se_dice(self):
        p = refinar._sanear(IDEA)
        self.assertEqual(refinar.escribir(p, llamar=ia({"guion": {}}, {"guion": dict(GUION)}))["concepto"], GUION["concepto"])
        with self.assertRaises(ValueError):
            refinar.escribir(p, llamar=ia({"guion": {}}, {"guion": {}}))

    def test_cambiar_conserva_direccion(self):
        g = {**GUION, "direccion": {"tipo": "papel"}, "estilo": "papel"}
        self.assertEqual(refinar.cambiar(g, "más corto", llamar=ia({"guion": dict(GUION)}))["direccion"], {"tipo": "papel"})

    def test_metodo(self):
        for x in ("BRIEF", "IDEAS", "DIRECCIÓN", "grafico"):
            self.assertIn(x, refinar.metodo())


if __name__ == "__main__":
    unittest.main()
