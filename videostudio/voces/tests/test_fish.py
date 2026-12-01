# -*- coding: utf-8 -*-
"""Pruebas del motor Fish Audio: python -m unittest videostudio.voces.tests.test_fish
Sin red: todo pasa por httpx.MockTransport. Perfil, caché, Ajustes y el archivo de respaldo son temporales (nunca se
lee el respaldo real). Comprueban la forma de la petición, el orden de la llave, que la llave no aparezca en
errores, registros, repr ni respuestas, los reintentos y la voz predeterminada del perfil."""
from __future__ import annotations

import io
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import traceback
import unittest

import numpy as np

TMP = tempfile.mkdtemp(prefix="deveyes_fish_test_")
RESPALDO = os.path.join(TMP, "otro", "tts.json")
os.environ["DEVEYES_PERFILES_DIR"] = os.path.join(TMP, "perfiles")
os.environ["DEVEYES_CACHE_VOCES"] = os.path.join(TMP, "cache")
os.environ["DEVEYES_CONFIG"] = os.path.join(TMP, "ajustes", "config.json")
os.environ["DEVEYES_FISH_RESPALDO"] = RESPALDO
os.environ.pop("DEVEYES_FISH_KEY", None)

import httpx  # noqa: E402

from videostudio import voces  # noqa: E402
from videostudio.voces import motores, perfil  # noqa: E402
from videostudio.voces.motores import fish as F  # noqa: E402
from videostudio.voces.util import FFMPEG, VocesError  # noqa: E402

LLAVE = "fk-SECRETA-0123456789abcdef0123"
VOZ = "0123456789abcdef0123456789abcdef"
EN_WINDOWS = sys.platform == "win32"


def senal(dur=1.0, sr=44100, f0=220.0):
    t = np.arange(int(dur * sr)) / sr
    x = sum(np.sin(2 * np.pi * k * f0 * t) / k for k in range(1, 8)) * (0.6 + 0.4 * np.sin(2 * np.pi * 4 * t))
    x *= np.minimum(1, np.minimum(t, t[::-1]) / 0.02)
    return (0.3 * x / np.max(np.abs(x))).astype(np.float32)


def wav_bytes(dur=1.0, sr=44100) -> bytes:
    import soundfile as sf
    b = io.BytesIO()
    sf.write(b, senal(dur, sr), sr, format="WAV", subtype="PCM_16")
    return b.getvalue()


def mp3_bytes(dur=1.0) -> bytes:
    p = subprocess.run([FFMPEG, "-hide_banner", "-v", "error", "-f", "lavfi", "-i", f"sine=frequency=330:duration={dur}",
                        "-ar", "44100", "-f", "mp3", "pipe:1"], capture_output=True)
    return p.stdout


def escribir_respaldo(llave: str | None):
    ruta = RESPALDO
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump({"fish_api_key": llave, "otra_cosa": "x"} if llave else {}, f)


class Servidor:
    """Fish falso: guarda cada petición y responde según `tts` y `modelos` (listas de respuestas o una fija)."""

    def __init__(self, tts=None, modelos=None):
        self.peticiones: list[httpx.Request] = []
        self.tts = tts if tts is not None else (lambda req: httpx.Response(200, content=wav_bytes(),
                                                                           headers={"content-type": "audio/wav"}))
        self.modelos = modelos if modelos is not None else (lambda req: httpx.Response(200, json={"total": 1, "items": [
            {"_id": "cuenta0123456789", "title": "Mi voz de la cuenta", "description": "propia", "languages": ["es"]}]}))

    def __call__(self, req: httpx.Request):
        self.peticiones.append(req)
        h = self.tts if req.url.path == "/v1/tts" else self.modelos if req.url.path == "/model" else None
        if h is None:
            return httpx.Response(404, json={"message": "no existe"})
        if isinstance(h, list):
            r = h.pop(0) if len(h) > 1 else h[0]
            if isinstance(r, Exception):
                raise r
            return r(req) if callable(r) else r
        return h(req)

    def usar(self):
        F.usar_transporte(httpx.MockTransport(self))
        return self


def tearDownModule():
    F.usar_transporte(None)
    shutil.rmtree(TMP, ignore_errors=True)


def tomas_generador():
    from videostudio.voces import tomas
    os.environ["DEVEYES_FISH_KEY"] = LLAVE
    try:
        return tomas.generador("narrador_fish")
    finally:
        os.environ.pop("DEVEYES_FISH_KEY")


class Base(unittest.TestCase):
    def setUp(self):
        self.esperas = []
        self._dormir = F._dormir
        F._dormir = self.esperas.append
        os.environ.pop("DEVEYES_FISH_KEY", None)
        os.environ["DEVEYES_FISH_RESPALDO"] = RESPALDO       # otras pruebas del mismo proceso pudieron cambiarlo
        escribir_respaldo(None)
        F.config_guardar(borrar_clave=True)
        try:
            os.remove(F._ruta_cfg())
        except OSError:
            pass
        F.config_guardar(voz_defecto=VOZ)

    def tearDown(self):
        F._dormir = self._dormir
        F.usar_transporte(None)
        os.environ.pop("DEVEYES_FISH_KEY", None)
        os.environ["DEVEYES_FISH_RESPALDO"] = RESPALDO
        F.config_guardar(borrar_clave=True)


class TestLlave(Base):
    def test_sin_llave_no_disponible(self):
        c = F.config()
        self.assertFalse(c["configurada"])
        self.assertIsNone(c["clave_de"])
        self.assertFalse(motores.motor("fish").disponible()["ok"])
        with self.assertRaises(VocesError):
            voces.voz("Hola.", {"motor": "fish"})
        self.assertEqual(perfil.narrador_defecto(), "narrador_estudio")

    @unittest.skipUnless(EN_WINDOWS, "DPAPI solo en Windows")
    def test_orden_ajustes_entorno_respaldo(self):
        srv = Servidor().usar()

        def usada():
            self.assertTrue(F.probar_clave()["ok"])
            return srv.peticiones[-1].headers["authorization"].split(" ", 1)[1]

        escribir_respaldo("fk-respaldo-0000000000000000")
        self.assertEqual(F.config()["clave_de"], "respaldo")
        self.assertEqual(usada(), "fk-respaldo-0000000000000000")
        os.environ["DEVEYES_FISH_KEY"] = "fk-entorno-11111111111111111"
        self.assertEqual(F.config()["clave_de"], "entorno")
        self.assertEqual(usada(), "fk-entorno-11111111111111111")
        F.config_guardar(clave=LLAVE)
        self.assertEqual(F.config()["clave_de"], "ajustes")
        self.assertEqual(usada(), LLAVE)
        with open(F._ruta_clave(), "rb") as fh:          # en disco va cifrada, no en claro
            self.assertNotIn(LLAVE.encode(), fh.read())
        F.config_guardar(clave="")                        # borrar la de Ajustes: vuelve la del entorno
        self.assertEqual(F.config()["clave_de"], "entorno")
        os.environ.pop("DEVEYES_FISH_KEY")
        self.assertEqual(F.config()["clave_de"], "respaldo")
        os.environ["DEVEYES_FISH_RESPALDO"] = ""             # sin respaldo
        self.assertFalse(F.config()["configurada"])

    def test_llave_invalida_no_se_guarda(self):
        with self.assertRaises(VocesError):
            F.config_guardar(clave="corta")
        with self.assertRaises(VocesError):
            F.config_guardar(clave="tiene espacios 0123456789abcdef")
        self.assertFalse(F.config()["configurada"])


class TestPeticion(Base):
    def setUp(self):
        super().setUp()
        os.environ["DEVEYES_FISH_KEY"] = LLAVE

    def test_forma_de_la_peticion(self):
        srv = Servidor().usar()
        r = voces.voz("¡Aguas, personaje sorpresa!", {"motor": "fish", "voz": "abcdef0123456789", "emocion": "shouting"})
        req = srv.peticiones[-1]
        self.assertEqual((req.method, req.url.path), ("POST", "/v1/tts"))
        self.assertEqual(req.headers["model"], "s2.1-pro-free")
        self.assertEqual(req.headers["authorization"], f"Bearer {LLAVE}")
        self.assertIn("application/json", req.headers["content-type"])
        cuerpo = json.loads(req.content)
        self.assertEqual(cuerpo["text"], "[shouting] ¡Aguas, personaje sorpresa!")
        self.assertEqual(cuerpo["reference_id"], "abcdef0123456789")
        self.assertEqual(cuerpo["format"], "wav")
        self.assertEqual(cuerpo["sample_rate"], 44100)
        self.assertEqual(cuerpo["latency"], "normal")
        self.assertTrue(cuerpo["normalize"])
        self.assertEqual(cuerpo["prosody"]["speed"], 1.0)
        self.assertEqual(cuerpo["prosody"]["volume"], 0)
        self.assertEqual(r["sr"], 48000)
        self.assertAlmostEqual(r["dur"], 1.0, delta=0.02)
        self.assertEqual(r["voz"]["motor"], "fish")

    def test_voz_del_perfil_y_velocidad(self):
        srv = Servidor().usar()
        voces.voz("Hola, esto es una prueba.", "narrador_fish")
        cuerpo = json.loads(srv.peticiones[-1].content)
        self.assertEqual(cuerpo["reference_id"], VOZ)
        self.assertEqual(cuerpo["prosody"]["speed"], 1.0)
        self.assertEqual(cuerpo["text"], "Hola, esto es una prueba.")     # neutral: sin etiqueta
        voces.voz("[curious] ¿Quién llega primero?", "narrador_fish", emocion="emocionado")
        self.assertEqual(json.loads(srv.peticiones[-1].content)["text"], "[curious] ¿Quién llega primero?")
        F.config_guardar(modelo="s2.1-pro")
        voces.voz("Otra frase distinta.", "narrador_fish")
        self.assertEqual(srv.peticiones[-1].headers["model"], "s2.1-pro")
        with self.assertRaises(VocesError):
            F.config_guardar(modelo="inventado")

    def test_mp3(self):
        datos = mp3_bytes(1.0)
        if not datos:
            self.skipTest("ffmpeg sin codificador MP3")
        Servidor(tts=lambda req: httpx.Response(200, content=datos)).usar()
        s = motores.motor("fish").sintetizar("Hola.", None, 1.1, opciones={"formato": "mp3"})
        self.assertEqual(s.sr, 48000)
        self.assertAlmostEqual(len(s.audio) / s.sr, 1.0, delta=0.08)

    def test_etiquetas(self):
        self.assertEqual(F.con_etiqueta("Hola", "emocionado"), "[excited] Hola")
        self.assertEqual(F.con_etiqueta("Hola", "neutral"), "Hola")
        self.assertEqual(F.con_etiqueta("Hola", "whispering"), "[whispering] Hola")
        self.assertEqual(F.con_etiqueta("[proud] Hola", "triste"), "[proud] Hola")
        self.assertEqual(F.con_etiqueta("Hola", "triste", etiqueta="confident"), "[confident] Hola")
        self.assertEqual(F.con_etiqueta("Hola", "<script>"), "Hola")

    def test_respuesta_que_no_es_audio(self):
        Servidor(tts=lambda req: httpx.Response(200, json={"message": "algo raro"})).usar()
        with self.assertRaises(VocesError):
            motores.motor("fish").sintetizar("Hola.", None)


class TestReintentos(Base):
    def setUp(self):
        super().setUp()
        os.environ["DEVEYES_FISH_KEY"] = LLAVE

    def test_429_y_5xx_se_reintentan(self):
        ok = lambda req: httpx.Response(200, content=wav_bytes(0.5))  # noqa: E731
        srv = Servidor(tts=[httpx.Response(429, json={"message": "lento"}), httpx.Response(503, text="ocupado"), ok]).usar()
        s = motores.motor("fish").sintetizar("Hola.", None)
        self.assertEqual(len(srv.peticiones), 3)
        self.assertEqual(self.esperas, [3.0, 6.0])
        self.assertGreater(len(s.audio), 1000)

    def test_se_rinde_tras_los_reintentos(self):
        srv = Servidor(tts=[httpx.Response(500, json={"message": "falla"})]).usar()
        with self.assertRaises(VocesError) as cm:
            motores.motor("fish").sintetizar("Hola.", None)
        self.assertEqual(len(srv.peticiones), F.REINTENTOS + 1)
        self.assertIn("500", str(cm.exception))

    def test_llave_o_saldo_no_se_reintentan(self):
        for codigo, palabra in ((401, "llave"), (402, "saldo")):
            srv = Servidor(tts=[httpx.Response(codigo, json={"message": "no"})]).usar()
            with self.assertRaises(VocesError) as cm:
                motores.motor("fish").sintetizar("Hola.", None)
            self.assertEqual(len(srv.peticiones), 1)
            self.assertIn(palabra, str(cm.exception))
        srv = Servidor(tts=[httpx.Response(400, json={"message": "texto malo"})]).usar()
        with self.assertRaises(VocesError):
            motores.motor("fish").sintetizar("Hola.", None)
        self.assertEqual(len(srv.peticiones), 1)

    def test_red_caida(self):
        srv = Servidor(tts=[httpx.ConnectError("sin red")]).usar()
        with self.assertRaises(VocesError) as cm:
            motores.motor("fish").sintetizar("Hola.", None)
        self.assertEqual(len(srv.peticiones), F.REINTENTOS + 1)
        self.assertIn("sin conexión", str(cm.exception))


class TestLlaveNoSeFiltra(Base):
    def test_ni_en_errores_ni_registros_ni_respuestas(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from videostudio.voces.api import FishCfg, router
        os.environ["DEVEYES_FISH_KEY"] = LLAVE
        textos = []

        class Junta(logging.Handler):
            def emit(self, rec):
                textos.append(self.format(rec))
        h = Junta(level=logging.DEBUG)
        raiz = logging.getLogger()
        nivel = raiz.level
        raiz.addHandler(h)
        raiz.setLevel(logging.DEBUG)
        try:
            eco = lambda req: httpx.Response(500, json={"message": f"llave {LLAVE} rechazada"})  # noqa: E731
            Servidor(tts=[eco], modelos=lambda req: httpx.Response(403, text=f"prohibido para {LLAVE}")).usar()
            with self.assertRaises(VocesError) as cm:
                motores.motor("fish").sintetizar("Hola.", None)
            e = cm.exception
            todo = [str(e), repr(e), "".join(traceback.format_exception(e)), repr(motores.motor("fish")),
                    json.dumps(F.config()), json.dumps(motores.motor("fish").describir()), json.dumps(F.probar_clave()),
                    json.dumps(motores.motor("fish").voces()), repr(FishCfg(clave=LLAVE)), str(FishCfg(clave=LLAVE))]
            app = FastAPI()
            app.include_router(router)
            c = TestClient(app)
            todo.append(c.get("/api/voces/fish").text)
            todo.append(c.post("/api/voces/fish", json={"modelo": "s2.1-pro-free", "probar": True}).text)
            todo.append(c.get("/api/voces/motores").text)
            todo.append(c.get("/api/voces/perfil").text)
            todo += textos
            for t in todo:
                self.assertNotIn(LLAVE, t)
            self.assertIn("***", str(e))                   # el eco de la llave se tapó
            self.assertIsNone(e.__cause__)
        finally:
            raiz.removeHandler(h)
            raiz.setLevel(nivel)


class TestVocesYPerfil(Base):
    def test_voces_de_fabrica_propias_y_cuenta(self):
        os.remove(F._ruta_cfg())
        self.assertEqual((F.config()["voces"], F.config()["voz_defecto"]), ([], None))      # ninguna viene puesta
        with self.assertRaises(VocesError):
            tomas_generador()
        F.config_guardar(voz_defecto=VOZ)
        F.config_guardar(voces=[{"nombre": "Formal", "reference_id": "formal0123456789", "descripcion": "dirección"}])
        self.assertEqual([v["de"] for v in F.config()["voces"]], ["propia"])
        with self.assertRaises(VocesError):
            F.config_guardar(voces=[{"nombre": "x", "reference_id": "no válido!"}])
        self.assertEqual(len(motores.motor("fish").voces()), 1)          # sin llave: solo la lista manual
        os.environ["DEVEYES_FISH_KEY"] = LLAVE
        srv = Servidor().usar()
        ids = [v["id"] for v in motores.motor("fish").voces()]
        self.assertEqual(ids, ["formal0123456789", "cuenta0123456789"])
        req = srv.peticiones[-1]
        self.assertEqual((req.url.path, req.url.params["self"], req.url.params["page_size"]), ("/model", "true", "50"))
        Servidor(modelos=lambda req: httpx.Response(500, json={})).usar()      # la cuenta falla: queda la manual
        self.assertEqual(len(motores.motor("fish").voces()), 1)
        self.assertEqual(motores.motor("fish").voz_defecto(), VOZ)

    def test_narrador_predeterminado(self):
        self.assertEqual(perfil.narrador_defecto(), "narrador_estudio")
        os.environ["DEVEYES_FISH_KEY"] = LLAVE
        self.assertEqual(perfil.narrador_defecto(), "narrador_fish")
        vs = voces.voces_del_perfil()
        self.assertEqual(vs[0]["id"], "narrador_fish")
        self.assertTrue(vs[0]["predeterminada"] and vs[0]["disponible"])
        self.assertIn("excited", vs[0]["descripcion"])
        self.assertEqual(sum(v["predeterminada"] for v in vs), 1)
        F.config_guardar(activo=False)
        self.assertEqual(perfil.narrador_defecto(), "narrador_estudio")
        self.assertFalse(next(v for v in voces.voces_del_perfil() if v["id"] == "narrador_fish")["disponible"])
        F.config_guardar(activo=True)
        perfil.borrar("narrador_fish")
        self.assertEqual(perfil.narrador_defecto(), "narrador_estudio")
        perfil.restaurar("narrador_fish")
        self.assertEqual(perfil.narrador_defecto(), "narrador_fish")

    def test_api(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from videostudio.voces.api import router
        app = FastAPI()
        app.include_router(router)
        c = TestClient(app)
        self.assertFalse(c.get("/api/voces/fish").json()["configurada"])
        Servidor().usar()
        if EN_WINDOWS:
            r = c.post("/api/voces/fish", json={"clave": LLAVE, "probar": True}).json()
            self.assertTrue(r["configurada"])
            self.assertEqual(r["clave_de"], "ajustes")
            self.assertTrue(r["prueba"]["ok"])
            self.assertEqual(c.get("/api/voces/perfil").json()["predeterminada"], "narrador_fish")
            r = c.post("/api/voces/fish", json={"borrar_clave": True}).json()
            self.assertFalse(r["configurada"])
        self.assertEqual(c.post("/api/voces/fish", json={"modelo": "inventado"}).status_code, 400)
        self.assertIn("fish", [m["id"] for m in c.get("/api/voces/motores").json()["motores"]])


if __name__ == "__main__":
    unittest.main()
