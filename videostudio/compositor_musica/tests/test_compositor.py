# -*- coding: utf-8 -*-
"""python -W ignore -m unittest videostudio.compositor_musica.tests.test_compositor

APPDATA y DEVEYES_CACHE van a una carpeta temporal; si el banco real ya está en la máquina se usa por DEVEYES_SOUNDFONT (solo lectura) y, si
no, las pruebas de audio corren con los sintetizadores (nada se descarga)."""
from __future__ import annotations

import json
import os
import random
import shutil
import tempfile
import unittest

import numpy as np

_REAL = os.path.join(os.environ.get("APPDATA") or "", "DevEyesStudio", "sonidos", "MuseScore_General.sf3")
_AMB: dict = {}
TMP = ""


def setUpModule():
    global TMP
    TMP = tempfile.mkdtemp(prefix="compositor_")
    for k in ("APPDATA", "DEVEYES_CACHE", "DEVEYES_SIN_DESCARGAS", "DEVEYES_SOUNDFONT"):
        _AMB[k] = os.environ.get(k)
    os.environ["APPDATA"] = os.path.join(TMP, "appdata")
    os.environ["DEVEYES_CACHE"] = os.path.join(TMP, "cache")
    os.environ["DEVEYES_SIN_DESCARGAS"] = "1"
    if os.path.isfile(_REAL):
        os.environ["DEVEYES_SOUNDFONT"] = _REAL


def tearDownModule():
    for k, v in _AMB.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    shutil.rmtree(TMP, ignore_errors=True)


from videostudio.compositor_musica import (GENEROS, evaluar, generar, generar_en_carpeta, generos, previa, prompt_para_ia, resolver, validar)  # noqa: E402
from videostudio.compositor_musica import compositor, instrumentos, medidor, motor, partitura, patrones, recetas, sf2, sonidos, teoria  # noqa: E402
from videostudio.musica_original import dsp  # noqa: E402


class Catalogo(unittest.TestCase):
    def test_todos_los_generos_y_variantes_son_validos(self):
        self.assertGreaterEqual(len(GENEROS), 68)
        for g in generos():
            self.assertGreaterEqual(g["variantes"], 2, g["clave"])
            for v in range(g["variantes"]):
                p = validar({"genero": g["clave"], "variante": v})
                self.assertEqual(p["avisos"], [], (g["clave"], v))
                self.assertEqual(p["variante"], v)
                self.assertTrue(any(x["papel"] == "melodia" for x in p["pistas"]) or g["clave"] == "techno")

    def test_rejillas_miden_lo_del_compas(self):
        ok = {"4/4": {16, 12, 8}, "3/4": {12, 6}, "6/8": {12, 6}, "12/8": {12, 24}}
        for k in GENEROS:
            for v in range(recetas.receta(k)["n_variantes"]):
                r = recetas.receta(k, v)
                txt = [t for n, t in patrones.BATERIAS[r["bat"]].items() if "@2" not in n]
                for p in r["pistas"]:
                    if p["papel"] != "melodia" and p["patron"] not in ("walking", "redondas", "sostenido"):
                        txt.append((patrones.BAJOS if p["papel"] == "bajo" else patrones.ACORDES)[p["patron"]])
                for t in txt:
                    if t == "walking":
                        continue
                    for c in patrones.pasos(t):
                        self.assertIn(len(c), ok[r["compas"]], (k, v, t))

    def test_sin_palabras_prohibidas(self):
        import re
        base = os.path.dirname(os.path.dirname(os.path.abspath(partitura.__file__)))
        for f in os.listdir(os.path.join(base, "compositor_musica")):
            if f.endswith(".py"):
                with open(os.path.join(base, "compositor_musica", f), encoding="utf-8") as fh:
                    self.assertIsNone(re.search(r"\bM" + r"N\b", fh.read()), f)

    def test_prompt_corto(self):
        t = prompt_para_ia()
        self.assertLess(len(t), 3600)
        self.assertIn("deveyes-partitura/1", t)
        i = t.index('{"formato"')
        self.assertEqual(validar(t[i:t.index("REJILLAS")])["avisos"], [])


class Resolver(unittest.TestCase):
    def test_espanol_natural(self):
        for txt, g in (("algo tropical para una taquería", "cumbia"), ("elegante", "deep_house"), ("que dé risa", "comedia"), ("como película de espías", "espias"),
                       ("norteño", "norteno"), ("juego", "videojuego_pelea"), ("epica", "epica"), ("tecno", "techno"), ("suave", "lofi"), ("perreo intenso", "reggaeton"),
                       ("música para un gimnasio", "deportiva"), ("de miedo", "terror"), ("un vals para quince años", "vals"), ("corridos tumbados", "corrido_tumbado"),
                       ("tipo Stranger Things", "synthwave"), ("noticiero", "noticias"), ("navidad", "navidena"), ("mariachi", "mariachi")):
            self.assertEqual(resolver(txt)["genero"], g, txt)

    def test_basura(self):
        for x in (None, "", "zzzz qqq", 3, [], {}, "💥" * 50, "a" * 5000):
            r = resolver(x)
            self.assertIn(r["genero"], GENEROS)
            self.assertTrue(0 <= r["confianza"] <= 1)
        self.assertLess(resolver("zzzz qqq")["confianza"], 0.5)

    def test_cada_clave_y_nombre_se_resuelve_a_si_mismo(self):
        for k, g in GENEROS.items():
            self.assertEqual(resolver(k)["genero"], k)
            self.assertEqual(resolver(g["nombre"])["genero"], k)


class Teoria(unittest.TestCase):
    def test_cifrado(self):
        self.assertEqual(teoria.acorde("Am7")["pcs"], (0, 4, 7, 9))
        self.assertEqual(teoria.acorde("Solm")["raiz"], 7)
        self.assertEqual(teoria.acorde("C/E")["bajo"], 4)
        self.assertEqual(teoria.acorde("F#m7b5")["iv"], (0, 3, 6, 10))
        with self.assertRaises(ValueError):
            teoria.acorde("hola")

    def test_digitacion_cabe_en_la_mano(self):
        for n in ("C", "G", "Am", "F#m", "Bb", "E7#9", "Dm9", "Cmaj7", "B7", "Eb"):
            ac = teoria.acorde(n)
            d = teoria.digitacion(ac)
            self.assertGreaterEqual(len(d), 3, n)
            self.assertEqual(d, sorted(d), n)
            self.assertTrue(set(x % 12 for x in d) <= set(ac["pcs"]), n)

    def test_motivo(self):
        m = teoria.leer_motivo("5:.5 b3:1/2 -:1 8':2! A4:1 basura ??? 1")
        self.assertEqual([d for d, _ in m][:4], [0.5, 0.5, 1.0, 2.0])
        self.assertIsNone(m[2][1])


class Tempo(unittest.TestCase):
    def test_cada_corte_cae_en_la_rejilla(self):
        rng = random.Random(4)
        for _ in range(40):
            t, g = 0.0, [0.0]
            while t < 24:
                t += rng.uniform(1.3, 4.5)
                g.append(round(t, 3))
            dur = g[-1] + 1.1
            pr = rng.choice(g[2:-1])
            pl = compositor.planear(validar({"genero": rng.choice(list(GENEROS))}), dur, [{"t": x, "tipo": "principal" if x == pr else "corte"} for x in g])
            b = pl.mapa.beat(pr)
            self.assertAlmostEqual(b, round(b), places=4)                     # el principal, en pulso entero
            self.assertTrue(any(abs(b - c[0]) < 1e-3 for c in pl.compases))   # y en tiempo fuerte
            v = np.diff(pl.mapa.s) / np.diff(pl.mapa.b)
            self.assertLess(float(np.abs(v[:-1] / (60 / pl.bpm) - 1).max()) if len(v) > 1 else 0, 0.4)

    def test_mapa_ida_y_vuelta(self):
        m = compositor.Mapa(0.5, [(0, 0), (8, 4.1), (12, 6.0)])
        for t in (0.3, 4.1, 5.0, 9.0):
            self.assertAlmostEqual(m.t(m.beat(t)), t, places=6)


class Validador(unittest.TestCase):
    def test_parte_del_genero(self):
        p = validar({"genero": "norteño", "tonalidad": "A", "bpm": 120})
        self.assertEqual(p["genero"], "norteno")
        self.assertEqual(p["tono"], 9)
        self.assertEqual(p["acordes"]["A"][0], ["A"])

    def test_perdona(self):
        p = validar({"genero": "rock", "bpm": "rápido", "compas": "13/17", "tonalidad": "H", "acordes": "xx yy", "pistas": [{"instrumento": "flugelhorn de plasma", "papel": "melodia"}, 5, None],
                     "bateria": {"rejilla": {"bombo": "X...", "licuadora": "xxxx"}}, "motivos": {"A": "???"}, "secciones": [{"tipo": "raro"}, 3]})
        self.assertGreaterEqual(len(p["avisos"]), 5)
        self.assertTrue(any(x["papel"] == "bajo" for x in p["pistas"]))

    def test_texto_json_con_cerca(self):
        p = validar('```json\n{"genero": "salsa", "bpm": 95}\n```')
        self.assertEqual(p["genero"], "salsa")

    def test_fuzz(self):
        rng = random.Random(11)
        basura = [None, True, -1, 1e308, float("nan"), float("inf"), "", "x" * 3000, "Am | F", [], {}, [[]], {"a": {"b": [1, None]}}, "💥", b"\x00\xff", "R--- ....", ["x"] * 400, {"t0": "a"}, -0.0, 10 ** 30]
        claves = ["formato", "genero", "variante", "titulo", "bpm", "compas", "tonalidad", "modo", "escala", "swing", "humano", "acordes", "secciones", "pistas", "instrumentos", "bateria",
                  "percusion", "motivos", "motivo", "forma", "golpes", "final", "mezcla", "tipo_golpe", "espacio", "silencio_previo", "bombeo", "acorde_final", "solo_mis_pistas", "partitura", "vinilo"]
        sub = ["papel", "instrumento", "patron", "energia", "oct", "vol", "pan", "n", "dur", "arm", "doblar", "rejilla", "kit", "tipo", "t0", "t1", "compases", "silencio_final", "melodia", "solo", "sin", "acordes", "remate", "reverb"]

        def cosa(prof=0):
            r = rng.random()
            if r < 0.45 or prof > 2:
                return rng.choice(basura)
            if r < 0.7:
                return {rng.choice(sub): cosa(prof + 1) for _ in range(rng.randint(0, 6))}
            if r < 0.9:
                return [cosa(prof + 1) for _ in range(rng.randint(0, 5))]
            return rng.choice(["cumbia", "4/4", "3/4", "bajo", "melodia", "A A' B", "corto", "X.x. x...", "walking", "guitarra", "5:1 3:.5"])
        for i in range(700):
            d = rng.choice(basura) if i % 25 == 0 else {rng.choice(claves): cosa() for _ in range(rng.randint(0, 9))}
            p = validar(d)
            self.assertIn(p["genero"], GENEROS)
            self.assertTrue(p["pistas"])
            self.assertLessEqual(len(p["pistas"]), 18)
            for x in p["pistas"]:
                self.assertIn(x["instrumento"], instrumentos.INSTRUMENTOS)
            if i % 5 == 0:      # y lo que sale se puede componer siempre
                pl = compositor.planear(p, 6.0, p["golpes"], None, p["final"] or "corto", [(1, 2), (None, 3)])
                a = compositor.Arreglo(pl, i).componer()
                for evs in a.notas.values():
                    for t, dur, m, v, _ in evs:
                        self.assertTrue(0 <= t < 6.0 and dur > 0 and 1 <= v <= 127 and np.isfinite(m))

    def test_idempotente_y_json(self):
        p = validar({"genero": "jazz"})
        self.assertIs(validar(p), p)
        json.dumps(p)


class Banco(unittest.TestCase):
    def test_licencia_fijada(self):
        self.assertEqual(len(sonidos.SHA256), 64)
        self.assertTrue(sonidos.URL.startswith("https://ftp.osuosl.org/pub/musescore/"))
        self.assertIn("MIT", sonidos.CREDITOS)

    def test_descarga_mala_no_se_queda(self):
        destino = os.path.join(TMP, "x", "a.bin")
        src = os.path.join(TMP, "src.bin")
        with open(src, "wb") as fh:
            fh.write(b"no soy el banco")
        with self.assertRaises(sonidos.SinBanco):
            sonidos._bajar("file:///" + src.replace("\\", "/"), destino, "0" * 64, 1000)
        self.assertFalse(os.path.exists(destino))
        self.assertEqual([f for f in os.listdir(os.path.dirname(destino))], [])

    @unittest.skipUnless(os.path.isfile(_REAL), "sin banco")
    def test_afinacion(self):
        sf = sf2.abrir(_REAL)
        for bk, pr, key in ((0, 0, 60), (0, 24, 52), (0, 33, 45), (0, 40, 69), (0, 56, 69), (0, 73, 76), (8, 21, 69)):
            x = np.zeros((48000, 2), np.float32)
            sf2.nota(sf, x, 0.0, bk, pr, key, 90, 0.9)
            F = np.abs(np.fft.rfft(x.mean(1) * np.hanning(48000)))
            f0 = dsp.mtof(key)
            e = [F[int(f0 * h) - 6: int(f0 * h) + 7].max() for h in (1, 2, 3)]
            self.assertGreater(max(e), 0.5 * F.max(), (bk, pr))

    @unittest.skipUnless(os.path.isfile(_REAL), "sin banco")
    def test_todas_las_piezas_de_bateria_suenan(self):
        sf = sf2.abrir(_REAL)
        capas = {c for k in instrumentos.KITS.values() for cs in k.values() for c in cs if c[0] != "syn"}
        for c in capas:
            x = np.zeros((24000, 2), np.float32)
            sf2.nota(sf, x, 0.0, *((128, c[1], c[2]) if c[0] == "sf" else (c[1], c[2], c[3])), 100, 0.4)
            self.assertGreater(float(np.abs(x).max()), 0.01, c)

    @unittest.skipUnless(os.path.isfile(_REAL), "sin banco")
    def test_mas_fuerte_es_mas_brillante(self):
        sf = sf2.abrir(_REAL)
        cen = []
        for v in (40, 115):
            x = np.zeros((24000, 2), np.float32)
            sf2.nota(sf, x, 0.0, 0, 56, 67, v, 0.4)
            F = np.abs(np.fft.rfft(x.mean(1))) ** 2
            cen.append((F * np.fft.rfftfreq(24000, 1 / 48000)).sum() / F.sum())
        self.assertGreater(cen[1], cen[0] * 1.1)


class Medidor(unittest.TestCase):
    def test_coincide_con_dsp(self):
        rng = np.random.default_rng(1)
        x = dsp.filtrar(rng.standard_normal((48000 * 4, 2)), "bp", (80, 4000))
        x *= 0.5 / np.abs(x).max()
        self.assertAlmostEqual(medidor.lufs(x), dsp.lufs(x), delta=0.1)
        self.assertAlmostEqual(medidor.pico_dbtp(x), dsp.pico_dbtp(x), delta=0.05)
        y, r = medidor.limitar(x * 6, -1.6, -1.4)
        self.assertLess(medidor.pico_dbtp(y), -1.2)
        self.assertGreater(r, 3)


class Generar(unittest.TestCase):
    def test_contrato(self):
        ruta = os.path.join(TMP, "a.wav")
        g = [0, 2.37, 4.9, {"t": 7.6, "tipo": "principal"}, 10.1, 11.9]
        r = generar(ruta, duracion=13.0, genero="cumbia", golpes=g, semilla=3, voz_tramos=[(2.6, 4.6), (8.0, 9.0)], stems=os.path.join(TMP, "st"))
        from videostudio.musica_original import generar_musica
        b = generar_musica(os.path.join(TMP, "b.wav"), duracion=3.0, golpes=[0, 1.5])
        self.assertTrue(set(b) <= set(r), set(b) - set(r))
        with open(b["beats_json"], encoding="utf-8") as fh:
            jb = json.load(fh)
        with open(r["beats_json"], encoding="utf-8") as fh:
            jr = json.load(fh)
        self.assertTrue(set(jb) <= set(jr), set(jb) - set(jr))
        x = dsp.leer_audio(ruta)
        self.assertEqual(x.shape[0], 13 * 48000)
        self.assertAlmostEqual(r["lufs"], -14.5, delta=0.8)
        self.assertLessEqual(r["pico_dbtp"], -1.0)
        for t in (2.37, 4.9, 7.6, 10.1, 11.9):
            self.assertTrue(any(abs(t - y) < 1e-3 for y in r["golpes"]))
        self.assertEqual(r["principales"], [7.6])
        self.assertTrue(any(abs(c - 7.6) < 0.002 for c in r["compases"]))
        self.assertAlmostEqual(r["risers"][0][1], 7.6, places=3)
        self.assertLess(dsp.rms_dbfs(x[-2400:]), -45)
        for d in r["analisis"]["notas"].values():            # nadie canta encima de quien habla
            if d["papel"] == "melodia":
                for t, du, m, v in d["eventos"]:
                    self.assertFalse(any(t < b_ and t + du > a for a, b_ in ((2.6, 4.6), (8.0, 9.0))), t)
        s = sum(dsp.leer_audio(f) for f in r["stems"].values()) * 10 ** (r["stems_atenuacion_db"] / 20)
        self.assertGreater(np.corrcoef(s[:, 0], x[:, 0])[0, 1], 0.97)
        e = evaluar(ruta, r)
        self.assertLess(e["medidas"]["golpe_error_ms"], 16)
        self.assertGreaterEqual(e["puntaje"], 70)

    def test_determinista_y_semillas(self):
        a = generar(os.path.join(TMP, "d1.wav"), duracion=4, genero="bossa_nova", semilla="hola")
        b = generar(os.path.join(TMP, "d2.wav"), duracion=4, genero="bossa_nova", semilla="hola")
        with open(a["ruta"], "rb") as f1, open(b["ruta"], "rb") as f2:
            self.assertEqual(f1.read(), f2.read())
        c = generar(os.path.join(TMP, "d3.wav"), duracion=4, genero="bossa_nova", semilla="otra", variante=a["variante"])
        self.assertNotEqual([e for d in a["analisis"]["notas"].values() for e in d["eventos"]], [e for d in c["analisis"]["notas"].values() for e in d["eventos"]])

    def test_partitura_ia(self):
        p = {"genero": "comedia", "bpm": 110, "tonalidad": "F", "motivos": {"A": "1:.5 3:.5 5:1 6:.5 5:.5 -:1"}, "forma": "A A'", "bateria": {"kit": "orquesta", "rejilla": {"woodblock": "x..x ..x. x... x..."}},
             "pistas": [{"papel": "bajo", "instrumento": "tuba", "patron": "R... 5... R... 5..."}, {"papel": "melodia", "instrumento": "fagot"}, {"papel": "acordes", "instrumento": "pizzicato", "patron": "..x. ..x. ..x. ..x."}],
             "secciones": [{"tipo": "intro", "t0": 0, "t1": 2}, {"tipo": "build", "t0": 2, "t1": 5, "silencio_final": 1}, {"tipo": "drop", "t0": 5, "t1": 8}]}
        r = generar(os.path.join(TMP, "p.wav"), duracion=8, partitura=p)
        self.assertEqual(r["avisos"], [] if r["banco"] else r["avisos"])
        self.assertEqual([s["tipo"] for s in r["secciones"]][:3], ["intro", "build", "drop"])
        self.assertEqual(len(r["analisis"]["silencios"]) >= 1, True)

    def test_finales_entrada_y_errores(self):
        for f in ("seco", "fundido"):
            r = generar(os.path.join(TMP, "f.wav"), duracion=3, genero="house", final=f)
            self.assertEqual(r["final"], f)
        r = generar(os.path.join(TMP, "e.wav"), duracion=6, genero="pop", entrada=1.5, golpes=[1.5, 4.0], bpm=120)
        x = dsp.leer_audio(r["ruta"])
        self.assertEqual(x.shape[0], 6 * 48000)
        self.assertEqual(float(np.abs(x[: int(1.49 * 48000)]).max()), 0.0)
        self.assertIn(1.5, r["golpes"])
        for k in ({"duracion": 0.1}, {"duracion": float("nan")}, {"duracion": 5, "final": "raro"}, {"duracion": 9999}):
            with self.assertRaises(ValueError):
                generar(os.path.join(TMP, "z.wav"), **k)

    def test_secciones_del_que_llama(self):
        r = generar(os.path.join(TMP, "s.wav"), duracion=6, genero="funk", secciones=[["intro", 0, 2], {"tipo": "drop", "t0": 2, "t1": 5, "energia": "x"}, {"t0": 5}, "outro", 7, None])
        self.assertEqual(r["secciones"][1]["tipo"], "drop")

    def test_muy_corta_y_golpes_raros(self):
        r = generar(os.path.join(TMP, "c.wav"), duracion=0.8, genero="trap", golpes=[0, 0.4, "x", None, float("nan"), 99, {"t": 0.2, "fuerza": 50}])
        self.assertTrue(os.path.isfile(r["ruta"]))
        self.assertTrue(r["avisos"])

    def test_carpeta_y_previa(self):
        c = os.path.join(TMP, "carp")
        a = generar_en_carpeta(c, duracion=2.5, genero="ocho_bits", golpes=[0, 1.2])
        b = generar_en_carpeta(c, duracion=2.5, genero="ocho_bits", golpes=[0, 1.2])
        self.assertFalse(a["desde_cache"])
        self.assertTrue(b["desde_cache"])
        self.assertEqual(a["ruta"], b["ruta"])
        p = previa("samba", duracion=3)
        self.assertTrue(p["ruta"].startswith(os.environ["DEVEYES_CACHE"]))
        self.assertTrue(previa("samba", duracion=3)["desde_cache"])

    def test_sin_banco_y_sin_numba_no_truena(self):
        v = os.environ.pop("DEVEYES_SOUNDFONT", None)
        try:
            r = generar(os.path.join(TMP, "sb.wav"), duracion=2.0, genero="mariachi")
            self.assertFalse(r["banco"])
            self.assertTrue(any("sintetizadores" in a for a in r["avisos"]))
            self.assertGreater(dsp.rms_dbfs(dsp.leer_audio(r["ruta"])), -40)
        finally:
            if v:
                os.environ["DEVEYES_SOUNDFONT"] = v
        estaba = dsp.numba_activo()
        try:
            dsp.usar_numba(False)
            r = generar(os.path.join(TMP, "sn.wav"), duracion=1.5, genero="pop")
            self.assertFalse(r["numba"])
            self.assertLessEqual(r["pico_dbtp"], -0.9)
        finally:
            dsp.usar_numba(estaba)


class Critico(unittest.TestCase):
    def test_encuentra_defectos(self):
        n = 48000 * 6
        ruta = os.path.join(TMP, "malo.wav")
        x = np.tile(np.sign(np.sin(2 * np.pi * 440 * np.arange(n) / 48000))[:, None], (1, 2)) * 0.999
        x[48000 * 2:48000 * 3] = 0
        dsp.escribir_wav(ruta, x)
        ev = [[i * 0.1, 0.09, 60.0, 90] for i in range(50)]
        info = {"golpes": [3.5], "final_t": 5.5, "secciones": [], "analisis": {"notas": {"a": {"instrumento": "piano", "papel": "acordes", "eventos": ev}}, "acordes": [[0, 6, [1, 5, 8], "C#"]], "escala": [1, 3, 5, 6, 8, 10, 0],
                                                                                   "perfil": "pop", "humano": 0.5}}
        e = evaluar(ruta, info)
        t = " ".join(e["problemas"])
        self.assertLess(e["puntaje"], 50)
        for palabra in ("pico real", "silencio", "MIDI barato", "mono", "acorde"):
            self.assertIn(palabra, t)


if __name__ == "__main__":
    unittest.main()
