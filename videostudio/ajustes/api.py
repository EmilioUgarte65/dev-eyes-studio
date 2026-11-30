# -*- coding: utf-8 -*-
"""Endpoints /api/ajustes/* (pantalla Ajustes y asistente de Claude Code CLI)."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from . import claude_cli, config, dependencias, sistema, tareas, uso

router = APIRouter(prefix="/api/ajustes")


class Instalar(BaseModel):
    accion: str
    confirmado: bool = False


class Terminal(BaseModel):
    modo: str = "login"


class Probar(BaseModel):
    ruta: str | None = None
    modelo: str | None = None


class Token(BaseModel):
    token: str


@router.get("")
def leer():
    return {"config": config.cargar(), "opciones": config.OPCIONES, "ruta": config.ruta(),
            "requieren_reinicio": config.REQUIEREN_REINICIO}


@router.put("")
def guardar(cambios: dict):
    try:
        return {"config": config.guardar(cambios)}
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.get("/dependencias")
def deps(rapido: bool = False):
    sistema.refrescar_path()
    return {"dependencias": dependencias.todas(rapido=rapido)}


@router.get("/primer-arranque")
def primer_arranque():
    faltan = dependencias.criticos_faltantes()
    return {"faltan": [{"id": d["id"], "nombre": d["nombre"], "detalle": d["detalle"]} for d in faltan],
            "bienvenida_vista": config.valor("bienvenida_vista")}


@router.get("/acciones")
def acciones():
    return {k: {"titulo": v["titulo"], "comando": v["mostrar"], "nota": v.get("nota", ""), "disponible": bool(v["argv"])}
            for k, v in tareas.acciones().items()}


@router.post("/instalar")
def instalar(d: Instalar):
    if not d.confirmado:
        raise HTTPException(400, "Falta confirmar la instalación.")
    try:
        return tareas.iniciar(d.accion).vista()
    except KeyError as e:
        raise HTTPException(404, str(e))
    except (ValueError, RuntimeError) as e:
        raise HTTPException(409, str(e))


@router.get("/tareas/{tid}")
def tarea(tid: str, desde: int = 0):
    try:
        return tareas.obtener(tid).vista(desde)
    except KeyError:
        raise HTTPException(404, "No existe esa instalación")


@router.post("/tareas/{tid}/cancelar")
def cancelar(tid: str):
    try:
        tareas.obtener(tid).cancelar()
    except KeyError:
        raise HTTPException(404, "No existe esa instalación")
    return {"ok": True}


@router.get("/claude")
def claude():
    sistema.refrescar_path()
    return claude_cli.estado()


@router.post("/claude/terminal")
def terminal(d: Terminal):
    try:
        claude_cli.abrir_terminal(d.modo)
    except (FileNotFoundError, ValueError) as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


@router.post("/claude/probar")
def probar(d: Probar | None = None):
    d = d or Probar()
    return claude_cli.probar(d.ruta or None, d.modelo or None)


@router.post("/claude/token")
def guardar_token(d: Token):
    try:
        ruta = sistema.guardar_token(d.token)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True, "ruta": ruta}


@router.delete("/claude/token")
def borrar_token():
    return {"ok": sistema.borrar_token()}


@router.get("/uso")
def uso_claude(dias: int = 30):
    from videostudio.brain import ruta_log
    from videostudio.pipeline.proyecto import Proyecto
    proys = []
    for p in Proyecto.listar():
        try:
            proys.append((p["id"], p["nombre"], Proyecto(p["carpeta"]).historial()))
        except Exception:
            continue
    r = uso.resumen(uso.leer_log(ruta_log()), proys, dias)
    r["log"] = ruta_log()
    return r
