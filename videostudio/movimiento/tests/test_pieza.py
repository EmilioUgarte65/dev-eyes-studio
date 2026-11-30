# -*- coding: utf-8 -*-
"""Pruebas rápidas (sin navegador): formato, errores en español, sugerencias y página de vista previa."""
import base64
import io
import json
import os
import re
import time
import unittest

from videostudio import movimiento as mov
from videostudio.movimiento import paquete
from videostudio.movimiento.catalogo import CATALOGO, TRANSICIONES

PIEZA = {"aspecto": "9:16", "estilo": "cinetico", "marca": {"nombre": "Luma", "color": "#6C4DFF"},
         "escenas": [{"titulo": "¡Tu día, *en orden*!"}, {"items": ["Uno", "Dos"], "titulo": "Así"},
                     {"valor": 87, "sufijo": "%", "etiqueta": "más ágil"}, {"datos": [["Ene", 1], ["Feb", 2]]},
                     {"cita": "Me cambió el día", "autor": "Ana"}, {"cta": "luma.app"}]}


def png(w=40, h=80, alfa=False):
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGBA" if alfa else "RGB", (w, h), (200, 30, 30, 90) if alfa else (200, 30, 30)).save(b, "PNG")
    return "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()


class Formato(unittest.TestCase):
    def test_valida_y_deduce_tipos(self):
        self.assertEqual(mov.validar(PIEZA), [])
        p = mov.normalizar(PIEZA)
        self.assertEqual([s["tipo"] for s in p["escenas"]], ["titulo", "lista", "numero", "grafica", "cita", "cierre"])
        self.assertTrue(all(1.8 <= s["dur"] <= 6.0 for s in p["escenas"]))
        self.assertEqual(p["escenas"][4]["sub"], "— Ana")
        json.dumps(p)

    def test_errores_claros(self):
        casos = [({"estilo": "cinetiko", "escenas": [{"titulo": "x"}]}, "cinetico"), ({"escenas": []}, "escenas"),
                 ({"escenas": [{"titulo": "x", "transicion": "zom"}]}, "zoom"),
                 ({"escenas": [{"tipo": "numero", "valor": "mil"}]}, "número"),
                 ({"escenas": [{"items": ["a"] * 9}]}, "máximo 6"), ({"aspecto": "3:2", "escenas": [{"titulo": "x"}]}, "9:16"),
                 ({"escenas": [{"tipo": "imagen", "imagen": "https://x.com/a.png"}]}, "internet"),
                 ({"escenas": [{"tipo": "imagen", "imagen": "no_existe.png"}]}, "no encontré"),
                 ({"marca": {"color": "rojo"}, "escenas": [{"titulo": "x"}]}, "#5B5BF6"),
                 ({"escenas": [{"titulo": "x" * 300}]}, "muy largo"),
                 ({"escenas": [{"titulo": "x", "dur": 25}] * 6}, "el máximo es 120"),
                 ({"escenas": [{"titul": "x"}]}, "¿Quisiste decir «titulo»?"),
                 ({"escenas": [{"datos": [["a", -2], ["b", 3]]}]}, "negativo"), ("hola", "objeto JSON")]
        for p, txt in casos:
            e = mov.validar(p)
            self.assertTrue(e and any(txt in x for x in e), (p, e))
        with self.assertRaises(mov.PiezaError):
            mov.normalizar({"escenas": []})

    def test_codigo_propio_pasa_por_seguridad(self):
        ok = "export default { iniciar(ctx){ this.c=ctx; }, dibujar(t){ this.c.lienzo.getContext('2d').clearRect(0,0,9,9); } };"
        self.assertEqual(mov.validar({"escenas": [{"codigo": ok, "dur": 2}]}), [])
        for malo in ("fetch('x')", "eval('1')", "window.x=1", "localStorage.a", "MOV.x", "import('x')"):
            self.assertTrue(mov.validar({"escenas": [{"codigo": ok.replace("this.c=ctx;", malo + ";"), "dur": 2}]}), malo)

    def test_imagenes_incrustadas(self):
        p = mov.normalizar({"estilo": "lujo", "marca": {"logo": png(alfa=True)}, "escenas": [{"imagen": png(), "titulo": "x"}]})
        self.assertTrue(p["escenas"][0]["imagen"].startswith("data:image/"))
        self.assertTrue(p["marca"]["logo"].startswith("data:image/"))

    def test_sugerir_es_determinista_y_valida(self):
        for b in ("Gran oferta de verano con descuento 50% en toda la tienda. Playeras, tenis, gorras", "Lanzamos la app Luma",
                  {"titulo": "Cierre de mes", "puntos": ["Ventas", "Clientes", "Metas"], "datos": [["A", 1], ["B", 4]],
                   "color": "#00AA88"}, ""):
            p = mov.sugerir(b)
            self.assertEqual(p, mov.sugerir(b))
            self.assertEqual(mov.validar(p), [], p)
        self.assertEqual(mov.sugerir("Gran oferta de verano")["estilo"], "comic")

    def test_catalogo_y_runtime_coinciden(self):
        js = paquete.motor_js()
        self.assertEqual(set(re.findall(r'\bid: "([a-z]+)", nombre', js)), set(CATALOGO))
        self.assertGreaterEqual(len(CATALOGO), 12)
        tr = js[js.index("const TRANS ="):js.index("const CURVAS_T")]
        self.assertEqual(set(re.findall(r"^([a-z]+): \{ dur", tr, re.M)), set(TRANSICIONES))
        for e in mov.estilos():
            self.assertTrue(paquete.fuentes_de([e["id"]]), e["id"])
            self.assertTrue(e["miniatura"] and e["muestra"], e["id"])
            self.assertLess(os.path.getsize(e["muestra"]), 1_000_000)


class Pagina(unittest.TestCase):
    def test_autosuficiente_y_ligera(self):
        mov.previa_html(PIEZA)
        t = time.perf_counter()
        h = mov.previa_html(PIEZA)
        self.assertLess(time.perf_counter() - t, 0.3)
        self.assertLess(len(h), 1_500_000)
        self.assertIsNone(re.search(r"https?://", h.replace("http://www.w3.org/2000/svg", "")))
        for p in (r"\beval\(", r"new Function", r"localStorage", r"sessionStorage", r"indexedDB", r"window\.open",
                  r"XMLHttpRequest", r"document\.cookie", r"innerHTML"):
            self.assertIsNone(re.search(p, h), p)
        self.assertEqual((h.count("<script"), h.count("</script")), (2, 2))

    def test_textos_no_rompen_la_pagina(self):
        h = mov.previa_html({"escenas": [{"titulo": "</script><script>alert(1)</script>"}]})
        self.assertNotIn("<script>alert", h)

    def test_plantilla_mcp(self):
        h = mov.previa_html(None)
        self.assertIn("ui/initialize", h)
        self.assertNotIn('id="pieza"', h)
        self.assertLess(len(h), 1_500_000)

    def test_prompt_corto(self):
        s = mov.prompt_para_ia()
        self.assertLess(len(s) / 3.6, 900)
        ej = s[s.index("{"):s.index("\n\nEscenas")]
        self.assertEqual([e for e in mov.validar(json.loads(ej)) if "no encontré" not in e], [])


if __name__ == "__main__":
    unittest.main()
