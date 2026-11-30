# -*- coding: utf-8 -*-
"""Autoguardado y recuperación tras un cierre inesperado (J1, docs/colaboracion.md §5).

- El editor ya guarda cada operación en el servidor (plan.json + plan.history). Encima de eso:
- **Latido**: mientras un proyecto está abierto, la interfaz manda un latido cada 30 s (`latido()`), que deja
  `<proyecto>\\colab\\sesion.json` (perfil, servidor, último latido) y suma el tiempo activo (métricas).
- **Puntos de autoguardado**: con cada latido, si el plan cambió y pasó ≥ 1 min, se copia a
  `<proyecto>\\autoguardado\\plan_AAAAMMDD_HHMMSS.json` (se guardan los 20 últimos).
- **Recuperación**: al abrir la app, `pendientes()` lista los proyectos cuya sesión no se cerró bien (otro proceso
  del servidor o latido de hace > 150 s) y las tareas que quedaron a medias (estado.json sin fin). Se puede
  restaurar un punto de autoguardado (como versión nueva, nada se pierde), retomar la tarea o descartar el aviso.
- **Borrador del navegador**: `DEVEYES.autoguardado.borrador(pid, clave, datos)` (app.js) guarda en localStorage lo
  que aún no llegó al servidor (p. ej. un texto a medio escribir); la recuperación lo ofrece al volver.
"""
from __future__ import annotations

import datetime as _dt
import glob
import hashlib
import json
import os
import re
import uuid

SERVIDOR_ID = uuid.uuid4().hex[:12]
MIN_ENTRE_PUNTOS = 60
MAX_PUNTOS = 20
LATIDO_VIEJO = 150
_RE_PUNTO = re.compile(r"plan_\d{8}_\d{6}\.json")


def _ahora() -> _dt.datetime:
    return _dt.datetime.now()


def _leer(r, defecto):
    try:
        with open(r, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return defecto


def _escribir(r, d):
    os.makedirs(os.path.dirname(r), exist_ok=True)
    tmp = r + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, r)


def _ruta_sesion(proy) -> str:
    return proy.ruta("colab", "sesion.json")


def _ruta_metricas(proy) -> str:
    return proy.ruta("colab", "metricas.json")


def puntos(proy) -> list[dict]:
    out = []
    for r in sorted(glob.glob(proy.ruta("autoguardado", "plan_*.json")), reverse=True):
        n = os.path.basename(r)
        if _RE_PUNTO.fullmatch(n):
            ts = _dt.datetime.strptime(n[5:20], "%Y%m%d_%H%M%S")
            out.append({"archivo": n, "ts": ts.isoformat(timespec="seconds"), "bytes": os.path.getsize(r)})
    return out


def _punto(proy) -> dict | None:
    plan = proy.ruta("plan.json")
    if not os.path.isfile(plan):
        return None
    with open(plan, "rb") as fh:
        h = hashlib.sha1(fh.read()).hexdigest()
    ses = _leer(_ruta_sesion(proy), {})
    if ses.get("hash_punto") == h:
        return None
    ps = puntos(proy)
    if ps and (_ahora() - _dt.datetime.fromisoformat(ps[0]["ts"])).total_seconds() < MIN_ENTRE_PUNTOS:
        return None
    nombre = f"plan_{_ahora().strftime('%Y%m%d_%H%M%S')}.json"
    os.makedirs(proy.ruta("autoguardado"), exist_ok=True)
    with open(plan, "rb") as src, open(proy.ruta("autoguardado", nombre), "wb") as dst:
        dst.write(src.read())
    for viejo in puntos(proy)[MAX_PUNTOS:]:
        try:
            os.remove(proy.ruta("autoguardado", viejo["archivo"]))
        except OSError:
            pass
    return {"archivo": nombre, "hash": h}


def latido(proy, sesion: str, activo: bool = True, perfil: str | None = None) -> dict:
    """Marca la sesión del proyecto como abierta, suma tiempo activo y crea un punto de autoguardado si toca."""
    ahora = _ahora()
    ses = _leer(_ruta_sesion(proy), {})
    previo = ses.get("latido")
    nueva = ses.get("sesion") != sesion or ses.get("cerrado", True)
    if nueva:
        ses = {"sesion": sesion, "abierto": ahora.isoformat(timespec="seconds"), "hash_punto": ses.get("hash_punto")}
    ses.update({"servidor": SERVIDOR_ID, "latido": ahora.isoformat(timespec="seconds"), "cerrado": False,
                "perfil": perfil, "pid_proceso": os.getpid()})
    p = _punto(proy)
    if p:
        ses["hash_punto"] = p["hash"]
    _escribir(_ruta_sesion(proy), ses)
    if activo and previo and not nueva:
        try:
            dt = (ahora - _dt.datetime.fromisoformat(previo)).total_seconds()
        except ValueError:
            dt = 0
        if 0 < dt <= 75:
            sumar_metrica(proy, "tiempo_activo_s", dt)
    if nueva:
        sumar_metrica(proy, "sesiones", 1)
    return {"ok": True, "punto": p["archivo"] if p else None, "servidor": SERVIDOR_ID}


def sumar_metrica(proy, clave: str, v: float) -> None:
    m = _leer(_ruta_metricas(proy), {})
    m[clave] = round(float(m.get(clave) or 0) + v, 1)
    _escribir(_ruta_metricas(proy), m)


def metricas(proy) -> dict:
    return _leer(_ruta_metricas(proy), {})


def guardar_metricas(proy, cambios: dict) -> dict:
    m = metricas(proy)
    m.update(cambios)
    _escribir(_ruta_metricas(proy), m)
    return m


def cerrar(proy, sesion: str | None = None) -> None:
    ses = _leer(_ruta_sesion(proy), {})
    if ses and (sesion is None or ses.get("sesion") == sesion):
        ses["cerrado"] = True
        ses["cierre"] = _ahora().isoformat(timespec="seconds")
        _escribir(_ruta_sesion(proy), ses)


def _tarea_interrumpida(proy, ocupado: bool) -> dict | None:
    if ocupado:
        return None
    e = _leer(proy.ruta("estado.json"), {})
    if e and e.get("inicio") and not e.get("fin"):
        return {"tarea": e.get("tarea"), "inicio": e.get("inicio"),
                "recuperable": os.path.isfile(proy.ruta("ia", "recuperable.json"))}
    return None


def pendientes(proyectos: list, ocupados: set | None = None) -> list[dict]:
    """proyectos: lista de Proyecto. Devuelve los que necesitan recuperación."""
    ocupados = ocupados or set()
    out = []
    for proy in proyectos:
        ses = _leer(_ruta_sesion(proy), {})
        caida = False
        if ses and not ses.get("cerrado", True) and not ses.get("descartado_sesion") == ses.get("sesion"):
            try:
                viejo = (_ahora() - _dt.datetime.fromisoformat(ses.get("latido"))).total_seconds() > LATIDO_VIEJO
            except (TypeError, ValueError):
                viejo = True
            caida = ses.get("servidor") != SERVIDOR_ID or viejo
        tarea = _tarea_interrumpida(proy, proy.id in ocupados)
        if not caida and not tarea:
            continue
        act = next((v for v in proy.historial() if v.get("actual")), None)
        out.append({"id": proy.id, "nombre": proy.meta.get("nombre") or proy.id, "cierre_inesperado": caida,
                    "ultimo_latido": ses.get("latido"), "abierto": ses.get("abierto"), "perfil": ses.get("perfil"),
                    "puntos": puntos(proy)[:8], "version_actual": act and {"n": act["n"], "ts": act.get("ts"),
                                                                           "accion": act.get("accion")},
                    "tarea_interrumpida": tarea})
    return out


def restaurar(proy, archivo: str, perfil: str | None = None) -> dict:
    """Vuelve al punto de autoguardado `archivo` como una versión NUEVA (la actual queda en el historial)."""
    if not _RE_PUNTO.fullmatch(archivo or ""):
        raise ValueError("Punto de autoguardado no válido")
    r = proy.ruta("autoguardado", archivo)
    plan = _leer(r, None)
    if not isinstance(plan, dict) or not plan.get("timeline"):
        raise ValueError("Ese punto de autoguardado no tiene un plan válido")
    hora = archivo[14:16] + ":" + archivo[16:18]
    info = proy.guardar_version(plan, "recuperado", desc=f"Recuperado del autoguardado de las {hora}", perfil=perfil)
    cerrar(proy)   # la tarea que quedó a medias sigue disponible para «Retomar»
    return info


def descartar(proy) -> None:
    """Quita el aviso: cierra la sesión colgada y marca como interrumpida la tarea que quedó a medias."""
    ses = _leer(_ruta_sesion(proy), {})
    if ses:
        ses["cerrado"] = True
        ses["descartado_sesion"] = ses.get("sesion")
        _escribir(_ruta_sesion(proy), ses)
    e = _leer(proy.ruta("estado.json"), {})
    if e and e.get("inicio") and not e.get("fin"):
        e["fin"] = _ahora().isoformat(timespec="seconds")
        e["ok"] = False
        e["error"] = "Interrumpida por un cierre inesperado de la app"
        for p in e.get("pasos") or []:
            if p.get("estado") == "en_curso":
                p["estado"] = "error"
        proy.guardar_estado(e)
