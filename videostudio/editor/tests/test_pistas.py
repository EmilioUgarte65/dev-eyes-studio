# -*- coding: utf-8 -*-
"""Pruebas de las operaciones "pro" (paridad con Premiere): pistas libres, insertar/sobrescribir, enlaces, ripple,
roll/slip/slide, secuencias y anidado. Sin renderizar (≈1 s).

    python -m unittest videostudio.editor.tests.test_pistas
"""
import copy
import unittest

from videostudio.editor import modelo as M
from videostudio.editor.operaciones import OpError, aplicar


def plan_base():
    return {
        "formato": "deveyes/plan@1",
        "proyecto": {"ancho": 640, "alto": 360, "fps": 30},
        "fuentes": {"A": "a.mp4", "B": "b.mp4", "M1": "m.wav"},
        "timeline": [{"id": "g1", "tomas": [{"fuente": "A", "inicio": 0, "dur": 4}, {"fuente": "B", "inicio": 10, "dur": 4}]},
                     {"id": "g2", "tomas": [{"fuente": "A", "inicio": 20, "dur": 2, "velocidad": 2}]}],
        "overlays": [{"id": "t1", "texto": "HOLA", "t_in": 6, "t_out": 7}],
    }


def op(plan, **o):
    return aplicar(plan, o, {"duraciones": {"A": 100, "B": 100, "M1": 60}})


class TestPistas(unittest.TestCase):
    def test_sobrescribir_en_v2_con_audio_enlazado(self):
        p, info = op(plan_base(), op="clip_colocar", fuente="A", inicio=30, dur=2, t=1, modo="sobrescribir", destino_v=1, destino_a=1)
        cs = p["clips"]
        self.assertEqual([c["tipo"] for c in cs], ["video", "audio"])
        self.assertEqual(cs[0]["enlace"], cs[1]["enlace"])
        self.assertEqual((cs[0]["en"], cs[0]["dur"], cs[0]["pista"]), (1, 2, 1))
        self.assertEqual(M.total(p), 10)                                   # V1 no cambia
        v = M.vista(p)
        self.assertEqual(len(v["clips"]), 2)
        self.assertEqual(v["pistas_audio"], 1)
        # sobrescribir encima parte el clip existente en dos
        p2, _ = op(p, op="clip_colocar", fuente="B", inicio=0, dur=0.5, t=1.5, modo="sobrescribir", destino_v=1, destino_a=None, audio=False)
        vid = sorted([c for c in p2["clips"] if c["tipo"] == "video"], key=lambda c: c["en"])
        self.assertEqual([(c["en"], c["dur"], c.get("inicio")) for c in vid], [(1, 0.5, 30), (1.5, 0.5, 0), (2, 1, 31)])

    def test_insertar_en_v2_recorre_la_pista(self):
        p, _ = op(plan_base(), op="clip_colocar", fuente="A", inicio=0, dur=2, t=0, modo="sobrescribir", destino_v=1, destino_a=None, audio=False)
        p, _ = op(p, op="clip_colocar", fuente="B", inicio=5, dur=3, t=1, modo="insertar", destino_v=1, destino_a=None, audio=False)
        vid = sorted(p["clips"], key=lambda c: c["en"])
        self.assertEqual([(c["fuente"], c["en"], c["dur"]) for c in vid], [("A", 0, 1), ("B", 1, 3), ("A", 4, 1)])
        self.assertEqual(vid[2]["inicio"], 1)                             # la segunda mitad sigue en su fuente

    def test_insertar_y_sobrescribir_en_v1(self):
        p, _ = op(plan_base(), op="clip_colocar", fuente="B", inicio=50, dur=1, t=2, modo="insertar", destino_v=0, destino_a=None, audio=False)
        self.assertEqual(M.total(p), 11)
        m = M.mapa_tiempo(p)
        self.assertEqual([(x["toma"]["fuente"], x["t0"], x["t1"]) for x in m][:3], [("A", 0, 2), ("B", 2, 3), ("A", 3, 5)])
        self.assertEqual(p["overlays"][0]["t_in"], 7)                     # ripple sincronizado
        q, _ = op(plan_base(), op="clip_colocar", fuente="B", inicio=50, dur=2, t=3, modo="sobrescribir", destino_v=0, destino_a=None, audio=False)
        self.assertEqual(M.total(q), 10)                                  # sobrescribir no cambia la duración
        self.assertEqual([(x["toma"]["fuente"], x["t0"], x["t1"]) for x in M.mapa_tiempo(q)][:3], [("A", 0, 3), ("B", 3, 5), ("B", 5, 8)])

    def test_enlazados_se_mueven_dividen_y_borran_juntos(self):
        p, _ = op(plan_base(), op="clip_colocar", fuente="A", inicio=30, dur=2, t=1, modo="sobrescribir", destino_v=1, destino_a=2)
        p, _ = op(p, op="lista_mover", lista="clips", i=0, delta=1.5)
        self.assertEqual([c["en"] for c in p["clips"]], [2.5, 2.5])
        solo, _ = op(p, op="lista_mover", lista="clips", i=0, delta=1, solo=True)
        self.assertEqual([c["en"] for c in solo["clips"]], [3.5, 2.5])
        d, _ = op(p, op="lista_dividir", lista="clips", i=0, t=3.5)
        self.assertEqual(len(d["clips"]), 4)
        self.assertEqual(len({c["enlace"] for c in d["clips"]}), 2)
        b, _ = op(p, op="lista_borrar", lista="clips", i=0)
        self.assertEqual(b.get("clips"), [])
        u, _ = op(p, **{"op": "clips_desenlazar", "is": [0]})
        self.assertTrue(all("enlace" not in c for c in u["clips"]))

    def test_ripple_borrar_y_cerrar_hueco(self):
        p = plan_base()
        p["clips"] = [{"id": "a", "pista": 1, "fuente": "A", "inicio": 0, "en": 0, "dur": 2},
                      {"id": "b", "pista": 1, "fuente": "A", "inicio": 5, "en": 2, "dur": 2},
                      {"id": "c", "pista": 1, "fuente": "A", "inicio": 9, "en": 6, "dur": 1}]
        r, _ = op(p, op="clip_ripple_borrar", i=1)
        self.assertEqual([(c["id"], c["en"]) for c in r["clips"]], [("a", 0), ("c", 4)])
        h, _ = op(r, op="pista_cerrar_hueco", pista=1, t=3)
        self.assertEqual([(c["id"], c["en"]) for c in h["clips"]], [("a", 0), ("c", 2)])

    def test_roll_slip_slide_de_tomas(self):
        p = plan_base()
        r, _ = op(p, op="toma_roll", g=0, k=0, delta=0.5)
        m = M.mapa_tiempo(r)
        self.assertEqual((m[0]["toma"]["dur"], m[1]["toma"]["dur"], m[1]["toma"]["inicio"]), (4.5, 3.5, 10.5))
        self.assertEqual(M.total(r), M.total(p))
        s, _ = op(p, op="toma_slip", g=0, k=1, delta=2)
        self.assertEqual((M.mapa_tiempo(s)[1]["toma"]["inicio"], M.total(s)), (12, 10))
        d, _ = op(p, op="toma_slide", g=0, k=1, delta=1)
        m = M.mapa_tiempo(d)
        self.assertEqual((m[0]["toma"]["dur"], m[1]["t0"], m[2]["toma"]["dur"]), (5, 5, 1))
        self.assertEqual(M.total(d), 10)

    def test_roll_slip_slide_de_clips(self):
        p = plan_base()
        p["clips"] = [{"id": "a", "pista": 1, "fuente": "A", "inicio": 0, "en": 0, "dur": 2},
                      {"id": "b", "pista": 1, "fuente": "B", "inicio": 5, "en": 2, "dur": 2},
                      {"id": "c", "pista": 1, "fuente": "A", "inicio": 9, "en": 4, "dur": 2}]
        r, _ = op(p, op="clip_roll", i=0, delta=0.5)
        self.assertEqual([(c["en"], c["dur"], c["inicio"]) for c in r["clips"]][:2], [(0, 2.5, 0), (2.5, 1.5, 5.5)])
        s, _ = op(p, op="clip_slip", i=1, delta=-1)
        self.assertEqual(s["clips"][1]["inicio"], 4)
        d, _ = op(p, op="clip_slide", i=1, delta=0.5)
        self.assertEqual([(c["en"], c["dur"]) for c in d["clips"]], [(0, 2.5), (2.5, 2), (4.5, 1.5)])

    def test_fundido_cruzado_de_audio(self):
        p = plan_base()
        p["clips"] = [{"id": "a", "tipo": "audio", "pista": 1, "fuente": "M1", "inicio": 0, "en": 0, "dur": 3},
                      {"id": "b", "tipo": "audio", "pista": 1, "fuente": "M1", "inicio": 10, "en": 3, "dur": 3}]
        r, _ = op(p, op="audio_fundido_cruzado", i=0, dur=1)
        a, b = r["clips"]
        self.assertAlmostEqual(a["en"] + a["dur"] - b["en"], 1.0, places=3)
        self.assertEqual((a["fade_out"], b["fade_in"]), (1, 1))

    def test_secuencias_activar_y_anidar(self):
        p = plan_base()
        n, info = op(p, op="secuencia_nueva", nombre="Intro", activar=True)
        self.assertEqual(n["secuencia"]["nombre"], "Intro")
        self.assertEqual(M.total(n), 5)                                   # vacía = 5 s en negro
        self.assertEqual(n["secuencias"][0]["timeline"], p["timeline"])   # la principal quedó guardada
        v, _ = op(n, op="secuencia_activar", id="principal")
        self.assertEqual(v["timeline"], p["timeline"])
        self.assertEqual(v["overlays"], p["overlays"])
        a, _ = op(v, op="secuencia_anidar", id="sec", t=2, pista=2)
        c = [x for x in a["clips"] if x["tipo"] == "secuencia"][0]
        self.assertEqual((c["secuencia"], c["dur"], c["pista"], c["en"]), ("sec", 5, 2, 2))
        with self.assertRaises(OpError):
            op(a, op="secuencia_borrar", id="sec")                        # está anidada
        with self.assertRaises(OpError):
            op(a, op="secuencia_anidar", id="principal", t=0, pista=1)    # en sí misma
        self.assertEqual([s["id"] for s in M.vista(a)["secuencias"]], ["principal", "sec"])

    def test_marcadores_area_y_estabilizado(self):
        p, _ = op(plan_base(), op="lista_nuevo", lista="marcadores", item={"t": 3, "nombre": "Gol", "color": "#FF6B70"})
        p, _ = op(p, op="area_trabajo", desde=2, hasta=5)
        v = M.vista(p)
        self.assertEqual(v["marcadores"][0]["nombre"], "Gol")
        self.assertEqual(v["area_trabajo"], {"desde": 2, "hasta": 5})
        e, _ = op(p, op="estabilizado_aplicar", ruta="C:/cache/estab.mp4", destino={"tipo": "toma", "g": 0, "k": 1})
        t = M.mapa_tiempo(e)[1]["toma"]
        self.assertEqual((e["fuentes"][t["fuente"]], t["inicio"]), ("C:/cache/estab.mp4", 0.0))

    def test_schema_acepta_el_modelo_nuevo(self):
        from videostudio.engine.plan import validar_schema
        p, _ = op(plan_base(), op="clip_colocar", fuente="A", inicio=30, dur=2, t=1, modo="sobrescribir", destino_v=1, destino_a=1)
        p["clips"][0].update(fusion="pantalla", opacidad=0.7, opacidad_kf=[{"t": 0, "v": 0}, {"t": 1, "v": 1}],
                             mascaras=[{"tipo": "elipse", "x": 0.1, "y": 0.1, "w": 0.8, "h": 0.8, "feather": 20, "invertir": True}],
                             mate={"clip": "x", "tipo": "luma"})
        p["clips"][1]["volumen_kf"] = [{"t": 0, "v": 0.2}]
        p["clips"].append({"id": "aj", "tipo": "ajuste", "pista": 3, "en": 0, "dur": 2, "ajuste": {"byn": True}})
        p, _ = op(p, op="secuencia_nueva", nombre="Otra", activar=False)
        p, _ = op(p, op="lista_nuevo", lista="marcadores", item={"t": 1, "nombre": "M"})
        p, _ = op(p, op="area_trabajo", desde=0, hasta=2)
        self.assertEqual(validar_schema(copy.deepcopy(p)), [])


if __name__ == "__main__":
    unittest.main()
