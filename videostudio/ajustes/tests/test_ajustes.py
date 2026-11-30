# -*- coding: utf-8 -*-
"""Pruebas de Ajustes y del chat sin instalar nada ni gastar tokens (subprocess y Claude simulados, ~2 s).

    python -m unittest videostudio.ajustes.tests.test_ajustes
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="deveyes_aj_")
        self.env = mock.patch.dict(os.environ, {"DEVEYES_CONFIG": os.path.join(self.tmp, "cfg", "config.json"),
                                                "DEVEYES_LOG_DIR": os.path.join(self.tmp, "logs")})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestConfig(Base):
    def test_defectos_guardar_y_entorno(self):
        from videostudio.ajustes import config
        self.assertEqual(config.cargar()["modelo"], "sonnet")
        entorno = {"DEVEYES_MODELO": "opus"}
        config.aplicar_entorno(None, entorno)          # nada guardado: respeta la variable del usuario
        self.assertEqual(entorno["DEVEYES_MODELO"], "opus")
        with mock.patch.dict(os.environ, {}, clear=False):
            cfg = config.guardar({"modelo": "haiku", "esfuerzo_plan": "low", "puerto": "8770"})
            self.assertEqual(os.environ["DEVEYES_MODELO"], "haiku")
            self.assertEqual(os.environ["DEVEYES_ESFUERZO_PLAN"], "low")
        self.assertEqual(cfg["puerto"], 8770)
        with open(config.ruta(), encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["modelo"], "haiku")

    def test_validacion(self):
        from videostudio.ajustes import config
        for malo in ({"modelo": "gpt"}, {"puerto": 80}, {"claude_cli": "C:\\no\\existe.exe"},
                     {"carpeta_proyectos": "relativa"}, {"desconocido": 1}):
            with self.assertRaises(ValueError):
                config.validar(malo)

    def test_cli_claude_lee_ruta_de_ajustes(self):
        from videostudio.ajustes import config
        from videostudio.brain import cli_claude as cc
        falso = os.path.join(self.tmp, "claude.exe")
        open(falso, "wb").close()
        with mock.patch.dict(os.environ, {"DEVEYES_CLAUDE_CLI": ""}):
            config.guardar({"claude_cli": falso})
            os.environ["DEVEYES_CLAUDE_CLI"] = ""
            self.assertEqual(cc.localizar_claude(), falso)


class TestDependencias(Base):
    def test_leer_requisitos(self):
        from videostudio.ajustes import dependencias as dp
        base = {r["nombre"].lower(): r for r in dp.leer_requisitos("base")}
        self.assertIn("fastapi", base)
        self.assertFalse(base["jsonschema"]["opcional"])
        self.assertTrue(base["librosa"]["opcional"])
        self.assertIn("demucs", [r["nombre"] for r in dp.leer_requisitos("voz")])
        self.assertFalse(dp.estado_pip("voz")["critico"])

    def test_ffmpeg_falta_y_viejo(self):
        from videostudio.ajustes import dependencias as dp
        with mock.patch.object(dp, "buscar_ffmpeg", lambda n: None):
            e = dp.estado_ffmpeg()
        self.assertEqual([x["semaforo"] for x in e], ["falta", "falta"])
        self.assertEqual(e[0]["accion"], "ffmpeg")
        with mock.patch.object(dp, "buscar_ffmpeg", lambda n: "C:\\ff\\" + n + ".exe"), \
                mock.patch.object(dp.sistema, "correr", lambda cmd, timeout=20: (0, "ffmpeg version 6.1 Copyright")):
            e = dp.estado_ffmpeg()
        self.assertEqual(e[0]["semaforo"], "aviso")
        self.assertEqual(e[0]["version"], "6.1")

    def test_pip_faltante(self):
        from videostudio.ajustes import dependencias as dp
        with mock.patch.object(dp, "_version_pip", lambda n: None if n == "fastapi" else "1.0"):
            e = dp.estado_pip("base")
        self.assertEqual(e["semaforo"], "falta")
        self.assertIn("fastapi", e["detalle"])
        self.assertEqual(e["accion"], "pip_base")


class TestClaudeCli(Base):
    def test_estado_sin_claude(self):
        from videostudio.ajustes import claude_cli as cl
        with mock.patch.object(cl, "candidatos", lambda: []), mock.patch.object(cl, "ruta_activa", lambda: None):
            e = cl.estado()
        self.assertEqual(e["semaforo"], "falta")
        self.assertIn("code.claude.com", e["doc"]["instalar"])

    def test_estado_con_version(self):
        from videostudio.ajustes import claude_cli as cl
        with mock.patch.object(cl, "candidatos", lambda: [{"ruta": "C:\\c.exe", "fuente": "PATH"}]), \
                mock.patch.object(cl, "ruta_activa", lambda: "C:\\c.exe"), \
                mock.patch.object(cl.sistema, "correr", lambda cmd, timeout=30: (0, "2.1.285 (Claude Code)")), \
                mock.patch.object(cl, "sesion", lambda: {"credenciales": True, "token_entorno": False, "api_key": False}):
            e = cl.estado()
        self.assertEqual((e["semaforo"], e["version"]), ("ok", "2.1.285"))

    def test_probar_ok_y_sin_sesion(self):
        from videostudio.ajustes import claude_cli as cl
        from videostudio.brain import cli_claude as cc
        ok = {"json": {"ok": True}, "modelo": "claude-sonnet-x", "uso": {"entrada": 500, "salida": 5}, "duracion_s": 2.1, "texto": '{"ok":true}'}
        with mock.patch.object(cc, "ejecutar_claude", lambda *a, **k: ok):
            r = cl.probar("C:\\c.exe")
        self.assertTrue(r["ok"]); self.assertEqual(r["uso"]["entrada"], 500)

        def falla(*a, **k):
            raise cc.ClaudeSinSesion("no tiene una sesión iniciada")
        with mock.patch.object(cc, "ejecutar_claude", falla):
            r = cl.probar("C:\\c.exe")
        self.assertFalse(r["ok"]); self.assertEqual(r["tipo"], "ClaudeSinSesion")

    def test_terminal_login_usa_consola_nueva(self):
        from videostudio.ajustes import claude_cli as cl
        llamadas = []
        with mock.patch.object(cl, "ruta_activa", lambda: "C:\\c.exe"), \
                mock.patch.object(cl.subprocess, "Popen", lambda cmd, **k: llamadas.append((cmd, k))):
            cl.abrir_terminal("setup-token")
        self.assertIn("setup-token", llamadas[0][0])
        self.assertTrue(llamadas[0][1]["creationflags"])


class TestInstalador(Base):
    def test_catalogo_oficial(self):
        from videostudio.ajustes import tareas
        a = tareas.acciones()
        self.assertIn("irm https://claude.ai/install.ps1 | iex", a["claude_nativo"]["argv"])
        self.assertEqual(a["claude_winget"]["argv"][:4], ["winget", "install", "--id", "Anthropic.ClaudeCode"])
        self.assertIn("@anthropic-ai/claude-code", a["claude_npm"]["argv"])
        with self.assertRaises(KeyError):
            tareas.iniciar("rm -rf")

    def test_salida_en_vivo_con_proceso_simulado(self):
        from videostudio.ajustes import tareas
        t = tareas.Trabajo("prueba", "Prueba", [sys.executable, "-c",
                                                "import sys,time\nfor i in range(3): print('linea', i, flush=True)\n"
                                                "sys.stdout.write('50%\\r100%\\n')"], "python -c …")
        with mock.patch.object(tareas.sistema, "refrescar_path", lambda: []):
            t.correr()
        v = t.vista()
        self.assertEqual(v["estado"], "ok")
        self.assertIn("linea 2", v["lineas"])
        self.assertIn("100%", v["lineas"])
        self.assertNotIn("50%", v["lineas"])
        self.assertEqual(t.vista(desde=v["total"])["lineas"], [])

    def test_no_ejecuta_sin_confirmar_ni_dos_a_la_vez(self):
        from fastapi.testclient import TestClient
        from videostudio.ajustes import api, tareas
        from fastapi import FastAPI
        app = FastAPI(); app.include_router(api.router)
        c = TestClient(app)
        self.assertEqual(c.post("/api/ajustes/instalar", json={"accion": "ffmpeg"}).status_code, 400)
        falso = mock.MagicMock(); falso.estado = "corriendo"
        with mock.patch.dict(tareas._trabajos, {"x": falso}):
            self.assertEqual(c.post("/api/ajustes/instalar", json={"accion": "ffmpeg", "confirmado": True}).status_code, 409)
        self.assertEqual(c.put("/api/ajustes", json={"modelo": "gpt"}).status_code, 400)
        self.assertEqual(c.get("/api/ajustes").json()["config"]["modelo"], "sonnet")


class TestSecretoYUso(Base):
    @unittest.skipUnless(sys.platform == "win32", "DPAPI solo en Windows")
    def test_token_cifrado(self):
        from videostudio.ajustes import sistema
        with mock.patch.dict(os.environ, {}, clear=False):
            ruta = sistema.guardar_token("tok_" + "x" * 40)
            with open(ruta, "rb") as fh:
                self.assertNotIn(b"xxxxxxxx", fh.read())
            self.assertEqual(sistema.leer_token(), "tok_" + "x" * 40)
            self.assertTrue(sistema.borrar_token())
            self.assertIsNone(sistema.leer_token())
        with self.assertRaises(ValueError):
            sistema.guardar_token("corto")

    def test_resumen_por_dia_y_proyecto(self):
        from videostudio.ajustes import uso
        log = [{"ts": "2026-09-29T10:00:00", "etiqueta": "generar_plan", "uso": {"entrada": 10, "salida": 5}},
               {"ts": "2026-09-29T11:00:00", "etiqueta": "chat|P1", "uso": {"entrada": 3, "salida": 2}},
               {"ts": "2026-09-30T09:00:00", "etiqueta": "x", "ok": False}]
        hist = [{"ts": "2026-09-29T10:01:00", "cerebro": {"uso": {"entrada": 10, "salida": 5}}}]
        r = uso.resumen(log, [("P1", "Proyecto 1", hist)])
        self.assertEqual(r["por_dia"][0], {"dia": "2026-09-29", "llamadas": 2, "entrada": 13, "salida": 7,
                                           "cache_lectura": 0, "cache_escritura": 0})
        self.assertEqual(r["por_proyecto"][0]["llamadas"], 2)
        self.assertEqual(r["por_proyecto"][0]["nombre"], "Proyecto 1")


class TestChat(Base):
    def _proy(self):
        from videostudio.pipeline.proyecto import Proyecto
        return Proyecto.crear("Chat prueba", carpeta=os.path.join(self.tmp, "p"))

    def test_brief_normalizado(self):
        from videostudio.chat import normalizar_brief
        b = normalizar_brief({"tipo_video": "epico", "duracion_s": "999", "formato": "4:3", "mensajes_clave": "A\nB",
                              "inventado": 1, "color_principal": "#ffd23f"})
        self.assertEqual(b, {"tipo_video": "epico", "duracion_s": 300, "mensajes_clave": ["A", "B"], "color_principal": "#FFD23F"})

    def test_turno_sin_video_no_genera(self):
        from videostudio.chat import Chat
        p = self._proy()
        vistos = {}

        def llamar(prompt, **k):   # sesión persistente simulada (brain.sesion_claude.turno_sesion)
            vistos.update(k, prompt=prompt)
            return {"texto": json.dumps({"respuesta": "¡Va!", "accion": "generar", "brief": {"tipo_video": "epico"},
                                         "opciones": ["a", "b"]}), "session_id": k["session_id"],
                    "modelo": "sonnet", "uso": {"entrada": 1}, "contexto": 10}
        with mock.patch.dict(os.environ, {"DEVEYES_MODELO": "sonnet"}):
            os.environ.pop("DEVEYES_MODELO_CHAT", None)
            r = Chat(p, llamar).turno("ármalo")
        self.assertEqual(r["accion"], "preguntar")         # falta material: no dispara el pipeline
        self.assertIn("video", r["mensaje"]["texto"])
        self.assertEqual(vistos["modelo"], "sonnet")
        self.assertEqual(vistos["esfuerzo"], "low")
        self.assertEqual(vistos["etiqueta"], f"chat|{p.id}")
        self.assertTrue(vistos["nueva"])
        self.assertEqual(vistos["herramientas"], [])        # la entrevista no carga herramientas
        self.assertIn("tipo_video", vistos["sistema"])     # el checklist del brief va en el prompt de sistema
        self.assertIn("Usuario: ármalo", vistos["prompt"])
        d = Chat(p).cargar()
        self.assertEqual([m["rol"] for m in d["mensajes"]], ["usuario", "ia"])
        self.assertEqual(d["brief"]["tipo_video"], "epico")

    def test_sincronizar_una_vez(self):
        from videostudio.chat import Chat
        p = self._proy()
        c = Chat(p)
        c.marcar_pendiente("generar", "2026-09-30T10:00:00")
        self.assertIsNone(c.sincronizar({"inicio": "2026-09-30T10:00:01", "fin": None}, True))
        m = c.sincronizar({"inicio": "2026-09-30T10:00:01", "fin": "x", "ok": True}, False)
        self.assertEqual(m["evento"], "listo")
        self.assertIsNone(c.sincronizar({"inicio": "2026-09-30T10:00:01", "fin": "x", "ok": True}, False))


if __name__ == "__main__":
    unittest.main()
