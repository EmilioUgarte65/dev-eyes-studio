# -*- coding: utf-8 -*-
"""Pruebas aisladas de videostudio/legado.py (sin tocar %APPDATA% real)."""
from __future__ import annotations

import json
import os
import tempfile
import unittest

from videostudio import legado
from videostudio.engine import plan as motor_plan
from videostudio.plugins import biblioteca


TABLA = {"app": "AppVieja", "env": "VIEJA_", "carpeta_programa": "App Vieja", "prefijo_plugin": "vj.", "prefijo_glsl": "vj_",
         "formatos": [["app-vieja/", "deveyes/"], ["vieja-", "deveyes-"], ["vjfx/", "defx/"], ["vj-", "de-"]],
         "semillas": {"vj_promos": "promos_epicas"}}


class TestSinTabla(unittest.TestCase):
    def test_sin_tabla_no_cambia_nada(self):
        antes = legado.TABLA
        legado.usar_tabla({})
        try:
            self.assertEqual(legado.formato("deveyes/plan@1"), "deveyes/plan@1")
            self.assertEqual(legado.id_plugin("de.flash"), "de.flash")
            self.assertEqual(legado.ids_plugin("de.flash"), ["de.flash"])
            self.assertEqual(legado.glsl("vec4 de_src;"), "vec4 de_src;")
            self.assertEqual(legado.entorno({"VIEJA_X": "1"}), [])
            self.assertEqual(legado.ruta_asset("C:/no/existe.png"), "C:/no/existe.png")
            with tempfile.TemporaryDirectory() as tmp:
                self.assertIsNone(legado.migrar_carpeta(tmp))
        finally:
            legado.usar_tabla(antes)


class TestLegado(unittest.TestCase):
    def setUp(self):
        antes = legado.TABLA
        self.addCleanup(legado.usar_tabla, antes)
        legado.usar_tabla(TABLA)

    def test_formatos_y_documentos_anidados(self):
        viejo_plan = legado.PREFIJOS_FORMATO[0][0] + "plan@1"
        vieja_esc = legado.PREFIJOS_FORMATO[0][0] + "escena@1"
        vieja_capa = legado.PREFIJOS_FORMATO[1][0] + "capa/1"
        viejo_fx = legado.PREFIJOS_FORMATO[2][0] + "2"

        self.assertEqual(legado.formato(viejo_plan), "deveyes/plan@1")
        self.assertEqual(legado.formato(vieja_capa), "deveyes-capa/1")
        self.assertEqual(legado.formato(viejo_fx), "defx/2")
        self.assertTrue(legado.es_formato(viejo_plan, "deveyes/plan@1"))
        self.assertTrue(legado.es_formato("deveyes/plan@1", "deveyes/plan@1"))

        doc = {
            "formato": viejo_plan,
            "overlays": [{"escena": {"formato": vieja_esc, "duracion": 1.0, "actores": []}}],
            "ficha": {"v": legado.PREFIJOS_FORMATO[3][0] + "programa/1"},
        }
        legado.formatos_en(doc)
        self.assertEqual(doc["formato"], "deveyes/plan@1")
        self.assertEqual(doc["overlays"][0]["escena"]["formato"], "deveyes/escena@1")
        self.assertEqual(doc["ficha"]["v"], "de-programa/1")

    def test_plugins_semillas_y_glsl(self):
        pref_viejo = "vj."
        self.assertEqual(legado.id_plugin(pref_viejo + "flash"), "de.flash")
        self.assertEqual(legado.id_plugin(pref_viejo + "flash@1.0.0"), "de.flash@1.0.0")
        self.assertEqual(legado.id_plugin("taller:" + pref_viejo + "boom"), "taller:de.boom")
        self.assertEqual(legado.ids_plugin("de.flash"), ["de.flash", pref_viejo + "flash"])

        vieja_sem = next(iter(legado.SEMILLAS))
        self.assertEqual(legado.semilla(vieja_sem), "promos_epicas")

        pl = biblioteca.cargar(pref_viejo + "flash")
        self.assertEqual(pl.manifest["id"], "de.flash")

        shader = "vec4 c = texture(" + "vj_src, uv) * vj_t;"
        self.assertEqual(legado.glsl(shader), "vec4 c = texture(de_src, uv) * de_t;")

    def test_entorno_y_migracion_aislada(self):
        with tempfile.TemporaryDirectory() as tmp:
            ap = os.path.join(tmp, "roaming")
            lap = os.path.join(tmp, "local")
            os.makedirs(ap)
            os.makedirs(lap)

            viejo_ap = os.path.join(ap, legado.VIEJO_APP)
            viejo_lap = os.path.join(lap, legado.VIEJO_APP)
            os.makedirs(os.path.join(viejo_ap, "perfiles"))
            os.makedirs(os.path.join(viejo_lap, "cache"))

            cfg_vieja = {"ruta_voz": os.path.join(viejo_ap, "voces", "demo.wav")}
            with open(os.path.join(viejo_ap, "perfiles", "principal.json"), "w", encoding="utf-8") as fh:
                json.dump(cfg_vieja, fh)
            with open(os.path.join(viejo_lap, "cache", "item.bin"), "wb") as fh:
                fh.write(b"ok")

            env = {
                "APPDATA": ap,
                "LOCALAPPDATA": lap,
                legado.VIEJO_ENV + "PUERTO": "8999",
            }
            copiadas = legado.entorno(env)
            self.assertIn("DEVEYES_PUERTO", copiadas)
            self.assertEqual(env["DEVEYES_PUERTO"], "8999")

            res = legado.migrar_carpetas(env)
            self.assertEqual(res[ap], "copiada")
            self.assertEqual(res[lap], "movida")

            # APPDATA conserva respaldo intacto + aviso y actualiza rutas JSON en la nueva
            nuevo_ap = os.path.join(ap, legado.NUEVO_APP)
            self.assertTrue(os.path.isdir(viejo_ap))
            self.assertTrue(os.path.isfile(os.path.join(viejo_ap, f"MIGRADO_A_{legado.NUEVO_APP}.txt")))
            migrado = json.load(open(os.path.join(nuevo_ap, "perfiles", "principal.json"), encoding="utf-8"))
            self.assertIn(legado.NUEVO_APP, migrado["ruta_voz"])
            self.assertNotIn(legado.VIEJO_APP, migrado["ruta_voz"])

            # LOCALAPPDATA se mueve sin duplicar espacio
            self.assertFalse(os.path.exists(viejo_lap))
            self.assertTrue(os.path.isfile(os.path.join(lap, legado.NUEVO_APP, "cache", "item.bin")))

            # Segunda llamada es idempotente
            res2 = legado.migrar_carpetas(env)
            self.assertIsNone(res2[ap])
            self.assertIsNone(res2[lap])

    def test_plan_acepta_formato_actual_y_anterior(self):
        viejo_plan = legado.PREFIJOS_FORMATO[0][0] + "plan@1"
        pref_viejo = "vj."
        for fmt in ("deveyes/plan@1", viejo_plan):
            data = {
                "formato": fmt,
                "proyecto": {"ancho": 1080, "alto": 1920, "fps": 30},
                "fuentes": {},
                "efectos": [pref_viejo + "flash"],
                "timeline": [{"tomas": [{"negro": True, "dur": 1.0, "efectos": ["de.bloom"]}]}],
            }
            self.assertEqual(motor_plan.validar_schema(data), [])
            self.assertEqual(motor_plan.validar_efectos(data), [])


if __name__ == "__main__":
    unittest.main()
