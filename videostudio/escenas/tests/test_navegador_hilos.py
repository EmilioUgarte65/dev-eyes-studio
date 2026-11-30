# -*- coding: utf-8 -*-
"""Dos escenas a la vez: el navegador de una no debe cerrar el de la otra."""
import os
import threading
import time
import unittest

from videostudio.escenas import navegador as nav


@unittest.skipUnless(os.environ.get("DEVEYES_PRUEBAS_PESADAS") == "1" and nav.disponible(), "prueba con navegador")
class DosNavegadores(unittest.TestCase):
    def test_cerrar_uno_no_cierra_el_otro(self):
        errores, pids = [], {}

        def correr(nombre, dura):
            try:
                with nav.Navegador(gpu="auto") as n:
                    pids[nombre] = {p.pid for p in n._procs}
                    pg = n.pagina(200, 200)
                    t0 = time.time()
                    while time.time() - t0 < dura:
                        pg.wait_for_timeout(100)
                        self.assertEqual(pg.evaluate("1+1"), 2)
            except Exception as e:
                errores.append((nombre, repr(e)[:200]))
        hs = [threading.Thread(target=correr, args=a) for a in (("a", 1.0), ("b", 6.0))]
        [h.start() for h in hs]
        [h.join() for h in hs]
        self.assertEqual(errores, [])
        self.assertFalse(pids["a"] & pids["b"])


if __name__ == "__main__":
    unittest.main()
