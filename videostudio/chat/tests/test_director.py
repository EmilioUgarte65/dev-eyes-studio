# -*- coding: utf-8 -*-
"""Paso director y orden de «generar» (contrato-2 §4.7), con CLI y Taller SIMULADOS (0 tokens):

- el director escribe ia/necesidades.json en la MISMA conversación (Write en su carpeta ia/); si lo deja mal, se le
  pide una vez con los errores; la app lo normaliza (pedidos con liga fuera, máx. 4 «crear»);
- la app crea con el Taller cada «crear» (2 a la vez) y pone `resultado`; el plan los recibe en «Elementos
  disponibles para este video»;
- «generar» corre análisis → palabras → director → plan → validar → vista previa → crítico; «ajustar» no llama al
  crítico; el resumen del crítico llega al chat;
- `_preparar` expande «edicion» sin tomas (cortes por palabra) antes de validar.

    python -W ignore -m unittest videostudio.chat.tests.test_director
"""
from __future__ import annotations

import json
import os
import threading
from unittest import mock

from videostudio.chat.tests.test_sesion import Base, FalsoCLI

PEDIDO = ("una gráfica de barras de ventas que crecen de abajo hacia arriba con rebote, con monedas doradas que caen "
          "y aterrizan sobre cada barra")


def _escribe(lista, nombre="necesidades.json"):
    """Respuesta del CLI falso que, como haría el Write del cerebro, deja el archivo en su carpeta de trabajo."""
    def r(prompt, kw):
        with open(os.path.join(kw["cwd"], nombre), "w", encoding="utf-8") as fh:
            fh.write(lista if isinstance(lista, str) else json.dumps(lista, ensure_ascii=False))
        return {"respuesta": "Uso el karaoke y creo una gráfica de barras.", "accion": "nada"}
    return r


NEC = [{"id": "n1", "que": "karaoke pop amarillo", "tipo": "grafico", "momento": "todo", "prioridad": 1,
        "usar": "de.karaoke_pop@1.0.0", "crear": None},
       {"id": "n2", "que": "gráfica de barras con monedas", "tipo": "grafico", "momento": "30-34 s", "prioridad": 1,
        "usar": None, "crear": {"id": "barras_monedas", "tipo": "grafico", "pedido": PEDIDO, "dur_sugerida": 4,
                                "params_esperados": [{"id": "valores", "tipo": "lista"}]}}]


class TestDirectorChat(Base):
    def test_escribe_necesidades_en_la_sesion(self):
        from videostudio.brain import planificador as pl
        cli = FalsoCLI(_escribe(NEC))
        r = self.chat(cli).dirigir()
        self.assertEqual([n["id"] for n in r["necesidades"]], ["n1", "n2"])
        self.assertEqual(pl.leer_necesidades(self.p.carpeta), r["necesidades"])
        p0 = cli.llamadas[0]
        self.assertIn("Paso director", p0["prompt"])
        self.assertIn("necesidades.json", p0["prompt"])
        self.assertTrue(p0["herramientas"])                         # Write habilitado
        self.assertEqual(os.path.normcase(p0["cwd"]), os.path.normcase(self.p.ruta("ia")))
        self.assertTrue(r["cerebro"]["intentos"] == 1)

    def test_reintento_con_errores_y_ruta_equivocada(self):
        malo = [{"id": "n1", "que": "algo", "tipo": "inventado"}]
        cli = FalsoCLI(_escribe(malo), _escribe(NEC, os.path.join("ia", "necesidades.json")))
        os.makedirs(self.p.ruta("ia", "ia"), exist_ok=True)
        r = self.chat(cli).dirigir()
        self.assertEqual(len(cli.llamadas), 2)
        self.assertIn("tiene estos errores", cli.llamadas[1]["prompt"])
        self.assertEqual([n["id"] for n in r["necesidades"]], ["n1", "n2"])     # lo de ia/ia/ se recupera

    def test_pedido_con_liga_se_descarta(self):
        nec = [dict(NEC[1], crear=dict(NEC[1]["crear"], pedido="como la de https://ejemplo.com " + PEDIDO))]
        cli = FalsoCLI(_escribe(nec), _escribe(nec))
        r = self.chat(cli).dirigir()
        self.assertIsNone(r["necesidades"][0]["crear"])
        self.assertTrue(any("descartado" in a for a in r["avisos"]))


class TestDirectorPipeline(Base):
    def test_crea_lo_que_falta_y_el_plan_lo_ve(self):
        from videostudio.brain import planificador as pl
        from videostudio.pipeline import pasos
        from videostudio.pipeline.pasos import Reporte
        rep = Reporte(self.p, "generar", ["director"], log=lambda m: None)
        vistos, hilos = [], set()

        def crear(proy, pedido, rep=None, **kw):
            vistos.append(pedido)
            hilos.add(threading.current_thread().name)
            return {"ok": True, "ref": f"usr.{pedido['id']}@1.0.0", "puntaje": 8.4, "pedido": pedido,
                    "costo_usd": 0.2}
        cli = FalsoCLI(_escribe(NEC))
        from videostudio.chat import Chat
        with mock.patch("videostudio.chat.Chat", lambda p: Chat(p, cli)), \
                mock.patch("videostudio.pipeline.creacion.crear", crear), \
                mock.patch("videostudio.taller.catalogo_llm", return_value="de.karaoke_pop@1.0.0: karaoke"):
            r = pasos.director(self.p, rep, {"medios": []}, {"tipo_video": "producto"}, chat=True)
        self.assertEqual(len(vistos), 1)
        self.assertEqual(vistos[0]["origen"], "director")
        lista = pl.leer_necesidades(self.p.carpeta)
        res = lista[1]["resultado"]
        self.assertEqual(res, {"ref": "usr.barras_monedas@1.0.0", "ok": True, "puntaje": 8.4,
                               "params": [{"id": "valores", "tipo": "lista"}], "costo_usd": 0.2})
        disp = pl.elementos_disponibles(self.p.carpeta)
        self.assertIn("usr.barras_monedas@1.0.0 (creado para este video, puntaje 8.4)", disp)
        self.assertIn("de.karaoke_pop@1.0.0", disp)
        self.assertEqual(r["necesidades"], lista)
        pasos_rep = {p["id"]: p["estado"] for p in rep.d["pasos"]}
        self.assertEqual(pasos_rep["director"], "ok")
        self.assertEqual(pasos_rep["crear"], "ok")

    def test_maximo_cuatro_y_dos_a_la_vez(self):
        from videostudio.pipeline.creacion import crear_necesidades
        lista = [dict(NEC[1], id=f"n{k}", crear=dict(NEC[1]["crear"], id=f"el_{k}")) for k in range(6)]
        activos, pico, lock = [0], [0], threading.Lock()

        def crear(proy, pedido, rep=None, **kw):
            import time
            with lock:
                activos[0] += 1
                pico[0] = max(pico[0], activos[0])
            time.sleep(0.2)
            with lock:
                activos[0] -= 1
            return {"ok": True, "ref": f"usr.{pedido['id']}@1.0.0", "puntaje": 8.0, "pedido": pedido}
        with mock.patch("videostudio.pipeline.creacion.crear", crear):
            out = crear_necesidades(self.p, lista)
        self.assertEqual(sum(1 for n in out if n.get("resultado")), 4)
        self.assertLessEqual(pico[0], 2)

    def test_sin_taller_se_salta(self):
        from videostudio.pipeline import pasos
        from videostudio.pipeline.pasos import Reporte
        rep = Reporte(self.p, "generar", ["director"], log=lambda m: None)
        with mock.patch("videostudio.taller.catalogo_llm", return_value=""):
            self.assertIsNone(pasos.director(self.p, rep, {}, {}, chat=True))
        self.assertEqual(rep.d["pasos"][0]["estado"], "ok")


class TestOrdenGenerar(Base):
    def test_generar_corre_todos_los_pasos_en_orden(self):
        from videostudio.pipeline import pasos
        orden = []

        def f(nombre, ret=None):
            def g(*a, **k):
                orden.append(nombre)
                return ret if ret is not None else {}
            return g
        with mock.patch.object(pasos, "analizar", f("analizar", {"medios": []})), \
                mock.patch.object(pasos, "palabras", f("palabras")), \
                mock.patch.object(pasos, "director", f("director")), \
                mock.patch.object(pasos, "generar_plan", f("plan", {"plan": {}})), \
                mock.patch.object(pasos, "render", f("preview")), \
                mock.patch.object(pasos, "vueltas_critico", f("critico", {"puntaje": 8.2})):
            res = pasos.ejecutar(self.p, "generar", log=lambda m: None, chat=True)
        self.assertEqual(orden, ["analizar", "palabras", "director", "plan", "preview", "critico"])
        self.assertEqual(res["critico"]["puntaje"], 8.2)
        ids = [p["id"] for p in res["pasos"]]
        self.assertEqual(ids[:7], ["analisis", "palabras", "director", "plan", "validar", "preview", "critico"])

    def test_ajustar_no_llama_al_critico(self):
        from videostudio.pipeline import pasos
        llamado = []
        with mock.patch.object(pasos, "ajustar_desde_chat", lambda *a, **k: {"plan": {}}), \
                mock.patch.object(pasos, "render", lambda *a, **k: {}), \
                mock.patch.object(pasos, "vueltas_critico", lambda *a, **k: llamado.append(1)):
            pasos.ejecutar(self.p, "ajustar", log=lambda m: None, desde_chat=True, instruccion="más grande")
        self.assertEqual(llamado, [])

    def test_resumen_del_critico_llega_al_chat(self):
        from videostudio.chat import Chat
        c = Chat(self.p)
        c.marcar_pendiente("generar", "2000-01-01T00:00:00")
        hoja = self.p.ruta("ia", "revision", "ronda_2", "hoja.jpg")
        est = {"tarea": "generar", "inicio": "2099-01-01T00:00:00", "fin": "2099-01-01T00:05:00", "ok": True,
               "critico": {"puntaje": 8.3, "decision": "entregar", "vueltas": 1,
                           "resumen": "Puntaje 8.3/10 · entregar\nArreglado: texto sobre la cara", "hoja": hoja}}
        m = c.sincronizar(est, corriendo=False)
        self.assertEqual(m["critico"], {"puntaje": 8.3, "decision": "entregar"})
        ev = [x for x in c.cargar()["mensajes"] if x["rol"] == "evento"][-1]["texto"]
        self.assertIn("crítico interno", ev)
        self.assertIn("texto sobre la cara", ev)
        self.assertIn("revision/ronda_2/hoja.jpg", ev)


class TestExpandirEdicion(Base):
    def test_preparar_expande_edicion_sin_tomas(self):
        from videostudio.pipeline import pasos
        plan = {"formato": "deveyes/plan@1", "proyecto": {"ancho": 1080, "alto": 1920, "fps": 30},
                "fuentes": {"A": "media/a.mp4"}, "edicion": {"medio": "A", "conservar": [[0, 5]]}, "timeline": []}
        tomas = [{"id": "g0", "tomas": [{"fuente": "A", "inicio": 0.1, "dur": 4.8}]}]

        def expandir(p, base, avisos=None, **k):
            avisos.append("la palabra A#3 quedó fuera")
            return {**p, "timeline": tomas}
        with mock.patch("videostudio.edicion.expandir", expandir), \
                mock.patch.object(pasos, "preparar_plan", lambda p, a, c, **k: (p, [])):
            nuevo, notas = pasos._preparar(plan, {}, {}, self.p)
        self.assertEqual(nuevo["timeline"], tomas)
        self.assertTrue(any("A#3" in n for n in notas))
        with mock.patch("videostudio.edicion.expandir") as ex, \
                mock.patch.object(pasos, "preparar_plan", lambda p, a, c, **k: (p, [])):
            pasos._preparar({**plan, "timeline": tomas}, {}, {}, self.p)
        ex.assert_not_called()                                       # con timeline manda el timeline


if __name__ == "__main__":
    import unittest
    unittest.main()
