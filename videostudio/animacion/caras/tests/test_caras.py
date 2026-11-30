"""Pruebas de caras: visemas (frase con tiempos, blips = sonidos.py, JS = Python), parpadeo determinista, detección
en una foto de ejemplo y en el pixel art de Leo y Nico, tablas JS = Python, escena con caras y API.

    python -m unittest videostudio.animacion.caras.tests.test_caras
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest

from videostudio.animacion import sonidos as S
from videostudio.animacion.caras import deteccion as D
from videostudio.animacion.caras import escena as CE
from videostudio.animacion.caras import expresiones as X
from videostudio.animacion.caras import visemas as V

AQUI = os.path.dirname(os.path.abspath(__file__))
NODE = shutil.which("node")
ARNES = os.path.join(AQUI, "caras_node.mjs")
RIG_M = os.path.join(D.RAIZ, "assets", "rigs", "m-d40699", "rig.json")
RIG_N = os.path.join(D.RAIZ, "assets", "rigs", "n-0cb907", "rig.json")


def node(orden: str, args: dict):
    p = subprocess.run([NODE, ARNES, orden, json.dumps(args)], capture_output=True, text=True, encoding="utf-8",
                       timeout=120)
    if p.returncode:
        raise AssertionError(p.stderr[-2000:])
    return json.loads(p.stdout)


def foto_ejemplo(carpeta: str) -> str:
    from PIL import Image
    from skimage import data
    ruta = os.path.join(carpeta, "astronauta.png")
    Image.fromarray(data.astronaut()).save(ruta)
    return ruta


class TestVisemas(unittest.TestCase):
    def test_reglas_espanol(self):
        self.assertEqual(V.fonemas_palabra("vamos"), ["MBP", "A", "MBP", "O", "C"])     # la v es bilabial
        self.assertEqual(V.fonemas_palabra("hola"), ["O", "C", "A"])                    # h muda
        self.assertEqual(V.fonemas_palabra("queso"), ["C", "E", "C", "O"])              # qu + e
        self.assertEqual(V.fonemas_palabra("calle"), ["C", "A", "C", "E"])              # ll
        self.assertEqual(V.fonemas_palabra("fuego"), ["FV", "U", "E", "C", "O"])
        self.assertEqual(V.fonemas_palabra("hoy"), ["O", "E"])                          # y final = i

    def test_frase_con_tiempos(self):
        pal = [[0.10, 0.50, "Hola"], [0.55, 1.00, "mundo"], [1.60, 2.00, "feliz"]]
        v = V.visemas_palabras(pal)
        self.assertEqual(v[0], [0.1, "O"])
        self.assertEqual([x for _, x in v], ["O", "C", "A", "MBP", "U", "C", "O", "X", "FV", "E", "C", "E", "C", "X"])
        ts = [t for t, _ in v]
        self.assertEqual(ts, sorted(ts))
        self.assertIn([1.0, "X"], v)                        # pausa larga → boca cerrada
        self.assertNotIn(0.5, ts)                           # hueco corto entre palabras: no se cierra
        self.assertEqual(V.visema_en(v, 0.62), "MBP")
        self.assertEqual(V.visema_en(v, 1.3), "X")
        # API única
        self.assertEqual(V.visemas(palabras=pal), v)
        self.assertEqual(V.visemas(palabras=pal, inicio=2)[0], [2.1, "O"])

    def test_blips_mismo_conteo_que_sonidos(self):
        texto, cps, t0 = "¡Hola, N! ¿Vamos a la obra?", 15.0, 2.0
        v = V.visemas_blips(texto, cps, t0)
        ts = S.tiempos_letras(texto, cps, t0)
        golpes = [round(t, 3) for c, t in zip(texto, ts) if S.suena(c)]
        self.assertEqual(len(golpes), len(S.sintetizar_blips(texto, cps, S.timbre("M"))[1]))
        # cada cambio de boca cae exactamente en un blip (o en un cierre)
        for t, x in v:
            if x != "X":
                self.assertTrue(any(abs(t - g) < 1.5e-3 for g in golpes), (t, x))
        self.assertEqual(v[0][0], golpes[0])
        self.assertEqual(v[-1][1], "X")

    @unittest.skipUnless(NODE, "sin node")
    def test_blips_js_igual_python(self):
        for texto, cps, t0 in [("¡Hola, N! ¿Vamos a la obra?", 15, 2), ("Uy... eso me da miedo.", 21.7, 0.5),
                               ("Mañana empezamos el segundo piso.", 18, 7.25)]:
            py = V.visemas_blips(texto, cps, t0)
            js = node("blips", {"texto": texto, "cps": cps, "inicio": t0})
            self.assertEqual([x for _, x in py], [x for _, x in js])
            for (a, _), (b, _) in zip(py, js):
                self.assertAlmostEqual(a, b, delta=1.1e-3)

    def test_audio_con_texto(self):
        tmp = tempfile.mkdtemp()
        try:
            texto = "Hola amigos de la obra"
            x, _ = S.sintetizar_blips(texto, 12, S.timbre("N"))
            ruta = S.guardar_wav(x, os.path.join(tmp, "v.wav"))
            r = V.visemas_audio(ruta, texto=texto, whisper=False, inicio=1.0)
            self.assertEqual(r["metodo"], "texto+energia")
            self.assertTrue(r["voz"])
            vis = r["visemas"]
            self.assertGreater(len(vis), 8)
            self.assertEqual(vis[-1][1], "X")
            self.assertGreaterEqual(vis[0][0], 1.0)
            solo = V.visemas_audio(ruta, whisper=False)       # solo energía
            self.assertEqual(solo["metodo"], "energia")
            self.assertTrue(any(v != "X" for _, v in solo["visemas"]))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


@unittest.skipUnless(NODE, "sin node")
class TestJS(unittest.TestCase):
    def test_parpadeo_determinista(self):
        ts = [i * 0.05 for i in range(400)]
        a = node("parpadeo", {"semilla": 77, "ts": ts})
        b = node("parpadeo", {"semilla": 77, "ts": list(reversed(ts))})   # otro proceso, al revés
        self.assertEqual(a, list(reversed(b)))
        self.assertTrue(any(v < 0.2 for v in a), "debe parpadear en 20 s")
        self.assertTrue(all(0 <= v <= 1 for v in a))
        self.assertGreater(sum(v > 0.99 for v in a) / len(a), 0.85)      # casi siempre abiertos
        c = node("parpadeo", {"semilla": 78, "ts": ts})
        self.assertNotEqual(a, c)

    def test_tablas_iguales(self):
        t = node("tablas", {})
        self.assertEqual(t["formas"], V.FORMAS)
        self.assertEqual(t["expresiones"], json.loads(json.dumps(X.EXPRESIONES)))
        self.assertEqual(t["alias"], X.ALIAS)


class TestDeteccion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_foto_de_ejemplo(self):
        if not D.modelo_disponible():
            self.skipTest("sin modelo de MediaPipe")
        s = D.detectar(foto_ejemplo(self.tmp))
        self.assertEqual(s["formato"], "de-cara")
        self.assertEqual(s["estilo"], "foto")
        self.assertEqual(s["metodo"], "mediapipe")
        b, (o1, o2) = s["boca"], s["ojos"]
        # foto de 512×512: la boca de la astronauta cae hacia (223, 146) y los ojos arriba a cada lado
        self.assertTrue(195 < b["x"] < 255 and 125 < b["y"] < 170, b)
        self.assertTrue(25 < b["ancho"] < 70)
        self.assertLess(o1["x"], b["x"]); self.assertGreater(o2["x"], b["x"])
        self.assertLess(max(o1["y"], o2["y"]), b["y"] - 30)
        self.assertLess(s["cejas"][0]["y"], o1["y"])
        self.assertEqual(len(b["labio_sup"]), 11)
        self.assertTrue(s["parche"]["png"].startswith("data:image/png;base64,"))
        aj = D.ajustar(s, {"boca": {"x": b["x"] + 5}})
        self.assertTrue(aj["manual"]); self.assertAlmostEqual(aj["boca"]["x"], b["x"] + 5)

    def test_pixel_art_m_y_n(self):
        if not (os.path.isfile(RIG_M) and os.path.isfile(RIG_N)):
            self.skipTest("sin los rigs de ejemplo")
        for rig, (bx, by), metodo in [(RIG_M, (262, 214), None), (RIG_N, (240, 258), "heuristica")]:
            s = D.cara_para_rig(rig, guardar=False)
            self.assertEqual(s["estilo"], "pixel")
            self.assertGreater(s["bloque"], 4)
            self.assertLess(abs(s["boca"]["x"] - bx), 18, (rig, s["boca"]))
            self.assertLess(abs(s["boca"]["y"] - by), 14, (rig, s["boca"]))
            self.assertTrue(all(o["y"] < s["boca"]["y"] - 20 for o in s["ojos"]))
            if metodo:
                self.assertEqual(s["metodo"], metodo)

    def test_bloque(self):
        import numpy as np
        rng = np.random.default_rng(1)
        chico = rng.integers(0, 255, (40, 40, 3), dtype=np.uint8)
        grande = np.kron(chico, np.ones((7, 7, 1), np.uint8))
        a = np.dstack([grande, np.full(grande.shape[:2], 255, np.uint8)])
        self.assertAlmostEqual(D.bloque_px(a), 7, delta=0.3)


class TestEscena(unittest.TestCase):
    def test_expresiones(self):
        self.assertEqual(X.nombre("amor"), "enamorado")
        self.assertEqual(X.nombre("GRITO"), "enojado")
        e = X.expresion("feliz", 0.5)
        self.assertAlmostEqual(e["boca"]["curva"], 0.4)
        p = X.capa_emocion("triste")
        self.assertGreater(p["cabeza"], 0); self.assertLess(p["velocidad"], 1)
        tr = [{"desde": 1, "hasta": 3, "emocion": "feliz", "fundido": 0.5}]
        self.assertEqual(X.emocion_en(tr, 0.5), [("normal", 1.0)])
        self.assertAlmostEqual(dict(X.emocion_en(tr, 1.25))["feliz"], 0.5)
        self.assertAlmostEqual(dict(X.emocion_en(tr, 3.25))["feliz"], 0.5)

    @unittest.skipUnless(NODE, "sin node")
    def test_escena_con_caras(self):
        if not (os.path.isfile(RIG_M) and os.path.isfile(RIG_N)):
            self.skipTest("sin rigs de Leo y Nico")
        esc = {"formato": "deveyes/escena@1", "ancho": 1920, "alto": 1080, "semilla": 3, "actores": [
            {"id": "M", "tipo": "rig2d", "x": 500, "y": 950, "z": 10, "pivote": [0.52, 0.96], "params": {"rig": RIG_M, "alto": 560, "anim": "respirar"}},
            {"id": "N", "tipo": "rig2d", "x": 1400, "y": 950, "z": 11, "pivote": [0.52, 0.96], "params": {"rig": RIG_N, "alto": 560, "espejo": True, "anim": "respirar"}},
            {"id": "g1", "tipo": "globo", "params": {"texto": "¡Hola, amigo!", "desde": 1.0, "hasta": 3.0, "cps": 15, "objetivo": "M", "emocion": "feliz"}}]}
        ids = CE.agregar_caras(esc)
        self.assertEqual(ids, ["cara_M", "cara_N"])
        cm = next(a for a in esc["actores"] if a["id"] == "cara_M")
        self.assertEqual(cm["params"]["mirada"], {"a": "N"})
        self.assertEqual(cm["params"]["emociones"][0]["emocion"], "feliz")
        self.assertTrue(esc["actores"][0]["params"]["poses"])           # postura de la emoción
        tmp = tempfile.mkdtemp()
        try:
            ruta = os.path.join(tmp, "e.json")
            with open(ruta, "w", encoding="utf-8") as f:
                json.dump(esc, f)
            golpe = S.tiempos_letras("¡Hola, amigo!", 15, 1.0)[7]      # la "a" de amigo
            r = node("escena", {"archivo": ruta, "ts": [0.5, golpe + 0.03, 2.5]})
            self.assertEqual(r["errores"], [])
            a, b, c = (r["t"][k] for k in ("0.5", str(golpe + 0.03), "2.5"))
            self.assertEqual(a["cara_M"]["visema"], "X")
            self.assertNotEqual(b["cara_M"]["visema"], "X")               # habla con el blip
            self.assertGreater(b["cara_M"]["curva"], 0.3)                # feliz
            self.assertEqual(b["cara_N"]["visema"], "X")                 # N escucha
            self.assertGreater(b["cara_M"]["mirada"][0], 0.4)            # M mira a N (a su derecha)
            r2 = node("escena", {"archivo": ruta, "ts": [2.5, golpe + 0.03, 0.5]})
            self.assertEqual(r2["t"]["2.5"], c)                          # determinista en otro orden
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestAPI(unittest.TestCase):
    def test_router(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from videostudio.animacion.caras.api import router
        app = FastAPI(); app.include_router(router)
        c = TestClient(app)
        cat = c.get("/api/caras/catalogo").json()
        self.assertIn("enamorado", cat["expresiones"])
        self.assertEqual(len(cat["visemas"]), 9)
        v = c.post("/api/caras/visemas", json={"texto": "Hola", "blips": True, "cps": 12, "inicio": 1}).json()["visemas"]
        self.assertEqual(v, V.visemas_blips("Hola", 12, 1))
        self.assertEqual(c.get("/api/caras/rig/no-existe").status_code, 404)


if __name__ == "__main__":
    unittest.main()
