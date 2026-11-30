# -*- coding: utf-8 -*-
"""Pruebas pesadas (navegador y ffmpeg): solo con DEVEYES_PRUEBAS_PESADAS=1."""
import json
import os
import subprocess
import tempfile
import threading
import time
import unittest

from videostudio import escenas
from videostudio import movimiento as mov
from videostudio.engine import procesos

PESADAS = os.environ.get("DEVEYES_PRUEBAS_PESADAS") == "1" and escenas.disponible()
P = {"estilo": "hype", "marca": {"nombre": "Luma"}, "escenas": [{"titulo": "Hola *ñandú*", "dur": 1.2}, {"valor": 12, "dur": 1.2}]}
CODIGO = ("export default { iniciar(ctx){ this.c=ctx; this.g=ctx.lienzo.getContext('2d'); }, dibujar(t){ const c=this.c,g=this.g; "
          "g.fillStyle='#0a0'; g.fillRect(0,0,c.W,c.H); g.fillStyle='#fff'; g.fillRect(c.W*t/2,c.H/3,c.px(200),c.px(200)); } };")


def sonda(v):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", v], capture_output=True, text=True,
                       stdin=subprocess.DEVNULL)
    return {s["codec_type"]: s for s in json.loads(r.stdout)["streams"]}


@unittest.skipUnless(PESADAS, "define DEVEYES_PRUEBAS_PESADAS=1")
class Render(unittest.TestCase):
    @classmethod
    def tearDownClass(cls):
        mov.cerrar()

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="mov_t_")

    def test_hoja(self):
        b = mov.previa_imagen(P, 4)
        self.assertTrue(b[:2] == b"\xff\xd8" and len(b) <= 205_000)
        t = time.perf_counter()
        self.assertEqual(b, mov.previa_imagen(P, 4))            # determinista
        self.assertLess(time.perf_counter() - t, 1.5)

    def test_mp4(self):
        for op in ({}, {"navegador": False}):
            v = os.path.join(self.d, "v.mp4")
            r = mov.renderizar(P, v, "rapido", **op)
            s = sonda(v)
            self.assertEqual((s["video"]["codec_name"], s["video"]["profile"], s["video"]["pix_fmt"]), ("h264", "High", "yuv420p"))
            self.assertEqual((s["video"]["color_space"], s["video"]["color_range"]), ("bt709", "tv"))
            self.assertEqual(int(s["video"]["nb_frames"]), r["n"])
            self.assertEqual((s["audio"]["codec_name"], s["audio"]["sample_rate"]), ("aac", "48000"))

    def test_codigo_propio(self):
        r = mov.renderizar({"escenas": [{"codigo": CODIGO, "dur": 1}]}, os.path.join(self.d, "c.mp4"), "rapido", sonido=False)
        self.assertEqual(r["n"], 30)

    def test_cancelar(self):
        err = {}

        def corre():
            procesos.iniciar("mov_prueba")
            try:
                mov.renderizar({**P, "escenas": [{"titulo": "x", "dur": 20}]}, os.path.join(self.d, "x.mp4"), "maxima", sonido=False)
            except BaseException as ex:
                err["e"] = ex
        h = threading.Thread(target=corre)
        h.start()
        time.sleep(5)
        procesos.cancelar("mov_prueba")
        h.join(20)
        self.assertFalse(h.is_alive())
        self.assertIsInstance(err.get("e"), procesos.Cancelado)
        self.assertFalse(os.path.exists(os.path.join(self.d, "x.mp4")))

    def test_previa_en_iframe_estricto(self):
        """La página corre en un iframe sandbox (solo scripts) sin pedir nada a la red ni dar errores."""
        from videostudio.escenas.navegador import Navegador
        with open(os.path.join(self.d, "p.html"), "w", encoding="utf-8") as fh:
            fh.write(mov.previa_html(P))
        with open(os.path.join(self.d, "marco.html"), "w", encoding="utf-8") as fh:
            fh.write('<!doctype html><body><iframe sandbox="allow-scripts" src="p.html" width="400" height="720"></iframe>')
        base = "file:///" + self.d.replace("\\", "/")
        reg = []
        with Navegador(gpu="auto", permitir=[base], registro=reg) as nav:
            pg = nav.pagina(500, 800)
            pg.goto(base + "/marco.html")
            fr = pg.frames[1]
            fr.wait_for_function("() => document.documentElement.dataset.listo || document.documentElement.dataset.error", timeout=30000)
            self.assertIsNone(fr.evaluate("document.documentElement.dataset.error || null"))
            t0 = fr.evaluate("+document.querySelector('input').value")
            pg.wait_for_timeout(700)
            self.assertNotEqual(fr.evaluate("+document.querySelector('input').value"), t0)
            self.assertEqual(nav.bloqueados, [])
        self.assertEqual([r for r in reg if "error" in r.lower() and "serviceWorker" not in r], [])   # ese lo provoca Playwright


if __name__ == "__main__":
    unittest.main()
