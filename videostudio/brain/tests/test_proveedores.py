# -*- coding: utf-8 -*-
"""Proveedores del cerebro con CLI y HTTP SIMULADOS (0 tokens): elección por tarea/proyecto/global, comandos de
Codex (crear, reanudar, sandbox), lectura del JSONL con uso ACUMULADO, sesión perdida, API de OpenAI con
herramientas acotadas a la carpeta y validación del JSON."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

from videostudio.brain import proveedores as pv
from videostudio.brain.proveedores import codex as cx
from videostudio.brain.proveedores import openai_api as oa


def _jsonl(texto, uso, tid="th-1"):
    ev = [{"type": "thread.started", "thread_id": tid}, {"type": "turn.started"},
          {"type": "item.completed", "item": {"id": "i0", "type": "agent_message", "text": texto}},
          {"type": "turn.completed", "usage": uso}]
    return "\n".join(json.dumps(e) for e in ev)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="deveyes_prov_")
        self.env = mock.patch.dict(os.environ, {"DEVEYES_CEREBRO_CONFIG": os.path.join(self.tmp, "cerebro.json"),
                                                "DEVEYES_LOG_DIR": os.path.join(self.tmp, "logs")})
        self.env.start()
        for k in [k for k in os.environ if k.startswith("DEVEYES_CEREBRO_") and k != "DEVEYES_CEREBRO_CONFIG"] + ["DEVEYES_CEREBRO"]:
            os.environ.pop(k, None)

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestEleccion(Base):
    def test_orden_tarea_proyecto_global(self):
        self.assertEqual(pv.proveedor_de("chat"), "claude")
        pv.guardar_global({"proveedor": "codex", "tareas": {"plan": "openai"}})
        self.assertEqual(pv.proveedor_de("chat"), "codex")
        self.assertEqual(pv.proveedor_de("plan"), "openai")
        carpeta = os.path.join(self.tmp, "proy")
        os.makedirs(carpeta)
        pv.guardar_proyecto(carpeta, {"proveedor": "claude", "tareas": {"chat": "openai"}})
        self.assertEqual(pv.proveedor_de("chat", carpeta), "openai")       # tarea del proyecto
        self.assertEqual(pv.proveedor_de("plan", carpeta), "claude")       # proyecto antes que global
        with self.assertRaises(ValueError):
            pv.guardar_global({"proveedor": "gemini"})
        with self.assertRaises(ValueError):
            pv.guardar_global({"tareas": {"volar": "codex"}})

    def test_modelo_para(self):
        self.assertEqual(pv.modelo_para("claude", "sonnet"), "sonnet")
        self.assertIsNone(pv.modelo_para("codex", "sonnet"))              # nombres de Claude no valen en otros
        self.assertEqual(pv.modelo_para("openai", "gpt-5-mini"), "gpt-5-mini")
        pv.guardar_global({"modelos": {"openai": "gpt-x"}})
        self.assertEqual(pv.modelo_para("openai", "opus"), "gpt-x")


class TestCodex(Base):
    def test_comandos(self):
        a = cx.comando("codex", session_id=None, nueva=True, cwd="C:/p/ia", modelo=None, esfuerzo="low", escribir=False)
        self.assertEqual(a[:2], ["codex", "exec"])
        self.assertIn("--json", a)
        self.assertEqual(a[a.index("-s") + 1], "read-only")
        self.assertEqual(a[a.index("-C") + 1], "C:/p/ia")
        self.assertIn("--ignore-user-config", a)
        self.assertNotIn("-m", a)                                            # sin -m: defecto de la cuenta
        self.assertEqual(a[-1], "-")                                         # prompt por stdin
        b = cx.comando("codex", session_id="th-9", nueva=False, cwd="C:/p/ia", modelo="gpt-x", esfuerzo=None,
                       escribir=True)
        self.assertEqual(b[:3], ["codex", "exec", "resume"])
        self.assertIn('sandbox_mode="workspace-write"', b)
        self.assertEqual(b[-2:], ["th-9", "-"])
        if os.name == "nt":
            self.assertIn('windows.sandbox="unelevated"', b)

    def test_turno_uso_acumulado_y_sesion_perdida(self):
        from videostudio.brain.sesion_claude import SesionPerdida
        cwd = os.path.join(self.tmp, "ia")
        salidas = [_jsonl('{"respuesta":"hola","accion":"preguntar"}', {"input_tokens": 23000, "cached_input_tokens": 11000,
                                                                         "output_tokens": 250}),
                   _jsonl('{"respuesta":"otra","accion":"nada"}', {"input_tokens": 47000, "cached_input_tokens": 34000,
                                                                   "output_tokens": 570})]
        llamadas = []

        def run(cmd, **kw):
            llamadas.append((cmd, kw["input"]))
            return subprocess.CompletedProcess(cmd, 0, salidas.pop(0), "")
        p = cx.ProveedorCodex()
        r1 = p.turno("Usuario: hola", session_id=None, nueva=True, cwd=cwd, sistema="SIS", herramientas=[],
                     _cli="codex", _run=run)
        self.assertEqual(r1["session_id"], "th-1")
        self.assertIn("<instrucciones_de_sistema>", llamadas[0][1])           # sistema al inicio de la sesión
        self.assertEqual(r1["uso"]["entrada"], 12000)
        r2 = p.turno("Usuario: y?", session_id="th-1", nueva=False, cwd=cwd, herramientas=["Read", "Write"],
                     _cli="codex", _run=run)
        self.assertEqual(r2["uso"]["cache_lectura"], 23000)                   # 34000 - 11000 (diferencia)
        self.assertEqual(r2["contexto"], 24000)
        self.assertNotIn("<instrucciones_de_sistema>", llamadas[1][1])
        perdida = lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, "", "Error: no rollout found for id th-x")  # noqa: E731
        with self.assertRaises(SesionPerdida):
            p.turno("x", session_id="th-x", nueva=False, cwd=cwd, _cli="codex", _run=perdida)
        with self.assertRaises(SesionPerdida):                               # Codex no bifurca: se recrea
            p.turno("x", session_id="th-1", nueva=False, bifurcar=True, cwd=cwd, _cli="codex", _run=run)

    def test_ejecutar_valida_json_y_reintenta(self):
        salidas = [_jsonl("no es json", {"input_tokens": 100, "output_tokens": 5}),
                   _jsonl('{"desc": "un perro"}', {"input_tokens": 100, "output_tokens": 5})]
        run = lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, salidas.pop(0), "")  # noqa: E731
        r = cx.ProveedorCodex().ejecutar("describe", schema={"type": "object", "required": ["desc"]}, _cli="codex",
                                         _run=run)
        self.assertEqual(r["json"], {"desc": "un perro"})
        self.assertEqual(r["intentos"], 2)

    def test_errores_en_espanol(self):
        from videostudio.brain.cli_claude import ClaudeLimiteUso
        malo = lambda cmd, **kw: subprocess.CompletedProcess(  # noqa: E731
            cmd, 1, json.dumps({"type": "error", "message": "You've hit your usage limit (429)"}), "")
        with self.assertRaises(ClaudeLimiteUso) as cm:
            cx.ProveedorCodex().turno("x", session_id=None, nueva=True, cwd=self.tmp, _cli="codex", _run=malo)
        self.assertIn("ChatGPT", str(cm.exception))


class TestOpenAI(Base):
    def test_turno_con_herramientas_acotadas(self):
        cwd = os.path.join(self.tmp, "ia")
        os.makedirs(cwd)
        with open(os.path.join(cwd, "plan.json"), "w", encoding="utf-8") as fh:
            fh.write('{"texto":"SALTA"}\n')
        cuerpos = []
        resp = [
            {"id": "r1", "output": [{"type": "function_call", "call_id": "c1", "name": "edit_file",
                                     "arguments": json.dumps({"path": "plan.json", "old": "SALTA", "new": "¡SALTA!"})},
                                    {"type": "function_call", "call_id": "c2", "name": "write_file",
                                     "arguments": json.dumps({"path": "../fuera.txt", "content": "x"})}],
             "usage": {"input_tokens": 900, "output_tokens": 40, "input_tokens_details": {"cached_tokens": 0}}},
            {"id": "r2", "output_text": '{"respuesta":"Listo","accion":"ajustar"}',
             "usage": {"input_tokens": 1000, "output_tokens": 20, "input_tokens_details": {"cached_tokens": 800}}}]

        def http(c):
            cuerpos.append(json.loads(json.dumps(c)))
            return resp.pop(0)
        r = oa.ProveedorOpenAI().turno("Usuario: signos a SALTA", session_id="r0", nueva=False, cwd=cwd,
                                       sistema="SIS", herramientas=["Read", "Write", "Edit", "Grep"], _http=http)
        self.assertEqual(r["session_id"], "r2")
        self.assertEqual(cuerpos[0]["previous_response_id"], "r0")
        self.assertIn("SIS", cuerpos[0]["instructions"])                      # instructions en cada llamada
        self.assertEqual(cuerpos[1]["previous_response_id"], "r1")
        salidas = {o["call_id"]: o["output"] for o in cuerpos[1]["input"]}
        self.assertEqual(salidas["c1"], "ok")
        self.assertIn("fuera de la carpeta", salidas["c2"])                    # escritura fuera: rechazada
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "fuera.txt")))
        with open(os.path.join(cwd, "plan.json"), encoding="utf-8") as fh:
            self.assertIn("¡SALTA!", fh.read())
        self.assertEqual(r["uso"]["cache_lectura"], 800)

    def test_sin_clave(self):
        from videostudio.brain.cli_claude import ClaudeNoInstalado
        with mock.patch.object(oa, "leer_clave", return_value=None):
            with self.assertRaises(ClaudeNoInstalado):
                oa.ProveedorOpenAI().ejecutar("hola", esperar_json=False)
            self.assertFalse(oa.ProveedorOpenAI().estado()["sesion"])


class TestDeteccion(Base):
    def test_detectar_y_probar_no_lanzan(self):
        with mock.patch.object(pv, "obtener", side_effect=RuntimeError("roto")):
            d = pv.detectar()
            self.assertEqual([x["id"] for x in d], list(pv.PROVEEDORES))
            self.assertFalse(d[0]["instalado"])
            self.assertFalse(pv.probar("codex")["ok"])


if __name__ == "__main__":
    unittest.main()
