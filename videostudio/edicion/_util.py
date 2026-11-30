# -*- coding: utf-8 -*-
"""Utilidades internas de la edición por palabra: normalizar palabras, JSON atómico, caché, rutas del proyecto.

    from videostudio.edicion._util import norm, escribir_json, dir_cache
    norm("¿Pintó?")              # -> "pinto" (sin acentos, minúsculas, sin signos)
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import unicodedata

VERSION = "f1"                     # súbelo si cambia la forma de transcribir o de cortar (invalida cachés de F)
FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"
PUNTO_FINAL = (".", "?", "!", "…")
RAIZ_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def norm(w: str) -> str:
    """Palabra sin acentos, minúsculas, solo letras y números (para comparar)."""
    w = unicodedata.normalize("NFD", str(w or "").lower())
    w = "".join(c for c in w if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]", "", w)


def termina_frase(p: str) -> bool:
    return str(p or "").rstrip().endswith(PUNTO_FINAL)


def clave(*partes) -> str:
    s = json.dumps([VERSION, *partes], sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:20]


def id_archivo(path: str) -> list:
    try:
        st = os.stat(path)
        return [os.path.normcase(os.path.abspath(path)), st.st_size, st.st_mtime_ns]
    except OSError:
        return [str(path), None, None]


def dir_cache(sub: str = "") -> str:
    """<DEVEYES_CACHE>/edicion/<sub> (DEVEYES_CACHE como engine/cache.py; si falta, <repo>/.cache/render)."""
    raiz = os.environ.get("DEVEYES_CACHE") or os.path.join(RAIZ_REPO, ".cache", "render")
    d = os.path.join(raiz, "edicion", sub) if sub else os.path.join(raiz, "edicion")
    os.makedirs(d, exist_ok=True)
    return d


def escribir_json(ruta: str, data, indent: int | None = 1) -> str:
    """JSON UTF-8 con escritura atómica (.tmp + os.replace)."""
    os.makedirs(os.path.dirname(os.path.abspath(ruta)) or ".", exist_ok=True)
    tmp = f"{ruta}.tmp{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=indent)
    os.replace(tmp, ruta)
    return ruta


def leer_json(ruta: str, defecto=None):
    try:
        with open(ruta, encoding="utf-8-sig") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return defecto


def carpeta_ia(base_dir: str) -> str:
    """Carpeta `ia/` del proyecto: la del plan; si el plan vive en una subcarpeta, la del padre que ya tenga `ia/`."""
    base = os.path.abspath(base_dir or ".")
    for d in (base, os.path.dirname(base)):
        if os.path.isdir(os.path.join(d, "ia", "palabras")):
            return os.path.join(d, "ia")
    return os.path.join(base, "ia")


def ruta_palabras(carpeta_proyecto: str, alias: str) -> str:
    return os.path.join(carpeta_proyecto, "ia", "palabras", f"{_alias_archivo(alias)}.json")


def _alias_archivo(alias: str) -> str:
    return re.sub(r"[^\w.\-]+", "_", str(alias)).strip("._") or "medio"


def ruta_fuente(plan_raw: dict, alias: str, base_dir: str | None) -> str | None:
    """Ruta absoluta de un alias de `fuentes` (o de una ruta suelta), como engine/plan.py."""
    fu = (plan_raw or {}).get("fuentes") or {}
    v = fu.get(alias, alias)
    if isinstance(v, dict):
        v = v.get("ruta")
    if not isinstance(v, str) or not v:
        return None
    v = os.path.expandvars(os.path.expanduser(v))
    if not os.path.isabs(v) and base_dir:
        v = os.path.join(base_dir, v)
    return os.path.normpath(v)


def correr(cmd: list, timeout: float | None = None):
    """Subproceso registrado en la tarea (Cancelar lo mata), sin ventana; devuelve CompletedProcess (bytes)."""
    from videostudio.engine import procesos
    return procesos.correr([str(c) for c in cmd], timeout=timeout)


def r3(x: float) -> float:
    return round(float(x), 3)
