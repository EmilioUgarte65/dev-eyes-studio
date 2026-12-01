# -*- coding: utf-8 -*-
import unittest
from unittest import mock

from videostudio import lienzo, movimiento as mv
from videostudio.creador import musica
from videostudio.lienzo.tests.test_lienzo import EJ, G

TS = [{"t0": 0, "t1": 4, "palabras": ["ya@0.3", "luna@1.2"]}, {"t0": 4, "t1": 9, "palabras": ["latte@4.5"]}]
R = {"por_que": "cumbia de taza", "partitura": {"genero": "cumbia"}, "golpes": [{"t": 0}, {"t": 4.0, "tipo": "principal"}]}


class MusicaTest(unittest.TestCase):
    def test_compone_para_esa_pelicula_y_corrige(self):
        pedidos, notas = [], iter([{"puntaje": 60, "problemas": ["graves flojos"]}, {"puntaje": 95, "problemas": []}])

        def llamar(t, i, e, et):
            pedidos.append(t)
            return {"json": R}
        with mock.patch.object(musica, "tocar", lambda *a: next(notas)):
            r = musica.componer(G, TS, llamar=llamar)
        self.assertEqual((r["puntaje"], r["musica"]["por_que"]), (95, "cumbia de taza"))
        self.assertIn("latte@4.5", pedidos[0])                  # conoce el segundo de cada palabra
        self.assertIn("graves flojos", pedidos[1])

    def test_si_falla_no_tumba_el_video(self):
        def falla(*a):
            raise RuntimeError("sin red")
        self.assertIsNone(musica.componer(G, TS, llamar=falla))

    def test_golpes(self):
        g = musica.limpiar_golpes([{"t": 1}, {"t": 1.1}, {"t": -2}, {"t": "x"}, {"t": 99}, 3, {"t": 5, "tipo": "principal", "fuerza": 9}, {"t": 7, "tipo": "principal"}], 9)
        self.assertEqual([x["t"] for x in g], [1.0, 5.0, 7.0])
        self.assertEqual([x["tipo"] for x in g].count("principal"), 1)
        self.assertEqual(musica.limpiar_golpes(None, 9), [])
        self.assertEqual(musica.habla(TS), [[0.3, 1.7], [4.5, 5.0]])

    def test_va_en_la_pieza_y_se_toca(self):
        import tempfile
        from videostudio.movimiento import sonido
        v = musica.tocar({"partitura": R["partitura"], "golpes": musica.limpiar_golpes(R["golpes"], 9)}, TS, tempfile.mktemp(suffix=".wav"))
        self.assertGreater(v["puntaje"], 40)
        p = lienzo.pieza_de({**G, "musica": {"partitura": R["partitura"], "golpes": R["golpes"]}}, EJ)
        self.assertEqual(mv.validar(p), [])
        n = mv.normalizar(p)
        self.assertEqual(n["musica"]["golpes"], R["golpes"])
        with tempfile.TemporaryDirectory() as d:
            self.assertTrue(sonido.musica(n, d)["ruta"])

    def test_se_compone_mientras_se_dibuja_y_cambio_solo_de_musica(self):
        with mock.patch.object(lienzo, "_hoja", return_value=(b"jpg", [])), mock.patch.object(mv, "preparar_voz"), \
                mock.patch.object(musica, "componer", return_value={"musica": {"partitura": {}, "golpes": [], "por_que": "x"}, "puntaje": 90, "problemas": []}) as c:
            r = lienzo.crear(G, llamar=lambda t, i, e, et: {"json": {"codigo": EJ} if not i else {"puntaje": 9, "problemas": [], "codigo": None}})
            self.assertEqual(r["pieza"]["musica"]["por_que"], "x")
            r2 = lienzo.crear(r["guion"], codigo=EJ, cambios="más tranquila", solo_musica=True, llamar=lambda *a: self.fail("no debe redibujar"))
        self.assertEqual(c.call_args.kwargs["cambios"], "más tranquila")
        self.assertEqual(r2["codigo"], EJ)


if __name__ == "__main__":
    unittest.main()
