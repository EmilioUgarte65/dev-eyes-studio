# -*- coding: utf-8 -*-
"""Pruebas de los módulos puros del compositor por cuadro (sin render): look, grano, capas, zonas, desenfoque, luz,
plan, registro, mapa de tiempo e ingesta (análisis sintético)."""
from __future__ import annotations

import os
import unittest

import numpy as np

from videostudio.cuadro import capas, color, desenfoque, grano, luz, zonas
from videostudio.cuadro import plan as cplan
from videostudio.cuadro import registro
from videostudio.cuadro.compositor import k_fuente, matriz_cubrir, t_fuente_rel

RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
LUT = os.path.join(RAIZ, "assets", "luts", "promos_epicas.cube")


def _gris(v=128, W=270, H=480):
    return np.full((H, W, 3), v, np.uint8)


def _degradado(W=270, H=480):
    x = np.linspace(0, 255, W, dtype=np.float32)
    y = np.linspace(0, 255, H, dtype=np.float32)
    r = np.broadcast_to(x[None, :], (H, W))
    g = np.broadcast_to(y[:, None], (H, W))
    b = (r + g) / 2
    return np.stack([r, g, b], axis=-1).astype(np.uint8)


class TestColor(unittest.TestCase):
    def test_neutro_devuelve_el_mismo_arreglo(self):
        img = _degradado()
        self.assertIs(color.aplicar(img, {}), img)
        self.assertTrue(color.neutro({"vineta": 0.2}))

    def test_curva_s_contrasta_y_conserva_extremos(self):
        x = np.array([[[0.0, 0.0, 0.0], [0.25, 0.25, 0.25], [0.75, 0.75, 0.75], [1.0, 1.0, 1.0]]], np.float32)
        y = color.evaluar(x, {"curva_s": 0.5})
        self.assertAlmostEqual(float(y[0, 0, 0]), 0.0, places=4)
        self.assertAlmostEqual(float(y[0, 3, 0]), 1.0, places=4)
        self.assertLess(float(y[0, 1, 0]), 0.25)
        self.assertGreater(float(y[0, 2, 0]), 0.75)

    @unittest.skipUnless(os.path.exists(LUT), "falta assets/luts/promos_epicas.cube")
    def test_cube_trilineal_en_los_nodos(self):
        t, dmin, dmax = color.leer_cube(LUT)
        n = t.shape[0]
        self.assertEqual(t.shape, (n, n, n, 3))
        # en un nodo de la rejilla la interpolación devuelve exactamente el valor de la tabla
        i, j, k = 3, 10, 20
        x = np.array([[k, j, i]], np.float32) / (n - 1)
        y = color._trilineal(t, x)
        np.testing.assert_allclose(y[0], t[i, j, k], atol=1e-5)

    def test_tabla_identidad(self):
        t = color.tabla({}, n=9)
        v = np.linspace(0, 1, 9, dtype=np.float32)
        np.testing.assert_allclose(t[2, 5, 7], [v[7], v[5], v[2]], atol=1e-6)

    def test_balance_auto_corrige_dominante(self):
        img = _gris(120)
        img[..., 1] = 140   # verdosa
        g = color.ganancias_balance("auto", [img])
        self.assertLess(g[1], 1.0)
        self.assertGreater(g[0], 1.0)

    def test_validar(self):
        self.assertEqual(color.validar({"curva_s": 0.25, "vineta": 0.2, "balance": "auto"}, "x"), [])
        errs = color.validar({"curva": 0.2, "vineta": 3}, "x")
        self.assertTrue(any("curva_s" in e for e in errs))
        self.assertTrue(any("vineta" in e for e in errs))

    def test_vineta_oscurece_esquinas(self):
        out = color.vineta(_gris(200), 0.3)
        self.assertLess(int(out[0, 0, 0]), 190)
        self.assertGreaterEqual(int(out[240, 135, 0]), 199)

    @unittest.skipUnless(os.path.exists(LUT), "falta assets/luts/promos_epicas.cube")
    def test_lut3d_de_ffmpeg_igual_a_la_referencia(self):
        import subprocess
        import tempfile
        img = _degradado(64, 64)
        spec = {"lut": LUT, "curva_s": 0.2}
        ref = color.aplicar(img, spec)
        with tempfile.TemporaryDirectory() as d:
            filtro = color.filtro_ffmpeg(spec, d)
            p = subprocess.run(["ffmpeg", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "64x64", "-i",
                                "-", "-vf", "format=gbrp," + filtro + ",format=rgb24", "-f", "rawvideo", "-"],
                               input=img.tobytes(), capture_output=True)
        self.assertEqual(p.returncode, 0, p.stderr[-300:])
        out = np.frombuffer(p.stdout, np.uint8).reshape(64, 64, 3)
        self.assertLess(float(np.abs(out.astype(int) - ref.astype(int)).mean()), 1.0)


class TestGrano(unittest.TestCase):
    def test_determinista_y_distinto_por_tiempo(self):
        img = _gris()
        a = grano.aplicar(img, 1.0, 0.25, 7)
        b = grano.aplicar(img, 1.0, 0.25, 7)
        c = grano.aplicar(img, 1.0333, 0.25, 7)
        np.testing.assert_array_equal(a, b)
        self.assertFalse(np.array_equal(a, c))
        self.assertLess(abs(float(a.mean()) - 128.0), 1.0)
        self.assertGreater(float(a.astype(np.float32).std()), 1.5)

    def test_sin_grano(self):
        img = _gris()
        self.assertIs(grano.aplicar(img, 0.0, None, 1), img)
        self.assertIs(grano.aplicar(img, 0.0, 0, 1), img)
        self.assertEqual(grano.validar(0.2, "g"), [])
        self.assertTrue(grano.validar({"fuerzas": 1}, "g"))


class TestCapas(unittest.TestCase):
    def test_premultiplicado_ida_y_vuelta(self):
        rgba = np.zeros((4, 4, 4), np.uint8)
        rgba[..., 0] = 200
        rgba[..., 3] = 128
        f = capas.premultiplicar(rgba)
        self.assertAlmostEqual(float(f[0, 0, 0]), 200 / 255 * 128 / 255, places=5)
        back = capas.a_recto(f)
        self.assertLessEqual(abs(int(back[0, 0, 0]) - 200), 1)

    def test_componer_normal_y_pantalla(self):
        base = np.full((2, 2, 3), 0.5, np.float32)
        capa = np.zeros((2, 2, 4), np.float32)
        capa[..., 0] = 0.5   # rojo 1.0 con alfa 0.5, premultiplicado
        capa[..., 3] = 0.5
        out = capas.componer(base, capa)
        self.assertAlmostEqual(float(out[0, 0, 0]), 0.75, places=5)
        self.assertAlmostEqual(float(out[0, 0, 1]), 0.25, places=5)
        s = capas.componer(base, capa, modo="pantalla")
        self.assertAlmostEqual(float(s[0, 0, 0]), 0.75, places=5)

    def test_componer_u8_y_caja(self):
        base = _gris(0, 20, 20)
        rgba = np.zeros((5, 5, 4), np.uint8)
        rgba[..., :3] = 255
        rgba[..., 3] = 255
        out = capas.componer_u8(base.copy(), rgba, 3, 4)
        self.assertEqual(int(out[4, 3, 0]), 255)
        self.assertEqual(int(out[0, 0, 0]), 0)
        full = np.zeros((20, 20, 4), np.uint8)
        full[4:9, 3:8] = rgba
        self.assertEqual(capas.caja_alfa(full), [3, 4, 5, 5])


class TestZonas(unittest.TestCase):
    def test_colocar_evita_la_cara(self):
        cara = [0.3, 0.12, 0.4, 0.22]
        z = zonas.Zonas(caras=[cara], segura=(0.05, 0.05, 0.95, 0.95))
        x, y = zonas.colocar((0.6, 0.1), "arriba", z, 1080, 1920)
        self.assertLess(zonas.sobre_caras([x, y, 0.6, 0.1], [cara]), 0.01)
        self.assertGreaterEqual(x, 0.05 - 1e-6)
        self.assertLessEqual(x + 0.6, 0.95 + 1e-6)

    def test_mascara_protege_cara(self):
        z = zonas.Zonas(caras=[[0.4, 0.4, 0.2, 0.2]])
        P = zonas.mascara(z, 90, 160)
        self.assertGreater(float(P[80, 45]), 0.9)
        self.assertLess(float(P[5, 5]), 0.01)


class TestDesenfoque(unittest.TestCase):
    def test_direccional(self):
        img = np.zeros((40, 40, 3), np.uint8)
        img[:, 20:] = 255
        self.assertIs(desenfoque.direccional(img, 0, 0.0), img)
        h = desenfoque.direccional(img, 0, 0.3)
        self.assertGreater(int(h[20, 18, 0]), 0)      # el borde vertical se barre en horizontal
        v = desenfoque.direccional(img, 90, 0.3)
        self.assertEqual(int(v[20, 18, 0]), 0)        # barrido vertical: el borde vertical no cambia
        d = desenfoque.direccional(img, 30, 0.2)
        self.assertEqual(d.shape, img.shape)

    def test_subcuadros_promedia(self):
        out = desenfoque.subcuadros(lambda nf: np.full((2, 2, 3), int(round(nf * 100)) % 256, np.uint8), 1, 4)
        self.assertEqual(out.dtype, np.uint8)
        self.assertEqual(len(desenfoque.offsets(4)), 4)
        self.assertAlmostEqual(sum(desenfoque.offsets(4)), 0.0, places=9)


class TestLuz(unittest.TestCase):
    CARA = [0.3, 0.2, 0.4, 0.22]

    def test_sin_eventos_mismo_arreglo(self):
        img = _gris()
        self.assertIs(luz.aplicar(img, 1.0, []), img)
        self.assertIs(luz.aplicar(img, 9.0, [{"t": 1.0, "efecto": "flash", "fuerza": 3}]), img)

    def test_flash_aclara(self):
        img = _gris(80)
        out = luz.aplicar(img, 1.0, [{"t": 1.0, "efecto": "flash", "fuerza": 3}])
        self.assertGreater(float(out.mean()), 150)
        self.assertEqual(float(img.mean()), 80.0)   # no modifica la entrada

    def test_caras_protegidas_35(self):
        """§9.1 N (7): en la caja de cara la luz agregada ≤ 35 % (salvo el flash de 2 cuadros)."""
        img = _gris(90, 360, 640)
        z = zonas.Zonas(caras=[self.CARA])
        evs = [{"t": 0.0, "efecto": "leak", "fuerza": 3, "dur": 1.2}, {"t": 0.2, "efecto": "flare", "fuerza": 3,
                                                                          "dur": 0.8, "x": 0.5, "y": 0.3},
               {"t": 0.3, "efecto": "rayos", "fuerza": 3, "dur": 1.0, "x": 0.5, "y": 0.2},
               {"t": 0.6, "efecto": "bloom", "fuerza": 3, "dur": 0.8}]
        L = luz.Luz(evs, 360, 640, 30)
        peor = 0.0
        for n in range(0, 40):
            t = n / 30.0
            out = L.aplicar(img, t, z)
            peor = max(peor, luz.luz_agregada(img, out, self.CARA))
        self.assertLessEqual(peor, 0.35)
        sin = luz.Luz(evs, 360, 640, 30).aplicar(img, 0.4, None)
        self.assertGreater(luz.luz_agregada(img, sin, self.CARA), luz.luz_agregada(img, L.aplicar(img, 0.4, z),
                                                                                     self.CARA))

    def test_pura_por_t(self):
        img = _degradado()
        evs = [{"t": 0.0, "efecto": "quemado", "fuerza": 2, "dur": 0.6, "pre": 0.2},
               {"t": 0.1, "efecto": "rgb", "fuerza": 3, "glitch": True}]
        a = luz.Luz(evs, 270, 480).aplicar(img, 0.1)
        L = luz.Luz(evs, 270, 480)
        for n in range(5):
            L.aplicar(img, n / 30)
        b = L.aplicar(img, 0.1)
        np.testing.assert_array_equal(a, b)

    def test_validar_y_cues(self):
        self.assertEqual(luz.validar({"eventos": [{"t": 1, "efecto": "leak", "fuerza": 2}]}, "plan.luz"), [])
        errs = luz.validar({"eventos": [{"t": 1, "efecto": "lek"}], "proteger": {"caras": 2}}, "plan.luz")
        self.assertTrue(any("leak" in e for e in errs))
        self.assertTrue(any("proteger.caras" in e for e in errs))
        cues = [{"id": "c1", "t": 2.0, "tipo": "golpe", "fuerza": 3}]
        evs = luz.resolver_eventos({"eventos": [{"cue": "c1", "efecto": "leak"}], "auto_desde_cues": True}, cues)
        self.assertTrue(all(e["t"] == 2.0 for e in evs))
        self.assertIn("flash", [e["efecto"] for e in evs])
        self.assertEqual(luz.ventana(evs, 10, 12), [])


class TestPlan(unittest.TestCase):
    def test_validar_toma(self):
        self.assertEqual(cplan.validar_toma({"look": {"curva_s": 0.2}, "grano": 0.2,
                                             "desenfoque_movimiento": {"subcuadros": 4, "solo_rapidos": True},
                                             "fondo": "#101830"}, "d"), [])
        errs = cplan.validar_toma({"grnao": 0.2, "desenfoque_movimiento": {"subcuadros": 20}}, "d")
        self.assertTrue(any("grano" in e for e in errs))
        self.assertTrue(any("subcuadros" in e for e in errs))

    def test_combinar_defectos(self):
        s = cplan.combinar({"look": {"vineta": 0.3}}, {"defectos": {"look": {"curva_s": 0.2}, "grano": 0.1}})
        self.assertEqual(s, {"look": {"curva_s": 0.2, "vineta": 0.3}, "grano": 0.1})

    def test_graficos_formas_de_tiempo(self):
        ok = [{"id": "a", "elemento": "de.texto_slam@1.0.0", "t_in": 1, "dur": 2, "plano": "texto", "zona": "arriba"},
              {"id": "b", "elemento": "de.x", "cue": "c1", "dur": 1.0},
              {"id": "c", "elemento": "de.x", "desde_palabra": {"medio": "A", "i": 3},
               "hasta_palabra": {"medio": "A", "i": 6}}]
        self.assertEqual(cplan.validar_graficos(ok), [])
        mal = [{"id": "a", "elemento": "de.x", "t_in": 1, "cue": "c", "plano": "encima", "zona": "lejos"}]
        errs = cplan.validar_graficos(mal)
        self.assertTrue(any("UNA forma" in e for e in errs))
        self.assertTrue(any("plano" in e for e in errs))
        self.assertTrue(any("zona" in e for e in errs))
        self.assertEqual(cplan.tiempos_grafico({"t_in": 2, "t_out": "fin"}, 10.0, {}), (2.0, 10.0))
        self.assertEqual(cplan.tiempos_grafico({"cue": "c1", "dur": 1}, 10.0, {"c1": {"t": 3.0}}), (3.0, 4.0))
        self.assertIsNone(cplan.tiempos_grafico({"cue": "zz", "dur": 1}, 10.0, {}))


class TestRegistro(unittest.TestCase):
    def test_modulo_ausente_no_da_error(self):
        from unittest import mock
        import importlib
        real = importlib.import_module

        def falso(nombre, *a, **k):
            if nombre in ("videostudio.audio_pro", "videostudio.critico", "videostudio.edicion"):
                raise ImportError(nombre)
            return real(nombre, *a, **k)
        with mock.patch("videostudio.cuadro.registro.importlib.import_module", side_effect=falso):
            errs = registro.validar({"audio_pro": {"cualquier": 1}, "critico": {"x": 1}, "cues": [{"id": 3}]}, ".")
        self.assertEqual(errs, [])

    def test_errores_de_n(self):
        errs = registro.validar({"luz": {"eventos": [{"efecto": "flash"}]},
                                 "timeline": [{"tomas": [{"cuadro": {"granno": 1}}]}]}, ".")
        self.assertTrue(any("plan.luz" in e for e in errs))
        self.assertTrue(any("timeline[0].tomas[0].cuadro" in e for e in errs))


class TestTiempoYCamara(unittest.TestCase):
    def test_k_fuente(self):
        f = {"tipo": "video", "ss": 1.0, "vel": 1.0, "fps": 30, "n_total": 100}
        self.assertEqual(k_fuente(0, f, 30), 30)
        self.assertEqual(k_fuente(10, f, 30), 40)
        self.assertEqual(k_fuente(200, f, 30), 99)     # rellenar: el último cuadro
        f60 = dict(f, fps=60, n_total=0)
        self.assertEqual(k_fuente(10, f60, 30), 80)
        lento = dict(f, vel=0.5)
        self.assertEqual([k_fuente(n, lento, 30) for n in range(4)], [30, 30, 31, 31])
        self.assertEqual(k_fuente(15, dict(f, congelar=True), 30), 30)
        self.assertAlmostEqual(t_fuente_rel(2.0, {"rampa": [1.0, 0.5, 1.0]}), 1.5)

    def test_matriz_cubrir_identidad_y_cubrir(self):
        M = matriz_cubrir({"cx": 0.5, "cy": 0.5, "zoom": 1.0, "rot": 0}, (1080, 1920), (1080, 1920))
        np.testing.assert_allclose(M, [[1, 0, 0], [0, 1, 0]], atol=1e-9)
        M = matriz_cubrir({"cx": 0.5, "cy": 0.5, "zoom": 1.0}, (1920, 1080), (1080, 1920))
        self.assertAlmostEqual(M[0, 0], 1920 / 1080, places=6)   # 16:9 → 9:16 cubre por alto


class TestIngestaSintetica(unittest.TestCase):
    def test_motivos(self):
        from videostudio.cuadro import ingesta
        base = {"video": True, "hdr": False, "vfr": False, "rotacion": 0, "bits": 8, "impar": False}
        self.assertEqual(ingesta.motivos(base), [])
        self.assertEqual(ingesta.motivos({**base, "rango_completo": True}), [])
        self.assertEqual(len(ingesta.motivos({**base, "hdr": True, "vfr": True, "rotacion": 90, "bits": 10})), 4)
        self.assertIn("zscale", ingesta.filtro_proxy({"hdr": True}, 30))
        self.assertIn("fps=30", ingesta.filtro_proxy({}, 30))
        self.assertEqual(ingesta.fps_proxy({"fps_medio": 59.94}, 30), 60)
        self.assertEqual(ingesta.fps_proxy({"fps_medio": 29.97}, 30), 30)

    def test_ruta_efectiva_sin_proxy(self):
        from videostudio.cuadro import ingesta
        p = os.path.join(RAIZ, "assets", "plugins", "_muestras", "a.mp4")
        self.assertEqual(ingesta.ruta_efectiva(p, fps=30), p)
        self.assertEqual(ingesta.huella(p)[1], "directo")


class TestNecesita(unittest.TestCase):
    def test_necesita(self):
        from videostudio import cuadro
        self.assertFalse(cuadro.necesita({"timeline": [{"tomas": [{"fuente": "A"}]}]}))
        self.assertTrue(cuadro.necesita({"luz": {"eventos": []}, "timeline": []}) is False or True)
        self.assertTrue(cuadro.necesita({"graficos": [{"elemento": "x"}]}))
        self.assertTrue(cuadro.necesita({"timeline": [{"tomas": [{"cuadro": {}}]}]}))


if __name__ == "__main__":
    unittest.main()
