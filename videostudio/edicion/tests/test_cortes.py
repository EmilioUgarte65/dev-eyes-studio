# -*- coding: utf-8 -*-
"""edicion -> timeline: cortes en huecos, astillas, silencios, muletillas, mejor toma, planos, reglas del plan."""
from __future__ import annotations

import unittest

from videostudio.edicion import cortes, expandir, validar
from videostudio.edicion.tests._sinteticos import dentro_de_palabra, documento, palabras, plan, proyecto

TEXTO = ("Hola a todos. eh Hoy vamos a ver vamos a ver cómo se corta un video por palabra y queda limpio sin "
         "silencios largos.")


def _doc_base():
    # pausas: «eh» suelto, repetición con pausa, silencio largo antes de «sin»
    pal = palabras(TEXTO, pausas={3: 0.3, 4: 0.3, 8: 0.4, 21: 0.9}, probs={5: 0.55, 6: 0.6, 7: 0.5})
    return documento(pal, planos=[])


def _bordes(p2):
    return [(t["inicio"], round(t["inicio"] + t["dur"], 3)) for t in p2["timeline"][0]["tomas"]]


class TestValidar(unittest.TestCase):
    def test_valido(self):
        self.assertEqual(validar({"medio": "A", "conservar": [[0, 4], {"medio": "B", "i": [2, 9]},
                                                              {"medio": "C", "t": [1.0, 3.5]}],
                                  "quitar_muletillas": True, "silencio_max": 0.35, "mejores_tomas": "auto",
                                  "pegar_a_planos": True, "toma": {"cuadro": {}}}), [])

    def test_errores(self):
        errs = validar({"medio": "A", "conservar": [[5, 2], "x", {"medio": "B"}], "silencio_max": -1,
                        "mejores_tomas": "siempre", "pegar_planos": True, "toma": {"inicio": 3}})
        txt = "\n".join(errs)
        for frag in ("[i0, i1]", "conservar[1]", "'i'", "silencio_max", "mejores_tomas", "pegar_a_planos", "toma"):
            self.assertIn(frag, txt)
        self.assertTrue(validar("hola"))
        self.assertTrue(validar({"conservar": [[0, 3]]}))     # rango suelto sin medio


class TestExpandir(unittest.TestCase):
    def setUp(self):
        self.doc = _doc_base()
        self.dir = proyecto({"A": self.doc})

    def test_genera_timeline_y_voz(self):
        av = []
        p2 = expandir(plan({"medio": "A"}), self.dir, avisos=av, audio=False)
        self.assertIn("timeline", p2)
        self.assertEqual(p2["voz"], {"sincronizada": True})
        tomas = p2["timeline"][0]["tomas"]
        self.assertGreaterEqual(len(tomas), 3)
        self.assertEqual(p2["edicion"]["resultado"]["tomas"], len(tomas))
        self.assertEqual(p2["timeline"][0]["id"], "g0")

    def test_cero_cortes_dentro_de_palabra_y_cero_astillas(self):
        p2 = expandir(plan({"medio": "A"}), self.dir, audio=False)
        b = _bordes(p2)
        for a, z in b:
            self.assertFalse(dentro_de_palabra(a, self.doc["palabras"]), a)
            self.assertFalse(dentro_de_palabra(z, self.doc["palabras"]), z)
            self.assertGreaterEqual(z - a, cortes.ASTILLA)
        for (_, z), (a, _) in zip(b, b[1:]):
            self.assertTrue(a - z >= cortes.ASTILLA or a - z <= 0, (z, a))

    def test_quita_muletilla_repeticion_y_silencio(self):
        p2 = expandir(plan({"medio": "A"}), self.dir, audio=False)
        res = p2["edicion"]["resultado"]
        self.assertEqual(res["muletillas_quitadas"], 1)
        self.assertEqual(res["palabras_por_repeticion"], 3)
        pal = self.doc["palabras"]
        dentro = lambda w: any(a <= w["a"] and w["b"] <= z for a, z in _bordes(p2))   # noqa: E731
        self.assertFalse(dentro(pal[3]))                     # «eh»
        self.assertFalse(any(dentro(pal[k]) for k in (5, 6, 7)))   # primera toma (peor prob)
        self.assertTrue(all(dentro(pal[k]) for k in (8, 9, 10)))   # la mejor
        # el silencio largo antes de «sin» queda en cola + cabeza
        hueco = pal[21]["a"] - pal[20]["b"]
        self.assertGreater(hueco, 0.9)
        corte = [a for a, _ in _bordes(p2) if pal[20]["b"] < a < pal[21]["a"]]
        self.assertTrue(corte)

    def test_sin_quitar_muletillas_ni_tomas(self):
        p2 = expandir(plan({"medio": "A", "quitar_muletillas": False, "mejores_tomas": False, "silencio_max": 5.0}),
                      self.dir, audio=False)
        self.assertEqual(len(p2["timeline"][0]["tomas"]), 1)

    def test_conservar_en_orden_y_quitar(self):
        p2 = expandir(plan({"medio": "A", "conservar": [[12, 15], [0, 2]], "quitar": [[13, 13]]}), self.dir,
                      audio=False)
        b = _bordes(p2)
        pal = self.doc["palabras"]
        self.assertLess(b[0][0], pal[12]["a"])
        self.assertGreater(b[-1][1], pal[2]["b"] - 1e-6)
        self.assertLess(b[-1][1], pal[3]["a"] + 1e-6)
        self.assertFalse(any(a <= pal[13]["a"] and pal[13]["b"] <= z for a, z in b))

    def test_timeline_manda(self):
        p = plan({"medio": "A"}, timeline=[{"tomas": [{"fuente": "A", "inicio": 0, "dur": 2}]}])
        self.assertIs(expandir(p, self.dir, audio=False), p)
        sin = plan(None)
        self.assertIs(expandir(sin, self.dir), sin)

    def test_timeline_vacio_se_expande(self):
        p = plan({"medio": "A"}, timeline=[])
        self.assertTrue(expandir(p, self.dir, audio=False)["timeline"])

    def test_plantilla_y_grupo(self):
        p2 = expandir(plan({"medio": "A", "toma": {"cuadro": {"camara": {"modo": "sujeto"}}}, "grupo": "voz"}),
                      self.dir, audio=False)
        g = p2["timeline"][0]
        self.assertEqual(g["id"], "voz")
        self.assertTrue(all(t["cuadro"] == {"camara": {"modo": "sujeto"}} for t in g["tomas"]))
        g["tomas"][0]["cuadro"]["camara"]["modo"] = "x"     # copias independientes
        self.assertEqual(g["tomas"][1]["cuadro"]["camara"]["modo"], "sujeto")

    def test_no_toca_audio_pro(self):
        p2 = expandir(plan({"medio": "A"}, audio_pro={"voz": {}}), self.dir, audio=False)
        self.assertNotIn("voz", p2)

    def test_medio_sin_palabras_avisa(self):
        av = []
        p = plan({"medio": "Z"}, fuentes={"Z": "media/z.mp4"})
        self.assertIs(expandir(p, self.dir, avisos=av, audio=False), p)
        self.assertTrue(any("Z" in a for a in av))

    def test_rango_por_tiempo_no_corta_palabras(self):
        p2 = expandir(plan({"medio": "A", "conservar": [{"t": [0.6, 2.0]}]}), self.dir, audio=False)
        a, z = _bordes(p2)[0]
        self.assertFalse(dentro_de_palabra(a, self.doc["palabras"]))
        self.assertFalse(dentro_de_palabra(z, self.doc["palabras"]))

    def test_errores_de_validacion_no_expanden(self):
        av = []
        p = plan({"medio": "A", "silencio_max": "mucho"})
        self.assertIs(expandir(p, self.dir, avisos=av), p)
        self.assertTrue(av)


class TestAstillasYPlanos(unittest.TestCase):
    def test_muletilla_pegada_se_conserva_con_aviso(self):
        pal = palabras("uno dos eh tres cuatro", hueco=0.0, duraciones={2: 0.08})
        d = proyecto({"A": documento(pal)})
        av = []
        p2 = expandir(plan({"medio": "A"}), d, avisos=av, audio=False)
        self.assertEqual(len(p2["timeline"][0]["tomas"]), 1)
        self.assertTrue(any("pegada" in a for a in av))

    def test_hueco_corto_se_abre(self):
        pal = palabras("uno dos eh tres cuatro", hueco=0.03, duraciones={2: 0.1})
        d = proyecto({"A": documento(pal)})
        p2 = expandir(plan({"medio": "A"}), d, audio=False)
        b = _bordes(p2)
        self.assertEqual(len(b), 2)
        self.assertGreaterEqual(b[1][0] - b[0][1], cortes.ASTILLA - 1e-6)
        for a, z in b:
            self.assertFalse(dentro_de_palabra(a, pal) or dentro_de_palabra(z, pal))

    def test_toma_corta_se_alarga(self):
        pal = palabras("uno eh a eh dos", duraciones={2: 0.05}, pausas={1: 0.3, 2: 0.3, 3: 0.3, 4: 0.3},
                       hueco=0.0)
        doc = documento(pal)
        doc["muletillas"] = [1, 3]
        d = proyecto({"A": doc})
        p2 = expandir(plan({"medio": "A"}), d, audio=False)
        self.assertTrue(all(t["dur"] >= cortes.ASTILLA for t in p2["timeline"][0]["tomas"]))

    def test_pega_corte_a_cambio_de_plano(self):
        pal = palabras("uno dos tres cuatro cinco seis", pausas={3: 1.0})
        fin_tres = pal[2]["b"]
        plano = round(fin_tres + 0.05, 3)            # el plano cambia 50 ms después de «tres»: dentro de la cola
        d = proyecto({"A": documento(pal, planos=[plano])})
        p2 = expandir(plan({"medio": "A"}), d, audio=False)
        b = _bordes(p2)
        self.assertAlmostEqual(b[0][1], plano, places=3)
        self.assertEqual(p2["edicion"]["resultado"]["astillas_de_plano"], 0)
        p3 = expandir(plan({"medio": "A", "pegar_a_planos": False}), d, audio=False)
        self.assertNotAlmostEqual(_bordes(p3)[0][1], plano, places=3)

    def test_alias_distinto_mismo_archivo(self):
        from videostudio.edicion import linea_salida, resolver_cues
        doc = documento(palabras("uno dos tres cuatro"), alias="A")      # ruta media/A.mp4
        d = proyecto({"A": doc})
        p = plan({"medio": "entrevista"}, fuentes={"entrevista": "media/A.mp4"},
                 cues=[{"id": "c", "palabra": {"medio": "A", "i": 2}}])
        p2 = expandir(p, d, audio=False)
        self.assertEqual(p2["timeline"][0]["tomas"][0]["fuente"], "entrevista")
        ln = linea_salida(p2, d, escribir=False)
        self.assertIs(ln.palabra("A", 2), ln.palabra("entrevista", 2))
        self.assertEqual([c["id"] for c in resolver_cues(p2, ln)], ["c"])

    def test_dos_medios(self):
        da = documento(palabras("uno dos tres"), alias="A")
        db = documento(palabras("cuatro cinco seis"), alias="B")
        d = proyecto({"A": da, "B": db})
        p2 = expandir(plan({"conservar": [{"medio": "B", "i": [0, 1]}, {"medio": "A", "i": [2, 2]}]},
                           fuentes={"A": "a.mp4", "B": "b.mp4"}), d, audio=False)
        self.assertEqual([t["fuente"] for t in p2["timeline"][0]["tomas"]], ["B", "A"])


if __name__ == "__main__":
    unittest.main()
