# -*- coding: utf-8 -*-
"""Pendientes del análisis (5-oct-2026): fondo liso con voz no es EVITAR, vocabulario propio para whisper, cursor y
clics, gestos con pose, mosaicos dudosos descritos por la IA (simulada), decodificación por hardware con respaldo y
los disparadores nuevos de eventos (gesto, clic, risa, objeto)."""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

import numpy as np


class TestVacioConPresencia(unittest.TestCase):
    def test_entrevista_fondo_liso_con_voz(self):
        from videostudio.analysis.perfiles import base
        lt = {"fps": 1.0, "etq": ["pantalla vacía"] * 10, "conf": [0.9] * 10, "ocr": [None] * 10, "fuente": ["clip"] * 10}
        et = {"voz": {"palabras": [[2.0, 2.4, "hola"], [3.0, 3.5, "Grupo"]]}, "caras": {"cada": 2, "muestras": [[6, [[0.5, 0.5, 0.2, 0.3]]]]}}
        base._vacias_con_presencia(lt, et)
        self.assertEqual(lt["etq"][0], "pantalla vacía")                    # sin voz ni cara: sigue siendo EVITAR
        self.assertEqual(lt["etq"][2], base.CON_PRESENCIA)                   # voz
        self.assertEqual(lt["etq"][6], base.CON_PRESENCIA)                   # cara
        from videostudio.analysis.perfiles import PERFILES
        self.assertEqual(PERFILES["entrevista"].clase(base.CON_PRESENCIA), "neutra")


class TestVocabulario(unittest.TestCase):
    def test_corrige_y_prompt(self):
        from videostudio.analysis import vocabulario as V
        pal = [[0, .3, "Somos"], [.3, .6, "Dev"], [.6, 1, "ais"], [1, 1.4, "studio."], [2, 2.2, "hoy"]]
        nuevas, n = V.corregir_palabras(pal, V.DEFECTO)
        self.assertEqual([w[2] for w in nuevas], ["Somos", "Dev-eyes Studio.", "hoy"])
        self.assertEqual(nuevas[1][:2], [.3, 1.4])
        self.assertEqual(n, 1)
        self.assertIn("Dev-eyes Studio", V.prompt_inicial(V.DEFECTO))
        self.assertEqual(V.corregir_texto("visita dev ais studio hoy", V.DEFECTO), "visita Dev-eyes Studio hoy")

    def test_por_perfil_y_proyecto(self):
        from videostudio.analysis import vocabulario as V
        tmp = tempfile.mkdtemp()
        try:
            with mock.patch.dict(os.environ, {"DEVEYES_VOCABULARIO": os.path.join(tmp, "v.json")}):
                self.assertEqual(V.cargar()[0]["termino"], "Dev-eyes Studio")     # de fábrica
                V.guardar([{"termino": "Te Ve Toys", "variantes": ["teve tois"]}])
                V.guardar(["VideoStudio"], tmp)
                ts = [t["termino"] for t in V.cargar(tmp)]
                self.assertEqual(ts, ["Te Ve Toys", "VideoStudio"])
                self.assertNotEqual(V.huella(V.cargar(tmp)), V.huella(V.DEFECTO))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestCursor(unittest.TestCase):
    def test_movimiento_y_clic(self):
        from videostudio.analysis.etapas.cursor import detectar
        H, W = 180, 320
        cuadros = []
        for i in range(30):
            f = np.full((H, W), 200, np.uint8)
            if i < 20:
                x = 40 + min(i, 15) * 10                     # se mueve 15 cuadros y se queda quieto en x=190
                f[60:70, x:x + 6] = 0
            else:
                f[:, :] = 90                                  # se abrió otra pantalla (cambio grande) tras quedarse quieto
                f[60:70, 190:196] = 0
            cuadros.append(f)
        r = detectar(cuadros, 5.0)
        self.assertTrue(r["movimientos"])
        self.assertEqual(len(r["clics"]), 1)
        self.assertAlmostEqual(r["clics"][0]["x"], 0.6, delta=0.05)
        self.assertAlmostEqual(r["clics"][0]["t"], 3.8, delta=0.3)


class TestPose(unittest.TestCase):
    def _cuerpo(self, n):
        P = np.zeros((n, 17, 2))
        P[:, 0] = [100, 40]                                  # nariz
        P[:, 5], P[:, 6] = [80, 70], [120, 70]               # hombros
        P[:, 7], P[:, 8] = [75, 100], [125, 100]             # codos
        P[:, 9], P[:, 10] = [75, 130], [125, 130]            # muñecas abajo
        P[:, 11], P[:, 12] = [85, 150], [115, 150]           # cadera
        return P, np.ones((n, 17))

    def test_gestos(self):
        from videostudio.analysis.etapas.pose import clasificar
        P, S = self._cuerpo(40)
        P[10:16, 10] = [125, 20]                             # levanta la mano derecha 6 cuadros (1.2 s a 5 fps)
        P[25:28, 11:13, 1] -= 40                             # salto: la cadera sube
        g = clasificar(P, S, 5.0)
        tipos = [x[2] for x in g]
        self.assertIn("levantar la mano", tipos)
        self.assertIn("saltar", tipos)
        a = next(x for x in g if x[2] == "levantar la mano")
        self.assertAlmostEqual(a[0], 2.0)
        P, S = self._cuerpo(20)
        for i in range(20):                                  # aplaude: muñecas se juntan y separan
            d = 4 if i % 2 == 0 else 30
            P[i, 9], P[i, 10] = [100 - d, 100], [100 + d, 100]
        self.assertIn("aplaudir", [x[2] for x in clasificar(P, S, 5.0)])


class TestDescribir(unittest.TestCase):
    def test_tramo_dudoso_con_ia_simulada_y_tope(self):
        from videostudio.analysis import describir as D
        res = {"perfil": "videojuego", "medios": [{"id": "A", "ruta": "a.mp4", "contenido": {
            "tramos": [{"t0": 10, "t1": 30, "etq": "menú", "conf": 0.3, "fuente": "clip", "clase": "neutra"},
                       {"t0": 40, "t1": 44, "etq": "combate", "conf": 0.2, "fuente": "clip", "clase": "accion"}],
            "lineas": ["10-30 menú .30 ?", "40-44 combate .20 ?"]}}]}
        llamadas = []

        def llamar(prompt, img):
            llamadas.append(prompt)
            return {"json": {"desc": "tienda con monedas", "etiqueta": "tienda", "evitar": False},
                    "uso": {"entrada": 700, "salida": 30}}
        with mock.patch.object(D, "mosaico", side_effect=lambda r, a, b, s: s):
            info = D.describir_dudosos(res, tempfile.gettempdir(), maximo=1, llamar=llamar, log=lambda m: None)
        self.assertEqual(info["descritos"], 1)
        self.assertEqual(len(llamadas), 1)                                   # tope de 1 mosaico
        self.assertEqual(res["medios"][0]["contenido"]["lineas"][0], "10-30 tienda .30 = «tienda con monedas»")
        self.assertFalse(D.activo())                                         # apagado por defecto


class TestHwaccel(unittest.TestCase):
    def test_respaldo_a_software(self):
        from videostudio.analysis import ffutil
        tmp = tempfile.mkdtemp()
        try:
            v = os.path.join(tmp, "v.mp4")
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=160x90:rate=10", "-t", "2",
                            "-pix_fmt", "yuv420p", v], check=True, capture_output=True)
            n = sum(1 for _ in ffutil.frames_bajos(v, 64, 2.0, 36, hw="metodo_que_no_existe"))
            self.assertGreaterEqual(n, 3)
            self.assertIn("metodo_que_no_existe", ffutil._HW_FALLO)
            with mock.patch.dict(os.environ, {"DEVEYES_HWACCEL": "no"}):
                self.assertIsNone(ffutil.hwaccel())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestEventosNuevos(unittest.TestCase):
    def test_gesto_clic_risa_y_objeto_sin_clip(self):
        from videostudio.analysis.eventos import buscar, eventos
        an = {"medios": [{"id": "A", "tipo": "video", "contenido": {"etapas": {
            "pose": {"gestos": [[3, 4, "aplaudir", 0.8]]}, "cursor": {"clics": [{"t": 7, "x": .2, "y": .3}]},
            "voz": {"palabras": [[9, 9.5, "jajaja"]]}}}}]}
        self.assertEqual(buscar(an, {"tipo": "gesto", "valor": "aplaudir"})[0]["t0"], 3)
        self.assertEqual(eventos(an, ("clic",))[0]["x"], .2)
        self.assertEqual(buscar(an, {"tipo": "risa"})[0]["t0"], 9)
        self.assertEqual(buscar(an, {"tipo": "objeto", "valor": "perro", "valor_en": "a dog"}), [])   # sin embeddings


if __name__ == "__main__":
    unittest.main()
