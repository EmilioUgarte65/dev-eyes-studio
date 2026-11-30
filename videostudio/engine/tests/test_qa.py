# -*- coding: utf-8 -*-
"""Pruebas de la calidad de salida (9-nov-2026): engine/qa.py (medir y corregir audio, huecos, hoja de contacto,
revisión del MP4, copia ligera para WhatsApp) y la codificación entregable del motor (yuv420p tv bt709, nivel
medido, presets de WhatsApp, medidas pares). Medios sintéticos chicos con ffmpeg lavfi; sin red.

    python -W ignore -m unittest videostudio.engine.tests.test_qa
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

import numpy as np

from videostudio.engine import ffmpeg as ff
from videostudio.engine import qa

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _ff(*a):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *[str(x) for x in a]], check=True, creationflags=NO_WINDOW)


def _probe_v(ruta) -> dict:
    p = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", ruta],
                       capture_output=True, text=True, creationflags=NO_WINDOW)
    d = json.loads(p.stdout)
    v = next(s for s in d["streams"] if s["codec_type"] == "video")
    a = next((s for s in d["streams"] if s["codec_type"] == "audio"), None)
    return {"v": v, "a": a, "fmt": d["format"]}


def _md5_video(ruta) -> str:
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", ruta, "-map", "0:v:0", "-c", "copy", "-f", "md5", "-"],
                       capture_output=True, text=True, creationflags=NO_WINDOW)
    return p.stdout.strip()


def _codigos(r) -> dict:
    return {p["codigo"]: p["gravedad"] for p in r["problemas"]}


class TestQA(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="deveyes_qa_")
        t = cls.tmp
        cls.yuvj = os.path.join(t, "yuvj.mp4")
        _ff("-f", "lavfi", "-i", "testsrc2=s=160x90:r=30:d=1", "-c:v", "libx264", "-preset", "ultrafast",
            "-pix_fmt", "yuvj420p", cls.yuvj)
        cls.impar = os.path.join(t, "impar.mp4")
        _ff("-f", "lavfi", "-i", "testsrc=s=161x91:r=30:d=1", "-c:v", "libx264", "-preset", "ultrafast",   # testsrc2
            "-pix_fmt", "yuv444p", cls.impar)                                                       # redondea a par
        cls.negro = os.path.join(t, "negro.mp4")
        _ff("-f", "lavfi", "-i", "color=c=black:s=160x90:r=30:d=0.5", "-f", "lavfi", "-i",
            "testsrc2=s=160x90:r=30:d=1.5", "-filter_complex", "[0][1]concat=n=2:v=1:a=0", "-c:v", "libx264",
            "-preset", "ultrafast", "-pix_fmt", "yuv420p", cls.negro)
        # audio con un hueco de 300 ms (1.2-1.5 s) a -60 dB a media pieza
        cls.hueco = os.path.join(t, "hueco.wav")
        _ff("-f", "lavfi", "-i", "anoisesrc=d=3:c=pink:r=48000:a=0.3",
            "-af", "volume=volume=0.001:enable='between(t,1.2,1.5)'", "-ac", "2", cls.hueco)
        # video "bueno": imagen con contenido, final quieto 1.5 s, ruido rosa + tono, codificación entregable
        cls.bueno = os.path.join(t, "bueno.mp4")
        _ff("-f", "lavfi", "-i", "testsrc2=s=160x90:r=30:d=2,tpad=stop_mode=clone:stop_duration=1.5",
            "-f", "lavfi", "-i", "anoisesrc=d=3.5:c=pink:r=48000:a=0.2", "-f", "lavfi", "-i", "sine=f=330:r=48000:d=3.5",
            "-filter_complex", f"[0:v]{ff.COLA_COLOR}[v];[1][2]amix=inputs=2:normalize=0[a]", "-map", "[v]", "-map", "[a]",
            "-c:v", "libx264", "-preset", "veryfast", "-profile:v", "high", "-pix_fmt", "yuv420p", *ff.COLOR_SALIDA,
            "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2", "-movflags", "+faststart", cls.bueno)
        c = qa.corregir_audio(cls.bueno, -14.0)
        assert c["ok"], c

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    # ------------------------------------------------------------------ revisión: contenedor
    def test_yuvj420p_es_error(self):
        r = qa.revisar(self.yuvj, None)
        self.assertFalse(r["ok"])
        self.assertEqual(_codigos(r).get("pix_fmt_yuvj"), "error")
        self.assertIn("Windows", next(p["mensaje"] for p in r["problemas"] if p["codigo"] == "pix_fmt_yuvj"))

    def test_dimensiones_impares(self):
        r = qa.revisar(self.impar, None)
        self.assertEqual(_codigos(r).get("dimensiones_impares"), "error")
        self.assertEqual(_codigos(r).get("pix_fmt"), "error")          # yuv444p tampoco es entregable

    def test_duracion_maxima_y_tipo(self):
        r = qa.revisar(self.bueno, None, duracion_max=2.0)
        self.assertEqual(_codigos(r).get("duracion_larga"), "error")
        self.assertIsNone(_codigos(qa.revisar(self.bueno, None, tipo="teaser")).get("duracion_larga"))  # 3.5 <= 15

    def test_faststart(self):
        self.assertTrue(qa.es_faststart(self.bueno))
        self.assertFalse(qa.es_faststart(self.yuvj))                     # libx264 sin +faststart: moov al final

    # ------------------------------------------------------------------ revisión: imagen
    def test_portada_negra(self):
        self.assertEqual(_codigos(qa.revisar(self.negro, None, tipo="teaser")).get("portada_negra"), "error")
        self.assertEqual(_codigos(qa.revisar(self.negro, None)).get("portada_negra"), "aviso")
        self.assertNotIn("portada_negra", _codigos(qa.revisar(self.bueno, None, tipo="teaser")))

    def test_portada_vacia_y_final(self):
        plano = np.full((90, 160, 3), 200, dtype=np.uint8)
        self.assertTrue(qa.analizar_portada(plano)["vacia"])
        rng = np.random.default_rng(1)
        fijo = rng.integers(0, 255, (20, 30)).astype(float)
        quieto = [(i * 0.1, fijo) for i in range(15)]
        self.assertGreaterEqual(qa.analizar_final(quieto)["quieto_s"], 1.4)
        movido = [(i * 0.1, rng.integers(0, 255, (20, 30)).astype(float)) for i in range(15)]
        self.assertLess(qa.analizar_final(movido)["quieto_s"], 0.3)
        # logo quieto 1 s y luego fundido a negro: cuenta como firma y reporta el negro
        fundido = quieto[:10] + [(1.0 + i * 0.1, fijo * (1 - i / 5)) for i in range(5)] + [(1.5, np.zeros((20, 30)))]
        f = qa.analizar_final(fundido)
        self.assertGreaterEqual(f["quieto_s"], 1.0)
        self.assertGreater(f["negro_s"], 0)

    # ------------------------------------------------------------------ audio
    def test_hueco_de_audio(self):
        m = qa.medir_audio(self.hueco)
        self.assertEqual(len(m["huecos"]), 1, m["huecos"])
        t0, t1, db = m["huecos"][0]
        self.assertAlmostEqual(t0, 1.2, delta=0.06)
        self.assertAlmostEqual(t1, 1.5, delta=0.06)
        self.assertLess(db, -40)
        self.assertEqual(qa.medir_audio(self.bueno)["huecos"], [])

    def test_huecos_algoritmo(self):
        base = np.full(100, -15.0)                                     # 5 s a -15 dB, ventanas de 50 ms
        con = base.copy()
        con[40:44] = -40.0                                             # 200 ms a -40: hueco
        self.assertEqual(len(qa.huecos_audio(con)), 1)
        corto = base.copy()
        corto[40:42] = -40.0                                           # 100 ms: no cuenta
        self.assertEqual(qa.huecos_audio(corto), [])
        final = base.copy()
        final[90:] = -60.0                                             # caída final a silencio: no es hueco
        self.assertEqual(qa.huecos_audio(final), [])
        leve = base.copy()
        leve[40:46] = -30.0                                            # 15 dB de caída: bajo el umbral de 20
        self.assertEqual(qa.huecos_audio(leve), [])

    def test_corregir_volumen_sin_recodificar_video(self):
        for nombre, vol in (("fuerte", "18dB"), ("bajo", "-14dB")):
            ruta = os.path.join(self.tmp, f"{nombre}.mp4")
            _ff("-f", "lavfi", "-i", "testsrc2=s=160x90:r=30:d=3", "-f", "lavfi", "-i", "anoisesrc=d=3:c=pink:r=48000:a=0.3",
                "-af", f"volume={vol}", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-shortest", ruta)
            md5 = _md5_video(ruta)
            antes = qa.sonoridad(ruta)
            self.assertGreater(abs(antes["lufs_i"] + 14), 3, f"{nombre}: la prueba debe empezar lejos del objetivo")
            c = qa.corregir_audio(ruta, -14.0, -1.0)
            self.assertTrue(c["ok"], c)
            self.assertTrue(c["cambio"])
            d = qa.sonoridad(ruta)
            self.assertLessEqual(abs(d["lufs_i"] + 14), 1.0, f"{nombre}: {d}")
            self.assertLessEqual(d["tp"], -1.0, f"{nombre}: {d}")
            self.assertEqual(_md5_video(ruta), md5, "el video no debe recodificarse")
            self.assertTrue(qa.es_faststart(ruta))
        # ya cumple: no se toca
        self.assertFalse(qa.corregir_audio(self.bueno, -14.0)["cambio"])

    # ------------------------------------------------------------------ hoja de contacto y revisión completa
    def test_hoja_de_contacto(self):
        out = os.path.join(self.tmp, "hoja", "h.jpg")
        qa.hoja_contacto(self.bueno, out, n=12)
        self.assertTrue(os.path.isfile(out))
        self.assertLess(os.path.getsize(out), 300_000)
        from PIL import Image
        with Image.open(out) as im:
            self.assertEqual(im.format, "JPEG")
            self.assertEqual(im.width, 4 * 240 + 5 * 4)                 # horizontal: 4 columnas de 240 px
            self.assertEqual(im.height, 3 * 136 + 4 * 4)                # 12 cuadros = 3 filas (160x90 -> 240x136)

    def test_video_bueno_pasa_y_escribe_archivos(self):
        proy = os.path.join(self.tmp, "proy")
        os.makedirs(os.path.join(proy, "salidas"), exist_ok=True)
        dst = os.path.join(proy, "salidas", "final.mp4")
        shutil.copyfile(self.bueno, dst)
        with open(os.path.join(proy, "plan.json"), "w", encoding="utf-8") as fh:
            json.dump({"mezcla": {"lufs": -14}}, fh)
        r = qa.revisar(dst, proy, tipo="teaser")
        self.assertTrue(r["ok"], r["problemas"])
        self.assertEqual([p for p in r["problemas"] if p["gravedad"] != "info"], [], r["problemas"])
        m = r["medidas"]
        self.assertEqual((m["pix_fmt"], m["color_range"], m["color_space"]), ("yuv420p", "tv", "bt709"))
        self.assertGreaterEqual(m["final"]["quieto_s"], 1.0)
        self.assertTrue(os.path.isfile(os.path.join(proy, "salidas", "final.qa.json")))
        self.assertTrue(os.path.isfile(os.path.join(proy, "ia", "revision", "final_hoja.jpg")))
        with open(r["qa_json"], encoding="utf-8") as fh:
            self.assertTrue(json.load(fh)["ok"])
        txt = qa.resumen_texto(r)
        self.assertTrue(3 <= len(txt.splitlines()) <= 8, txt)
        self.assertIn("LUFS", txt)
        malo = qa.resumen_texto(qa.revisar(self.yuvj, None))
        self.assertIn("NO está lista", malo)
        self.assertIn("Arreglar", malo)

    def test_archivo_roto(self):
        roto = os.path.join(self.tmp, "roto.mp4")
        with open(roto, "wb") as fh:
            fh.write(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 40)
        r = qa.revisar(roto, None)
        self.assertFalse(r["ok"])
        self.assertIn(next(iter(_codigos(r))), ("archivo_ilegible", "sin_video"))

    def test_copia_whatsapp(self):
        src = os.path.join(self.tmp, "src60.mp4")
        _ff("-f", "lavfi", "-i", "testsrc2=s=180x320:r=60:d=1", "-f", "lavfi", "-i", "sine=f=440:r=48000:d=1",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuvj420p", "-c:a", "aac", "-ar", "44100", "-shortest", src)
        r = qa.copia_whatsapp(src)
        self.assertTrue(r["ok"], r)
        self.assertTrue(r["salida"].endswith(".whatsapp.mp4"))
        p = _probe_v(r["salida"])
        self.assertEqual(p["v"]["avg_frame_rate"], "30/1")
        self.assertEqual((p["v"]["pix_fmt"], p["v"]["color_range"], p["v"]["profile"]), ("yuv420p", "tv", "High"))
        self.assertEqual((p["a"]["codec_name"], p["a"]["sample_rate"]), ("aac", "48000"))
        self.assertTrue(qa.es_faststart(r["salida"]))
        self.assertLessEqual(r["mb"], 16)


# ====================================================================== codificación del motor
class TestSalidaMotor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="deveyes_salida_")
        _ff("-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=4", "-c:v", "libx264", "-preset", "ultrafast",
            "-pix_fmt", "yuvj420p", os.path.join(cls.tmp, "src_j.mp4"))
        _ff("-f", "lavfi", "-i", "sine=f=220:r=48000:d=5", "-f", "lavfi", "-i", "anoisesrc=d=5:c=pink:r=48000:a=0.05",
            "-filter_complex", "[0][1]amix=inputs=2:normalize=0", "-ac", "2", os.path.join(cls.tmp, "musica.wav"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _plan(self, **pr) -> dict:
        proyecto = {"ancho": 320, "alto": 180, "fps": 30, "fundido_entrada": 0, "fundido_salida": 0.3,
                    "codificacion": {"codec": "libx264", "codec_intermedio": "libx264"}, **pr}
        return {"formato": "deveyes/plan@1", "proyecto": proyecto,
                "fuentes": {"A": "src_j.mp4", "M": "musica.wav"},
                "musica": {"fuente": "M", "tramos": [{"desde": 0, "hasta": 3, "en": 0}]},
                "timeline": [{"tomas": [{"fuente": "A", "inicio": 0, "dur": 3}]}]}

    def _escribir(self, plan, nombre) -> str:
        ruta = os.path.join(self.tmp, nombre + ".plan.json")
        with open(ruta, "w", encoding="utf-8") as fh:
            json.dump(plan, fh)
        return ruta

    def test_args_salida_y_cola_de_color(self):
        v = ff.args_salida(["-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuvj420p"])
        self.assertEqual(v[v.index("-pix_fmt") + 1], "yuv420p")
        self.assertEqual(v[v.index("-profile:v") + 1], "high")
        for k in ("-color_range", "-colorspace", "-color_primaries", "-color_trc"):
            self.assertIn(k, v)
        cpu = ff.a_cpu(["-i", "x", "-c:v", "h264_nvenc", "-preset", "p5", "-cq", "25", "-profile:v", "high",
                        "-pix_fmt", "yuv420p", "out.mp4"])
        self.assertEqual(cpu[cpu.index("-c:v") + 1], "libx264")
        self.assertEqual(cpu[cpu.index("-profile:v") + 1], "high")    # el respaldo a CPU conserva el perfil High
        from videostudio.engine.final import filtro_final
        from videostudio.engine.plan import cargar_plan
        plan, _ = cargar_plan(self._escribir(self._plan(), "cola"))
        _, fc = filtro_final(plan, [])
        self.assertIn("out_range=tv", fc[-1])
        self.assertIn("color_primaries=bt709", fc[-1])

    def test_render_entregable_con_fuente_de_rango_completo(self):
        from videostudio.engine.render import render
        out = os.path.join(self.tmp, "final.mp4")
        info = render(self._escribir(self._plan(), "final"), out, cache_dir=os.path.join(self.tmp, "cache"),
                      log=lambda *a: None)
        p = _probe_v(out)
        self.assertEqual((p["v"]["pix_fmt"], p["v"]["color_range"]), ("yuv420p", "tv"))
        self.assertEqual((p["v"]["color_space"], p["v"]["color_primaries"], p["v"]["color_transfer"]),
                         ("bt709", "bt709", "bt709"))
        self.assertEqual(p["v"]["profile"], "High")
        self.assertEqual((p["a"]["codec_name"], p["a"]["sample_rate"]), ("aac", "48000"))
        self.assertTrue(qa.es_faststart(out))
        m = qa.sonoridad(out)
        self.assertLessEqual(abs(m["lufs_i"] + 14), 1.0, m)                   # antes: -15.3 / -15.5 con objetivo -14
        self.assertLessEqual(m["tp"], -1.0, m)
        self.assertEqual(info["audio_nivel"]["modo"], "medido")
        self.assertIn("audio_medido", info)
        r = qa.revisar(out, None)
        self.assertNotIn("pix_fmt_yuvj", _codigos(r))
        self.assertNotIn("audio_volumen", _codigos(r))

    def test_nivelado_dinamico_sigue_disponible(self):
        from videostudio.engine.plan import cargar_plan
        d = self._plan()
        d["mezcla"] = {"_nivelado": "dinamico"}
        plan, _ = cargar_plan(self._escribir(d, "dinamico"))
        self.assertEqual(plan.mezcla["nivelado"], "dinamico")
        plan2, _ = cargar_plan(self._escribir(self._plan(), "medido"))
        self.assertEqual(plan2.mezcla["nivelado"], "medido")

    def test_medidas_impares_se_hacen_pares(self):
        from videostudio.engine.plan import cargar_plan
        plan, avisos = cargar_plan(self._escribir(self._plan(ancho=321, alto=181), "impar"))
        self.assertEqual((plan.W, plan.H), (320, 180))
        self.assertTrue(any("no es par" in a for a in avisos))

    def test_alto_max_es_el_lado_corto(self):
        """«720p» en vertical = 720x1280 (antes bajaba a 404x720). Se prueba con un tope chico (90 px)."""
        from videostudio.engine import calidad as Q
        from videostudio.engine.render import render
        d = self._plan(ancho=160, alto=288)
        out = os.path.join(self.tmp, "vertical.mp4")
        with mock.patch.dict(Q.PLATAFORMAS, {"prueba_90p": {"nombre": "prueba", "formato": None, "alto_max": 90,
                                                            "lufs": -14}}):
            render(self._escribir(d, "vertical"), out, cache_dir=os.path.join(self.tmp, "cache_v"),
                   log=lambda *a: None, plataforma="prueba_90p")
        p = _probe_v(out)
        self.assertEqual((p["v"]["width"], p["v"]["height"]), (90, 162))

    def test_presets_whatsapp(self):
        from videostudio.engine import calidad as Q
        from videostudio.engine import formatos as F
        from videostudio.pipeline.formatos import crear_version, formato_de
        self.assertIn("whatsapp_estado", Q.PLATAFORMAS)
        self.assertIn("whatsapp_ligero", Q.PLATAFORMAS)
        pre = F.preset(1080, 1920, "whatsapp_estado")
        self.assertEqual(pre["id"], "whatsapp_estado")
        x0, y0, x1, y1 = F.area_segura(1080, 1920, "estado")             # alias
        self.assertGreaterEqual(y0, 0.10 * 1920)                          # debajo de las barras y el nombre
        self.assertLessEqual(y1, 0.88 * 1920)                             # encima de «Responder»
        self.assertEqual(formato_de("whatsapp_estado"), ("9:16", "whatsapp_estado"))
        plan16 = {"formato": "deveyes/plan@1", "proyecto": {"ancho": 1920, "alto": 1080, "fps": 60},
                  "timeline": [{"tomas": [{"fuente": "A", "inicio": 0, "dur": 3}]}], "overlays": []}
        p, cambios = crear_version(plan16, "whatsapp_estado")
        self.assertEqual((p["proyecto"]["ancho"], p["proyecto"]["alto"], p["proyecto"]["plataforma"]),
                         (1080, 1920, "whatsapp_estado"))
        p2, cambios2 = Q.aplicar_plataforma(plan16, "whatsapp_estado")
        self.assertEqual((p2["proyecto"]["alto"], p2["proyecto"]["fps"]), (1920, 30))   # 60 fps -> 30
        p3, _ = Q.aplicar_plataforma(plan16, "whatsapp_ligero")
        self.assertEqual((p3["proyecto"]["ancho"], p3["proyecto"]["fps"]), (1920, 30))  # conserva el formato

        class _P:   # plan mínimo para perfil(): 15 s a 1080p
            cod = {"codec": "libx264", "calidad": 18, "preset": "slow", "codec_int": "libx264", "calidad_int": 12}
            H, total = 1920, 15.0
        with mock.patch.object(ff, "resolver_codec", lambda c: "libx264"):
            venc = Q.perfil(_P(), "normal", plataforma="whatsapp_ligero")["venc"]
        tope = float(venc[venc.index("-maxrate") + 1].rstrip("M"))
        self.assertLessEqual(tope, 7.0)                                   # 7 Mb/s: 15 s ≈ 13 MB (< 16)
        self.assertGreater(tope, 6.0)
        self.assertEqual(venc[venc.index("-color_range") + 1], "tv")


if __name__ == "__main__":
    unittest.main()
