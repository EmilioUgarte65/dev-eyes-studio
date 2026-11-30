"""Pruebas del rigging 2D (máscara, esqueleto, malla, pesos, cortes, rig.json y API).

    python -m unittest videostudio.animacion.rig.tests.test_rig

Usan imágenes sintéticas en una carpeta temporal; no tocan assets/rigs. La prueba con IA (RTMPose) corre solo si
rtmlib está instalado y DEVEYES_TEST_SPRITE apunta a un PNG de un personaje (p. ej. el cuadro 0 de idle.png).
"""
import io
import json
import os
import shutil
import tempfile
import unittest

import numpy as np
from PIL import Image, ImageDraw

from videostudio.animacion.rig import construir, cortes, esqueleto, malla, mascara, pesos


def img_banda(w=600, h=200, fondo=None):
    """Banda curva (tipo cola/bandera) sobre transparente o sobre un color liso."""
    im = Image.new("RGBA", (w, h), fondo or (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    pts = [(40 + i * 5, 100 + 40 * np.sin(i / 18)) for i in range(105)]
    d.line(pts, fill=(200, 40, 40, 255), width=46, joint="curve")
    return im


def img_hoja():
    im = Image.new("RGBA", (900, 300), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for k in range(3):
        d.ellipse([60 + k * 300, 40, 200 + k * 300, 260], fill=(20, 90, 200, 255))
    return im


class TestMascara(unittest.TestCase):
    def test_alfa_y_recorte(self):
        prep = mascara.preparar(np.array(img_banda()), max_lado=300)
        self.assertEqual(prep["fondo"], "alfa")
        self.assertLessEqual(max(prep["textura"].shape[:2]), 300)
        self.assertGreater(prep["mascara"].sum(), 1000)

    def test_fondo_liso_por_inundacion(self):
        rgba = np.array(img_banda(fondo=(255, 255, 255, 255)))
        out, metodo = mascara.quitar_fondo(rgba, "inundacion")
        self.assertEqual(metodo, "inundacion")
        self.assertEqual(out[0, 0, 3], 0)                 # esquina = fondo
        self.assertEqual(out[100, 300, 3], 255)           # banda = figura

    def test_hoja_de_sprites(self):
        a = np.array(img_hoja())[..., 3]
        self.assertEqual(len(mascara.celdas(a)), 3)
        p = mascara.preparar(np.array(img_hoja()), cuadro=1)
        self.assertEqual((p["cuadro"], p["cuadros"]), (1, 3))


class TestEsqueleto(unittest.TestCase):
    def test_zhang_suen_adelgaza(self):
        m = np.zeros((60, 200), np.uint8)
        m[20:40, 10:190] = 1
        esq = esqueleto.zhang_suen(m)
        self.assertLess(esq.sum(), 260)
        self.assertLessEqual(esq.sum(axis=0)[50:150].max(), 2)

    def test_cadena_eje_medial(self):
        m = mascara.preparar(np.array(img_banda()))["mascara"]
        H, meta = esqueleto.cadena(m, n_huesos=5)
        self.assertEqual(len(H), 5)
        self.assertEqual(meta["raiz"], "izquierda")
        self.assertIsNone(H[0]["padre"])
        self.assertEqual(H[1]["padre"], H[0]["nombre"])
        self.assertLess(H[0]["inicio"][0], H[-1]["fin"][0])  # raíz a la izquierda
        for b in H:  # los huesos van por dentro de la figura
            x, y = map(int, np.round(np.array(b["inicio"]) * 0.5 + np.array(b["fin"]) * 0.5))
            self.assertTrue(m[min(y, m.shape[0] - 1), min(x, m.shape[1] - 1)])

    def test_cadena_centro(self):
        m = np.zeros((80, 400), np.uint8)
        m[20:60, 20:380] = 1
        H, meta = esqueleto.cadena(m, n_huesos=4, raiz="centro")
        self.assertEqual(H[0]["nombre"], "centro")
        self.assertEqual(sum(1 for b in H if b["padre"] == "centro"), 2)

    def test_humanoide_desde_puntos(self):
        # COCO-17 de una figura de palitos de frente a la derecha
        k = np.array([[105, 30], [108, 26], [102, 26], [110, 28], [98, 28], [115, 60], [85, 60], [120, 95], [80, 95],
                      [122, 125], [78, 125], [110, 130], [90, 130], [112, 180], [88, 180], [112, 230], [88, 230]], float)
        m = np.zeros((260, 200), np.uint8)
        m[10:250, 60:140] = 1
        H, meta = esqueleto.humanoide(k, m)
        nombres = [b["nombre"] for b in H]
        for n in ("pelvis", "torso", "cabeza", "brazo_i", "antebrazo_d", "muslo_i", "pie_d"):
            self.assertIn(n, nombres)
        self.assertEqual(meta["frente"], 1.0)
        vistos = set()
        for b in H:  # padres antes que hijos
            self.assertTrue(b["padre"] is None or b["padre"] in vistos)
            vistos.add(b["nombre"])


class TestMallaPesos(unittest.TestCase):
    def setUp(self):
        self.m = mascara.preparar(np.array(img_banda()))["mascara"]
        self.H, _ = esqueleto.cadena(self.m, n_huesos=4)
        self.M = malla.triangular(self.m, self.H)

    def test_malla_dentro(self):
        V, T = self.M["vertices"], self.M["triangulos"]
        self.assertGreater(len(V), 100)
        self.assertEqual(T.max(), len(V) - 1)
        c = V[T].mean(1).round().astype(int)
        c[:, 0] = c[:, 0].clip(0, self.m.shape[1] - 1)
        c[:, 1] = c[:, 1].clip(0, self.m.shape[0] - 1)
        import cv2
        ext = cv2.dilate(self.m.astype(np.uint8), np.ones((9, 9), np.uint8))
        self.assertGreater(ext[c[:, 1], c[:, 0]].mean(), 0.98)

    def test_pesos_calor_normalizados_y_locales(self):
        idx, val = pesos.calcular(self.M["vertices"], self.M["triangulos"], self.H, self.M["paso"])
        np.testing.assert_allclose(val.sum(1), 1, atol=1e-3)
        # el vértice más cercano al centro del primer hueso lo sigue sobre todo ese hueso
        a, b = np.array(self.H[0]["inicio"]), np.array(self.H[0]["fin"])
        v = np.linalg.norm(self.M["vertices"] - (a + b) / 2, axis=1).argmin()
        self.assertEqual(idx[v, 0], 0)
        self.assertGreater(val[v, 0], 0.6)

    def test_distancia(self):
        idx, val = pesos.calcular(self.M["vertices"], self.M["triangulos"], self.H, self.M["paso"], metodo="distancia")
        np.testing.assert_allclose(val.sum(1), 1, atol=1e-3)

    def test_radios(self):
        r = pesos.radios(self.m, self.H)
        self.assertEqual(len(r), 4)
        self.assertTrue((r > 5).all())


class TestCortes(unittest.TestCase):
    def test_separa_miembros_incompatibles(self):
        # dos triángulos que comparten arista: uno del torso y otro del antebrazo (no son padre-hijo directo)
        H = [{"nombre": "torso", "padre": None}, {"nombre": "brazo_d", "padre": "torso"},
             {"nombre": "antebrazo_d", "padre": "brazo_d"}]
        V = np.array([[0, 0], [1, 0], [0, 1], [1, 1]], float)
        T = np.array([[0, 1, 2], [1, 3, 2]])
        I = np.array([[0, 0, 0, 0], [0, 2, 0, 0], [0, 2, 0, 0], [2, 0, 0, 0]])
        W = np.array([[1, 0, 0, 0], [0.5, 0.5, 0, 0], [0.5, 0.5, 0, 0], [1, 0, 0, 0]], float)
        V2, T2, I2, W2, n = cortes.cortar(V, T, I, W, H)
        self.assertEqual(n, 2)                        # los 2 vértices de la arista compartida se duplican
        self.assertEqual(len(V2), 6)
        self.assertEqual(len(set(T2[0]) & set(T2[1])), 0)
        np.testing.assert_allclose(W2.sum(1), 1, atol=1e-6)

    def test_padre_hijo_no_se_corta(self):
        H = [{"nombre": "brazo_d", "padre": None}, {"nombre": "antebrazo_d", "padre": "brazo_d"}]
        V = np.array([[0, 0], [1, 0], [0, 1], [1, 1]], float)
        T = np.array([[0, 1, 2], [1, 3, 2]])
        I = np.array([[0, 0, 0, 0], [0, 1, 0, 0], [0, 1, 0, 0], [1, 0, 0, 0]])
        W = np.array([[1, 0, 0, 0], [0.5, 0.5, 0, 0], [0.5, 0.5, 0, 0], [1, 0, 0, 0]], float)
        self.assertEqual(cortes.cortar(V, T, I, W, H)[4], 0)


class TestRigCompleto(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="deveyes_rig_test_")
        self.png = os.path.join(self.tmp, "banda.png")
        img_banda().save(self.png)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_crear_objeto_y_validar(self):
        r = construir.crear_rig(self.png, carpeta_base=self.tmp, tipo="objeto", n_huesos=6, usar_ia=False)
        self.assertEqual((r["tipo"], r["huesos"]), ("objeto", 6))
        carpeta = os.path.join(self.tmp, r["id"])
        for f in ("rig.json", "textura.png", "vista.png"):
            self.assertTrue(os.path.isfile(os.path.join(carpeta, f)), f)
        with open(os.path.join(carpeta, "rig.json"), encoding="utf-8") as f:
            rig = json.load(f)
        self.assertEqual(construir.validar(rig), [])
        self.assertEqual(rig["formato"], "de-rig2d")
        # un segundo rig con el mismo nombre no pisa el primero
        r2 = construir.crear_rig(self.png, carpeta_base=self.tmp, tipo="objeto", usar_ia=False)
        self.assertNotEqual(r["id"], r2["id"])

    def test_validar_detecta_errores(self):
        rig, _ = construir.armar(np.array(img_banda()), tipo="objeto", usar_ia=False)
        rig["huesos"][1]["padre"] = "no_existe"
        rig["pesos"]["indices"] = rig["pesos"]["indices"][:-4]
        e = construir.validar(rig)
        self.assertTrue(any("padre" in x for x in e))
        self.assertTrue(any("pesos" in x for x in e))

    def test_recalcular_y_remallar(self):
        r = construir.crear_rig(self.png, carpeta_base=self.tmp, tipo="objeto", n_huesos=3, usar_ia=False)
        carpeta = os.path.join(self.tmp, r["id"])
        with open(os.path.join(carpeta, "rig.json"), encoding="utf-8") as f:
            rig = json.load(f)
        rig["huesos"].append({"nombre": "extra", "padre": rig["huesos"][-1]["nombre"],
                              "inicio": rig["huesos"][-1]["fin"], "fin": [rig["ancho"] - 2, rig["alto"] / 2]})
        rig2 = construir.remallar(json.loads(json.dumps(rig)), carpeta)
        self.assertEqual(construir.validar(rig2), [])
        self.assertIn(3, rig2["pesos"]["indices"])


class TestAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from fastapi import FastAPI
            from fastapi.testclient import TestClient
        except Exception as e:  # pragma: no cover
            raise unittest.SkipTest(f"sin fastapi/httpx: {e}")
        cls.tmp = tempfile.mkdtemp(prefix="deveyes_rig_api_")
        os.environ["DEVEYES_RIGS"] = cls.tmp
        from videostudio.animacion.rig.api import router
        app = FastAPI()
        app.include_router(router)
        cls.c = TestClient(app)

    @classmethod
    def tearDownClass(cls):
        os.environ.pop("DEVEYES_RIGS", None)
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_flujo(self):
        buf = io.BytesIO()
        img_banda().save(buf, "PNG")
        r = self.c.post("/api/rig/crear", files={"archivo": ("cola.png", buf.getvalue(), "image/png")},
                        data={"tipo": "objeto", "n_huesos": "4", "usar_ia": "false"})
        self.assertEqual(r.status_code, 200, r.text)
        rid = r.json()["id"]
        self.assertEqual(rid, "cola")
        self.assertEqual([x["id"] for x in self.c.get("/api/rig").json()["rigs"]], ["cola"])
        rig = self.c.get(f"/api/rig/{rid}").json()
        self.assertEqual(len(rig["huesos"]), 4)
        self.assertEqual(self.c.get(f"/api/rig/{rid}/archivo/textura.png").headers["content-type"], "image/png")
        self.assertEqual(self.c.get(f"/api/rig/{rid}/archivo/secreto.txt").status_code, 404)
        rig["huesos"][0]["fin"][1] += 5
        r2 = self.c.post(f"/api/rig/{rid}/pesos", json={"rig": rig}).json()
        self.assertEqual(len(r2["pesos"]["indices"]), len(r2["malla"]["vertices"]) * 2)
        self.assertEqual(self.c.put(f"/api/rig/{rid}", json=r2).status_code, 200)
        malo = dict(r2, formato="otro")
        self.assertEqual(self.c.put(f"/api/rig/{rid}", json=malo).status_code, 422)
        self.assertEqual(self.c.get("/api/rig/..%2Fx").status_code, 404)
        self.assertEqual(self.c.get("/api/rig/NO_valido").status_code, 400)


@unittest.skipUnless(os.environ.get("DEVEYES_TEST_SPRITE"), "define DEVEYES_TEST_SPRITE=<png de un personaje> para probar con IA")
class TestHumanoideIA(unittest.TestCase):
    def test_sprite(self):
        from videostudio.animacion.rig import pose
        if not pose.disponible():
            self.skipTest("sin rtmlib")
        rig, _ = construir.armar(np.array(Image.open(os.environ["DEVEYES_TEST_SPRITE"]).convert("RGBA")), cuadro=0)
        self.assertEqual(rig["tipo"], "humanoide")
        self.assertEqual(len(rig["huesos"]), 15)
        self.assertEqual(construir.validar(rig), [])


if __name__ == "__main__":
    unittest.main()
