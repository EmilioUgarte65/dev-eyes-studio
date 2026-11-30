# -*- coding: utf-8 -*-
"""Pruebas del runtime del rig (5-oct): vida, pies plantados, principios, IK de dos huesos, eje Z, resortes,
transiciones, reacciones con retraso, punto() para el motor, mangas en pose T y calidad de la biblioteca ampliada.

    python -m unittest videostudio.animacion.rig.tests.test_vida
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import unittest

import numpy as np

from .. import calidad, clips as C

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.abspath(os.path.join(AQUI, "..", "..", "..", ".."))
OBRERO = os.path.join(RAIZ, "assets", "rigs", "obrero")
BIBLIO = os.path.join(RAIZ, "assets", "animaciones")
NUEVAS = ["encogerse_hombros", "pulgar_arriba", "cruzar_brazos", "manos_en_cintura", "rascarse_cabeza", "taparse_cara",
          "llamar", "senalar_arriba", "triste", "enojado", "sorprendido", "asustado", "nervioso", "reir",
          "baile_brazos_arriba", "baile_robot", "baile_lado", "cargar_caja", "palear", "medir", "clavar", "serruchar",
          "dar_mano", "abrazar", "chocar_cinco", "entregar", "recibir", "recibir_golpe", "empujar", "caminar_cansado",
          "caminar_feliz", "caminar_sigiloso", "caminar_triste", "caminar_presumido", "trotar"]

_RES = None


def resultados() -> dict:
    global _RES
    if _RES is None:
        r = subprocess.run(["node", os.path.join(AQUI, "vida_node.mjs"), os.path.join(OBRERO, "rig.json"), BIBLIO],
                           capture_output=True, text=True, timeout=300)
        if r.returncode:
            raise AssertionError(r.stderr[-1500:])
        _RES = json.loads(r.stdout)
    return _RES


@unittest.skipUnless(shutil.which("node") and os.path.isfile(os.path.join(OBRERO, "rig.json")), "sin node u obrero")
class TestRuntime(unittest.TestCase):
    def test_ik_dos_huesos(self):
        ik = resultados()["ik2"]
        for r in ik:
            self.assertLess(r["error"], 0.01)
        self.assertEqual(ik[0]["lado"], 1)
        self.assertEqual(ik[1]["lado"], -1)

    def test_pies_plantados(self):
        p = resultados()["pies"]
        self.assertGreater(p["apoyos"], 30)
        self.assertGreater(p["quietos"] / p["apoyos"], 0.65)            # el pie apoyado casi no se mueve en el mundo
        self.assertGreater(p["quietos"] / p["apoyos"], p["quietos_sin_plantar"] + 0.2)

    def test_determinismo(self):
        self.assertEqual(resultados()["determinismo"], 0)

    def test_principios(self):
        p = resultados()["principios"]
        self.assertGreater(p["agache_con"], p["agache_sin"] * 1.3)    # anticipación: se agacha más antes de saltar
        self.assertLess(p["ey_min_aterrizaje"], 0.97)                    # squash al aterrizar

    def test_vida(self):
        v = resultados()["vida"]
        self.assertGreaterEqual(len(set(v["acciones"]) - {"nada"}), 3)    # idle con variaciones
        self.assertGreater(max(v["torso_sa"]) - min(v["torso_sa"]), 0.03)  # respiración visible
        self.assertLess(v["mirada"], -3)                                 # mira hacia arriba a la derecha
        self.assertGreater(v["mirada_dir"][0], 0.5)

    def test_eje_z(self):
        a, b = resultados()["z"]
        self.assertLess(a.index("brazo_i"), a.index("nucleo"))           # el brazo de atrás empieza detrás
        self.assertGreater(b.index("brazo_i"), b.index("nucleo"))        # y pasa por delante del cuerpo

    def test_resortes(self):
        r = resultados()["resortes"]
        self.assertEqual(r["dif"], 0)
        self.assertGreater(r["desvio"], 0.5)

    def test_empatar_y_reaccion(self):
        e, r = resultados()["empatar"], resultados()["reaccion"]
        self.assertTrue(e["empatada"])
        self.assertAlmostEqual(r["golpe"], 1.1, places=3)
        self.assertGreaterEqual(r["inicio"] - r["golpe"], 0.1 - 1e-6)
        self.assertLessEqual(r["inicio"] - r["golpe"], 0.3 + 1e-6)

    def test_punto(self):
        p = resultados()["punto"]
        self.assertTrue(0 <= p["mano"][0] <= p["w"] * 1.5 and 0 <= p["mano"][1] <= p["h"])
        self.assertGreater(p["pies"][1], 0.85 * p["h"])
        self.assertAlmostEqual(p["tf"]["x"], p["mano"][0], places=3)


class TestBibliotecaAmpliada(unittest.TestCase):
    def test_existen_y_validan(self):
        for cid in NUEVAS:
            ruta = os.path.join(BIBLIO, cid + C.EXT)
            self.assertTrue(os.path.isfile(ruta), cid)
            c, err, _ = C.validar(json.load(open(ruta, encoding="utf-8")), recortar=False)
            self.assertEqual(err, [], cid)
            self.assertTrue(os.path.isfile(os.path.join(BIBLIO, cid + ".gif")), cid)

    @unittest.skipUnless(os.path.isfile(os.path.join(OBRERO, "original.png")), "obrero sin piezas")
    def test_calidad_en_el_obrero(self):
        """Prueba automática de calidad: ninguna animación nueva estira, pliega ni abre grietas en el obrero."""
        rig = json.load(open(os.path.join(OBRERO, "rig.json"), encoding="utf-8"))
        M = calidad._malla(rig)
        malas = []
        for cid in NUEVAS:
            r = calidad.probar_clip(rig, json.load(open(os.path.join(BIBLIO, cid + C.EXT), encoding="utf-8")), n=8, malla=M)
            if not r["ok"]:
                malas.append((cid, r["motivo"]))
        self.assertEqual(malas, [])


class TestMangasEnT(unittest.TestCase):
    def test_manga_ancha_es_del_brazo(self):
        """Pose T con manga más gruesa que el brazo: lo que sale de la columna del tronco es del brazo (sin
        "fantasma" de manga al bajarlo) y el relleno no pinta tronco fuera de la columna."""
        from .. import piezas
        H, W = 400, 600
        m = np.zeros((H, W), bool)
        m[120:330, 250:350] = True       # tronco
        m[100:170, 100:250] = True       # manga izquierda (gruesa)
        m[100:170, 350:500] = True       # manga derecha
        m[125:145, 20:100] = True        # brazo izquierdo (delgado)
        m[125:145, 500:580] = True
        m[40:120, 280:320] = True        # cabeza
        huesos = [{"nombre": "pelvis", "padre": None, "inicio": [300, 330], "fin": [300, 300]},
                  {"nombre": "torso", "padre": "pelvis", "inicio": [300, 330], "fin": [300, 120]},
                  {"nombre": "cabeza", "padre": "torso", "inicio": [300, 120], "fin": [300, 40]},
                  {"nombre": "brazo_i", "padre": "torso", "inicio": [265, 135], "fin": [180, 135]},
                  {"nombre": "antebrazo_i", "padre": "brazo_i", "inicio": [180, 135], "fin": [60, 135]},
                  {"nombre": "mano_i", "padre": "antebrazo_i", "inicio": [60, 135], "fin": [20, 135]},
                  {"nombre": "brazo_d", "padre": "torso", "inicio": [335, 135], "fin": [420, 135]},
                  {"nombre": "antebrazo_d", "padre": "brazo_d", "inicio": [420, 135], "fin": [540, 135]},
                  {"nombre": "mano_d", "padre": "antebrazo_d", "inicio": [540, 135], "fin": [580, 135]}]
        lab = piezas.etiquetas(m, huesos)
        nombres = [b["nombre"] for b in huesos]
        manga = lab[100:170, 120:245]
        self.assertTrue(np.isin(manga[manga >= 0], [nombres.index(n) for n in ("brazo_i", "antebrazo_i", "mano_i")]).all())
        manga = lab[100:170, 360:495]
        self.assertTrue(np.isin(manga[manga >= 0], [nombres.index(n) for n in ("brazo_d", "antebrazo_d", "mano_d")]).all())


if __name__ == "__main__":
    unittest.main()
