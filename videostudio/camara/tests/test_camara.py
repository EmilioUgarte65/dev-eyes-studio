# -*- coding: utf-8 -*-
"""Pruebas de la cámara virtual (paquete G): geometría, validación, toma clásica, resolver (golpes, whips, tilts,
cobertura, sujeto, acciones), determinismo y velocidad. Todo sintético: sin video, sin red, sin caras reales.

    python -W ignore -m unittest videostudio.camara.tests.test_camara
"""
from __future__ import annotations

import json
import math
import os
import random
import tempfile
import time
import unittest
from types import SimpleNamespace as NS

import numpy as np

from videostudio import camara
from videostudio.camara import curvas as cv
from videostudio.camara import geometria as geo


def _ctx(W=1080, H=1920, fps=30, dur=4.0, cues=(), t0=0.0, plan_raw=None, semilla=1):
    return NS(W=W, H=H, fps=fps, t0_salida=t0, dur=dur, n_cuadros=int(round(dur * fps)), cues=list(cues),
              plan_raw=plan_raw or {}, semilla=semilla)


def _pista_cara(n=120, fps=30.0, ancho=720, alto=1280, caja=(0.4, 0.3, 0.2, 0.12), ruido=0.0, cortes=(),
                cajas_por_tramo=None, semilla=3):
    """Pista sintética (como la de YuNet) con ruido gaussiano opcional y cortes de plano."""
    rnd = np.random.default_rng(semilla)
    cuadros = []
    lim = [0] + list(cortes) + [n]
    for k, (a, b) in enumerate(zip(lim, lim[1:])):
        base = cajas_por_tramo[k] if cajas_por_tramo else caja
        for i in range(a, b):
            x, y, w, h = base
            dx, dy = rnd.normal(0, ruido, 2) if ruido else (0.0, 0.0)
            cuadros.append({"n": i, "caja": [x + dx, y + dy, w, h], "conf": 0.9})
    return {"formato": "deveyes-pista/1", "ruta": "x.mp4", "ss": 0.0, "dur": n / fps, "fps": fps, "sujeto": "cara",
            "ancho": ancho, "alto": alto, "cuadros": cuadros, "cortes": list(cortes), "metodo": "yunet+flujo"}


class TestGeometria(unittest.TestCase):
    def test_identidad(self):
        tr = {"cx": 0.5, "cy": 0.5, "zoom": 1.0, "rot": 0.0}
        M = camara.matriz(tr, (1080, 1920), (1080, 1920))
        np.testing.assert_allclose(M, [[1, 0, 0], [0, 1, 0]], atol=1e-12)
        self.assertTrue(camara.cubre(tr, (1080, 1920), (1080, 1920)))

    def test_centro_va_al_centro(self):
        tr = {"cx": 0.3, "cy": 0.6, "zoom": 1.3, "rot": 4.0}
        M = camara.matriz(tr, (1280, 720), (1080, 1920))
        p = M @ np.array([0.3 * 1280 - 0.5, 0.6 * 720 - 0.5, 1.0])
        np.testing.assert_allclose(p, [1080 / 2 - 0.5, 1920 / 2 - 0.5], atol=1e-9)

    def test_cubrir_16x9_a_9x16(self):
        self.assertAlmostEqual(geo.escala_cubrir((1280, 720), (1080, 1920)), 1920 / 720)
        ww, wh = geo.ventana(1.0, (1280, 720), (1080, 1920))
        self.assertAlmostEqual(wh, 1.0)
        self.assertAlmostEqual(ww, 1080 / (1920 / 720) / 1280)
        self.assertFalse(camara.cubre({"cx": 0.1, "cy": 0.5, "zoom": 1.0, "rot": 0}, (1280, 720), (1080, 1920)))

    def test_zoom_minimo_con_giro(self):
        z = float(geo.zoom_minimo(5.5, (1080, 1920), (1080, 1920)))
        self.assertGreater(z, 1.1)
        tr = {"cx": 0.5, "cy": 0.5, "zoom": z * 1.0001, "rot": 5.5}
        self.assertTrue(camara.cubre(tr, (1080, 1920), (1080, 1920)))
        self.assertFalse(camara.cubre(dict(tr, zoom=z * 0.98), (1080, 1920), (1080, 1920)))

    def test_caja_a_salida(self):
        b = geo.caja_a_salida([0.4, 0.4, 0.2, 0.2], 0.5, 0.5, 1.0, 0.0, (1000, 1000), (1000, 1000))
        np.testing.assert_allclose(b, [0.4, 0.4, 0.2, 0.2], atol=1e-4)
        self.assertIsNone(geo.caja_a_salida([0.0, 0.0, 0.05, 0.05], 0.5, 0.5, 2.0, 0.0, (1000, 1000), (1000, 1000)))


class TestCurvas(unittest.TestCase):
    def test_golpe_pico_en_cero(self):
        d = np.linspace(-0.2, 1.0, 1201)
        for reb in (True, False):
            v = cv.golpe(d, 0.06, 0.0, 0.6, reb)
            self.assertAlmostEqual(float(d[np.argmax(v)]), 0.0, places=3)
            self.assertLessEqual(float(v.max()), 1.0 + 1e-12)
            self.assertGreaterEqual(float(v.min()), 0.0)
            self.assertEqual(float(v[-1]), 0.0)

    def test_claves_superposicion(self):
        t = np.linspace(0, 4, 401)
        v = cv.claves(t, [(2.0, 2.0, "suave")], 1.0)
        self.assertAlmostEqual(v[0], 1.0)
        self.assertAlmostEqual(v[200], 2.0)
        self.assertAlmostEqual(v[-1], 2.0)
        c = cv.claves(t, [(0.0, 1.0, "corte"), (1.0, 3.0, "corte")], 0.0)
        self.assertEqual(c[99], 1.0)
        self.assertEqual(c[100], 3.0)
        r = cv.claves(t, [(0.0, 1.0, "corte"), (0.4, 2.0, "resorte")], 0.0)
        self.assertGreater(r.max(), 2.0)                 # el resorte rebota
        self.assertAlmostEqual(r[-1], 2.0, places=3)

    def test_impulso_tilt(self):
        d = np.linspace(-0.1, 1.0, 1101)
        v = cv.impulso(d, 0.75)
        self.assertAlmostEqual(float(v.max()), 1.0, places=3)
        self.assertEqual(float(v[d <= 0].max()), 0.0)    # arranca en el cue
        self.assertLess(float(v.min()), -0.1)            # rebota al otro lado

    def test_whip_desplazamiento(self):
        t = np.linspace(0, 1, 1001)
        o = cv.whip_desplazamiento(t, 0.4, 0.5, 0.62, 1000)
        self.assertEqual(float(o[t < 0.4].max(initial=0)), 0.0)
        self.assertEqual(float(np.abs(o[t > 0.62]).max(initial=0)), 0.0)
        self.assertLess(float(o[(t > 0.49) & (t < 0.5)].min()), -800)


class TestValidar(unittest.TestCase):
    EJ = {"modo": "sujeto", "sujeto": "cara", "zoom_base": 1.25,
          "encuadre": {"tercios": True, "aire_cabeza": 0.08}, "deriva_mano": 0.4, "asentar_tras_corte": 0.35,
          "golpes": [{"cue": "c_gancho", "zoom": 0.18, "ataque": 0.08, "mantener": 0.3, "soltar": 0.5}],
          "claves": [{"t": 3.0, "zoom": 1.4, "ease": "suave"}],
          "whip": [{"cue": "c_whip1", "dir": "derecha", "dur": 0.22}],
          "tilt": [{"cue": "c_no", "grados": -3, "dur": 0.4}], "sacudidas": [{"cue": "c_gancho", "fuerza": 0.6}]}

    def test_ejemplo_del_contrato(self):
        self.assertEqual(camara.validar(self.EJ, "t.cuadro.camara"), [])
        self.assertEqual(camara.validar(None, "x"), [])

    def test_errores(self):
        e = camara.validar({"modo": "loco", "zom_base": 2, "golpes": [{"zoom": 0.1}],
                            "sacudidas": [{"t": 1, "fuerza": 2}], "claves": [{"t": 1, "zoom": 1.2, "ease": "xx"}],
                            "whip": [{"t": 1, "dir": "diagonal"}]}, "c")
        txt = "\n".join(e)
        self.assertIn("c.modo", txt)
        self.assertIn("¿quisiste decir 'zoom_base'?", txt)
        self.assertIn("necesita 't'", txt)
        self.assertIn("entre 0 y 1", txt)
        self.assertIn("ease", txt)
        self.assertIn("dir", txt)
        self.assertEqual(camara.validar([1], "c"), ["c: 'camara' debe ser un objeto"])


class TestTomaClasica(unittest.TestCase):
    def test_push_y_pan(self):
        from videostudio.engine.plan import Toma
        sh = Toma(d=3.0, src="x.mp4", z=(1.02, 1.15), px=(-0.7, 0.7), sh=0)
        spec = camara.desde_toma_clasica(sh)
        self.assertEqual(camara.validar(spec, "s"), [])
        cam = camara.resolver(spec, _ctx(1080, 1920, 30, 3.0))
        a, b = cam.en(0), cam.en(89)
        self.assertAlmostEqual(a["zoom"], 1.02, places=4)
        self.assertAlmostEqual(b["zoom"], 1.15, delta=0.002)
        self.assertAlmostEqual(a["cx"], 0.5 + (1 - 1 / 1.02) / 2 * -0.7, places=4)    # igual que el zoompan
        self.assertGreater(b["cx"], 0.5)
        mitad = cam.en(45)["zoom"]
        self.assertGreater(mitad, 1.02 + 0.13 * 0.6)          # ease-out: pasa la mitad antes de la mitad

    def test_keyframes_y_shake(self):
        from videostudio.engine.plan import Toma
        kf = [{"t": 0.5, "zoom": 1.0, "ease": "mantener"}, {"t": 1.5, "zoom": 1.4, "ease": "suave"},
              {"t": 2.5, "zoom": 1.2, "ease": "suave"}]
        sh = Toma(d=3.0, src="x.mp4", kf=kf, sh=10)
        spec = camara.desde_toma_clasica(sh)
        self.assertEqual(camara.validar(spec, "s"), [])
        cam = camara.resolver(spec, _ctx(1080, 1920, 30, 3.0))
        self.assertAlmostEqual(cam.en(30)["zoom"], 1.0, delta=0.02)    # mantener hasta 1.5 s...
        self.assertAlmostEqual(cam.en(45)["zoom"], 1.4, delta=0.03)    # ...y salta
        self.assertAlmostEqual(cam.en(75)["zoom"], 1.2, delta=0.03)
        self.assertTrue(any(abs(cam.en(n)["cx"] - 0.5) > 1e-4 for n in range(1, 8)))   # sacudida al inicio


class TestResolver(unittest.TestCase):
    def test_neutro_es_identidad(self):
        cam = camara.resolver(None, _ctx(dur=1.0))
        for n in (0, 15, 29):
            e = cam.en(n)
            self.assertEqual((e["cx"], e["cy"], e["zoom"], e["rot"]), (0.5, 0.5, 1.0, 0.0))
            self.assertEqual(e["mb"]["tipo"], "ninguno")
            self.assertEqual(e["caras"], [])
        self.assertEqual(cam.avisos, [])

    def test_golpes_en_su_cue(self):
        cues = [{"id": "a", "t": 1.03, "fuerza": 3}, {"id": "b", "t": 2.5, "fuerza": 1}]
        spec = {"zoom_base": 1.1, "golpes": [{"cue": "a"}, {"cue": "b", "zoom": 0.05, "ataque": 0.1, "mantener": 0.2},
                                             {"t": 3.3, "fuerza": 2, "doble": True}]}
        cam = camara.resolver(spec, _ctx(dur=4.0, cues=cues))
        base = camara.resolver({"zoom_base": 1.1}, _ctx(dur=4.0, cues=cues))
        r = np.array([cam.en(n)["zoom"] - base.en(n)["zoom"] for n in range(cam.n_cuadros)])
        for t in (1.03, 2.5, 3.3):
            n = int(round(t * 30))
            pico = n - 9 + int(np.argmax(r[n - 9:n + 6]))
            self.assertLessEqual(abs(pico - n), 1, f"golpe en {t}")
        self.assertAlmostEqual(float(r.max()), 0.12, delta=0.005)
        self.assertEqual(len([e for e in cam.eventos() if e["tipo"] == "golpe"]), 3)

    def test_whip_desenfoque_solo_en_ab(self):
        cues = [{"id": "w", "t": 2.0, "fuerza": 2}]
        cam = camara.resolver({"zoom_base": 1.2, "whip": [{"cue": "w", "dir": "izquierda"}]}, _ctx(dur=4.0, cues=cues))
        self.assertEqual(len(cam.whips), 1)
        w = cam.whips[0]
        for n in range(cam.n_cuadros):
            t = n / 30
            e = cam.en(n)
            if e["mb"]["tipo"] == "direccional":
                self.assertTrue(w["a"] - 1e-9 <= t <= w["b"] + 1e-9, t)
                self.assertEqual(e["mb"]["angulo"], 0.0)
            self.assertTrue(camara.cubre(e, cam.fuente, cam.salida))
        self.assertGreaterEqual(sum(cam.en(n)["mb"]["tipo"] == "direccional" for n in range(120)), 4)

    def test_whip_cruza_el_corte(self):
        """El whip lo declara la toma 1 con un cue en su final: la toma 2 pinta la mitad de entrada."""
        plan = {"timeline": [{"id": "g0", "tomas": [
            {"fuente": "A", "inicio": 0, "dur": 2.0, "cuadro": {"camara": {"whip": [{"cue": "w", "dir": "derecha"}]}}},
            {"fuente": "A", "inicio": 5, "dur": 2.0, "cuadro": {"camara": {}}}]}]}
        cues = [{"id": "w", "t": 2.0, "fuerza": 2}]
        c1 = camara.resolver({"zoom_base": 1.2, "whip": [{"cue": "w", "dir": "derecha"}]},
                             _ctx(dur=2.0, cues=cues, plan_raw=plan))
        c2 = camara.resolver({"zoom_base": 1.2}, _ctx(dur=2.0, t0=2.0, cues=cues, plan_raw=plan))
        self.assertAlmostEqual(c1.whips[0]["m"], 2.0)
        self.assertAlmostEqual(c2.whips[0]["m"], 2.0)
        self.assertEqual(c1.en(59)["mb"]["tipo"], "direccional")       # sale acelerando
        self.assertEqual(c2.en(1)["mb"]["tipo"], "direccional")        # entra frenando
        self.assertLess(c2.en(0)["cx"], c2.en(10)["cx"])               # entra desde el lado contrario
        self.assertEqual(c2.en(20)["mb"]["tipo"], "ninguno")

    def test_cobertura_siempre(self):
        rnd = random.Random(5)
        for k in range(12):
            src = rnd.choice([(1280, 720), (720, 1280), (1080, 1080), (1920, 1080)])
            out = rnd.choice([(1080, 1920), (1920, 1080), (1080, 1080)])
            cues = [{"id": f"c{i}", "t": rnd.uniform(0, 3), "fuerza": rnd.randint(1, 3)} for i in range(6)]
            spec = {"modo": "fijo", "zoom_base": rnd.choice([1.0, 1.05, 1.3]), "deriva_mano": rnd.uniform(0, 2),
                    "centro": [rnd.uniform(0, 1), rnd.uniform(0, 1)],
                    "tilt": [{"cue": "c0", "grados": rnd.uniform(-12, 12)}],
                    "sacudidas": [{"cue": "c1", "fuerza": 1.0}], "whip": [{"cue": "c2", "dir": "abajo"}],
                    "golpes": [{"cue": "c3", "zoom": -0.3}], "claves": [{"t": 1.0, "rot": 8.0}, {"t": 2.0, "x": 0.0}]}
            cam = camara.resolver(spec, _ctx(out[0], out[1], 30, 3.0, cues=cues), src_wh=src)
            for n in range(cam.n_cuadros):
                self.assertTrue(camara.cubre(cam.en(n), src, out, tol_px=1e-6), (k, n))

    def test_sujeto_quieto_sin_temblor_y_centrado(self):
        p = _pista_cara(n=120, ruido=0.004)
        cam = camara.resolver({"modo": "sujeto", "sujeto": "cara", "deriva_mano": 0, "asentar_tras_corte": 0},
                              _ctx(dur=4.0), pista=p)
        cx = np.array([cam.en(n)["cx"] for n in range(120)])
        cy = np.array([cam.en(n)["cy"] for n in range(120)])
        self.assertLess(float(np.ptp(cx)) * 720 * 1.5 * cam.en(0)["zoom"] / 1920, 0.005)
        self.assertLess(float(np.ptp(cy)) * 1280 * 1.5 * cam.en(0)["zoom"] / 1920, 0.005)
        for n in range(0, 120, 7):
            c = cam.en(n)["caras"][0]
            self.assertTrue(0.1 <= c[0] + c[2] / 2 <= 0.9 and 0.1 <= c[1] + c[3] / 2 <= 0.9)
            self.assertLess(abs(c[1] + 0.38 * c[3] - 1 / 3), 0.06)    # ojos cerca del tercio superior

    def test_sujeto_corte_de_plano(self):
        p = _pista_cara(n=120, cortes=[60], cajas_por_tramo=[(0.2, 0.3, 0.2, 0.12), (0.6, 0.35, 0.2, 0.12)])
        cam = camara.resolver({"modo": "sujeto", "sujeto": "cara", "deriva_mano": 0}, _ctx(dur=4.0), pista=p)
        self.assertGreater(cam.en(60)["cx"] - cam.en(59)["cx"], 0.05)   # salta en el corte (no se desliza)
        self.assertLess(abs(cam.en(58)["cx"] - cam.en(30)["cx"]), 1e-6)
        self.assertGreater(cam.en(60)["zoom"], cam.en(75)["zoom"])      # asentamiento tras el corte
        self.assertEqual(cam.info["planos"], 2)

    def test_acciones_anticipo(self):
        evs = [{"t": 1.2, "tipo": "click", "caja": [600, 300, 60, 40]},
               {"t": 1.8, "tipo": "escribir", "caja": [700, 500, 300, 50]},
               {"t": 4.0, "tipo": "click", "caja": [1300, 600, 80, 60]}]
        p = {"ss": 0.0, "fps": 30.0, "ancho": 1920, "alto": 1080, "cuadros": []}
        cam = camara.resolver({"modo": "sujeto", "sujeto": "acciones"}, _ctx(1920, 1080, 30, 6.0), pista=p,
                              eventos_accion=evs)
        z = np.array([cam.en(n)["zoom"] for n in range(cam.n_cuadros)])
        cx = np.array([cam.en(n)["cx"] for n in range(cam.n_cuadros)])
        for e in evs:
            n = int(round(e["t"] * 30))
            llegada = n
            while llegada > 0 and abs(z[llegada - 1] - z[n]) < 1e-4 and abs(cx[llegada - 1] - cx[n]) < 1e-4:
                llegada -= 1
            self.assertTrue(0.2 - 1e-6 <= (n - llegada) / 30 <= 0.3 + 1e-6, (e["t"], (n - llegada) / 30))
            self.assertGreater(z[n], 1.3)
        self.assertLess(z[-1], 1.01)                                     # vuelve al plano abierto
        self.assertTrue(all(camara.cubre(cam.en(n), (1920, 1080), (1920, 1080)) for n in range(cam.n_cuadros)))

    def test_reencuadre_16x9_a_9x16_por_movimiento(self):
        perfil_izq = [[255 if i < 10 else 0 for i in range(40)], [128] * 24]
        cuadros = [{"n": i, "caja": [0.05, 0.4, 0.2, 0.2], "conf": 0.8, "perfil": perfil_izq} for i in range(60)]
        p = {"ss": 0.0, "fps": 30.0, "ancho": 1280, "alto": 720, "cuadros": cuadros, "cortes": [],
             "metodo": "movimiento"}
        cam = camara.resolver({"modo": "sujeto", "sujeto": "auto"}, _ctx(1080, 1920, 30, 2.0), pista=p)
        ww, _ = geo.ventana(cam.en(0)["zoom"], (1280, 720), (1080, 1920))
        self.assertAlmostEqual(cam.en(30)["cx"], ww / 2, delta=0.01)     # ventana pegada a la izquierda
        self.assertTrue(all(camara.cubre(cam.en(n), (1280, 720), (1080, 1920)) for n in range(60)))

    def test_determinista_y_rapido(self):
        cues = [{"id": "g", "t": 1.0, "tipo": "golpe", "fuerza": 2}, {"id": "w", "t": 2.0, "tipo": "whip", "fuerza": 2}]
        spec = {"modo": "sujeto", "sujeto": "cara", "auto_cues": True, "tilt": [{"t": 3.0, "fuerza": 2}]}
        p = _pista_cara(n=150, ruido=0.002)
        a = camara.resolver(spec, _ctx(dur=5.0, cues=cues), pista=p)
        b = camara.resolver(json.loads(json.dumps(spec)), _ctx(dur=5.0, cues=cues), pista=json.loads(json.dumps(p)))
        self.assertEqual(a.huella(), b.huella())
        self.assertEqual([a.en(n) for n in range(150)], [b.en(n) for n in range(150)])
        c = camara.resolver(dict(spec, deriva_mano=0.5), _ctx(dur=5.0, cues=cues), pista=p)
        self.assertNotEqual(a.huella(), c.huella())
        self.assertTrue({"golpe", "sacudida", "whip", "tilt"} <= {e["tipo"] for e in a.eventos()})
        m = a.en(10.5)                                                    # subcuadro: interpolado
        self.assertAlmostEqual(m["zoom"], (a.en(10)["zoom"] + a.en(11)["zoom"]) / 2, places=9)
        t0 = time.perf_counter()
        for k in range(3000):
            a.en(k % 150)
        self.assertLess((time.perf_counter() - t0) / 3000 * 1000, 2.0)  # en(n) <= 2 ms

    def test_mapa_tiempo_y_recorte(self):
        from videostudio.engine.plan import Toma
        t = np.array([0.0, 1.0, 2.0])
        np.testing.assert_allclose(camara.mapa_tiempo(Toma(d=2, src="x", ss=3.0, vel=2.0))(t), [3, 5, 7])
        np.testing.assert_allclose(camara.mapa_tiempo(Toma(d=2, src="x", ss=1.0, ramp=(1.0, 0.5, 1.0)))(t),
                                   [1.0, 2.0, 2.5])
        np.testing.assert_allclose(camara.mapa_tiempo(Toma(d=2, src="x", ss=1.0, freeze=True))(t), [1, 1, 1])
        p = _pista_cara(n=60, caja=(0.45, 0.3, 0.1, 0.06))
        sh = Toma(d=2.0, src="x", ss=0.0, recorte=(0, 0, 360, 0))       # se queda con la mitad izquierda
        cam = camara.resolver({"modo": "sujeto", "sujeto": "cara"}, _ctx(dur=2.0), pista=p, toma=sh)
        self.assertEqual(cam.fuente, (360, 1280))
        self.assertTrue(all(camara.cubre(cam.en(n), cam.fuente, cam.salida) for n in range(60)))

    def test_contexto_de_n(self):
        """Como lo llama N (cuadro/compositor.py): ctx.fuente con ss/vel; su ctx.t_fuente(n) por ÍNDICE se ignora."""
        p = _pista_cara(n=150, cortes=[60], cajas_por_tramo=[(0.2, 0.3, 0.2, 0.12), (0.6, 0.35, 0.2, 0.12)])
        ctx = _ctx(dur=2.0)
        ctx.fuente = {"tipo": "video", "ss": 1.0, "vel": 1.0, "rampa": None, "congelar": False, "ancho": 720,
                      "alto": 1280}
        ctx.t_fuente = lambda n: 1.0 + n / 30.0
        cam = camara.resolver({"modo": "sujeto", "sujeto": "cara", "deriva_mano": 0}, ctx, pista=p)
        self.assertGreater(cam.en(30)["cx"] - cam.en(29)["cx"], 0.05)    # el corte de la fuente (2.0 s) cae en n=30
        ctx.fuente = dict(ctx.fuente, vel=2.0)
        cam2 = camara.resolver({"modo": "sujeto", "sujeto": "cara", "deriva_mano": 0}, ctx, pista=p)
        self.assertGreater(cam2.en(15)["cx"] - cam2.en(14)["cx"], 0.05)  # a velocidad 2 cae en n=15
        ctx.fuente = dict(ctx.fuente, vel=1.0, ancho=600, alto=1280)     # recorte de 60 px por lado (sin posición)
        cam3 = camara.resolver({"modo": "sujeto", "sujeto": "cara"}, ctx, pista=p)
        self.assertEqual(cam3.fuente, (600, 1280))
        self.assertTrue(any("recortada" in a for a in cam3.avisos))
        self.assertTrue(all(camara.cubre(cam3.en(n), (600, 1280), (1080, 1920)) for n in range(60)))

    def test_guardar(self):
        cam = camara.resolver({"zoom_base": 1.2, "golpes": [{"t": 0.5}]}, _ctx(dur=1.0))
        with tempfile.TemporaryDirectory() as d:
            r = os.path.join(d, "cam.json")
            cam.guardar(r)
            with open(r, encoding="utf-8") as fh:
                j = json.load(fh)
        self.assertEqual(j["formato"], "deveyes-camara/1")
        self.assertEqual(len(j["cuadros"]), 30)
        self.assertEqual(j["salida"], [1080, 1920])
        self.assertTrue(math.isfinite(j["cuadros"][15]["zoom"]))


if __name__ == "__main__":
    unittest.main()
