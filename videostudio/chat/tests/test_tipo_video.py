# -*- coding: utf-8 -*-
"""Tipo de video primero: chips, brief.tipo_video desde el chip, bandera para el análisis por perfil, sin tipo
no se arma, y el mensaje/evento «análisis listo» con el mapa de contenido (CLI simulado, 0 tokens)."""
from __future__ import annotations

import json
import os
import unittest

from videostudio.chat.tests.test_sesion import Base, FalsoCLI


class TestTipoVideo(Base):
    def _video(self):
        ruta = os.path.join(self.tmp, "juego.mp4")
        with open(ruta, "wb") as fh:
            fh.write(b"x")
        self.p.agregar_medio(ruta, rol="video")
        return ruta

    def test_chips_y_tipo_desde_chip(self):
        from videostudio.chat.conversacion import chips_tipo, tipo_por_chip
        self.assertEqual(len(chips_tipo()), 13)                        # 12 + «Promo de app o programa» (9-nov)
        self.assertEqual(len(set(chips_tipo())), 13)                   # sin chips repetidos
        self.assertEqual(tipo_por_chip("Memes"), "memes")
        self.assertEqual(tipo_por_chip("Tráiler o gameplay de videojuego"), "videojuego")
        self.assertEqual(tipo_por_chip("Promo de app o programa (pego la liga)"), "app")
        self.assertEqual(tipo_por_chip("otro (lo describo)"), "otro")
        self.assertIsNone(tipo_por_chip("un video bonito"))
        self._video()
        cli = FalsoCLI({"respuesta": "¡Hola! ¿Qué tipo de video es?", "accion": "preguntar", "opciones": ["Juego"]},
                       {"respuesta": "¿Para qué es?", "accion": "preguntar", "opciones": ["Redes"]})  # sin brief
        c = self.chat(cli)
        r1 = c.turno("hola")
        self.assertEqual(r1["mensaje"]["opciones"], chips_tipo())     # los 8 chips exactos
        self.assertFalse(r1["analizar"])
        r2 = c.turno("Tráiler o gameplay de videojuego")
        self.assertEqual(r2["brief"]["tipo_video"], "videojuego")     # el chip manda aunque Claude no lo anote
        self.assertTrue(r2["analizar"])                                # -> la app lanza el análisis por perfil
        self.assertEqual(r2["mensaje"]["opciones"], ["Redes"])
        r3 = c.turno("para redes")
        self.assertFalse(r3["analizar"])                               # el tipo no cambió

    def test_sin_tipo_no_se_arma(self):
        self._video()
        cli = FalsoCLI({"respuesta": "¡Va! Lo armo.", "accion": "generar"})
        r = self.chat(cli).turno("ármalo ya")
        self.assertEqual(r["accion"], "preguntar")
        self.assertIn("tipo de video", r["mensaje"]["texto"])

    def test_tipo_viejo_sigue_valiendo(self):
        from videostudio.chat.conversacion import normalizar_brief, sistema
        self.assertEqual(normalizar_brief({"tipo_video": "epico"}), {"tipo_video": "epico"})
        s = sistema()
        self.assertIn("videojuego|marketing|app|producto|entrevista", s)
        self.assertIn("Memes = memes", s)                              # chips exactos
        self.assertIn("Promo de app o programa (pego la liga) = app", s)
        self.assertIn("nivel del público", s)                          # preguntas propias del tipo educativo
        self.assertIn("url_programa", s)                               # preguntas propias del tipo app
        self.assertNotIn("|epico", s)                                  # las opciones viejas no se ofrecen

    def test_brief_de_promo_de_app(self):
        """El tipo app y sus claves sobreviven a normalizar_brief (si no están en cuestionario.json se tiran)."""
        from videostudio.chat.conversacion import normalizar_brief
        b = normalizar_brief({"tipo_video": "app", "url_programa": "https://demo.ejemplo.com",
                              "objetivo_promo": "lanzamiento", "tipo_pieza": "teaser",
                              "piezas": "1: la notificación cae\n2: antes y después",
                              "fecha_lanzamiento": "lunes", "acceso_programa": "cuenta de demo",
                              "tienda": "https://tienda.ejemplo.com/app", "tipo_pieza_rara": "x"})
        self.assertEqual(b["tipo_video"], "app")
        self.assertEqual(b["url_programa"], "https://demo.ejemplo.com")
        self.assertEqual(b["piezas"], ["1: la notificación cae", "2: antes y después"])
        self.assertNotIn("tipo_pieza_rara", b)
        self.assertNotIn("objetivo_promo", normalizar_brief({"objetivo_promo": "inventado"}))   # opción no válida

    def test_analisis_listo_con_mapa(self):
        ruta = self._video()
        an = {"perfil": "videojuego", "carpeta_salida": self.p.carpeta, "medios": [{
            "id": "A", "ruta": ruta, "nombre": "juego.mp4", "tipo": "video", "dur": 60.0,
            "analisis": {"dur": 60.0, "n_escenas": 3, "w": 1920, "h": 1080},
            "contenido": {"perfil": "videojuego", "lineas": ["30-42 abrir sobre o cartas .9 «ELIGE UNO»",
                                                              "20-30 anuncio o video real 1 EVITAR"],
                          "tramos": [{"etq": "abrir sobre o cartas", "clase": "clave"},
                                     {"etq": "anuncio o video real", "clase": "evitar"}]}}]}
        with open(self.p.ruta("analisis.json"), "w", encoding="utf-8") as fh:
            json.dump(an, fh)
        c = self.chat(FalsoCLI({"respuesta": "Perfecto", "accion": "nada"}))
        c._modificar(lambda d: d["brief"].update(tipo_video="videojuego"))
        c.marcar_pendiente("analizar", "2020-01-01T00:00:00")
        m = c.sincronizar({"fin": "2020-01-01T00:01:00", "inicio": "2020-01-01T00:00:01", "ok": True}, False)
        self.assertIn("abrir sobre o cartas", m["texto"])
        self.assertIn("evitar: anuncio", m["texto"])
        ev = [x for x in c.cargar()["mensajes"] if x["rol"] == "evento"][-1]
        self.assertIn("Análisis listo (perfil videojuego", ev["texto"])
        self.assertIn("30-42 abrir sobre o cartas", ev["texto"])
        c.turno("¿qué viste?")
        self.assertIn("mapa de A (perfil videojuego)", c._llamar.llamadas[-1]["prompt"])   # semilla/evento


if __name__ == "__main__":
    unittest.main()
