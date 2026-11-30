# -*- coding: utf-8 -*-
"""Prueba PESADA del Taller con Claude real (gasta tokens): «un glitch con brillo arcoíris en cada golpe» debe
quedar promovido en ≤ 3 rondas (§9.1 S2). Solo con DEVEYES_PRUEBAS_PESADAS=1. Deja el resumen en
`$DEVEYES_TALLER_RESULTADO` (JSON) si esa variable existe.

    $env:DEVEYES_PRUEBAS_PESADAS="1"; python -m unittest videostudio.taller.tests.test_taller_pesado
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import time
import unittest

PESADAS = os.environ.get("DEVEYES_PRUEBAS_PESADAS") == "1"


@unittest.skipUnless(PESADAS, "DEVEYES_PRUEBAS_PESADAS=1 para usar Claude real")
class TestClaudeReal(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="taller_real_", dir=os.environ.get("DEVEYES_CACHE") or None)
        self._env = {k: os.environ.get(k) for k in ("DEVEYES_PLUGINS_PERSONAL", "DEVEYES_PERFILES_DIR", "DEVEYES_ESTILO")}
        os.environ["DEVEYES_PLUGINS_PERSONAL"] = os.path.join(self.tmp, "personal")
        os.environ["DEVEYES_PERFILES_DIR"] = os.path.join(self.tmp, "perfiles")
        os.environ["DEVEYES_ESTILO"] = os.path.join(self.tmp, "estilo.json")
        from videostudio.plugins import biblioteca as bib
        bib._CACHE.clear()

    def tearDown(self):
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        if not os.environ.get("DEVEYES_TALLER_CONSERVAR"):
            shutil.rmtree(self.tmp, ignore_errors=True)

    def test_glitch_arcoiris(self):
        from videostudio import taller
        proy = os.path.join(self.tmp, "proy")
        os.makedirs(proy)
        eid = taller.crear_borrador(proy, {
            "id": "glitch_arcoiris", "tipo": "efecto", "origen": "usuario", "dur_sugerida": 0.4,
            "pedido": "Un glitch con brillo arcoíris en cada golpe: corrimiento RGB y bandas desplazadas que duran "
                      "3-5 cuadros, con un destello de colores del arcoíris que barre la imagen y se apaga solo; en "
                      "reposo la imagen queda limpia.",
            "marca": {"colores": {"primario": "#1E5BFF", "acento": "#FFC21A"}}})
        t0 = time.time()
        r = taller.autor(proy, eid, rondas=3, progreso=lambda f, e: print(f"   {f:.2f} {e}", flush=True))
        seg = round(time.time() - t0, 1)
        resumen = {"ok": r["ok"], "ref": r["ref"], "puntaje": r["puntaje"], "rondas": r["rondas"],
                   "segundos": seg, "costo_usd": r["costo_usd"], "uso": r["uso"], "avisos": r["avisos"],
                   "informes": [{"ronda": i["ronda"], "decision": i["decision"], "errores": i["errores"][:3],
                                 "puntaje": (i.get("critica") or {}).get("puntaje"),
                                 "fuente": (i.get("critica") or {}).get("fuente"),
                                 "problemas": [(p.get("gravedad"), p.get("tipo") or p.get("criterio"))
                                               for p in (i.get("critica") or {}).get("problemas", [])],
                                 "medidas": {k: i["medidas"].get(k) for k in
                                             ("ms_cuadro_p50", "ms_cuadro_p95", "ms_tuberia_p50", "parpadeo",
                                              "respuesta_golpe", "cambio_vs_entrada", "recorte_pct", "nan_pct")}}
                                for i in r["informes"]]}
        if os.environ.get("DEVEYES_TALLER_RESULTADO"):
            with open(os.environ["DEVEYES_TALLER_RESULTADO"], "w", encoding="utf-8") as fh:
                json.dump(resumen, fh, ensure_ascii=False, indent=2)
        print(json.dumps(resumen, ensure_ascii=False, indent=1))
        self.assertTrue(r["ok"], resumen)
        self.assertLessEqual(r["rondas"], 3)
        el = taller.resolver(r["ref"])
        self.assertEqual((el.tipo, el.motor), ("efecto", "glsl"))
        self.assertGreaterEqual(el.manifest["critica"]["puntaje"], 7.5)


if __name__ == "__main__":
    unittest.main()
