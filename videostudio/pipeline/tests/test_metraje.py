# -*- coding: utf-8 -*-
"""El video que sube el usuario se ve: ningún fondo opaco lo tapa."""
import unittest

from videostudio.pipeline.gusto import aplicar_gusto, fondos_que_tapan, usa_metraje


def _plan(toma, g):
    return {"timeline": [{"tomas": [toma]}], "graficos": [dict({"id": "f", "elemento": "de.fondo_rayos@1.0.0", "plano": "fondo"}, **g)]}


class MetrajeTest(unittest.TestCase):
    def test_fondo_sobre_metraje_se_quita(self):
        p = _plan({"fuente": "A", "dur": 8}, {"t_in": 0, "t_out": "fin"})
        self.assertTrue(usa_metraje(p))
        self.assertEqual(len(fondos_que_tapan(p)), 1)
        self.assertEqual(p["graficos"], [])

    def test_se_queda_cuando_no_tapa(self):
        for toma, g in (({"negro": True, "dur": 8}, {"t_in": 0}), ({"fuente": "A", "dur": 8}, {"t_in": 0, "opacidad": 0.3}),
                        ({"fuente": "A", "dur": 8}, {"t_in": 0, "modo": "pantalla"}), ({"fuente": "A", "dur": 8}, {"t_in": 8, "dur": 2}),
                        ({"fuente": "A", "dur": 8, "cuadro": {"persona": {"recorte": True}}}, {"t_in": 0})):
            p = _plan(toma, g)
            self.assertEqual(fondos_que_tapan(p), [], (toma, g))
            self.assertEqual(len(p["graficos"]), 1)
        self.assertFalse(usa_metraje(_plan({"negro": True, "dur": 1}, {"t_in": 0})))

    def test_va_dentro_del_gusto(self):
        p, cambios = aplicar_gusto(_plan({"fuente": "A", "inicio": 0, "dur": 8}, {"t_in": 0}), None, {"tipo_video": "redes", "familia": "reel"})
        self.assertEqual(p["graficos"], [])
        self.assertTrue(any("tapaba" in c for c in cambios))


if __name__ == "__main__":
    unittest.main()
