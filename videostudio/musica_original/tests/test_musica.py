# -*- coding: utf-8 -*-
"""Pruebas de la música y efectos originales. Cortas (pistas de 2-4.5 s) para que corran rápido y sin red.

    python -W ignore -m unittest videostudio.musica_original.tests.test_musica
"""
from __future__ import annotations

import io
import json
import os
import shutil
import tempfile
import unittest
import wave
from contextlib import redirect_stdout

import numpy as np

from videostudio.musica_original import (ESTILOS, SFX, agachar, curva_agache, dsp, elegir_rejilla, generar_musica,
                                         generar_sfx, mezclar, musica_en_carpeta, ruta_beats, sintetizar_sfx)
from videostudio.musica_original.__main__ import main as cli

SR = 48000


def _leer(ruta: str) -> tuple[np.ndarray, int, int]:
    with wave.open(ruta, "rb") as w:
        sr, ch, n = w.getframerate(), w.getnchannels(), w.getnframes()
    return dsp.leer_audio(ruta), sr, ch


def _desfase(mezcla: np.ndarray, parte: np.ndarray, t: float, busca: float = 0.02) -> float:
    """Retraso (s) con que `parte` aparece dentro de `mezcla` cerca de `t` (correlación de lo agudo, > 1.5 kHz)."""
    a = dsp.filtrar(mezcla.mean(axis=1), "hp", 1500)
    b = dsp.filtrar(parte.mean(axis=1), "hp", 1500)
    i0, i1 = int((t - 0.005) * SR), int((t + 0.06) * SR)
    L = int(busca * SR)
    lags = np.arange(-L, L + 1)
    c = [float(np.dot(a[i0 + k:i1 + k], b[i0:i1])) for k in lags]
    return float(lags[int(np.argmax(c))] / SR)


def _arranque(y: np.ndarray, t: float, busca: float = 0.03) -> float:
    """Segundo donde arranca el transitorio más fuerte cerca de `t`:
    máximo de energía (2 ms después) / energía (10 ms antes)."""
    e = (y ** 2).sum(axis=1)
    cs = np.concatenate([[0.0], np.cumsum(e)])
    pre, post = int(0.010 * SR), int(0.002 * SR)
    i0, i1 = max(pre, int((t - busca) * SR)), min(len(e) - post, int((t + busca) * SR))
    i = np.arange(i0, i1)
    despues = (cs[i + post] - cs[i]) / post
    antes = (cs[i] - cs[i - pre]) / pre
    return float(i[np.argmax(despues / (antes + 1e-9))] / SR)


class TestMusica(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="mo_test_")
        cls.golpes = [0.0, 1.37, 2.5, 3.1]
        cls.r = generar_musica(os.path.join(cls.tmp, "a.wav"), duracion=4.5, estilo="energetica", bpm=120,
                               golpes=cls.golpes, semilla=3, stems=os.path.join(cls.tmp, "stems"))
        cls.y, cls.sr, cls.ch = _leer(cls.r["ruta"])

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_duracion_exacta_y_formato(self):
        self.assertEqual(self.sr, 48000)
        self.assertEqual(self.ch, 2)
        self.assertLessEqual(abs(self.y.shape[0] - round(4.5 * SR)), 1)
        self.assertTrue(np.all(np.isfinite(self.y)))
        self.assertAlmostEqual(self.r["dur"], 4.5, places=4)

    def test_pico_y_sonoridad(self):
        self.assertLessEqual(dsp.pico_dbfs(self.y), -1.0)
        self.assertLess(dsp.pico_dbtp(self.y), -1.0)
        self.assertLess(self.r["pico_dbtp"], -1.0)
        self.assertLess(abs(self.r["lufs"] - (-14.5)), 1.0)
        self.assertLess(abs(np.mean(self.y)), 1e-3)          # sin DC

    def test_golpes_en_su_muestra(self):
        imp = _leer(self.r["stems"]["impactos"])[0]
        agudo = dsp.filtrar(self.y, "hp", 2000)
        for t in self.golpes:
            self.assertIn(round(t, 4), self.r["golpes"])
        for t in self.golpes[1:]:
            with self.subTest(golpe=t):
                self.assertLessEqual(abs(_arranque(imp, t) - t), 0.002)          # el impacto arranca en su muestra
                self.assertLessEqual(abs(_desfase(self.y, imp, t)), 0.002)       # y la mezcla no lo movió
                if t not in self.r["principales"]:                              # sin subida encima: se ve en la mezcla
                    self.assertLessEqual(abs(_arranque(agudo, t) - t), 0.002)

    def test_subida_termina_en_el_golpe(self):
        self.assertTrue(self.r["principales"])
        sube = _leer(self.r["stems"]["subidas"])[0]
        for p in self.r["principales"]:
            self.assertIn(round(p, 3), [r[1] for r in self.r["risers"]])
            antes = dsp.rms_dbfs(sube[int((p - 0.05) * SR):int(p * SR)])
            despues = dsp.rms_dbfs(sube[int(p * SR) + 2:int((p + 0.05) * SR)])
            self.assertGreater(antes, despues + 30)
        suma = sum(_leer(r)[0] for r in self.r["stems"].values())
        self.assertGreater(dsp.rms_dbfs(suma), dsp.rms_dbfs(self.y) - 6)

    def test_final_cae_a_silencio(self):
        y = self.y
        n = y.shape[0]
        r = [dsp.rms_dbfs(y[n - int(a * SR): n - int(b * SR)]) for a, b in ((0.3, 0.2), (0.2, 0.1), (0.1, 0.0))]
        self.assertGreater(r[0], r[1])
        self.assertGreater(r[1], r[2])
        self.assertLess(r[0], dsp.rms_dbfs(y) - 10)            # ya está cayendo, no es una cola sostenida
        self.assertLess(dsp.rms_dbfs(y[-int(0.005 * SR):]), -60)
        self.assertIsNotNone(self.r["final_t"])
        self.assertTrue(0.3 <= 4.5 - self.r["final_t"] <= 1.5)

    def test_sin_huecos(self):
        """Música de principio a fin: ningún tramo de 150 ms bajo −45 dBFS antes del golpe final."""
        y = self.y[: int(self.r["final_t"] * SR)]
        w = int(0.05 * SR)
        rms = np.sqrt(np.mean((y[: len(y) // w * w].reshape(-1, w, 2) ** 2), axis=(1, 2)))
        bajo = 20 * np.log10(rms + 1e-12) < -45
        racha = max((len(s) for s in "".join("1" if b else "0" for b in bajo).split("0")), default=0)
        self.assertLess(racha, 3)

    def test_beats_json(self):
        bj = self.r["beats_json"]
        self.assertEqual(bj, ruta_beats(self.r["ruta"]))
        self.assertTrue(bj.endswith("a.beats.json"))
        with open(bj, encoding="utf-8") as fh:
            d = json.load(fh)
        for k in ("tipo", "dur", "bpm", "primer_beat", "beats_por_compas", "compas_s", "primer_downbeat", "secciones",
                  "golpes", "silencios", "beats", "downbeats", "energia_compas", "beat0", "downbeat0", "motor"):
            self.assertIn(k, d)
        self.assertEqual(d["tipo"], "audio")
        self.assertAlmostEqual(d["bpm"], 120.0)
        self.assertAlmostEqual(d["compas_s"], 2.0, places=3)
        b = np.array(d["beats"])
        self.assertTrue(np.all(np.diff(b) > 0) and b[0] >= 0 and b[-1] < 4.5)
        self.assertTrue(np.allclose(np.diff(b), 0.5, atol=2e-3))
        self.assertEqual(len(d["energia_compas"]), len(d["downbeats"]))
        for s in d["secciones"]:
            self.assertIn(s["tipo"], ("intro", "build", "drop", "break", "medio", "outro"))
            self.assertLess(s["t0"], s["t1"])
        # el resumen del análisis de VideoStudio la acepta como cualquier pista subida
        from videostudio.analysis.compacto import compactar
        c = compactar({"medios": [{"id": "M1", "nombre": "a.wav", "tipo": "audio", "analisis": d}]}, medios=[])
        txt = json.dumps(c, ensure_ascii=False)
        self.assertIn('"bpm": 120.0', txt)

    def test_determinista(self):
        a = generar_musica(os.path.join(self.tmp, "d1.wav"), duracion=2.0, estilo="tecno", golpes=[0, 1.0], semilla=7)
        b = generar_musica(os.path.join(self.tmp, "d2.wav"), duracion=2.0, estilo="tecno", golpes=[0, 1.0], semilla=7)
        c = generar_musica(os.path.join(self.tmp, "d3.wav"), duracion=2.0, estilo="tecno", golpes=[0, 1.0], semilla=8)
        ya, yb, yc = (_leer(r["ruta"])[0] for r in (a, b, c))
        self.assertTrue(np.array_equal(ya, yb))
        self.assertFalse(np.array_equal(ya, yc))

    def test_todos_los_estilos(self):
        for est in ESTILOS:
            with self.subTest(estilo=est):
                r = generar_musica(os.path.join(self.tmp, f"e_{est}.wav"), duracion=2.2, estilo=est, golpes=[0.0, 1.1])
                y = _leer(r["ruta"])[0]
                self.assertLessEqual(abs(y.shape[0] - round(2.2 * SR)), 1)
                self.assertTrue(np.all(np.isfinite(y)))
                self.assertLessEqual(dsp.pico_dbfs(y), -1.0)
                self.assertGreater(dsp.rms_dbfs(y), -30)
                lo, hi, _ = ESTILOS[est]["bpm"]
                self.assertTrue(lo <= r["bpm"] <= hi)

    def test_alias_y_errores(self):
        r = generar_musica(os.path.join(self.tmp, "alias.wav"), duracion=1.5, estilo="trailer")
        self.assertEqual(r["estilo"], "epica")
        with self.assertRaises(ValueError):
            generar_musica(os.path.join(self.tmp, "x.wav"), duracion=2, estilo="polka")
        with self.assertRaises(ValueError):
            generar_musica(os.path.join(self.tmp, "x.wav"), duracion=2, final="campanitas")

    def test_secciones_del_usuario_y_fundido(self):
        r = generar_musica(os.path.join(self.tmp, "sec.wav"), duracion=3.0, estilo="suave", final="fundido",
                           secciones=[["intro", 0, 1.0], {"t0": 1.0, "t1": 3.0, "tipo": "drop"}])
        self.assertIsNone(r["final_t"])
        self.assertEqual([s["tipo"] for s in r["secciones"]][:2], ["intro", "drop"])
        y = _leer(r["ruta"])[0]
        self.assertLess(dsp.rms_dbfs(y[-int(0.05 * SR):]), dsp.rms_dbfs(y) - 15)

    def test_rejilla_ajusta_golpes(self):
        rej, err = elegir_rejilla([0, 3.2, 7.5, 12], ESTILOS["juego"]["bpm"])
        self.assertAlmostEqual(rej.bpm, 150.0, places=2)
        self.assertLessEqual(err, 0.0031)
        rej, err = elegir_rejilla([0, 1.2, 3.8, 4.4, 5.0, 5.6, 6.4, 9.6, 11.2, 13.6], ESTILOS["juego"]["bpm"])
        self.assertAlmostEqual(rej.bpm, 150.0, places=2)
        self.assertLess(err, 1e-6)

    def test_respaldo_sin_numba(self):
        antes = dsp.numba_activo()
        try:
            dsp.usar_numba(False)
            r = generar_musica(os.path.join(self.tmp, "sin_numba.wav"), duracion=1.5, estilo="juego", golpes=[0])
            self.assertFalse(r["numba"])
            y = _leer(r["ruta"])[0]
            self.assertTrue(np.all(np.isfinite(y)))
            self.assertGreater(dsp.rms_dbfs(y), -30)
        finally:
            dsp.usar_numba(antes)

    def test_cache_en_carpeta(self):
        d = os.path.join(self.tmp, "cache")
        a = musica_en_carpeta(d, duracion=1.5, estilo="alegre", golpes=[0])
        b = musica_en_carpeta(d, duracion=1.5, estilo="alegre", golpes=[0])
        self.assertFalse(a["desde_cache"])
        self.assertTrue(b["desde_cache"])
        self.assertEqual(a["ruta"], b["ruta"])

    def test_cli(self):
        sal = os.path.join(self.tmp, "cli.wav")
        with redirect_stdout(io.StringIO()) as f:
            cli(["musica", "--dur", "1.6", "--estilo", "juego", "--golpes", "0,0.8", sal])
        self.assertTrue(os.path.isfile(sal) and os.path.isfile(ruta_beats(sal)))
        self.assertIn('"bpm"', f.getvalue())


class TestSfx(unittest.TestCase):
    def test_cada_efecto_corto_y_con_sonido(self):
        for nombre in SFX:
            with self.subTest(sfx=nombre):
                x, ancla = sintetizar_sfx(nombre)
                dur = x.shape[0] / SR
                self.assertTrue(np.all(np.isfinite(x)))
                self.assertLessEqual(dur, 1.7)
                self.assertLessEqual(dsp.pico_dbfs(x), -1.0)
                self.assertGreater(dsp.pico_dbfs(x), -1.2)
                self.assertGreater(dsp.rms_dbfs(x), -35)
                self.assertTrue(0.0 <= ancla <= dur)

    def test_sin_colas_largas(self):
        for nombre, maximo in (("exito", 0.6), ("notificacion", 0.4), ("check", 0.7), ("clic_ui", 0.1), ("pop", 0.2),
                               ("cristal", 0.6)):
            with self.subTest(sfx=nombre):
                x, _ = sintetizar_sfx(nombre)
                self.assertLessEqual(x.shape[0] / SR, maximo)
                self.assertLess(dsp.rms_dbfs(x[-int(0.03 * SR):]), dsp.rms_dbfs(x) - 12)

    def test_check_es_swish_mas_exito(self):
        x, ancla = sintetizar_sfx("check")
        self.assertAlmostEqual(ancla, 0.03)
        # el arpegio aporta tonos claros de do-mi-sol-do (523/659/784/1047 Hz)
        esp = np.abs(np.fft.rfft(x.mean(axis=1)))
        f = np.fft.rfftfreq(x.shape[0], 1 / SR)
        for nota in (523.25, 659.25, 783.99, 1046.5):
            banda = (f > nota - 15) & (f < nota + 15)
            vecino = (f > nota + 60) & (f < nota + 120)
            self.assertGreater(esp[banda].max(), 3 * np.median(esp[vecino]))

    def test_generar_y_errores(self):
        tmp = tempfile.mkdtemp(prefix="mo_sfx_")
        try:
            r = generar_sfx("riser", os.path.join(tmp, "r.wav"), dur=0.8)
            y, sr, ch = _leer(r["ruta"])
            self.assertEqual((sr, ch), (48000, 2))
            self.assertEqual(y.shape[0], round(0.8 * SR))
            self.assertAlmostEqual(r["ancla"], 0.8)
            r = generar_sfx("trazo", os.path.join(tmp, "t.wav"))          # alias de swish
            self.assertEqual(r["nombre"], "swish")
            with self.assertRaises(ValueError):
                generar_sfx("campana", os.path.join(tmp, "c.wav"))
            with self.assertRaises(TypeError):
                generar_sfx("pop", os.path.join(tmp, "p.wav"), color="rojo")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_determinista(self):
        a, _ = sintetizar_sfx("glitch", semilla=4)
        b, _ = sintetizar_sfx("glitch", semilla=4)
        c, _ = sintetizar_sfx("glitch", semilla=5)
        self.assertTrue(np.array_equal(a, b))
        self.assertFalse(np.array_equal(a, c))


class TestMezcla(unittest.TestCase):
    @staticmethod
    def _escenario():
        rng = np.random.default_rng(1)
        n = 3 * SR
        musica = dsp.filtrar(rng.standard_normal((n, 2)), "lp", 12000) * 0.1
        voz = np.zeros(n)
        i0, i1 = SR, 2 * SR
        t = np.arange(i1 - i0) / SR
        # «voz» sostenida (como una frase): tono con armónico y un vibrato de volumen suave
        tono = np.sin(2 * np.pi * 180 * t) + 0.5 * np.sin(2 * np.pi * 900 * t)
        voz[i0:i1] = tono * 0.05 * (0.8 + 0.2 * np.sin(2 * np.pi * 4 * t))
        return musica, voz

    def test_agache_por_bandas(self):
        musica, voz = self._escenario()
        voz = voz * 10 ** ((-16 - dsp.lufs(voz)) / 20)
        curva = curva_agache(voz)
        self.assertLess(curva[int(0.9 * SR)], 0.05)
        self.assertGreater(curva[int(1.0 * SR)], 0.5)                 # anticipación: ya bajó al empezar la voz
        self.assertLess(curva[int(2.6 * SR)], 0.1)                    # salida suave, pero sale
        d = agachar(musica, curva)
        g0, m0, a0 = dsp.bandas3(musica)
        g1, m1, a1 = dsp.bandas3(d)
        sl = slice(int(1.3 * SR), int(1.8 * SR))
        cambio = [dsp.rms_dbfs(b1[sl]) - dsp.rms_dbfs(b0[sl]) for b0, b1 in ((g0, g1), (m0, m1), (a0, a1))]
        self.assertAlmostEqual(cambio[1], -11.0, delta=1.5)
        self.assertAlmostEqual(cambio[0], -4.5, delta=1.0)
        self.assertAlmostEqual(cambio[2], -4.5, delta=1.0)
        fuera = slice(int(0.2 * SR), int(0.7 * SR))
        self.assertAlmostEqual(dsp.rms_dbfs(d[fuera]) - dsp.rms_dbfs(musica[fuera]), 0.0, delta=0.3)

    def test_mezclar_niveles_y_limitador(self):
        tmp = tempfile.mkdtemp(prefix="mo_mez_")
        try:
            musica, voz = self._escenario()
            golpe = generar_sfx("golpe", os.path.join(tmp, "g.wav"))
            r = mezclar([{"audio": musica, "bus": "musica"}, {"ruta": golpe["ruta"], "t": 0.5, "bus": "fx", "pan": 0.3}],
                        os.path.join(tmp, "m.wav"), voz=[{"audio": voz, "t": 0.0}])
            y = _leer(r["ruta"])[0]
            self.assertEqual(y.shape[0], 3 * SR)
            self.assertLess(abs(r["lufs"] + 14.5), 0.5)
            self.assertLessEqual(r["pico_dbfs"], -1.55)
            self.assertLess(r["pico_dbtp"], -1.0)
            self.assertAlmostEqual(r["agache_max_db"], -11.0, delta=0.6)
            self.assertEqual(set(r["buses"]), {"voz", "musica", "fx"})
            self.assertLess(dsp.rms_dbfs(y[-int(0.004 * SR):]), -50)  # fundido final
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestDsp(unittest.TestCase):
    def test_lufs_contra_ffmpeg(self):
        rng = np.random.default_rng(5)
        x = dsp.filtrar(rng.standard_normal((3 * SR, 2)), "lp", 4000) * 0.1
        x[: SR // 2] *= 0.05
        ref = dsp.medir_ffmpeg(x)
        if ref is None:
            self.skipTest("sin ffmpeg")
        self.assertAlmostEqual(dsp.lufs(x), ref[0], delta=0.15)

    def test_bandas_reconstruyen(self):
        x = np.random.default_rng(2).standard_normal((SR, 2))
        g, m, a = dsp.bandas3(x)
        self.assertLess(np.abs(g + m + a - x).max(), 1e-9)

    def test_limitador(self):
        x = np.random.default_rng(3).standard_normal((SR, 2)) * 0.8
        y, red = dsp.limitar(x, -1.6, -1.4)
        self.assertLessEqual(dsp.pico_dbfs(y), -1.6 + 1e-6)
        self.assertLessEqual(dsp.pico_dbtp(y), -1.4 + 1e-3)
        self.assertGreater(red, 0)


if __name__ == "__main__":
    unittest.main()
