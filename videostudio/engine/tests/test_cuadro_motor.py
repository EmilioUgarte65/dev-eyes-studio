# -*- coding: utf-8 -*-
"""Ganchos del compositor por cuadro en el motor (docs/cuadro.md): regresión del camino clásico, TomaCuadro con el
mismo contrato que TomaTrabajo, claves por ventana, schema, ingesta y un render pequeño de punta a punta.

Lo pesado (render a 1080×1920, varios segundos) va detrás de DEVEYES_PRUEBAS_PESADAS=1."""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

from videostudio.engine.cache import Cache
from videostudio.engine.plan import PlanError, cargar_plan, validar_extensiones
from videostudio.engine.video import TomaTrabajo, preparar_tomas

RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
MUESTRA = os.path.join(RAIZ, "assets", "plugins", "_muestras", "a.mp4")
VENC = ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "16", "-pix_fmt", "yuv420p"]
PESADAS = os.environ.get("DEVEYES_PRUEBAS_PESADAS") == "1"


def _plan(d: str, **extra) -> str:
    p = {"formato": "deveyes/plan@1", "titulo": "prueba cuadro",
         "proyecto": {"ancho": 180, "alto": 320, "fps": 30},
         "fuentes": {"A": MUESTRA},
         "timeline": [{"id": "g0", "tomas": [{"fuente": "A", "inicio": 0.0, "dur": 1.0, "movimiento": "push"},
                                            {"fuente": "A", "inicio": 1.0, "dur": 1.0}]}]}
    for k, v in extra.items():
        if k == "tomas":
            p["timeline"][0]["tomas"] = v
        else:
            p[k] = v
    ruta = os.path.join(d, "plan.json")
    with open(ruta, "w", encoding="utf-8") as fh:
        json.dump(p, fh, ensure_ascii=False)
    return ruta


class TestCuadroMotor(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="deveyes_cuadro_")
        self.cache = Cache(os.path.join(self.d, "cache"))

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def _tomas(self, ruta):
        plan, avisos = cargar_plan(ruta)
        return plan, [t for g in preparar_tomas(plan, self.cache, VENC) for t in g]

    def test_plan_clasico_sigue_clasico(self):
        """§9.1 N (1): sin cuadro/graficos/luz → TomaTrabajo, Toma.cuadro None, misma ruta de fuente."""
        plan, tomas = self._tomas(_plan(self.d))
        self.assertTrue(all(type(t) is TomaTrabajo for t in tomas))
        self.assertTrue(all(sh.cuadro is None for g in plan.grupos for sh in g.tomas))
        self.assertEqual(os.path.normcase(plan.grupos[0].tomas[0].src), os.path.normcase(os.path.abspath(MUESTRA)))
        with open(_plan(self.d), encoding="utf-8") as fh:
            self.assertEqual(validar_extensiones(json.load(fh), self.d), [])
        # la clave es la de siempre: la misma que da TomaTrabajo construida a mano
        sh = plan.grupos[0].tomas[0]
        self.assertEqual(tomas[0].key, TomaTrabajo(plan, sh, tomas[0].dur, VENC, self.cache).key)

    def test_toma_cuadro_contrato_de_pato(self):
        ruta = _plan(self.d, tomas=[{"fuente": "A", "inicio": 0.0, "dur": 1.0,
                                     "cuadro": {"look": {"curva_s": 0.2, "vineta": 0.2}, "grano": 0.2}},
                                    {"fuente": "A", "inicio": 1.0, "dur": 1.0}])
        plan, tomas = self._tomas(ruta)
        from videostudio.cuadro.toma import TomaCuadro
        self.assertIsInstance(tomas[0], TomaCuadro)
        self.assertIs(type(tomas[1]), TomaTrabajo)
        t = tomas[0]
        for a in ("sh", "dur", "fx", "fps", "frames", "key", "out", "venc"):
            self.assertTrue(hasattr(t, a), a)
        self.assertEqual(t.frames, 30)
        self.assertTrue(t.out.startswith(os.path.join(self.cache.raiz, "tomas")))
        self.assertTrue(callable(t.render))

    def test_clave_por_ventana_y_estable(self):
        base = [{"fuente": "A", "inicio": 0.0, "dur": 1.0, "cuadro": {"grano": 0.2}},
                {"fuente": "A", "inicio": 1.0, "dur": 1.0, "cuadro": {"grano": 0.2}}]
        _, t1 = self._tomas(_plan(self.d, tomas=base, luz={"eventos": [{"t": 1.5, "efecto": "flash", "fuerza": 2}]}))
        _, t2 = self._tomas(_plan(self.d, tomas=base, luz={"eventos": [{"t": 1.7, "efecto": "leak", "fuerza": 3}]}))
        self.assertEqual(t1[0].key, t2[0].key)       # el evento cae en la 2.ª toma: la 1.ª no se invalida
        self.assertNotEqual(t1[1].key, t2[1].key)
        with mock.patch.dict(os.environ, {"DEVEYES_CUADRO_JOBS": "1"}):
            _, t3 = self._tomas(_plan(self.d, tomas=base, luz={"eventos": [{"t": 1.5, "efecto": "flash"}]}))
        self.assertEqual(t1[0].key, t3[0].key)       # los trabajadores no entran en la clave
        mod = [dict(base[0], cuadro={"grano": 0.3}), base[1]]
        _, t4 = self._tomas(_plan(self.d, tomas=mod, luz={"eventos": [{"t": 1.5, "efecto": "flash", "fuerza": 2}]}))
        self.assertNotEqual(t1[0].key, t4[0].key)

    def test_luz_marca_las_tomas_que_toca(self):
        plan, tomas = self._tomas(_plan(self.d, luz={"eventos": [{"t": 1.4, "efecto": "flash", "fuerza": 3}]}))
        self.assertIsNone(plan.grupos[0].tomas[0].cuadro)
        self.assertIsNotNone(plan.grupos[0].tomas[1].cuadro)
        self.assertIs(type(tomas[0]), TomaTrabajo)

    def test_defectos_y_schema(self):
        ruta = _plan(self.d, cuadro={"defectos": {"look": {"curva_s": 0.2}}},
                     tomas=[{"fuente": "A", "inicio": 0.0, "dur": 1.0, "cuadro": {"look": {"vineta": 0.3}}}])
        plan, _ = cargar_plan(ruta)
        self.assertEqual(plan.grupos[0].tomas[0].cuadro, {"look": {"curva_s": 0.2, "vineta": 0.3}})
        mal = _plan(self.d, tomas=[{"fuente": "A", "inicio": 0.0, "dur": 1.0, "cuadro": {"grnao": 0.2}}])
        with self.assertRaises(PlanError) as cm:
            cargar_plan(mal)
        self.assertIn("grano", str(cm.exception))
        ok = _plan(self.d, cues=[{"id": "c1", "t": 0.5, "tipo": "golpe"}], critico={"vueltas": 1},
                   graficos=[], luz={"eventos": []})
        cargar_plan(ok)   # las claves nuevas pasan el schema

    def test_decodificador_salto_exacto(self):
        """Un tramo que arranca en el cuadro k (con -ss) da los mismos bytes que leer en orden desde 0."""
        from videostudio.cuadro.compositor import Decodificador
        fu = {"tipo": "video", "ruta": MUESTRA, "fps": 30, "ancho_dec": 160, "alto_dec": 90,
              "filtro": "scale=160:90:in_color_matrix=auto:in_range=auto:out_range=pc,format=rgb24"}
        a = Decodificador(fu, 0)
        seq = [a.cuadro(k).copy() for k in range(0, 40)]
        a.cerrar()
        for k in (7, 23, 38):
            b = Decodificador(fu, k)
            self.assertEqual(b.cuadro(k).tobytes(), seq[k].tobytes(), k)
            self.assertEqual(b.cuadro(k + 1).tobytes(), seq[k + 1].tobytes())
            b.cerrar()
            self.assertEqual(Decodificador(fu, 0).unico(k).tobytes(), seq[k].tobytes())

    def test_preparar_plan_no_toca_fuentes_normales(self):
        from videostudio.cuadro import ingesta
        plan, _ = cargar_plan(_plan(self.d))
        antes = [sh.src for g in plan.grupos for sh in g.tomas]
        self.assertEqual(ingesta.preparar_plan(plan, log=lambda *a: None, cache_dir=self.cache.raiz), 0)
        self.assertEqual(antes, [sh.src for g in plan.grupos for sh in g.tomas])

    def test_render_punta_a_punta_pequeno(self):
        """Toma negra con fondo + flash, toma de video con look y grano, por tramos (2 trabajadores); el audio pasa
        por audio_pro.render si audio_pro.activo(plan)."""
        import importlib
        R = importlib.import_module("videostudio.engine.render")
        from videostudio.engine.audio import render_audio
        tomas = [{"negro": True, "dur": 0.5, "cuadro": {"fondo": "#203060"}},
                 {"fuente": "A", "inicio": 0.0, "dur": 0.8, "movimiento": "push",
                  "cuadro": {"look": {"curva_s": 0.3, "vineta": 0.2}, "grano": 0.2}}]
        ruta = _plan(self.d, tomas=tomas, luz={"eventos": [{"t": 0.2, "efecto": "flash", "fuerza": 3}]})
        llamado = []

        def falso_render(plan, cache, log=print):
            llamado.append(True)
            return render_audio(plan, cache)
        import videostudio.audio_pro as AP
        env = {"DEVEYES_CUADRO_TRAMO": "10", "DEVEYES_CUADRO_JOBS": "2", "DEVEYES_ENCODER": "cpu", "DEVEYES_QA_AUDIO": "0"}
        with mock.patch.dict(os.environ, env), mock.patch.object(AP, "activo", return_value=True), \
                mock.patch.object(AP, "render", side_effect=falso_render):
            import videostudio.cuadro.toma as TM
            TM._SEM = None
            salida = os.path.join(self.d, "salida.mp4")
            info = R.render(ruta, salida, cache_dir=self.cache.raiz, log=lambda *a: None)
        self.assertTrue(llamado)
        self.assertTrue(os.path.exists(salida))
        from videostudio.engine import ffmpeg as ff
        st = [s for s in ff.probe(salida)["streams"] if s["codec_type"] == "video"][0]
        self.assertEqual((int(st["width"]), int(st["height"])), (180, 320))
        self.assertAlmostEqual(info["duracion"], 1.3, places=3)
        import subprocess
        import numpy as np
        b = subprocess.run(["ffmpeg", "-v", "error", "-i", salida, "-frames:v", "13", "-f", "rawvideo", "-pix_fmt",
                            "rgb24", "-"], capture_output=True).stdout
        cuadros = np.frombuffer(b, np.uint8).reshape(-1, 320, 180, 3)
        self.assertEqual(len(cuadros), 13)
        px = cuadros[12]          # t = 0.4 s: después del fundido de entrada (0.3 s) y del flash (0.2 s)
        self.assertGreater(int(px[160, 90, 2]), int(px[160, 90, 0]) + 20)   # el fondo azul de la toma negra


@unittest.skipUnless(PESADAS, "render 1080×1920 (DEVEYES_PRUEBAS_PESADAS=1)")
class TestCuadroPesado(unittest.TestCase):
    def test_tramos_igual_a_una_vez(self):
        """§9.1 N (2): md5 de los cuadros decodificados idéntico por tramos (8 cuadros, 3 trabajadores) y de una vez."""
        import hashlib
        import subprocess
        d = tempfile.mkdtemp(prefix="deveyes_cuadro_p_")
        try:
            ruta = _plan(d, proyecto={"ancho": 1080, "alto": 1920, "fps": 30},
                         tomas=[{"fuente": "A", "inicio": 0.0, "dur": 1.0, "movimiento": "push",
                                 "cuadro": {"look": {"curva_s": 0.2, "vineta": 0.2}, "grano": 0.25}}],
                         luz={"eventos": [{"t": 0.3, "efecto": "leak", "fuerza": 2, "dur": 0.6}]})
            sin_perdida = ["-c:v", "libx264", "-qp", "0", "-preset", "ultrafast", "-pix_fmt", "yuv420p"]
            outs = []
            for tramo, jobs in ((8, 3), (600, 1)):
                with mock.patch.dict(os.environ, {"DEVEYES_CUADRO_TRAMO": str(tramo), "DEVEYES_CUADRO_JOBS": str(jobs)}):
                    import videostudio.cuadro.toma as TM
                    TM._SEM = None
                    plan, _ = cargar_plan(ruta)
                    t = preparar_tomas(plan, Cache(os.path.join(d, f"c{tramo}")), sin_perdida)[0][0]
                    t.render()
                    o = subprocess.run(["ffmpeg", "-v", "error", "-i", t.out, "-f", "framemd5", "-"],
                                       capture_output=True, text=True).stdout
                    outs.append(hashlib.md5("".join(ln.split(",")[-1] for ln in o.splitlines()
                                                    if ln and not ln.startswith("#")).encode()).hexdigest())
            self.assertEqual(outs[0], outs[1])
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
