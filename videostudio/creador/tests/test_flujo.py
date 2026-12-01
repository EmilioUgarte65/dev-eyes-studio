# -*- coding: utf-8 -*-
"""Flujo completo sin red ni tokens: guion → aprobar → dibujos → pieza → previa, en el chat; y el conector MCP."""
import os
import tempfile
import unittest
from unittest import mock

from videostudio import mcp_server, movimiento as mv
from videostudio.chat import api, conversacion
from videostudio.creador import autor, refinar
from videostudio.creador.tests.test_creador import GUION
from videostudio.movimiento import elementos as E

class _Chat:
    def __init__(self):
        self.msgs, self.evs = [], []

    def agregar(self, rol, texto, **k):
        self.msgs.append({"texto": texto, **k})

    def cargar(self):
        return {"mensajes": [{"rol": "usuario", "texto": "hazme un video"}]}

    def agregar_evento(self, texto, **k):
        self.evs.append(texto)


class ChatTest(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.c = _Chat()
        self.p = mock.Mock(id="p1", carpeta=t.name)
        self.p.ruta = lambda *x: os.path.join(t.name, *x)
        self.p.cuestionario = lambda: {}
        from videostudio.lienzo import maqueta
        q = mock.patch.object(maqueta, "crear", return_value={"codigo": "function toma(x,i,U){}", "imagen": b"jpg", "puntaje": 8.0, "problemas": []})
        self.mq = q.start()
        self.addCleanup(q.stop)
        from videostudio import aprobaciones
        for q in (mock.patch.object(aprobaciones, "hay_voz", return_value=True), mock.patch.object(api, "_en_hilo", lambda a, b, txt, fn: (fn(), api._trabajos.pop(a, None))), mock.patch.object(api, "_chat_de", lambda _p: self.c)):
            q.start()
            self.addCleanup(q.stop)

    def _accion(self, nombre, d):
        return api.acciones_extra(self.p, self.c, {"accion": nombre, nombre: d})

    def test_maqueta_se_autoriza_o_se_cambia_antes_de_animar(self):
        from videostudio import lienzo
        self._accion("guion", {**GUION, "direccion": {"tipo": "grafico"}})
        gid = self.c.msgs[-1]["guion"]["id"]
        with mock.patch.object(lienzo, "crear") as anima:
            self._accion("guion", {"aprobar": gid})                       # primero el mock-up, no la película
            anima.assert_not_called()
            self.assertTrue(self.c.msgs[-1]["foto"])
            self.assertIn('"maqueta":"' + gid, self.c.evs[-1])
            self._accion("guion", {"maqueta": gid, "cambios": "fondo azul"})
            self.assertEqual(self.mq.call_args.kwargs["cambios"], "fondo azul")
            anima.side_effect = RuntimeError("x")
            self._accion("guion", {"aprobar": gid})
            self.assertEqual(anima.call_args.kwargs["maqueta"], self.mq.return_value["codigo"])

    def test_pedido_se_refina_cambia_y_da_otra_idea(self):
        ref = {"brief": {}, "ideas": [{"idea": "eclipse de lattes"}, {"idea": "otra"}], "elegida": 0, "preguntas": [{"pregunta": "¿Horario?"}],
               "direccion": {}, "guion": {**GUION, "estilo": "geometrico", "direccion": {"tipo": "grafico", "paleta": ["#2B1437"], "motivo": "el círculo"}}}
        with mock.patch.object(refinar, "refinar", return_value=ref) as r:
            self.assertEqual(self._accion("guion", {"pedido": "2x1 en lattes"}), "guion")
            t = [m for m in self.c.msgs if m.get("guion")][-1]["guion"]
            self.assertEqual((t["paleta"], t["motivo"], t["otras"], t["preguntas"]), (["#2B1437"], "el círculo", ["otra"], ["¿Horario?"]))
            self._accion("guion", {"id": t["id"], "otra_idea": True, "cambios": "menos serio"})
            self.assertEqual(r.call_args.kwargs["descartar"], ["eclipse de lattes"])
            self.assertFalse(r.call_args.kwargs["personajes"])
            self.assertIn("2x1 en lattes", r.call_args.args[0])
        self.assertTrue(any(m.get("foto") for m in self.c.msgs))        # después del guion llega el mock-up
        with mock.patch.object(refinar, "cambiar", return_value={**GUION, "concepto": "versión más corta del eclipse"}):
            self._accion("guion", {"id": t["id"], "cambios": "más corto"})
        self.assertEqual([m for m in self.c.msgs if m.get("guion")][-1]["guion"]["concepto"], "versión más corta del eclipse")
        with mock.patch.object(refinar, "refinar", side_effect=RuntimeError("sin red")):
            self._accion("guion", {"pedido": "x"})
        self.assertEqual(self.c.msgs[-1]["evento"], "error")

    def test_lienzo_previa_y_cambios(self):
        from videostudio import lienzo
        self._accion("guion", {**GUION, "direccion": {"tipo": "grafico", "paleta": ["#112233"]}})
        gid = self.c.msgs[-1]["guion"]["id"]
        self.assertNotIn("[curious]", self.c.msgs[-1]["guion"]["escenas"][0]["voz"])
        hecho = {"codigo": "function cuadro(x,T,U){U.fondo(U.pal[0])}", "puntaje": 7.5, "problemas": ["2 s: más grande"], "aprobado": True}

        def crear(g, marca=None, recursos=None, base_dir=None, codigo=None, cambios=None, rondas=3, progreso=None, solo_musica=False, maqueta=None):
            self.assertEqual(g["direccion"]["tipo"], "grafico")
            hecho.update(pidio=(codigo, cambios), guion=g, solo=solo_musica, pieza=lienzo.pieza_de(g, hecho["codigo"], marca=marca))
            return hecho
        with mock.patch.object(lienzo, "crear", crear):
            self._accion("guion", {"aprobar": gid})                       # mock-up
            self.assertEqual(self._accion("guion", {"aprobar": gid}), "guion")
            pv = [m for m in self.c.msgs if m.get("previa")][-1]["previa"].rsplit("/", 1)[1]
            self.assertTrue(any('"cambiar":"' + pv in e for e in self.c.evs))
            self.assertEqual(self._accion("movimiento", {"cambiar": pv, "cambios": "el reloj más grande"}), "guion")
            self.assertFalse(hecho["solo"])
            pidio = hecho["pidio"]
            self._accion("movimiento", {"cambiar": pv, "cambios": "la música más tranquila", "solo_musica": True})
        self.assertEqual(pidio, (hecho["codigo"], "el reloj más grande"))
        self.assertTrue(hecho["solo"])
        self.assertEqual(len([m for m in self.c.msgs if m.get("previa")]), 3)

    def test_guion_malo_o_ajeno(self):
        self.assertIsNone(self._accion("guion", {"escenas": []}))
        self.assertEqual(self.c.msgs[-1]["evento"], "error")
        self._accion("guion", {"aprobar": "../../x"})
        self.assertEqual(self.c.msgs[-1]["evento"], "error")

    def test_elemento_nuevo_y_cambio(self):
        hoja = self.p.ruta("h.jpg")
        open(hoja, "wb").write(b"jpg")
        with mock.patch.object(autor, "crear", return_value={"ok": True, "ref": "usr.pinata@1", "nuevo": True, "puntaje": 8.4, "hoja": hoja}) as cr:
            self.assertEqual(self._accion("elemento", {"que": "piñata de estrella"}), "elemento")
            self.assertIn("usr.pinata@1", self.c.evs[-1])
            self.assertTrue(self.c.msgs[-1]["foto"])
            with mock.patch.object(E, "cargar", return_value={"id": "pinata", "descripcion": "piñata de estrella"}):
                self._accion("elemento", {"ref": "usr.pinata@1", "cambios": "con flecos rojos"})
            self.assertEqual(cr.call_args.kwargs["cambios"], "con flecos rojos")
        self._accion("elemento", {"que": "mira https://malo.com"})
        self.assertEqual(self.c.msgs[-1]["evento"], "error")

    def test_lo_que_no_queda_se_dice(self):
        with mock.patch.object(autor, "crear", return_value={"ok": False, "problemas": ["no se reconoce"], "hoja": None}):
            self._accion("elemento", {"que": "dragón"})
        self.assertIn("descr", self.c.msgs[-1]["texto"])
        self.assertIn("no se reconoce", self.c.evs[-1])

    def test_prompt_y_acciones(self):
        t = conversacion.sistema()
        for x in ('"pedido"', 'accion "guion"', 'accion "elemento"', '"aprobar"'):
            self.assertIn(x, t)
        self.assertNotIn("{{GUION}}", t)
        self.assertTrue({"guion", "elemento"} <= set(conversacion.ACCIONES) & set(conversacion._CREAN))


class McpTest(unittest.TestCase):
    def setUp(self):
        q = mock.patch.dict(os.environ, {"DEVEYES_JUEZ": ""})
        q.start()
        self.addCleanup(q.stop)

    def _llamar(self, nombre, **a):
        return mcp_server.manejar({"id": 1, "method": "tools/call", "params": {"name": nombre, "arguments": a}})["result"]

    def test_guion(self):
        self.assertIn("GUION PRIMERO", self._llamar("guia_de_guion")["content"][0]["text"])
        with mock.patch.object(E, "buscar", return_value=[{"ref": "de.banderines@1", "descripcion": "banderines", "parecido": 0.9}]):
            t = self._llamar("revisar_guion", guion=GUION)["content"][0]["text"]
        self.assertIn("de.banderines@1", t)

    def test_esquemas_para_gemini_y_formas_de_cada_cliente(self):
        def revisa(q, camino):
            if q.get("type") == "object" and camino.count("/") > 1:
                self.assertTrue(q.get("properties"), camino)                # Gemini rechaza objetos sin propiedades
            if q.get("type") == "array":
                self.assertTrue((q.get("items") or {}).get("type"), camino)
                revisa(q["items"], camino + "/[]")
            for k, v in (q.get("properties") or {}).items():
                self.assertIn("type", v, camino + "/" + k)
                revisa(v, camino + "/" + k)
        for n, (_d, e) in mcp_server.HERRAMIENTAS.items():
            revisa(e, n + "/")
            self.assertTrue(set(e["required"]) <= set(e["properties"]), n)
        import json
        e = mcp_server._entender({"guion": json.dumps({**GUION, "musica": '{"partitura":{"genero":"funk"}}'}), "archivos": [{"alias": "m", "ruta": "C:/a.glb"}, "C:/b.png"], "golpes": "[]"})
        self.assertEqual((e["guion"]["musica"]["partitura"]["genero"], e["archivos"], e["golpes"]), ("funk", {"m": "C:/a.glb", "archivo2": "C:/b.png"}, []))
        self.assertEqual(mcp_server._entender({"archivos": {"x": "C:/a.glb"}, "guion": GUION})["archivos"], {"x": "C:/a.glb"})
        with self.assertRaises(ValueError):
            mcp_server._entender({"guion": "{roto"})

    def test_mockup(self):
        from videostudio.lienzo import maqueta
        from videostudio import aprobaciones as A
        cod = "function toma(x, i, U) { U.fondo(U.pal[0]); }"
        mcp_server._maquetas.clear()
        with mock.patch.object(maqueta, "revisada", return_value=(b"jpg", [])), mock.patch.object(mcp_server, "_carpeta_muestras", return_value=tempfile.mkdtemp()), mock.patch.object(A, "hay_fish", return_value=False):
            self.assertIn("no ha autorizado el guion", self._llamar("ver_mockup", guion=GUION, codigo=cod)["content"][0]["text"])
            mcp_server._voces.clear()
            t = self._llamar("componer_musica", guion=GUION)["content"][0]["text"]
            self.assertIn("Get your API key", t)
            self.assertIn("fish.audio", t)
            self.assertIn("conectar_voz", self._llamar("guia_de_lienzo", guion=GUION)["content"][0]["text"])
            self.assertIn("ALTO", self._llamar("ver_mockup", guion=GUION, codigo=cod, respuesta_guion="sí", voz="sin_voz", ensenar=True)["content"][0]["text"])
            mcp_server._voces.clear()
        self.assertEqual(len(mcp_server._maquetas), 1)
        with mock.patch.object(maqueta, "revisada", return_value=(b"jpg", ["escena 1: «x» no se lee"])), mock.patch.object(mcp_server, "_carpeta_muestras", return_value=tempfile.mkdtemp()), mock.patch.object(A, "hay_fish", return_value=True), mock.patch.object(A, "hay_voz", return_value=True):
            r = self._llamar("ver_mockup", guion=GUION, codigo=cod, respuesta_guion="sí", ensenar=True)
            self.assertIn("escena 1: «x» no se lee", r["content"][0]["text"])
            self.assertEqual([c["type"] for c in r["content"]], ["text", "image"])
        self.assertTrue(self._llamar("ver_mockup", guion=GUION, codigo="function toma(){fetch('x')}")["isError"])
        self.assertIn("function toma", self._llamar("guia_de_lienzo", mockup=True)["content"][0]["text"])

    def test_pelicula(self):
        from videostudio import lienzo
        from videostudio import aprobaciones as A
        q = mock.patch.object(A, "hay_voz", return_value=True)
        q.start()
        self.addCleanup(q.stop)
        mcp_server._voces.clear()
        with mock.patch.object(lienzo, "revisar_cuadros", return_value=(b"jpg", ["2.0 s: «x» queda tapado"])), mock.patch.object(mv, "preparar_voz", return_value={"ok": True}) as pv, \
                mock.patch.object(mcp_server, "_carpeta_muestras", return_value=tempfile.mkdtemp()), mock.patch.object(mv, "renderizar", return_value={}) as rd:
            ej = open(os.path.join(lienzo.AQUI, "ejemplo.js"), encoding="utf-8").read()
            mcp_server._vistas.clear()
            mcp_server._vueltas.clear()
            self.assertIn("no se ha visto", self._llamar("crear_video", guion=GUION, codigo=ej)["content"][0]["text"])
            mcp_server._maquetas.clear()
            self.assertIn("no ha visto el mock-up", self._llamar("ver_pelicula", guion=GUION, codigo=ej)["content"][0]["text"])
            mcp_server._maquetas.add(mcp_server._que({"guion": GUION}))
            self.assertIn("no ha autorizado el mock-up", self._llamar("ver_pelicula", guion=GUION, codigo=ej)["content"][0]["text"])
            with mock.patch.object(mcp_server, "_juez", return_value={"nota": 5.0, "problemas": ["el cono está al revés"]}):
                self.assertIn("el cono está al revés", self._llamar("ver_pelicula", guion=GUION, codigo=ej, respuesta_mockup="me gusta")["content"][0]["text"])
            v = mcp_server._vistas[mcp_server._huella({"guion": GUION, "codigo": ej})]
            self.assertIn("no ha visto la vista previa", self._llamar("crear_video", guion=GUION, codigo=ej, respuesta_previa="dale")["content"][0]["text"])
            v["enseñada"] = True
            self.assertIn("no ha autorizado la vista previa", self._llamar("crear_video", guion=GUION, codigo=ej)["content"][0]["text"])
            self.assertIn("queda tapado", self._llamar("crear_video", guion=GUION, codigo=ej, respuesta_previa="dale")["content"][0]["text"])      # con defectos medidos no hay MP4
            v["medido"] = []
            self.assertIn("5.0 de 10", self._llamar("crear_video", guion=GUION, codigo=ej, respuesta_previa="dale")["content"][0]["text"])
            self.assertIn("no se ha visto", self._llamar("crear_video", guion=GUION, codigo=ej + "//otro")["content"][0]["text"])
            rd.assert_not_called()
            with mock.patch.object(mcp_server, "_nombre_archivo", return_value="x.mp4"), mock.patch("videostudio.lienzo.objetos.guardar_de", return_value=[]):
                self.assertFalse(self._llamar("crear_video", guion=GUION, codigo=ej, aceptada=True, respuesta_previa="dale")["isError"])
            rd.assert_called_once()
            self.assertIn("falta «guion»", self._llamar("ver_mockup", codigo="x")["content"][0]["text"])
            r = self._llamar("ver_pelicula", guion=GUION, codigo=open(os.path.join(lienzo.AQUI, "ejemplo.js"), encoding="utf-8").read(), ensenar=True, respuesta_mockup="va")
            self.assertFalse(r["isError"], r)
            self.assertEqual([c["type"] for c in r["content"]], ["text", "image"])
            self.assertNotIn("structuredContent", r)                     # el código no viaja a la página del cliente
            self.assertIn("VIDEO DE MUESTRA", r["content"][0]["text"])
            pv.return_value = {"ok": False, "aviso": "sin red"}
            self.assertIn("no se pudo generar", self._llamar("ver_pelicula", guion=GUION, codigo=ej, respuesta_mockup="va")["content"][0]["text"])
            pv.return_value = {"ok": True}
            self.assertTrue(self._llamar("ver_pelicula", guion=GUION, codigo="function cuadro(){fetch('x')}")["isError"])
        with mock.patch.object(mv, "preparar_voz"):
            self.assertIn("TIEMPOS REALES", self._llamar("guia_de_lienzo", guion=GUION)["content"][0]["text"])

    def test_dibujar(self):
        with mock.patch.object(E, "validar", return_value=[]), mock.patch.object(E, "previa_imagen", return_value=b"jpg"), \
                mock.patch.object(E, "medir", return_value={"ok": True}), mock.patch.object(E, "guardar", return_value="usr.x@1") as g:
            r = self._llamar("dibujar_elemento", dibujo={"a": 1})
            self.assertEqual([c["type"] for c in r["content"]], ["text", "image"])
            g.assert_not_called()
            self.assertIn("usr.x@1", self._llamar("dibujar_elemento", dibujo={"a": 1}, guardar=True)["content"][0]["text"])
        with mock.patch.object(E, "validar", return_value=["sin partes"]):
            r = self._llamar("dibujar_elemento", dibujo={"a": 1})
            self.assertTrue(r["isError"])
            self.assertIn("sin partes", r["content"][0]["text"])


if __name__ == "__main__":
    unittest.main()
