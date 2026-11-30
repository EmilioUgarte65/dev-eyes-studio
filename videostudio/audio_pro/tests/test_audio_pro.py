# -*- coding: utf-8 -*-
"""Pruebas del audio de producción (sin red, sin tokens; material sintético generado aquí).

    python -W ignore -m unittest videostudio.audio_pro.tests.test_audio_pro
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

import numpy as np

from videostudio import audio_pro
from videostudio.audio_pro import esquema, eventos, medidas, musica, sfx, util, voz
from videostudio.engine.cache import Cache
from videostudio.engine.plan import cargar_plan

SR = 48000
FF = "ffmpeg"


def _voz_sintetica(dur: float, semilla: int = 1) -> tuple[np.ndarray, list[dict]]:
    """Ráfagas «tipo palabra» (armónicos de 140–190 Hz con formantes y envolvente) + palabras en segundos."""
    rng = np.random.default_rng(semilla)
    n = int(dur * SR)
    x = rng.standard_normal(n) * 10 ** (-62 / 20)
    pal, t = [], 0.15
    while t < dur - 0.5:
        for _ in range(int(rng.integers(3, 6))):
            d = float(rng.uniform(0.18, 0.38))
            if t + d > dur - 0.2:
                break
            i0, m = int(t * SR), int(d * SR)
            tt = np.arange(m) / SR
            f0 = float(rng.uniform(140, 190)) * (1 + 0.03 * np.sin(2 * np.pi * 5 * tt))
            fase = 2 * np.pi * np.cumsum(f0) / SR
            s = sum((1.0 / k) * (1.6 if 400 < k * 160 < 3200 else 1.0) * np.sin(k * fase) for k in range(1, 18))
            env = np.minimum(1, tt / 0.02) * np.minimum(1, (d - tt) / 0.04)
            x[i0:i0 + m] += 0.25 * s * env
            pal.append({"k": len(pal), "p": "x", "t0": round(t, 4), "t1": round(t + d, 4), "medio": "A",
                        "i": len(pal), "hablante": "h1"})
            t += d + float(rng.uniform(0.05, 0.1))
        t += 0.4
    return x.astype(np.float32), pal


def _escribir_wav(ruta, x):
    util.escribir(ruta, x)


def _video_con_audio(ruta: str, wav: str | None, dur: float, *, mono44: bool = False) -> None:
    v = ["-f", "lavfi", "-i", f"color=c=gray:s=160x284:r=30:d={dur}"]
    a = ["-i", wav] if wav else []
    ac = (["-ac", "1", "-ar", "44100"] if mono44 else ["-ac", "1", "-ar", "48000"]) if wav else []
    subprocess.run([FF, "-v", "error", "-y", *v, *a, "-shortest" if wav else "-an", *ac, "-c:v", "libx264",
                    "-preset", "ultrafast", *(["-c:a", "aac", "-b:a", "192k"] if wav else []), ruta], check=True)


def _pista_clic(ruta: str, dur: float, bpm: float, final: float) -> None:
    """Pista «con licencia» sintética: bombo + clic agudo en cada beat, acento en el compás, golpe final y caída."""
    n = int(dur * SR)
    y = np.zeros(n)
    spb = 60 / bpm
    rng = np.random.default_rng(3)
    t = 0.0
    k = 0
    while t < final - 1e-6:
        i = int(round(t * SR))
        m = int(0.25 * SR)
        tt = np.arange(m) / SR
        acento = 1.0 if k % 4 == 0 else 0.55
        golpe = np.sin(2 * np.pi * (55 + 90 * np.exp(-30 * tt)) * tt) * np.exp(-12 * tt)
        clic = rng.standard_normal(m) * np.exp(-tt / 0.004)
        seg = acento * (0.5 * golpe + 0.25 * clic)
        y[i:i + m] += seg[: max(0, min(m, n - i))]
        t += spb
        k += 1
    pad = rng.standard_normal(n) * 0.02 * (np.arange(n) / SR < final)          # «colchón» de la canción
    y += pad
    i = int(final * SR)
    m = n - i
    tt = np.arange(m) / SR
    y[i:] += (0.8 * np.sin(2 * np.pi * (60 + 80 * np.exp(-20 * tt)) * tt) + 0.4 * rng.standard_normal(m)
              * np.exp(-tt / 0.01)) * np.exp(-3.5 * tt)
    st = np.stack([y, y], 1) * 0.7
    util.escribir(ruta, st)
    beats = list(np.round(np.arange(0, final + 1e-6, spb) + 0.011, 3))     # el análisis suele quedar tarde
    with open(os.path.splitext(ruta)[0] + ".beats.json", "w", encoding="utf-8") as fh:
        json.dump({"tipo": "audio", "motor": "librosa", "bpm": bpm, "beats": beats, "downbeats": beats[::4],
                   "energia_compas": [0.8] * len(beats[::4]), "dur": dur}, fh)


class _Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="deveyes_audio_pro_")
        cls.cache = Cache(os.path.join(cls.tmp, "cache"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _plan(self, data: dict, extra: dict | None = None, carpeta: str = "proy"):
        d = os.path.join(self.tmp, carpeta)
        os.makedirs(d, exist_ok=True)
        ruta = os.path.join(d, "plan.json")
        with open(ruta, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False)
        plan, _ = cargar_plan(ruta)
        plan.raw.update(extra or {})      # las claves nuevas se agregan después (el schema lo extiende N)
        return plan


# ====================================================================== forma del plan
class TestEsquema(unittest.TestCase):
    EJEMPLO = {"voz": {"cadena": "entrevista", "nivelar_por": "hablante", "lufs_voz": -16, "microfundido_ms": 12},
               "musica": {"fuente": "M1", "al_beat": True, "entra": {"cue": "c_gancho", "en": "tiempo_fuerte"},
                          "termina": {"golpe_final": "fin"},
                          "ducking": {"modo": "envolvente", "profundidad_db": 12, "hueco_1_4k_db": 4}},
               "sfx": {"bus": "auto", "desamontonar": {"ventana_s": 0.12, "max_simultaneos": 2},
                       "prohibidos_al_final": ["ding", "victoria", "campanita"]},
               "swells": [{"cue": "c_no", "tipo": "subida", "dur": 1.2}],
               "silencios_dramaticos": [{"cue": "c_no", "dur": 0.35}], "voz_sobre_resto_db": 10}

    def test_ejemplo_del_contrato_valida(self):
        self.assertEqual(audio_pro.validar(self.EJEMPLO), [])
        self.assertEqual(audio_pro.validar(None), [])

    def test_errores(self):
        e = audio_pro.validar({"voz": {"cadena": "rara", "microfundido_ms": 40}, "musica": {"entra": {"pre": "x"}},
                               "sfx": {"bus": "todo"}, "swells": [{"tipo": "subida"}], "otra": 1})
        txt = "\n".join(e)
        for frag in ("cadena", "microfundido_ms", "entra.pre", "sfx.bus", "swells[0]", "'otra'"):
            self.assertIn(frag, txt)
        self.assertEqual(audio_pro.validar([1]), ["plan.audio_pro: debe ser un objeto"])

    def test_prohibidos_siempre_incluidos(self):
        s = esquema.normalizar({"sfx": {"prohibidos_al_final": ["ding"], "permitir_al_final": ["campanita", "exito"]}})
        self.assertIn("campanita", s["sfx"]["prohibidos_al_final"])       # la regla del usuario no se apaga
        self.assertIn("latido", s["sfx"]["prohibidos_al_final"])
        self.assertEqual(s["voz"]["lufs_voz"], -16.0)

    def test_activo(self):
        self.assertFalse(audio_pro.activo({"timeline": []}))
        self.assertTrue(audio_pro.activo({"audio_pro": {}}))
        self.assertFalse(audio_pro.activo({"audio_pro": {"activo": False}}))
        with mock.patch.dict(os.environ, {"DEVEYES_AUDIO_PRO": "0"}):
            self.assertFalse(audio_pro.activo({"audio_pro": {}}))


# ====================================================================== piezas sueltas
class TestPiezas(_Base):
    def test_microfundidos_sin_clic_y_detector(self):
        """Cortes a media onda de un seno: con 12 ms no hay clic; con 0 ms el detector lo ve."""
        dur = 3.0
        t = np.arange(int(dur * SR)) / SR
        x = (0.5 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
        wav = os.path.join(self.tmp, "seno.wav")
        _escribir_wav(wav, x)
        piezas = [dict(ruta=wav, ss=0.0, t=0.0, d=1.0013, vel=1.0, ref="a", vol=1.0),
                  dict(ruta=wav, ss=1.5071, t=1.0013, d=0.9, vel=1.0, ref="b", vol=1.0)]
        cache_dir = os.path.join(self.tmp, "c_seno")
        n = int(1.9013 * SR)
        y, cortes = voz.ensamblar(piezas, n, cache_dir, {}, 12.0)
        self.assertEqual(len(cortes), 1)
        self.assertEqual(medidas.clics(y, [c["t"] for c in cortes]), [])
        duro, _ = voz.ensamblar(piezas, n, cache_dir, {}, 0.05)
        self.assertEqual(len(medidas.clics(duro, [c["t"] for c in cortes])), 1)
        # igual potencia: el nivel en el cruce no se cae más de 1.5 dB
        i = int(1.0013 * SR)
        r = util.rms_db(y[i - 240:i + 240]) - util.rms_db(y[i - 4800:i - 2400])
        self.assertGreater(r, -1.5)

    def test_nivelacion_por_hablante(self):
        x, pal = _voz_sintetica(6.0)
        y = x.astype(np.float64).copy()
        grupos = {"h1": [], "h2": []}
        for j, w in enumerate(pal):
            g = "h2" if j % 2 else "h1"
            grupos[g].append([w["t0"], w["t1"]])
            if g == "h2":
                y[int(w["t0"] * SR):int(w["t1"] * SR)] *= 10 ** (-6 / 20)
        z, info = voz.nivelar(y, grupos, "hablante")
        self.assertAlmostEqual(abs(info["h2"] - info["h1"]), 6.0, delta=1.0)

    def test_desamontonar(self):
        son = [{"t": 1.00, "tipo": "golpe", "fuerza": 3, "origen": "cues:a", "sonido": "musica_original:impacto",
                "gan_db": 0, "pan": 0, "prioridad": 3},
               {"t": 1.03, "tipo": "golpe", "fuerza": 2, "origen": "graficos:b", "sonido": "musica_original:golpe",
                "gan_db": 0, "pan": 0, "prioridad": 2},
               {"t": 1.05, "tipo": "pop", "fuerza": 2, "origen": "luz:c", "sonido": "musica_original:pop",
                "gan_db": 0, "pan": 0, "prioridad": 1},
               {"t": 1.07, "tipo": "brillo", "fuerza": 1, "origen": "luz:d", "sonido": "musica_original:cristal",
                "gan_db": 0, "pan": 0, "prioridad": 1},
               {"t": 1.09, "tipo": "click", "fuerza": 1, "origen": "acciones:e", "sonido": "musica_original:clic_ui",
                "gan_db": 0, "pan": 0, "prioridad": 2}]
        out, notas = eventos.desamontonar(son, 0.12, 2, 0.08)
        self.assertLessEqual(eventos.max_en_ventana([s["t"] for s in out], 0.12), 2)
        self.assertIn("musica_original:impacto", [s["sonido"] for s in out])
        self.assertNotIn("musica_original:golpe", [s["sonido"] for s in out])      # misma familia, < 150 ms
        self.assertTrue(any("-6 dB" in s["origen"] for s in out))
        self.assertGreaterEqual(len(notas), 3)

    def test_prohibidos_al_final_y_campanita_acustica(self):
        son = [{"t": 9.2, "tipo": "exito", "fuerza": 2, "origen": "cues:fin", "sonido": "musica_original:exito",
                "gan_db": 0, "pan": 0, "prioridad": 3},
               {"t": 9.5, "tipo": "x", "fuerza": 1, "origen": "manual", "sonido": "archivo:sfx/ding.wav",
                "gan_db": 0, "pan": 0, "prioridad": 4},
               {"t": 4.0, "tipo": "exito", "fuerza": 2, "origen": "cues:mitad", "sonido": "musica_original:exito",
                "gan_db": 0, "pan": 0, "prioridad": 3}]
        out, notas = eventos.limpiar_final(son, 10.0, esquema.normalizar({})["sfx"]["prohibidos_al_final"])
        finales = [s for s in out if s["t"] >= 7.0]
        self.assertFalse(any(eventos.es_prohibido(s, esquema.PROHIBIDOS_DEFECTO) for s in finales))
        self.assertEqual(out[2]["sonido"], "musica_original:exito")                # a mitad del video sí se vale
        self.assertEqual(len(notas), 2)
        # «sin oídos»: una campana (seno de 1318 Hz que decae 1 s) se ve tonal; el golpe del logo, no
        t = np.arange(int(1.5 * SR)) / SR
        campana = np.sin(2 * np.pi * 1318.5 * t) * np.exp(-t / 0.5) * 0.5
        self.assertGreater(sfx.tonalidad(np.stack([campana, campana], 1))["tonal_s"], 0.3)
        golpe, _ = sfx.Banco(self.tmp).sonido({"sonido": "musica_original:impacto"})
        self.assertLess(sfx.tonalidad(golpe)["tonal_s"], 0.3)

    def test_ref_de_taller_y_receta_en_capas(self):
        self.assertEqual(eventos.normalizar_ref("de.sfx_golpe@1.0.0"), "taller:de.sfx_golpe@1.0.0")
        self.assertEqual(eventos.normalizar_ref("whoosh"), "musica_original:whoosh")
        self.assertEqual(eventos.normalizar_ref("musica_original:glitch"), "musica_original:glitch")
        carpeta = os.path.join(self.tmp, "el_sonido")
        os.makedirs(carpeta, exist_ok=True)
        with open(os.path.join(carpeta, "receta.json"), "w", encoding="utf-8") as fh:
            json.dump({"motor": "musica_original", "capas": [{"sfx": "golpe", "t": 0.1}, {"sfx": "boom", "t": 0.1,
                                                                                          "gan_db": -9}],
                       "ancla": 0.1, "semilla": 2}, fh)
        el = mock.Mock(carpeta=carpeta, manifest={})
        with mock.patch("videostudio.taller.resolver", return_value=el):
            x, ancla = sfx.Banco(self.tmp).sonido({"sonido": "taller:usr.golpe@1.0.0"})
        self.assertAlmostEqual(ancla, 0.1)
        self.assertLess(float(np.abs(x[: int(0.09 * SR)]).max()), 1e-6)            # nada antes de su capa

    def test_editar_pista_salto_y_estirado(self):
        """Pista de 11 s (120 bpm, golpe final en 9.0): entra en un tiempo fuerte ±20 ms y termina en el golpe
        final ±1 cuadro, con salto (sobra pista) y repitiendo (falta pista)."""
        ruta = os.path.join(self.tmp, "pista.wav")
        _pista_clic(ruta, 11.0, 120.0, 9.0)
        cd = os.path.join(self.tmp, "c_pista")
        for T_in, T_fin, total in ((0.8, 5.37, 6.5), (0.5, 14.13, 15.0)):
            r = musica.editar_pista(ruta, T_in, T_fin, total, cd, cortes=[2.5], voz=[])
            x = r["x"]
            self.assertEqual(x.shape, (int(round(total * SR)), 2))
            self.assertLess(abs(musica.arranque(x, T_in) - T_in), 0.020, r["edicion"])
            self.assertLess(abs(musica.arranque(x, T_fin) - T_fin), 1 / 30, r["edicion"])
            self.assertTrue(r["edicion"]["golpe_final_detectado"])
            self.assertTrue(r["edicion"]["saltos"])
            self.assertLessEqual(abs(r["edicion"]["s"] - 1), 0.04)

    def test_golpe_final_y_refinado(self):
        ruta = os.path.join(self.tmp, "pista2.wav")
        _pista_clic(ruta, 11.0, 120.0, 9.0)
        y = util.leer(ruta, canales=2)
        t, ok = musica.golpe_final_pista(y)
        self.assertTrue(ok)
        self.assertLess(abs(t - 9.0), 0.005)
        self.assertLess(abs(musica.refinar_tiempos(y, [4.011])[0] - 4.0), 0.003)


# ====================================================================== render completo (corto)
class TestRender(_Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        x, cls.pal_fuente = _voz_sintetica(7.0)
        cls.wav_voz = os.path.join(cls.tmp, "voz.wav")
        _escribir_wav(cls.wav_voz, x)
        cls.video = os.path.join(cls.tmp, "habla.mp4")
        _video_con_audio(cls.video, cls.wav_voz, 7.0)

    def _plan_habla(self, ap: dict, extra: dict | None = None):
        tomas = [(0.0, 2.3), (2.6, 4.4), (4.8, 6.9)]
        data = {"formato": "deveyes/plan@1", "proyecto": {"ancho": 160, "alto": 284, "fps": 30},
                "fuentes": {"A": self.video},
                "timeline": [{"tomas": [{"fuente": "A", "inicio": a, "dur": round(b - a, 3)} for a, b in tomas]}]}
        pal, t = [], 0.0
        for a, b in tomas:      # palabras en tiempo de SALIDA (lo que daría la línea de F)
            for w in self.pal_fuente:
                if a <= w["t0"] and w["t1"] <= b:
                    pal.append(dict(w, k=len(pal), t0=round(t + w["t0"] - a, 4), t1=round(t + w["t1"] - a, 4)))
            t += b - a
        cues = [{"id": "c1", "t": 0.2, "tipo": "golpe", "fuerza": 3}, {"id": "c2", "t": 2.3, "tipo": "whip"},
                {"id": "c3", "t": 3.6, "tipo": "remate", "fuerza": 3}, {"id": "logo", "t": 5.1, "tipo": "logo",
                                                                        "fuerza": 3},
                {"id": "fin", "t": 5.4, "tipo": "notificacion", "fuerza": 2}]
        plan = self._plan(data, dict({"cues": cues, "audio_pro": ap,
                                      "luz": {"eventos": [{"t": 1.0, "efecto": "flash", "fuerza": 2},
                                                          {"t": 4.0, "efecto": "pulso"}]},
                                      "graficos": [{"id": "kar", "elemento": "usr.karaoke_prueba@1.0.0", "t_in": 0},
                                                   {"id": "s", "elemento": "usr.sticker@1.0.0", "t_in": 1.6}]},
                                     **(extra or {})), carpeta="habla")
        return plan, {"palabras": pal}

    def test_render_entrevista_cumple(self):
        ap = {"voz": {"cadena": "entrevista"}, "musica": {"original": {"estilo": "energetica", "semilla": 2},
                                                          "entra": {"t": 0.6}},
              "silencios_dramaticos": [{"cue": "c3", "dur": 0.3}]}
        plan, ln = self._plan_habla(ap)
        with mock.patch.object(eventos, "linea_de", return_value=ln):
            wav, hit = audio_pro.render(plan, self.cache, log=lambda *a: None)
            self.assertFalse(hit)
            wav2, hit2 = audio_pro.render(plan, self.cache, log=lambda *a: None)
        self.assertTrue(hit2)
        self.assertEqual(wav, wav2)
        carpeta = audio_pro.carpeta_stems(wav)
        with open(os.path.join(carpeta, "informe.json"), encoding="utf-8") as fh:
            inf = json.load(fh)
        y = util.leer(wav)
        self.assertEqual(y.shape, (int(round(plan.total * SR)), 2))
        self.assertLessEqual(abs(inf["lufs_i"] - (-14.0)), 0.5)
        self.assertLessEqual(inf["tp"], -1.0)
        self.assertTrue(callable(audio_pro.verificar))             # el submódulo no tapa la función pública
        v = audio_pro.verificar(carpeta)
        self.assertGreaterEqual(v["pct_ok"], 95.0, v)
        self.assertEqual(inf["palabras_origen"], "linea")
        self.assertEqual(inf["voz"]["clics_en_cortes"], [])
        self.assertEqual(inf["voz"]["cortes"], 2)
        self.assertLessEqual(inf["sfx"]["max_en_ventana"], 2)
        self.assertEqual(inf["sfx"]["prohibidos_al_final"], [])
        self.assertTrue(inf["sfx"]["cambiados_al_final"])          # la notificación del final se cambió
        self.assertLess(abs(inf["musica"]["entrada_error_ms"]), 20.0)
        self.assertLess(abs(inf["musica"]["final_error_ms"]), 1000 / 30)
        self.assertEqual(inf["musica"]["final"], 5.1)               # el golpe final cae en el logo
        # los stems suman la mezcla (antes del fundido final)
        suma = sum(util.leer(os.path.join(carpeta, f"{k}.flac"), canales=2) for k in ("voz", "musica", "sfx"))
        n = min(suma.shape[0], y.shape[0]) - int(0.06 * SR)
        self.assertLess(util.rms_db(suma[:n] - y[:n]) - util.rms_db(y[:n]), -30)
        # karaoke y pulso de luz no suenan; el sticker y el flash sí
        with open(os.path.join(carpeta, "eventos_sonido.json"), encoding="utf-8") as fh:
            ev = json.load(fh)["eventos"]
        origenes = " ".join(e["origen"] for e in ev)
        self.assertNotIn("kar", origenes)
        self.assertNotIn("pulso", origenes)
        self.assertIn("graficos:s", origenes)
        self.assertIn("luz:flash", origenes)
        with mock.patch.object(eventos, "linea_de", return_value=ln):
            rep = audio_pro.informe(plan, self.cache)               # lo que lee el crítico
        self.assertEqual(rep["carpeta"], carpeta)
        self.assertGreaterEqual(rep["voz_sobre_resto_db_min"], 10.0)
        # el crítico pasa el plan crudo (dict): mismos eventos que con el Plan normalizado
        crudos = audio_pro.eventos_visuales(dict(plan.raw), {"base_dir": plan.base_dir, "linea": ln})
        self.assertEqual([e["sonido"] for e in crudos], [e["sonido"] for e in ev])
        png = medidas.espectrograma(carpeta, os.path.join(self.tmp, "espectro.png"))
        self.assertTrue(os.path.getsize(png) > 10000)

    def test_clave_cambia_con_el_codigo(self):
        from videostudio.audio_pro import mezcla
        plan, ln = self._plan_habla({"musica": {}})
        with mock.patch.object(eventos, "linea_de", return_value=ln):
            evs, info = eventos.recolectar(plan)
        spec = esquema.normalizar(plan.raw["audio_pro"])
        k1 = mezcla.clave_render(plan, spec, evs, info)
        with mock.patch.object(mezcla, "huella_codigo", return_value="otra"):
            k2 = mezcla.clave_render(plan, spec, evs, info)
        self.assertNotEqual(k1, k2)

    def test_sin_audio_pro_es_el_audio_clasico(self):
        """Plan sin `audio_pro`: activo() es False y el gancho de render.py usa render_audio (mismo archivo)."""
        from videostudio.engine.audio import render_audio
        plan, _ = self._plan_habla({})
        del plan.raw["audio_pro"]
        self.assertFalse(audio_pro.activo(plan))
        a, _ = render_audio(plan, self.cache)
        b, hit = (audio_pro.render(plan, self.cache) if audio_pro.activo(plan) else render_audio(plan, self.cache))
        self.assertEqual(a, b)
        self.assertTrue(hit)
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "engine", "render.py"),
                  encoding="utf-8") as fh:
            src = fh.read()
        if "audio_pro" in src:      # cuando N escriba el gancho, que sea condicional
            self.assertIn("audio_pro.activo(plan)", src)

    def test_multiclip_mono44_y_sin_audio(self):
        """Clips sin voz (ambiente mono 44.1 kHz y uno sin audio) + música original: no truena y sale 48 kHz estéreo."""
        c1 = os.path.join(self.tmp, "c1.mp4")
        c2 = os.path.join(self.tmp, "c2.mp4")
        amb = os.path.join(self.tmp, "amb.wav")
        rng = np.random.default_rng(5)
        _escribir_wav(amb, (rng.standard_normal(int(3 * SR)) * 0.05).astype(np.float32))
        _video_con_audio(c1, amb, 3.0, mono44=True)
        _video_con_audio(c2, None, 2.0)
        data = {"formato": "deveyes/plan@1", "proyecto": {"ancho": 160, "alto": 284, "fps": 30},
                "fuentes": {"C1": c1, "C2": c2},
                "timeline": [{"tomas": [{"fuente": "C1", "inicio": 0.0, "dur": 2.5},
                                        {"fuente": "C2", "inicio": 0.0, "dur": 1.9}]}]}
        plan = self._plan(data, {"audio_pro": {"musica": {"original": {"estilo": "juego"}}}}, carpeta="multi")
        wav, _ = audio_pro.render(plan, self.cache, log=lambda *a: None)
        with open(os.path.join(os.path.dirname(wav), "informe.json"), encoding="utf-8") as fh:
            inf = json.load(fh)
        self.assertEqual(inf["voz"]["piezas"], 0)
        self.assertIn("c1.mp4", inf["voz"]["rutas_ambiente"])
        self.assertTrue(any("c2.mp4" in a and "no tiene audio" in a for a in inf["avisos"]))
        self.assertLessEqual(abs(inf["lufs_i"] + 14.0), 0.5)
        self.assertLessEqual(inf["tp"], -1.0)
        self.assertEqual(util.leer(wav).shape, (int(round(plan.total * SR)), 2))

    def test_eventos_visuales_acciones_de_a2(self):
        """Clic, tecleo (un clic por tecla, 0.09 s) y trazo de `<video>.eventos.json`, en tiempo de salida."""
        base = os.path.splitext(self.video)[0]
        with open(base + ".eventos.json", "w", encoding="utf-8") as fh:
            json.dump([{"t": 2.7, "tipo": "click", "caja": [120, 10, 20, 20]},
                       {"t": 3.0, "tipo": "escribir", "caja": [10, 10, 50, 20], "texto": "hola"},
                       {"t": 5.0, "tipo": "trazo", "caja": [10, 100, 80, 80]}], fh)
        try:
            plan, ln = self._plan_habla({"musica": {}})
            with mock.patch.object(eventos, "linea_de", return_value=ln):
                ev = audio_pro.eventos_visuales(plan)
        finally:
            os.remove(base + ".eventos.json")
        acc = [e for e in ev if e["origen"].startswith("acciones:")]
        tiempos = sorted(round(e["t"], 3) for e in acc)
        self.assertIn(round(2.3 + (2.7 - 2.6), 3), tiempos)                       # clic en la toma 2
        tecleo = sorted(e["t"] for e in acc if e["tipo"] == "escribir")
        self.assertEqual(len(tecleo), 4)
        self.assertAlmostEqual(tecleo[1] - tecleo[0], 0.09, places=3)
        clic = [e for e in acc if e["tipo"] == "click"][0]
        self.assertGreater(clic["pan"], 0.3)                                       # la caja está a la derecha
        self.assertLessEqual(eventos.max_en_ventana([e["t"] for e in ev], 0.12), 2)


if __name__ == "__main__":
    unittest.main()
