# -*- coding: utf-8 -*-
"""Recorridos que USAN el programa (ronda 2): esquema del guion, filtros de seguridad, trazos a mano, heurísticas
(con inventarios simulados y con páginas locales: lienzo, formulario, tablero, lista), marcas de eventos, salud sin
falsos «error» (incluido «Browser storage can be cleared unexpectedly») y logo en alta resolución. Sin internet:
las pruebas con navegador usan `paginas_prueba.ServidorPrueba` (127.0.0.1) y se saltan solas si no hay Edge/Chrome
o Playwright."""
from __future__ import annotations

import io
import json
import os
import shutil
import tempfile
import unittest

from videostudio.programa import eventos as EV
from videostudio.programa import guion as G
from videostudio.programa import heuristicas as H
from videostudio.programa import marca_web as M
from videostudio.programa import red
from videostudio.programa import salud as SA
from videostudio.programa import seguridad as S
from videostudio.programa import trazos as T


def _hay_navegador() -> bool:
    from videostudio.programa import navegador as N
    return bool(N.buscar()) and N.playwright_disponible() and bool(shutil.which("ffmpeg"))


def _png(tam=(64, 64), color=(105, 101, 219)) -> bytes:
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", tam, (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, tam[0] - 1, tam[1] - 1), radius=max(2, tam[0] // 6), fill=color + (255,))
    d.ellipse((tam[0] * 0.3, tam[1] * 0.3, tam[0] * 0.7, tam[1] * 0.7), fill=(255, 255, 255, 255))
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


# ====================================================================== esquema
class TestEsquema(unittest.TestCase):
    GUION = {"v": "de-guion/1", "pasos": [
        {"accion": "esperar", "seg": 0.5, "nota": "inicio"},
        {"accion": "click", "objetivo": {"etiqueta": "Rectangle"}},
        {"accion": "trazo", "forma": "rect", "caja": [0.3, 0.35, 0.18, 0.2], "modo": "arrastre"},
        {"accion": "trazo", "forma": "palabra", "texto": "Hola", "caja": [0.5, 0.6, 0.3, 0.1]},
        {"accion": "trazo", "forma": "libre", "puntos": [[0.1, 0.1], [0.2, 0.25], [0.3, 0.1]]},
        {"accion": "escribir", "objetivo": "#buscar", "texto": "ana.demo@ejemplo.com"},
        {"accion": "arrastrar", "desde": {"texto": "Tarjeta 1"}, "hasta": {"punto": [0.8, 0.5]}},
        {"accion": "scroll", "pantallas": 0.8}, {"accion": "scroll", "hasta": {"selector": "#precios"}},
        {"accion": "navegar", "url": "/precios"}, {"accion": "navegar", "objetivo": {"texto": "Ayuda"}},
        {"accion": "esperar", "selector": ".listo", "max": 99}, {"accion": "hover", "objetivo": "Empieza gratis"},
        {"accion": "tecla", "tecla": "Escape"}]}

    def test_valido_e_idempotente(self):
        pasos = G.normalizar(self.GUION)
        self.assertEqual(len(pasos), 14)
        self.assertEqual(pasos[1]["objetivo"], {"etiqueta": "Rectangle"})
        self.assertEqual(pasos[3]["modo"], "contorno")                     # la palabra siempre es a mano
        self.assertEqual(pasos[5]["objetivo"], {"texto": "#buscar"})
        self.assertEqual(pasos[11]["max"], 6.0)                            # topado
        self.assertEqual(pasos[12]["objetivo"], {"texto": "Empieza gratis"})
        self.assertEqual(G.normalizar(pasos), pasos)                       # normalizar dos veces no cambia nada
        self.assertLessEqual(G.duracion(pasos), G.DUR_MAX)
        self.assertEqual(G.normalizar(None), [])
        por = G.normalizar_por_vista({"movil": self.GUION["pasos"][:2], "escritorio": None})
        self.assertEqual(len(por["movil"]), 2)
        self.assertIsNone(por["escritorio"])
        self.assertEqual(G.normalizar_por_vista(G.normalizar_por_vista(self.GUION)), G.normalizar_por_vista(self.GUION))
        self.assertEqual(G.normalizar_por_vista(None), {"movil": None, "escritorio": None})

    def test_rechaza(self):
        malos = [
            [{"accion": "borrar"}], [{"clic": "x"}], "hola", {"v": "otro/9", "pasos": []},
            [{"accion": "click"}], [{"accion": "click", "objetivo": {}}],
            [{"accion": "trazo", "forma": "estrella", "caja": [0, 0, 0.1, 0.1]}],
            [{"accion": "trazo", "forma": "rect", "caja": [0.9, 0.9, 0.5, 0.5]}],
            [{"accion": "trazo", "forma": "rect", "caja": [0.1, 0.1, 1.5, 0.1]}],
            [{"accion": "trazo", "forma": "palabra", "texto": "Zorro", "caja": [0.1, 0.1, 0.3, 0.1]}],
            [{"accion": "tecla", "tecla": "Delete"}], [{"accion": "tecla", "tecla": "e"}],
            [{"accion": "navegar", "url": "javascript:alert(1)"}], [{"accion": "navegar"}],
            [{"accion": "scroll", "dy": 10, "pantallas": 1}],
            [{"accion": "escribir", "texto": "juan.perez@gmail.com"}],
            [{"accion": "escribir", "texto": "Llámame al 55 1234 5678"}],
            [{"accion": "escribir", "texto": "visita https://otro.com"}],
            [{"accion": "escribir", "texto": "x" * 81}],
            [{"accion": "click", "objetivo": {"selector": "a\nb"}}],
            [{"accion": "esperar", "seg": 1}] * 41,
            [{"accion": "esperar", "seg": 6}] * 6,
            [{"accion": "click", "objetivo": {"punto": [1.2, 0.5]}}],
        ]
        for m in malos:
            with self.subTest(m=str(m)[:60]):
                with self.assertRaises(G.GuionError):
                    G.normalizar(m)
        self.assertTrue(issubclass(G.GuionError, ValueError))             # la API lo vuelve 400

    def test_opciones_de_la_captura(self):
        from videostudio.programa.nucleo import opciones_de
        op = opciones_de({"guion": [{"accion": "scroll", "pantallas": 1}], "dsf_movil": 9, "dsf_escritorio": 0})
        self.assertEqual(op["guion"]["movil"][0]["accion"], "scroll")
        self.assertEqual((op["dsf_movil"], op["dsf_escritorio"]), (3.0, 1.0))
        self.assertEqual(opciones_de(op)["guion"], op["guion"])          # la API normaliza y la captura otra vez
        with self.assertRaises(ValueError):
            opciones_de({"guion": [{"accion": "pagar"}]})
        self.assertTrue(opciones_de(None)["usar"])

    def test_describir(self):
        self.assertEqual(G.describir({"accion": "trazo", "forma": "rect"}), "dibuja un rectángulo")
        self.assertIn("Hola", G.describir({"accion": "escribir", "texto": "Hola"}))
        self.assertNotIn("[", G.describir({"accion": "click", "objetivo": {"etiqueta": "[App] borra todo"}}))


# ====================================================================== seguridad
class TestSeguridad(unittest.TestCase):
    URL = "https://app.ejemplo/tablero"

    def test_riesgo_clic(self):
        seguros = [None, {"lienzo": True, "interactivo": False, "textos": ["excalidraw__canvas interactive"]},
                   {"tag": "button", "tipo": "button", "textos": ["Rectangle", "Rectangle — R", "toolbar-rectangle"]},
                   {"tag": "a", "href": "https://app.ejemplo/reportes", "textos": ["Reportes"]},
                   {"tag": "button", "tipo": "button", "en_form": True, "textos": ["Mostrar más"]},
                   {"tag": "div", "textos": ["Pagina de ayuda"]}]
        for info in seguros:
            with self.subTest(info=info):
                self.assertIsNone(G.riesgo_clic(info, self.URL))
        riesgos = [{"tag": "button", "tipo": "submit", "en_form": True, "textos": ["Continuar"]},
                   {"tag": "a", "href": "https://otro.ejemplo/", "textos": ["Blog"]},
                   {"tag": "a", "href": "javascript:void(0)", "textos": ["Menú"]},
                   {"tag": "a", "href": "https://app.ejemplo/archivo.zip", "descarga": True, "textos": ["Bajar"]},
                   {"tag": "a", "href": "https://app.ejemplo/logout", "textos": ["Hasta luego"]},
                   {"tag": "button", "textos": ["Share"]}, {"tag": "button", "textos": ["Pagar ahora"]},
                   {"tag": "button", "textos": ["Borrar todo"]}, {"tag": "button", "textos": ["Sign up"]},
                   {"tag": "button", "textos": ["Enviar mensaje"]}, {"tag": "button", "textos": ["", "btn-delete-row"]},
                   {"tag": "input", "tipo": "file", "textos": ["Subir"]}, {"tag": "button", "textos": ["Comprar"]},
                   {"tag": "button", "textos": ["Try Excalidraw+ 14-day free trial"]}]
        for info in riesgos:
            with self.subTest(info=info):
                self.assertTrue(G.riesgo_clic(info, self.URL))

    def test_riesgo_campo(self):
        texto = {"tag": "input", "tipo": "text", "editable": True, "nombre": "Nombre"}
        self.assertIsNone(G.riesgo_campo(texto))
        self.assertTrue(G.riesgo_campo(texto, "Enter"))                    # Enter en input enviaría el formulario
        self.assertIsNone(G.riesgo_campo(dict(texto, tag="textarea", multilinea=True), "Enter"))
        self.assertTrue(G.riesgo_campo(None))
        self.assertTrue(G.riesgo_campo({"editable": False}))
        self.assertTrue(G.riesgo_campo(dict(texto, tipo="password")))
        self.assertTrue(G.riesgo_campo(dict(texto, autocomplete="cc-number")))
        self.assertTrue(G.riesgo_campo(dict(texto, nombre="Número de tarjeta")))

    def test_texto_demo(self):
        self.assertEqual(G.texto_demo("  Ana   Demo "), "Ana Demo")
        self.assertEqual(G.texto_demo("demo@example.com"), "demo@example.com")
        self.assertEqual(G.texto_demo("Calle 5 de mayo 2026"), "Calle 5 de mayo 2026")
        for malo in ("persona@empresa.mx", "4111 1111 1111 1111", "www.otro.com", "", 5):
            with self.subTest(malo=malo):
                with self.assertRaises(G.GuionError):
                    G.texto_demo(malo)


# ====================================================================== trazos
class TestTrazos(unittest.TestCase):
    def _dentro(self, golpes, caja, margen):
        x, y, w, h = T.caja_de(golpes)
        self.assertGreaterEqual(x, caja[0] - margen)
        self.assertGreaterEqual(y, caja[1] - margen)
        self.assertLessEqual(x + w, caja[0] + caja[2] + margen)
        self.assertLessEqual(y + h, caja[1] + caja[3] + margen)

    def test_formas(self):
        caja = (100, 200, 300, 150)
        for forma in ("rect", "elipse", "flecha", "linea"):
            for modo in ("contorno", "arrastre"):
                with self.subTest(forma=forma, modo=modo):
                    g = T.forma(forma, caja, modo=modo)
                    self.assertTrue(g and all(len(x) >= 2 for x in g))
                    self._dentro(g, caja, 40)
        self.assertEqual(len(T.forma("rect", caja, modo="arrastre")), 1)          # con la herramienta: un arrastre
        self.assertEqual(len(T.forma("flecha", caja)), 2)                         # a mano: línea + punta
        palabra = T.forma("palabra", (100, 300, 400, 100), texto="Hola")
        self.assertGreaterEqual(len(palabra), 5)                                  # h(2) o(1) l(1) a(1)
        self._dentro(palabra, (100, 300, 400, 100), 25)
        self.assertTrue(T.letras_validas("hola mundo"))
        self.assertFalse(T.letras_validas("zorro"))
        self.assertEqual(T.forma("rect", caja), T.forma("rect", caja))            # determinista

    def test_muestrear(self):
        golpes = T.forma("palabra", (0, 0, 300, 90), texto="hola")
        cuadros = T.muestrear(golpes, 1.5, fps=30, sub=4)
        self.assertEqual(len(cuadros), 45)
        evs = [m[3] for c in cuadros for m in c if m[3]]
        self.assertEqual(evs.count("baja"), len(golpes))
        self.assertEqual(evs.count("sube"), len(golpes))
        abajo = False
        for e in evs:                                          # siempre alterna: baja, sube, baja…
            self.assertEqual(e, "sube" if abajo else "baja")
            abajo = not abajo
        self.assertFalse(abajo)
        pts = T.camino_mano((0, 0), (300, 120), 20)
        self.assertEqual(len(pts), 20)
        self.assertEqual(pts[-1], (300, 120))


# ====================================================================== heurísticas (sin navegador)
def _inv_lienzo(herr=("rect", "flecha", "lapiz", "texto", "seleccion"), vw=1440, vh=900):
    rej = [[2] * 16 for _ in range(10)]
    rej[0] = [0] * 16                                  # barra de herramientas arriba (opaca)
    for f in range(4, 7):
        rej[f][6:10] = [1] * 4                         # texto de bienvenida transparente encima
    hs = {k: {"sel": f'[data-deveyes-obj="{i}"]', "caja": [500 + i * 40, 20, 36, 36], "t": k.capitalize()}
          for i, k in enumerate(herr)}
    return {"vw": vw, "vh": vh, "alto": vh, "titulo": "Pizarra", "h1": "", "url": "https://pizarra.ejemplo/",
            "lienzo": {"caja": [0, 0, vw, vh], "rejilla": rej, "herramientas": hs, "pista": True}}


class TestHeuristicas(unittest.TestCase):
    def test_zona_libre(self):
        rej = [[0] * 10] + [[2] * 10 for _ in range(7)] + [[0] * 10]
        rej[4][0] = 0                                  # un botón suelto a la izquierda
        z = H.zona_libre(rej, [0, 0, 1000, 900])
        self.assertGreaterEqual(z[1], 100)             # no se mete en las barras
        self.assertLessEqual(z[1] + z[3], 800)
        self.assertGreater(z[2] * z[3], 1000 * 900 * 0.4)
        self.assertIsNone(H.zona_libre([[0, 0], [0, 0]], [0, 0, 100, 100]))

    def test_lienzo_con_herramientas(self):
        pasos, origen = H.automatico(_inv_lienzo(), "escritorio", 8)
        self.assertEqual(origen, "auto:lienzo")
        acc = [(p["accion"], p.get("forma") or p.get("objetivo", {}).get("etiqueta")) for p in pasos]
        self.assertIn(("click", "Rect"), acc)
        self.assertIn(("trazo", "rect"), acc)
        self.assertIn(("trazo", "flecha"), acc)
        self.assertIn(("trazo", "palabra"), acc)                       # con lápiz: «Hola» a mano (grande)
        rect = next(p for p in pasos if p.get("forma") == "rect")
        self.assertEqual(rect["modo"], "arrastre")                     # con la herramienta: de esquina a esquina
        self.assertTrue(all(p.get("lienzo") for p in pasos if p["accion"] == "trazo"))
        self.assertAlmostEqual(G.duracion(pasos), 8.0, delta=0.6)
        G.normalizar([{k: v for k, v in p.items() if k != "lienzo"} for p in pasos])   # cabe en el esquema
        # el dibujo queda centrado (grupo rectángulo + flecha + palabra)
        xs = [p["caja"][0] for p in pasos if p["accion"] == "trazo"] + \
             [p["caja"][0] + p["caja"][2] for p in pasos if p["accion"] == "trazo"]
        self.assertAlmostEqual((min(xs) + max(xs)) / 2, 0.5, delta=0.08)

    def test_lienzo_sin_lapiz_teclea(self):
        pasos, _ = H.automatico(_inv_lienzo(("rect", "flecha", "texto")), "escritorio", 8)
        esc = [p for p in pasos if p["accion"] == "escribir"]
        self.assertEqual(esc[0]["texto"], "Hola")
        i = pasos.index(esc[0])
        self.assertTrue(pasos[i - 2].get("lienzo"))                   # antes toca el lienzo con la herramienta Text
        self.assertEqual(pasos[i + 1], {"accion": "tecla", "tecla": "Escape"})

    def test_lienzo_sin_herramientas(self):
        inv = _inv_lienzo(())
        pasos, origen = H.automatico(inv, "movil", 6)
        self.assertEqual(origen, "auto:lienzo")
        self.assertEqual([p["forma"] for p in pasos if p["accion"] == "trazo"], ["rect", "flecha", "palabra"])
        self.assertTrue(all(p.get("modo", "contorno") == "contorno" for p in pasos if p["accion"] == "trazo"))
        self.assertFalse(any(p["accion"] == "click" for p in pasos))

    def test_formulario(self):
        campos = [{"sel": '[data-deveyes-obj="1"]', "caja": [30, 100, 320, 30], "t": "Nombre", "tipo": "text",
                   "pistas": "nombre Nombre"},
                  {"sel": '[data-deveyes-obj="2"]', "caja": [30, 150, 320, 30], "t": "Correo", "tipo": "email",
                   "pistas": "email Correo"},
                  {"sel": '[data-deveyes-obj="3"]', "caja": [30, 200, 320, 30], "t": "Teléfono", "tipo": "tel",
                   "pistas": "telefono Teléfono"},
                  {"sel": '[data-deveyes-obj="4"]', "caja": [30, 250, 320, 60], "t": "Mensaje", "tipo": "textarea",
                   "pistas": "mensaje Mensaje"}]
        inv = {"vw": 1440, "vh": 900, "alto": 900, "url": "https://x.ejemplo/", "titulo": "Contacto",
               "formularios": [{"campos": campos, "enviar": {"sel": '[data-deveyes-obj="5"]', "caja": [30, 330, 80, 30],
                                                             "t": "Enviar"}, "en_form": True}]}
        pasos, origen = H.automatico(inv, "escritorio", 8)
        self.assertTrue(origen.startswith("auto:formulario"))
        textos = [p["texto"] for p in pasos if p["accion"] == "escribir"]
        self.assertEqual(textos[:2], ["Ana Demo", "ana.demo@ejemplo.com"])
        self.assertFalse(any("55" in t for t in textos))                   # el teléfono no se llena
        for t in textos:
            G.texto_demo(t)                                                 # todo es de demostración
        envio = [p for p in pasos if "Enviar" in json.dumps(p, ensure_ascii=False)]
        self.assertTrue(envio and all(p["accion"] == "hover" for p in envio))   # se señala, NUNCA se da clic
        self.assertIsNone(H.valor_demo({"pistas": "Número de tarjeta", "tipo": "text"}))
        self.assertIsNone(H.valor_demo({"pistas": "clave", "tipo": "password"}))
        self.assertEqual(H.valor_demo({"pistas": "Buscar", "tipo": "search"}), "demo")

    def test_secciones_sin_riesgo(self):
        nav = [{"sel": f'[data-deveyes-obj="{i}"]', "caja": [10, 40 * i, 180, 30], "t": t, "href": f"https://x.ejemplo/{h}"}
               for i, (t, h) in enumerate([("Reportes", "reportes"), ("Salir", "logout"), ("Borrar todo", "borrar-todo"),
                                           ("Clientes", "clientes"), ("Pagos", "pagos")])]
        inv = {"vw": 1440, "vh": 900, "alto": 900, "url": "https://x.ejemplo/tablero", "titulo": "Tablero", "nav": nav}
        pasos, origen = H.automatico(inv, "escritorio", 8)
        self.assertEqual(origen, "auto:secciones")
        idas = [p["objetivo"]["etiqueta"] for p in pasos if p["accion"] == "navegar"]
        self.assertEqual(idas, ["Reportes", "Clientes"])

    def test_landing(self):
        med = {"vh": 900, "vw": 1440, "alto": 4000, "h1": "Junta puntos",
               "anclas": [{"y": 900, "t": "Premios"}, {"y": 1800, "t": "Tablero"}],
               "ctas": [{"i": 0, "t": "Empieza", "x": 700, "y": 500, "w": 120, "h": 44}]}
        inv = {"vw": 1440, "vh": 900, "alto": 4000, "url": "https://x.ejemplo/", "medidas": med}
        pasos, origen = H.automatico(inv, "escritorio", 8)
        self.assertEqual(origen, "auto:pagina")
        self.assertTrue(any(p["accion"] == "scroll" and p.get("hasta_y") for p in pasos))
        hov = [p for p in pasos if p["accion"] == "hover"]
        self.assertEqual(hov[0]["objetivo"]["selector"], '[data-deveyes-cta="0"]')
        self.assertAlmostEqual(G.duracion(pasos), 8.0, delta=0.05)
        pasos_m, _ = H.automatico(dict(inv, medidas=med), "movil", 8)
        self.assertFalse(any(p["accion"] == "hover" for p in pasos_m))     # en celular no hay cursor


# ====================================================================== marcas de eventos
class TestEventos(unittest.TestCase):
    def test_marcas(self):
        with tempfile.TemporaryDirectory() as d:
            video = os.path.join(d, "recorridos", "recorrido_1.mp4")
            ruta = EV.ruta_eventos(video)
            self.assertTrue(ruta.endswith("recorrido_1.eventos.json"))
            m = EV.Marcas(ruta, escala=1920 / 1440, ancho=1920, alto=1200)
            self.assertEqual(EV.leer(video), [])                      # el archivo existe desde el inicio
            m.agregar(1.23456, "click", (600, 30, 36, 36), "[App] Rectangle")
            self.assertEqual(len(EV.leer(video)), 1)                  # se escribe mientras pasa
            m.agregar(2.0, "trazo", (-50, 800, 300, 400), "rectángulo")      # se recorta al cuadro
            m.agregar(2.5, "scroll", None)
            self.assertIsNone(m.agregar(3.0, "aparece", (5000, 5000, 10, 10)))   # fuera del cuadro: no cuenta
            with self.assertRaises(ValueError):
                m.agregar(1.0, "hover", (0, 0, 1, 1))
            ev = m.agregar(4.0, "escribir", (100, 100, 10, 30), "Hola")
            m.ampliar(ev, (100, 100, 90, 30))
            leidos = EV.leer(ruta)
            self.assertEqual([e["tipo"] for e in leidos], ["click", "trazo", "scroll", "escribir"])
            for e in leidos:
                self.assertTrue(set(e) <= {"t", "tipo", "caja", "texto"})    # formato FIJO
                self.assertTrue(all(isinstance(v, int) for v in e["caja"]))
            self.assertEqual(leidos[0]["t"], 1.235)
            self.assertEqual(leidos[0]["caja"], [800, 40, 48, 48])
            self.assertEqual(leidos[0]["texto"], "(App) Rectangle")             # dato limpio
            self.assertEqual(leidos[1]["caja"], [0, 1067, 333, 133])
            self.assertEqual(leidos[2]["caja"], [0, 0, 1920, 1200])
            self.assertEqual(leidos[3]["caja"], [133, 133, 120, 40])
            with open(ruta, "w", encoding="utf-8") as fh:
                fh.write("[{\"t\": 1, \"tipo\": \"raro\", \"caja\": [0,0,1,1]}, {\"t\": \"x\"}]")
            self.assertEqual(EV.leer(ruta), [])


# ====================================================================== salud
class TestSalud(unittest.TestCase):
    EXCALIDRAW = ("Your drawings are saved in your browser's storage. Browser storage can be cleared unexpectedly. "
                  "Save your work to a file regularly to avoid losing it. Open Ctrl+O Help ? Live collaboration... "
                  "Sign up To move canvas, hold Scroll wheel or Space while dragging, or use the hand tool "
                  "Export, preferences, languages, ... Pick a tool & Start drawing! Shortcuts & help")

    def test_falso_error_de_excalidraw(self):
        s = SA.evaluar({"http": 200, "titulo": "Excalidraw — Collaborative whiteboarding made easy",
                        "h1": "", "texto": self.EXCALIDRAW, "largo": len(self.EXCALIDRAW), "uniforme": 0.953,
                        "errores_js": 0})
        self.assertEqual(s["estado"], "ok", s)
        self.assertEqual(s["motivos"], [])
        # palabras sueltas en la app tampoco: «error», «warning», «cleared»
        texto = "Error log viewer. Warning: 3 tasks overdue. Cache cleared. " * 20
        self.assertEqual(SA.evaluar({"http": 200, "titulo": "Panel", "texto": texto, "largo": len(texto)})["estado"], "ok")
        self.assertEqual(SA.evaluar({"http": 200, "titulo": "500 ideas para tu negocio", "texto": texto,
                                     "largo": len(texto)})["estado"], "ok")
        self.assertEqual(SA.evaluar({"http": 200, "titulo": "Agenda", "h1": "Un momento especial",
                                     "texto": texto, "largo": len(texto)})["estado"], "ok")

    def test_fallas_reales(self):
        casos = [
            ({"http": 404, "titulo": "404 Not Found", "texto": "Page not found.", "largo": 15}, "error"),
            ({"http": 200, "titulo": "Mi app", "texto": "404 | This page could not be found.", "largo": 35}, "error"),
            ({"http": 502, "titulo": "Bad Gateway", "texto": "", "largo": 0}, "error"),
            ({"http": 200, "titulo": "App", "texto": "Application error: a client-side exception has occurred "
                                                     "(see the browser console for more information).", "largo": 90},
             "error"),
            ({"http": 403, "titulo": "Just a moment...", "texto": "Checking if the site connection is secure",
              "largo": 40}, "bloqueo"),
            ({"http": 200, "titulo": "x", "texto": "hola", "largo": 4, "reto": True}, "bloqueo"),
            ({"fallo": "no existe ese sitio"}, "caida"),
            ({"http": 200, "titulo": "", "texto": "", "largo": 0, "uniforme": 1.0}, "vacia"),
            ({"http": 200, "titulo": "", "texto": "", "largo": 0, "uniforme": 0.999, "errores_js": 2}, "error"),
            ({"http": 200, "url": "chrome-error://chromewebdata/"}, "caida"),
        ]
        for senales, estado in casos:
            with self.subTest(s=senales):
                r = SA.evaluar(senales)
                self.assertEqual(r["estado"], estado, r)
                self.assertTrue(r["motivos"])
        # 404 con la página completa (SPA en hosting estático): sana, pero se dice
        largo = "Contenido real de la app " * 40
        r = SA.evaluar({"http": 404, "titulo": "Mi app", "texto": largo, "largo": len(largo), "uniforme": 0.8})
        self.assertEqual(r["estado"], "ok")
        self.assertIn("404", r["motivos"][0])
        self.assertEqual(SA.resumen(r), "ok")
        self.assertTrue(SA.resumen({"estado": "error", "motivos": ["x"]}).startswith("error: x"))

    def test_uniformidad_y_cambio(self):
        from PIL import Image, ImageDraw
        blanca = Image.new("RGB", (1440, 900), "white")
        self.assertEqual(SA.uniformidad(blanca), 1.0)
        pizarra = blanca.copy()
        d = ImageDraw.Draw(pizarra)
        d.rectangle((500, 10, 940, 60), fill=(240, 240, 250), outline=(200, 200, 210))     # barra
        for y in range(300, 420, 30):
            d.text((560, y), "Browser storage can be cleared unexpectedly." * 1, fill=(140, 140, 140))
        d.rectangle((560, 450, 860, 470), fill=(105, 101, 219))
        self.assertLess(SA.uniformidad(pizarra), SA.UMBRAL_UNIFORME)
        self.assertGreater(SA.cambio(blanca, pizarra), 0.0)
        self.assertEqual(SA.cambio(blanca, blanca), 0.0)
        b = io.BytesIO()
        pizarra.save(b, "JPEG", quality=90)
        r = SA.de_recorrido({"estado": "ok", "motivos": [], "http": 200}, b.getvalue(), b.getvalue(), 0)
        self.assertEqual(r["estado"], "ok")
        r = SA.de_recorrido({"estado": "ok", "motivos": []}, blanca, blanca, 0)
        self.assertEqual(r["estado"], "vacia")
        r = SA.de_recorrido({"estado": "error", "motivos": ["respondió 500"]}, pizarra, pizarra, 0)
        self.assertEqual(r["estado"], "error")

    def test_salud_de_archivo(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "programa", "recorridos"))
            ficha = {"v": "de-programa/1", "recorridos": [
                {"ruta": "programa/recorridos/recorrido_1.mp4", "salud": {"estado": "ok", "motivos": []}},
                {"ruta": "programa/recorridos/recorrido_2.mp4", "salud": {"estado": "error", "motivos": ["502"]}}],
                "capturas": [{"ruta": "programa/capturas/movil_inicio.jpg", "salud": {"estado": "ok"}}]}
            with open(os.path.join(d, "programa", "ficha.json"), "w", encoding="utf-8") as fh:
                json.dump(ficha, fh)
            r1 = os.path.join(d, "programa", "recorridos", "recorrido_1.mp4")
            self.assertEqual(SA.salud_de_archivo(r1)["estado"], "ok")
            self.assertEqual(SA.salud_de_archivo(r1.replace("_1", "_2"))["estado"], "error")
            self.assertEqual(SA.salud_de_archivo(os.path.join(d, "programa", "capturas", "movil_inicio.jpg"))["estado"],
                             "ok")
            self.assertIsNone(SA.salud_de_archivo(os.path.join(d, "programa", "recorridos", "otro.mp4")))
            self.assertIsNone(SA.salud_de_archivo(os.path.join(d, "fuera.mp4")))


# ====================================================================== logo en alta
class TestLogoAlta(unittest.TestCase):
    def test_lado_y_aspecto(self):
        self.assertEqual(M.lado_objetivo(229, 28), M.LADO_ANCHO)
        self.assertEqual(M.lado_objetivo(40, 40), M.LADO_CUADRADO)
        self.assertEqual(M.lado_objetivo(None, 0), M.LADO_CUADRADO)
        self.assertAlmostEqual(M._aspecto_svg(b'<svg xmlns="x" viewBox="0 0 230 28"><path/></svg>'), 230 / 28)
        self.assertAlmostEqual(M._aspecto_svg(b'<svg width="40" height="20"></svg>'), 2.0)
        self.assertIsNone(M._aspecto_svg(b"<svg></svg>"))

    def test_prefiere_la_version_grande(self):
        """El mismo logo chico (64 px, el que pide la página) y grande (512 px): se queda el grande con el origen
        del mejor candidato; un logo de 2000 px no se achica a 1024."""
        import httpx
        datos = {"/chico.png": _png((64, 64)), "/grande.png": _png((512, 512)), "/ancho.png": _png((2000, 250))}
        red.usar_transporte(httpx.MockTransport(lambda r: httpx.Response(200, content=datos[r.url.path],
                                                                          headers={"content-type": "image/png"})))
        try:
            with tempfile.TemporaryDirectory() as d:
                ls = M.procesar_logos([{"origen": "encabezado", "url": "https://x.ejemplo/chico.png", "base": 140},
                                       {"origen": "encabezado (archivo grande)", "url": "https://x.ejemplo/grande.png",
                                        "base": 137},
                                       {"origen": "logotipo", "url": "https://x.ejemplo/ancho.png", "base": 60}],
                                      d, guardia=S.Guardia(resolver=False))
                self.assertEqual(len(ls), 2)
                self.assertEqual(ls[0]["origen"], "encabezado")
                self.assertEqual((ls[0]["ancho"], ls[0]["alto"]), (512, 512))
                ancho = next(x for x in ls if x["origen"] == "logotipo")
                self.assertEqual(ancho["ancho"], 2000)                    # hasta 2048 sin achicar
        finally:
            red.usar_transporte(None)
        from PIL import Image
        chico = Image.open(io.BytesIO(_png((64, 64))))
        grande = Image.open(io.BytesIO(_png((1024, 1024))))
        c = {"base": 100}
        self.assertGreater(M._puntos(c, grande, True), M._puntos(c, chico, False) + 20)


# ====================================================================== con navegador (páginas locales)
@unittest.skipUnless(_hay_navegador(), "sin Edge/Chrome, Playwright o ffmpeg")
class TestNavegadorGuion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from videostudio.programa import navegador as N
        from videostudio.programa.tests.paginas_prueba import ServidorPrueba
        cls.srv = ServidorPrueba()
        cls.tmp = tempfile.mkdtemp(prefix="deveyes_guion_")
        cls.guardia = S.Guardia()
        cls.nav = N.Navegador(os.path.join(cls.tmp, ".nav"), guardia=cls.guardia, gpu=False)
        cls.nav.abrir()

    @classmethod
    def tearDownClass(cls):
        cls.nav.cerrar()
        cls.srv.cerrar()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _abrir(self, ruta, vista="escritorio"):
        from videostudio.programa import capturas as C
        ctx = self.nav.contexto(vista)
        pg = self.nav.pagina(ctx)
        err = SA.escuchar(pg)
        resp = C.ir(pg, self.srv.url(ruta), 20000)
        return ctx, pg, err, resp

    def _grabar(self, pg, nombre, vista="escritorio", dur=6.0, **kw):
        from videostudio.programa import recorrido as R
        return R.grabar(pg, os.path.join(self.tmp, nombre + ".mp4"), vista=vista, dur=dur,
                        ancho_salida=960 if vista == "escritorio" else 780, guardia=self.guardia, **kw)

    def test_lienzo_dibuja_y_marca(self):
        """La pizarra local: elige herramientas, dibuja rectángulo, flecha y «Hola» a mano; nunca toca «Share»; las
        marcas coinciden con lo que se ve (spot-check de 3 eventos contra los cuadros)."""
        ctx, pg, err, resp = self._abrir("/pizarra")
        try:
            info = self._grabar(pg, "lienzo", dur=8.0, errores=err,
                                salud_pagina=SA.evaluar({"http": resp.status}))
            formas = pg.evaluate("() => window.__formas.map(f => f.t)")
            self.assertEqual(formas[:2], ["rect", "flecha"], formas)
            self.assertIn("lapiz", formas)                                # «Hola» a mano con el lápiz
            self.assertFalse(pg.evaluate("() => !!window.__compartido"))  # Share jamás
            # la grabación no le quita a la página su emulación (antes quedaba a densidad 1: canvas a 1x agrandado)
            self.assertEqual(pg.evaluate("() => [innerWidth, innerHeight, devicePixelRatio]"), [1440, 900, 2])
        finally:
            ctx.close()
        self.assertEqual(info["guion"], "auto:lienzo")
        self.assertAlmostEqual(info["dur"], 8.0, delta=0.5)
        self.assertEqual((info["ancho"], info["alto"]), (960, 600))
        self.assertEqual(info["salud"]["estado"], "ok")
        self.assertGreater(info["cambio_visual"], 0.01)                   # el lienzo cambió de verdad
        evs = EV.leer(info["ruta"])
        self.assertEqual(len(evs), info["n_eventos"])
        tipos = [e["tipo"] for e in evs]
        self.assertGreaterEqual(tipos.count("click"), 3)
        self.assertGreaterEqual(tipos.count("trazo"), 3)
        self.assertEqual([e["t"] for e in evs], sorted(e["t"] for e in evs))
        for e in evs:
            x, y, w, h = e["caja"]
            self.assertTrue(0 <= x and 0 <= y and x + w <= 960 and y + h <= 600, e)
        self._cotejar(info["ruta"], evs)

    def _cotejar(self, video, evs):
        """Spot-check: un clic de herramienta cae sobre la barra; un trazo cambia los pixeles DENTRO de su caja."""
        import subprocess
        import numpy as np
        from PIL import Image

        def cuadro(t):
            r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, t):.3f}", "-i", video, "-frames:v", "1",
                                "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True, check=True)
            return np.asarray(Image.open(io.BytesIO(r.stdout)).convert("L"), dtype=np.int16)
        clic = next(e for e in evs if e["tipo"] == "click")
        self.assertLess(clic["caja"][1], 600 * 0.15)                     # la barra de herramientas está arriba
        trazos = [e for e in evs if e["tipo"] == "trazo"][:2]
        for e in trazos:
            x, y, w, h = e["caja"]
            antes, despues = cuadro(e["t"] - 0.1), cuadro(e["t"] + 1.2)
            dentro = np.abs(despues[y:y + h, x:x + w] - antes[y:y + h, x:x + w]) > 40
            self.assertGreater(dentro.mean(), 0.003, e)                  # algo se dibujó en esa caja

    def test_formulario_demo_sin_enviar(self):
        ctx, pg, err, _ = self._abrir("/contacto")
        try:
            info = self._grabar(pg, "formulario", dur=8.0)
            valores = pg.evaluate("() => ({n: document.querySelector('[name=nombre]').value, "
                                  "e: document.querySelector('[name=email]').value, "
                                  "t: document.querySelector('[name=telefono]').value, "
                                  "c: document.querySelector('[name=card-number]').value, "
                                  "u: document.querySelector('[name=usuario]').value})")
        finally:
            ctx.close()
        self.assertEqual(valores["n"], "Ana Demo")
        self.assertEqual(valores["e"], "ana.demo@ejemplo.com")
        self.assertEqual((valores["t"], valores["c"], valores["u"]), ("", "", ""))    # tel, tarjeta, login: nada
        self.assertFalse(any(m == "POST" for m, _ in self.srv.pedidos))             # nunca se envió
        evs = EV.leer(info["ruta"])
        self.assertGreaterEqual([e["tipo"] for e in evs].count("escribir"), 2)
        self.assertEqual(next(e for e in evs if e["tipo"] == "escribir")["texto"], "Ana Demo")

    def test_tablero_visita_secciones_seguras(self):
        antes = len(self.srv.pedidos)
        ctx, pg, err, _ = self._abrir("/tablero")
        try:
            info = self._grabar(pg, "tablero", dur=6.0)
        finally:
            ctx.close()
        rutas = [r for _m, r in self.srv.pedidos[antes:]]
        self.assertIn("/reportes", rutas)
        self.assertFalse(any(r.startswith(("/logout", "/borrar")) for r in rutas))
        self.assertIn("navegar", [e["tipo"] for e in EV.leer(info["ruta"])])

    def test_lista_baja_su_contenedor(self):
        ctx, pg, err, _ = self._abrir("/lista")
        try:
            info = self._grabar(pg, "lista", dur=5.0)
            y = pg.evaluate("() => document.querySelector('main').scrollTop")
        finally:
            ctx.close()
        self.assertGreater(y, 100)
        sc = [e for e in EV.leer(info["ruta"]) if e["tipo"] == "scroll"]
        self.assertTrue(sc)
        self.assertGreater(sc[0]["caja"][0], 0)                         # la caja es el contenedor, no la ventana

    def test_guion_dado_y_filtros(self):
        """Un guion de la IA: lo seguro se hace, lo prohibido (Share, liga a otro sitio) se salta con aviso."""
        guion = G.normalizar([{"accion": "click", "objetivo": {"texto": "Share"}},
                              {"accion": "navegar", "url": "https://otro.ejemplo/"},
                              {"accion": "click", "objetivo": {"etiqueta": "Rectangle"}},
                              {"accion": "trazo", "forma": "rect", "caja": [0.3, 0.4, 0.3, 0.25], "modo": "arrastre",
                               "dur": 0.8},
                              {"accion": "escribir", "texto": "Hola"}])
        ctx, pg, err, _ = self._abrir("/pizarra", "movil")
        try:
            info = self._grabar(pg, "dado", vista="movil", dur=3.0, guion=guion)
            self.assertFalse(pg.evaluate("() => !!window.__compartido"))
            self.assertEqual(pg.evaluate("() => window.__formas.map(f => f.t)"), ["rect"])
        finally:
            ctx.close()
        self.assertEqual(info["guion"], "dado")
        self.assertEqual(info["pasos"], 2)
        avisos = " ".join(info["avisos"])
        self.assertIn("Share", avisos)
        self.assertIn("mismo sitio", avisos)
        self.assertIn("No escribí", avisos)                      # sin campo de texto con foco: no teclea atajos
        self.assertEqual(info["ancho"], 780)

    def test_salud_paginas_reales(self):
        esperado ={"/pizarra": "ok", "/no-existe": "error", "/blanco": "error", "/reto": "bloqueo"}
        for ruta, estado in esperado.items():
            with self.subTest(ruta=ruta):
                ctx, pg, err, resp = self._abrir(ruta)
                try:
                    pg.wait_for_timeout(300)
                    foto = os.path.join(self.tmp, "salud.png")
                    pg.screenshot(path=foto)
                    s = SA.de_pagina(pg, http=resp.status, errores=err, captura=foto)
                finally:
                    ctx.close()
                self.assertEqual(s["estado"], estado, s)

    def test_logo_vector_en_alta(self):
        """Un <svg> sin texto se dibuja como vector a 1024-2048 px; uno con texto se fotografía a escala alta."""
        ctx = self.nav.contexto("escritorio")
        pg = self.nav.pagina(ctx)
        try:
            pg.set_content("<html><body style='margin:0;background:#fff'><header>"
                           "<a href='/'><svg class='logo-icono' width='40' height='40' viewBox='0 0 40 40'>"
                           "<rect width='40' height='40' rx='8' fill='currentColor' style='color:#6965db'/>"
                           "<circle cx='20' cy='20' r='8' fill='#fff'/></svg></a>"
                           "<svg class='logo-texto' width='230' height='28' viewBox='0 0 230 28'>"
                           "<text x='0' y='22' font-size='22' font-family='Arial' fill='#1e1e60'>DEMODRAW</text>"
                           "</svg></header></body></html>")
            dom = M.extraer_dom(pg)
            cands = M.candidatos_logo(dom, None)
            ls = M.procesar_logos(cands, os.path.join(self.tmp, "logos"), guardia=self.guardia, page=pg, ctx=ctx)
            # la foto a escala alta no le quita a la página su tamaño ni su densidad (antes: 496x428 a 1x y el
            # recorrido de Excalidraw ya no encontraba el lienzo)
            self.assertEqual(pg.evaluate("() => [innerWidth, innerHeight, devicePixelRatio]"), [1440, 900, 2])
        finally:
            ctx.close()
        icono = next(x for x in ls if abs(x["ancho"] / x["alto"] - 1) < 0.2)
        texto = next(x for x in ls if x["ancho"] / x["alto"] > 3)
        self.assertGreaterEqual(max(icono["ancho"], icono["alto"]), 900)
        self.assertTrue(icono["vector"])
        self.assertGreaterEqual(texto["ancho"], 900)              # foto a ~9x (antes salía a 2x: ~250 px)
        from PIL import Image
        with Image.open(icono["archivo"]) as im:
            px = im.convert("RGBA").getpixel((im.width // 8, im.height // 2))
            self.assertGreater(px[2], px[1])                      # currentColor resuelto (morado), no negro
            self.assertEqual(im.convert("RGBA").getpixel((0, 0))[3], 0)   # esquina redondeada: transparente


if __name__ == "__main__":
    unittest.main()
