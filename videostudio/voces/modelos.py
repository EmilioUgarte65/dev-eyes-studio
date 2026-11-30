# -*- coding: utf-8 -*-
"""Catálogo de modelos de voz descargables y descarga al primer uso con progreso.

    asegurar("kokoro", progreso=fn)     -> {archivo: ruta}   (descarga lo que falte)
    estado()                            -> {id: {instalado, bytes, total, estado, error}}
    descargar_en_fondo("piper_es_MX-ald-medium")   (para la API; el progreso se lee con estado())
"""
from __future__ import annotations

import os
import threading
import time

from .util import VocesError, dir_modelos

_HF_PIPER = "https://huggingface.co/rhasspy/piper-voices/resolve/main/es/es_MX"
_GH_KOKORO = "https://github.com/thewh1teagle/kokoro-onnx/releases/download"

# Licencias verificadas el 5-oct-2026 (ver docs/voces.md §2).
MODELOS: dict[str, dict] = {
    "kokoro": {
        "motor": "kokoro", "nombre": "Kokoro-82M v1.0 (ONNX fp16, con duraciones por fonema)", "carpeta": "kokoro",
        "archivos": {"kokoro-v1.0.fp16.onnx": (f"{_GH_KOKORO}/model-files-v1.1/kokoro-v1.0.fp16.onnx", 163527961),
                     "voices-v1.0.bin": (f"{_GH_KOKORO}/model-files-v1.0/voices-v1.0.bin", 28214398)},
        "licencia": "Apache-2.0 (pesos hexgrad/Kokoro-82M); kokoro-onnx MIT; fonemas con espeak-ng (GPL-3, uso interno)",
    },
    "piper_es_MX-ald-medium": {
        "motor": "piper", "nombre": "Piper es_MX «ald» (medium, hombre, México)", "carpeta": "piper",
        "archivos": {"es_MX-ald-medium.onnx": (f"{_HF_PIPER}/ald/medium/es_MX-ald-medium.onnx", 63201294),
                     "es_MX-ald-medium.onnx.json": (f"{_HF_PIPER}/ald/medium/es_MX-ald-medium.onnx.json", 4878)},
        "licencia": "Dataset Ald Mexican Spanish: Unlicense (dominio público); afinado desde es_ES davefx",
    },
    "piper_es_MX-claude-high": {
        "motor": "piper", "nombre": "Piper es_MX «claude» (high, hombre, México)", "carpeta": "piper",
        "archivos": {"es_MX-claude-high.onnx": (f"{_HF_PIPER}/claude/high/es_MX-claude-high.onnx", 63122309),
                     "es_MX-claude-high.onnx.json": (f"{_HF_PIPER}/claude/high/es_MX-claude-high.onnx.json", 4963)},
        "licencia": "Ficha: apache-2.0, pero el origen del dataset (un Space de HF) no está documentado: usar con cautela",
    },
}

_estado: dict[str, dict] = {}
_lock = threading.Lock()


def rutas(mid: str) -> dict:
    m = MODELOS[mid]
    d = dir_modelos(m["carpeta"])
    return {a: os.path.join(d, a) for a in m["archivos"]}


def instalado(mid: str) -> bool:
    return mid in MODELOS and all(os.path.isfile(p) and os.path.getsize(p) > 0 for p in rutas(mid).values())


def estado() -> dict:
    out = {}
    for mid, m in MODELOS.items():
        total = sum(t for _, t in m["archivos"].values())
        e = dict(_estado.get(mid, {}))
        out[mid] = {"motor": m["motor"], "nombre": m["nombre"], "licencia": m["licencia"], "instalado": instalado(mid),
                    "total": total, "bytes": e.get("bytes", total if instalado(mid) else 0),
                    "estado": e.get("estado", "listo" if instalado(mid) else "falta"), "error": e.get("error")}
    return out


def _bajar(url: str, destino: str, avance) -> None:
    import requests
    tmp = destino + ".part"
    with requests.get(url, stream=True, timeout=60, allow_redirects=True) as r:
        r.raise_for_status()
        with open(tmp, "wb") as f:
            for b in r.iter_content(1 << 20):
                f.write(b)
                avance(len(b))
    os.replace(tmp, destino)


def asegurar(mid: str, progreso=None) -> dict:
    """Descarga los archivos que falten del modelo `mid`. progreso(bytes, total, mensaje)."""
    if mid not in MODELOS:
        raise VocesError(f"Modelo desconocido: {mid}")
    if instalado(mid):
        return rutas(mid)
    m = MODELOS[mid]
    total = sum(t for _, t in m["archivos"].values())
    with _lock:
        _estado[mid] = {"estado": "descargando", "bytes": 0}
    hecho = 0
    try:
        for nombre, (url, tam) in m["archivos"].items():
            dest = rutas(mid)[nombre]
            if os.path.isfile(dest) and os.path.getsize(dest) > 0:
                hecho += tam
                continue

            def avance(n, nombre=nombre):
                nonlocal hecho
                hecho += n
                _estado[mid]["bytes"] = hecho
                if progreso:
                    progreso(hecho, total, f"Descargando {nombre}")
            _bajar(url, dest, avance)
        _estado[mid] = {"estado": "listo", "bytes": total}
    except Exception as e:
        _estado[mid] = {"estado": "error", "bytes": hecho, "error": str(e)[:300]}
        raise VocesError(f"No se pudo descargar {m['nombre']}: {e}") from e
    return rutas(mid)


def descargar_en_fondo(mid: str) -> dict:
    if mid not in MODELOS:
        raise VocesError(f"Modelo desconocido: {mid}")
    if not instalado(mid) and _estado.get(mid, {}).get("estado") != "descargando":
        _estado[mid] = {"estado": "descargando", "bytes": 0, "inicio": time.time()}
        threading.Thread(target=lambda: _seguro(mid), daemon=True).start()
    return estado()[mid]


def _seguro(mid):
    try:
        asegurar(mid)
    except Exception:
        pass
