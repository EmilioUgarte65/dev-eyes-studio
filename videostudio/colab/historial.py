# -*- coding: utf-8 -*-
"""Historial de quién cambió qué (H4): `<proyecto>\\colab\\historial.jsonl`, una línea por cambio con el perfil.

Lo alimenta un middleware del servidor (cada petición que modifica un proyecto) y las funciones de colab; al leerlo
se mezcla con las versiones del plan (plan.history) para mostrar una sola línea de tiempo.
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import re
import threading

_LOCK = threading.Lock()
MAX_LINEAS = 5000

# ruta (después de /api/proyectos/{pid}) -> descripción legible
ACCIONES = [
    (r"^editor/op$", "editó en el editor"), (r"^editor/plan$", "deshizo o rehizo en el editor"),
    (r"^editor/version_formato$", "creó una versión en otro formato"), (r"^editor/exportar$", "exportó a Premiere/DaVinci"),
    (r"^editor/grabar$", "grabó audio"), (r"^editor/bandejas$", "organizó las bandejas de medios"),
    (r"^editor/estabilizar$", "estabilizó un clip"), (r"^chat$", "le pidió algo a la IA"),
    (r"^tareas/generar$", "generó el video con IA"), (r"^tareas/ajustar$", "ajustó el video con IA"),
    (r"^tareas/preview$", "hizo una vista previa"), (r"^tareas/final$", "hizo el render final"),
    (r"^medios$", "cambió los archivos del proyecto"), (r"^subir$", "subió archivos"),
    (r"^nombre$", "renombró el proyecto"), (r"^deshacer$", "deshizo el último cambio"),
    (r"^version/\d+$", "volvió a una versión anterior"), (r"^cuestionario$", "cambió el brief"),
    (r"^personajes$", "agregó un personaje"), (r"^plantilla/(hueco|textos)", "llenó la plantilla"),
    (r"^funciono$", "marcó si el video funcionó"),
]
IGNORAR = re.compile(r"^(latido|cerrar|editor/texto|editor/rango|editor/cuadro|chat/evento|cancelar)$")


def _ruta(carpeta: str) -> str:
    d = os.path.join(carpeta, "colab")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "historial.jsonl")


def describir(resto: str) -> str | None:
    if IGNORAR.match(resto):
        return None
    for patron, txt in ACCIONES:
        if re.match(patron, resto):
            return txt
    return None


def registrar(carpeta: str, accion: str, detalle: str = "", perfil: dict | None = None, **extra) -> dict:
    if perfil is None:
        try:
            from videostudio import perfiles
            p = perfiles.leer()
            perfil = {"id": p["id"], "nombre": p["nombre"], "color": p["color"]}
        except Exception:
            perfil = {"id": "?", "nombre": "?"}
    e = {"ts": _dt.datetime.now().isoformat(timespec="seconds"), "perfil": perfil.get("id"),
         "nombre": perfil.get("nombre"), "color": perfil.get("color"), "accion": accion,
         "detalle": str(detalle or "")[:300], **extra}
    r = _ruta(carpeta)
    with _LOCK:
        with open(r, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(e, ensure_ascii=False) + "\n")
        try:
            if os.path.getsize(r) > 3_000_000:
                with open(r, encoding="utf-8") as fh:
                    lineas = fh.readlines()[-MAX_LINEAS:]
                with open(r, "w", encoding="utf-8") as fh:
                    fh.writelines(lineas)
        except OSError:
            pass
    return e


def leer(carpeta: str, n: int = 300) -> list[dict]:
    """Últimos cambios (el más nuevo primero), con las versiones del plan intercaladas. Los cambios seguidos del
    mismo perfil y la misma acción en menos de 2 minutos se juntan (con `veces`)."""
    out = []
    try:
        with open(_ruta(carpeta), encoding="utf-8") as fh:
            for ln in fh.readlines()[-4000:]:
                try:
                    out.append(json.loads(ln))
                except ValueError:
                    pass
    except OSError:
        pass
    try:
        with open(os.path.join(carpeta, "plan.history", "indice.json"), encoding="utf-8") as fh:
            idx = json.load(fh)
        for v in idx.get("versiones", []):
            out.append({"ts": v.get("ts"), "perfil": v.get("perfil"), "nombre": None, "accion": "versión",
                        "detalle": f"v{v['n']} · {v.get('desc') or v.get('accion')}", "version": v["n"], "tipo": "version"})
    except (OSError, ValueError):
        pass
    out.sort(key=lambda e: e.get("ts") or "")
    # atribuir versiones sin perfil al cambio más cercano anterior (≤ 3 s)
    ultimo = None
    for e in out:
        if e.get("tipo") != "version":
            ultimo = e
        elif not e.get("perfil") and ultimo and _seg(ultimo["ts"], e["ts"]) <= 3:
            e["perfil"], e["nombre"], e["color"] = ultimo.get("perfil"), ultimo.get("nombre"), ultimo.get("color")
    nombres = {}
    for e in out:   # versiones guardadas con el id del perfil: su nombre y color actuales
        if e.get("perfil") and not e.get("nombre"):
            if e["perfil"] not in nombres:
                try:
                    from videostudio import perfiles
                    p = perfiles.leer(e["perfil"]) if perfiles.existe(e["perfil"]) else {}
                except Exception:
                    p = {}
                nombres[e["perfil"]] = (p.get("nombre"), p.get("color"))
            e["nombre"], e["color"] = nombres[e["perfil"]][0] or e["perfil"], e.get("color") or nombres[e["perfil"]][1]
    juntos = []
    for e in out:
        p = juntos[-1] if juntos else None
        if (p and e.get("tipo") != "version" and p.get("tipo") != "version" and p["perfil"] == e["perfil"]
                and p["accion"] == e["accion"] and _seg(p.get("ts_fin") or p["ts"], e["ts"]) <= 120):
            p["veces"] = p.get("veces", 1) + 1
            p["ts_fin"] = e["ts"]
            continue
        juntos.append(dict(e))
    return juntos[::-1][:n]


def _seg(a: str, b: str) -> float:
    try:
        return abs((_dt.datetime.fromisoformat(b) - _dt.datetime.fromisoformat(a)).total_seconds())
    except (TypeError, ValueError):
        return 1e9
