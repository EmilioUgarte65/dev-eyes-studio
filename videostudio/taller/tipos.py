# -*- coding: utf-8 -*-
"""Tabla de tipos de elemento del Taller (§4.2 del contrato) y reglas de archivos de una carpeta de elemento.

    from videostudio.taller.tipos import TIPOS, archivo_codigo, motor_defecto
    archivo_codigo("grafico", "html")   # 'escena.js'
"""
from __future__ import annotations

import os
import re

# tipo -> motores que el Taller sabe AUTORAR (prefiere el primero), plano sugerido, presupuesto de costo (ms/cuadro
# a 1080x1920) y contrato técnico (taller/contratos/<archivo>)
TIPOS = {
    # presupuesto_ms: en GLSL se compara con ms_extra_vs_identidad (lo que el shader agrega a la pasada); en py con
    # el costo total incluido el transporte (~15-18 ms a 1080x1920); en html con el render de S1 a 2x
    "efecto": {"motores": ("glsl", "ffmpeg"), "plano": "post", "presupuesto_ms": 12.0, "contrato": "efecto.md",
               "desc": "filtro, luz, distorsión o glitch sobre el cuadro (GLSL)"},
    "transicion": {"motores": ("glsl", "ffmpeg"), "plano": None, "presupuesto_ms": 40.0, "contrato": "transicion.md",
                   "desc": "paso de una toma a otra (GLSL formato gl-transitions)"},
    "fondo": {"motores": ("glsl",), "plano": "fondo", "presupuesto_ms": 12.0, "contrato": "fondo.md",
              "desc": "fondo o textura procedural animada (GLSL)"},
    "filtro_py": {"motores": ("py",), "plano": "post", "presupuesto_ms": 40.0, "contrato": "filtro_py.md",
                  "desc": "filtro por cuadro en Python (numpy/cv2) dentro del sandbox"},
    "grafico": {"motores": ("html",), "plano": "delante", "presupuesto_ms": 60.0, "contrato": "grafico.md",
                "desc": "gráfico HTML/canvas/three.js: tipografía cinética, títulos, gráficas, maquetas, partículas"},
    "sonido": {"motores": ("audio",), "plano": None, "presupuesto_ms": None, "contrato": "sonido.md",
               "desc": "receta declarativa de sonido (SFX sintetizado por capas o voz)"},
    "pieza": {"motores": ("pieza",), "plano": None, "presupuesto_ms": None, "contrato": "pieza.md",
              "desc": "receta que combina elementos instalados + luz + sonidos"},
}
TIPOS_AUTOR = tuple(TIPOS)
ARCHIVO = {"glsl": "shader.glsl", "ffmpeg": "filtro.txt", "py": "filtro.py", "html": "escena.js",
           "audio": "receta.json", "pieza": "pieza.json", "js": "codigo.js"}

# archivos que la APP pone o genera en la carpeta del borrador (no son del elemento; no se promueven)
CONTROL = {"pedido.json", "contrato.md", "informe.json", "preview.mp4", "miniatura.png", "LEEME.md"}
CARPETAS_CONTROL = {"ejemplos", "_prueba"}
RE_CONTROL = re.compile(r"^(informe_r\d+\.json|tira_r\d+\.jpg|tira\.jpg|notas.*\.md)$", re.I)
# archivos propios permitidos (planos, sin subcarpetas)
EXT_PROPIAS = (".svg", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".ttf", ".otf", ".woff2", ".glb", ".json", ".html",
               ".css", ".js", ".mjs", ".glsl", ".txt", ".py")
MAX_ARCHIVO = 4 * 1024 * 1024
MAX_TOTAL = 12 * 1024 * 1024
MAX_ARCHIVOS = 40
RE_NOMBRE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")


def archivo_codigo(tipo: str, motor: str | None = None) -> str:
    return ARCHIVO[motor or motor_defecto(tipo)]


def motor_defecto(tipo: str) -> str:
    return TIPOS[tipo]["motores"][0]


def es_control(nombre: str) -> bool:
    return nombre in CONTROL or bool(RE_CONTROL.match(nombre))


def archivos_propios(carpeta: str, manifest: dict | None = None) -> list[str]:
    """Nombres de los archivos del ELEMENTO en una carpeta de borrador o instalada (manifest + código + propios),
    sin los archivos de control de la app. Ordenados."""
    out = []
    for f in sorted(os.listdir(carpeta)):
        p = os.path.join(carpeta, f)
        if not os.path.isfile(p) or es_control(f) or f.startswith("."):
            continue
        if f == "manifest.json" or f.lower().endswith(EXT_PROPIAS):
            out.append(f)
    return out
