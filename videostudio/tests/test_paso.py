# -*- coding: utf-8 -*-
"""Nadie pasa de guion → mock-up → vista previa → final sin que el usuario lo haya visto y contestado."""
import contextlib
import io
import json
import os
import tempfile
import unittest
from unittest import mock

from videostudio import aprobaciones as A
from videostudio import lienzo, movimiento as mv, paso
from videostudio.lienzo import maqueta, objetos

GUION = {"concepto": "El cono que se duplica al decir dos", "aspecto": "9:16", "direccion": {"paleta": ["#FFFFFF", "#FF0000", "#00FF00", "#000000"]},
         "escenas": [{"voz": "¿Una bola?", "se_ve": "un cono gigante", "texto": "UNA"}, {"voz": "Mejor dos.", "se_ve": "dos bolas apiladas", "texto": "2x1"}]}


class PasoTest(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = t.name
        self.pon("guion.json", json.dumps(GUION))
        self.pon("mockup.js", "function toma(x, i, U) { U.fondo(U.pal[0]); }")
        self.pon("pelicula.js", "function cuadro(x, T, U) { U.fondo(U.pal[0]); }")

        def render(p, salida, **k):
            with open(salida, "wb") as f:
                f.write(b"mp4")
            return {"dur": 4.0, "aviso_voz": None}
        self.voz = mock.patch.object(mv, "preparar_voz", return_value={"ok": True, "aviso": None}).start()
        self.rev = mock.patch.object(maqueta, "revisada", return_value=(b"jpg", [])).start()
        mock.patch.object(lienzo, "revisar_cuadros", return_value=(b"jpg", [])).start()
        self.render = mock.patch.object(mv, "renderizar", side_effect=render).start()
        mock.patch.object(objetos, "guardar_de", return_value=[]).start()
        self.fish = mock.patch.object(A, "hay_fish", return_value=False).start()
        self.elegida = mock.patch.object(A, "hay_voz", return_value=False).start()
        self.addCleanup(mock.patch.stopall)

    def pon(self, n, txt):
        with open(os.path.join(self.d, n), "w", encoding="utf-8") as f:
            f.write(txt)

    def corre(self, orden, *a):
        b = io.StringIO()
        with contextlib.redirect_stdout(b):
            rc = paso.main([orden, self.d, *a])
        return rc, b.getvalue()

    def test_camino_completo_con_altos(self):
        self.assertEqual(self.corre("mockup")[0], 3)
        self.assertEqual(self.corre("aprobar", "guion", "--dijo", "sí")[0], 3)      # no se ha sacado la tabla
        rc, t = self.corre("guion")
        self.assertIn("| 1 | ¿Una bola? |", t)
        self.assertIn("Get your API key", t)
        self.assertIn("fish.audio", t)
        self.assertEqual(self.corre("aprobar", "guion")[0], 3)                      # sin las palabras del usuario no
        self.assertEqual(self.corre("aprobar", "guion", "--dijo", "así está bien")[0], 0)
        rc, t = self.corre("mockup")
        self.assertEqual((rc, "Get your API key" in t), (0, True))                 # el mock-up no espera a la voz, pero la pide
        self.assertEqual(self.corre("aprobar", "mockup", "--dijo", "va")[0], 0)
        self.assertEqual([self.corre("guia", "musica")[0], self.corre("guia", "pelicula")[0], self.corre("previa")[0]], [3, 3, 3])
        self.pon("mockup.js", "function toma(x, i, U) { U.fondo(U.pal[1]); }")
        self.assertEqual(self.corre("voz", "fish")[0], 3)
        self.assertEqual(self.corre("voz", "local")[0], 3)                          # no hay voz de repuesto
        self.fish.return_value = True
        rc, t = self.corre("voz", "fish")
        self.assertEqual((rc, "no ha elegido voz" in t), (3, True))                 # la clave no basta: la voz la elige el usuario
        self.elegida.return_value = True
        self.assertEqual(self.corre("voz", "fish")[0], 0)
        self.rev.return_value = (b"jpg", ["escena 1: «UNA» no se lee"])
        self.assertEqual(self.corre("mockup")[0], 2)
        self.assertEqual(self.corre("aprobar", "mockup", "--dijo", "ok")[0], 3)     # con defectos no se enseña
        self.rev.return_value = (b"jpg", [])
        self.assertEqual(self.corre("previa")[0], 3)
        rc, t = self.corre("mockup")
        self.assertEqual((rc, "ALTO" in t, os.path.isfile(os.path.join(self.d, "mockup.jpg"))), (0, True, True))
        self.assertEqual(self.corre("previa")[0], 3)
        self.assertEqual(self.corre("aprobar", "mockup", "--dijo", "me gusta")[0], 0)
        self.assertEqual(self.corre("final")[0], 3)
        self.voz.return_value = {"ok": False, "aviso": "sin red"}
        self.assertEqual(self.corre("previa")[0], 3)                                # con voz o no sale
        self.render.assert_not_called()
        self.voz.return_value = {"ok": True, "aviso": None}
        rc, t = self.corre("previa")
        self.assertEqual((rc, "previa.mp4" in t, os.path.isfile(os.path.join(self.d, "previa.mp4"))), (0, True, True))
        self.assertEqual(self.corre("final")[0], 3)
        self.assertEqual(self.corre("aprobar", "previa", "--dijo", "dale")[0], 0)
        self.pon("pelicula.js", "function cuadro(x, T, U) { U.fondo(U.pal[1]); }")
        self.assertEqual(self.corre("final")[0], 3)                                 # cambió después de autorizarla
        self.corre("previa")
        self.corre("aprobar", "previa", "--dijo", "dale")
        rc, t = self.corre("final")
        self.assertEqual((rc, "video.mp4" in t), (0, True))

    def test_con_fish_no_pregunta_y_sin_voz(self):
        self.fish.return_value = True
        self.assertIn("cómo la quiere", A.aviso_voz())
        self.elegida.return_value = True
        self.assertEqual(A.voz(None), "fish")
        self.assertIn("ya está conectada", A.aviso_voz())
        self.assertEqual(A.voz("sin voz"), "sin_voz")
        self.corre("voz", "sin_voz")
        self.assertIs(paso.Video(self.d).guion()["voz"], False)

    def test_buscar_voces_no_propone_las_ajenas(self):
        import hashlib
        from videostudio.voces.motores import fish
        base = {"type": "tts", "state": "trained", "task_count": 1, "description": ""}
        its = [{**base, "_id": "a" * 32, "title": "Locutora"}, {**base, "_id": "b" * 32, "title": "Dexter"}, {**base, "_id": "c" * 32, "title": "Vetada"},
               {**base, "_id": "d" * 32, "title": "Sin entrenar", "state": "created"}]
        with mock.patch.object(fish, "_leer_clave", return_value=("k" * 20, "entorno")), mock.patch.object(fish, "_NO_SUGERIR", {hashlib.sha256(("c" * 32).encode()).hexdigest()[:16]}), \
                mock.patch.object(fish, "_pedir", return_value=mock.Mock(json=lambda: {"items": its})):
            self.assertEqual([x["nombre"] for x in fish.buscar_voces("locutora")], ["Locutora"])
        self.assertEqual(fish.id_de("https://fish.audio/m/" + "a" * 32 + "/"), "a" * 32)
        self.assertIsNone(fish.id_de("una voz"))

    def test_instrucciones_para_la_ia(self):
        raiz = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with open(os.path.join(raiz, "AGENTS.md"), encoding="utf-8") as f:
            t = f.read()
        for o in paso.ORDENES:
            self.assertIn(f"videostudio.paso {o}", t)
        with open(os.path.join(raiz, "README.md"), encoding="utf-8") as f:
            self.assertIn("AGENTS.md", f.read()[:700])


if __name__ == "__main__":
    unittest.main()
