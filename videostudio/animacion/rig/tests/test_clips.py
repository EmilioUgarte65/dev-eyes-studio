"""Pruebas de la biblioteca de animaciones (de-anim), retarget, mocap, IA, API y calidad del rig por piezas.

    python -m unittest videostudio.animacion.rig.tests.test_clips
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest

import cv2
import numpy as np

from videostudio.animacion.rig import calidad, clips as C, ia_anim, mocap, piezas

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
BIBLIO = os.path.join(RAIZ, "assets", "animaciones")


def _clip(i):
    with open(os.path.join(BIBLIO, i + C.EXT), encoding="utf-8") as f:
        return json.load(f)


class TestFormato(unittest.TestCase):
    def test_biblioteca_valida(self):
        ids = [f[:-len(C.EXT)] for f in os.listdir(BIBLIO) if f.endswith(C.EXT)]
        for req in ("caminar", "correr", "saltar", "saludar", "idle", "respirar", "bailar", "ondear", "celebrar", "senalar",
                    "aplaudir", "agacharse", "golpear_martillo", "lanzar", "caer", "sentarse", "pensar", "asentir", "negar",
                    "victoria", "latir", "rebotar", "caminar_frente", "correr_frente", "saltar_frente"):
            self.assertIn(req, ids)
        for i in ids:
            c, errores, _ = C.validar(_clip(i))
            self.assertEqual(errores, [], i)
            self.assertTrue(os.path.isfile(os.path.join(BIBLIO, i + ".gif")), i)
            for n, k in c["pistas"].items():  # dentro de los límites articulares
                lim = C.limite(n) if n in C.PADRES else None
                if lim:
                    self.assertTrue(all(lim[0] - 1e-6 <= v[1] <= lim[1] + 1e-6 for v in k), (i, n))

    def test_validar_recorta_y_errores(self):
        c, e, av = C.validar({"duracion": 1, "pistas": {"brazo_i": [[0, 0], [0.5, -400], [2, 10]]}})
        self.assertEqual(e, [])
        self.assertEqual(c["pistas"]["brazo_i"][1][1], -200)
        self.assertTrue(any("recortado" in a for a in av) and any("fuera de la duración" in a for a in av))
        self.assertTrue(C.validar({"duracion": 1, "pistas": {}})[1])
        self.assertTrue(C.validar({"duracion": 0, "pistas": {"torso": [[0, 1]]}})[1])

    def test_pistas_y_bucle(self):
        k = [[0, 0], [1, 10, "lineal"], [2, 0]]
        self.assertAlmostEqual(C.valor_pista(k, 0.5, "lineal"), 5)
        self.assertAlmostEqual(C.valor_pista([[0, 0], [1, 10], [2, 0]], 1.5, "mantener"), 10)
        self.assertAlmostEqual(C.valor_pista(k, 1.0), 10)
        c = {"duracion": 2, "bucle": True, "bucle_desde": 0.5}
        self.assertAlmostEqual(C.tiempo_clip(c, 2.25), 0.75)
        self.assertAlmostEqual(C.tiempo_clip({"duracion": 2}, 5), 2)


class TestRetarget(unittest.TestCase):
    def test_nombres(self):
        for n, std in [("LeftForeArm", "antebrazo_i"), ("mixamorig:RightUpLeg", "muslo_d"), ("forearm.L", "antebrazo_i"),
                       ("Hips", "pelvis"), ("Spine", "torso"), ("brazo_izq", "brazo_i"), ("RightLeg", "pierna_d"), ("Head", "cabeza")]:
            self.assertEqual(C.normalizar_nombre(n), std, n)
        m = C.mapa_huesos(["Hips", "Spine", "Spine1", "Neck", "Head", "LeftArm", "LeftForeArm"])
        self.assertEqual(m["torso"], "Spine")
        self.assertEqual(m["cabeza"], "Head")

    def test_rig_en_ingles_y_espejo(self):
        rig = C.rig_canonico()
        ing = json.loads(json.dumps(rig))
        nombres = {"pelvis": "Hips", "torso": "Spine", "cabeza": "Head", "brazo_i": "LeftArm", "antebrazo_i": "LeftForeArm",
                   "mano_i": "LeftHand", "brazo_d": "RightArm", "antebrazo_d": "RightForeArm", "mano_d": "RightHand",
                   "muslo_i": "LeftUpLeg", "pierna_i": "LeftLeg", "pie_i": "LeftFoot", "muslo_d": "RightUpLeg",
                   "pierna_d": "RightLeg", "pie_d": "RightFoot"}
        for b in ing["huesos"]:
            b["nombre"] = nombres[b["nombre"]]
            b["padre"] = nombres.get(b["padre"]) if b["padre"] else None
        c = _clip("saludar")
        a = C.aplicar_a_rig(c, rig, 1.0)["rot"]
        b = C.aplicar_a_rig(c, ing, 1.0)["rot"]
        for std, en in nombres.items():
            self.assertAlmostEqual(a.get(std, 0), b.get(en, 0), places=4)
        izq = dict(rig, frente=-1)
        e = C.aplicar_a_rig(c, izq, 1.0)
        self.assertAlmostEqual(e["rot"]["brazo_i"], -a["brazo_i"], places=4)

    def test_cadena_n_huesos(self):
        c = _clip("ondear")
        for n in (4, 12):
            p = C.aplicar_a_rig(c, C.cadena_canonica(n), 0.3)["rot"]
            self.assertEqual(len(p), n - 1)
            self.assertGreater(max(abs(v) for v in p.values()), 1)

    def test_paridad_js(self):
        if not shutil.which("node"):
            self.skipTest("sin Node")
        tmp = tempfile.mkdtemp()
        try:
            rp, ep = os.path.join(tmp, "r.json"), os.path.join(tmp, "e.json")
            json.dump(C.rig_canonico(), open(rp, "w"))
            json.dump([{"clip": os.path.join(BIBLIO, "celebrar" + C.EXT)}], open(ep, "w"))
            h = os.path.join(os.path.dirname(__file__), "clips_node.mjs")
            out = json.loads(subprocess.run(["node", h, rp, ep, "0.2,0.61"], capture_output=True, text=True, check=True).stdout)
            for o in out:
                py = C.aplicar_a_rig(_clip("celebrar"), C.rig_canonico(), o["t"])
                for k, v in py["rot"].items():
                    self.assertAlmostEqual(o["rot"][k], v, places=2)
                self.assertAlmostEqual(o["dy"], py["dy"], places=2)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestCombinar(unittest.TestCase):
    def test_secuencia_y_capa(self):
        res = lambda i: _clip(i)  # noqa: E731
        c = C.combinar({"secuencia": [{"id": "caminar", "repeticiones": 2}, {"id": "saltar"}], "mezcla": 0.3,
                        "capas": [{"id": "saludar", "mascara": ["brazo_i", "antebrazo_i", "mano_i"], "desde": 0.5}]}, res)
        self.assertAlmostEqual(c["duracion"], 2.2 + 1.6, places=1)
        self.assertEqual(C.validar(c)[1], [])
        # en t=1.5 el brazo del frente saluda (capa) y las piernas caminan
        m = C.muestrear(c, 1.5, False)["rot"]
        s = C.muestrear(_clip("saludar"), 1.0)["rot"]
        self.assertAlmostEqual(m["brazo_i"], s["brazo_i"], delta=3)
        self.assertNotAlmostEqual(m["muslo_i"], 0, delta=1)


class TestMocap(unittest.TestCase):
    def _error(self, cid, espejo):
        c = _clip(cid)
        X, S = mocap.puntos_sinteticos(c, ruido=1.5, caidas=0.05, espejo=espejo)
        clip, info = mocap.a_clip(X, S, 30)
        e = [abs(C.muestrear(c, t, False)["rot"].get(h, 0) - C.muestrear(clip, t, False)["rot"].get(h, 0))
             for t in np.linspace(0, c["duracion"], 20) for h in ("torso", "brazo_i", "antebrazo_i", "muslo_d", "pierna_d")]
        return float(np.mean(e)), info

    def test_poses_sinteticas(self):
        for cid in ("caminar", "golpear_martillo", "victoria"):
            for esp in (False, True):
                err, info = self._error(cid, esp)
                self.assertLess(err, 4.0, (cid, esp, err))
        self.assertIn("reflejado", self._error("caminar", True)[1]["mira_a"])

    def test_confianza_baja(self):
        c = _clip("caminar")
        X, S = mocap.puntos_sinteticos(c)
        S[:, 5:] = 0.05
        with self.assertRaises(ValueError):
            mocap.a_clip(X, S, 30)


class TestIA(unittest.TestCase):
    def test_respuesta_validada(self):
        r = {"nombre": "Prueba", "duracion": 2, "bucle": False, "poses": [
            {"t": 0, "h": {}}, {"t": 1, "h": {"brazo": -170, "antebrazo_i": 50, "LeftUpLeg": -30}, "dy": -0.1, "ease": "salida"},
            {"t": 2, "h": {"torso": 999}}], "eventos": [{"t": 1, "nombre": "arriba"}]}
        c, av = ia_anim.desde_respuesta(r)
        self.assertEqual(c["pistas"]["brazo_d"][1][1], -170)
        self.assertEqual(c["pistas"]["antebrazo_i"][1][1], 10)   # recortado al límite del codo
        self.assertEqual(c["pistas"]["torso"][-1][1], 75)
        self.assertEqual(c["pistas"]["muslo_i"][1][1], -30)      # alias en inglés
        self.assertTrue(any("recortado" in a for a in av))
        self.assertEqual(c["origen"], "ia")

    def test_generar_con_cli_falso(self):
        visto = {}

        def falso(prompt, adj, schema, modelo, **kw):
            visto["p"] = prompt
            return {"json": {"nombre": "Salto", "duracion": 1, "poses": [{"t": 0, "h": {}}, {"t": 0.5, "h": {"brazo": -160}, "dy": -0.2},
                                                                          {"t": 1, "h": {}}]},
                    "uso": {"entrada": 900, "salida": 120}, "costo_usd": 0.004, "modelo": "falso", "duracion_s": 1.0}
        r = ia_anim.generar("salta con los brazos arriba", 1, _ejecutar=falso)
        self.assertIn("brazo", visto["p"])
        self.assertLess(len(visto["p"]), 1600)  # prompt corto
        self.assertEqual(r["uso"]["salida"], 120)
        self.assertLess(min(k[1] for k in r["clip"]["raiz"]["dy"]), -0.1)


class TestAPI(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        shutil.copy(os.path.join(BIBLIO, "caminar" + C.EXT), self.tmp)
        shutil.copy(os.path.join(BIBLIO, "ondear" + C.EXT), self.tmp)
        os.environ["DEVEYES_ANIMACIONES"] = self.tmp
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from videostudio.animacion.rig.api import router
        app = FastAPI()
        app.include_router(router)
        self.c = TestClient(app)

    def tearDown(self):
        os.environ.pop("DEVEYES_ANIMACIONES", None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_crud(self):
        c = self.c
        todas = c.get("/api/rig/animaciones").json()
        self.assertEqual({a["id"] for a in todas}, {"caminar", "ondear"})
        self.assertEqual({a["id"] for a in c.get("/api/rig/animaciones?tipo_rig=cadena").json()}, {"ondear"})
        a = todas[0]
        for k in ("id", "nombre", "etiquetas", "duracion", "bucle", "preview_url", "tipo_rig"):
            self.assertIn(k, a)
        clip = c.get("/api/rig/animaciones/caminar").json()
        clip["nombre"] = "Mi caminar"
        r = c.post("/api/rig/animaciones", json={"clip": clip}).json()
        nid = r["animacion"]["id"]
        self.assertTrue(os.path.isfile(os.path.join(self.tmp, nid + ".gif")))
        self.assertEqual(c.get(r["animacion"]["preview_url"]).status_code, 200)
        d = c.post(f"/api/rig/animaciones/{nid}/duplicar", json={"nombre": "Copia"}).json()
        self.assertEqual(c.post(f"/api/rig/animaciones/{d['id']}/renombrar", json={"nuevo_id": "otra", "nombre": "Otra"}).json()["id"], "otra")
        self.assertEqual(c.delete("/api/rig/animaciones/otra").status_code, 200)
        self.assertEqual(c.get("/api/rig/animaciones/otra").status_code, 404)
        bad = dict(clip, duracion=0)
        self.assertEqual(c.put("/api/rig/animaciones/mala", json=bad).status_code, 422)
        comb = c.post("/api/rig/animaciones/combinar", json={"spec": {"secuencia": [{"id": "caminar"}, {"id": "caminar"}]}}).json()
        self.assertAlmostEqual(comb["clip"]["duracion"], 2.2, places=1)
        self.assertEqual(c.post("/api/rig/animaciones/ia", json={"texto": ""}).status_code, 422)


def figura(alto=400):
    """Humanoide sintético (cápsulas del esqueleto canónico) y sus huesos, con un color por región."""
    rig = C.rig_canonico()
    k = alto / 1000
    H = [dict(b, inicio=[b["inicio"][0] * k + 40, b["inicio"][1] * k + 10], fin=[b["fin"][0] * k + 40, b["fin"][1] * k + 10])
         for b in rig["huesos"]]
    im = np.zeros((alto + 30, int(400 * k) + 80, 4), np.uint8)
    grosor = {"torso": 60, "pelvis": 50, "cabeza": 34}
    colores = {"torso": (40, 60, 160), "pelvis": (40, 60, 160), "cabeza": (230, 180, 140)}
    # brazo del frente (_i) desplazado para que quede SOBRE el torso, como en un dibujo 3/4
    for b in sorted(H, key=lambda b: 1 if b["nombre"].endswith("_i") and b["nombre"].startswith(("brazo", "antebrazo", "mano")) else 0):
        g = grosor.get(b["nombre"], 18) * k
        col = colores.get(b["nombre"], (200, 120, 60) if b["nombre"].endswith("_i") else (120, 200, 90))
        a = tuple(int(v) for v in b["inicio"])
        c = tuple(int(v) for v in b["fin"])
        cv2.line(im, a, c, (*col, 255), int(g))
        cv2.line(im, a, c, (20, 20, 20, 255), 1)
    return im, H


class TestPiezas(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tex, cls.H = figura()
        cls.P = piezas.construir(cls.tex, cls.H, "humanoide", 1.0, "tres_cuartos")

    def test_cobertura_total_y_sin_triangulos_fuera(self):
        P, alfa = self.P, self.tex[..., 3] > 0
        self.assertEqual(P["meta"]["cobertura_min"], 1.0)
        cub = piezas._cobertura(P["vertices"], P["triangulos"], alfa.shape)
        self.assertTrue(cub[alfa].all())  # el 100 % de los píxeles visibles cae en algún triángulo
        ext = cv2.dilate(alfa.astype(np.uint8), np.ones((25, 25), np.uint8)) > 0
        cen = P["vertices"][P["triangulos"]].mean(1).round().astype(int)
        cen = np.clip(cen, 0, [alfa.shape[1] - 1, alfa.shape[0] - 1])
        self.assertTrue(ext[cen[:, 1], cen[:, 0]].all())  # ningún triángulo lejos de la figura

    def test_torso_no_se_mueve_con_el_brazo(self):
        P = self.P
        nombres = [b["nombre"] for b in self.H]
        nuc = {i for i, n in enumerate(nombres) if n in ("pelvis", "torso", "cabeza")}
        W = self.tex.shape[1]
        en_nucleo = (P["uv"][:, 0] < W) & (P["uv"][:, 1] < self.tex.shape[0])  # capa 0 del atlas = núcleo
        extr = [(~np.isin(P["indices"][v], list(nuc)) & (P["valores"][v] > 0)).any() for v in np.nonzero(en_nucleo)[0]]
        self.assertFalse(any(extr))
        rig = {"formato": "de-rig2d", "tipo": "humanoide", "ancho": W, "alto": self.tex.shape[0], "ancla": [W / 2, self.tex.shape[0]],
               "frente": 1, "huesos": self.H, "malla": {"vertices": P["vertices"].ravel().tolist(), "triangulos": P["triangulos"].ravel().tolist()},
               "pesos": {"k": 4, "indices": P["indices"].ravel().tolist(), "valores": P["valores"].ravel().tolist(), "metodo": "piezas"}}
        self.assertLess(calidad.nucleo_arrastrado(rig), 0.05)
        r = calidad.probar_clip(rig, _clip("saludar"))
        self.assertTrue(r["ok"], r)

    def test_relleno_detras_y_capas(self):
        self.assertGreater(self.P["meta"]["relleno_px"], 0)
        z = dict(zip([b["nombre"] for b in self.H], self.P["z"]))
        self.assertEqual({z["brazo_i"], z["brazo_d"]}, {-1, 1})

    def test_pixel_art_y_estilo(self):
        small = np.zeros((40, 24, 4), np.uint8)
        small[4:36, 6:18] = [200, 60, 40, 255]
        small[10:30, 9:14, :3] = [250, 220, 90]
        self.assertGreaterEqual(piezas.es_pixel_art(np.kron(small, np.ones((6, 6, 1), np.uint8))), 2)
        self.assertEqual(piezas.es_pixel_art(self.tex), 0)
        rng = np.random.default_rng(0)
        foto = np.dstack([rng.integers(0, 255, (120, 80, 3), np.uint8), np.full((120, 80), 255, np.uint8)])
        self.assertEqual(piezas.estilo_imagen(foto), "foto")


class TestCalidadObrero(unittest.TestCase):
    def test_obrero_por_piezas(self):
        d = os.path.join(RAIZ, "assets", "rigs", "obrero")
        if not os.path.isfile(os.path.join(d, "original.png")):
            self.skipTest("obrero sin piezas")
        rig = json.load(open(os.path.join(d, "rig.json"), encoding="utf-8"))
        q = calidad.evaluar(rig, d, [_clip("saludar"), _clip("caminar")])
        self.assertLess(q["nucleo_arrastrado"], 0.05)
        self.assertEqual(q["cobertura"], 1.0)
        self.assertTrue(q["animaciones"]["saludar"]["ok"])


if __name__ == "__main__":
    unittest.main()


def rig_con_brazos(grados_desde_abajo: float, vista: str = "frente") -> dict:
    """Esqueleto canónico con los brazos abiertos N grados (0 = abajo, 45 = pose en A, 90 = pose en T)."""
    import math
    r = C.rig_canonico()
    r["vista"] = vista
    por = {b["nombre"]: b for b in r["huesos"]}
    for lado, sx in (("_i", 1), ("_d", -1)):
        a = math.radians(90 - sx * grados_desde_abajo)  # ángulo en el mundo (y hacia abajo)
        x0, y0 = por["brazo" + lado]["inicio"]
        x0 += sx * 40
        L = (170, 150, 70)
        pts = [(x0, y0)]
        for l in L:
            pts.append((pts[-1][0] + l * math.cos(a), pts[-1][1] + l * math.sin(a)))
        for k, n in enumerate(("brazo", "antebrazo", "mano")):
            por[n + lado]["inicio"], por[n + lado]["fin"] = list(pts[k]), list(pts[k + 1])
    return r


class TestReposoCanonico(unittest.TestCase):
    """Pose en T o en A: las animaciones se aplican contra la pose canónica (brazos abajo), con espejo por lado."""

    def _angulos(self, rig, cid, t):
        p = C.aplicar_a_rig(_clip(cid), rig, t)
        J = C.articulaciones(rig, p["rot"])
        out = {}
        for s in ("brazo_i", "brazo_d"):
            a, b = J[s]
            out[s] = abs(((np.degrees(np.arctan2(b[1] - a[1], b[0] - a[0])) - 90) + 180) % 360 - 180)
        return out, J

    def test_tipo_reposo(self):
        self.assertEqual(C.tipo_reposo(rig_con_brazos(0)), "abajo")
        self.assertEqual(C.tipo_reposo(rig_con_brazos(42)), "A")
        self.assertEqual(C.tipo_reposo(rig_con_brazos(88)), "T")
        r = rig_con_brazos(88)
        r["reposo"] = {"modo": "abajo"}
        self.assertEqual(C.tipo_reposo(r), "abajo")

    def test_mismo_angulo_en_abajo_A_y_T(self):
        rigs = [rig_con_brazos(0), rig_con_brazos(42), rig_con_brazos(88)]
        for cid, t in (("saludar", 1.0), ("celebrar", 0.25), ("senalar", 1.0), ("victoria", 1.6)):
            angs = [self._angulos(r, cid, t)[0] for r in rigs]
            for s in ("brazo_i", "brazo_d"):
                vals = [a[s] for a in angs]
                self.assertLess(max(vals) - min(vals), 10, (cid, s, vals))

    def test_reposo_T_queda_con_brazos_abajo_y_simetrico(self):
        a, J = self._angulos(rig_con_brazos(88), "respirar", 0.0)
        self.assertLess(max(a.values()), 10)
        cx = J["torso"][0][0]
        self.assertGreater(J["mano_i"][1][0], cx)   # cada mano en su lado: ninguna cruza el cuerpo
        self.assertLess(J["mano_d"][1][0], cx)

    def test_ninguna_mano_cruza_la_cara(self):
        ids = [f[:-len(C.EXT)] for f in os.listdir(BIBLIO) if f.endswith(C.EXT)]
        for rig in (rig_con_brazos(88), rig_con_brazos(42), rig_con_brazos(0)):
            for cid in ids:
                c = _clip(cid)
                if c.get("tipo_rig") != "humanoide" or cid in ("pensar", "taparse_cara", "rascarse_cabeza"):  # la mano va a la cara a propósito
                    continue
                for t in np.linspace(0, c["duracion"], 12):
                    p = C.aplicar_a_rig(c, rig, t)
                    J = C.articulaciones(rig, p["rot"], p["dx"], p["dy"], p["giro"])
                    a, b = J["cabeza"]
                    cen, rad = (a + b) / 2, np.linalg.norm(b - a) * 0.42
                    for s in ("mano_i", "mano_d"):
                        self.assertGreater(np.linalg.norm(J[s][1] - cen), rad, (cid, s, round(t, 2), C.tipo_reposo(rig)))

    def test_paridad_js_en_T(self):
        if not shutil.which("node"):
            self.skipTest("sin Node")
        tmp = tempfile.mkdtemp()
        try:
            rig = rig_con_brazos(88)
            rp, ep = os.path.join(tmp, "r.json"), os.path.join(tmp, "e.json")
            json.dump(rig, open(rp, "w"))
            json.dump([{"clip": os.path.join(BIBLIO, "saludar" + C.EXT)}], open(ep, "w"))
            h = os.path.join(os.path.dirname(__file__), "clips_node.mjs")
            out = json.loads(subprocess.run(["node", h, rp, ep, "0.4,1.0"], capture_output=True, text=True, check=True).stdout)
            for o in out:
                py = C.aplicar_a_rig(_clip("saludar"), rig, o["t"])["rot"]
                for k, v in py.items():
                    self.assertAlmostEqual(o["rot"][k], v, places=2, msg=k)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
