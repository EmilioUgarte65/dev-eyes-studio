# -*- coding: utf-8 -*-
import os
import unittest
from unittest import mock

from videostudio import lienzo, movimiento as mv

G = {"concepto": "eclipse de lattes", "direccion": {"paleta": ["#F4E7CF", "#FF5B2E", "#F5B83D", "#2B1437"]}, "escenas": [
    {"voz": "[curious] ¿Ya salió la luna?"}, {"voz": "[excited] Es tu latte."}, {"voz": "[proud] Café Luna, este viernes."}]}
with open(os.path.join(lienzo.AQUI, "ejemplo.js"), encoding="utf-8") as fh:
    EJ = fh.read()


class LienzoTest(unittest.TestCase):
    def test_ejemplo_y_pieza(self):
        self.assertEqual(lienzo.validar(EJ), [])
        p = lienzo.pieza_de(G, EJ, marca={"nombre": "Café Luna"})
        self.assertEqual(mv.validar(p), [])
        n = mv.normalizar(p)
        self.assertEqual(len(n["escenas"]), 3)
        self.assertTrue(all(e["codigo"] and e["voz"]["palabras"] for e in n["escenas"]))
        self.assertLess(len(mv.previa_html(p)) / 1024, 900)               # el código viaja una sola vez
        self.assertIn("function cuadro", lienzo.prompt())

    def test_codigo_peligroso_no_pasa(self):
        for malo in ("fetch('x')", "window.x", "document.title", "Math.random()", "new Date()", "new Image()", "setTimeout(()=>0,1)", "eval('1')",
                     "x.constructor", "while(true){}", "localStorage.a", "import a from 'b'", "new Function('a')"):
            self.assertTrue(lienzo.validar("function cuadro(x,T,U){" + malo + "}" if not malo.startswith("import") else malo + ";\nfunction cuadro(x,T,U){}"), malo)
        for raro in (None, 3, "", "function otra(){}", "function cuadro(){}" + "a" * 70000):
            self.assertTrue(lienzo.validar(raro))

    def test_mira_corrige_y_se_queda_la_mejor(self):
        resp = iter([{"codigo": "function cuadro(x,T,U){fetch('a')}"}, {"codigo": EJ}, {"puntaje": 7.2, "problemas": ["a"], "codigo": EJ + "//2"},
                     {"puntaje": 6.1, "problemas": ["b"], "codigo": EJ + "//3"}, {"puntaje": 6.5, "problemas": ["c"], "codigo": None}])
        with mock.patch.object(lienzo, "_hoja", return_value=(b"jpg", [])), mock.patch.object(mv, "preparar_voz"):
            r = lienzo.crear(G, marca={"nombre": "Café Luna"}, musica=False, llamar=lambda t, i, e, et: {"json": next(resp)})
        self.assertEqual((r["puntaje"], r["codigo"], r["aprobado"]), (7.2, EJ, True))

    def test_un_cambio_es_una_llamada(self):
        resp = iter([{"codigo": EJ + "//x"}])
        with mock.patch.object(lienzo, "_hoja", return_value=(b"jpg", [])), mock.patch.object(mv, "preparar_voz"):
            r = lienzo.crear(G, codigo=EJ, cambios="más grande", rondas=1, musica=False, llamar=lambda t, i, e, et: {"json": next(resp)})
        self.assertTrue(r["codigo"].endswith("//x"))

    def test_una_transicion_no_es_defecto(self):
        a = [{"t": 2.0, "tipo": "tapado", "txt": "x"}, {"t": 2.05, "tipo": "tapado", "txt": "x"}]
        self.assertEqual(lienzo.resumen_revision(a), [])
        self.assertEqual(len(lienzo.resumen_revision(a + [{"t": 2.8, "tipo": "tapado", "txt": "x"}])), 1)
        self.assertEqual(len(lienzo.resumen_revision(a, fijo=True)), 1)

    def test_lo_que_no_corre_se_dice(self):
        with mock.patch.object(lienzo, "_hoja", side_effect=RuntimeError("U.nada is not a function")), mock.patch.object(mv, "preparar_voz"), \
                self.assertRaises(ValueError) as e:
            lienzo.crear(G, musica=False, llamar=lambda t, i, e, et: {"json": {"codigo": EJ}})
        self.assertIn("U.nada", str(e.exception))


@unittest.skipUnless(os.environ.get("DEVEYES_PRUEBAS_PESADAS") == "1", "define DEVEYES_PRUEBAS_PESADAS=1")
class DibujaTest(unittest.TestCase):
    def test_mide_los_defectos_de_verdad(self):
        from videostudio.lienzo import maqueta
        g = {**G, "escenas": G["escenas"][:1] * 6}
        cod = """function toma(x,i,U){U.fondo('#ffffff');U.circ(540,400,200,'#111111');
 if(i===0)U.texto('claro',540,1200,{tam:200,color:'#eeeeee'});
 if(i===1){U.texto('debajo',540,1200,{tam:200,color:'#000'});U.rect(100,1000,880,300,'#f00');}
 if(i===2){U.texto('uno',540,1200,{tam:200,color:'#000'});U.texto('dos',560,1220,{tam:200,color:'#00f'});}
 if(i===3)U.texto('cortadísimo',900,1200,{tam:200,color:'#000'});
 if(i===4)U.fondo('#ffffff');
 if(i===5)U.texto('bien',540,1200,{tam:200,color:'#000'});}"""
        m = maqueta.revisada(g, cod)[1]
        for e, q in ((1, "no se lee"), (2, "tapado"), (3, "encimados"), (4, "se sale"), (5, "vacía")):
            self.assertTrue(any(x.startswith(f"escena {e}:") and q in x for x in m), (e, q, m))
        self.assertFalse(any(x.startswith("escena 6") for x in m), m)
        self.assertEqual(lienzo.revisar_cuadros(G, EJ, marca={"nombre": "Café Luna"}, n=16)[1], [])      # el ejemplo no da falsas alarmas

    def test_se_dibuja_de_verdad(self):
        import io
        import numpy as np
        from PIL import Image
        im = np.asarray(Image.open(io.BytesIO(mv.previa_imagen(lienzo.pieza_de(G, EJ, marca={"nombre": "Café Luna"}), 6))).convert("RGB")).reshape(-1, 3).astype(int)
        for c in ((255, 91, 46), (43, 20, 55)):                          # naranja y uva de la paleta, no un estilo de fábrica
            self.assertGreater((abs(im - np.array(c)).max(1) < 26).mean(), 0.05, c)


if __name__ == "__main__":
    unittest.main()
