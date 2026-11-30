# -*- coding: utf-8 -*-
"""Nunca perder el trabajo de la IA: el plan que devuelve Claude (generar o ajustar) se guarda en cuanto llega, ANTES
de los pasos de la app (normalizar, preparar, gusto, validar, guardar versión, render). Si alguno falla, la tarea
termina «recuperable» y se retoma desde aquí sin volver a llamar a la IA (pasos.ejecutar(..., desde_guardado=True)).

    <proyecto>/ia/recuperable.json        lo necesario para retomar (tarea, fase, plan crudo, cerebro, instrucción…)
    <proyecto>/ia/plan_ia_<fecha>.json    copia con fecha del plan crudo (se guardan las últimas 10)

fase: "plan" (falta todo lo posterior a la IA) o "render" (la versión ya se guardó; solo falta la vista previa).
Al terminar bien la tarea se borra recuperable.json (las copias con fecha se quedan).
"""
from __future__ import annotations

import datetime as _dt
import glob
import json
import os

ARCHIVO = "recuperable.json"
MAX_COPIAS = 10


def _carpeta_ia(proy) -> str:
    d = proy.ruta("ia")
    os.makedirs(d, exist_ok=True)
    return d


def _escribir(ruta: str, d) -> None:
    tmp = ruta + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False)
    os.replace(tmp, ruta)


def guardar_crudo(proy, tarea: str, plan, **meta) -> str:
    """Guarda el plan tal como lo entregó la IA. Devuelve la ruta de la copia con fecha."""
    d = _carpeta_ia(proy)
    fecha = _dt.datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
    copia = os.path.join(d, f"plan_ia_{fecha}.json")
    try:
        _escribir(copia, plan)
    except (OSError, TypeError, ValueError):
        copia = ""
    reg = {"tarea": tarea, "fase": "plan", "fecha": _dt.datetime.now().isoformat(timespec="seconds"),
           "copia": os.path.basename(copia) if copia else None, "plan": plan, **meta}
    try:
        _escribir(os.path.join(d, ARCHIVO), reg)
    except (OSError, TypeError, ValueError):
        pass
    for viejo in sorted(glob.glob(os.path.join(d, "plan_ia_*.json")))[:-MAX_COPIAS]:
        try:
            os.remove(viejo)
        except OSError:
            pass
    return copia


def leer_crudo(proy, tarea: str | None = None) -> dict | None:
    try:
        with open(os.path.join(proy.ruta("ia"), ARCHIVO), encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict) or (tarea and d.get("tarea") != tarea):
        return None
    return d


def exigir_crudo(proy, tarea: str) -> dict:
    d = leer_crudo(proy, tarea)
    if not d or (d.get("fase") != "render" and not isinstance(d.get("plan"), (dict, list, str))):
        raise ValueError("No hay un plan de la IA guardado para retomar. Usa «Intentar de nuevo» para pedirlo otra vez.")
    return d


def actualizar_crudo(proy, **cambios) -> None:
    d = leer_crudo(proy)
    if d is None:
        return
    d.update(cambios)
    try:
        _escribir(os.path.join(proy.ruta("ia"), ARCHIVO), d)
    except OSError:
        pass


def borrar_crudo(proy) -> None:
    try:
        os.remove(os.path.join(proy.ruta("ia"), ARCHIVO))
    except OSError:
        pass


def completar_plan_ia(plan, analisis: dict, cuestionario: dict, schema_path: str) -> dict:
    """Lo determinista que sigue a la respuesta de la IA al GENERAR (igual en el chat y en la llamada suelta):
    normalizar, completar fuentes/música y revisar el schema. Devuelve el plan con "_avisos" si hay."""
    from videostudio.brain.cli_claude import ClaudeRespuestaInvalida, errores_schema
    from videostudio.brain.planificador import cargar_schema, completar_deterministico, revisar_plan
    from .normalizar import normalizar_plan
    plan, avisos_n = normalizar_plan(plan, analisis)
    plan.pop("_cerebro", None)
    plan.pop("_avisos", None)
    plan = completar_deterministico(plan, analisis or {}, cuestionario or {})
    errores = errores_schema(plan, cargar_schema(schema_path))
    if errores:
        raise ClaudeRespuestaInvalida("El plan no cumple el formato tras completarlo:\n- " + "\n- ".join(errores[:15]))
    avisos = [f"normalizado: {a}" for a in avisos_n] + revisar_plan(plan, analisis or {})
    if avisos:
        plan["_avisos"] = avisos
    return plan
