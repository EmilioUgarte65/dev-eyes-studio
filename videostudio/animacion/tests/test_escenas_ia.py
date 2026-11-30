# -*- coding: utf-8 -*-
"""Pruebas del compositor de escenas, el actor `globo`, los blips 8-bit y los SFX con archivo.

    python -m unittest videostudio.animacion.tests.test_escenas_ia
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest

import numpy as np

from videostudio.animacion import compositor as C
from videostudio.animacion import escena as E
from videostudio.animacion import sonidos as S

AQUI = os.path.dirname(os.path.abspath(__file__))
NODE = shutil.which("node")
ARNES = os.path.join(AQUI, "runtime_node.mjs")
ANIM = os.path.join(os.path.dirname(os.path.dirname(AQUI)), "app", "static", "anim")


def _png(ruta, w=320, h=180, color=(200, 120, 60, 255)):
    from PIL import Image
    Image.new("RGBA", (w, h), color).save(ruta)
    return ruta


def _node(esc, ts, tmp):
    ruta = os.path.join(tmp, "e.json")
    with open(ruta, "w", encoding="utf-8") as fh:
        json.dump(esc, fh)
    p = subprocess.run([NODE, ARNES, ruta, ",".join(map(str, ts))], capture_output=True, text=True, timeout=60)
    if p.returncode:
        raise AssertionError(p.stderr)
    return json.loads(p.stdout)


class TestCompositor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="deveyes_comp_")
        cls.fondo = _png(os.path.join(cls.tmp, "atardecer.png"))
        cls.medios = [{"alias": "img1", "tipo": "imagen", "rol": "fondo", "nota": "", "nombre": "atardecer.png",
                       "ruta": cls.fondo.replace("\\", "/")}]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _guion(self, **kw):
        g = {"preset": "romantica", "personajes": [{"id": "M", "lado": "izq"}, {"id": "N", "lado": "der"}],
             "dialogos": [["M", "Hola, N."], ["N", "¡Hola! ❤", "amor"], {"quien": "M", "texto": "¿Vamos?", "emocion": "susurro"}]}
        g.update(kw)
        return g

    def test_romantica_completa_y_reportes(self):
        r = C.componer(self._guion(), ancho=1080, alto=1920, dur=20, medios=self.medios,
                       carpeta=os.path.join(self.tmp, "esc"))
        esc, inf = r["escena"], r["informe"]
        self.assertEqual(E.validar(esc), [])
        tipos = {a["id"]: a["tipo"] for a in esc["actores"]}
        self.assertEqual(tipos["fondo"], "imagen")                  # rol fondo del proyecto
        self.assertEqual(tipos["M"], "silueta")                     # sin imagen: silueta + aviso
        self.assertTrue(any("«N»" in f for f in inf["faltantes"]))
        globos = [a for a in esc["actores"] if a["tipo"] == "globo"]
        self.assertEqual(len(globos), 3)
        self.assertEqual(globos[1]["params"]["emocion"], "amor")
        self.assertEqual(globos[0]["params"]["objetivo"], "M")
        for a, b in zip(globos, globos[1:]):                        # no se enciman
            self.assertLessEqual(a["params"]["hasta"], b["params"]["desde"])
        self.assertIn("corazones", tipos.values())
        self.assertTrue(esc["camara"]["keyframes"])                 # cámara romántica
        voces = [s for s in r["sonidos"] if s.get("tipo") == "voz"]
        self.assertEqual([v["t"] for v in voces], [round(g["params"]["desde"], 4) for g in globos])
        self.assertTrue(any("sfx_corazon" in s["archivo"] for s in r["sonidos"]))
        self.assertTrue(any(s.get("tipo") == "musica" for s in r["sonidos"]))
        for s in r["sonidos"]:
            self.assertTrue(os.path.isfile(s["archivo"]), s)

    def test_presets_de_escena(self):
        for p in C.PRESETS:
            r = C.componer(C.guion_ejemplo(p), ancho=1920, alto=1080, dur=14, carpeta=os.path.join(self.tmp, "p"))
            self.assertEqual(E.validar(r["escena"]), [], p)
            self.assertTrue(r["escena"]["actores"], p)

    def test_fondo_procedural_y_dialogos_acelerados(self):
        largos = [["M", "Este es un texto bastante largo para que no quepa en tan poco tiempo de escena."]] * 4
        r = C.componer({"personajes": ["M"], "dialogos": largos, "fondo": "noche", "musica": "ninguna"},
                       ancho=1920, alto=1080, dur=8, carpeta=os.path.join(self.tmp, "x"))
        self.assertEqual(r["escena"]["actores"][0]["tipo"], "fondo")
        self.assertTrue(any("más rápido" in a or "final" in a for a in r["informe"]["avisos"]))

    def test_expandir_plan_idempotente(self):
        carpeta = os.path.join(self.tmp, "proy")
        os.makedirs(carpeta, exist_ok=True)
        plan = {"proyecto": {"ancho": 1080, "alto": 1920, "duracion": 20},
                "overlays": [{"texto": "HOLA", "t_in": 0, "t_out": 1},
                             {"guion": self._guion(), "t_in": 2, "t_out": 20}],
                "sfx": [{"tipo": "boom", "t": 1}]}
        notas = C.expandir_plan(plan, carpeta, self.medios)
        o = plan["overlays"][1]
        self.assertTrue(o["escena"].startswith("escenas/g"))
        self.assertTrue(os.path.isfile(os.path.join(carpeta, o["escena"])))
        self.assertTrue(any("FALTA" in n for n in notas))
        n1 = len(plan["sfx"])
        self.assertEqual(plan["sfx"][0], {"tipo": "boom", "t": 1})
        self.assertTrue(all(s["t"] >= 2 for s in plan["sfx"][1:]))
        C.expandir_plan(plan, carpeta, self.medios)                   # segunda pasada: igual
        self.assertEqual(len(plan["sfx"]), n1)
        o["guion"]["dialogos"] = [["M", "Otro texto"]]
        C.expandir_plan(plan, carpeta, self.medios)                   # guion nuevo: sonidos reemplazados
        self.assertLess(len(plan["sfx"]), n1)
        # una escena editada a mano con el mismo hash se respeta
        with open(os.path.join(carpeta, o["escena"]), encoding="utf-8") as fh:
            e = json.load(fh)
        e["actores"][0]["x"] = 123
        o["escena"] = e
        C.expandir_plan(plan, carpeta, self.medios)
        self.assertEqual(o["escena"]["actores"][0]["x"], 123)

    def test_alias_y_rutas_en_escenas(self):
        esc = {"formato": E.FORMATO, "actores": [{"id": "l", "tipo": "imagen", "params": {"src": "logo"}},
                                                  {"id": "f", "tipo": "imagen", "params": {"src": "medios/f.png"}}]}
        C.normalizar_escena(esc, {"logo": "C:/x/logo.png"}, "C:/proy")
        self.assertEqual(esc["actores"][0]["params"]["src"], "C:/x/logo.png")
        self.assertEqual(esc["actores"][1]["params"]["src"], "C:/proy/medios/f.png")


class TestSonidos(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="deveyes_snd_")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_blips_alineados_con_las_letras(self):
        texto = "Hola, N... ¿vamos? ¡Sí!"
        cps = 14.0
        ruta, onsets = S.wav_blips(texto, cps, S.timbre("M", "grave"), self.tmp)
        ts = S.tiempos_letras(texto, cps)
        esperados = [(int(round(t * 1000)), c) for c, t in zip(texto, ts) if c.isalnum()]
        self.assertEqual(onsets, esperados)
        x = S.leer_wav(ruta)
        for ms, _ in onsets:                     # hay sonido justo en cada letra (±2 ms)
            i = int(ms * S.SR / 1000)
            self.assertGreater(np.max(np.abs(x[i:i + int(0.004 * S.SR)])), 0.05, ms)
        i0 = int((onsets[3][0] + 80) / 1000 * S.SR)    # tras "Hola" viene la pausa de la coma: silencio
        self.assertLess(np.max(np.abs(x[i0:i0 + int(0.08 * S.SR)])), 0.01)
        # pausas: la coma suma 0.16 s y los tres puntos 0.36 s una sola vez
        self.assertAlmostEqual(ts[5] - ts[4], 1 / cps + S.T_CORTA)
        self.assertAlmostEqual(ts[10] - ts[9], 1 / cps + S.T_LARGA)
        self.assertAlmostEqual(ts[9] - ts[8], 1 / cps)
        self.assertEqual(ruta, S.wav_blips(texto, cps, S.timbre("M", "grave"), self.tmp)[0])   # caché

    @unittest.skipUnless(NODE, "falta node")
    def test_tiempos_iguales_en_js_y_python(self):
        textos = ["Hola, N... ¿vamos?", "Te quiero ❤️!!", "Línea 1\nLínea 2: fin.", "a;b:c…d?!e"]
        mod = os.path.join(ANIM, "actores", "globo.js").replace("\\", "/")
        js = ("import {tiemposLetras} from 'file:///" + mod + "';"
              f"console.log(JSON.stringify({json.dumps(textos)}.map(t => tiemposLetras(t, 13.5, 2.25))));")
        p = subprocess.run([NODE, "--input-type=module", "-e", js], capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr)
        for t, tj in zip(textos, json.loads(p.stdout)):
            tp = S.tiempos_letras(t, 13.5, 2.25)
            self.assertEqual(len(tp), len(tj))
            for a, b in zip(tp, tj):
                self.assertEqual(int(round(a * 1000)), int(round(b * 1000)))
                self.assertAlmostEqual(a, b, places=9)

    def test_sfx_y_musica(self):
        for k in S.SFX:
            r, d = S.wav_sfx(k, self.tmp)
            self.assertGreater(d, 0.1, k)
            self.assertGreater(np.max(np.abs(S.leer_wav(r))), 0.1, k)
        self.assertEqual(S.nombre_sfx("amor"), "corazon")
        m = S.leer_wav(S.wav_musica(6, self.tmp, "romantica"))
        self.assertAlmostEqual(len(m) / S.SR, 6, places=1)


@unittest.skipUnless(NODE, "falta node")
class TestGloboNode(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="deveyes_globo_")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _esc(self, estilo, emocion):
        return {"formato": E.FORMATO, "ancho": 1080, "alto": 1920, "semilla": 3, "actores": [
            {"id": "M", "tipo": "silueta", "x": 300, "y": 1500, "params": {"alto": 500},
             "keyframes": [{"t": 0, "x": 300}, {"t": 4, "x": 700}]},
            {"id": "g", "tipo": "globo", "x": 300, "y": 900, "pivote": [0.5, 1], "t_in": 0.8, "t_out": 6,
             "params": {"texto": "¡Hola, N! Te quiero ❤", "desde": 1.0, "cps": 12, "estilo": estilo, "emocion": emocion,
                        "objetivo": "M", "nombre": "M"},
             "comportamientos": [{"tipo": "seguir", "objetivo": "M", "retardo": 0, "offset": [0, -560]}]}]}

    def test_globo_determinista_y_sigue(self):
        for estilo, emo in (("pixel", "amor"), ("comic", "grito"), ("elegante", "susurro"), ("comic", "normal")):
            esc = self._esc(estilo, emo)
            ts = [0.5, 1.2, 2.0, 3.3, 5.9]
            a = _node(esc, ts, self.tmp)
            self.assertEqual(a["errores"], [], estilo)
            b = _node(esc, list(reversed(ts)), self.tmp)
            ha = {x["t"]: x["hash"] for x in a["t"]}
            hb = {x["t"]: x["hash"] for x in b["t"]}
            self.assertEqual(ha, hb, estilo)                       # mismo t → mismos trazos, en cualquier orden
            self.assertEqual(len(set(ha.values())), len(ts), estilo)  # el texto avanza / cambia
            gx = [e for x in a["t"] for e in x["estado"] if e["id"] == "g"]
            self.assertGreater(gx[3]["x"], gx[1]["x"] + 100)       # el globo sigue al personaje

    def test_texto_parcial_por_tiempo(self):
        esc = self._esc("comic", "normal")
        r = _node(esc, [1.0 + 1 / 12 * 0.5, 1.0 + 1 / 12 * 1.5], self.tmp)
        self.assertLess(r["t"][0]["llamadas"], r["t"][1]["llamadas"])   # una letra más dibujada


class TestSfxArchivoEnMotor(unittest.TestCase):
    def test_plan_con_sfx_archivo(self):
        from videostudio.engine.audio import render_audio
        from videostudio.engine.cache import Cache
        from videostudio.engine.plan import PlanError, cargar_plan
        tmp = tempfile.mkdtemp(prefix="deveyes_sfxarch_")
        try:
            os.makedirs(os.path.join(tmp, "snd"))
            r, _ = S.wav_sfx("moneda", os.path.join(tmp, "snd"))
            rel = os.path.relpath(r, tmp).replace("\\", "/")
            plan = {"formato": "deveyes/plan@1", "proyecto": {"ancho": 320, "alto": 180, "fps": 30, "duracion": 3},
                    "fuentes": {"x": rel}, "timeline": [{"id": "g", "tomas": [{"negro": True, "dur": 3}]}],
                    "sfx": [{"archivo": rel, "t": 1.5, "volumen": 0.9}, {"tipo": "whoosh", "t": 0.2}]}
            ruta = os.path.join(tmp, "plan.json")
            with open(ruta, "w", encoding="utf-8") as fh:
                json.dump(plan, fh)
            p, _ = cargar_plan(ruta)
            self.assertTrue(p.sfx[0][0].startswith("@"))
            out, _ = render_audio(p, Cache(os.path.join(tmp, "cache")), log=lambda *a: None)
            # la mezcla sale en WAV flotante sin nivelar (modo «medido», docs/calidad.md §3) o en s16 (modo
            # dinámico): soundfile lee los dos
            import soundfile as sf
            y, sr = sf.read(out, dtype="float32", always_2d=True)
            x = y[:, 0]
            env = lambda a, b: float(np.max(np.abs(x[int(a * sr):int(b * sr)])))   # noqa: E731
            self.assertGreater(env(1.5, 1.6), 0.05)                 # la moneda suena en su tiempo exacto
            self.assertLess(env(0.9, 1.45), env(1.5, 1.6) * 0.2)    # y no antes
            plan["sfx"][0]["archivo"] = "snd/no_existe.wav"
            with open(ruta, "w", encoding="utf-8") as fh:
                json.dump(plan, fh)
            with self.assertRaises(PlanError):
                cargar_plan(ruta)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()


class TestFirmaYApariciones(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="deveyes_ap_")
        from PIL import Image, ImageDraw
        im = Image.new("RGBA", (300, 160), (0, 0, 0, 0))
        dr = ImageDraw.Draw(im)
        dr.ellipse((10, 10, 150, 150), fill=(30, 60, 200, 255), outline=(255, 255, 255, 255), width=6)
        dr.rectangle((170, 40, 290, 120), fill=(220, 40, 60, 255))
        cls.img = os.path.join(cls.tmp, "logo.png")
        im.save(cls.img)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_interpretar_firma(self):
        from videostudio.animacion import firma_estilo as FE
        op = FE.interpretar("firma rápida y elegante con rúbrica al final, tinta dorada, que brille la punta, "
                            "primero el apellido, con sonido de pluma")
        self.assertGreater(op["velocidad"], 1)
        self.assertTrue(op["rubrica"] and op["brillo"] and op["sonido"])
        self.assertEqual(op["orden"], "apellido_primero")
        self.assertIsNotNone(op["degradado"])
        self.assertEqual(op["grosor"], 1.0)                       # "al final" no es "trazo fino"
        self.assertEqual(FE.interpretar("trazo lento como pluma fuente, lápiz no")["pluma"], "fuente")
        self.assertEqual(FE.interpretar("marcador grueso sin subrayado")["subrayado"], False)

    def test_escena_firma_descrita(self):
        from videostudio.animacion import firma_estilo as FE
        r = FE.escena(texto="Ana Ruiz", descripcion="lenta, tinta azul, rúbrica, sello y sonido de pluma",
                      opciones={"color": "#FF0000"}, carpeta=self.tmp)
        self.assertEqual(E.validar(r["escena"]), [])
        ids = [a["id"] for a in r["escena"]["actores"]]
        for k in ("firma", "rubrica", "sello"):
            self.assertIn(k, ids)
        self.assertEqual(r["escena"]["actores"][0]["params"]["color"], "#FF0000")   # los controles mandan
        pluma = [s for s in r["sonidos"] if s["tipo"] == "pluma"][0]
        self.assertTrue(os.path.isfile(pluma["archivo"]))
        x = S.leer_wav(pluma["archivo"])
        self.assertLessEqual(len(x) / S.SR, r["dur"] + 0.5)          # suena mientras escribe
        rap = FE.escena(texto="Ana Ruiz", descripcion="muy rápida", carpeta=self.tmp)
        self.assertLess(rap["dur"], r["dur"])

    def test_apariciones_todos_los_estilos(self):
        from videostudio.animacion import aparicion as A
        self.assertEqual(A.interpretar("que se dibuje como en pizarrón y luego se coloree")["estilo"], "pizarron")
        self.assertEqual(A.interpretar("que se arme como rompecabezas, rápido")["estilo"], "rompecabezas")
        self.assertEqual(A.interpretar("barrido circular")["forma"], "circular")
        for est in A.ESTILOS:
            r = A.escena(self.img, est, ancho=640, alto=360, carpeta=self.tmp)
            self.assertEqual(E.validar(r["escena"]), [], est)
            self.assertEqual(r["info"]["estilo"], est)
        piz = A.escena(self.img, "pizarron", carpeta=self.tmp)
        self.assertTrue(piz["escena"]["actores"][1]["params"]["trazos"]["trazos"])   # contorno vectorizado

    @unittest.skipUnless(NODE, "falta node")
    def test_aparicion_determinista(self):
        from videostudio.animacion import aparicion as A
        acts = []
        for i, est in enumerate(["rompecabezas", "particulas", "pixel", "glitch", "sello", "barrido"]):
            a, _, _ = A.actores(self.img, est, x=200 + i * 250, y=300, ancho_img=200, inicio=0.2, dur=1.5,
                                carpeta=self.tmp, id_=f"a{i}")
            acts += a
        esc = {"formato": E.FORMATO, "ancho": 1920, "alto": 1080, "semilla": 2, "actores": acts}
        ts = [0.1, 0.6, 1.0, 2.0]
        a = _node(esc, ts, self.tmp)
        b = _node(esc, list(reversed(ts)), self.tmp)
        self.assertEqual(a["errores"], [])
        self.assertEqual({x["t"]: x["hash"] for x in a["t"]}, {x["t"]: x["hash"] for x in b["t"]})
