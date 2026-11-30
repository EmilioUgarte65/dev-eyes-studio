# -*- coding: utf-8 -*-
"""El filtro de color que citan las guías de la IA vive en la app, no en el proyecto; y si falta, el video sale igual."""
import contextlib
import io
import os
import tempfile
import unittest

from videostudio.cuadro import color


class LutRutas(unittest.TestCase):
    def test_de_la_app_y_faltante(self):
        with tempfile.TemporaryDirectory() as d:
            for lut in ("assets/luts/promos_epicas.cube", "promos_epicas.cube"):
                self.assertTrue(os.path.isfile(color._ruta_lut(lut, d)))
                self.assertTrue(os.path.isfile(color.ruta_lut({"lut": lut}, d, base_dir=d)))
            with contextlib.redirect_stderr(io.StringIO()) as e:
                self.assertTrue(os.path.isfile(color.ruta_lut({"lut": "no_existe.cube"}, d, base_dir=d)))
            self.assertIn("no_existe", e.getvalue())


if __name__ == "__main__":
    unittest.main()
