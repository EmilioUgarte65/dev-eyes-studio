# -*- coding: utf-8 -*-
"""Biblioteca de fondos del perfil: <perfil>/fondos/<id>/fondo.json (+ vista.png). Se reusan sin IA."""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import re
import shutil
import tempfile
import unicodedata

from .validar import FORMATO, validar
from videostudio import legado as _legado


def raiz() -> str:
    d = os.environ.get("DEVEYES_FONDOS_DIR")
    if not d:
        from videostudio.perfiles import carpeta_perfil
        d = os.path.join(carpeta_perfil(), "fondos")
    os.makedirs(d, exist_ok=True)
    return d


def slug(txt: str, n: int = 40) -> str:
    t = unicodedata.normalize("NFKD", txt or "fondo").encode("ascii", "ignore").decode().lower()
    return (re.sub(r"[^a-z0-9]+", "-", t).strip("-") or "fondo")[:n].strip("-")


def huella(descripcion: str, tipo: str) -> str:
    return hashlib.sha1(f"{(descripcion or '').strip().lower()}|{tipo}".encode("utf-8")).hexdigest()[:12]


def ruta(fid: str) -> str:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,80}", fid or ""):
        raise KeyError(f"id de fondo inválido: {fid}")
    return os.path.join(raiz(), fid, "fondo.json")


def guardar(f: dict, vista_png: str | None = None) -> dict:
    f = validar(f)
    fid = f.get("id") or f"{slug(f.get('nombre') or f.get('descripcion'))}-{f['tipo']}"
    base, n = fid, 2
    while os.path.exists(os.path.join(raiz(), fid)) and f.get("id") != fid:
        fid, n = f"{base}-{n}", n + 1
    f["id"] = fid
    f.setdefault("creado", _dt.datetime.now().isoformat(timespec="seconds"))
    f.setdefault("huella", huella(f.get("descripcion", ""), f["tipo"]))
    d = os.path.join(raiz(), fid)
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(f, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, os.path.join(d, "fondo.json"))
    if vista_png and os.path.isfile(vista_png):
        shutil.copy2(vista_png, os.path.join(d, "vista.png"))
    return resumen(f)


def cargar(fid: str) -> dict:
    with open(ruta(fid), encoding="utf-8") as fh:
        return json.load(fh)


def resumen(f: dict) -> dict:
    d = os.path.join(raiz(), f["id"])
    return {"id": f["id"], "nombre": f.get("nombre"), "tipo": f["tipo"], "descripcion": f.get("descripcion"),
            "suelo": f.get("suelo"), "padre": f.get("padre"), "creado": f.get("creado"), "modelo": f.get("modelo"),
            "uso": f.get("uso"), "ruta": os.path.join(d, "fondo.json").replace("\\", "/"),
            "vista": os.path.join(d, "vista.png").replace("\\", "/") if os.path.isfile(os.path.join(d, "vista.png")) else None}


def listar(tipo: str | None = None) -> list[dict]:
    out = []
    for fid in sorted(os.listdir(raiz())):
        p = os.path.join(raiz(), fid, "fondo.json")
        if os.path.isfile(p):
            try:
                with open(p, encoding="utf-8") as fh:
                    f = json.load(fh)
                if _legado.formato(f.get("formato")) == FORMATO and (not tipo or f.get("tipo") == tipo):
                    out.append(resumen(f))
            except (OSError, ValueError):
                continue
    return out


def buscar(descripcion: str, tipo: str | None = None) -> dict | None:
    """Fondo ya creado con la misma descripción (y tipo): se reusa sin IA."""
    tipos = [tipo] if tipo else ["svg", "pixel", "shader", "3d"]
    hs = {huella(descripcion, t) for t in tipos}
    for r in listar(tipo):
        try:
            if cargar(r["id"]).get("huella") in hs:
                return r
        except (OSError, ValueError, KeyError):
            continue
    return None


def borrar(fid: str) -> bool:
    d = os.path.dirname(ruta(fid))
    if not os.path.isdir(d):
        return False
    shutil.rmtree(d)
    return True
