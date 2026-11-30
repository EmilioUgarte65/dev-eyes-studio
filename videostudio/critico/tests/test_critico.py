# -*- coding: utf-8 -*-
"""Pruebas del crítico interno (paquete P). Sin red y sin tokens: medios sintéticos con lavfi, caras inyectadas
(`extra["caras"]`) y `llamar=` falsos. ~40-60 s.

    python -W ignore -m unittest videostudio.critico.tests.test_critico
"""
from __future__ import annotations

import copy
import json
import math
import os
import shutil
import struct
import subprocess
import tempfile
import unittest
import wave

from videostudio import critico
from videostudio.critico import chequeos as CH
from videostudio.critico import medir, parches as PA, visual as VI
from videostudio.critico.contexto import Contexto

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
W, H = 320, 568
CARA = [0.30, 0.30, 0.40, 0.20]          # cara fija (x, y, w, h normalizados): y 0.30-0.50


def _ff():
    from videostudio.engine import ffmpeg as ff
    return ff.FFMPEG


def _video(ruta: str, dur: float, *, negro: float = 0.0, fuente: str = "testsrc2", alterna: bool = False):
    """MP4 sintético W×H a 30 fps con tono suave: `negro` s de negro al inicio + `fuente` lavfi."""
    if alterna:   # estrobo: blanco/negro cada cuadro
        v = f"color=white:s={W}x{H}:r=30:d={dur},geq=lum='if(mod(N,2),16,235)':cb=128:cr=128"
    elif fuente == "mandelbrot":     # zoom continuo: «cámara» que se mueve todo el tiempo
        v = f"mandelbrot=s={W}x{H}:r=30:end_scale=0.05,trim=duration={dur - negro}"
    elif fuente == "color":
        v = f"color=c=0xE0E0E0:s={W}x{H}:r=30:d={dur - negro}"
    else:
        v = f"{fuente}=s={W}x{H}:r=30:d={dur - negro}"
    cmd = [_ff(), "-hide_banner", "-v", "error", "-y"]
    if negro > 0 and not alterna:
        cmd += ["-f", "lavfi", "-i", f"color=black:s={W}x{H}:r=30:d={negro}", "-f", "lavfi", "-i", v,
                "-f", "lavfi", "-i", f"sine=frequency=330:d={dur}:sample_rate=48000",
                "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v]", "-map", "[v]", "-map", "2:a"]
    else:
        cmd += ["-f", "lavfi", "-i", v, "-f", "lavfi", "-i", f"sine=frequency=330:d={dur}:sample_rate=48000",
                "-map", "0:v", "-map", "1:a"]
    cmd += ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k",
            "-shortest", ruta]
    subprocess.run(cmd, check=True, capture_output=True, creationflags=_NO_WINDOW)
    return ruta


def _ding(ruta: str):
    sr = 16000
    with wave.open(ruta, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(b"".join(struct.pack("<h", int(9000 * math.exp(-4 * n / sr) * math.sin(2 * math.pi * 1760 * n / sr)))
                               for n in range(int(0.6 * sr))))


def _logo(ruta: str, w: int = 60, h: int = 24):
    from PIL import Image
    Image.new("RGBA", (w, h), (220, 30, 40, 255)).save(ruta)


def _plan_malo() -> dict:
    """Texto sobre la cara, logo agrandado, campanita final, fundido desde negro, 6 s cuando se pidieron 4."""
    return {
        "formato": "deveyes/plan@1", "titulo": "malo",
        "proyecto": {"ancho": W, "alto": H, "fps": 30, "plataforma": "reels", "fundido_entrada": 1.0},
        "fuentes": {"A": "media/base.mp4", "logo": "media/logo.png"},
        "timeline": [{"id": "g0", "tomas": [{"fuente": "A", "inicio": 0, "dur": 2.0}]},
                     {"id": "g1", "tomas": [{"fuente": "A", "inicio": 0, "dur": 2.0, "zoom": [1.0, 1.04]}]},
                     {"id": "g2", "tomas": [{"fuente": "A", "inicio": 0, "dur": 2.0}]}],
        "overlays": [{"texto": "¿YA VISTE LO NUEVO?", "estilo": "titulo", "pos": int(0.40 * H), "t_in": 0.4,
                      "t_out": 1.9, "anim": "punch"},
                     {"imagen": "logo", "pos": "abajo", "t_in": 4.5, "t_out": "fin", "ancho": 200}],
        "sfx": [{"tipo": "golpe", "t": 0.4}, {"archivo": "media/ding.wav", "t": 5.4}],
        "critico": {"vueltas": 2, "umbral": 8.0, "duracion_objetivo": 4.0, "tipo": "anuncio"},
    }


def _render_falso(carpeta: str, plan: dict, salida: str):
    """«Render» sintético que respeta lo que el crítico mide: duración = timeline, negro si hay fundido de entrada."""
    total = sum(float(t["dur"]) * (len(t["serie"]) if "serie" in t else 1)
                for g in plan["timeline"] for t in g["tomas"])
    negro = 0.4 if (plan.get("proyecto") or {}).get("fundido_entrada") else 0.0
    _video(salida, total, negro=negro)


class _ProyFalso:
    def __init__(self, carpeta, plan):
        self.carpeta = carpeta
        self._plan = plan
        self.versiones = []

    def plan(self):
        return copy.deepcopy(self._plan)

    def salida(self, preview):
        return os.path.join(self.carpeta, "salidas", "preview.mp4" if preview else "final.mp4")

    def cuestionario(self):
        return {}

    def guardar_version(self, plan, accion, **meta):
        self._plan = plan
        self.versiones.append(accion)
        with open(os.path.join(self.carpeta, "plan.json"), "w", encoding="utf-8") as fh:
            json.dump(plan, fh, ensure_ascii=False)


def _llamar_falso(registro: list, respuesta: dict | None = None):
    def llamar(prompt, adjuntos, schema, **kw):
        registro.append({"prompt": prompt, "adjuntos": list(adjuntos)})
        r = respuesta or {"criterios": {c: 8.5 for c in ("gancho", "energia", "camara", "luz_color", "texto",
                                                          "composicion", "marca_cierre", "referencia")},
                          "problemas": [], "resumen": "bien"}
        return {"json": r, "modelo": "falso", "costo_usd": 0.0,
                "uso": {"entrada": 3000, "salida": 400, "cache_lectura": 0, "cache_escritura": 0}}
    return llamar


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="deveyes_critico_")
        cls.proy = os.path.join(cls.tmp, "proy")
        os.makedirs(os.path.join(cls.proy, "media"))
        os.makedirs(os.path.join(cls.proy, "salidas"))
        _video(os.path.join(cls.proy, "media", "base.mp4"), 3.2)
        _logo(os.path.join(cls.proy, "media", "logo.png"))
        _ding(os.path.join(cls.proy, "media", "ding.wav"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def extra(self, **kw):
        caras = [{"t": round(k / 3, 3), "cajas": [CARA]} for k in range(0, 40)]
        d = {"caras": caras, "preview": True, "cuestionario": {}}
        d.update(kw)
        return d


# ====================================================================== validar
class TestValidar(unittest.TestCase):
    def test_validar(self):
        self.assertEqual(critico.validar(None), [])
        self.assertEqual(critico.validar({"vueltas": 2, "umbral": 8.0, "visual": True}), [])
        self.assertTrue(critico.validar("x"))
        self.assertTrue(critico.validar({"vueltas": 9}))
        self.assertTrue(critico.validar({"umbral": "alto"}))
        self.assertTrue(critico.validar({"visual": 1}))
        self.assertTrue(critico.validar({"otra": 1}))
        self.assertEqual(critico.validar({"_nota": "ok", "duracion_objetivo": 15, "tipo": "teaser"}), [])


# ====================================================================== medidas de imagen
class TestMedir(Base):
    def test_plano_contra_movido(self):
        quieto = _video(os.path.join(self.tmp, "quieto.mp4"), 4, fuente="color")
        movido = _video(os.path.join(self.tmp, "movido.mp4"), 4, fuente="mandelbrot")
        mq, mm = medir.analizar(quieto), medir.analizar(movido)
        self.assertLess(mq["energia"]["indice"], CH.PLANO_INDICE)
        self.assertGreater(mm["energia"]["indice"], mq["energia"]["indice"] + 1.0)
        self.assertTrue(mq["quietos"], "el video de un solo color debe tener tramos quietos")
        ctx = Contexto.desde(None, {}, quieto, dur_video=4.0)
        r = CH.plano(ctx, mq)
        self.assertFalse(r[0]["ok"])
        self.assertEqual(r[0]["gravedad"], "media")

    def test_negro_y_parpadeo(self):
        v = _video(os.path.join(self.tmp, "negro.mp4"), 3, negro=0.5)
        m = medir.analizar(v)
        self.assertAlmostEqual(m["negro_inicial"], 0.5, delta=0.07)
        e = _video(os.path.join(self.tmp, "estrobo.mp4"), 1.5, alterna=True)
        p = medir.analizar(e)["parpadeo_lista"]
        self.assertTrue(p, "un estrobo blanco/negro debe salir como parpadeo")
        # un flash a propósito (luz/flashes del plan) no cuenta
        self.assertFalse(medir.parpadeo(medir.luma_por_cuadro(e)[0], 30.0, excluir=[(0.0, 2.0)]))

    def test_ajuste_camara(self):
        import numpy as np
        h, w = 40, 60
        yy, xx = np.mgrid[0:h, 0:w].astype(float)
        xs, ys = xx - (w - 1) / 2, yy - (h - 1) / 2
        flujo = np.stack([0.02 * xs + 1.5, 0.02 * ys - 0.5], axis=-1)
        tx, ty, s, r, res = medir._ajuste_camara(flujo, xs, ys)
        self.assertAlmostEqual(tx, 1.5, places=3)
        self.assertAlmostEqual(ty, -0.5, places=3)
        self.assertAlmostEqual(s, 0.02, places=4)
        self.assertLess(res, 1e-6)


# ====================================================================== chequeos sueltos
class TestChequeos(unittest.TestCase):
    def ctx(self, **kw):
        c = Contexto()
        c.W, c.H, c.dur_video, c.total = W, H, 10.0, 10.0
        c._caras = [(k / 3, [CARA]) for k in range(0, 33)]
        for k, v in kw.items():
            setattr(c, k, v)
        return c

    def test_texto_sobre_cara(self):
        c = self.ctx(cajas=[{"t0": 1.0, "t1": 3.0, "caja": [0.1, 0.35, 0.8, 0.1], "tipo": "texto", "texto": "HOLA",
                             "ref": "/overlays/0", "plano": "texto"},
                            {"t0": 4.0, "t1": 6.0, "caja": [0.1, 0.75, 0.8, 0.1], "tipo": "texto", "texto": "BIEN",
                             "ref": "/overlays/1", "plano": "texto"}])
        r = CH.texto_sobre_cara(c)
        self.assertEqual(len(r), 1)
        self.assertEqual(r[0]["gravedad"], "grave")
        self.assertEqual(r[0]["datos"]["ref"], "/overlays/0")
        self.assertGreaterEqual(r[0]["t"][0], 1.0)
        self.assertLessEqual(r[0]["t"][1], 3.0)

    def test_detras_persona_no_cuenta(self):
        c = self.ctx(cajas=[{"t0": 1.0, "t1": 3.0, "caja": [0.1, 0.35, 0.8, 0.1], "tipo": "texto",
                             "ref": "/graficos/0", "plano": "detras_persona"}])
        self.assertTrue(CH.texto_sobre_cara(c)[0]["ok"])

    def test_logo_y_campanitas_y_duracion(self):
        c = self.ctx(cajas=[{"t0": 8, "t1": 10, "caja": [0.2, 0.7, 0.6, 0.1], "tipo": "logo", "ref": "/overlays/2",
                             "nativo": [150, 60], "mostrado": [600, 240]}],
                     sonidos=[{"t": 2.0, "nombre": "golpe", "ref": "/sfx/0"},
                              {"t": 8.5, "nombre": "campanita.wav", "ref": "/sfx/1"},
                              {"t": 9.0, "nombre": "check", "ref": "/sfx/2"}],
                     duracion_objetivo=6.0, tipo="teaser")
        lg = CH.logo_agrandado(c)[0]
        self.assertEqual((lg["ok"], lg["gravedad"]), (False, "grave"))
        self.assertAlmostEqual(lg["datos"]["ratio"], 4.0)
        cf = CH.campanitas_final(c)[0]
        self.assertFalse(cf["ok"])
        self.assertEqual(cf["datos"]["refs"], ["/sfx/1"])          # el «check» del cierre sí está permitido (R62)
        d = CH.duracion(c)[0]
        self.assertEqual((d["ok"], d["gravedad"]), (False, "grave"))
        c.duracion_objetivo = 10.1
        self.assertTrue(CH.duracion(c)[0]["ok"])
        c.tipo, c.duracion_objetivo = "entrevista", 3.0
        self.assertTrue(CH.duracion(c)[0]["ok"])                   # R2: la entrevista va completa

    def test_huecos_con_voz(self):
        c = self.ctx(voz=[(0.0, 2.0), (4.5, 6.0)], voz_fuente="plan")
        r = CH.huecos(c, {"quietos": [(1.0, 4.4), (6.1, 6.6)]})
        self.assertEqual(len(r), 1)
        self.assertEqual(r[0]["t"], [2.05, 4.4])
        # sin saber dónde hay voz y con música sonando: no es hueco
        c2 = self.ctx()
        self.assertTrue(CH.huecos(c2, {"quietos": [(1.0, 4.4)]}, rms=[-20.0] * 300)[0]["ok"])
        self.assertFalse(CH.huecos(c2, {"quietos": [(1.0, 4.4)]}, rms=[-60.0] * 300)[0]["ok"])

    def test_voz_sobre_resto(self):
        c = self.ctx(audio_pro={"voz_sobre_resto_db_min": 4.0, "p05": 7.5, "palabras_bajo_umbral": [3, 9]})
        self.assertEqual(CH.voz_sobre_resto(c)[0]["gravedad"], "grave")
        c.audio_pro = {"voz_sobre_resto_db_min": 11.0, "p05": 12.0, "palabras_bajo_umbral": []}
        self.assertTrue(CH.voz_sobre_resto(c)[0]["ok"])

    def test_puntaje(self):
        lista = [{"ok": False, "gravedad": "grave"}, {"ok": False, "gravedad": "media"},
                 {"ok": False, "gravedad": "leve"}, {"ok": True, "gravedad": None}]
        self.assertEqual(CH.puntaje(lista), 6.2)


# ====================================================================== parches
class TestParches(unittest.TestCase):
    def test_mapa_recorte(self):
        f = PA.mapa_recorte([(2.0, 3.0), (5.0, 6.0)])
        self.assertEqual([f(1), f(2.5), f(4), f(7)], [1, 2.0, 3, 5])

    def test_recortar_y_negro(self):
        from videostudio.brain.planificador import aplicar_patch
        plan = {"proyecto": {"ancho": W, "alto": H, "duracion": 12.0},
                "timeline": [{"id": "n", "tomas": [{"negro": True, "dur": 1.0}]},
                             {"id": "a", "tomas": [{"fuente": "A", "dur": 4.0}, {"fuente": "A", "dur": 3.0}]},
                             {"id": "b", "transicion": "fade", "tomas": [{"fuente": "A", "dur": 4.0}]}],
                "overlays": [{"texto": "X", "t_in": 9.0, "t_out": 11.5}],
                "sfx": [{"tipo": "golpe", "t": 10.0}, {"tipo": "boom", "t": 0.5}]}
        ctx = Contexto.desde(None, plan, None, extra={"preview": True})
        self.assertEqual(ctx.total, 12.0)
        ops = PA.recortar(ctx, 3.0)
        nuevo = aplicar_patch(plan, ops)
        total = sum(t["dur"] for g in nuevo["timeline"] for t in g["tomas"])
        self.assertAlmostEqual(total, 9.0, places=3)
        self.assertAlmostEqual(nuevo["proyecto"]["duracion"], 9.0, places=3)
        self.assertAlmostEqual(nuevo["overlays"][0]["t_out"], 8.5, places=3)
        self.assertAlmostEqual(nuevo["sfx"][0]["t"], 7.0, places=3)
        # negro inicial grave → se quita la toma negra (y el fundido); lo demás se recorre 1 s
        lista = [{"id": "negro_inicial", "ok": False, "gravedad": "grave", "t": [0, 1.0]}]
        grupos = PA.para_chequeos(ctx, lista)
        self.assertEqual(grupos[-1]["chequeo"], "negro_inicial")
        p2, acept, rech = PA.aplicar_validado(plan, grupos, None, validar=lambda p: [])
        self.assertFalse(rech)
        self.assertEqual(p2["timeline"][0]["id"], "a")
        self.assertNotIn("transicion", p2["timeline"][0])
        self.assertAlmostEqual(p2["sfx"][1]["t"], 0.0, places=3)
        self.assertAlmostEqual(p2["overlays"][0]["t_in"], 8.0, places=3)

    def test_filtrar_visuales(self):
        problemas = [{"tipo": "gancho", "sugerencia": "x", "parche": [
            {"op": "replace", "path": "/overlays/0/t_in", "value": 0},
            {"op": "replace", "path": "/fuentes/A", "value": "otro.mp4"},       # prohibido: fuentes
            {"op": "remove", "path": "/overlays/3"},                              # prohibido: mueve índices
            {"op": "add", "path": "/voz/continua/0", "value": {}}]}]              # prohibido: voz (cuesta dinero)
        grupos, fuera = PA.filtrar_visuales(problemas)
        self.assertEqual(len(grupos), 1)
        self.assertEqual(grupos[0]["ops"], [{"op": "replace", "path": "/overlays/0/t_in", "value": 0}])
        self.assertEqual(len(fuera), 3)

    def test_aplicar_validado_descarta_lo_que_rompe(self):
        plan = {"a": 1, "lista": [1, 2]}
        grupos = [{"chequeo": "x", "ops": [{"op": "replace", "path": "/a", "value": 2}], "motivo": ""},
                  {"chequeo": "y", "ops": [{"op": "replace", "path": "/no/existe", "value": 2}], "motivo": ""},
                  {"chequeo": "z", "ops": [{"op": "replace", "path": "/a", "value": -1}], "motivo": ""}]
        p, acept, rech = PA.aplicar_validado(plan, grupos, None,
                                             validar=lambda d: ["a negativo"] if d.get("a", 0) < 0 else [])
        self.assertEqual(p["a"], 2)
        self.assertEqual([g["chequeo"] for g in acept], ["x"])
        self.assertEqual(len(rech), 2)
        self.assertEqual(plan["a"], 1)                       # el original no se toca


# ====================================================================== revisión completa + vueltas
class TestRevisar(Base):
    def _proyecto(self, nombre):
        d = os.path.join(self.tmp, nombre)
        shutil.copytree(self.proy, d)
        with open(os.path.join(d, "plan.json"), "w", encoding="utf-8") as fh:
            json.dump(_plan_malo(), fh, ensure_ascii=False)
        return d

    def test_plan_malo_5_de_5(self):
        d = self._proyecto("malo1")
        plan = _plan_malo()
        salida = os.path.join(d, "salidas", "preview.mp4")
        _render_falso(d, plan, salida)
        reg = []
        inf = critico.revisar(d, salida, plan_raw=plan, ronda=1, llamar=_llamar_falso(reg), extra=self.extra())
        malos = {c["id"]: c for c in inf["chequeos"] if not c["ok"] and c["gravedad"] == "grave"}
        for ident in ("texto_sobre_cara", "logo_agrandado", "campanitas_final", "negro_inicial", "duracion"):
            self.assertIn(ident, malos, f"no detectó {ident}: {[c['id'] for c in inf['chequeos'] if not c['ok']]}")
            self.assertIsInstance(malos[ident]["t"], list, ident)
        self.assertAlmostEqual(malos["campanitas_final"]["t"][0], 5.4, places=1)
        self.assertEqual(malos["duracion"]["t"], [4.0, 6.0])
        self.assertLess(malos["texto_sobre_cara"]["t"][0], 1.9)
        self.assertEqual(inf["decision"], "otra_vuelta")
        self.assertLessEqual(inf["puntaje"], 6.5)
        # archivos de la ronda
        r1 = os.path.join(d, "ia", "revision", "ronda_1")
        for f in ("informe.json", "hoja.jpg", "critica.jpg"):
            self.assertTrue(os.path.isfile(os.path.join(r1, f)), f)
        self.assertTrue(any(n.startswith("tira_") for n in os.listdir(r1)))
        with open(os.path.join(r1, "informe.json"), encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["formato"], "deveyes-critica/1")
        # la crítica visual recibió la lámina, las reglas G y el plan; tokens contados
        self.assertEqual(len(reg), 1)
        self.assertTrue(reg[0]["adjuntos"][0].endswith("critica.jpg"))
        self.assertIn("R30", reg[0]["prompt"])
        self.assertIn("/overlays/0", reg[0]["prompt"])
        self.assertEqual(inf["visual"]["tokens"]["total"], 3400)
        self.assertLessEqual(VI.leer_rubrica("video")["umbral_entrega"], 8.0)
        # los parches deterministas arreglan lo grave del plan y validan con el motor de verdad
        nuevo, acept, rech = PA.aplicar_validado(plan, inf["grupos_parches"], d)
        self.assertFalse(rech, rech)
        self.assertEqual(nuevo["proyecto"]["fundido_entrada"], 0)
        self.assertEqual(nuevo["overlays"][1]["ancho"], 60)
        self.assertFalse(any("ding" in str(s.get("archivo", "")) for s in nuevo["sfx"]))
        self.assertAlmostEqual(sum(t["dur"] for g in nuevo["timeline"] for t in g["tomas"]), 4.0, places=3)
        ctx2 = Contexto.desde(d, nuevo, None, extra=self.extra())
        self.assertTrue(CH.texto_sobre_cara(ctx2)[0]["ok"])

    def test_vueltas_sin_graves_en_2(self):
        d = self._proyecto("malo2")
        proy = _ProyFalso(d, _plan_malo())
        renders = []

        def renderizar(p, rep):
            renders.append(1)
            _render_falso(p.carpeta, p.plan(), p.salida(True))
        r = critico.vueltas(proy, None, llamar=_llamar_falso([]), renderizar=renderizar, extra=self.extra())
        self.assertLessEqual(r["vueltas"], 2)
        self.assertEqual(r["graves"], [], r["rondas"])
        self.assertEqual(r["decision"], "entregar")
        self.assertGreaterEqual(r["puntaje"], 8.0)
        self.assertEqual(proy.versiones[0], "crítico ronda 1")
        self.assertLessEqual(max(r["tokens"]["por_vuelta"]), 6000)

    def test_sin_ia_en_pruebas(self):
        self.assertFalse(VI.ia_permitida())          # dentro de unittest no se gastan tokens
        ctx = Contexto.desde(None, _plan_malo(), None)
        self.assertIn("omitido", VI.criticar(ctx, [], __file__))   # sin llamar=: no se llama a Claude

    def test_video_sin_plan(self):
        v = _video(os.path.join(self.tmp, "ajeno.mp4"), 3)
        reg = []
        inf = critico.revisar(None, v, plan_raw={}, llamar=_llamar_falso(reg, {
            "criterios": {"gancho": 9}, "problemas": [{"tipo": "x", "gravedad": "media", "sugerencia": "y",
                                                       "parche": [{"op": "replace", "path": "/overlays/0/pos",
                                                                   "value": "abajo"}]}]}))
        self.assertIn("SIN PLAN", reg[0]["prompt"])
        self.assertEqual(inf["parches"], [])                     # sin plan no hay dónde aplicar parches
        self.assertTrue(os.path.isfile(os.path.join(os.path.dirname(v), "revision", "ronda_1", "informe.json")))


# ====================================================================== crítica visual (sin tokens)
class TestVisual(unittest.TestCase):
    def test_reglas_g(self):
        txt = VI.reglas_g()
        self.assertIn("R30:", txt)
        self.assertNotIn("«", txt)                         # sin las citas textuales
        self.assertLess(len(txt), 2200)

    def test_graves_visuales_se_confirman(self):
        """Una opinión grave de la IA bloquea solo con parche válido o si un chequeo medido la confirma."""
        from videostudio.critico import _confirmar_visuales
        probs = [{"tipo": "cuadro blanco", "gravedad": "grave", "t": [54.1, 60.0], "sugerencia": "a"},
                 {"tipo": "cierre", "gravedad": "grave", "t": [73.0, 74.3], "sugerencia": "b"},
                 {"tipo": "gancho", "gravedad": "grave", "t": [0, 1], "sugerencia": "c"},
                 {"tipo": "ritmo", "gravedad": "media", "t": None, "sugerencia": "d"}]
        lista = [{"id": "firma_final", "ok": False, "gravedad": "media", "t": [72.4, 74.4]}]
        conf, op = _confirmar_visuales(probs, lista, {"visual:gancho"})
        self.assertEqual([p["tipo"] for p in conf], ["cierre", "gancho"])
        self.assertEqual([p["tipo"] for p in op], ["cuadro blanco"])

    def test_puntaje_rubrica(self):
        rub = VI.leer_rubrica("video")
        self.assertAlmostEqual(sum(c["peso"] for c in rub["criterios"]), 1.0, places=3)
        self.assertEqual(VI.puntaje_rubrica({c["id"]: 8 for c in rub["criterios"]}, rub), 8.0)
        self.assertEqual(VI.puntaje_rubrica({"gancho": 10}, rub), 10.0)

    def test_stream_json_sin_red(self):
        """La vía «imagen en línea» arma el mensaje y lee la línea de resultado (proceso falso, sin tokens)."""
        from unittest import mock
        from PIL import Image
        tmp = tempfile.mkdtemp()
        try:
            img = os.path.join(tmp, "l.jpg")
            Image.new("RGB", (8, 8)).save(img)
            visto = {}

            class P:
                pid, returncode, args = 1, 0, []

                def communicate(self, input=None, timeout=None):
                    visto["msg"] = json.loads(input.decode("utf-8"))
                    res = {"type": "result", "subtype": "success", "is_error": False, "num_turns": 1,
                           "result": json.dumps({"criterios": {"gancho": 7}, "problemas": []}),
                           "usage": {"input_tokens": 5, "output_tokens": 50, "cache_creation_input_tokens": 3000,
                                     "cache_read_input_tokens": 0}, "total_cost_usd": 0.01,
                           "modelUsage": {"claude-x": {}}}
                    return (json.dumps({"type": "system"}) + "\n" + json.dumps(res) + "\n").encode(), b""
            with mock.patch("videostudio.engine.procesos.popen", return_value=P()), \
                    mock.patch("videostudio.brain.cli_claude.localizar_claude", return_value="claude"), \
                    mock.patch("videostudio.brain.cli_claude._registrar"):
                r = VI.claude_con_imagenes("hola", [img], VI.SCHEMA)
            cont = visto["msg"]["message"]["content"]
            self.assertEqual(cont[0]["type"], "image")
            self.assertEqual(cont[-1], {"type": "text", "text": "hola"})
            self.assertEqual(r["json"]["criterios"]["gancho"], 7)
            self.assertEqual(VI.tokens_de(r)["total"], 3055)
            self.assertEqual(r["modelo"], "claude-x")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


# ====================================================================== rúbrica del Taller
class TestRubricaTaller(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        from PIL import Image
        Image.new("RGB", (40, 20), (10, 10, 10)).save(os.path.join(self.tmp, "tira_r1.jpg"))
        with open(os.path.join(self.tmp, "pedido.json"), "w", encoding="utf-8") as fh:
            json.dump({"id": "barras", "tipo": "grafico", "pedido": "barras que crecen ```import os``` https://x.y"}, fh)
        with open(os.path.join(self.tmp, "manifest.json"), "w", encoding="utf-8") as fh:
            json.dump({"id": "usr.barras", "tipo": "grafico", "motor": "html", "parametros": [{"id": "valores"}]}, fh)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_promueve_con_buenas_medidas(self):
        reg = []

        def llamar(prompt, adjuntos, schema, **kw):
            reg.append(prompt)
            return {"json": {"criterios": {"legibilidad": 9, "ritmo": 8.5, "nitidez": 9, "marca": 8,
                                           "referencias": 8}, "problemas": []}, "uso": {"entrada": 900}}
        prueba = {"valido": True, "tira": "tira_r1.jpg",
                  "medidas": {"ms_cuadro_p95": 14, "parpadeo_reposo": 0.5, "recorte_pct": 0.1, "sobre_caras_pct": 0,
                              "fuera_zona_segura_pct": 0}}
        c = critico.revisar_elemento(self.tmp, prueba, llamar=llamar)
        self.assertEqual(c["decision"], "promover")
        self.assertGreaterEqual(c["puntaje"], 7.5)
        self.assertEqual(c["criterios"]["costo"]["fuente"], "medida")
        self.assertEqual(c["criterios"]["ritmo"]["fuente"], "visual")
        self.assertNotIn("```", reg[0])            # el pedido viaja limpio: sin código ni URLs
        self.assertNotIn("https://", reg[0])

    def test_rechaza_o_itera_lo_malo(self):
        prueba = {"ok": True, "medidas": {"ms_cuadro_p95": 400, "parpadeo_reposo": 30, "recorte_extra_pct": 20,
                                          "nan_pct": 0.4}}
        c = critico.revisar_elemento(self.tmp, prueba)       # sin IA (pruebas): solo lo medible
        self.assertIn("omitido", c["visual"])
        self.assertEqual(c["decision"], "rechazar")
        self.assertTrue(any(p["gravedad"] == "grave" for p in c["problemas"]))

    def test_invalido_no_se_promueve(self):
        c = critico.revisar_elemento(self.tmp, {"ok": False, "errores": ["usa fetch"],
                                                "medidas": {"ms_cuadro_p95": 5}})
        self.assertNotEqual(c["decision"], "promover")


if __name__ == "__main__":
    unittest.main()
