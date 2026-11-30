# -*- coding: utf-8 -*-
"""Recursos del proyecto para la IA (personajes con huesos, 3D, escenas…), su registro desde Animar, su llegada a la
sesión de Claude (semilla y reinyección), el guion con "rig": "pj:M" + acciones de alto nivel en el compositor y la
redacción de los eventos de edición. Sin tokens (CLI simulado)."""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from unittest import mock


def _rig(base, rid, nombre, archivo, creado="2026-09-30T10:00:00", tipo="humanoide"):
    d = os.path.join(base, rid)
    os.makedirs(d, exist_ok=True)
    r = {"formato": "de-rig2d", "version": 1, "id": rid, "nombre": nombre, "tipo": tipo, "ancho": 100, "alto": 200,
         "ancla": [50, 200], "frente": 1.0, "huesos": [{"id": "cadera"}, {"id": "torso"}], "creado": creado,
         "fuente": {"archivo": archivo, "cuadro": 0}}
    with open(os.path.join(d, "rig.json"), "w", encoding="utf-8") as fh:
        json.dump(r, fh)
    return os.path.join(d, "rig.json").replace("\\", "/")


class BaseRecursos(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="deveyes_rec_")
        self.rigs = os.path.join(self.tmp, "rigs")
        self.env = mock.patch.dict(os.environ, {"DEVEYES_RIGS": self.rigs, "DEVEYES_LOG_DIR": os.path.join(self.tmp, "logs"),
                                                "DEVEYES_MODELO": "sonnet"})
        self.env.start()
        self.rM = _rig(self.rigs, "throw", "throw", "C:/x/M_sprites_transparentes/throw.png", "2026-09-30T15:00:00")
        self.rN = _rig(self.rigs, "death", "death", "C:/x/N_sprites_transparentes/death.png", "2026-09-30T15:01:00")
        self.rM2 = _rig(self.rigs, "m-d40699", "M-d40699", "C:/y/sprites/M/idle.png", "2026-09-30T10:50:00")
        _rig(self.rigs, "obrero", "obrero", "C:/z/obrero.png", "2026-09-30T09:00:00")
        from videostudio.pipeline.proyecto import Proyecto
        self.p = Proyecto.crear("Recursos", carpeta=os.path.join(self.tmp, "p"))

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def plan_con_personajes(self, *rutas):
        acts = [{"id": f"p{i}", "nombre": os.path.basename(os.path.dirname(r)), "tipo": "rig2d", "params": {"rig": r}}
                for i, r in enumerate(rutas)]
        plan = {"overlays": [{"escena": {"formato": "deveyes/escena@1", "nombre": "Personajes", "actores": acts},
                              "t_in": 0, "t_out": 4, "pista": 2}]}
        os.makedirs(self.p.ruta("plan.history"), exist_ok=True)
        with open(self.p.ruta("plan.history", "v002_edicion.json"), "w", encoding="utf-8") as fh:
            json.dump(plan, fh)


class TestRecursos(BaseRecursos):
    def test_nombre_de_hoja_de_sprites_y_hash(self):
        from videostudio.pipeline.proyecto import nombre_personaje
        self.assertEqual(nombre_personaje({"nombre": "throw", "fuente": {"archivo": "C:\\d\\M_sprites_transparentes\\throw.png"}}), "M")
        self.assertEqual(nombre_personaje({"nombre": "M-d40699"}), "M")
        self.assertEqual(nombre_personaje({"nombre": "Zorro"}), "Zorro")

    def test_personajes_del_historial_primero_con_alias_estables(self):
        from videostudio.pipeline.proyecto import personajes_proyecto, recursos_para_ia, recursos_txt
        self.plan_con_personajes(self.rM, self.rN)   # insertados en Animar; luego el plan se regeneró sin ellos
        pjs = personajes_proyecto(self.p)
        del_proyecto = {p["alias"]: p for p in pjs if p["en_proyecto"]}
        self.assertEqual(set(del_proyecto), {"pj:M", "pj:N"})
        self.assertEqual(del_proyecto["pj:M"]["rig"], "throw")
        self.assertIn("pj:M-2", [p["alias"] for p in pjs])          # el otro rig «M» de la biblioteca
        txt = recursos_txt(recursos_para_ia(self.p))
        self.assertIn("pj:M «M»", txt)
        self.assertIn("NUNCA pidas", txt)
        self.assertIn("3d:fox", txt)

    def test_registrar_y_resolver(self):
        from videostudio.pipeline.proyecto import personajes_proyecto, registrar_personaje, resolver_rig
        x = registrar_personaje(self.p, "obrero", "Pepe")
        self.assertTrue(x["nuevo"])
        self.assertEqual(x["alias"], "pj:Pepe")
        self.assertFalse(registrar_personaje(self.p, "obrero", "Pepe")["nuevo"])
        self.assertTrue(personajes_proyecto(self.p)[0]["en_proyecto"])
        self.assertTrue(resolver_rig("pj:Pepe", self.p.ruta("escenas"))["ruta"].endswith("obrero/rig.json"))
        self.assertTrue(resolver_rig("Pepe", self.p.carpeta, solo_proyecto=True))
        self.assertIsNone(resolver_rig("M", self.p.carpeta, solo_proyecto=True))   # M solo está en la biblioteca
        self.assertTrue(resolver_rig("m-d40699")["ruta"].endswith("m-d40699/rig.json"))
        with self.assertRaises(KeyError):
            registrar_personaje(self.p, "no-existe")


class TestCompositorConRecursos(BaseRecursos):
    def test_guion_con_alias_y_acciones(self):
        from videostudio.animacion.compositor import componer
        from videostudio.pipeline.proyecto import medios_para_ia
        self.plan_con_personajes(self.rM, self.rN)
        g = {"fondo": "transparente", "musica": "ninguna",
             "personajes": [{"id": "M", "rig": "pj:M", "lado": "izq"}, {"id": "N", "lado": "der"}],   # N: por nombre
             "dialogos": [["M", "Hola"], ["N", "¡Hola!"]],
             "acciones": [{"t": 1, "quien": "M", "hacia": "N", "dur": 2}, {"t": 3, "quien": "M", "hace": "saludar"},
                          {"t": 3, "quien": "N", "hace": "celebrar", "escala": 1.3},
                          {"t": 0, "quien": "pj:obrero", "entra": "cae_rebota", "pos": [0.5, 0.9]},
                          {"t": "beat:4", "quien": "N", "voltea": True}]}
        r = componer({**g, "_ritmo": {"bpm": 120, "primer_beat": 0.5, "t_in": 0}}, ancho=1920, alto=1080, dur=8,
                     medios=medios_para_ia(self.p), carpeta=self.p.ruta("escenas"))
        acts = {a["id"]: a for a in r["escena"]["actores"]}
        self.assertTrue(acts["M"]["params"]["rig"].endswith("throw/rig.json"))
        self.assertTrue(acts["N"]["params"]["rig"].endswith("death/rig.json"))
        self.assertEqual(acts["obrero"]["tipo"], "rig2d")
        kx = [k for k in acts["M"]["keyframes"] if "x" in k]
        self.assertGreater(kx[-1]["x"], kx[0]["x"])                          # M camina hacia N
        pm = acts["M"]["params"]   # clips de la biblioteca (animacion) o capas procedurales (anim)
        anims = [s.get("animacion") for s in pm.get("animacion") or []] + [s.get("nombre") for s in pm.get("anim") or []]
        self.assertIn("saludar", anims)
        if pm.get("animacion"):
            self.assertIn("caminar", anims)
        self.assertTrue(any(k.get("escala") == 1.3 for k in acts["N"]["keyframes"]))
        self.assertTrue(any(k.get("escala_x") == -1.0 and abs(k["t"] - 2.52) < 0.01 for k in acts["N"]["keyframes"]))
        ky = [k for k in acts["obrero"]["keyframes"] if "y" in k]
        self.assertEqual(ky[0]["ease"], "rebote")
        self.assertLess(ky[0]["y"], 0)
        self.assertEqual(r["informe"]["faltantes"], [])


class TestChatRecursos(BaseRecursos):
    def test_semilla_y_reinyeccion_una_vez(self):
        from videostudio.chat import Chat
        from videostudio.chat.tests.test_sesion import FalsoCLI
        cli = FalsoCLI()
        c = Chat(self.p, llamar=cli)
        c.turno("hola")
        self.assertIn("Personajes con huesos", cli.llamadas[0]["prompt"])      # semilla de la sesión nueva
        c.turno("¿y ahora?")
        self.assertNotIn("Recursos del proyecto actualizados", cli.llamadas[1]["prompt"])   # sin cambios: no se repite
        self.plan_con_personajes(self.rM)
        c.turno("usa a M")
        self.assertIn("[Recursos del proyecto actualizados", cli.llamadas[2]["prompt"])
        self.assertIn("pj:M", cli.llamadas[2]["prompt"])

    def test_sesion_vieja_sin_huella_recibe_recursos(self):
        from videostudio.chat import Chat
        from videostudio.chat.tests.test_sesion import FalsoCLI
        cli = FalsoCLI()
        c = Chat(self.p, llamar=cli)
        c.turno("hola")
        d = c.cargar()
        d["sesion"].pop("recursos")          # como la sesión del usuario, creada antes de este cambio
        c.guardar(d)
        c.turno("usa los personajes de Animar")
        self.assertIn("[Recursos del proyecto actualizados", cli.llamadas[1]["prompt"])


class TestEventosLegibles(unittest.TestCase):
    def test_sin_nombres_internos_ni_triviales(self):
        from videostudio.chat.conversacion import resumir_edicion as r
        self.assertEqual(r({"overlays": [], "area_trabajo": [0, 1]}, {"overlays": [], "area_trabajo": [0, 2]}, "área de trabajo"), [])
        self.assertEqual(r({"overlays": [{"texto": ""}]}, {"overlays": []}, "borrar texto"), [])
        e = r({"sfx": []}, {"sfx": [1, 2]}, "pegar 2 elemento(s)")
        self.assertEqual(e[0]["texto"], "pegó 2 elementos en los efectos de sonido")
        self.assertEqual(r({"sfx": [1]}, {"sfx": []}, "borrar SFX")[0]["texto"], "borró un efecto de sonido")
        e = r({"overlays": []}, {"overlays": [{"escena": {"actores": [{"tipo": "rig2d", "nombre": "M"}]}}]}, "nuevo texto")
        self.assertEqual(e[0]["texto"], "agregó el personaje «M»")
        for x in (e, r({"sfx": [1]}, {"sfx": [2]}, "mover SFX")):
            self.assertNotRegex(x[0]["texto"], r"\([a-z_]+\)")

    def test_repetidos_se_agrupan(self):
        tmp = tempfile.mkdtemp(prefix="deveyes_ev_")
        try:
            from videostudio.chat import Chat
            from videostudio.pipeline.proyecto import Proyecto
            p = Proyecto.crear("Ev", carpeta=os.path.join(tmp, "p"))
            c = Chat(p)
            m = {"escena": {"actores": [{"tipo": "rig2d", "nombre": "M"}]}}
            n = {"escena": {"actores": [{"tipo": "rig2d", "nombre": "N"}]}}
            c.evento_edicion({"overlays": []}, {"overlays": [m]}, "nuevo texto")
            c.evento_edicion({"overlays": [m]}, {"overlays": [m, n]}, "nuevo texto")
            c.evento_edicion({"sfx": [1]}, {"sfx": [2]}, "mover SFX")
            c.evento_edicion({"sfx": [2]}, {"sfx": [3]}, "mover SFX")
            evs = [x["texto"] for x in c.cargar()["mensajes"] if x.get("rol") == "evento"]
            self.assertEqual(evs, ["Editaste a mano: agregó el personaje «M», el personaje «N»",
                                   "Editaste a mano: movió un efecto de sonido (varias veces)"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
