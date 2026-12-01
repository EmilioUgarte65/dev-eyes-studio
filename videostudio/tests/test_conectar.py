# -*- coding: utf-8 -*-
import glob
import json
import os
import tempfile
import tomllib
import unittest
from unittest import mock

from videostudio import conectar

TOML = 'model = "x"\n\n[mcp_servers.otro]\ncommand = "npx"\n\n[mcp_servers.otro.env]\nA = "1"\n\n[features]\nz = true\n'


class ConectarTest(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        q = mock.patch.dict(os.environ, {"USERPROFILE": t.name, "HOME": t.name, "CODEX_HOME": os.path.join(t.name, ".codex")})
        q.start()
        self.addCleanup(q.stop)

    def _poner(self, app, txt):
        p = conectar.ruta(app)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="") as f:
            f.write(txt)
        return p

    def test_chatgpt_respeta_lo_demas(self):
        p = self._poner("chatgpt", TOML)
        conectar.conectar("chatgpt")
        conectar.conectar("chatgpt")                     # dos veces = una sola entrada
        d = tomllib.loads(conectar._leer(p))
        self.assertEqual(d["mcp_servers"]["otro"], {"command": "npx", "env": {"A": "1"}})
        self.assertTrue(d["features"]["z"])
        s = d["mcp_servers"][conectar.NOMBRE]
        self.assertEqual((s["args"], s["cwd"], s["env"]["PYTHONPATH"]), (["-m", "videostudio.mcp_server"], conectar.RAIZ, conectar.RAIZ))
        self.assertTrue(glob.glob(p + ".bak-*"))
        h = os.path.join(os.path.dirname(p), "skills", conectar.NOMBRE, "SKILL.md")
        self.assertIn("ver_mockup", conectar._leer(h))
        conectar.conectar("chatgpt", quitar=True)
        self.assertEqual(tomllib.loads(conectar._leer(p)), tomllib.loads(TOML))
        self.assertFalse(os.path.exists(os.path.dirname(h)))

    def test_antigravity(self):
        p = self._poner("antigravity", '{"mcpServers":{"a":{"command":"x"}},"z":1}')
        conectar.conectar("antigravity")
        d = json.loads(conectar._leer(p))
        self.assertEqual(sorted(d["mcpServers"]), ["a", conectar.NOMBRE])
        conectar.conectar("antigravity", quitar=True)
        self.assertEqual(json.loads(conectar._leer(p)), {"mcpServers": {"a": {"command": "x"}}, "z": 1})

    def test_nuevo_y_roto(self):
        for app in ("chatgpt", "antigravity"):
            self.assertTrue(os.path.isfile(conectar.conectar(app)))
            p = self._poner(app, "{{{ roto")
            self.assertEqual(conectar.main([app]), 1)
            self.assertEqual(conectar._leer(p), "{{{ roto")
        self.assertEqual(conectar.main(["otra"]), 1)


if __name__ == "__main__":
    unittest.main()
