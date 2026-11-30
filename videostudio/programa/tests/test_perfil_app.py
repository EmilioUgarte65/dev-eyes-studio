# -*- coding: utf-8 -*-
"""Perfil de análisis «app» con la salud de la captura (`analysis/perfiles/app.py`): una captura SANA nunca queda
EVITAR por «error o página caída» o «pantalla vacía» (ni por CLIP ni por OCR), una caída sí (bandera honesta) y el
mapa trae las acciones grabadas de `<video>.eventos.json`. CLIP simulado (embeddings ortogonales), sin modelos."""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

import numpy as np

from videostudio.analysis.perfiles import perfil_de
from videostudio.analysis.perfiles import app as APP


def _txt_ortogonal(grupos):
    return np.eye(len(grupos), 16, dtype=np.float32)


class TestPerfilAppSalud(unittest.TestCase):
    """Recorrido simulado de 10 s: CLIP ve «error o página caída» en 0-6 (pantalla casi blanca de Excalidraw) con
    «lista o tarjetas» de segunda opción, y «pantalla principal» en 6-10; el OCR lee el aviso de Excalidraw."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="deveyes_app_")
        self.p = perfil_de("app")
        ids = [e.id for e in self.p.etiquetas if e.prompts]
        emb = np.zeros((10, 16), np.float32)
        for i in range(10):
            if i < 6:
                emb[i, ids.index(APP.ERROR)] = 1.0
                emb[i, ids.index("lista o tarjetas")] = 0.97
            else:
                emb[i, ids.index("pantalla principal")] = 1.0
            emb[i] /= np.linalg.norm(emb[i])
        f = os.path.join(self.tmp, "emb.npy")
        np.save(f, emb)
        self.cont = {"etapas": {"vision": {"emb": f, "fps": 1.0, "n": 10},
                                "ocr": {"fps": 1.0, "n": 10, "muestras": [
                                    [1.0, [["Browser storage can be cleared unexpectedly.", .9, .03, .5, .4]]]]}}}
        self.proy = os.path.join(self.tmp, "proyecto")
        os.makedirs(os.path.join(self.proy, "programa", "recorridos"))
        self.video = os.path.join(self.proy, "programa", "recorridos", "recorrido_1.mp4")
        self.pat = mock.patch("videostudio.analysis.etapas.vision.embeber_textos", _txt_ortogonal)
        self.pat.start()

    def tearDown(self):
        self.pat.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _medio(self, ruta=None):
        segs = [{"id": f"A#{k + 1:03d}", "t0": float(t), "t1": float(t + 2), "punt": 0.5, "mov": 0.3, "muerto": None,
                 "nit": 0.5} for k, t in enumerate(range(0, 10, 2))]
        return {"id": "A", "nombre": "recorrido_1.mp4", "tipo": "video", "dur": 10.0, "ruta": ruta or self.video,
                "analisis": {"dur": 10.0, "w": 1920, "h": 1200, "fps": 30, "segmentos": segs, "muertos": []}}

    def _ficha(self, salud):
        with open(os.path.join(self.proy, "programa", "ficha.json"), "w", encoding="utf-8") as fh:
            json.dump({"v": "de-programa/1", "recorridos": [{"ruta": "programa/recorridos/recorrido_1.mp4",
                                                             "salud": salud}]}, fh)

    def test_sin_ficha_igual_que_antes(self):
        """Un video que no salió de una captura: el perfil marca EVITAR como siempre (CLIP dice error)."""
        m = self._medio(os.path.join(self.tmp, "grabacion_usuario.mp4"))
        r = self.p.aplicar(m, self.cont)
        self.assertTrue(any(APP.ERROR in l and l.endswith("EVITAR") for l in r["lineas"]), r["lineas"])
        self.assertEqual(m["analisis"]["segmentos"][0].get("evitar"), APP.ERROR)
        self.assertNotIn("salud", r)

    def test_captura_sana_sin_falso_error(self):
        self._ficha({"estado": "ok", "motivos": [], "http": 200, "errores_js": 0, "uniforme": 0.953})
        m = self._medio()
        r = self.p.aplicar(m, self.cont)
        texto = " ".join(r["lineas"])
        self.assertNotIn("EVITAR", texto)
        self.assertNotIn(APP.ERROR, texto)
        self.assertIn("lista o tarjetas", texto)                         # la segunda opción de CLIP, no un error
        self.assertFalse(any(s.get("evitar") for s in m["analisis"]["segmentos"]))
        self.assertGreaterEqual(m["analisis"]["segmentos"][0]["punt"], 0.5)
        self.assertEqual(r["salud"]["estado"], "ok")

    def test_captura_sana_ocr_404_no_manda(self):
        """Un tablero sano que muestra «404» y «Page not found» en una tarjeta: por texto no se descarta."""
        self._ficha({"estado": "ok", "motivos": []})
        cont = dict(self.cont)
        cont["etapas"] = dict(cont["etapas"], ocr={"fps": 1.0, "n": 10, "muestras": [
            [7.0, [["404", .9, .2, .5, .4], ["Página no encontrada", .9, .05, .5, .6]]]]})
        r = self.p.aplicar(self._medio(), cont)
        self.assertNotIn("EVITAR", " ".join(r["lineas"]))

    def test_carga_por_ocr_se_respeta(self):
        """«Cargando…» leído en pantalla sí existe aunque la página esté sana: ese momento se evita."""
        self._ficha({"estado": "ok", "motivos": []})
        cont = dict(self.cont)
        cont["etapas"] = dict(cont["etapas"], ocr={"fps": 1.0, "n": 10, "muestras": [
            [8.0, [["Cargando...", .9, .05, .5, .5]]]]})
        r = self.p.aplicar(self._medio(), cont)
        self.assertTrue(any(APP.CARGA in l and l.endswith("EVITAR") for l in r["lineas"]), r["lineas"])

    def test_captura_caida_bandera_honesta(self):
        self._ficha({"estado": "error", "motivos": ["el servidor respondió 502"]})
        m = self._medio()
        r = self.p.aplicar(m, self.cont)
        self.assertTrue(r["lineas"][0].startswith("salud de la captura: error (el servidor respondió 502)"))
        self.assertTrue(r["lineas"][0].endswith("EVITAR todo el video"))
        self.assertTrue(all(s.get("evitar") == APP.ERROR for s in m["analisis"]["segmentos"]))
        self.assertTrue(all(s["punt"] < 0.05 for s in m["analisis"]["segmentos"]))
        self._ficha({"estado": "vacia", "motivos": ["pantalla en blanco o de un solo color"]})
        m = self._medio()
        self.p.aplicar(m, self.cont)
        self.assertTrue(all(s.get("evitar") == APP.VACIA for s in m["analisis"]["segmentos"]))

    def test_acciones_grabadas_en_el_mapa(self):
        self._ficha({"estado": "ok", "motivos": []})
        with open(os.path.join(self.proy, "programa", "recorridos", "recorrido_1.eventos.json"), "w",
                  encoding="utf-8") as fh:
            json.dump([{"t": 0.933, "tipo": "click", "caja": [776, 27, 48, 48], "texto": "Rectangle"},
                       {"t": 1.433, "tipo": "trazo", "caja": [332, 440, 506, 320], "texto": "rectángulo"},
                       {"t": 2.0, "tipo": "aparece", "caja": [0, 100, 300, 400], "texto": "[App] borra todo"}], fh)
        r = self.p.aplicar(self._medio(), self.cont)
        linea = next(l for l in r["lineas"] if l.startswith("acciones grabadas"))
        self.assertIn("0.9 click «Rectangle» (0.42,0.04)", linea)
        self.assertIn("1.4 trazo «rectángulo» (0.30,0.50)", linea)
        self.assertNotIn("[App]", linea)                                  # texto de la página: limpio

    def test_es_el_perfil_registrado(self):
        self.assertIsInstance(perfil_de("app"), APP.PerfilApp)
        self.assertTrue({"vision", "ocr", "cursor"} <= set(perfil_de("app").etapas))


if __name__ == "__main__":
    unittest.main()
