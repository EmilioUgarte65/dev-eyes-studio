# -*- coding: utf-8 -*-
"""CLI:  python -m videostudio.animacion.rig imagen.png [--tipo auto|humanoide|cuadrupedo|objeto] [--cuadro 0]
                                          [--huesos 6] [--raiz auto|izquierda|...] [--nombre X] [--salida DIR]"""
import argparse
import json

from .construir import crear_rig

ap = argparse.ArgumentParser(prog="python -m videostudio.animacion.rig")
ap.add_argument("imagen")
ap.add_argument("--tipo", default="auto")
ap.add_argument("--cuadro", type=int, default=None, help="índice del cuadro si es hoja de sprites")
ap.add_argument("--huesos", type=int, default=6, help="huesos de la cadena para objetos")
ap.add_argument("--raiz", default="auto")
ap.add_argument("--eje", default="auto", help="auto | medial | principal")
ap.add_argument("--pesos", default="calor", help="calor | distancia")
ap.add_argument("--max-lado", type=int, default=1024)
ap.add_argument("--sin-ia", action="store_true")
ap.add_argument("--nombre")
ap.add_argument("--salida", help="carpeta base (por defecto assets/rigs)")
a = ap.parse_args()
r = crear_rig(a.imagen, nombre=a.nombre, carpeta_base=a.salida, tipo=a.tipo, cuadro=a.cuadro, n_huesos=a.huesos,
              raiz=a.raiz, eje=a.eje, metodo_pesos=a.pesos, max_lado=a.max_lado, usar_ia=not a.sin_ia)
print(json.dumps(r, ensure_ascii=False, indent=1))
