# -*- coding: utf-8 -*-
"""Caché por contenido: cada producto intermedio se guarda con el hash de TODO lo que lo define.

Estructura (por defecto en <raíz Dev-eyes Studio>/.cache/render):
    tomas/<hash>.mp4   una toma renderizada (lo más caro: zoompan a 2x)
    base/<hash>.mp4    los grupos unidos con xfade (sin textos, flashes ni look)
    audio/<hash>.wav   música reeditada + SFX + loudnorm
    png/<hash>.png     textos, logos y resplandores (Pillow)
    tmp/               listas de concat y filtros temporales
Cambiar un texto solo invalida su PNG y la pasada final.
"""
from __future__ import annotations

import hashlib
import json
import os

VERSION_CACHE = "f0.1"  # súbelo si cambia la forma de renderizar (invalida todo)

RAIZ_PROYECTO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CACHE_DEFECTO = os.environ.get("DEVEYES_CACHE") or os.path.join(RAIZ_PROYECTO, ".cache", "render")


def id_archivo(path: str) -> list:
    """Identidad barata de un archivo fuente (ruta, tamaño, fecha) sin leerlo entero."""
    try:
        st = os.stat(path)
        return [os.path.normcase(os.path.abspath(path)), st.st_size, st.st_mtime_ns]
    except OSError:
        return [path, None, None]


def clave(*partes) -> str:
    s = json.dumps([VERSION_CACHE, *partes], sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:20]


class Cache:
    def __init__(self, raiz: str | None = None):
        self.raiz = os.path.abspath(raiz or CACHE_DEFECTO)
        for sub in ("tomas", "base", "audio", "png", "tmp"):
            os.makedirs(os.path.join(self.raiz, sub), exist_ok=True)

    def ruta(self, tipo: str, k: str, ext: str) -> str:
        return os.path.join(self.raiz, tipo, f"{k}{ext}")

    @staticmethod
    def tmp_de(final: str) -> str:
        """Nombre temporal (misma extensión) para escribir y luego renombrar de forma atómica."""
        base, ext = os.path.splitext(final)
        return f"{base}.tmp{os.getpid()}{ext}"

    @staticmethod
    def publicar(tmp: str, final: str):
        os.replace(tmp, final)
