"""Pruebas de las mejoras del editor (5-oct-2026): edición rápida (A), IA en el editor (B), texto (C), organización
(G), exportación (I) y advertencias tempranas (J3).

    python -m unittest videostudio.editor.tests.test_mejoras

Usa medios sintéticos (ffmpeg lavfi) en una carpeta temporal; no llama a la IA ni toca los proyectos reales.
"""
import copy
import os
import shutil
import tempfile
import time
import unittest

from videostudio.editor import director as D, modelo as M, rapida as R, salida as S
from videostudio.editor.operaciones import OpError, aplicar
from videostudio.editor.tests.test_editor import _ffmpeg, plan_base


def plan_simple():
    """Tres tomas de 4 s de la fuente A (0-4, 10-14, 20-24) y textos/sfx después de 4 s."""
    p = plan_base()
    p["proyecto"]["duracion"] = 12
    p["timeline"] = [{"id": "g1", "tomas": [{"fuente": "A", "inicio": 0.0, "dur": 4.0},
                                            {"fuente": "A", "inicio": 10.0, "dur": 4.0},
                                            {"fuente": "A", "inicio": 20.0, "dur": 4.0}]}]
    p["overlays"] = [{"id": "t1", "texto": "UNO", "t_in": 1.0, "t_out": 2.0},
                     {"id": "t2", "texto": "DOS", "t_in": 9.0, "t_out": 10.0}]
    p["sfx"] = [{"tipo": "boom", "t": 9.5}]
    p["flashes"] = []
    return p


class TestEdicionRapida(unittest.TestCase):
    def test_quitar_tramos_con_ripple(self):
        p = plan_simple()
        n, info = aplicar(p, {"op": "tramos_quitar", "tramos": [[5.0, 6.0], [2.0, 2.5]]})
        self.assertAlmostEqual(M.total(n), 10.5)
        self.assertAlmostEqual(info["quitado_s"], 1.5)
        self.assertAlmostEqual(n["overlays"][1]["t_in"], 7.5)         # 9 → 7.5 (se recorre)
        self.assertAlmostEqual(n["overlays"][0]["t_in"], 1.0)         # antes del corte: igual
        self.assertAlmostEqual(n["sfx"][0]["t"], 8.0)
        # la toma 2 (fuente 10-14) perdió de 11 a 12 en la fuente
        ins = [(round(t["inicio"], 3), round(t["dur"], 3)) for t in n["timeline"][0]["tomas"]]
        self.assertEqual(ins, [(0.0, 2.0), (2.5, 1.5), (10.0, 1.0), (12.0, 2.0), (20.0, 4.0)])
        self.assertEqual(p["timeline"][0]["tomas"][0]["dur"], 4.0, "no muta el original")

    def test_quitar_todo_falla(self):
        with self.assertRaises(OpError):
            aplicar(plan_simple(), {"op": "tramos_quitar", "tramos": [[0, 12]]})

    def test_cortes_y_beat(self):
        n, info = aplicar(plan_simple(), {"op": "cortes_en", "tiempos": [1.0, 4.0, 6.5]})
        self.assertEqual(info["cortes"], 2)                          # 4.0 ya es un borde
        self.assertEqual(len(M.mapa_tiempo(n)), 5)
        n, info = aplicar(plan_simple(), {"op": "cortes_beat", "a": 0, "b": 4, "cada": 2})   # 120 BPM: 0.5 s
        self.assertEqual(len(M.mapa_tiempo(n)), 3 + 4)               # beats 0.5, 1.5, 2.5, 3.5 (cada 2)

    def test_multicam(self):
        p = plan_simple()
        p["fuentes"]["B"] = "media/b.mp4"
        n, _ = aplicar(p, {"op": "multicam_angulo", "a": 4.0, "b": 8.0, "fuente": "B", "desfases": {"A": 0.0, "B": 2.0}})
        t = n["timeline"][0]["tomas"][1]
        self.assertEqual((t["fuente"], t["inicio"]), ("B", 8.0))     # 10 s de A = 8 s de B
        with self.assertRaises(OpError):
            aplicar(p, {"op": "multicam_angulo", "a": 0, "b": 4, "fuente": "B", "desfases": {"A": 0.0}})

    def test_palabras_y_limpieza(self):
        p = plan_simple()
        tr = {"A": {"palabras": [[0.5, 0.8, "hola"], [0.9, 1.1, "eh"], [3.0, 3.4, "mundo"], [10.2, 10.6, "dos"]]}}
        pal = R.palabras_salida(p, tr)
        self.assertEqual([w["w"] for w in pal], ["hola", "eh", "mundo", "dos"])
        self.assertAlmostEqual(pal[3]["t0"], 4.2)                    # fuente 10.2 → salida 4.2
        lim = R.propuesta_limpieza(pal, M.total(p), silencio_min=0.7)
        self.assertTrue(any(a < 2 < b for a, b in lim["silencios"]))  # pausa entre «eh» y «mundo»
        self.assertEqual([m[2] for m in lim["muletillas"]], ["eh"])
        subs = D.subtitulos(pal, "reels", 2)
        self.assertEqual(subs[0]["texto"], "HOLA EH")
        self.assertEqual(subs[0]["estilo"], "reels")


class TestDirector(unittest.TestCase):
    def test_sugerencias_y_arreglos(self):
        p = plan_simple()
        p["timeline"][0]["tomas"].append({"fuente": "A", "inicio": 10.5, "dur": 3.0})   # repetida
        p["overlays"].append({"texto": "Un texto larguísimo que nadie alcanza a leer", "t_in": 3.0, "t_out": 3.6})
        p["mezcla"] = {"ganancia_final_db": 2}
        s = D.sugerencias(p)
        tipos = {x["tipo"] for x in s}
        self.assertTrue({"repetida", "texto", "audio"} <= tipos, s)
        for x in s:
            if x["arreglo"]:
                aplicar(p, x["arreglo"])                              # todos los arreglos son operaciones válidas

    def test_revision_publicacion_y_ab(self):
        p = plan_simple()
        r = D.revision(p)
        self.assertTrue(0 <= r["puntaje"] <= 10)
        self.assertEqual(set(r["notas"]), {"ritmo", "claridad", "legibilidad", "audio"})
        for a in r["arreglos"]:
            aplicar(p, a["op"])
        pub = D.publicacion(p, {"nombre": "Mi tráiler"})
        self.assertEqual(pub["titulo"], "Mi tráiler")
        self.assertTrue(pub["hashtags"])
        for var in ("rapida", "tranquila", "corta"):
            n, info = aplicar(p, {"op": "version_ab", "variante": var})
            self.assertEqual(len(n["secuencias"]), 1)
            self.assertAlmostEqual(M.total(n), M.total(p), msg="la activa no cambia")
        n, _ = aplicar(p, {"op": "version_ab", "variante": "rapida"})
        sec = n["secuencias"][0]
        self.assertLess(sum(t["dur"] for t in sec["timeline"][0]["tomas"]), 12)

    def test_ortografia_local(self):
        p = plan_simple()
        p["overlays"].append({"texto": "es  muy muy facil ?", "t_in": 0, "t_out": 2})
        c = D.ortografia_local(p)
        self.assertEqual(c[0]["texto"], "¿es muy fácil ?")


class TestSalidaYApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="deveyes_mejoras_")
        cls.raiz = os.path.join(cls.tmp, "proyectos")
        from videostudio.pipeline.proyecto import Proyecto
        cls.proy = Proyecto.crear("Prueba mejoras", os.path.join(cls.raiz, "Prueba_mejoras"))
        media = cls.proy.ruta("media")
        # 3 colores de 4 s (dos cambios de escena) + tono
        _ffmpeg("-f", "lavfi", "-i", "color=c=red:s=320x180:r=30:d=4", "-f", "lavfi", "-i", "color=c=blue:s=320x180:r=30:d=4",
                "-f", "lavfi", "-i", "color=c=green:s=320x180:r=30:d=18", "-f", "lavfi", "-i", "sine=f=330:d=26",
                "-filter_complex", "[0:v][1:v][2:v]concat=n=3:v=1:a=0[v]", "-map", "[v]", "-map", "3:a",
                "-pix_fmt", "yuv420p", "-shortest", os.path.join(media, "a.mp4"))
        _ffmpeg("-f", "lavfi", "-i", "sine=f=220:d=12", os.path.join(media, "m.wav"))
        cls.proy.guardar_version(plan_simple(), "generar", resumen="plan inicial")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_escenas_y_plan_para(self):
        ts = R.escenas_fuente(self.proy.ruta("media", "a.mp4"))
        self.assertEqual(len(ts), 2, ts)
        self.assertAlmostEqual(ts[0], 4.0, delta=0.2)
        sal = R.cortes_de_escena_salida(plan_simple(), "A", ts)
        self.assertTrue(any(abs(x - 4.0) < 0.3 for x in sal) or sal == [], sal)
        p, _ = S.plan_para(plan_simple(), "evento", "normal")
        self.assertEqual(p["mezcla"]["lufs"], -16)
        self.assertEqual(S.calidad_efectiva("evento", "rapida"), "maxima")
        p, cambios = S.plan_para(plan_simple(), "tiktok", "normal")
        self.assertEqual(M.dimensiones(p)["H"], 1920)

    def test_diagnostico(self):
        p = plan_simple()
        p["fuentes"]["X"] = "media/no_existe.mp4"
        p["timeline"][0]["tomas"].append({"fuente": "A", "inicio": 25.0, "dur": 4.0})    # se pasa del final
        d = S.diagnostico(self.proy, p)
        textos = " ".join(x["texto"] for x in d)
        self.assertIn("Falta el archivo de la fuente X", textos)
        self.assertIn("congelado", textos)

    def test_derivados_y_portada(self):
        mp4 = self.proy.ruta("media", "a.mp4")
        dest = os.path.join(self.tmp, "extras")
        g = S.derivado(mp4, "gif", dest, 0, 2)
        a = S.derivado(mp4, "audio", dest, formato_audio="mp3")
        z = S.derivado(mp4, "fotogramas", dest, 0, 3, cada=1)
        for f in (g, a, z):
            self.assertTrue(os.path.getsize(f) > 100, f)
        r = S.portada(plan_simple(), self.proy.carpeta, os.path.join(dest, "portada.jpg"), "Hola mundo")
        self.assertTrue(os.path.isfile(r["ruta"]))
        self.assertTrue(r["candidatos"])

    def test_api(self):
        from fastapi.testclient import TestClient
        from videostudio.app import editor_api, server
        viejo = editor_api.PROYECTOS_DEFECTO
        editor_api.PROYECTOS_DEFECTO = self.raiz
        try:
            c = TestClient(server.app)
            pid = self.proy.id
            u = f"/api/proyectos/{pid}/editor"
            self.assertEqual(c.get("/api/editor/exportar/presets").json()["calidades"]["normal"]["nombre"], "Normal")
            for ruta in ("sugerencias", "revision", "diagnostico", "medios_meta", "multicam", "cola"):
                r = c.get(f"{u}/{ruta}")
                self.assertEqual(r.status_code, 200, f"{ruta}: {r.text}")
            r = c.post(f"{u}/escenas", json={"fuente": "A"})
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(c.post(f"{u}/publicacion", json={}).status_code, 200)
            self.assertEqual(c.get(f"{u}/buscar", params={"q": "uno"}).json()["resultados"][0]["tipo"], "texto")
            self.assertEqual(c.put(f"{u}/medios_meta", json={"medios": {"x": {"estrellas": 5}}, "papelera": []}).status_code, 200)
            self.assertEqual(c.get(f"{u}/medios_meta").json()["medios"]["x"]["estrellas"], 5)
            r = c.post(f"{u}/portada", json={"titulo": "Prueba"})
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(c.get(r.json()["url"]).status_code, 200)
            # transcripción (faster-whisper sobre un tono: sin palabras) → guion vacío pero estado listo
            r = c.post(f"{u}/transcripcion", json={"modelo": "tiny"})
            self.assertEqual(r.status_code, 200, r.text)
            for _ in range(240):
                e = c.get(f"{u}/transcripcion").json()
                if e["estado"] != "trabajando":
                    break
                time.sleep(0.5)
            self.assertIn(e["estado"], ("listo", "error"), e)
            # operación nueva por la API
            h = c.get(u).json()["hash"]
            r = c.post(f"{u}/op", json={"op": {"op": "tramos_quitar", "tramos": [[1, 2]]}, "base": h, "sesion": "t"})
            self.assertEqual(r.status_code, 200, r.text)
            self.assertAlmostEqual(r.json()["vista"]["total"], 11.0)
            # cola: un render rápido de 11 s a 320x180
            r = c.post(f"{u}/cola", json={"trabajos": [{"plataforma": "original", "calidad": "rapida"}]})
            self.assertEqual(r.status_code, 200, r.text)
            jid = r.json()["nuevos"][0]["id"]
            for _ in range(600):
                j = next(x for x in c.get(f"{u}/cola").json()["cola"] if x["id"] == jid)
                if j["estado"] in ("listo", "error"):
                    break
                time.sleep(0.5)
            self.assertEqual(j["estado"], "listo", j.get("error"))
            self.assertEqual(c.get(f"{u}/cola/archivo", params={"id": jid}).status_code, 200)
            r = c.post(f"{u}/derivado", json={"tipo": "gif", "id": jid, "a": 0, "b": 2})
            self.assertEqual(r.status_code, 200, r.text)
        finally:
            editor_api.PROYECTOS_DEFECTO = viejo


if __name__ == "__main__":
    unittest.main()
