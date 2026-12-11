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
                 ({"escenas": [{"titulo": "x", "dur": 55}] * 6}, "el máximo es 300"),
                 ({"escenas": [{"titul": "x"}]}, "¿Quisiste decir «titulo»?"),
                 ({"escenas": [{"datos": [["a", -2], ["b", 3]]}]}, "negativo"), ("hola", "objeto JSON")]
        for p, txt in casos:
            e = mov.validar(p)
            self.assertTrue(e and any(txt in x for x in e), (p, e))
        with self.assertRaises(mov.PiezaError):
            mov.normalizar({"escenas": []})

    def test_tutorial_de_5_minutos_cabe(self):
        e = mov.validar({"escenas": [{"titulo": "x", "dur": 47}] * 6})   # 282 s
        self.assertFalse(any("máximo es" in x for x in e), e)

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


class Elementos(unittest.TestCase):
    def test_la_guia_ensena_dibujos_validos_y_cabe(self):
        from videostudio.movimiento.elementos import guia
        for d in guia.ejemplos():
            self.assertEqual(mov.elementos.validar(d), [], d["id"])
        self.assertLess(len(guia.prompt()) / 3.0, 1700)

    def test_24_pedidos_y_biblioteca_validos(self):
        n = 0
        for f in ("a", "b"):
            with open(os.path.join(os.path.dirname(__file__), "dibujos", f + ".json"), encoding="utf-8") as fh:
                for d in json.load(fh):
                    self.assertEqual(mov.elementos.validar(d), [], d["id"])
                    n += 1
        self.assertEqual(n, 24)
        self.assertGreaterEqual(len([x for x in mov.elementos.lista() if x["de"] == "lib"]), 20)

    def test_validar_es_total(self):
        """Cualquier valor en cualquier campo: lista de errores en español, jamás una excepción."""
        import copy
        from videostudio.movimiento.elementos import guia
        with open(os.path.join(os.path.dirname(__file__), "dibujos", "b.json"), encoding="utf-8") as fh:
            b = json.load(fh)
        base = guia.ejemplos() + [b[i] for i in (1, 2, 11)]

        def rutas(x, r=()):
            yield r
            if isinstance(x, dict):
                for k in x:
                    yield from rutas(x[k], r + (k,))
            elif isinstance(x, list):
                for k in range(min(len(x), 6)):
                    yield from rutas(x[k], r + (k,))
        total = 0
        for d in base:
            for r in list(rutas(d))[1:]:
                for v in ([], [1, "a"], {}, {"x": 1}, 7, -1e9, None, True, "brillo", [[[]]]):
                    c = copy.deepcopy(d)
                    o = c
                    for k in r[:-1]:
                        o = o[k]
                    o[r[-1]] = v
                    e = mov.elementos.validar(c)
                    self.assertTrue(isinstance(e, list) and all(isinstance(x, str) for x in e), (r, v))
                    total += 1
        for v in (None, 3, [], "x", "{", {"partes": 5}, {"partes": [[]]}, {"estados": []}):
            self.assertTrue(mov.elementos.validar(v))
        self.assertGreater(total, 1500)

    def test_ciclos_y_profundidad(self):
        d = {"id": "x_y", "descripcion": "prueba de ciclo", "partes": [{"id": "a", "de": "b", "fig": [["circulo", 0, 0, 9]]}, {"id": "b", "en_brazo": "c"},
                                                                        {"id": "c", "brazo": {"de": "@a", "a": [0, 0]}}]}
        self.assertTrue(any("sí misma" in x for x in mov.elementos.validar(d)))

    def test_guardar_buscar_variante(self):
        import tempfile
        from unittest import mock
        from videostudio.movimiento.elementos import guia
        with tempfile.TemporaryDirectory() as t, mock.patch.dict(os.environ, {"DEVEYES_ELEMENTOS": t}), mock.patch("videostudio.movimiento.elementos.vista.imagen", return_value=b"x"):
            d = {**guia.ejemplos()[1], "id": "nube_rara"}
            self.assertEqual(mov.elementos.guardar(d), "usr.nube_rara@1")
            self.assertEqual(mov.elementos.guardar(d), "usr.nube_rara@1")
            self.assertEqual(mov.elementos.guardar({**d, "descripcion": "otra nube que saluda"}), "usr.nube_rara@2")
            self.assertEqual(mov.elementos.cargar("usr.nube_rara@1")["descripcion"], d["descripcion"])
            v = mov.elementos.variante("usr.nube_rara@1", {"colores": {"blanco": "rosa"}, "id": "nube_rosa"})
            self.assertIn("rosa", json.dumps(v))
        b = mov.elementos.buscar("banderines")
        self.assertEqual((b[0]["id"], b[0]["parecido"] >= 0.82), ("banderines", True))
        self.assertLess(mov.elementos.buscar("banderines de papel picado")[0]["parecido"], 0.82)

    def test_faltantes_no_truenan(self):
        p = {"escenas": [{"voz": "Hola", "elementos": [{"tipo": "piñata que se rompe"}, "banderines"]}]}
        self.assertEqual(mov.faltantes(p), [{"que": "piñata que se rompe", "escena": 1, "indice": 0}])
        self.assertEqual(mov.validar(p), [])
        self.assertEqual(len(mov.normalizar(p)["escenas"][0]["elementos"]), 1)


class Voz(unittest.TestCase):
    def test_la_voz_manda_la_duracion(self):
        from videostudio.movimiento import voz
        e = voz.estimar("[excited] Dos por uno en lattes. ¡Solo este viernes!")
        self.assertEqual([w for w, *_ in e["palabras"]], ["Dos", "por", "uno", "en", "lattes", "Solo", "este", "viernes"])
        self.assertTrue(2.2 < 8 / e["dur"] < 2.8)
        p = mov.normalizar({"escenas": [{"voz": "[curious] ¿Ya viste la luna?", "titulo": "5 pm"}, {"cta": "Ven"}]}, voces={})
        v = p["escenas"][0]["voz"]
        self.assertEqual((v["texto"], v["estimada"]), ("¿Ya viste la luna?", True))
        self.assertGreaterEqual(p["escenas"][0]["dur"], v["dur"])
        self.assertNotIn("voz", mov.normalizar({"voz": False, "escenas": [{"voz": "Hola", "titulo": "x"}]})["escenas"][0])
        self.assertNotIn("[curious]", mov.previa_html({"escenas": [{"voz": "[curious] ¿Ya?", "titulo": "x"}]}))

    def test_avisos(self):
        a = " ".join(mov.avisos({"estilo": "ilustrado", "escenas": [{"voz": "Somos la mejor calidad y servicio", "texto": "mejor calidad y servicio", "elementos": []}]}))
        for x in ("gancho", "repite la voz", "cliché", "ningún elemento", "El final"):
            self.assertIn(x, a)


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
        self.assertLess(len(s), 4400)               # ~1300 tokens
        ej = s[s.index('{"concepto"'):s.index(chr(10) * 2 + "VOZ")]
        self.assertEqual([e for e in mov.validar(json.loads(ej)) if "no encontré" not in e], [])


class MusicaTest(unittest.TestCase):
    P = {"escenas": [{"titulo": "Hola"}, {"tipo": "cierre", "titulo": "Luma", "cta": "Ven"}]}

    def test_estilo_o_cancion(self):
        import tempfile
        import wave
        from videostudio import movimiento as mv
        from videostudio.movimiento import sonido
        for m in (True, False, "alegre", "tráiler", "cumbia sonidera", "como película de espías", {"genero": "banda"}, {"partitura": {}}):
            self.assertEqual([x for x in mv.validar({**self.P, "musica": m}) if "musica" in x], [], m)
        for m in ("", {"nada": 1}, {"archivo": "https://a.b/c.mp3"}, {"archivo": "no_esta.mp3"}, {"archivo": 3}):
            self.assertTrue(mv.validar({**self.P, "musica": m}), m)
        with tempfile.TemporaryDirectory() as d:
            with wave.open(os.path.join(d, "c.wav"), "wb") as w:
                w.setnchannels(1), w.setsampwidth(2), w.setframerate(8000)
                w.writeframes(b"\x10\x10" * 8000)
            pz = {**self.P, "musica": {"archivo": "c.wav"}}
            self.assertEqual(mv.validar(pz, d), [])
            p = mv.normalizar(pz, d)
            r = sonido.musica(p, d)["ruta"]
            with wave.open(r) as w:
                self.assertAlmostEqual(w.getnframes() / w.getframerate(), mv.duracion(p), delta=0.03)

    def test_la_musica_se_oye(self):
        """Con voz, la música queda a menos de 12 dB (antes 18 y no se oía) y la previa trae la mezcla real."""
        from videostudio.movimiento import sonido
        self.assertGreaterEqual(sonido.NIVELES_VOZ["musica"], sonido.NIVELES_VOZ["voz"] - 8)
        self.assertGreaterEqual(sonido.AGACHE["medios_db"], -11)
        from videostudio import movimiento as mv
        self.assertGreater(len(sonido.previa_b64(mv.normalizar(self.P)) or ""), 10000)

if __name__ == "__main__":
    unittest.main()
