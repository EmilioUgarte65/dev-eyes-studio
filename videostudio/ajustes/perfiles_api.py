# -*- coding: utf-8 -*-
"""Endpoints /api/perfiles/* (pantalla de selección, crear/editar/borrar, preferencias) y /api/metricas
(docs/perfiles.md §6)."""
from __future__ import annotations

import os

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from videostudio import perfiles

router = APIRouter()


class NuevoPerfil(BaseModel):
    nombre: str = Field(..., max_length=40)
    color: str | None = None
    avatar: str | None = Field(None, max_length=8)
    pin: str | None = Field(None, max_length=8)
    carpeta_proyectos: str | None = None


class Editar(BaseModel):
    cambios: dict
    pin_actual: str | None = None


class Activar(BaseModel):
    pin: str | None = None


class Borrar(BaseModel):
    confirmar: str
    conservar_proyectos: bool = True
    pin: str | None = None


def _ocupado() -> bool:
    try:
        from videostudio.app import server
        return any(t.is_alive() for t in server._tareas.values())
    except Exception:
        return False


@router.get("/api/perfiles")
def estado():
    return perfiles.estado_seleccion()


@router.get("/api/perfiles/actual")
def actual():
    p = perfiles.perfil_actual()
    return {**p, "prefs": perfiles.prefs(), "ajustes": perfiles.ajustes(), "empresa": perfiles.dir_empresa()}


@router.post("/api/perfiles")
def crear(d: NuevoPerfil):
    try:
        return perfiles.crear(d.nombre, d.color, d.avatar, d.pin, d.carpeta_proyectos)
    except ValueError as e:
        raise HTTPException(400, str(e))


class Empresa(BaseModel):
    carpeta: str = ""


@router.put("/api/perfiles/empresa")
def empresa(d: Empresa):
    c = d.carpeta.strip().strip('"')
    if c and not os.path.isabs(c):
        raise HTTPException(400, "La carpeta de empresa debe ser una ruta completa (p. ej. \\\\servidor\\Videos)")
    perfiles._guardar_general({"empresa": c or None})
    return {"empresa": perfiles.dir_empresa()}


@router.put("/api/perfiles/{pid}")
def editar(pid: str, d: Editar):
    try:
        return perfiles.editar(pid, d.cambios, d.pin_actual)
    except KeyError:
        raise HTTPException(404, "No existe ese perfil")
    except PermissionError as e:
        raise HTTPException(403, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.post("/api/perfiles/{pid}/activar")
def activar(pid: str, d: Activar | None = None):
    d = d or Activar()
    if pid != perfiles.id_actual() and _ocupado():
        raise HTTPException(409, "Hay una tarea trabajando (render, IA…). Espera a que termine para cambiar de perfil.")
    try:
        p = perfiles.activar(pid, d.pin)
    except KeyError:
        raise HTTPException(404, "No existe ese perfil")
    except PermissionError as e:
        raise HTTPException(403, str(e))
    return p


@router.post("/api/perfiles/{pid}/borrar")
def borrar(pid: str, d: Borrar):
    p = perfiles.leer(pid)
    if d.confirmar.strip().lower() != p["nombre"].lower():
        raise HTTPException(400, "Escribe el nombre del perfil para confirmar")
    if _ocupado():
        raise HTTPException(409, "Espera a que terminen las tareas en curso")
    try:
        return perfiles.borrar(pid, d.conservar_proyectos, d.pin)
    except KeyError:
        raise HTTPException(404, "No existe ese perfil")
    except PermissionError as e:
        raise HTTPException(403, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.get("/api/perfiles/actual/prefs")
def prefs():
    return perfiles.prefs()


@router.put("/api/perfiles/actual/prefs")
def guardar_prefs(cambios: dict):
    try:
        return perfiles.guardar_prefs(cambios)
    except ValueError as e:
        raise HTTPException(400, str(e))


class Reciente(BaseModel):
    tipo: str = Field(..., max_length=30)
    valor: str = Field(..., max_length=300)


@router.post("/api/perfiles/actual/reciente")
def reciente(d: Reciente):
    return {"recientes": perfiles.registrar_reciente(d.tipo, d.valor)}


@router.post("/api/perfiles/respaldo")
def respaldo():
    return {"ruta": perfiles.respaldar("manual")}


@router.get("/api/metricas")
def metricas(todos: bool = True):
    from videostudio.ajustes import metricas as m
    from videostudio.pipeline import proyecto as pp
    return {**m.panel(pp.PROYECTOS_DEFECTO, todos), "perfil": perfiles.perfil_actual()["id"]}
