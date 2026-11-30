"""Pruebas del editor de línea de tiempo (modelo, operaciones, sub-plan de rango, guardado con historial y API).

    python -m unittest videostudio.editor.tests.test_editor

Usa medios sintéticos (ffmpeg lavfi) en una carpeta temporal; no toca los proyectos reales.
"""
import copy
import json
import os
import shutil
import subprocess
import tempfile
import unittest

from videostudio.editor import modelo as M
from videostudio.editor.operaciones import OpError, aplicar
from videostudio.editor.rango import subplan


def _ffmpeg(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


def plan_base():
    return {
        "formato": "deveyes/plan@1",
        "proyecto": {"ancho": 640, "alto": 360, "fps": 30, "duracion": 8},
        "fuentes": {"A": "media/a.mp4", "M1": "media/m.wav"},
        "estilos": {"barra": {"tamano": 40, "color": "blanco"}},
        "musica": {"fuente": "M1", "bpm": 120, "primer_beat": 0.0,
                   "tramos": [{"compas_desde": 0, "compas_hasta": 4, "en_compas": 0}]},
        "timeline": [
            {"id": "intro", "tomas": [{"fuente": "A", "inicio": 1.0, "dur": 2.0}]},
            {"id": "monta", "transicion": {"tipo": "fade", "dur": 0.3},
             "tomas": [{"serie": [["A", 3.0], ["A", 5.0], ["A", 7.0]], "beats": 2, "zoom": [1.0, 1.1]},
                       {"fuente": "A", "inicio": 10.0, "dur": 3.0, "velocidad": 0.5}]},
        ],
        "overlays": [{"id": "t1", "texto": "HOLA", "estilo": "barra", "t_in": 0.5, "t_out": 2.5, "anim": "fade"},
                     {"texto": "FIN", "t_in": 6.0, "t_out": "fin", "anim": "punch"}],
        "sfx": [{"tipo": "boom", "t": 2.0}],
        "flashes": [{"t": 2.0, "intensidad": 0.8}],
    }


class TestModelo(unittest.TestCase):
    def test_vista(self):
        p = plan_base()
        v = M.vista(p)
        self.assertAlmostEqual(v["total"], 8.0)
        self.assertEqual([len(g["tomas"]) for g in v["grupos"]], [1, 4])
        self.assertEqual(v["grupos"][1]["tomas"][1]["si"], 1)
        self.assertEqual(v["grupos"][1]["transicion"], {"tipo": "fade", "dur": 0.3})
        self.assertEqual(v["overlays"][1]["t_out"], 8.0)
        self.assertEqual(v["musica"][0]["a"], 0.0)
        self.assertEqual(v["musica"][0]["b"], 8.0)
        self.assertEqual(len(v["beats"]), 16)          # 8 s a 120 BPM
        self.assertTrue(v["beats"][0][1] and v["beats"][4][1] and not v["beats"][1][1])

    def test_mapa_y_fuente(self):
        p = plan_base()
        x = M.toma_en(p, 7.0)                           # toma lenta: empieza en 5 s, vel 0.5
        self.assertEqual((x["g"], x["k"]), (1, 3))
        self.assertAlmostEqual(M.tiempo_fuente(x["toma"], 7.0 - x["t0"]), 11.0)


class TestOperaciones(unittest.TestCase):
    def test_dividir_toma_simple(self):
        p = plan_base()
        n, info = aplicar(p, {"op": "toma_dividir", "t": 6.0})
        tomas = n["timeline"][1]["tomas"]
        self.assertEqual(len(tomas), 3)                 # serie + 2 mitades
        a, b = tomas[1], tomas[2]
        self.assertAlmostEqual(a["dur"], 1.0)
        self.assertAlmostEqual(b["dur"], 2.0)
        self.assertAlmostEqual(b["inicio"], 10.5)       # 1 s de salida a 0.5x
        self.assertAlmostEqual(M.total(n), 8.0)
        self.assertEqual(info["sel"], {"tipo": "toma", "g": 1, "k": 4})
        self.assertEqual(p["timeline"][1]["tomas"][1]["dur"], 3.0, "no debe mutar el original")

    def test_dividir_en_serie_la_separa(self):
        p = plan_base()
        n, _ = aplicar(p, {"op": "toma_dividir", "t": 3.5})   # dentro del 2º elemento de la serie
        tomas = n["timeline"][1]["tomas"]
        self.assertNotIn("serie", json.dumps(tomas))
        self.assertEqual(len(tomas), 5)
        self.assertEqual(tomas[1]["inicio"], 5.0)
        self.assertAlmostEqual(tomas[2]["inicio"], 5.5)
        self.assertEqual(tomas[1]["zoom"][0], 1.0)
        self.assertAlmostEqual(M.total(n), 8.0)

    def test_dividir_en_borde_falla(self):
        with self.assertRaises(OpError):
            aplicar(plan_base(), {"op": "toma_dividir", "t": 2.0})

    def test_recortar_y_duracion(self):
        p = plan_base()
        n, info = aplicar(p, {"op": "toma_recortar", "g": 0, "k": 0, "lado": "inicio", "delta": 0.5})
        t = n["timeline"][0]["tomas"][0]
        self.assertAlmostEqual(t["inicio"], 1.5)
        self.assertAlmostEqual(t["dur"], 1.5)
        self.assertAlmostEqual(n["proyecto"]["duracion"], 7.5)   # la duración se recalcula
        self.assertTrue(any("duración" in a for a in info["avisos"]))
        n, _ = aplicar(n, {"op": "toma_recortar", "g": 0, "k": 0, "lado": "fin", "delta": 1.0})
        self.assertAlmostEqual(n["timeline"][0]["tomas"][0]["dur"], 2.5)
        # alargar hacia atrás más allá del segundo 0 de la fuente se limita
        n, info = aplicar(n, {"op": "toma_recortar", "g": 0, "k": 0, "lado": "inicio", "delta": -5})
        self.assertEqual(n["timeline"][0]["tomas"][0]["inicio"], 0.0)
        self.assertAlmostEqual(n["timeline"][0]["tomas"][0]["dur"], 4.0)

    def test_recortar_limite_fuente(self):
        n, info = aplicar(plan_base(), {"op": "toma_recortar", "g": 0, "k": 0, "lado": "fin", "delta": 100},
                          {"duraciones": {"A": 12.0}})
        t = n["timeline"][0]["tomas"][0]
        self.assertLessEqual(t["inicio"] + t["dur"], 12.0)
        self.assertTrue(info["avisos"])

    def test_mover_entre_grupos_y_borrar_grupo_vacio(self):
        p = plan_base()
        n, info = aplicar(p, {"op": "toma_mover", "g": 0, "k": 0, "a_g": 1, "a_k": 4})
        self.assertEqual(len(n["timeline"]), 1)
        self.assertEqual(n["timeline"][0]["id"], "monta")
        self.assertNotIn("transicion", n["timeline"][0])          # el primer grupo no lleva transición
        self.assertEqual(n["timeline"][0]["tomas"][-1]["inicio"], 1.0)
        self.assertEqual(info["sel"], {"tipo": "toma", "g": 0, "k": 4})
        n2, _ = aplicar(p, {"op": "toma_mover", "g": 1, "k": 3, "a_g": 0, "a_k": 0})
        self.assertEqual(n2["timeline"][0]["tomas"][0]["inicio"], 10.0)

    def test_duplicar_borrar_velocidad(self):
        p = plan_base()
        n, _ = aplicar(p, {"op": "toma_duplicar", "g": 0, "k": 0})
        self.assertEqual(len(n["timeline"][0]["tomas"]), 2)
        self.assertAlmostEqual(n["proyecto"]["duracion"], 10.0)
        n, _ = aplicar(n, {"op": "toma_borrar", "g": 0, "k": 1})
        self.assertEqual(n["timeline"][0]["tomas"], p["timeline"][0]["tomas"])
        n, _ = aplicar(p, {"op": "toma_velocidad", "g": 1, "k": 3, "velocidad": 1.5, "mantener_fuente": True})
        t = n["timeline"][1]["tomas"][1]
        self.assertAlmostEqual(t["dur"], 1.0)                      # 1.5 s de fuente a 1.5x
        with self.assertRaises(OpError):
            aplicar({**p, "timeline": [p["timeline"][0]]}, {"op": "toma_borrar", "g": 0, "k": 0})

    def test_props_serie(self):
        p = plan_base()
        n, _ = aplicar(p, {"op": "toma_props", "g": 1, "k": 1, "props": {"shake": 20}, "toda_serie": True})
        self.assertEqual(n["timeline"][1]["tomas"][0]["shake"], 20)
        self.assertIn("serie", n["timeline"][1]["tomas"][0])
        n, _ = aplicar(p, {"op": "toma_props", "g": 1, "k": 1, "props": {"inicio": 4.5}})
        self.assertEqual(n["timeline"][1]["tomas"][0]["serie"][1], ["A", 4.5])
        n, _ = aplicar(p, {"op": "toma_props", "g": 1, "k": 1, "props": {"shake": 20}})
        self.assertEqual(len(n["timeline"][1]["tomas"]), 4)       # separada
        self.assertEqual(n["timeline"][1]["tomas"][1]["shake"], 20)
        self.assertNotIn("shake", n["timeline"][1]["tomas"][0])

    def test_grupos(self):
        p = plan_base()
        n, _ = aplicar(p, {"op": "grupo_dividir", "g": 1, "k": 3})
        self.assertEqual([len(g["tomas"]) for g in n["timeline"]], [1, 1, 1])
        self.assertEqual(n["timeline"][2]["id"], "monta_2")
        n, _ = aplicar(n, {"op": "grupo_props", "g": 2, "props": {"transicion": {"tipo": "glitch", "dur": 0.4}}})
        n, _ = aplicar(n, {"op": "grupo_unir", "g": 2})
        self.assertEqual(len(n["timeline"]), 2)
        n, _ = aplicar(p, {"op": "grupo_mover", "g": 1, "a": 0})
        self.assertEqual(n["timeline"][0]["id"], "monta")
        self.assertNotIn("transicion", n["timeline"][0])
        self.assertAlmostEqual(M.total(n), 8.0)

    def test_efectos(self):
        p = plan_base()
        n, _ = aplicar(p, {"op": "efecto_agregar", "g": 0, "k": 0, "donde": "toma", "efecto": "crash_zoom"})
        self.assertEqual(n["timeline"][0]["tomas"][0]["efectos"], [{"efecto": "crash_zoom"}])
        n, _ = aplicar(n, {"op": "efecto_props", "g": 0, "k": 0, "donde": "toma", "j": 0, "props": {"fuerza": 0.2}})
        self.assertEqual(n["timeline"][0]["tomas"][0]["efectos"][0]["fuerza"], 0.2)
        n, _ = aplicar(n, {"op": "efecto_agregar", "g": 1, "k": 0, "donde": "grupo", "efecto": "impacto"})
        self.assertEqual(n["timeline"][1]["efectos"], [{"preset": "impacto"}])
        n, _ = aplicar(n, {"op": "efecto_borrar", "g": 0, "k": 0, "donde": "toma", "j": 0})
        self.assertNotIn("efectos", n["timeline"][0]["tomas"][0])
        n, info = aplicar(n, {"op": "lista_nuevo", "lista": "efectos", "item": "vhs"})
        self.assertEqual(n["efectos"], [{"efecto": "vhs"}])
        n, _ = aplicar(n, {"op": "lista_mover", "lista": "efectos", "i": 0, "delta": 1.0})
        self.assertEqual((n["efectos"][0]["desde"], n["efectos"][0]["hasta"]), (1.0, 9.0))

    def test_overlays(self):
        p = plan_base()
        n, info = aplicar(p, {"op": "lista_nuevo", "lista": "overlays",
                              "item": {"texto": "NUEVO", "t_in": 3, "t_out": 4, "anim": "maquina"}})
        self.assertEqual(n["overlays"][2]["id"], "texto")
        self.assertEqual(info["sel"], {"tipo": "overlays", "i": 2})
        n, _ = aplicar(n, {"op": "lista_mover", "lista": "overlays", "i": 1, "a": 5.0})   # t_out "fin" -> número
        self.assertEqual((n["overlays"][1]["t_in"], n["overlays"][1]["t_out"]), (5.0, 7.0))
        n, _ = aplicar(n, {"op": "lista_recortar", "lista": "overlays", "i": 0, "lado": "fin", "t": 1.0})
        self.assertEqual(n["overlays"][0]["t_out"], 1.0)
        n, _ = aplicar(n, {"op": "lista_dividir", "lista": "overlays", "i": 1, "t": 6.0})
        self.assertEqual((n["overlays"][1]["t_out"], n["overlays"][2]["t_in"]), (6.0, 6.0))
        n, _ = aplicar(n, {"op": "lista_orden", "lista": "overlays", "i": 0, "a": 3})
        self.assertEqual(n["overlays"][3]["id"], "t1")
        n, _ = aplicar(n, {"op": "estilo_propio", "i": 3, "props": {"borde": 9, "sombra": False}})
        self.assertEqual(n["overlays"][3]["estilo"], "propio_t1")
        self.assertEqual(n["estilos"]["propio_t1"], {"tamano": 40, "color": "blanco", "borde": 9, "sombra": False})
        self.assertEqual(n["estilos"]["barra"], {"tamano": 40, "color": "blanco"})

    def test_musica_y_listas(self):
        p = plan_base()
        n, _ = aplicar(p, {"op": "lista_dividir", "lista": "musica", "i": 0, "t": 4.0})
        trs = n["musica"]["tramos"]
        self.assertEqual([(t["desde"], t["hasta"], t["en"]) for t in trs], [(0.0, 4.0, 0.0), (4.0, 8.0, 4.0)])
        n, _ = aplicar(n, {"op": "lista_recortar", "lista": "musica", "i": 1, "lado": "inicio", "t": 5.0})
        self.assertEqual((n["musica"]["tramos"][1]["desde"], n["musica"]["tramos"][1]["en"]), (5.0, 5.0))
        n, _ = aplicar(n, {"op": "lista_mover", "lista": "sfx", "i": 0, "delta": 0.5})
        self.assertEqual(n["sfx"][0]["t"], 2.5)
        n, _ = aplicar(n, {"op": "lista_duplicar", "lista": "sfx", "i": 0, "delta": 1})
        self.assertEqual([s["t"] for s in n["sfx"]], [2.5, 3.5])
        n, _ = aplicar(n, {"op": "lista_borrar", "lista": "flashes", "i": 0})
        self.assertEqual(n["flashes"], [])
        n, _ = aplicar(n, {"op": "lista_nuevo", "lista": "voz", "item": {"fuente": "A", "desde": 1, "hasta": 3, "en": 2}})
        self.assertEqual(n["voz"]["continua"][0]["en"], 2)

    def test_lote_e_insertar(self):
        p = plan_base()
        n, info = aplicar(p, {"op": "lote", "ops": [{"op": "grupo_dividir", "g": 1, "k": 1},
                                                    {"op": "grupo_props", "g": 2, "props": {"transicion": "glitch"}}]})
        self.assertEqual(n["timeline"][2]["transicion"], "glitch")
        n, info = aplicar(p, {"op": "toma_insertar", "g": 0, "k": 0, "ruta": "C:/x/nuevo.mp4",
                              "toma": {"inicio": 2, "dur": 1}})
        self.assertEqual(n["timeline"][0]["tomas"][0]["fuente"], "B")
        self.assertEqual(n["fuentes"]["B"], "C:/x/nuevo.mp4")
        self.assertAlmostEqual(n["proyecto"]["duracion"], 9.0)
        with self.assertRaises(OpError):
            aplicar(p, {"op": "no_existe"})

    def test_integracion_estilos_base_auto_y_gusto(self):
        p = plan_base()
        p["_gusto"] = {"version": 1, "cambios": ["apertura"]}
        p["overlays"].append({"id": "auto_cierre_titulo", "texto": "OBRA", "estilo": "titulo", "t_in": 6, "t_out": "fin"})
        n, _ = aplicar(p, {"op": "lista_props", "lista": "overlays", "i": 2, "props": {"texto": "OBRA MAESTRA"}})
        self.assertEqual(n["_gusto"], p["_gusto"])
        self.assertEqual(n["overlays"][2]["id"], "auto_cierre_titulo")
        n, _ = aplicar(n, {"op": "lista_duplicar", "lista": "overlays", "i": 2})
        self.assertFalse(n["overlays"][3]["id"].startswith("auto_"))
        # estilo predefinido del motor (no declarado en el plan)
        n, _ = aplicar(n, {"op": "estilo_propio", "i": 2, "props": {"borde": 12}})
        est = n["estilos"][n["overlays"][2]["estilo"]]
        self.assertEqual((est["tamano"], est["borde"]), (150, 12))
        n, _ = aplicar(p, {"op": "seccion_props", "seccion": "estilos.titulo", "props": {"color": "#FF0000"}})
        self.assertEqual(n["estilos"]["titulo"]["tamano"], 150)
        self.assertEqual(n["estilos"]["titulo"]["color"], "#FF0000")

    def test_recorte_formas(self):
        from videostudio.editor.medios import resolver_fuente, _filtro_recorte
        for v, esperado in ((4, "crop=iw-8:ih-8:4:4"), ([2, 4, 6, 8], "crop=iw-8:ih-12:2:4"), ("1490:600:4:4", "crop=1490:600:4:4")):
            p = {"fuentes": {"A": {"ruta": __file__, "recorte": v}}}
            ruta, rec = resolver_fuente(p, "A", ".")
            self.assertTrue(ruta)
            self.assertEqual(_filtro_recorte(rec), esperado)

    def test_subplan(self):
        p = plan_base()
        sp = subplan(p, 1.0, 5.5)
        self.assertAlmostEqual(M.total(sp), 4.5)
        self.assertEqual(sp["proyecto"]["duracion"], 4.5)
        self.assertEqual(sp["timeline"][0]["tomas"][0]["inicio"], 2.0)
        self.assertNotIn("transicion", sp["timeline"][0])
        self.assertIn("transicion", sp["timeline"][1])
        self.assertEqual([(o["texto"], o["t_in"], o["t_out"]) for o in sp["overlays"]], [("HOLA", 0.0, 1.5)])
        self.assertEqual(sp["sfx"], [{"tipo": "boom", "t": 1.0}])
        self.assertEqual(sp["musica"]["tramos"][0]["desde"], 1.0)
        self.assertEqual(sp["musica"]["tramos"][0]["en"], 0.0)
        last = sp["timeline"][1]["tomas"][-1]
        self.assertAlmostEqual(last["dur"], 0.5)


class TestEditorV2(unittest.TestCase):
    """Multi-pista, portapapeles, ripple, cámara con keyframes y transformaciones (29/30-sep-2026)."""

    def test_pegar_con_desplazamiento_e_ids_nuevos(self):
        p = plan_base()
        items = [copy.deepcopy(p["overlays"][0]), {"texto": "B", "t_in": 1.0, "t_out": 1.5, "id": "auto_x"}]
        n, info = aplicar(p, {"op": "lista_pegar", "lista": "overlays", "items": items, "dt": 3.0})
        self.assertEqual(len(n["overlays"]), 4)
        self.assertEqual((n["overlays"][2]["t_in"], n["overlays"][2]["t_out"]), (3.5, 5.5))
        self.assertNotEqual(n["overlays"][2]["id"], "t1")
        self.assertFalse(n["overlays"][3]["id"].startswith("auto_"))
        self.assertEqual(info["nuevos"], {"lista": "overlays", "i": [2, 3]})

    def test_ripple_recorre_textos_sfx_y_flashes(self):
        p = plan_base()
        # la primera toma termina en 2.0: alargarla 1 s recorre lo que empieza en >= 2.0
        n, info = aplicar(p, {"op": "toma_recortar", "g": 0, "k": 0, "lado": "fin", "delta": 1.0, "ripple": True})
        self.assertAlmostEqual(M.total(n), 9.0)
        self.assertEqual(n["overlays"][0]["t_in"], 0.5)          # empieza antes: no se mueve
        self.assertEqual(n["overlays"][1]["t_in"], 7.0)          # FIN (t_out "fin") se recorre
        self.assertEqual(n["sfx"][0]["t"], 3.0)
        self.assertEqual(n["flashes"][0]["t"], 3.0)
        self.assertTrue(any("ripple" in a for a in info["avisos"]))
        sin, _ = aplicar(p, {"op": "toma_recortar", "g": 0, "k": 0, "lado": "fin", "delta": 1.0})
        self.assertEqual(sin["sfx"][0]["t"], 2.0)                # sin ripple no cambia
        b, _ = aplicar(p, {"op": "toma_borrar", "g": 0, "k": 0, "ripple": True})
        self.assertEqual(b["sfx"][0]["t"], 0.0)

    def test_vista_camara_pistas_y_audio(self):
        p = plan_base()
        p["timeline"][0]["tomas"][0].update(movimiento="push", keyframes=[{"t": 0.5, "zoom": 1.5}])
        p["overlays"][0].update(pista=2, escala=1.5, keyframes=[{"t": 0, "dx": -100}])
        p["musica"]["tramos"][0]["fade_in"] = 1.5
        v = M.vista(p)
        x = v["grupos"][0]["tomas"][0]
        self.assertEqual(x["cam"], [1.02, 1.15, [0.0, 0.0], [0.0, 0.0]])
        self.assertEqual(x["keyframes"][0]["zoom"], 1.5)
        self.assertEqual((v["overlays"][0]["pista"], v["overlays"][0]["escala"]), (2, 1.5))
        self.assertEqual(v["overlays"][1]["pista"], 1)
        self.assertEqual(v["musica"][0]["fade_in"], 1.5)
        self.assertEqual(v["sfx"][0]["volumen"], 0.8)

    def test_texto_vivo_separa_transformaciones(self):
        from videostudio.editor import texto_vivo
        base, tf = texto_vivo.separar_tf({"texto": "A", "t_in": 0, "escala": 2, "keyframes": [{"t": 0, "dx": 5}]})
        self.assertEqual(base, {"texto": "A", "t_in": 0})
        self.assertEqual(set(tf), {"escala", "keyframes"})


class TestGuardadoYApi(unittest.TestCase):
    """Proyecto sintético en una carpeta temporal: validación con el motor, historial y API HTTP."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="deveyes_editor_")
        cls.raiz = os.path.join(cls.tmp, "proyectos")
        from videostudio.pipeline.proyecto import Proyecto
        cls.proy = Proyecto.crear("Prueba editor", os.path.join(cls.raiz, "Prueba_editor"))
        media = cls.proy.ruta("media")
        _ffmpeg("-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=16", "-pix_fmt", "yuv420p", os.path.join(media, "a.mp4"))
        _ffmpeg("-f", "lavfi", "-i", "sine=f=220:d=12", os.path.join(media, "m.wav"))
        cls.proy.guardar_version(plan_base(), "generar", resumen="plan inicial")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_1_validar_y_guardar_fusionando(self):
        from videostudio.editor import guardado
        errores, _ = guardado.validar(self.proy, plan_base())
        self.assertEqual(errores, [])
        malo = copy.deepcopy(plan_base())
        malo["timeline"][1]["transicion"]["dur"] = 5
        errores, _ = guardado.validar(self.proy, malo)
        self.assertTrue(errores)
        p1, _ = aplicar(self.proy.plan(), {"op": "toma_dividir", "t": 6.0})
        guardado.guardar(self.proy, p1, "s1", "dividir toma")
        p2, _ = aplicar(p1, {"op": "lista_mover", "lista": "sfx", "i": 0, "delta": 1})
        info = guardado.guardar(self.proy, p2, "s1", "mover SFX")
        hist = self.proy.historial()
        self.assertEqual([v["accion"] for v in hist], ["generar", "edicion"])      # la sesión se fusiona
        self.assertEqual(info["n_cambios"], 2)
        self.assertEqual(self.proy.plan(), p2)
        guardado.guardar(self.proy, p2, "s2", "otra sesión")
        self.assertEqual([v["accion"] for v in self.proy.historial()], ["generar", "edicion", "edicion"])
        self.proy.deshacer()                                                         # deshacer del pipeline
        self.assertEqual(self.proy.plan(), p2)
        self.proy.deshacer()
        self.assertEqual(self.proy.plan(), plan_base())

    def test_2_api(self):
        from fastapi.testclient import TestClient
        from videostudio.app import editor_api, server
        viejo = editor_api.PROYECTOS_DEFECTO
        editor_api.PROYECTOS_DEFECTO = self.raiz
        try:
            c = TestClient(server.app)
            pid = self.proy.id
            r = c.get(f"/api/proyectos/{pid}/editor")
            self.assertEqual(r.status_code, 200, r.text)
            d = r.json()
            self.assertEqual(d["vista"]["total"], 8.0)
            self.assertTrue(d["fuentes"]["A"]["existe"])
            h = d["hash"]
            r = c.post(f"/api/proyectos/{pid}/editor/op", json={"op": {"op": "toma_dividir", "t": 1.0}, "base": h, "sesion": "api"})
            self.assertEqual(r.status_code, 200, r.text)
            h2 = r.json()["hash"]
            self.assertEqual(len(r.json()["plan"]["timeline"][0]["tomas"]), 2)
            # base vieja -> conflicto (p. ej. tras un ajuste de Claude)
            r = c.post(f"/api/proyectos/{pid}/editor/op", json={"op": {"op": "toma_dividir", "t": 1.5}, "base": h, "sesion": "api"})
            self.assertEqual(r.status_code, 409)
            self.assertTrue(r.json()["conflicto"])
            # un cambio que agrega errores se rechaza y no se guarda
            r = c.post(f"/api/proyectos/{pid}/editor/op", json={"op": {"op": "grupo_props", "g": 1, "props": {"transicion": {"tipo": "fade", "dur": 9}}}, "base": h2, "sesion": "api"})
            self.assertEqual(r.status_code, 422, r.text)
            self.assertEqual(c.get(f"/api/proyectos/{pid}/editor").json()["hash"], h2)
            # deshacer del editor = PUT del plan anterior
            r = c.put(f"/api/proyectos/{pid}/editor/plan", json={"plan": d["plan"], "base": h2, "sesion": "api"})
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(r.json()["hash"], h)
            # visor: cuadro, overlays y texto en vivo
            r = c.get(f"/api/proyectos/{pid}/editor/cuadro?t=3.2&w=320")
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.headers["content-type"], "image/jpeg")
            r = c.get(f"/api/proyectos/{pid}/editor/overlays?t=1.0")
            ovs = r.json()["overlays"]
            self.assertEqual(len(ovs), 1)
            self.assertEqual(c.get(ovs[0]["url"]).status_code, 200)
            r = c.post(f"/api/proyectos/{pid}/editor/texto", json={"overlay": {"texto": "EN VIVO", "tamano": 60, "color": "#FF3355", "t_in": 0, "t_out": 2}, "i": 9})
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(r.content[:4], b"\x89PNG")
            geo = json.loads(r.headers["x-geom"])
            self.assertEqual(geo["cx"], 320)
            r = c.post(f"/api/proyectos/{pid}/editor/texto", json={"overlay": {"texto": "X", "estilo": "noexiste", "t_in": 0, "t_out": 2}})
            self.assertEqual(r.status_code, 400)
            r = c.post(f"/api/proyectos/{pid}/editor/texto", json={"overlay": {"texto": "+2,500 PTS", "t_in": 0, "t_out": 1, "anim": "contador"}, "t_rel": 0.3})
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(c.get(f"/api/proyectos/{pid}/editor/onda?fuente=M1").json()["por_s"], 40)
            self.assertEqual(c.get(f"/api/proyectos/{pid}/editor/onda?fuente=M1&por_s=100").json()["por_s"], 100)
            # reproducción en vivo: proxies, audio, sfx y overlays de toda la línea de tiempo
            import time
            r = c.get(f"/api/proyectos/{pid}/editor/proxies?generar=1").json()["proxies"]
            self.assertIn("A", r)
            for _ in range(120):
                if c.get(f"/api/proyectos/{pid}/editor/proxies").json()["proxies"]["A"]["estado"] == "listo":
                    break
                time.sleep(0.25)
            r = c.get(f"/api/proyectos/{pid}/editor/proxy?fuente=A")
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.headers["content-type"], "video/mp4")
            r = c.get(f"/api/proyectos/{pid}/editor/proxy?fuente=A", headers={"Range": "bytes=0-99"})
            self.assertEqual(r.status_code, 206)
            self.assertEqual(c.get(f"/api/proyectos/{pid}/editor/audio?fuente=M1").status_code, 200)
            self.assertEqual(c.get("/api/editor/sfx/boom").content[:4], b"RIFF")
            self.assertEqual(c.get("/api/editor/sfx/nada").status_code, 404)
            todos = c.get(f"/api/proyectos/{pid}/editor/overlays_todos").json()["overlays"]
            self.assertEqual(len(todos), len(d["plan"]["overlays"]))
            self.assertTrue(all("url" in o and "tf" in o for o in todos))
            vs = c.get(f"/api/proyectos/{pid}/editor/versiones").json()["versiones"]
            self.assertTrue(vs and vs[0]["actual"])
            self.assertEqual(c.get(f"/api/proyectos/{pid}/editor/version_mini?n={vs[-1]['n']}").headers["content-type"], "image/jpeg")
            self.assertEqual(c.get(f"/api/proyectos/{pid}/editor/exportar").json()["estado"], "ninguno")
            cat = c.get("/api/editor/catalogo").json()
            self.assertTrue(cat["efectos"] and cat["transiciones"] and cat["tipografias"])
            self.assertIn("maquina", [a["nombre"] for a in cat["anims"]])
        finally:
            editor_api.PROYECTOS_DEFECTO = viejo


class TestEscenas(unittest.TestCase):
    """Overlays con "escena" (motor de animación): el editor no los renderiza en headless; los pasa al navegador."""

    def plan(self, tmp):
        p = plan_base()
        esc = {"formato": "deveyes/escena@1", "ancho": 640, "alto": 360, "semilla": 3,
               "recursos": {"logo": "logo.png"},
               "actores": [{"id": "logo", "tipo": "imagen", "params": {"src": "logo", "ancho": 200}, "x": 320, "y": 100,
                            "comportamientos": [{"tipo": "fisica", "rebote": 0.5}]},
                           {"id": "t", "tipo": "texto", "params": {"texto": "HOLA"}, "x": 320, "y": 250}]}
        with open(os.path.join(tmp, "a.escena.json"), "w", encoding="utf-8") as fh:
            json.dump(esc, fh)
        p["overlays"].append({"id": "escena", "escena": esc, "t_in": 3.0, "t_out": 5.0, "pista": 2})
        p["overlays"].append({"escena": "a.escena.json", "t_in": 1.0, "t_out": 2.0})
        return p

    def test_vista_y_texto_vivo_sin_render(self):
        from unittest import mock
        from videostudio.editor import texto_vivo
        tmp = tempfile.mkdtemp(prefix="deveyes_escena_")
        try:
            p = self.plan(tmp)
            v = M.vista(p)
            o = v["overlays"][2]
            self.assertEqual((o["tipo"], o["pista"], o["t_in"], o["t_out"]), ("escena", 2, 3.0, 5.0))
            self.assertIn("Escena (2 actores)", o["etiqueta"])
            self.assertEqual(v["overlays"][3]["tipo"], "escena")
            # si algo intentara renderizar la secuencia en el navegador headless, la prueba falla
            with mock.patch("videostudio.engine.texto.png_overlay", side_effect=AssertionError("no debe renderizar")):
                act = texto_vivo.activos(p, 3.5, tmp)
                esc = [x for x in act if x.get("tipo") == "escena"]
                self.assertEqual(len(esc), 1)
                self.assertEqual((esc[0]["i"], esc[0]["t_in"], esc[0]["t_out"], esc[0]["pista"]), (2, 3.0, 5.0, 2))
                self.assertNotIn("error", esc[0])
                self.assertTrue(os.path.isabs(esc[0]["escena"]["recursos"]["logo"]))   # rutas resueltas
                tod = [x for x in texto_vivo.todos(p, tmp) if x.get("tipo") == "escena"]
                self.assertEqual([x["i"] for x in tod], [2, 3])
                self.assertEqual(tod[1]["escena"]["semilla"], 3)          # la ruta .escena.json se leyó
                with self.assertRaises(texto_vivo.TextoError):
                    texto_vivo.render_overlay(p, p["overlays"][2], 2, tmp)
            # los textos siguen saliendo con su PNG
            self.assertTrue(any(x.get("tipo") == "texto" and "png" in x for x in texto_vivo.activos(p, 1.0, tmp)))
            # moverla, recortarla y cambiar sus actores con las operaciones de siempre
            n, info = aplicar(p, {"op": "lista_mover", "lista": "overlays", "i": 2, "a": 4.0})
            self.assertEqual((n["overlays"][2]["t_in"], n["overlays"][2]["t_out"]), (4.0, 6.0))
            n, _ = aplicar(n, {"op": "lista_recortar", "lista": "overlays", "i": 2, "lado": "fin", "t": 5.5})
            self.assertEqual(n["overlays"][2]["t_out"], 5.5)
            esc2 = copy.deepcopy(n["overlays"][2]["escena"])
            esc2["actores"][0]["comportamientos"][0]["activo"] = False
            n, _ = aplicar(n, {"op": "lista_props", "lista": "overlays", "i": 2, "props": {"escena": esc2}})
            self.assertFalse(n["overlays"][2]["escena"]["actores"][0]["comportamientos"][0]["activo"])
            n, info = aplicar(n, {"op": "lista_nuevo", "lista": "overlays", "item": {"escena": esc2, "t_in": 0, "t_out": 1}})
            self.assertEqual(n["overlays"][-1]["id"], "escena_2")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
