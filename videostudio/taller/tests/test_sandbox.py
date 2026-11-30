# -*- coding: utf-8 -*-
"""Pruebas del sandbox del Taller (§4.4): lista blanca de AST de Python, proceso aislado (Job Object, audit hook,
tiempos), GLSL estricto y chequeo estático de HTML. Sin red y sin tokens.

    python -m unittest videostudio.taller.tests.test_sandbox
"""
from __future__ import annotations

import os
import time
import unittest

import numpy as np

from videostudio.plugins import sandbox as SB
from videostudio.plugins.manifest import PluginError
import importlib

from videostudio.taller import sandbox_py as S

V = importlib.import_module("videostudio.taller.validar")      # el módulo (taller.validar es la función)

BUENO = ("import numpy as np\nimport cv2\n\ndef filtro(img, t, p, ctx):\n"
         "    f = float(p.get('fuerza', 0.5)) * float(ctx.get('golpe', 0.0))\n"
         "    d = int(2 + 18 * f)\n    out = img.copy()\n    out[:, :, 0] = np.roll(img[:, :, 0], d, axis=1)\n"
         "    return out\n")
GL = "uniform float fuerza; // = 0.5\nvec4 efecto(vec2 uv){ vec4 c = getColor(uv); return vec4(c.rgb * fuerza, 1.0); }\n"


def _f(cuerpo: str, cab: str = "") -> str:
    return cab + "def filtro(img, t, p, ctx):\n" + "".join("    " + x + "\n" for x in cuerpo.splitlines()) \
        + "    return img\n"


class TestAST(unittest.TestCase):
    def test_bueno(self):
        self.assertEqual(S.validar(BUENO), [])
        base = os.path.join(os.path.dirname(os.path.dirname(__file__)), "ejemplos", "filtro_py")
        for d in os.listdir(base):
            with open(os.path.join(base, d, "filtro.py"), encoding="utf-8") as fh:
                self.assertEqual(S.validar(fh.read()), [], d)

    def test_ataques(self):
        casos = {
            "import os": "import os\n" + _f("pass"),
            "import subprocess": _f("import subprocess"),
            "from import": "from numpy import load\n" + _f("pass"),
            "open": _f("open('x.txt', 'w')"),
            "__class__": _f("x = ().__class__"),
            "__subclasses__": _f("x = img.__class__.__mro__"),
            "getattr": _f("g = getattr(img, 'tofile')"),
            "eval": _f("eval('1')"),
            "exec": _f("exec('x=1')"),
            "__import__": _f("m = __import__('os')"),
            "print": _f("print(1)"),
            "globals": _f("g = globals()"),
            "while": _f("while True:\n    pass"),
            "for no range": _f("for x in img:\n    pass"),
            "range no literal": _f("n = 3\nfor i in range(n):\n    pass"),
            "range enorme": _f("for i in range(100000):\n    pass"),
            "try": _f("try:\n    x = 1\nexcept Exception:\n    pass"),
            "with": _f("with img:\n    pass"),
            "class": "class A:\n    pass\n" + _f("pass"),
            "global": _f("global X"),
            "np.load": _f("x = np.load('a.npy')", "import numpy as np\n"),
            "np.empty": _f("x = np.empty(3)", "import numpy as np\n"),
            "np.lib": _f("x = np.lib.format", "import numpy as np\n"),
            "rng sin semilla": _f("r = np.random.default_rng()", "import numpy as np\n"),
            "cv2.imwrite": _f("cv2.imwrite('a.png', img)", "import cv2\n"),
            "cv2.VideoCapture": _f("c = cv2.VideoCapture(0)", "import cv2\n"),
            "cv2.dnn": _f("n = cv2.dnn.readNet('x')", "import cv2\n"),
            "tofile": _f("img.tofile('x')"),
            "format": _f("s = '{0.__class__}'.format(img)"),
            "kwargs": _f("d = {}\nx = abs(**d)"),
            "nombre _": _f("_x = 1"),
            "reasignar np": _f("np = 1", "import numpy as np\n"),
            "modulo como valor": _f("m = np", "import numpy as np\n"),
            "bytes": _f("b = b'abc'"),
            "sin filtro": "def otra(img, t, p, ctx):\n    return img\n",
            "firma": "def filtro(img):\n    return img\n",
            "nivel modulo": "import numpy as np\nnp.zeros(3)\n" + _f("pass"),
        }
        for nombre, cod in casos.items():
            self.assertTrue(S.validar(cod), f"{nombre}: debió rechazarse")


class TestEjecutor(unittest.TestCase):
    def test_corre_y_es_determinista(self):
        img = (np.random.default_rng(1).random((96, 64, 3)) * 255).astype(np.uint8)
        with S.Ejecutor(None, 64, 96, codigo=BUENO) as ej:
            a = ej.cuadro(img, 0.1, {"fuerza": 1.0}, ctx={"golpe": 1.0})
            b = ej.cuadro(img, 0.1, {"fuerza": 1.0}, ctx={"golpe": 1.0})
            self.assertEqual(a.shape, img.shape)
            self.assertEqual(a.dtype, np.uint8)
            self.assertTrue(np.array_equal(a, b))
            self.assertFalse(np.array_equal(a, img))
            if os.name == "nt":
                self.assertTrue(ej.job_activo)

    def test_sin_estado_entre_cuadros(self):
        cod = ("import numpy as np\nH = [0]\n\ndef filtro(img, t, p, ctx):\n    H[0] = H[0] + 1\n"
               "    out = img.copy()\n    out[0, 0, 0] = H[0]\n    return out\n")
        img = np.zeros((8, 8, 3), np.uint8)
        with S.Ejecutor(None, 8, 8, codigo=cod) as ej:
            self.assertEqual([int(ej.cuadro(img, k, {})[0, 0, 0]) for k in range(3)], [1, 1, 1])

    def test_bucle_infinito_muere(self):
        lento = _f("x = 0\nfor i in range(1000):\n    for j in range(1000):\n        for k in range(1000):\n"
                   "            x = x + 1")
        self.assertEqual(S.validar(lento), [])
        t0 = time.perf_counter()
        with self.assertRaises(S.SandboxError) as cm:
            with S.Ejecutor(None, 16, 16, codigo=lento) as ej:
                ej.cuadro(np.zeros((16, 16, 3), np.uint8), 0.0, {})
        self.assertLess(time.perf_counter() - t0, 5.0 + 4.0)   # 2 s por cuadro + arranque del proceso
        self.assertIn("tardó", str(cm.exception))

    def test_memoria_muere(self):
        mem = _f("a = np.ones((2048, 1024, 1024), dtype=np.uint8)", "import numpy as np\n")
        with self.assertRaises(S.SandboxError) as cm:
            with S.Ejecutor(None, 16, 16, codigo=mem) as ej:
                ej.cuadro(np.zeros((16, 16, 3), np.uint8), 0.0, {})
        self.assertIn("memoria", str(cm.exception).lower())

    def test_salida_invalida(self):
        for cod, txt in ((_f("pass").replace("return img", "return img.astype(np.float32)"), "uint8"),
                         (_f("pass").replace("return img", "return img[:4]"), "devolver")):
            cod = "import numpy as np\n" + cod
            with self.assertRaises(S.SandboxError) as cm:
                with S.Ejecutor(None, 16, 16, codigo=cod) as ej:
                    ej.cuadro(np.zeros((16, 16, 3), np.uint8), 0.0, {})
            self.assertIn(txt, str(cm.exception))

    def test_audit_hook_sin_lista_blanca(self):
        """Defensa en profundidad: aunque el AST se saltara, el proceso hijo bloquea archivos, procesos e imports."""
        ataques = {
            "subclases->os.system": "def filtro(img, t, p, ctx):\n"
                                    "    for c in ().__class__.__base__.__subclasses__():\n"
                                    "        if c.__name__ == '_wrap_close':\n"
                                    "            c.__init__.__globals__['system']('echo hola')\n"
                                    "    return img\n",
            "FileIO": "def filtro(img, t, p, ctx):\n"
                      "    pila, fio = list(().__class__.__base__.__subclasses__()), None\n"
                      "    for k in range(20000):\n"
                      "        if not pila:\n            break\n"
                      "        c = pila.pop()\n"
                      "        if c.__name__ == 'FileIO':\n            fio = c\n            break\n"
                      "        try:\n            pila.extend(c.__subclasses__())\n"
                      "        except Exception:\n            pass\n"
                      "    fio('deveyes_sandbox_prueba.txt', 'w')\n    return img\n",
            "import os": "def filtro(img, t, p, ctx):\n    import os\n    return img\n",
            "socket": "def filtro(img, t, p, ctx):\n    import socket\n    return img\n",
        }
        orig = S.validar
        S.validar = lambda codigo: []
        try:
            for nombre, cod in ataques.items():
                with self.assertRaises(S.SandboxError, msg=nombre) as cm:
                    with S.Ejecutor(None, 8, 8, codigo=cod) as ej:
                        ej.cuadro(np.zeros((8, 8, 3), np.uint8), 0.0, {})
                self.assertTrue("sandbox" in str(cm.exception) or "ImportError" in str(cm.exception), nombre)
        finally:
            S.validar = orig
        self.assertFalse(os.path.exists("deveyes_sandbox_prueba.txt"))


class TestGLSL(unittest.TestCase):
    def test_estricto_ok(self):
        SB.validar_glsl(GL, "efecto", estricto=True)
        SB.validar_glsl("vec4 efecto(vec2 uv){ vec3 a = vec3(0.0); for (int i = 0; i < 16; i++) "
                        "{ a += getColor(uv + float(i) * 0.001).rgb; } return vec4(a / 16.0, 1.0); }", "efecto",
                        estricto=True)
        SB.validar_glsl("vec4 fondo(vec2 uv){ return vec4(uv, 0.5, 1.0); }", "fondo", estricto=True)

    def test_estricto_ataques(self):
        malos = ["uniform sampler2D t;\n" + GL, "#include <x>\n" + GL, "#define X 1\n" + GL,
                 GL.replace("return", "while(true){} return"),
                 GL.replace("return", "for (int i = 0; i < 65; i++) {} return"),
                 GL.replace("return", "for (int i = 0; i < 10; i++) { i = 0; } return"),
                 GL.replace("return", "int n = 4; for (int i = 0; i < n; i++) {} return"),
                 GL.replace("return", "for (int i = 0; i < 64; i++) { for (int j = 0; j < 64; j++) {} } return"),
                 GL.replace("getColor(uv)", "texture(HOOKED_raw, uv)"), "//!HOOK MAIN\n" + GL]
        for m in malos:
            with self.assertRaises(PluginError, msg=m[:60]):
                SB.validar_glsl(m, "efecto", estricto=True)

    def test_defx1_sin_cambios(self):
        # las reglas viejas siguen igual para defx/1 (#define y bucles con límite variable permitidos)
        SB.validar_glsl("#define PI 3.14\n" + GL, "efecto")


class TestHTML(unittest.TestCase):
    BUENO = ("export default { async iniciar(ctx) { this.c = ctx; },\n  dibujar(t) { const g = this.c.lienzo"
             ".getContext('2d'); g.clearRect(0, 0, 9, 9); g.fillText(this.c.params.texto, 1, 1); } };\n")

    def test_bueno(self):
        self.assertEqual(V.validar_js_escena(self.BUENO), [])

    def test_ataques(self):
        for malo in ("fetch('x')", "new XMLHttpRequest()", "eval('1')", "new Function('x')", "el.innerHTML = 'x'",
                     "import('./x.js')", "const u = 'https://evil.example/a.png'", "Date.now()",
                     "navigator.userAgent", "localStorage.x = 1", "window['fe' + 'tch']", "new WebSocket('x')",
                     "document.cookie", "postMessage(1)", "new Worker('x.js')", "setTimeout(f, 1)"):
            self.assertTrue(V.validar_js_escena(self.BUENO.replace("g.clearRect", malo + "; g.clearRect")), malo)

    def test_svg_y_html(self):
        self.assertTrue(V.validar_svg("<svg><script>alert(1)</script></svg>", "a.svg"))
        self.assertTrue(V.validar_svg('<svg><image href="https://x.example/a.png"/></svg>', "a.svg"))
        self.assertTrue(V.validar_html('<iframe src="x"></iframe>'))
        self.assertTrue(V.validar_html('<script src="https://cdn.example/x.js"></script>'))
        self.assertEqual(V.validar_svg('<svg viewBox="0 0 10 10"><circle r="4"/></svg>', "a.svg"), [])


if __name__ == "__main__":
    unittest.main()
