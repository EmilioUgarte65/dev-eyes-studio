# -*- coding: utf-8 -*-
"""Versión instalada con «Instalar Dev-eyes Studio.exe»: la carpeta `motor\\` trae su propio Python y ffmpeg.

`preparar()` lo llama videostudio/__init__.py: pone ese ffmpeg primero en el PATH y los proyectos en Documentos. En una
copia de desarrollo (sin `motor\\instalado.json`) no hace nada.
"""
from __future__ import annotations

import os

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MOTOR = os.path.join(RAIZ, "motor")
MARCA = os.path.join(MOTOR, "instalado.json")


def es_instalada() -> bool:
    return os.path.isfile(MARCA)


def carpeta_proyectos() -> str:
    return os.path.join(os.path.expanduser("~"), "Documents", "Dev-eyes Studio", "Proyectos")


def preparar(env=None) -> bool:
    if not es_instalada():
        return False
    env = os.environ if env is None else env
    bin_ff = os.path.join(MOTOR, "ffmpeg", "bin")
    partes = (env.get("PATH") or "").split(os.pathsep)
    if os.path.isdir(bin_ff) and bin_ff not in partes:
        env["PATH"] = os.pathsep.join([bin_ff] + partes)
    env.setdefault("DEVEYES_PROYECTOS", carpeta_proyectos())
    return True
