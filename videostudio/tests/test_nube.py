# -*- coding: utf-8 -*-
"""La IA que trabaja en su nube: se prepara sola, dice qué está bloqueado y no sigue si algo falta."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, RAIZ)
import nube  # noqa: E402


class NubeTest(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        for k, v in (("NUBE", t.name), ("BIN", os.path.join(t.name, "bin")), ("ENTORNO", os.path.join(t.name, "entorno.json"))):
            mock.patch.object(nube, k, v).start()
        self.d = t.name
        mock.patch.dict(os.environ).start()
        self.addCleanup(mock.patch.stopall)

    def corre(self, *a):
        b = io.StringIO()
        with contextlib.redirect_stdout(b):
            return nube.main(list(a)), b.getvalue()

    def test_bloqueado_dice_que_y_no_sigue(self):
        with mock.patch.object(nube, "hacer_python", return_value="no se pudo bajar pip"), mock.patch.object(nube, "py", return_value=""),                 mock.patch.object(nube, "llega", side_effect=lambda u: "pypi" not in u), mock.patch.object(nube, "orden") as o:
            cod, t = self.corre("previa", "mi-video")
        self.assertEqual((cod, "ALTO" in t, "pypi.org" in t, "api.fish.audio" in t, o.called), (1, True, True, False, False))

    def test_voz_bloqueada_avisa_pero_deja_avanzar(self):
        with mock.patch.object(nube, "hacer_python", return_value=""), mock.patch.object(nube, "hacer_ffmpeg", return_value=""), mock.patch.object(nube, "hacer_motor", return_value=""),                 mock.patch.object(nube, "hacer_navegador", return_value=""), mock.patch.object(nube, "llega", return_value=False):
            cod, t = self.corre()
        self.assertEqual((cod, "api.fish.audio" in t, "TODO LISTO" in t), (0, True, True))
        with open(nube.ENTORNO, encoding="utf-8") as f:
            self.assertTrue(json.load(f)["listo"])

    def test_navegador_busca_hasta_uno_que_abra(self):
        ent, exe = {}, os.path.join(self.d, "chrome")
        open(exe, "w").close()
        with mock.patch.object(nube, "_del_sistema", return_value=""), mock.patch.object(nube, "apt", return_value=False),                 mock.patch.object(nube, "_playwright_chromium", return_value=exe), mock.patch.object(nube, "navegador_ok", return_value=(True, True)):
            self.assertEqual(nube.hacer_navegador(ent), "")
        self.assertEqual((ent, nube.ambiente(ent)["DEVEYES_SIN_CAJA"]), ({"navegador": exe, "sin_caja": True}, "1"))

    def test_segundo_plano(self):
        self.assertEqual(self.corre("estado", self.d)[0], 1)
        log = os.path.join(self.d, "previa.log")
        with open(log, "w") as f:
            f.write("a la mitad")
        for cod, vivo, dice, sale in ((None, True, "SIGUE", 2), (None, False, "SE CORTÓ", 1), (3, False, "TERMINÓ", 3)):
            with open(nube._estado_de(self.d), "w") as f:
                json.dump({"orden": "previa", "pid": 1, "log": log, "inicio": 0, "codigo": cod}, f)
            with mock.patch.object(nube, "_vivo", return_value=vivo):
                c, t = self.corre("estado", self.d)
            self.assertEqual((c, dice in t, "a la mitad" in t), (sale, True, True))

    def test_red_de_la_nube_y_agents_dicen_lo_mismo(self):
        with open(os.path.join(RAIZ, "AGENTS.md"), encoding="utf-8") as f:
            t = f.read()
        for s in ("github.com", "pypi.org", "files.pythonhosted.org", "registry.npmjs.org", "api.fish.audio", "python3 nube.py"):
            self.assertIn(s, t)


if __name__ == "__main__":
    unittest.main()
