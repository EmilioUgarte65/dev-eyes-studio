# -*- coding: utf-8 -*-
"""Validación y guardado de las ediciones manuales en el historial del proyecto (plan.history).

- Validación = la misma del pipeline (`pipeline.validar_todo`: motor + análisis) + parámetros de efectos
  (`efectos.validar_plan`). Si el schema del motor todavía no tiene fusionado el fragmento de efectos, se usa una
  copia fusionada temporal (`efectos.esquema.usar_schema_temporal`), igual que hacen los reels de efectos.
- Guardado: la primera edición manual de una sesión del editor crea una versión nueva "edicion" (hija de la
  actual); las siguientes de la misma sesión ACTUALIZAN esa versión (no llenan el historial con cada arrastre).
  Un ajuste de Claude, "Deshacer" del pipeline o volver a otra versión cortan la sesión: la siguiente edición
  manual abre otra versión.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import threading

from videostudio.pipeline import proyecto as _pp
from videostudio.pipeline.proyecto import Proyecto

_lock_schema = threading.Lock()
_schema_listo = False
_cache_val: dict[str, tuple] = {}


def hash_plan(plan: dict | None) -> str:
    if plan is None:
        return ""
    return hashlib.sha1(json.dumps(plan, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def _asegurar_schema():
    """Si el schema del motor no conoce 'efectos', valida con la copia fusionada (solo en este proceso)."""
    global _schema_listo
    with _lock_schema:
        if _schema_listo:
            return
        try:
            from videostudio.efectos.esquema import usar_schema_temporal
            destino = os.path.join(tempfile.gettempdir(), "deveyes_editor", "plan.schema.fusionado.json")
            usar_schema_temporal(destino)
        except Exception:
            pass
        _schema_listo = True


def validar(proy: Proyecto, plan: dict) -> tuple[list[str], list[str]]:
    """(errores, avisos) del plan con el motor, el análisis y el registro de efectos. Con caché por contenido."""
    h = hash_plan(plan)
    k = f"{proy.carpeta}|{h}"
    if k in _cache_val:
        return _cache_val[k]
    _asegurar_schema()
    from videostudio.pipeline.integracion import validar_todo
    errores, avisos = validar_todo(plan, proy.analisis() or {}, proy.cuestionario_para_claude(), proy.carpeta)
    try:
        from videostudio.efectos import validar_plan as validar_fx
        for e in validar_fx(plan):
            if e not in errores:
                errores.append(e)
    except Exception as e:  # el registro de efectos no debe tumbar el editor
        avisos.append(f"no se pudieron validar los efectos: {e}")
    if len(_cache_val) > 200:
        _cache_val.clear()
    _cache_val[k] = (list(errores), list(avisos))
    return list(errores), list(avisos)


def version_actual(proy: Proyecto) -> dict | None:
    idx = proy._indice()
    return next((v for v in idx["versiones"] if v["n"] == idx["actual"]), None)


def guardar(proy: Proyecto, plan: dict, sesion: str, desc: str, validacion: dict | None = None) -> dict:
    """Guarda `plan` como plan actual y en el historial (fusionando las ediciones de la misma sesión)."""
    with _pp._lock:
        act = version_actual(proy)
        if act and act.get("accion") == "edicion" and act.get("sesion") == sesion:
            idx = proy._indice()
            ent = next(v for v in idx["versiones"] if v["n"] == act["n"])
            cambios = list(ent.get("cambios") or [])
            cambios = (cambios + [desc])[-40:]
            n = int(ent.get("n_cambios", 1)) + 1
            ent.update(ts=_pp.ahora(), cambios=cambios, n_cambios=n, resumen=_resumen(n, cambios))
            if validacion is not None:
                ent["validacion"] = validacion
            if hasattr(proy, "actualizar_version"):
                meta = {k: v for k, v in ent.items() if k not in ("n", "archivo", "ts", "padre", "accion")}
                return proy.actualizar_version(act["n"], plan, **meta)
            _pp._escribir(proy.ruta("plan.history", ent["archivo"]), {**ent, "plan": plan})
            _pp._escribir(proy.ruta("plan.json"), plan)
            _pp._escribir(proy.ruta("plan.history", "indice.json"), idx)
            proy._guardar_meta(proy.meta)
            return ent
        info = proy.guardar_version(plan, "edicion", sesion=sesion, instruccion="edición manual",
                                    resumen=_resumen(1, [desc]), cambios=[desc], n_cambios=1,
                                    validacion=validacion or {})
        return info


def _resumen(n: int, cambios: list) -> str:
    ult = ", ".join(dict.fromkeys(reversed(cambios)))[:160]
    return f"{n} cambio(s) en el editor: {ult}"
