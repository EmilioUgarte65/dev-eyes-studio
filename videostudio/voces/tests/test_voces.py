# -*- coding: utf-8 -*-
"""Pruebas de voces: python -m unittest videostudio.voces.tests.test_voces
Usan un perfil y una caché temporales; ElevenLabs con transporte simulado (no gasta créditos). Las pruebas con los
modelos reales (Kokoro/Piper) se saltan si no están descargados."""
from __future__ import annotations

import base64
import datetime as dt
import json
import os
import shutil
import tempfile
import unittest

import numpy as np

TMP = tempfile.mkdtemp(prefix="deveyes_voces_test_")
os.environ["DEVEYES_PERFILES_DIR"] = os.path.join(TMP, "perfiles")
os.environ["DEVEYES_CACHE_VOCES"] = os.path.join(TMP, "cache")
os.environ["DEVEYES_VOCES_PRUEBA"] = "1"
os.environ["DEVEYES_FISH_RESPALDO"] = ""   # sin la llave real de Fish (~/.dexter/tts.json): pruebas herméticas
os.environ.pop("ELEVENLABS_API_KEY", None)

from videostudio import voces  # noqa: E402
from videostudio.voces import (clonacion, diseno, efectos, modelos, motores, perfil, plan as P,  # noqa: E402
                               procedencia, tiempos)
from videostudio.voces.motores import elevenlabs as EL  # noqa: E402
from videostudio.voces.util import SR, VocesError, escribir_wav, leer_metadatos, leer_wav  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
VOZ_PRUEBA = {"motor": "prueba", "voz": "grave"}


def senal_voz(dur=2.0, sr=SR, f0=140.0, semilla=0):
    """Señal parecida a voz: armónicos con vibrato + ruido, con sílabas (envolvente)."""
    t = np.arange(int(dur * sr)) / sr
    f = f0 * (1 + 0.03 * np.sin(2 * np.pi * 5 * t))
    fase = 2 * np.pi * np.cumsum(f) / sr
    x = sum(np.sin(k * fase) / k for k in range(1, 25))
    x += 0.05 * np.random.default_rng(semilla).standard_normal(len(t))
    env = (0.5 + 0.5 * np.sin(2 * np.pi * 3 * t)) ** 2
    return (0.3 * x * env / np.max(np.abs(x))).astype(np.float32)


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


class TestTiempos(unittest.TestCase):
    def test_fonemas_mismo_numero(self):
        fon = [("o", 0.0, 0.1), ("l", 0.1, 0.2), ("a", 0.2, 0.3), (" ", 0.3, 0.35), ("m", 0.35, 0.4), ("u", 0.4, 0.5)]
        p = tiempos.palabras_desde_fonemas("Hola mu", fon)
        self.assertEqual([x["texto"] for x in p], ["Hola", "mu"])
        self.assertAlmostEqual(p[1]["t0"], 0.35)

    def test_sigla_y_numero(self):
        # "TV" -> te ve (2 palabras habladas); "2026" -> dos mil veintiséis (3)
        g = lambda s, t0, n: [(c, t0 + i * 0.05, t0 + (i + 1) * 0.05) for i, c in enumerate(s)] + [(" ", t0 + n * 0.05, t0 + n * 0.05 + 0.02)]
        fon, t = [], 0.0
        for w in ["grupo", "te", "ve", "en", "dos", "mil", "veintiseis"]:
            fon += g(w, t, len(w))
            t += len(w) * 0.05 + 0.02
        p = tiempos.palabras_desde_fonemas("Grupo TV en 2026.", fon)
        self.assertEqual([x["texto"] for x in p], ["Grupo", "TV", "en", "2026."])
        self.assertLess(p[1]["t0"], p[1]["t1"])
        self.assertAlmostEqual(p[2]["t0"], fon[[f[0] for f in fon].index("e", 11)][1], places=2)
        self.assertTrue(all(a["t1"] <= b["t0"] + 1e-6 for a, b in zip(p, p[1:])))

    def test_caracteres_y_estimar_y_visemas(self):
        p = tiempos.palabras_desde_caracteres("ab cd", list("ab cd"), [0, .1, .2, .3, .4], [.1, .2, .3, .4, .5])
        self.assertEqual(p, [{"t0": 0, "t1": 0.2, "texto": "ab"}, {"t0": 0.3, "t1": 0.5, "texto": "cd"}])
        x = np.concatenate([senal_voz(0.5), np.zeros(SR // 2, np.float32), senal_voz(0.5)])
        p = tiempos.estimar("hola mundo", x, SR)
        self.assertEqual(len(p), 2)
        self.assertGreater(p[1]["t0"], 0.7)
        v = tiempos.visemas([{"t0": 0.0, "t1": 0.4, "texto": "mamá"}, {"t0": 0.8, "t1": 1.0, "texto": "sí"}])
        self.assertEqual(v[0]["v"], "MBP")
        self.assertIn("X", [x["v"] for x in v])
        self.assertTrue(set(x["v"] for x in v) <= set(tiempos.VISEMAS))


class TestEfectos(unittest.TestCase):
    def test_todos(self):
        x = senal_voz(1.0)
        for t in efectos.EFECTOS:
            y, f = efectos.aplicar(x, SR, [{"tipo": t}])
            self.assertTrue(np.isfinite(y).all(), t)
            self.assertGreater(float(np.sqrt(np.mean(y ** 2))), 1e-3, t)
            if t == "velocidad":
                self.assertAlmostEqual(f, 1 / 1.15, places=3)
                self.assertLess(len(y), len(x))
            else:
                self.assertEqual(f, 1.0)
                self.assertGreaterEqual(len(y), len(x) - SR // 20, t)

    def test_cadena_y_validacion(self):
        y, _ = efectos.aplicar(senal_voz(0.5), SR, "robot_8bit")
        self.assertGreater(len(y), 0)
        with self.assertRaises(VocesError):
            efectos.validar([{"tipo": "inexistente"}])

    def test_tono_sube_frecuencia(self):
        x = senal_voz(1.0, f0=150.0)
        y, _ = efectos.aplicar(x, SR, [{"tipo": "tono", "semitonos": 12, "formantes": "desplazar"}])
        def f0(s):
            s = s[SR // 4: SR // 4 + 8192]
            spec = np.abs(np.fft.rfft(s * np.hanning(len(s))))
            fr = np.fft.rfftfreq(len(s), 1 / SR)
            m = (fr > 80) & (fr < 500)
            return fr[m][np.argmax(spec[m])]
        self.assertAlmostEqual(f0(y) / f0(x), 2.0, delta=0.15)


class TestProcedencia(unittest.TestCase):
    def test_marca(self):
        x = senal_voz(2.0)
        y = procedencia.marcar(x, SR)
        y16 = np.round(y * 32767) / 32767
        self.assertTrue(procedencia.detectar_marca(y16, SR)["marcado"])
        self.assertFalse(procedencia.detectar_marca(x, SR)["marcado"])
        self.assertFalse(procedencia.detectar_marca(y16, SR, semilla=7)["marcado"])
        snr = 10 * np.log10(np.sum(x ** 2) / np.sum((y - x) ** 2))
        self.assertGreater(snr, 30)


class TestPerfil(unittest.TestCase):
    def test_predefinidas_y_edicion(self):
        ids = [v["id"] for v in perfil.listar()]
        for v in ("narrador_estudio", "m", "n"):
            self.assertIn(v, ids)
        self.assertEqual(perfil.voz_de_personaje("M")["id"], "m")
        perfil.guardar({**perfil.obtener("m"), "tono": -5}, "m")
        self.assertEqual(perfil.obtener("m")["tono"], -5)
        perfil.restaurar("m")
        self.assertEqual(perfil.obtener("m")["tono"], perfil.PREDEFINIDAS["m"]["tono"])
        v = perfil.guardar({"nombre": "Mi robot", "motor": "prueba", "voz": "aguda", "efectos": "robot_8bit"})
        self.assertEqual(v["id"], "mi_robot")
        self.assertEqual(v["efectos"][0]["tipo"], "robot")
        self.assertIn("mi_robot", [x["id"] for x in voces.voces_del_perfil()])
        perfil.borrar("mi_robot")
        with self.assertRaises(VocesError):
            perfil.obtener("mi_robot")
        with self.assertRaises(VocesError):
            perfil.guardar({"nombre": "x", "motor": "prueba", "origen": "clonada"}, "falsa")

    def test_cadenas_propias(self):
        perfil.guardar_cadena("Mi Eco", [{"tipo": "eco", "retardo_ms": 100}])
        self.assertTrue(perfil.cadenas()["mi_eco"]["propia"])
        self.assertEqual(perfil.resolver_cadena("mi_eco")[0]["tipo"], "eco")


class TestNucleo(unittest.TestCase):
    def test_voz_cache_y_procedencia(self):
        r = voces.voz("Hola mundo, esto es una prueba.", VOZ_PRUEBA, efectos=[{"tipo": "eco"}])
        self.assertFalse(r["desde_cache"])
        self.assertEqual(r["tiempos"], "fonemas")
        self.assertEqual([p["texto"] for p in r["palabras"]], ["Hola", "mundo,", "esto", "es", "una", "prueba."])
        x, sr = leer_wav(r["ruta"])
        self.assertEqual(sr, SR)
        self.assertAlmostEqual(len(x) / sr, r["dur"], places=2)
        self.assertTrue(procedencia.detectar_marca(r["ruta"])["marcado"])
        self.assertIn("Voz sintética", leer_metadatos(r["ruta"]).get("comment", ""))
        self.assertTrue(procedencia.ficha(r["ruta"])["sintetica"])
        self.assertTrue(r["subtitulos"] and "-->" in r["srt"])
        r2 = voces.voz("Hola mundo, esto es una prueba.", VOZ_PRUEBA, efectos=[{"tipo": "eco"}])
        self.assertTrue(r2["desde_cache"])
        self.assertEqual(r2["id"], r["id"])

    def test_velocidad_escala_tiempos_y_estilo(self):
        a = voces.voz("uno dos tres", VOZ_PRUEBA)
        b = voces.voz("uno dos tres", VOZ_PRUEBA, efectos=[{"tipo": "velocidad", "factor": 2.0}])
        self.assertAlmostEqual(b["palabras"][-1]["t1"], a["palabras"][-1]["t1"] / 2, delta=0.01)
        c = voces.voz("uno dos tres", VOZ_PRUEBA, emocion="triste")      # motor sin emoción: velocidad y tono
        self.assertGreater(c["dur"], a["dur"])
        self.assertEqual(c["efectos"][0]["tipo"], "tono")

    def test_dialogo(self):
        d = voces.dialogo([{"voz": VOZ_PRUEBA, "texto": "hola"}, {"voz": {"motor": "prueba", "voz": "aguda"}, "texto": "adiós"}])
        self.assertEqual(len(d["lineas"]), 2)
        self.assertGreater(d["lineas"][1]["en"], d["lineas"][0]["dur"])

    def test_errores(self):
        with self.assertRaises(VocesError):
            voces.voz("", VOZ_PRUEBA)
        with self.assertRaises(VocesError):
            voces.voz("hola", "no_existe")
        with self.assertRaises(VocesError):
            voces.voz("hola", {"motor": "elevenlabs", "voz": "x"})       # sin clave: desactivado


class TestDiseno(unittest.TestCase):
    def test_interpretar_y_disenar(self):
        p = diseno.interpretar("Una voz grave, lenta y con mucha energía de señor mayor")
        self.assertEqual(p, {"tono": "grave", "ritmo": "lento", "energia": "alta", "edad": "mayor", "genero": "hombre"})
        v = diseno.disenar({"tono": "agudo", "edad": "nino", "ritmo": "rapido"})
        self.assertEqual(v["origen"], "diseñada")
        self.assertGreater(v["tono"], 4)
        self.assertEqual(v["formantes"], "desplazar")
        self.assertAlmostEqual(sum(v["voz"]["mezcla"].values()), 1.0, places=2)
        self.assertEqual(diseno.disenar("voz grave")["voz"], diseno.disenar("voz grave")["voz"])   # determinista
        with self.assertRaises(VocesError):
            diseno.disenar({"tono": "ultra"})


class TestPlan(unittest.TestCase):
    def test_agregar_validar_quitar(self):
        r = voces.voz("Bienvenidos a la empresa.", VOZ_PRUEBA)
        plan = {"fuentes": {"A": "a.mp4"}, "timeline": [], "overlays": [{"id": "t1", "texto": "x"}]}
        info = P.agregar_a_plan(plan, r, en=2.5, subtitulos=True)
        self.assertFalse(plan["voz"]["sincronizada"])
        self.assertEqual(plan["voz"]["continua"][0]["en"], 2.5)
        self.assertTrue(info["overlays"] and info["overlays"][0]["t_in"] >= 2.5)
        import jsonschema
        with open(os.path.join(RAIZ, "videostudio", "schema", "plan.schema.json"), encoding="utf-8") as f:
            sch = json.load(f)
        voz_sch = sch["properties"]["voz"]
        jsonschema.validate(plan["voz"], {**voz_sch, "$defs": sch.get("$defs", {}), "definitions": sch.get("definitions", {})})
        self.assertEqual(P.locuciones(plan)[0]["id"], r["id"])
        self.assertEqual(P.quitar_de_plan(plan, r["id"]), 1)
        self.assertEqual(plan["voz"]["continua"], [])
        self.assertEqual([o["id"] for o in plan["overlays"]], ["t1"])


def _consent(**kw):
    m = os.path.join(TMP, "muestra.wav")
    escribir_wav(m, senal_voz(8.0), SR)
    base = dict(nombre="Ana Pérez", fecha=dt.date.today().isoformat(), alcance="Narración de videos internos de la empresa",
                registrado_por="Carlos", relacion="empleada", declaraciones={k: True for k in clonacion.DECLARACIONES},
                muestra=m)
    base.update(kw)
    return clonacion.registrar_consentimiento(**base)


class FalsoClon(motores.Motor):
    id = "chatterbox"
    nombre = "Chatterbox (falso)"
    capacidades = {"emocion": True, "mezcla": False, "clonacion": True, "diseno": False, "tiempos": False}

    def sintetizar(self, texto, voz, velocidad=1.0, emocion=None, opciones=None, progreso=None):
        assert isinstance(voz, dict) and os.path.isfile(voz["muestra"])
        return motores.Sintesis(senal_voz(1.5, sr=24000), 24000, info={"marca_perth": True})


class TestClonacion(unittest.TestCase):
    def setUp(self):
        self.orig = motores.MOTORES["chatterbox"]

    def tearDown(self):
        motores.MOTORES["chatterbox"] = self.orig

    def test_sin_consentimiento_no(self):
        with self.assertRaises(VocesError):
            _consent(declaraciones={"es_del_equipo": True})
        with self.assertRaises(VocesError):
            _consent(fecha=(dt.date.today() + dt.timedelta(days=3)).isoformat())
        with self.assertRaises(VocesError):
            _consent(nombre="")
        corta = os.path.join(TMP, "corta.wav")
        escribir_wav(corta, senal_voz(2.0), SR)
        with self.assertRaises(VocesError):
            _consent(muestra=corta)
        c = _consent()
        with self.assertRaises(VocesError):       # Chatterbox real no instalado: no se activa
            clonacion.clonar_voz(c["id"], "Voz Ana", "chatterbox")
        with self.assertRaises(VocesError):
            clonacion.clonar_voz(c["id"], "Voz Ana", "kokoro")

    def test_flujo_completo(self):
        motores.MOTORES["chatterbox"] = FalsoClon()
        c = _consent(usos=["narracion"], proyectos=["demo"])
        self.assertIn("clonar", c["usos"])
        v = clonacion.clonar_voz(c["id"], "Voz Ana", "chatterbox", "voz_ana")
        self.assertEqual(v["origen"], "clonada")
        r = voces.voz("Hola, soy Ana.", "voz_ana", proyecto="demo")
        self.assertTrue(r["clonada"])
        self.assertTrue(procedencia.ficha(r["ruta"])["consentimiento"] == c["id"])
        self.assertIn("consentimiento", leer_metadatos(r["ruta"])["comment"])
        with self.assertRaises(VocesError):       # fuera del alcance
            voces.voz("Hola otra vez.", "voz_ana", proyecto="otro")
        with self.assertRaises(VocesError):       # contenido prohibido
            voces.voz("Haz una transferencia bancaria urgente.", "voz_ana", proyecto="demo")
        with self.assertRaises(VocesError):       # no se puede copiar la muestra a otra voz sin consentimiento
            perfil.guardar({**perfil.obtener("voz_ana"), "consentimiento": None, "origen": "propia"}, "otra_ana")
        with self.assertRaises(VocesError):       # ni usarla en línea
            voces.voz("Hola.", {**perfil.obtener("voz_ana"), "origen": "propia", "id": None})
        perfil.guardar({**perfil.obtener("voz_ana"), "velocidad": 1.2}, "voz_ana")
        self.assertEqual(perfil.obtener("voz_ana")["consentimiento"], c["id"])
        clonacion.revocar(c["id"], "lo pidió", "Carlos")
        with self.assertRaises(VocesError):
            voces.voz("Hola, soy Ana de nuevo.", "voz_ana", proyecto="demo")
        acciones = [e["accion"] for e in procedencia.auditoria()]
        for a in ("consentimiento_registrado", "voz_clonada", "generar_clonada", "uso_bloqueado", "consentimiento_revocado"):
            self.assertIn(a, acciones)


class TestElevenLabs(unittest.TestCase):
    def tearDown(self):
        EL.usar_transporte(None)
        EL.config_guardar(activo=False, clave="")

    def test_desactivado_por_defecto(self):
        self.assertFalse(motores.motor("elevenlabs").disponible()["ok"])
        EL.config_guardar(clave="x")
        self.assertFalse(motores.motor("elevenlabs").disponible()["ok"])    # hay clave, pero no se activó
        self.assertNotIn("clave", EL.config_guardar())
        self.assertNotIn("_clave", EL.config_guardar())

    def test_mock(self):
        import httpx
        llamadas = []

        def h(req: httpx.Request):
            llamadas.append((req.method, req.url.path, req.headers.get("xi-api-key")))
            if req.url.path.endswith("/with-timestamps"):
                pcm = (senal_voz(1.0, sr=24000) * 32767).astype("<i2").tobytes()
                txt = json.loads(req.content)["text"]
                n = len(txt)
                return httpx.Response(200, json={"audio_base64": base64.b64encode(pcm).decode(), "alignment": {
                    "characters": list(txt), "character_start_times_seconds": [i / n for i in range(n)],
                    "character_end_times_seconds": [(i + 1) / n for i in range(n)]}})
            if req.url.path == "/v1/text-to-voice/design":
                return httpx.Response(200, json={"previews": [{"generated_voice_id": "g1", "audio_base_64": "AA=="}]})
            if req.url.path == "/v1/voices/add":
                return httpx.Response(200, json={"voice_id": "clon1"})
            return httpx.Response(404, json={})
        EL.usar_transporte(httpx.MockTransport(h))
        EL.config_guardar(activo=True, clave="sk-prueba")
        r = voces.voz("Hola desde la nube.", {"motor": "elevenlabs", "voz": "v123"})
        self.assertEqual(r["tiempos"], "caracteres")
        self.assertEqual([p["texto"] for p in r["palabras"]], ["Hola", "desde", "la", "nube."])
        self.assertEqual(llamadas[0][2], "sk-prueba")
        self.assertEqual(diseno.disenar_elevenlabs("voz grave de pirata")[0]["generated_voice_id"], "g1")
        c = _consent()
        v = clonacion.clonar_voz(c["id"], "Ana nube", "elevenlabs")
        self.assertEqual(v["voz"], "clon1")
        self.assertIn(("POST", "/v1/voices/add", "sk-prueba"), llamadas)


class TestAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from videostudio.voces.api import router
        app = FastAPI()
        app.include_router(router)
        cls.c = TestClient(app)

    def test_flujo(self):
        c = self.c
        m = c.get("/api/voces/motores").json()
        self.assertIn("kokoro", [x["id"] for x in m["motores"]])
        self.assertIn("kokoro", m["modelos"])
        r = c.post("/api/voces/decir", json={"texto": "hola panel", "voz": VOZ_PRUEBA}).json()
        a = c.get(r["url"])
        self.assertEqual(a.status_code, 200)
        self.assertEqual(a.content[:4], b"RIFF")
        self.assertEqual(c.get(f"/api/voces/locucion/{r['id']}").json()["texto"], "hola panel")
        self.assertEqual(c.get("/api/voces/audio/../../x.wav").status_code, 404)
        self.assertIn("narrador_estudio", [v["id"] for v in c.get("/api/voces/perfil/resumen").json()])
        self.assertEqual(c.post("/api/voces/decir", json={"texto": "x", "voz": "nada"}).status_code, 400)
        self.assertIn("robot", c.get("/api/voces/efectos").json()["efectos"])
        d = c.post("/api/voces/disenar", json={"descripcion": "voz aguda y rápida", "probar": None, "guardar": True,
                                               "id": "aguda_api"}).json()
        self.assertEqual(d["guardada"]["id"], "aguda_api")
        x = c.post("/api/voces/consentimientos", data={"nombre": "Ana", "fecha": "2026-01-01", "alcance": "videos",
                                                       "registrado_por": "C"},
                   files={"muestra": ("m.wav", b"RIFF0000", "audio/wav")})
        self.assertEqual(x.status_code, 400)         # faltan declaraciones
        self.assertFalse(c.get("/api/voces/elevenlabs").json()["activo"])

    def test_plan_proyecto(self):
        from videostudio.pipeline import proyecto as PR
        viejo = PR.PROYECTOS_DEFECTO
        PR.PROYECTOS_DEFECTO = os.path.join(TMP, "proyectos")
        try:
            p = PR.Proyecto.crear("Prueba voces", os.path.join(PR.PROYECTOS_DEFECTO, "prueba_voces"))
            p.guardar_version({"fuentes": {}, "timeline": []}, "generar")
            r = self.c.post("/api/voces/plan/prueba_voces/agregar",
                            json={"texto": "Hola plan", "voz": VOZ_PRUEBA, "en": 1.0, "subtitulos": True}).json()
            plan = p.plan()
            self.assertEqual(plan["voz"]["continua"][0]["_tts"]["id"], r["locucion"]["id"])
            self.assertTrue(plan["voz"]["continua"][0]["fuente"].startswith(p.ruta("media", "voces")))
            self.assertEqual(len(self.c.get("/api/voces/plan/prueba_voces").json()["locuciones"]), 1)
            self.assertEqual(self.c.delete(f"/api/voces/plan/prueba_voces/{r['locucion']['id']}").json()["quitadas"], 1)
        finally:
            PR.PROYECTOS_DEFECTO = viejo


@unittest.skipUnless(modelos.instalado("kokoro"), "modelo Kokoro no descargado")
class TestKokoroReal(unittest.TestCase):
    def test_kokoro(self):
        r = voces.voz("Hola, somos la empresa.", {"motor": "kokoro", "voz": "em_alex"})
        self.assertEqual(r["tiempos"], "fonemas")
        self.assertEqual(len(r["palabras"]), 4)
        self.assertTrue(all(a["t0"] < a["t1"] <= b["t0"] + 1e-6 for a, b in zip(r["palabras"], r["palabras"][1:])))
        self.assertLess(r["palabras"][-1]["t1"], r["dur"] + 0.01)


@unittest.skipUnless(modelos.instalado("piper_es_MX-ald-medium"), "voz Piper no descargada")
class TestPiperReal(unittest.TestCase):
    def test_piper(self):
        r = voces.voz("Hola desde México.", {"motor": "piper", "voz": "es_MX-ald-medium"})
        self.assertEqual([p["texto"] for p in r["palabras"]], ["Hola", "desde", "México."])
        self.assertEqual(r["tiempos"], "fonemas")


if __name__ == "__main__":
    unittest.main()
