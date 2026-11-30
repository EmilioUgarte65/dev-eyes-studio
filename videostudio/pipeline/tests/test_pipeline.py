# -*- coding: utf-8 -*-
"""Pruebas del pipeline sin LLM ni render (≈2 s): recorte desde el crop, regla 9:16, "gusto" de la plantilla
épica (apertura/cierre con logo, marca de agua, tamaños, reparto de fuentes, efectos) y voz en el análisis.

    python -m unittest videostudio.pipeline.tests.test_pipeline
"""
import copy
import json
import os
import shutil
import subprocess
import tempfile
import unittest

from videostudio.pipeline.gusto import MARCA, aplicar_gusto, beats_salida, regla_formato
from videostudio.pipeline.integracion import (preparar_plan, recorte_desde_crop, tomas_planas, total_timeline,
                                              validar_todo)


def _ff(*a):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *a], check=True)


class TestPipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="deveyes_pipe_")
        cls.va, cls.vb = os.path.join(cls.tmp, "a.mp4"), os.path.join(cls.tmp, "b.mp4")
        for v in (cls.va, cls.vb):
            _ff("-f", "lavfi", "-i", "testsrc2=s=160x90:r=10:d=200", "-c:v", "libx264", "-preset", "ultrafast", v)   # 200 s: la validación exige que el inicio caiga dentro de la fuente
        cls.mus = os.path.join(cls.tmp, "m.wav")
        _ff("-f", "lavfi", "-i", "anullsrc=r=22050:cl=mono", "-t", "1", cls.mus)
        cls.logo = os.path.join(cls.tmp, "logo.png")
        from PIL import Image
        Image.new("RGBA", (400, 130), (255, 210, 63, 255)).save(cls.logo)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _analisis(self):
        def segs(p, n):
            return [{"id": f"{p}#{i:03d}", "t0": i * 6.0, "t1": i * 6.0 + 5.5, "punt": 0.9 - i * 0.01,
                     "mov": 0.5, "pico": i * 6.0 + 2.0} for i in range(n)]
        return {"medios": [
            {"id": "A", "tipo": "video", "ruta": self.va, "nombre": "a.mp4", "dur": 200.0,
             "analisis": {"segmentos": segs("A", 30), "muertos": [], "w": 320, "h": 180, "dur": 200.0,
                          "crop": {"w": 312, "h": 170, "x": 2, "y": 10}}},
            {"id": "B", "tipo": "video", "ruta": self.vb, "nombre": "b.mp4", "dur": 200.0,
             "analisis": {"segmentos": segs("B", 30), "muertos": [], "w": 320, "h": 180, "dur": 200.0,
                          "crop": None}},
            {"id": "M1", "tipo": "audio", "ruta": self.mus, "nombre": "m.wav", "dur": 180.0,
             "analisis": {"bpm": 120.0, "primer_beat": 0.05, "primer_downbeat": 0.05, "beats_por_compas": 4,
                          "dur": 180.0, "compas_s": 2.0, "secciones": [], "golpes": [], "silencios": []}}]}

    def _cuest(self):
        return {"tipo_video": "epico", "formato": "16:9", "nombre": "Obra Maestra", "texto_cierre": "PRÓXIMAMENTE",
                "color_principal": "#FFD23F", "logo": self.logo,
                "tomas_evitar": ["A 0:30-0:40 anuncio"]}

    def _plan_llm(self):
        """Un plan como el de la prueba de fuego 1: textos chicos, logo chico, casi todo del video A."""
        serie_a = [["A", 6.0 * i + 0.5] for i in range(1, 5)] + [["A", 6.0 * i + 0.5] for i in range(7, 11)]
        return {
            "formato": "deveyes/plan@1",
            "proyecto": {"ancho": 1920, "alto": 1080, "fps": 30, "duracion": 20},
            "musica": {"fuente": "M1", "tramos": [{"compas_desde": 0, "compas_hasta": 12, "en_compas": 0}]},
            "timeline": [
                {"id": "apertura", "tomas": [{"negro": True, "dur": 2}]},
                {"id": "build", "transicion": "fade", "tomas": [{"serie": serie_a, "beats": 2}]},
                {"id": "drop", "tomas": [{"serie": [["A", 6.0 * i + 1] for i in range(11, 15)], "beats": 2}]},
                {"id": "cierre", "transicion": "fade", "tomas": [{"fuente": "A", "inicio": 100, "dur": 6}]}],
            "overlays": [
                {"texto": "ACME PRESENTA", "tamano": 60, "t_in": 0.5, "t_out": 2, "pos": "centro"},
                {"texto": "SALTA", "estilo": "barra", "tamano": 64, "t_in": 3, "t_out": 5, "pos": "barra_inferior"},
                {"texto": "NUNCA JUGARÁS EL MISMO NIVEL DOS VECES", "estilo": "clave", "t_in": 10, "t_out": 12},
                {"texto": "PREPÁRATE", "estilo": "barra", "t_in": 17, "t_out": 21, "pos": "barra_inferior"},
                {"imagen": "logo", "ancho": 520, "t_in": 19, "t_out": 24, "pos": "centro"},
                {"texto": "PRÓXIMAMENTE", "estilo": "barra", "t_in": 20, "t_out": 24, "pos": "barra_inferior"}],
        }

    # ------------------------------------------------------------------
    def test_recorte_desde_crop(self):
        self.assertEqual(recorte_desde_crop({"w": 312, "h": 170, "x": 2, "y": 10}, 320, 180)[0], [2, 10, 6, 0])
        self.assertEqual(recorte_desde_crop({"w": 312, "h": 172, "x": 4, "y": 4}, 320, 180)[0], 4)
        plan, notas = preparar_plan(self._plan_llm(), self._analisis(), self._cuest())
        self.assertEqual(plan["fuentes"]["A"]["recorte"], [2, 10, 6, 0])
        self.assertIsInstance(plan["fuentes"]["B"], str)          # sin crop: ruta sola

    def test_regla_9x16(self):
        p = {"proyecto": {"ancho": 1080, "alto": 1920}, "timeline": []}
        self.assertTrue(regla_formato(p, None))
        self.assertEqual(p["efectos"][0]["efecto"], "reencuadre")
        self.assertFalse(regla_formato(p, None))                 # idempotente
        p2 = {"proyecto": {"ancho": 1920, "alto": 1080}, "timeline": []}
        self.assertFalse(regla_formato(p2, None))
        self.assertNotIn("efectos", p2)
        plan9 = self._plan_llm()
        plan9["proyecto"].update(ancho=1080, alto=1920)
        plan9, _ = preparar_plan(plan9, self._analisis(), self._cuest())
        self.assertEqual(plan9["efectos"][0]["efecto"], "reencuadre")

    def test_gusto_epico(self):
        an, cu = self._analisis(), self._cuest()
        plan, _ = preparar_plan(self._plan_llm(), an, cu)
        total = total_timeline(plan)
        g, cambios = aplicar_gusto(plan, an, cu)
        self.assertTrue(cambios)
        ids = {o.get("id") for o in g["overlays"]}
        for k in ("auto_apertura_logo", "auto_apertura_presenta", "auto_cierre_logo", "auto_cierre_resplandor",
                  "auto_cierre_titulo", "auto_cierre_texto"):
            self.assertIn(k, ids)
        logo = [o for o in g["overlays"] if o.get("id") == "auto_cierre_logo"][0]
        self.assertEqual(logo["ancho"], 1150)
        self.assertIn(logo["t_in"], [round(b, 3) for b in beats_salida(g)])
        # el logo chico, el TV PRESENTA y el PRÓXIMAMENTE del LLM se reemplazan; nada queda encima del logo
        self.assertFalse(any(o.get("ancho") == 520 for o in g["overlays"]))
        self.assertEqual(sum(1 for o in g["overlays"] if o.get("texto") == "PRÓXIMAMENTE"), 1)
        self.assertFalse(any("PRESENTA" in o.get("texto", "") and not o.get("id") for o in g["overlays"]))
        for o in g["overlays"]:
            if "texto" in o and not str(o.get("id", "")).startswith("auto_cierre"):
                t_out = total if o["t_out"] == "fin" else o["t_out"]
                self.assertLessEqual(t_out, logo["t_in"] + 1e-6, o)
        # marca de agua, flash y boom en el golpe
        ma = g["proyecto"]["marca_agua"]
        self.assertEqual((ma["imagen"], ma["pos"]), ("logo", "barra_superior"))
        self.assertTrue(any(f.get("t") == logo["t_in"] for f in g["flashes"]))
        self.assertTrue(any(s["tipo"] == "boom" and abs(s["t"] - logo["t_in"]) < 0.35 for s in g["sfx"]))
        # tamaños: palabra en la barra >= 130, mensaje clave largo cabe a lo ancho
        salta = [o for o in g["overlays"] if o.get("texto") == "SALTA"][0]
        self.assertGreaterEqual(salta["tamano"], 130)
        clave = [o for o in g["overlays"] if o.get("texto", "").startswith("NUNCA")][0]
        self.assertLess(clave["tamano"], 250)
        # reparto de fuentes: B tiene al menos 30 % de las tomas y no cae en el tramo a evitar de A
        tomas = [t for _, t, _ in tomas_planas(g) if not t.get("negro")]
        self.assertGreaterEqual(sum(1 for t in tomas if t["fuente"] == "B") / len(tomas), 0.34)
        # efectos con criterio: impacto en el primer golpe del drop
        drop = [x for x in g["timeline"] if x.get("id") == "drop"][0]
        self.assertEqual(drop["tomas"][0].get("efectos"), ["impacto"])
        # fondo del cierre desenfocado y duración intacta
        self.assertTrue(any(t.get("desenfoque") for t in g["timeline"][-1]["tomas"]))
        self.assertAlmostEqual(total_timeline(g), total, places=3)
        # valida con el motor (schema + efectos) y con el análisis
        errores, _ = validar_todo(g, an, cu, self.tmp)
        self.assertEqual(errores, [])
        # idempotente: una segunda pasada (p. ej. tras un ajuste) no cambia nada
        g2, c2 = aplicar_gusto(g, an, cu)
        self.assertEqual(c2, [])
        self.assertEqual(g2, g)
        self.assertIn(MARCA, g)

    def test_gusto_respeta_logo_grande_y_otros_tipos(self):
        an, cu = self._analisis(), self._cuest()
        plan, _ = preparar_plan(self._plan_llm(), an, cu)
        plan["overlays"][4]["ancho"] = 1100
        g, _ = aplicar_gusto(plan, an, cu)
        self.assertFalse(any(o.get("id") == "auto_cierre_logo" for o in g["overlays"]))
        cu2 = dict(cu, tipo_video="ejecutivo")
        g3, c3 = aplicar_gusto(copy.deepcopy(plan), an, cu2)
        self.assertEqual(c3, [])

    def test_voz_sobrevive_al_reanalisis(self):
        from videostudio.analysis import _conservar_voz
        from videostudio.analysis.compacto import compactar
        an = self._analisis()
        voz = {"pistas": [{}], "origen": "separada", "tramos": [[1.0, 3.2], [10.0, 14.5]], "voz_s": 6.7}
        an["medios"][0]["voz"] = voz
        an["medios"][0]["bytes"] = 123
        c = compactar(an)
        self.assertEqual(c["videos"][0]["voz"], [[1.0, 3.2], [10.0, 14.5]])
        self.assertIn("voz=", c["leyenda"])
        self.assertNotIn("voz", c["videos"][1])
        ruta = os.path.join(self.tmp, "analisis.json")
        with open(ruta, "w", encoding="utf-8") as fh:
            json.dump(an, fh)
        nuevos = copy.deepcopy(self._analisis()["medios"])
        nuevos[0]["bytes"] = 123
        _conservar_voz(ruta, nuevos)
        self.assertEqual(nuevos[0].get("voz"), voz)
        nuevos = copy.deepcopy(self._analisis()["medios"])
        nuevos[0]["bytes"] = 999                                   # otro archivo: no se conserva
        _conservar_voz(ruta, nuevos)
        self.assertNotIn("voz", nuevos[0])


if __name__ == "__main__":
    unittest.main()
