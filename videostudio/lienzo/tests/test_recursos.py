# -*- coding: utf-8 -*-
import io
import os
import tempfile
import unittest
from unittest import mock

import numpy as np

from videostudio import lienzo, movimiento as mv
from videostudio.lienzo import maqueta, recursos as Rec
from videostudio.lienzo.tests.test_lienzo import G


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(prefix="de recursos ")
        self.addCleanup(t.cleanup)
        self.d = t.name
        q = mock.patch.dict(os.environ, {"DEVEYES_CACHE": os.path.join(t.name, "cache")})
        q.start()
        self.addCleanup(q.stop)
        import trimesh
        from PIL import Image
        m = trimesh.creation.box((1, 2, 4))
        m.visual = trimesh.visual.TextureVisuals(uv=np.zeros((len(m.vertices), 2)), material=trimesh.visual.material.PBRMaterial(
            baseColorFactor=[200, 30, 30, 255], metallicFactor=0.0, roughnessFactor=0.4))
        m.export(os.path.join(self.d, "caja.glb"))
        trimesh.creation.icosphere().export(os.path.join(self.d, "bola.stl"))
        Image.new("RGB", (80, 40), "blue").save(os.path.join(self.d, "foto.png"))
        with open(os.path.join(self.d, "icono.svg"), "w", encoding="utf-8") as fh:
            fh.write('<?xml version="1.0"?><svg xmlns="http://www.w3.org/2000/svg" width="9" height="9" onload="x()"><script>alert(1)</script><image href="http://a.b/c.png"/><circle r="4"/></svg>')
        open(os.path.join(self.d, "nota.txt"), "w").close()
        self.p = mock.Mock(carpeta=self.d)
        self.p.ruta = lambda *x: os.path.join(self.d, *x)
        self.p.medios = lambda *a, **k: []

    def r(self, f):
        return os.path.join(self.d, f)


class RecursosTest(Base):
    def test_rutas_en_el_mensaje(self):
        self.assertEqual(Rec.rutas_en(f'usa "{self.r("caja.glb")}" al final'), [self.r("caja.glb")])
        self.assertEqual(Rec.rutas_en(f"usa {self.r('caja.glb')} en el final, por favor."), [self.r("caja.glb")])
        self.assertEqual({os.path.basename(x) for x in Rec.rutas_en(f"todo está en {self.d}")}, {"caja.glb", "bola.stl", "foto.png", "icono.svg"})
        for malo in ("", "C:\\", "C:\\no existe\\x.glb", "hola C: nada", f"{self.r('nota.txt')}"):
            self.assertEqual(Rec.rutas_en(malo), [], malo)

    def test_se_guardan_y_se_preparan(self):
        r = Rec.agregar_del_texto(self.p, f"con esto: {self.d}")
        self.assertEqual((len(r["nuevos"]), r["errores"]), (4, []))
        Rec.agregar_del_texto(self.p, f"con esto: {self.d}")
        self.assertEqual(len(Rec.lista(self.p)), 4)                                   # no se duplican
        d = Rec.de_proyecto(self.p)
        self.assertEqual(sorted(d["archivos"]), ["foto1", "foto2", "modelo1", "modelo2"])
        rec = Rec.preparar(d["archivos"], d["notas"])
        self.assertEqual((rec["errores"], len(rec["fichas"])), ([], 4))
        self.assertEqual(mv.validar(lienzo.pieza_de(G, "function cuadro(x,T,U){U.modelo('modelo1',{})}", recursos=rec)), [])

    def test_modelo(self):
        m = Rec.modelo(self.r("caja.glb"))
        self.assertEqual((m["tri"], max(m["caja"])), (12, 2.0))
        self.assertGreater(m["partes"][0]["color"][0], m["partes"][0]["color"][1])
        self.assertAlmostEqual(m["partes"][0]["rugo"], 0.4, places=2)
        with open(self.r("roto.glb"), "wb") as fh:
            fh.write(b"basura")
        with self.assertRaises(Rec.RecursoError):
            Rec.modelo(self.r("roto.glb"))
        rec = Rec.preparar({"a": self.r("roto.glb"), "b": self.r("caja.glb"), "c": self.r("falta.glb")})
        self.assertEqual((list(rec["modelos"]), len(rec["errores"])), (["b"], 2))     # uno dañado no detiene a los demás

    def test_svg_limpio(self):
        import base64
        s = base64.b64decode(Rec.imagen_b64(self.r("icono.svg")).split(",")[1]).decode()
        for x in ("script", "onload", "http://a.b", "<?xml"):
            self.assertNotIn(x, s)
        self.assertIn("circle", s)

    def test_captura_grande_no_se_borra(self):
        # una captura de pantalla grande se queda nítida: sin achicar a 1200 y sin pasarla a JPEG
        import base64
        from PIL import Image
        im = Image.new("RGB", (3000, 1600), "white")
        im.putpixel((2999, 1599), (0, 0, 0))
        im.save(self.r("captura.png"))
        d = Rec.imagen_b64(self.r("captura.png"))
        self.assertTrue(d.startswith("data:image/png;"), d[:30])
        with Image.open(io.BytesIO(base64.b64decode(d.split(",")[1]))) as o:
            self.assertEqual(o.size, (3000, 1600))
            self.assertEqual(o.convert("RGB").getpixel((2999, 1599)), (0, 0, 0))   # sin pérdida

    def test_fotos_sueltas_del_lienzo_tampoco_se_borran(self):
        import base64
        from PIL import Image
        Image.new("RGB", (2600, 1400), "white").save(self.r("captura.png"))
        p = lienzo.pieza_de(G, "function cuadro(x,T,U){U.foto('cap',540,900,800)}", imgs={"cap": self.r("captura.png")})
        d = p["escenas"][0]["params"]["imgs"]["cap"]
        self.assertTrue(d.startswith("data:image/png;"), d[:30])
        with Image.open(io.BytesIO(base64.b64decode(d.split(",")[1]))) as o:
            self.assertEqual(o.size, (2600, 1400))

    def test_foto_enorme_se_limita_a_4k_con_buena_calidad(self):
        import base64
        from PIL import Image
        Image.new("RGB", (6000, 3000), "red").save(self.r("enorme.jpg"), quality=95)
        d = Rec.imagen_b64(self.r("enorme.jpg"))
        self.assertTrue(d.startswith("data:image/jpeg;"))
        with Image.open(io.BytesIO(base64.b64decode(d.split(",")[1]))) as o:
            self.assertEqual(o.size, (3840, 1920))

    def test_clip_en_1080_y_fluido(self):
        import inspect
        p = inspect.signature(Rec.clip).parameters
        self.assertGreaterEqual(p["alto"].default, 1080)
        self.assertGreaterEqual(p["fps"].default, 24)

    def test_sin_blender_se_dice(self):
        open(self.r("x.fbx"), "w").close()
        with mock.patch.object(Rec, "blender", return_value=None), self.assertRaises(Rec.RecursoError) as e:
            Rec.agregar(self.p, self.r("x.fbx"))
        self.assertIn("GLB", str(e.exception))

    def test_el_3d_solo_viaja_si_se_usa_y_es_seguro(self):
        self.assertNotIn("PMREM", lienzo.lib("function cuadro(){}"))
        c = "function cuadro(x,T,U){U.objeto3d('a',(T,g)=>{g.add(new T.Mesh(new T.BoxGeometry(1,1,1),new T.MeshPhysicalMaterial({color:'#f00'})))},{})}"
        self.assertEqual(lienzo.validar(c), [])
        self.assertIn("PMREM", lienzo.lib(c))
        for malo in ("new T.TextureLoader()", "new T.WebGLRenderer()", "new T.AudioListener()", "new T.VideoTexture()"):
            self.assertTrue(lienzo.validar("function cuadro(x,T,U){" + malo + "}"), malo)


@unittest.skipUnless(os.environ.get("DEVEYES_PRUEBAS_PESADAS") == "1", "define DEVEYES_PRUEBAS_PESADAS=1")
class DibujaTest(Base):
    def test_modelo_y_objeto3d_se_ven(self):
        from PIL import Image
        rec = Rec.preparar({"modelo1": self.r("caja.glb"), "modelo2": self.r("bola.stl"), "foto1": self.r("foto.png")})
        self.assertGreater(len(Rec.hoja(rec)), 5000)
        cod = ("function toma(x,i,U){U.fondo('#ffffff');if(i===0)U.modelo('modelo1',{tam:900,giro:[.3,.6,0]});else if(i===1)U.objeto3d('cubo',(T,g)=>{g.add(new T.Mesh("
               "new T.BoxGeometry(1.4,1.4,1.4),new T.MeshPhysicalMaterial({color:'#00aa22',roughness:.4})))},{tam:900,giro:[.3,.6,0]});else U.foto('foto1',540,900,800);}")
        self.assertEqual(maqueta.validar(cod), [])
        im = np.asarray(Image.open(io.BytesIO(maqueta.imagen(G, cod, recursos=rec))).convert("RGB")).astype(int)
        a, b, c = np.array_split(im, 3, axis=1)
        self.assertGreater(((a[..., 0] - a[..., 1]) > 60).mean(), 0.03)                # rojo
        self.assertGreater(((b[..., 1] - b[..., 0]) > 50).mean(), 0.03)                # verde
        self.assertGreater(((c[..., 2] - c[..., 0]) > 120).mean(), 0.03)               # azul


if __name__ == "__main__":
    unittest.main()
