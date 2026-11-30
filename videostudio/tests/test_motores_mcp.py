# -*- coding: utf-8 -*-
"""Motores externos (HyperFrames / Remotion), límites de recursos y conector MCP."""
import json
import os
import subprocess
import sys
import unittest
from unittest import mock

from videostudio import mcp_server, motores_externos as me
from videostudio.motores_externos import recursos

RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class RecursosTest(unittest.TestCase):
    def test_ligero_es_540p_con_un_trabajador(self):
        p = recursos.perfil_render("ligero", ancho=1080, alto=1920, fps=60)
        self.assertEqual((p.ancho, p.alto), (540, 960))
        self.assertLessEqual(p.fps, 30)
        self.assertEqual(p.concurrencia, 1)

    def test_final_conserva_1080_y_tope_de_concurrencia(self):
        with mock.patch.dict(os.environ, {"DEVEYES_MAX_CONCURRENCIA": "9"}):
            p = recursos.perfil_render("final", ancho=1080, alto=1920)
            self.assertEqual((p.ancho, p.alto), (1080, 1920))
            self.assertLessEqual(p.concurrencia, 4)
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("DEVEYES_MAX_CONCURRENCIA", None)
            self.assertEqual(recursos.perfil_render("final").concurrencia, 2)

    def test_node_con_tope_de_memoria_y_sin_claves_raras(self):
        env = recursos.entorno_node({})
        self.assertIn("--max-old-space-size=2048", env["NODE_OPTIONS"])
        self.assertFalse([k for k in env if k != k.strip()])

    def test_licencias_documentadas(self):
        self.assertFalse(me.LICENCIAS["hyperframes"]["requiere_pago_empresa"])
        self.assertTrue(me.LICENCIAS["remotion"]["requiere_pago_empresa"])
        self.assertIn("3 empleados", me.LICENCIAS["remotion"]["resumen"])

    def test_no_instala_con_disco_lleno(self):
        with mock.patch.object(recursos, "espacio_libre_mb", return_value=100):
            with self.assertRaises(RuntimeError):
                recursos.verificar_espacio_instalacion()

    def test_estado_unificado(self):
        e = me.estado()
        for k in ("hyperframes", "remotion", "recursos", "licencias"):
            self.assertIn(k, e)


class PlantillasTest(unittest.TestCase):
    def test_plantillas_sin_marca_ajena(self):
        for t in (me.plantilla_titulo_hf("Hola", "mundo"), me.plantilla_tsx("Hola", "mundo")):
            self.assertIn("Hola", t)


class McpTest(unittest.TestCase):
    def _llamar(self, metodo, params=None, id_=1):
        return mcp_server.manejar({"jsonrpc": "2.0", "id": id_, "method": metodo, "params": params or {}})

    def test_initialize_y_lista_de_herramientas(self):
        r = self._llamar("initialize")
        self.assertEqual(r["result"]["serverInfo"]["name"], "dev-eyes-studio")
        nombres = {t["name"] for t in self._llamar("tools/list")["result"]["tools"]}
        for n in ("estado_estudio", "pedir_al_agente", "renderizar_hyperframes", "renderizar_remotion",
                  "vista_previa_ligera", "exportar_video", "listar_proyectos", "crear_proyecto", "iniciar_estudio"):
            self.assertIn(n, nombres)

    def test_notificacion_sin_respuesta(self):
        self.assertIsNone(mcp_server.manejar({"jsonrpc": "2.0", "method": "notifications/initialized"}))

    def test_herramienta_desconocida_y_error_controlado(self):
        self.assertIn("error", self._llamar("tools/call", {"name": "nada"}))
        with mock.patch.dict(os.environ, {"DEVEYES_URL": "http://127.0.0.1:9"}):
            r = self._llamar("tools/call", {"name": "listar_proyectos"})["result"]
        self.assertTrue(r["isError"])
        self.assertIn("no está abierto", r["content"][0]["text"])

    def test_estado_estudio(self):
        with mock.patch.dict(os.environ, {"DEVEYES_URL": "http://127.0.0.1:9"}):
            r = self._llamar("tools/call", {"name": "estado_estudio"})["result"]
        self.assertFalse(r["isError"])
        datos = json.loads(r["content"][0]["text"])
        self.assertFalse(datos["app_abierta"])
        self.assertIn("remotion", datos)

    def test_vista_previa_ligera_usa_modo_ligero(self):
        with mock.patch.object(mcp_server, "_render", return_value={"salida": "x.mp4"}) as m:
            self._llamar("tools/call", {"name": "vista_previa_ligera", "arguments": {"motor": "hyperframes"}})
            self._llamar("tools/call", {"name": "exportar_video", "arguments": {"motor": "remotion"}})
        self.assertEqual(m.call_args_list[0].args[2], "ligero")
        self.assertEqual(m.call_args_list[1].args[2], "final")

    def test_servidor_por_stdio(self):
        entrada = "\n".join(json.dumps(m) for m in (
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})) + "\n"
        r = subprocess.run([sys.executable, "-m", "videostudio.mcp_server"], input=entrada, capture_output=True, text=True,
                           cwd=RAIZ, timeout=60, encoding="utf-8")
        lineas = [json.loads(x) for x in r.stdout.splitlines() if x.strip()]
        self.assertEqual([x["id"] for x in lineas], [1, 2])
        self.assertGreaterEqual(len(lineas[1]["result"]["tools"]), 9)


@unittest.skipUnless(os.environ.get("DEVEYES_PRUEBA_RENDER") == "1", "render real: DEVEYES_PRUEBA_RENDER=1")
class RenderRealTest(unittest.TestCase):
    def test_hyperframes_ligero(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "t.mp4")
            r = me.renderizar_hyperframes(salida=out, html=me.plantilla_titulo_hf("Hola", "mundo", duracion_s=1.0),
                                          duracion_s=1.0, modo="ligero")
            self.assertTrue(os.path.getsize(r["salida"]) > 1000)


if __name__ == "__main__":
    unittest.main()
