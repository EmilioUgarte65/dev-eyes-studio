# -*- coding: utf-8 -*-
"""Chat conectado (CLI simulado, 0 tokens): cerebro por tarea con una sesión por proveedor y puesta al día, estilo en
la sesión, acciones regla / version_formato / crear_efecto, «Reintentar sin IA» con el trabajo guardado,
re-aplicar reglas tras un ajuste y proyecto solo con guion."""
from __future__ import annotations

import json
import os
from unittest import mock

from videostudio.chat.tests.test_sesion import Base, FalsoCLI

ANALISIS = {"medios": [{"id": "A", "tipo": "video", "ruta": "C:/no_existe/a.mp4", "dur": 30, "contenido": {
    "etapas": {"voz": {"palabras": [[5.0, 5.4, "TV"], [9.0, 9.3, "te"], [9.3, 9.6, "ve"]]}}}}]}
PLAN = {"formato": "deveyes/plan@1", "proyecto": {"ancho": 1280, "alto": 720, "fps": 30, "duracion": 20},
        "fuentes": {"A": "C:/no_existe/a.mp4"}, "timeline": [{"id": "g", "tomas": [{"fuente": "A", "inicio": 0, "dur": 20}]}],
        "overlays": [], "sfx": []}


class ApiBase(Base):
    def setUp(self):
        super().setUp()
        from videostudio.chat import api
        self.api = api
        self.lanzadas = []
        api._h.update(proy=lambda pid: self.p, ocupado=lambda pid: False, modelo=lambda m: "sonnet",
                      ahora=lambda: "2099-01-01T00:00:00",
                      lanzar=lambda pid, p, tarea, kw: self.lanzadas.append((tarea, kw)))

    def con_analisis_y_plan(self):
        with open(self.p.ruta("analisis.json"), "w", encoding="utf-8") as fh:
            json.dump(ANALISIS, fh)
        self.p.guardar_version(json.loads(json.dumps(PLAN)), "generar")


class TestProveedores(Base):
    def test_sesion_por_proveedor_y_puesta_al_dia(self):
        cli = FalsoCLI({"respuesta": "¿Para qué es?", "accion": "preguntar", "brief": {"tipo_video": "memes"}},
                       {"respuesta": "¿Cuánto dura?", "accion": "preguntar"},
                       {"respuesta": "Ok", "accion": "preguntar"})
        c = self.chat(cli)
        with mock.patch.dict(os.environ, {"DEVEYES_CEREBRO_CHAT": "codex"}):
            c.turno("un meme de mi perro")
        self.assertEqual(cli.llamadas[0]["proveedor"], "codex")
        d = c.cargar()
        self.assertTrue(d["sesiones"]["codex"]["id"])
        self.assertFalse(d["sesion"].get("id"))                                 # Claude aún sin sesión
        c.turno("para TikTok")                                                   # ahora Claude (defecto)
        self.assertNotIn("proveedor", cli.llamadas[1])
        self.assertTrue(cli.llamadas[1]["nueva"])
        self.assertIn("un meme de mi perro", cli.llamadas[1]["prompt"])          # la semilla trae lo platicado
        with mock.patch.dict(os.environ, {"DEVEYES_CEREBRO_CHAT": "codex"}):
            c.turno("15 segundos")
        self.assertFalse(cli.llamadas[2]["nueva"])                               # la de Codex sigue viva...
        self.assertIn("[Mientras tanto", cli.llamadas[2]["prompt"])              # ...y se pone al día
        self.assertIn("para TikTok", cli.llamadas[2]["prompt"])
        msgs = [m for m in c.cargar()["mensajes"] if m["rol"] == "ia"]
        self.assertEqual([m["proveedor"] for m in msgs], ["codex", "claude", "codex"])

    def test_estilo_en_la_semilla_y_al_cambiar(self):
        cli = FalsoCLI()
        c = self.chat(cli)
        with mock.patch("videostudio.chat.conversacion.estilo_txt", return_value="Estilo del usuario: 9:16, neón"):
            c.turno("hola")
            c.turno("sigue")
        self.assertIn("Estilo del usuario: 9:16", cli.llamadas[0]["prompt"])
        self.assertNotIn("Estilo del usuario actualizado", cli.llamadas[1]["prompt"])   # no se repite si no cambió
        with mock.patch("videostudio.chat.conversacion.estilo_txt", return_value="Estilo del usuario: 1:1"):
            c.turno("otra")
        self.assertIn("[Estilo del usuario actualizado]", cli.llamadas[2]["prompt"])


class TestAcciones(ApiBase):
    def test_regla_desde_el_chat(self):
        self.con_analisis_y_plan()
        regla = {"nombre": "Ding TV", "disparador": {"tipo": "palabra", "valor": "TV", "variantes": ["te ve"]},
                 "acciones": [{"tipo": "sfx", "sonido": "ding"}]}
        cli = FalsoCLI({"respuesta": "Va, cada vez que digas TV pongo un ding.", "accion": "regla", "regla": regla,
                        "brief": {"tipo_video": "marketing"}})
        c = self.chat(cli)
        r = c.turno("cada vez que diga TV pon un ding")
        self.assertEqual(r["accion"], "regla")
        with mock.patch("videostudio.pipeline.integracion.validar_con_motor", return_value=([], [])):
            t = self.api.acciones_extra(self.p, c, r)
        self.assertEqual(t, "preview")
        self.assertEqual(self.lanzadas[-1][0], "preview")
        sfx = [s for s in self.p.plan()["sfx"] if s.get("_regla")]
        self.assertEqual(len(sfx), 2)
        ult = c.cargar()["mensajes"][-2]                                         # mensaje + evento oculto
        self.assertEqual(ult["regla"], "r1")
        self.assertIn("encontré 2 momentos", ult["texto"])
        # quitar la regla desde el chip
        self.api.evento_extra(self.p, c, "quitar_regla", "r1")
        self.assertFalse([s for s in self.p.plan()["sfx"] if s.get("_regla")])

    def test_regla_sin_datos_no_hace_nada(self):
        cli = FalsoCLI({"respuesta": "Ok", "accion": "regla"})
        r = self.chat(cli).turno("cada vez que…")
        self.assertEqual(r["accion"], "nada")

    def test_version_formato(self):
        self.con_analisis_y_plan()
        cli = FalsoCLI({"respuesta": "Va", "accion": "version_formato", "formato": {"formato": "9:16", "plataforma": "tiktok"}})
        c = self.chat(cli)
        r = c.turno("hazme la versión para TikTok")
        with mock.patch("videostudio.pipeline.formatos.crear_version_proyecto",
                        return_value={"version": {"n": 2}, "cambios": ["a"], "errores": [], "avisos": []}) as cv:
            self.api.acciones_extra(self.p, c, r)
        cv.assert_called_once_with(self.p, "9:16", "tiktok")
        self.assertIn("Tiktok", c.cargar()["mensajes"][-2]["texto"])
        self.assertEqual(self.lanzadas[-1][0], "preview")

    def test_crear_efecto(self):
        """Ronda 2: «crear_efecto» es alias de «crear» (contrato §4.1): ya no acepta sin crítica con plugins.ia,
        lanza la tarea «crear» del Taller con un pedido tipo efecto (origen usuario)."""
        cli = FalsoCLI({"respuesta": "Va", "accion": "crear_efecto", "efecto": {"descripcion": "look Game Boy", "tipo": "efecto"}})
        c = self.chat(cli)
        r = c.turno("ponle un efecto de Game Boy")
        with mock.patch("videostudio.plugins.ia.crear") as cr:
            t = self.api.acciones_extra(self.p, c, r)
        cr.assert_not_called()
        self.assertEqual(t, "crear")
        tarea, kw = self.lanzadas[-1]
        self.assertEqual(tarea, "crear")
        self.assertEqual(kw["pedido"]["tipo"], "efecto")
        self.assertEqual(kw["pedido"]["origen"], "usuario")
        self.assertIn("look Game Boy", kw["pedido"]["pedido"])
        self.assertEqual(c.cargar()["pendiente"]["tarea"], "crear")


class TestVoz(ApiBase):
    def test_narrador_y_voz_no_permitida(self):
        from fastapi import HTTPException
        self.con_analisis_y_plan()
        voz = {"lineas": [{"texto": "Bienvenidos a la empresa", "voz": "narrador_estudio", "en": 1},
                          {"texto": "¡Vamos!", "voz": "M", "en": 5}]}
        cli = FalsoCLI({"respuesta": "Va", "accion": "voz", "voz": voz})
        c = self.chat(cli)
        r = c.turno("ponle narrador")
        self.assertEqual(r["accion"], "voz")
        llamadas = []

        def agregar(pid, a):
            llamadas.append(a)
            if a.voz == "M":
                raise HTTPException(400, "La voz clonada de M no tiene permiso para este proyecto.")
            return {"locucion": {"texto": a.texto}}
        with mock.patch("videostudio.voces.api.voces_plan_agregar", side_effect=agregar), \
                mock.patch.object(self.api, "_en_hilo", side_effect=lambda pid, k, t, fn: fn()):
            self.api.acciones_extra(self.p, c, r)
        self.assertTrue(llamadas[0].subtitulos)
        ia = [m["texto"] for m in c.cargar()["mensajes"] if m["rol"] == "ia"]
        self.assertIn("La voz clonada de M no tiene permiso para este proyecto.", ia)   # tal cual
        self.assertTrue(any("1 locución" in t for t in ia))


class TestRecuperable(ApiBase):
    def test_error_recuperable_y_reintentar_sin_ia(self):
        from videostudio.pipeline.recuperar import guardar_crudo
        c = self.chat(FalsoCLI())
        c.marcar_pendiente("generar", "2000-01-01T00:00:00")
        m = c.sincronizar({"fin": "2000-01-01T00:01:00", "inicio": "2000-01-01T00:00:01", "ok": False,
                           "error": "Falló la validación", "recuperable": True, "tarea": "generar"}, False)
        self.assertTrue(m["recuperable"])
        self.assertEqual(m["opciones"][0], "Reintentar sin IA")
        guardar_crudo(self.p, "generar", dict(PLAN))
        res = self.api.evento_extra(self.p, c, "reintentar_sin_ia", "")
        self.assertEqual(res["tarea"], "generar")
        self.assertTrue(self.lanzadas[-1][1]["desde_guardado"])

    def test_reaplicar_reglas_tras_ajuste(self):
        from videostudio import reglas
        self.con_analisis_y_plan()
        reglas.crear(self.p, {"disparador": {"tipo": "palabra", "valor": "TV"}, "acciones": [{"tipo": "flash"}]})
        c = self.chat(FalsoCLI())
        self.assertTrue(reglas.pendiente_reaplicar(self.p))
        with mock.patch("videostudio.pipeline.integracion.validar_con_motor", return_value=([], [])):
            self.api.despues_de_sincronizar(self.p, c, {"evento": "listo", "tarea": "ajustar"})
        self.assertFalse(reglas.pendiente_reaplicar(self.p))
        self.assertEqual(self.lanzadas[-1][0], "preview")


class TestSoloGuion(Base):
    def test_generar_sin_archivos_con_guion(self):
        cli = FalsoCLI({"respuesta": "¡Va!", "accion": "generar", "brief": {"tipo_video": "entretenimiento"}},
                       {"respuesta": "¡Va!", "accion": "generar",
                        "brief": {"solo_guion": True, "guion": "M saluda a N; N responde"}})
        c = self.chat(cli)
        r1 = c.turno("ármalo")
        self.assertEqual(r1["accion"], "preguntar")                         # sin archivos ni guion: no
        self.assertIn("Solo con un guion", r1["mensaje"]["opciones"])
        r2 = c.turno("Solo con un guion: M saluda a N")
        self.assertEqual(r2["accion"], "generar")
        self.assertTrue(r2["brief"]["solo_guion"])
