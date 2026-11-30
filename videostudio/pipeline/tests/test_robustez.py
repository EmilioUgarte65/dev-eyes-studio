# -*- coding: utf-8 -*-
"""Fuzz de planes (BLINDAJE, 5-oct-2026): todo lo que la IA puede escribir (casos_robustez.py) pasa por la misma
cadena determinista que sigue a la IA (normalizar → preparar → gusto → reparar → validar → cargar en el motor) sin
excepciones internas: o queda válido, o devuelve errores en español. Nunca KeyError/TypeError/AttributeError.

Render: por defecto se renderizan 4 casos en vista previa. Con DEVEYES_FUZZ_RENDER=1 se renderizan TODOS los válidos
(y con DEVEYES_FUZZ_EXPORTAR=1 además se exportan a Premiere). Incluye el plan real que falló el 30-sep-2026
(proyectos/Video_nuevo_30_09_10_23_a_m/ia/plan_nuevo.json, en copia).
"""
import copy
import json
import os
import shutil
import tempfile
import unittest

from videostudio.pipeline.tests import casos_robustez as CR

INTERNOS = (KeyError, TypeError, AttributeError, IndexError, ZeroDivisionError, UnboundLocalError, NameError)
RENDER_BASICO = ("base", "sfx_archivo_y_sintetizados", "clips_libres_v2_a2", "formato_9_16")


def cadena(plan, analisis: dict, cuest: dict, carpeta: str):
    """Lo determinista que sigue a la respuesta de la IA (pasos._generar_despues_ia sin guardar versión).
    Devuelve (plan, errores, avisos)."""
    from videostudio.pipeline.gusto import aplicar_gusto
    from videostudio.pipeline.integracion import preparar_plan, reparar_plan, validar_todo
    from videostudio.pipeline.normalizar import normalizar_plan
    plan, _ = normalizar_plan(plan, analisis)
    plan, _ = preparar_plan(plan, analisis, cuest, carpeta_proyecto=carpeta)
    plan, _ = aplicar_gusto(plan, analisis, cuest)
    plan, _ = preparar_plan(plan, analisis, cuest, carpeta_proyecto=carpeta)
    plan, _ = reparar_plan(plan, analisis)
    errores, avisos = validar_todo(plan, analisis, cuest, carpeta)
    return plan, errores, avisos


class TestRobustez(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="deveyes_fuzz_")
        cls.carpeta = CR.crear_proyecto_sintetico(os.path.join(cls.tmp, "proy"))
        from videostudio.pipeline.proyecto import Proyecto
        cls.proy = Proyecto(cls.carpeta)
        with open(os.path.join(cls.carpeta, "analisis.json"), encoding="utf-8") as fh:
            cls.analisis = json.load(fh)
        cls.cuest = cls.proy.cuestionario_para_claude()
        cls.cache = os.path.join(cls.tmp, "cache")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _uno(self, nombre, plan, formato):
        from videostudio.engine.plan import PlanError, cargar_plan
        if not isinstance(plan, dict):
            from videostudio.pipeline.normalizar import normalizar_plan
            with self.assertRaises(ValueError, msg=nombre):
                normalizar_plan(plan, self.analisis)
            return None
        try:
            p, errores, _ = cadena(copy.deepcopy(plan), self.analisis, self.cuest, self.carpeta)
        except INTERNOS as e:   # pragma: no cover - es justo lo que el fuzz busca
            self.fail(f"{nombre}: error interno {type(e).__name__}: {e}")
        except ValueError:
            return None   # error en español (p. ej. timeline vacío): aceptable
        for e in errores:
            self.assertIsInstance(e, str, nombre)
        if errores:
            return None
        ruta = os.path.join(self.carpeta, f".fuzz_{nombre}.plan.json")
        with open(ruta, "w", encoding="utf-8") as fh:
            json.dump(p, fh, ensure_ascii=False)
        try:
            cargar_plan(ruta)
        except PlanError:
            return None
        except INTERNOS as e:   # pragma: no cover
            self.fail(f"{nombre}: el motor falló con {type(e).__name__}: {e}")
        return ruta

    def test_fuzz_todos_los_casos(self):
        todos = os.environ.get("DEVEYES_FUZZ_RENDER") == "1"
        validos, render = [], []
        for nombre, plan, formato in CR.casos(self.carpeta):
            with self.subTest(caso=nombre):
                ruta = self._uno(nombre, plan, formato)
                if ruta:
                    validos.append(nombre)
                    if todos or nombre in RENDER_BASICO:
                        render.append((nombre, ruta))
        self.assertGreaterEqual(len(validos), 20, f"muy pocos casos válidos: {validos}")
        from videostudio.engine.render import render as _render
        for nombre, ruta in render:
            with self.subTest(render=nombre):
                info = _render(ruta, os.path.join(self.tmp, "out", nombre + ".mp4"), cache_dir=self.cache,
                               preview=True, log=lambda *a: None)
                self.assertGreater(info["bytes"], 1000, nombre)
                if os.environ.get("DEVEYES_FUZZ_EXPORTAR") == "1":
                    from videostudio.exportar import exportar_proyecto
                    exportar_proyecto(ruta, os.path.join(self.tmp, "exp", nombre), "premiere", cache_dir=self.cache,
                                      validar=False, log=None)

    def test_plan_real_que_fallo(self):
        """El plan real del 30-sep-2026 (KeyError 'tipo' en gusto) pasa por la cadena sin errores internos."""
        real = CR.plan_real_regresion()
        if not real:
            self.skipTest("no está el proyecto Video_nuevo_30_09_10_23_a_m")
        copia = os.path.join(self.tmp, "real")
        shutil.copytree(real, copia, ignore=shutil.ignore_patterns("media", "salidas", "mosaicos", "plan.history"))
        with open(os.path.join(copia, "ia", "plan_nuevo.json"), encoding="utf-8") as fh:
            plan = json.load(fh)
        try:
            with open(os.path.join(copia, "analisis.json"), encoding="utf-8") as fh:
                analisis = json.load(fh)
        except OSError:
            analisis = {}
        try:
            _, errores, _ = cadena(plan, analisis, {}, copia)
        except INTERNOS as e:
            self.fail(f"plan real: error interno {type(e).__name__}: {e}")
        except ValueError:
            return
        for e in errores:
            self.assertIsInstance(e, str)

    def test_inicio_fuera_de_la_fuente(self):
        """«inicio» después del final de la fuente: error claro al cargar el plan (no un fallo tardío de ffmpeg)."""
        from videostudio.engine.plan import PlanError, cargar_plan
        p = CR._base()
        p["fuentes"] = {"A": os.path.join(self.carpeta, "_medios", "a.mp4"),
                        "B": os.path.join(self.carpeta, "_medios", "b.mp4"),
                        "M1": os.path.join(self.carpeta, "_medios", "m.wav")}
        p.pop("musica")
        p["timeline"][0]["tomas"][1]["inicio"] = 30
        ruta = os.path.join(self.carpeta, ".fuzz_inicio.plan.json")
        with open(ruta, "w", encoding="utf-8") as fh:
            json.dump(p, fh)
        with self.assertRaises(PlanError) as cm:
            cargar_plan(ruta)
        self.assertIn("pasa del final de la fuente", str(cm.exception))
        # se acaba la fuente a media toma: solo aviso, y la toma repite el último cuadro
        p["timeline"][0]["tomas"][1]["inicio"] = 7.0
        with open(ruta, "w", encoding="utf-8") as fh:
            json.dump(p, fh)
        plan, avisos = cargar_plan(ruta)
        self.assertTrue(any("repite el último cuadro" in a for a in avisos))
        self.assertTrue(plan.grupos[0].tomas[1].rellenar)


class TestErroresAmigables(unittest.TestCase):
    def test_mensajes_y_log(self):
        from videostudio.pipeline import errores as E
        tmp = tempfile.mkdtemp(prefix="deveyes_err_")
        try:
            os.environ["DEVEYES_LOG_DIR"] = tmp
            for exc in (KeyError("tipo"), TypeError("'NoneType' object"), FileNotFoundError(2, "x", "C:/no.mp4"),
                        RuntimeError("ffmpeg falló en la toma")):
                m = E.mensaje_amigable(exc)
                self.assertNotIn("NoneType", m)
                self.assertNotIn("'tipo'", m.replace("(", "").replace(")", "") if isinstance(exc, KeyError) else m)
            reg = E.registrar_error(KeyError("tipo"), proyecto="p", tarea="generar", paso="validar")
            with open(E.ruta_log_errores(), encoding="utf-8") as fh:
                lineas = [json.loads(x) for x in fh]
            self.assertEqual(lineas[-1]["id"], reg["id"])
            self.assertIn("Código", E.detalle_soporte({"error_id": reg["id"], "pasos": [], "log": []}))
        finally:
            os.environ.pop("DEVEYES_LOG_DIR", None)
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
