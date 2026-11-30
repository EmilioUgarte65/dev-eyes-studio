# -*- coding: utf-8 -*-
"""Pruebas del chequeo estático de elementos `html` y de la CSP (sin navegador, sin red).

    python -W ignore -m unittest videostudio.escenas.tests.test_seguridad
"""
from __future__ import annotations

import os
import shutil
import tempfile
import unittest

from videostudio.escenas import seguridad as S

EJEMPLO = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ejemplos", "demo_circulo")

BUENO = """
import { algo } from "./util.js";
import * as T from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
// fetch("https://ejemplo.invalid") en un comentario no cuenta
export default {
  async iniciar(ctx) { this.ctx = ctx; this.g = ctx.lienzo.getContext("2d");
    this.svg = document.createElementNS("http://www.w3.org/2000/svg", "svg"); },
  dibujar(t) { const g = this.g; g.clearRect(0, 0, this.ctx.W, this.ctx.H); g.fillText("hola", 10, 10); },
};
class Particula { constructor(x) { this.x = x; } }
"""


class TestSeguridad(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="deveyes_s1_seg_")

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def _el(self, js: str, extra: dict | None = None) -> list[str]:
        with open(os.path.join(self.d, "escena.js"), "w", encoding="utf-8") as fh:
            fh.write(js)
        for nombre, txt in (extra or {}).items():
            with open(os.path.join(self.d, nombre), "w", encoding="utf-8") as fh:
                fh.write(txt)
        return S.validar_elemento(self.d)

    def test_ejemplo_del_repo_es_valido(self):
        self.assertEqual(S.validar_elemento(EJEMPLO), [])

    def test_bueno(self):
        self.assertEqual(self._el(BUENO, {"util.js": "export const algo = 1;\n"}), [])

    def test_prohibidos(self):
        casos = {
            "fetch('/x')": "fetch",
            "new XMLHttpRequest()": "XMLHttpRequest",
            "new WebSocket('ws://x')": "WebSocket",
            "new EventSource('/x')": "EventSource",
            "import('./x.js')": "import()",
            "importScripts('x')": "importScripts",
            "eval('1')": "eval",
            "new Function('return 1')": "Function",
            "el.innerHTML = s": "innerHTML",
            "el.outerHTML = s": "outerHTML",
            "el.insertAdjacentHTML('beforeend', s)": "insertAdjacentHTML",
            "document.cookie": "cookie",
            "localStorage.x = 1": "localStorage",
            "indexedDB.open('x')": "indexedDB",
            "navigator.userAgent": "navigator",
            "location.href": "location",
            "window.open('x')": "open(",
            "postMessage(1, '*')": "postMessage",
            "new Worker('w.js')": "Worker",
            "window['fe' + 'tch']": "acceso indirecto",
            "x.constructor.constructor('a')()": "constructor",
            "setTimeout('alert(1)', 0)": "setTimeout",
            "parent.document": "otras ventanas",
            "const u = 'https://ejemplo.invalid/a.png'": "URL absoluta",
            "const u = '//ejemplo.invalid/a.png'": "URL '//",
        }
        for codigo, clave in casos.items():
            js = "export default { dibujar(t) { " + codigo + "; } };\n"
            errs = self._el(js)
            self.assertTrue(any(clave in e for e in errs), f"{codigo!r} debió rechazarse por {clave!r}: {errs}")

    def test_imports(self):
        errs = self._el('import x from "/vendor/three/three.module.js";\nexport default { dibujar(t) {} };\n')
        self.assertTrue(any("import" in e for e in errs), errs)
        errs = self._el('import x from "../fuera.js";\nexport default { dibujar(t) {} };\n')
        self.assertTrue(any("sale de la carpeta" in e or "no existe" in e for e in errs), errs)
        errs = self._el('import x from "./no_existe.js";\nexport default { dibujar(t) {} };\n')
        self.assertTrue(any("no existe" in e for e in errs), errs)

    def test_estructura(self):
        self.assertTrue(S.validar_elemento(os.path.join(self.d, "nada")))
        errs = S.validar_elemento(self.d)
        self.assertTrue(any("falta escena.js" in e for e in errs), errs)
        errs = self._el("const a = 1;\n")
        self.assertTrue(any("export default" in e for e in errs) and any("dibujar" in e for e in errs), errs)
        errs = self._el(BUENO.replace('import { algo } from "./util.js";', ""), {"x.exe": "MZ"})
        self.assertTrue(any("tipo de archivo" in e for e in errs), errs)
        errs = self._el(BUENO.replace('import { algo } from "./util.js";', ""), {".oculto.js": "x"})
        self.assertTrue(any("ocultos" in e for e in errs), errs)

    def test_html_y_svg(self):
        js = BUENO.replace('import { algo } from "./util.js";', "")
        self.assertEqual(self._el(js, {"escena.html": '<div class="t">HOLA</div><svg xmlns="http://www.w3.org/2000/svg">'
                                                     '<path d="M0 0L1 1"/></svg><style>.t{color:red}</style>'}), [])
        for html, clave in [("<script>alert(1)</script>", "<script>"), ('<img src="a.png" onerror="x()">', "evento"),
                            ('<iframe src="a.html"></iframe>', "marcos"), ('<img src="https://x.invalid/a.png">', "URL"),
                            ("<style>@import 'x.css';</style>", "@import"), ('<link rel="stylesheet" href="a.css">', "link")]:
            errs = self._el(js, {"escena.html": html})
            self.assertTrue(any(clave in e for e in errs), f"{html!r}: {errs}")
        errs = self._el(js, {"icono.svg": '<svg xmlns="http://www.w3.org/2000/svg"><script>x()</script></svg>'})
        self.assertTrue(any("<script>" in e for e in errs), errs)

    def test_fragmento(self):
        f = S.fragmento_html("<!doctype html><html><head><title>x</title><style>a{}</style></head>"
                             "<body class='b'><div>hola</div></body></html>")
        self.assertNotIn("<html", f)
        self.assertNotIn("<body", f)
        self.assertNotIn("title", f)
        self.assertIn("<style>a{}</style>", f)
        self.assertIn("<div>hola</div>", f)

    def test_csp(self):
        class Ses:
            salida = "/elemento/x/__salida/abc/"
        c = S.csp(8771, Ses())
        self.assertIn("default-src 'none'", c)
        self.assertIn("connect-src http://127.0.0.1:8771/elemento/x/__salida/abc/;", c)
        self.assertIn(S.HASH_IMPORTMAP, c)
        for d in ("img-src 'self' data: blob:", "style-src 'self' 'unsafe-inline'", "font-src 'self'",
                  "worker-src 'none'", "frame-src 'none'", "object-src 'none'", "base-uri 'none'"):
            self.assertIn(d, c)

    def test_lineas_en_errores(self):
        errs = self._el("export default {\n  dibujar(t) {\n    /* comentario\n largo */\n    fetch('/x');\n  }\n};\n")
        self.assertTrue(any(e.startswith("escena.js:5:") for e in errs), errs)


if __name__ == "__main__":
    unittest.main()
