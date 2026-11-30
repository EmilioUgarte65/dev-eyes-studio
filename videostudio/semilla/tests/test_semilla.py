# -*- coding: utf-8 -*-
"""Pruebas de la biblioteca semilla (S3). Sin red y sin tokens; lo pesado (probar + criticar de verdad) va detrás de
DEVEYES_PRUEBAS_PESADAS=1.

    python -W ignore -m unittest videostudio.semilla.tests.test_semilla
"""
from __future__ import annotations

import json
import os
import re
import unittest
from unittest import mock

from videostudio import semilla

CONTRATO = {
    "de.fuga_luz", "de.bloom", "de.grano_pelicula", "de.flash", "de.whip_direccional", "de.zoom_blur", "de.glitch_rgb",
    "de.fondo_rayos", "de.texto_slam", "de.texto_pop", "de.karaoke_pop", "de.titulo_pregunta", "de.confeti",
    "de.destellos", "de.monedas", "de.lineas_velocidad", "de.logo_aterriza", "de.telefono", "de.notificacion",
    "de.contador", "de.sfx_whoosh", "de.sfx_golpe", "de.sfx_monedas", "de.sfx_brillo", "de.sfx_pop",
    "de.pieza_sticker", "de.pieza_golpe_titulo", "de.pieza_logo_final"}
TIPO_ESPERADO = {**{i: ("efecto", "transicion", "fondo") for i in semilla.GLSL}, **{i: ("grafico",) for i in semilla.HTML},
                 **{i: ("sonido",) for i in semilla.SONIDOS}, **{i: ("pieza",) for i in semilla.PIEZAS}}


def _codigo(i):
    m = semilla.manifest(i)
    with open(os.path.join(semilla.carpeta(i), m["codigo"]), encoding="utf-8") as fh:
        return m, fh.read()


class TestCatalogo(unittest.TestCase):
    def test_ids_del_contrato(self):
        self.assertGreaterEqual(len(semilla.ids()), 20)
        self.assertEqual(set(semilla.ids()), CONTRATO)
        self.assertEqual(len(semilla.ids()), len(set(semilla.ids())))

    def test_archivos_de_cada_elemento(self):
        for i in semilla.ids():
            with self.subTest(i=i):
                c = semilla.carpeta(i)
                m = semilla.manifest(i)
                self.assertEqual(m["id"], i)
                self.assertEqual(m["version"], "1.0.0")
                self.assertEqual(m["formato"], "defx/2")
                self.assertIn(m["tipo"], TIPO_ESPERADO[i])
                self.assertTrue(os.path.isfile(os.path.join(c, m["codigo"])))
                prev = os.path.join(c, "preview.mp4")
                self.assertTrue(os.path.isfile(prev), "falta preview.mp4")
                self.assertLessEqual(os.path.getsize(prev), 2 * 1024 * 1024, "preview.mp4 de más de 2 MB")
                self.assertTrue(os.path.isfile(os.path.join(c, "miniatura.png")), "falta miniatura.png")
                self.assertTrue(m.get("descripcion") and m.get("nombre"))
                self.assertTrue(m.get("ejemplos"), "sin ejemplos (la IA aprende de ellos)")

    def test_manifest_valido(self):
        from videostudio.plugins.manifest import validar_manifest
        for i in semilla.ids():
            with self.subTest(i=i):
                self.assertEqual(validar_manifest(semilla.manifest(i)), [])

    def test_costo_en_graficos_y_glsl(self):
        for i in semilla.GLSL + semilla.HTML:
            with self.subTest(i=i):
                c = (semilla.manifest(i).get("costo") or {}).get("ms_cuadro_1080x1920")
                self.assertIsInstance(c, (int, float), "falta costo.ms_cuadro_1080x1920")

    def test_catalogo(self):
        cat = semilla.catalogo()
        self.assertEqual(len(cat), len(semilla.ids()))
        self.assertTrue(all(not x.get("falta") for x in cat))

    def test_lut(self):
        ruta = semilla.ruta_lut()
        with open(ruta, encoding="utf-8") as fh:
            lineas = [ln.strip() for ln in fh if ln.strip()]
        self.assertIn("LUT_3D_SIZE 33", lineas)
        datos = [ln for ln in lineas if re.match(r"^[0-9.]+ [0-9.]+ [0-9.]+$", ln)]
        self.assertEqual(len(datos), 33 ** 3)


class TestCodigo(unittest.TestCase):
    def test_glsl_estricto_y_uniforms(self):
        from videostudio.plugins import sandbox
        for i in semilla.GLSL:
            with self.subTest(i=i):
                m, src = _codigo(i)
                unis = sandbox.validar_glsl(src, m["tipo"], estricto=True)
                self.assertEqual(set(unis), {p["id"] for p in m["parametros"]})
                self.assertNotRegex(src, r"\bgl_[a-z]", "identificadores gl_ están reservados en GLSL")
        m = semilla.manifest("de.whip_direccional")
        with open(os.path.join(semilla.carpeta("de.whip_direccional"), m["variante_efecto"]["codigo"]), encoding="utf-8") as fh:
            unis = sandbox.validar_glsl(fh.read(), "efecto", estricto=True)
        self.assertEqual(set(unis), {p["id"] for p in m["variante_efecto"]["parametros"]})

    def test_html_seguridad(self):
        try:
            from videostudio.escenas import validar_elemento
        except ImportError:
            self.skipTest("motor de escenas (S1) no instalado")
        for i in semilla.HTML:
            with self.subTest(i=i):
                self.assertEqual(validar_elemento(semilla.carpeta(i)), [])
                _, src = _codigo(i)
                for f in ("dibujar(t)", "iniciar(ctx)", "rapidos(t)", "eventos()", "cajas("):
                    self.assertIn(f.split("(")[0], src)

    def test_recetas_de_sonido(self):
        try:
            from videostudio.taller import sonido
        except ImportError:
            self.skipTest("Taller (S2) no instalado")
        for i in semilla.SONIDOS:
            with self.subTest(i=i):
                m = semilla.manifest(i)
                with open(os.path.join(semilla.carpeta(i), "receta.json"), encoding="utf-8") as fh:
                    self.assertEqual(sonido.validar_receta(json.load(fh), m), [])

    def test_piezas(self):
        try:
            from videostudio.taller import pieza
        except ImportError:
            self.skipTest("Taller (S2) no instalado")
        for i in semilla.PIEZAS:
            with self.subTest(i=i):
                m = semilla.manifest(i)
                with open(os.path.join(semilla.carpeta(i), "pieza.json"), encoding="utf-8") as fh:
                    p = json.load(fh)
                self.assertEqual(pieza.validar_pieza(p, m), [])
                for r in m.get("requiere", []):
                    self.assertIn(r.split("@")[0], semilla.ids())

    def test_sin_marca_ni_datos_fijos(self):
        """nuestro programa (logo, mascotas) solo como parámetro, nunca dentro del código; nada de rutas absolutas."""
        for i in semilla.GLSL + semilla.HTML:
            with self.subTest(i=i):
                _, src = _codigo(i)
                bajo = src.lower()
                for prohibido in ("logo-juego", "de-logo", "logo-del-juego", "c:\\", "c:/"):
                    self.assertNotIn(prohibido, bajo)

    def test_sin_campanitas(self):
        """Regla del usuario: nada de campanitas, ding, fanfarria ni el arpegio de éxito (y menos al final)."""
        for i in semilla.ids():
            m = semilla.manifest(i)
            sons = [e.get("sonido", "") for e in m.get("eventos_sonido") or []]
            if m["tipo"] == "pieza":
                with open(os.path.join(semilla.carpeta(i), "pieza.json"), encoding="utf-8") as fh:
                    sons += [s.get("sonido", "") for s in json.load(fh).get("sonidos", [])]
            if m["tipo"] == "sonido":
                with open(os.path.join(semilla.carpeta(i), "receta.json"), encoding="utf-8") as fh:
                    r = json.load(fh)
                sons += [c.get("sfx", "") for c in r.get("capas", [])] + [r.get("sfx", "")]
            for s in sons:
                with self.subTest(i=i, s=s):
                    self.assertNotRegex(s.lower(), r"exito|check|campan|ding|fanfarr|victoria")


class TestVerificar(unittest.TestCase):
    def test_verificar_todo_con_falsos_no_ensucia_el_repo(self):
        """Con probar/criticar falsos: estructura del resultado y la carpeta instalada queda igual."""
        from videostudio import taller
        antes = sorted(os.listdir(semilla.carpeta("de.flash")))
        vistos = []

        def probar_falso(carpeta, **kw):
            with open(os.path.join(carpeta, "tira.jpg"), "wb") as fh:
                fh.write(b"x")
            return {"ok": True, "medidas": {"ms_cuadro_p95": 99.0, "cambio_vs_entrada": 5.0, "rms_dbfs": -18.0,
                                            "dur": 0.2}, "problemas": [], "tira": "tira.jpg", "errores": []}

        def revisar_falso(carpeta, prueba, llamar=None):
            if os.path.basename(carpeta) == "de.flash":          # GLSL: el costo para el crítico es el de GPU
                vistos.append(prueba["medidas"].get("costo_fuente"))
            return {"puntaje": 8.4, "decision": "promover", "criterios": {"ritmo": {"puntaje": 8.0}}, "problemas": []}

        import tempfile
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"DEVEYES_CACHE": tmp}), \
                mock.patch.object(taller, "probar", probar_falso), \
                mock.patch("videostudio.critico.revisar_elemento", revisar_falso):
            r = semilla.verificar_todo(["de.flash", "de.sfx_pop"])
        self.assertEqual(r["resumen"]["n"], 2)
        self.assertEqual(r["elementos"]["de.flash"]["puntaje"], 8.4)
        self.assertEqual(r["resumen"]["aprobados"], 2)
        self.assertEqual(vistos, ["manifest (pasadas GPU, S3)"])
        self.assertEqual(sorted(os.listdir(semilla.carpeta("de.flash"))), antes)

    def test_elemento_inexistente_no_rompe(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"DEVEYES_CACHE": tmp}):
            r = semilla.verificar_todo(["de.no_existe"])
        self.assertFalse(r["elementos"]["de.no_existe"]["valido"])
        self.assertEqual(r["resumen"]["aprobados"], 0)

    @unittest.skipUnless(os.environ.get("DEVEYES_PRUEBAS_PESADAS") == "1", "pesada: prueba y crítica reales")
    def test_verificar_real_flash(self):
        r = semilla.verificar("de.flash", W=540, H=960, dur=1.0)
        self.assertTrue(r["valido"], r["errores"])
        self.assertIsNotNone(r["puntaje"])


if __name__ == "__main__":
    unittest.main()
