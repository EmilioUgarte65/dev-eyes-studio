# -*- coding: utf-8 -*-
"""La mezcla rápida (solo lo visible, uint8) da lo mismo que la de referencia y acepta capas de solo lectura."""
import unittest
from unittest import mock

import numpy as np

from videostudio.cuadro import capas
from videostudio.cuadro.compositor import Compositor


def _ref(base, cap):
    a = cap[..., 3:4].astype(np.float32) / 255
    return (np.clip(cap[..., :3] / 255 * a + base / 255 * (1 - a), 0, 1) * 255 + 0.5).astype(np.uint8)


class MezclaRapida(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(7)
        self.base = rng.integers(0, 256, (192, 108, 3), np.uint8)
        self.cap = np.zeros((192, 108, 4), np.uint8)
        self.cap[120:160, 10:90] = rng.integers(0, 256, (40, 80, 4), np.uint8)

    def test_igual_que_la_referencia(self):
        out = capas.componer_u8(self.base.copy(), self.cap)
        self.assertLessEqual(np.abs(out.astype(int) - _ref(self.base, self.cap).astype(int)).max(), 1)
        out = capas.componer_u8(self.base.copy(), self.cap, -15, 30)
        ref = self.base.copy()
        ref[30:192, 0:93] = _ref(self.base[30:192, 0:93], self.cap[0:162, 15:108])
        self.assertLessEqual(np.abs(out.astype(int) - ref.astype(int)).max(), 1)
        self.assertTrue((capas.componer_u8(self.base.copy(), np.zeros_like(self.cap)) == self.base).all())

    def test_capa_colocada_de_solo_lectura(self):
        cap = self.cap.copy()
        cap[120:160, 10:90, 3] = 255
        cap.setflags(write=False)
        c = {"t_in": 0.0, "t_out": 1.0, "manifiesto": "x", "_M": np.float64([[1, 0, 5], [0, 1, -20]])}
        yo = mock.Mock(W=108, H=192)
        yo.t = lambda n: n / 30.0
        lector = mock.Mock(fps=30.0)
        lector.cuadro_u8 = lambda k: cap
        with mock.patch.object(capas, "lector", return_value=lector):
            rgba, pm = Compositor._capa_en(yo, c, 3)
        self.assertTrue(pm)
        x, y = c["_xy"]
        out = capas.componer_u8(self.base.copy(), rgba, x, y, premult=True)
        ref = self.base.copy()
        ref[100:140, 15:95] = cap[120:160, 10:90, :3]
        self.assertLessEqual(np.abs(out.astype(int) - ref.astype(int)).max(), 1)


if __name__ == "__main__":
    unittest.main()
