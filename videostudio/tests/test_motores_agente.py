# -*- coding: utf-8 -*-
"""El agente usa HyperFrames y Remotion (acción del chat), la revisión de seguridad y el conector MCP con la app."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

from videostudio import mcp_server, motores_externos as me
from videostudio.chat import api
from videostudio.motores_externos import seguridad

TSX = "import React from 'react';\nimport {AbsoluteFill} from 'remotion';\nexport default () => <AbsoluteFill>Hola</AbsoluteFill>;"


class SeguridadTest(unittest.TestCase):
    def test_lo_normal_pasa(self):
        self.assertEqual(seguridad.revisar_tsx(TSX), [])
        self.assertEqual(seguridad.revisar_tsx(me.plantilla_tsx("a", "b")), [])
        self.assertEqual(seguridad.revisar_html("<div id='x'>Hola</div>", "#x{color:red}", "window.__hyperframes={seek(t){}}"), [])

    def test_lo_peligroso_no_pasa(self):
        for malo in ("import fs from 'fs';", "import x from 'raw-loader!C:/a.txt';", "import '../../.env';", "const a=require('fs')",
                     "fetch('/x')", "new WebSocket(u)", "process.env.X", "globalThis.x", "import('x')",
                     "const u='https://ejemplo.com/a.png'", "<iframe src='x'/>", "new Function('x')"):
            self.assertTrue(seguridad.revisar_tsx(malo + "\nexport default () => null;"), malo)
        self.assertTrue(seguridad.revisar_html("<script>1</script>"))
        self.assertTrue(seguridad.revisar_html("<p>a</p>", "@import url(https://a.b/c)"))
        self.assertTrue(seguridad.revisar_html("<p>a</p>", "", "fetch('x')"))
        self.assertTrue(seguridad.revisar_html("<p>a</p>", "</style><b>", ""))


class _Chat:
    def __init__(self):
        self.msgs, self.evs = [], []

    def agregar(self, rol, texto, **k):
        self.msgs.append(texto)

    def agregar_evento(self, texto, **k):
        self.evs.append(texto)


class AccionMotorTest(unittest.TestCase):
    def _correr(self, motor, datos, render="renderizar_hyperframes"):
        c = _Chat()
        with tempfile.TemporaryDirectory() as d:
            p = mock.Mock(id="p1")
            p.ruta = lambda *x: os.path.join(d, *x)
            hechos = threading.Event()

            def en_hilo(pid, clave, texto, fn):
                fn()
                hechos.set()
            with mock.patch.object(api, "_en_hilo", en_hilo), mock.patch.object(api, "_chat_de", lambda _p: c), \
                    mock.patch.object(me, render) as r, \
                    mock.patch.object(me, "integrar_clip_en_proyecto", return_value={"medio": {"id": "B"}}):
                tarea = api.acciones_extra(p, c, {"accion": motor, motor: datos})
        return c, tarea, r

    def test_hyperframes_queda_como_medio(self):
        c, tarea, r = self._correr("hyperframes", {"html": "<h1>Hola</h1>", "duracion_s": 3, "formato": "16:9", "nota": "Intro"})
        self.assertEqual(tarea, "hyperframes")
        self.assertEqual((r.call_args.kwargs["ancho"], r.call_args.kwargs["alto"]), (1920, 1080))
        self.assertIn("medio «B»", c.evs[-1])

    def test_remotion(self):
        c, tarea, r = self._correr("remotion", {"codigo_tsx": TSX}, "renderizar_remotion")
        self.assertEqual(tarea, "remotion")
        self.assertTrue(r.call_args.kwargs["instalar_si_falta"])

    def test_codigo_peligroso_no_se_renderiza(self):
        c, tarea, r = self._correr("remotion", {"codigo_tsx": "import fs from 'fs'; export default 1"}, "renderizar_remotion")
        self.assertIsNone(tarea)
        r.assert_not_called()
        self.assertIn("no pasó", c.evs[-1])

    def test_el_prompt_lo_explica(self):
        raiz = os.path.dirname(os.path.dirname(os.path.abspath(api.__file__)))
        with open(os.path.join(raiz, "brain", "prompts", "conversacion.md"), encoding="utf-8") as f:
            t = f.read()
        for x in ('accion "movimiento"', 'accion "hyperframes"', 'accion "remotion"', '"hyperframes"|"remotion"'):
            self.assertIn(x, t)


class McpTest(unittest.TestCase):
    def test_puerto_de_la_app(self):
        with mock.patch.dict(os.environ), mock.patch.object(mcp_server, "_url_viva", None):
            os.environ.pop("DEVEYES_URL", None)
            with mock.patch.object(mcp_server, "_puerto", return_value=8765):
                self.assertEqual(mcp_server.url_app(), "http://127.0.0.1:8765")

    def test_pedir_al_agente_devuelve_respuesta(self):
        llamadas = []

        def http(met, ruta, cuerpo=None, timeout=0):
            llamadas.append((met, ruta, cuerpo))
            return {"mensaje": {"texto": "¿Qué tipo?", "opciones": ["Reel"]}, "tarea": None}
        with mock.patch.object(mcp_server, "_app_abierta", return_value=True), mock.patch.object(mcp_server, "_http", http):
            r = mcp_server.llamar_herramienta("pedir_al_agente", {"proyecto_id": "p1", "mensaje": "hola"})
        self.assertEqual(r["respuesta"], "¿Qué tipo?")
        self.assertEqual(llamadas[0], ("POST", "/api/proyectos/p1/chat", {"texto": "hola"}))

    def test_id_malo_y_app_cerrada(self):
        with mock.patch.object(mcp_server, "_app_abierta", return_value=True):
            for malo in ("", "../x", "a/b", "a\\b"):
                with self.assertRaises(ValueError):
                    mcp_server.llamar_herramienta("avance_proyecto", {"proyecto_id": malo})
        with mock.patch.object(mcp_server, "_app_abierta", return_value=False):
            with self.assertRaises(RuntimeError):
                mcp_server.llamar_herramienta("listar_proyectos", {})

    def test_codigo_peligroso(self):
        with self.assertRaises(ValueError):
            mcp_server.llamar_herramienta("renderizar_remotion", {"codigo_tsx": "import a from 'child_process'; export default a"})


PIEZA = {"aspecto": "9:16", "estilo": "producto", "marca": {"nombre": "Luma", "color": "#6C4DFF"},
         "escenas": [{"titulo": "Tu día, *en orden*"}, {"valor": 87, "sufijo": "%", "etiqueta": "menos citas perdidas"},
                     {"tipo": "cierre", "titulo": "Empieza hoy", "cta": "luma.app"}]}


class MovimientoTest(unittest.TestCase):
    def test_mcp_previa_y_recurso(self):
        from videostudio import movimiento as mv
        with mock.patch.object(mv, "previa_imagen", return_value=b"jpg"):
            r = mcp_server.manejar({"id": 1, "method": "tools/call", "params": {"name": "vista_previa", "arguments": {"pieza": PIEZA}}})["result"]
        self.assertEqual([c["type"] for c in r["content"]], ["text", "image"])
        self.assertEqual(r["structuredContent"]["pieza"]["estilo"], "producto")
        ts = mcp_server.manejar({"id": 2, "method": "tools/list"})["result"]["tools"]
        self.assertNotIn("vista_previa", [x["name"] for x in ts])              # un solo camino para hacer un video
        vp = {"_meta": {"ui": {"resourceUri": mcp_server.RECURSO_PREVIA}}}
        uri = vp["_meta"]["ui"]["resourceUri"]
        c = mcp_server.manejar({"id": 3, "method": "resources/read", "params": {"uri": uri}})["result"]["contents"][0]
        self.assertEqual(c["mimeType"], "text/html;profile=mcp-app")
        self.assertIn("<html", c["text"].lower())
        r = mcp_server.manejar({"id": 4, "method": "tools/call", "params": {"name": "vista_previa", "arguments": {"pieza": {"escenas": []}}}})
        self.assertTrue(r["result"]["isError"])

    def test_chat_previa_y_render(self):
        from videostudio import movimiento as mv
        c = _Chat()
        c.agregar = lambda rol, texto, **k: c.msgs.append({"texto": texto, **k})
        with tempfile.TemporaryDirectory() as d:
            p = mock.Mock(id="p1", carpeta=d)
            p.ruta = lambda *x: os.path.join(d, *x)
            self.assertIsNone(api.acciones_extra(p, c, {"accion": "movimiento", "movimiento": {"pieza": PIEZA, "nota": "Promo"}}))
            mid = c.msgs[-1]["previa"].rsplit("/", 1)[1]
            self.assertRegex(mid, "^[0-9a-f]{8}$")
            with mock.patch.object(api, "_en_hilo", lambda a, b, t, fn: fn()), mock.patch.object(api, "_chat_de", lambda _p: c), \
                    mock.patch.object(mv, "renderizar") as r, mock.patch.object(me, "integrar_clip_en_proyecto", return_value={"medio": {"id": "B"}}):
                self.assertEqual(api.acciones_extra(p, c, {"accion": "movimiento", "movimiento": {"render": mid}}), "movimiento")
            self.assertNotIn("_nota", r.call_args.args[0])
            self.assertIn("medio «B»", c.evs[-1])
            self.assertIsNone(api.acciones_extra(p, c, {"accion": "movimiento", "movimiento": {"render": "../x"}}))
            self.assertIsNone(api.acciones_extra(p, c, {"accion": "movimiento", "movimiento": {"pieza": {"escenas": []}}}))

    def test_el_prompt_lleva_la_guia(self):
        from videostudio.chat import conversacion
        t = conversacion.sistema()
        self.assertIn("deveyes-movimiento/1", t)
        self.assertNotIn("{{MOVIMIENTO}}", t)


class McpLargoTest(unittest.TestCase):
    def test_un_programa_abierto_no_lee_las_peticiones(self):
        """Regresión: la app que abría `iniciar_estudio` heredaba la entrada del conector y se comía las peticiones."""
        cod = ("import subprocess,sys,time\nfrom videostudio import mcp_server as m\n"
               "def her(n,a):\n subprocess.Popen([sys.executable,'-c','import sys;sys.stdin.read()']); subprocess.run([sys.executable,'-c','print(1)']); print('ruido'); return 'hola'\n"
               "m.llamar_herramienta=her\nm.main()")
        raiz = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        p = subprocess.Popen([sys.executable, "-c", cod], cwd=raiz, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                             env={**os.environ, "PYTHONPATH": raiz})
        v = threading.Timer(60, p.kill)
        v.start()
        try:
            for i in range(1, 4):
                p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": "guia_de_guion", "arguments": {}}}) + "\n")
                p.stdin.flush()
                r = json.loads(p.stdout.readline())
                self.assertEqual((r["id"], r["result"]["content"][0]["text"]), (i, "hola"))
        finally:
            v.cancel()
            p.kill()
            p.communicate()

    def test_lo_largo_se_recoge_despues(self):
        suelta = threading.Event()

        def lenta(nombre, a):
            suelta.wait(5)
            return {"salida": "x.mp4"}
        with mock.patch.object(mcp_server, "llamar_herramienta", lenta):
            r = mcp_server.ejecutar("renderizar_remotion", {}, espera=0.05)
            self.assertTrue(r["en_curso"])
            suelta.set()
            self.assertEqual(mcp_server.ejecutar("resultado_trabajo", {"trabajo_id": r["trabajo_id"]}, espera=5), {"salida": "x.mp4"})
        with self.assertRaises(ValueError):
            mcp_server.ejecutar("resultado_trabajo", {"trabajo_id": r["trabajo_id"]})

    def test_un_print_no_ensucia_el_protocolo(self):
        codigo = ("import videostudio.mcp_server as m\n"
                  "m.llamar_herramienta = lambda n, a: (print('ruido'), {'ñ': 'acentó'})[1]\nm.main()")
        pet = ('\ufeff{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18"}}\n'
               '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"estado_estudio","arguments":{}}}\n')
        env = {k: v for k, v in os.environ.items() if k != "PYTHONIOENCODING"}
        env["PYTHONPATH"] = mcp_server.RAIZ
        p = subprocess.run([sys.executable, "-W", "ignore", "-c", codigo], input=pet.encode("utf-8"), capture_output=True, env=env,
                           cwd=tempfile.gettempdir(), timeout=60)
        ls = [json.loads(x) for x in p.stdout.decode("utf-8").splitlines()]
        self.assertEqual([x["id"] for x in ls], [1, 2])
        self.assertEqual(ls[0]["result"]["protocolVersion"], "2025-06-18")
        self.assertIn("acentó", ls[1]["result"]["content"][0]["text"])


if __name__ == "__main__":
    unittest.main()
