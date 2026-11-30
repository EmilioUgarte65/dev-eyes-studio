# -*- coding: utf-8 -*-
"""Conversación persistente (una sesión de Claude Code por proyecto) con el CLI SIMULADO (~1 s, sin tokens):
session id, resume, bifurcación, recreación, compactación, eventos acumulados, ajuste editando ia/plan.json,
generación del plan dentro de la sesión y los flags reales del comando."""
from __future__ import annotations

import copy
import json
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
from unittest import mock

RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
EJEMPLO = os.path.join(RAIZ, "ejemplos", "trailer_v2_1.plan.json")


class FalsoCLI:
    """Imita brain.sesion_claude.turno_sesion: guarda las llamadas y contesta con `respuestas` (o funciones)."""

    def __init__(self, *respuestas):
        self.respuestas = list(respuestas)
        self.llamadas = []
        self.sesiones = set()

    def __call__(self, prompt, **kw):
        from videostudio.brain.sesion_claude import SesionPerdida
        self.llamadas.append({"prompt": prompt, **kw})
        if not kw["nueva"] and kw["session_id"] not in self.sesiones:
            raise SesionPerdida("No conversation found with session ID: " + kw["session_id"])
        sid = kw["session_id"] + "-fork" if kw.get("bifurcar") else kw["session_id"]
        self.sesiones.add(sid)
        r = self.respuestas.pop(0) if self.respuestas else {"respuesta": "ok", "accion": "nada"}
        if callable(r):
            r = r(prompt, kw)
        texto = r if isinstance(r, str) else json.dumps(r, ensure_ascii=False)
        return {"texto": texto, "session_id": sid, "modelo": kw.get("modelo"), "contexto": 1000 * len(self.llamadas),
                "uso": {"entrada": 10, "salida": 5, "cache_lectura": 100, "cache_escritura": 0}, "duracion_s": 0.1,
                "costo_usd": 0.001}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="deveyes_ses_")
        # perfil, estilo y config del cerebro en carpetas temporales (nunca los del usuario)
        self.env = mock.patch.dict(os.environ, {"DEVEYES_LOG_DIR": os.path.join(self.tmp, "logs"),
                                                "DEVEYES_MODELO": "sonnet",
                                                "DEVEYES_PERFILES_DIR": os.path.join(self.tmp, "perfiles"),
                                                "DEVEYES_CEREBRO_CONFIG": os.path.join(self.tmp, "cerebro.json"),
                                                "DEVEYES_REGLAS_PLANTILLAS": os.path.join(self.tmp, "plantillas.json")})
        self.env.start()
        os.environ.pop("DEVEYES_MODELO_CHAT", None)
        from videostudio.pipeline.proyecto import Proyecto
        self.p = Proyecto.crear("Sesion prueba", carpeta=os.path.join(self.tmp, "p"))

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def chat(self, cli):
        from videostudio.chat import Chat
        return Chat(self.p, cli)

    def con_plan(self):
        with open(EJEMPLO, encoding="utf-8") as fh:
            plan = json.load(fh)
        self.p.guardar_version(plan, "generar", resumen="plan inicial")
        return plan


class TestSesion(Base):
    def test_crea_y_reanuda_la_misma_sesion(self):
        cli = FalsoCLI({"respuesta": "¿Para qué es?", "accion": "preguntar", "opciones": ["Redes", "Feria"],
                        "brief": {"tipo_video": "epico", "publico": "gamers de 15 a 25"}},
                       {"respuesta": "¿Cuánto dura?", "accion": "preguntar", "brief": {"duracion_s": "45"}})
        c = self.chat(cli)
        r1 = c.turno("quiero un tráiler de mi juego")
        r2 = c.turno("para redes")
        a, b = cli.llamadas
        self.assertTrue(a["nueva"])
        self.assertFalse(b["nueva"])
        self.assertEqual(a["session_id"], b["session_id"])          # UNA sola conversación
        self.assertIn("productor", a["sistema"])                     # prompt de sistema de brain/prompts/conversacion.md
        self.assertIn("Proyecto nuevo", a["prompt"])                 # semilla solo al crear
        self.assertNotIn("[App]", b["prompt"])
        self.assertEqual(b["prompt"], "Usuario: para redes")         # no se reenvía el historial
        self.assertEqual(a["cwd"], self.p.ruta("ia"))
        self.assertEqual(r1["mensaje"]["opciones"], ["Redes", "Feria"])
        self.assertEqual(r2["brief"], {"tipo_video": "epico", "publico": "gamers de 15 a 25", "duracion_s": 45})
        ses = c.cargar()["sesion"]
        self.assertEqual(ses["id"], a["session_id"])
        self.assertEqual(ses["turnos"], 2)
        self.assertEqual(ses["tokens"]["cache_lectura"], 200)

    def test_sesion_perdida_se_recrea_con_resumen(self):
        cli = FalsoCLI({"respuesta": "¿Quién lo verá?", "accion": "preguntar"}, {"respuesta": "Anotado", "accion": "nada"})
        c = self.chat(cli)
        c.turno("es para el lanzamiento")
        viejo = c.cargar()["sesion"]["id"]
        cli.sesiones.clear()                                         # el CLI ya no la tiene
        r = c.turno("lo verán jugadores jóvenes")
        self.assertEqual(r["mensaje"]["texto"], "Anotado")
        perdida, nueva = cli.llamadas[1], cli.llamadas[2]
        self.assertFalse(perdida["nueva"])
        self.assertTrue(nueva["nueva"])
        self.assertIn("se perdió", nueva["prompt"])
        self.assertIn("Usuario: es para el lanzamiento", nueva["prompt"])   # los últimos mensajes van en la semilla
        ses = c.cargar()["sesion"]
        self.assertNotEqual(ses["id"], viejo)
        self.assertEqual(ses["recreaciones"], 1)
        with open(os.path.join(os.environ["DEVEYES_LOG_DIR"], "claude_uso.jsonl"), encoding="utf-8") as fh:
            self.assertIn("sesión perdida", fh.read())

    def test_proyecto_copiado_bifurca(self):
        cli = FalsoCLI()
        c = self.chat(cli)
        c.turno("hola")
        c._modificar(lambda d: d["sesion"].update(huella="otra-carpeta"))
        c.turno("sigo aquí")
        self.assertTrue(cli.llamadas[1]["bifurcar"])
        self.assertTrue(c.cargar()["sesion"]["id"].endswith("-fork"))

    def test_compacta_si_el_contexto_crece(self):
        cli = FalsoCLI({"respuesta": "a", "accion": "nada"}, "El usuario quiere un tráiler épico de 45 s para gamers.",
                       {"respuesta": "b", "accion": "nada"})
        c = self.chat(cli)
        c.turno("hola")
        c._modificar(lambda d: d["sesion"].update(contexto=500000))
        c.turno("sigue")
        resumen, nueva = cli.llamadas[1], cli.llamadas[2]
        self.assertFalse(resumen["nueva"])
        self.assertIn("Resume", resumen["prompt"])
        self.assertTrue(nueva["nueva"])
        self.assertIn("tráiler épico de 45 s", nueva["prompt"])
        self.assertEqual(c.cargar()["sesion"]["compactaciones"], 1)

    def test_ocupada(self):
        from videostudio.brain.sesion_claude import SesionOcupada, candado
        c = self.chat(FalsoCLI())
        with candado(self.p.carpeta):
            with self.assertRaises(SesionOcupada):
                c.turno("hola")

    def test_reiniciar_archiva(self):
        c = self.chat(FalsoCLI())
        c.turno("hola")
        c.reiniciar()
        d = c.cargar()
        self.assertEqual(d["mensajes"], [])
        self.assertEqual(d["sesion"], {})
        self.assertEqual(len(os.listdir(self.p.ruta("chat.history"))), 1)


class TestEventos(Base):
    def test_eventos_se_acumulan_y_van_con_el_siguiente_mensaje(self):
        from videostudio.chat import registrar_evento
        plan = self.con_plan()
        cli = FalsoCLI({"respuesta": "Visto", "accion": "nada"}, {"respuesta": "ok", "accion": "nada"})
        c = self.chat(cli)
        i = next(k for k, o in enumerate(plan["overlays"]) if o.get("texto") == "SALTA")
        p1 = copy.deepcopy(plan)
        p1["overlays"][i]["texto"] = "¡SALTA"
        p2 = copy.deepcopy(p1)
        p2["overlays"][i]["texto"] = "¡SALTA!"
        c.evento_edicion(plan, p1, "propiedades de texto")
        c.evento_edicion(p1, p2, "propiedades de texto")              # letra por letra: un solo evento
        registrar_evento(self.p, "medio_actualizado", "A ahora es fondo; nota «solo de fondo»")
        self.assertEqual(len(cli.llamadas), 0)                        # no se llamó a Claude
        visibles = [m for m in c.cargar()["mensajes"] if m["rol"] == "evento"]
        self.assertEqual(len(visibles), 2)
        self.assertIn("«SALTA» por «¡SALTA!»", visibles[0]["texto"])
        c.turno("¿qué cambié?")
        pr = cli.llamadas[0]["prompt"]
        self.assertIn("[Eventos desde tu último mensaje]", pr)
        self.assertIn("«SALTA» por «¡SALTA!»", pr)
        self.assertIn("solo de fondo", pr)
        self.assertTrue(pr.rstrip().endswith("Usuario: ¿qué cambié?"))
        self.assertTrue(all(m["enviado"] for m in c.cargar()["mensajes"] if m["rol"] == "evento"))
        c.turno("otra cosa")
        self.assertNotIn("[Eventos", cli.llamadas[1]["prompt"])      # ya se mandaron

    def test_sincronizar_deja_evento_de_render(self):
        c = self.chat(FalsoCLI())
        c.marcar_pendiente("final", "2026-09-30T10:00:00")
        m = c.sincronizar({"inicio": "2026-09-30T10:00:01", "fin": "x", "ok": True}, False)
        self.assertEqual(m["evento"], "listo")
        ev = [x for x in c.cargar()["mensajes"] if x["rol"] == "evento"]
        self.assertEqual(ev[0]["clave"], "render:final")


class TestPlanEnSesion(Base):
    def test_formatear_plan_es_json_equivalente(self):
        from videostudio.brain.planificador import sin_comentarios
        from videostudio.chat import formatear_plan
        with open(EJEMPLO, encoding="utf-8") as fh:
            plan = json.load(fh)
        txt = formatear_plan(plan)
        self.assertEqual(json.loads(txt), sin_comentarios(plan))
        self.assertEqual(sum(1 for ln in txt.splitlines() if '"SALTA"' in ln), 1)   # una línea por texto

    def test_ajuste_editando_el_archivo(self):
        self.con_plan()

        def editar(prompt, kw):
            ruta = os.path.join(kw["cwd"], "plan.json")
            with open(ruta, encoding="utf-8") as fh:
                t = fh.read()
            with open(ruta, "w", encoding="utf-8") as fh:
                fh.write(t.replace('"SALTA"', '"¡SALTA!"'))
            return {"respuesta": "Listo, le puse signos a SALTA.", "accion": "ajustar"}
        cli = FalsoCLI(editar, {"respuesta": "Solo platico", "accion": "ajustar"})
        c = self.chat(cli)
        r = c.turno("ponle signos de admiración a SALTA")
        self.assertEqual(r["accion"], "ajustar")
        self.assertTrue(r["plan_cambiado"])
        self.assertIn("Edit", cli.llamadas[0]["herramientas"])
        self.assertIn("¡SALTA!", json.dumps(c.leer_plan_ia(), ensure_ascii=False))
        r2 = c.turno("gracias")                                          # dice "ajustar" pero no tocó el archivo
        self.assertEqual(r2["accion"], "nada")

    def test_ajustar_desde_chat_valida_y_guarda_version(self):
        from videostudio.pipeline import pasos
        plan = self.con_plan()
        c = self.chat(FalsoCLI())
        c.preparar_plan_ia()
        with open(c.plan_ia(), encoding="utf-8") as fh:
            t = fh.read()
        with open(c.plan_ia(), "w", encoding="utf-8") as fh:
            fh.write(t.replace('"SALTA"', '"¡SALTA!"'))
        rep = pasos.Reporte(None, "ajustar", ["ajuste", "validar"], log=lambda m: None)
        with mock.patch.object(pasos, "_validar_y_corregir", side_effect=lambda proy, pl, *a, **k: (pl, {"ok": 1})) as v:
            res = pasos.ajustar_desde_chat(self.p, "signos a SALTA", rep, resumen="Listo, signos.")
        self.assertTrue(v.call_args.kwargs["chat"])
        self.assertEqual(res["version"]["accion"], "ajuste")
        self.assertEqual(res["version"]["cerebro"], {"via": "chat"})   # los tokens ya están en el turno del chat
        self.assertTrue(any(op["path"].endswith("/texto") for op in res["patch"]))
        self.assertNotEqual(self.p.plan(), plan)

    def test_generar_plan_en_la_misma_sesion(self):
        with open(EJEMPLO, encoding="utf-8") as fh:
            ejemplo = json.load(fh)
        cli = FalsoCLI({"respuesta": "¿Lo armo?", "accion": "confirmar"})
        c = self.chat(cli)
        c.turno("es un tráiler épico de 80 s")

        def escribir(prompt, kw):
            plan = {k: v for k, v in ejemplo.items() if k not in ("fuentes", "_origen")}
            with open(os.path.join(kw["cwd"], "plan_nuevo.json"), "w", encoding="utf-8") as fh:
                json.dump(plan, fh)
            return {"respuesta": "Arranca tranquilo, sube al drop con tus mensajes y cierra con el logo.",
                    "accion": "nada"}
        cli.respuestas.append(escribir)
        analisis = {"v": "de-analisis-llm/1", "medios": [
            {"id": "A", "tipo": "video", "ruta": "C:/v/a.mp4", "dur": 900},
            {"id": "B", "tipo": "video", "ruta": "C:/v/b.mp4", "dur": 300},
            {"id": "musica", "tipo": "audio", "ruta": "C:/v/m.wav", "analisis": {"bpm": 120, "primer_downbeat": 0.5}}]}
        cuest = {"tipo_video": "epico", "duracion_s": 80, "nombre": "Obra", "logo": "C:/v/logo.png"}
        schema = os.path.join(RAIZ, "videostudio", "schema", "plan.schema.json")
        plan = c.generar_plan(cuest, analisis, schema)
        gen = cli.llamadas[1]
        self.assertFalse(gen["nueva"])                                   # MISMA sesión que la entrevista
        self.assertEqual(gen["session_id"], cli.llamadas[0]["session_id"])
        self.assertIn("Write", gen["herramientas"])
        self.assertIn("plan_nuevo.json", gen["prompt"])
        self.assertIn("# Cuestionario", gen["prompt"])
        self.assertEqual(plan["fuentes"]["A"], "C:/v/a.mp4")
        self.assertEqual(plan["musica"]["bpm"], 120)
        self.assertEqual(plan["_cerebro"]["via"], "sesion")
        self.assertIn("drop", c.cargar()["resumen_tarea"])


class TestComando(unittest.TestCase):
    def test_flags(self):
        from videostudio.brain.sesion_claude import comando
        a = comando("claude", session_id="u1", nueva=True, sistema="S", modelo="sonnet", esfuerzo="low",
                    herramientas=[])
        self.assertIn("--session-id", a)
        self.assertNotIn("--resume", a)
        self.assertEqual(a[a.index("--tools") + 1], "")
        self.assertNotIn("--allowedTools", a)
        for f in ("--restricted", "--safe-mode", "--strict-mcp-config", "--permission-prompts"):
            self.assertIn(f, a)
        self.assertNotIn("--no-session-persistence", a)
        b = comando("claude", session_id="u1", nueva=False, sistema="S", modelo="haiku", esfuerzo=None,
                    herramientas=["Read", "Edit"], bifurcar=True)
        self.assertEqual(b[b.index("--resume") + 1], "u1")
        self.assertIn("--fork-session", b)
        self.assertEqual(b[b.index("--allowedTools") + 1], "Read,Edit")
        c = comando("claude", session_id="u1", nueva=False, sistema="S", modelo=None, esfuerzo=None, herramientas=[])
        self.assertNotIn("--system-prompt", c)                            # al reanudar se usa el grabado

    def test_turno_sesion_perdida_y_ok(self):
        from videostudio.brain.sesion_claude import SesionPerdida, turno_sesion
        tmp = tempfile.mkdtemp(prefix="deveyes_cmd_")
        try:
            with mock.patch.dict(os.environ, {"DEVEYES_LOG_DIR": tmp}):
                def perdido(cmd, **k):
                    return subprocess.CompletedProcess(cmd, 1, "", "No conversation found with session ID: x")
                with self.assertRaises(SesionPerdida):
                    turno_sesion("hola", session_id="x", nueva=False, cwd=tmp, _cli="claude", _run=perdido)

                def ok(cmd, **k):
                    d = {"type": "result", "subtype": "success", "is_error": False, "result": '{"respuesta":"hola"}',
                         "session_id": "x", "num_turns": 3, "total_cost_usd": 0.01,
                         "usage": {"input_tokens": 30, "cache_read_input_tokens": 9000,
                                   "cache_creation_input_tokens": 600, "output_tokens": 50},
                         "modelUsage": {"claude-sonnet-5-5": {"costUSD": 0.01}}}
                    return subprocess.CompletedProcess(cmd, 0, json.dumps(d), "")
                r = turno_sesion("hola", session_id="x", nueva=False, cwd=tmp, modelo="sonnet", _cli="claude", _run=ok)
                self.assertEqual(r["session_id"], "x")
                self.assertEqual(r["uso"]["cache_lectura"], 9000)
                self.assertEqual(r["modelo"], "claude-sonnet-5-5")
                self.assertLess(r["contexto"], 9630)                     # 3 llamadas: estimación de la última
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
