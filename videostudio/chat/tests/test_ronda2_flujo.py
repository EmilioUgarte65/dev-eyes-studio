# -*- coding: utf-8 -*-
"""Flujo conversacional completo de Ronda 2 («le dices al agente lo que quieres y te responde»):

- Teaser o explicativo DESDE CERO sin archivos subidos (con familia teaser/explicativo o chip «Hazlo desde cero»).
- Video crudo con palabras transcritas: herramientas Read/Grep habilitadas en la entrevista, generación de plan con
  cámara inteligente, recortes, edición por palabra, gráficos animados y audio de producción, sincronización automática
  de `ia/linea.json`, revisión del crítico interno y ajuste anclado a palabra dicha.
- Creación en el Taller desde el endpoint HTTP `/api/proyectos/{pid}/chat` y resumen legible de ediciones manuales en
  secciones de Ronda 2 (`cuadro`, `graficos`, `luz`, `audio_pro`, `cues`, `edicion`).
"""
from __future__ import annotations

import json
import os
import unittest
from unittest import mock

from videostudio.chat.tests.test_sesion import Base, FalsoCLI


class TestConversacionRonda2(Base):
    def test_desde_cero_sin_archivos_por_familia_o_chip(self):
        # 1) Un teaser desde cero (familia=teaser) no exige subir video ni foto
        cli = FalsoCLI({"respuesta": "¡Va! Armo tu teaser desde cero con gráficos animados.", "accion": "generar",
                        "brief": {"tipo_video": "marketing", "familia": "teaser", "duracion_s": 15,
                                  "nombre": "Promo Relámpago"}})
        c = self.chat(cli)
        r = c.turno("hazme un teaser de 15 segundos desde cero para mi lanzamiento")
        self.assertEqual(r["accion"], "generar")
        self.assertEqual(r["brief"]["familia"], "teaser")

        # 2) El prompt de generar_plan explica cómo armar desde cero con graficos/cuadro/luz/audio_pro
        def escribir_desde_cero(prompt, kw):
            self.assertIn("Proyecto DESDE CERO", prompt)
            self.assertIn("Biblioteca del Taller", prompt)
            plan_raw = {
                "formato": "deveyes/plan@1",
                "proyecto": {"ancho": 1080, "alto": 1920, "fps": 30, "duracion": 6.0},
                "timeline": [{"id": "g0", "tomas": [{"negro": True, "dur": 6.0}]}],
                "graficos": [
                    {"id": "bg", "elemento": "de.fondo_rayos@1.0.0", "plano": "fondo", "t_in": 0.0, "dur": 6.0},
                    {"id": "tit", "elemento": "de.texto_slam@1.0.0", "plano": "texto", "t_in": 0.0, "dur": 3.0,
                     "params": {"texto": "¡YA LLEGÓ!"}},
                ],
                "overlays": [],
            }
            with open(os.path.join(kw["cwd"], "plan_nuevo.json"), "w", encoding="utf-8") as fh:
                json.dump(plan_raw, fh)
            return {"respuesta": "Listo: fondo dinámico con rayos y golpe de título.", "accion": "nada"}

        cli.respuestas.append(escribir_desde_cero)
        schema = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "schema", "plan.schema.json")
        plan = c.generar_plan(r["brief"], {"v": "de-analisis-llm/1", "medios": []}, schema)
        self.assertEqual(plan["formato"], "deveyes/plan@1")
        self.assertEqual(len(plan["graficos"]), 2)

    def test_chip_hazlo_desde_cero_desbloquea_sin_archivos(self):
        cli = FalsoCLI(
            {"respuesta": "¡Lo armo!", "accion": "generar", "brief": {"tipo_video": "educativo"}},
            {"respuesta": "¡Perfecto, lo armo desde cero!", "accion": "generar"},
        )
        c = self.chat(cli)
        r1 = c.turno("quiero una clase corta")
        self.assertEqual(r1["accion"], "preguntar")
        self.assertIn("Hazlo desde cero", r1["mensaje"]["opciones"])
        r2 = c.turno("Hazlo desde cero")
        self.assertEqual(r2["accion"], "generar")
        self.assertTrue(r2["brief"].get("solo_guion"))

    def test_palabras_habilitan_read_y_sincronizan_linea_json(self):
        # Si ya existen palabras transcritas (ia/palabras/A.json), el chat habilita herramientas y sincroniza linea.json
        pal_dir = self.p.ruta("ia", "palabras")
        os.makedirs(pal_dir, exist_ok=True)
        doc_pal = {
            "formato": "deveyes-palabras/1",
            "medio": "A",
            "ruta": "C:/falso/entrevista.mp4",
            "dur": 10.0,
            "palabras": [
                {"i": 0, "p": "Hola", "a": 1.0, "b": 1.4, "prob": 0.99, "hablante": "h1"},
                {"i": 1, "p": "equipo", "a": 1.5, "b": 2.0, "prob": 0.98, "hablante": "h1"},
                {"i": 2, "p": "increíble", "a": 2.1, "b": 2.8, "prob": 0.99, "hablante": "h1"},
            ],
        }
        with open(os.path.join(pal_dir, "A.json"), "w", encoding="utf-8") as fh:
            json.dump(doc_pal, fh)

        cli = FalsoCLI({"respuesta": "Vi que dices «increíble» al inicio, ¿hacemos zoom ahí?", "accion": "preguntar",
                        "brief": {"tipo_video": "entrevista"}})
        c = self.chat(cli)
        c.turno("revisa lo que digo en mi entrevista")
        self.assertIn("Read", cli.llamadas[0]["herramientas"])

        plan = {
            "formato": "deveyes/plan@1",
            "proyecto": {"ancho": 1080, "alto": 1920, "fps": 30, "duracion": 3.0},
            "fuentes": {"A": "C:/falso/entrevista.mp4"},
            "timeline": [{"id": "g0", "tomas": [{"fuente": "A", "inicio": 0.8, "dur": 3.0}]}],
            "cuadro": {"camara": {"modo": "seguir_cara"}, "recorte": {"activo": True}},
            "graficos": [{"id": "k1", "elemento": "de.karaoke_pop@1.0.0", "plano": "texto", "t_in": 0.0, "dur": 3.0,
                          "params": {"estilo": "amarillo"}}],
            "audio_pro": {"activo": True},
            "overlays": [],
        }
        self.p.guardar_version(plan, "generar", resumen="entrevista inteligente")
        c.preparar_plan_ia()
        ruta_linea = self.p.ruta("ia", "linea.json")
        self.assertTrue(os.path.isfile(ruta_linea))
        linea = json.load(open(ruta_linea, encoding="utf-8"))
        self.assertEqual(linea["formato"], "deveyes-linea/1")
        self.assertEqual([w["p"] for w in linea["palabras"]], ["Hola", "equipo", "increíble"])

        # Resumen de estado del plan incluye capas de Ronda 2
        from videostudio.chat.conversacion import _plan_txt, resumir_edicion
        res_txt = _plan_txt(plan)
        self.assertIn("cámara inteligente", res_txt)
        self.assertIn("recorte de persona", res_txt)
        self.assertIn("audio de producción", res_txt)

        # Resumen de ediciones manuales reconoce secciones de Ronda 2
        plan2 = dict(plan, luz={"preset": "calido"})
        evs = resumir_edicion(plan, plan2, "")
        self.assertTrue(any("iluminación y el color" in e["texto"] for e in evs))

    def test_endpoint_http_chat_responde_y_encadena_acciones(self):
        from fastapi.testclient import TestClient
        from videostudio.app import server

        with mock.patch.object(server, "PROYECTOS_DEFECTO", self.tmp):
            pid = os.path.basename(self.p.carpeta)
            cli = FalsoCLI({"respuesta": "¡Hola! Dime qué video quieres armar hoy.", "accion": "preguntar",
                            "opciones": ["Un reel dinámico", "Promo de mi app"],
                            "brief": {"tipo_video": "redes"}})
            from videostudio.chat import Chat
            real_chat = Chat
            client = TestClient(server.app)
            with mock.patch("videostudio.chat.Chat", lambda p: real_chat(p, cli)):
                r = client.post(f"/api/proyectos/{pid}/chat", json={"texto": "quiero hacer un reel dinámico"})
                self.assertEqual(r.status_code, 200)
                body = r.json()
                self.assertIn("Dime qué video quieres armar", body["mensaje"]["texto"])
                self.assertEqual(body["brief"]["tipo_video"], "redes")

                g = client.get(f"/api/proyectos/{pid}/chat")
                self.assertEqual(g.status_code, 200)
                self.assertEqual(len(g.json()["mensajes"]), 2)


if __name__ == "__main__":
    unittest.main()
