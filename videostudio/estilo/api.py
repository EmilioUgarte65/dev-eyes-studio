# -*- coding: utf-8 -*-
"""Endpoints /api/estilo (Ajustes › Mi estilo). Contrato en docs/estilo.md."""
from __future__ import annotations

import os
import tempfile
import uuid

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel

from . import perfil as E

router = APIRouter()


class Evento(BaseModel):
    evento: str
    datos: dict | None = None


class Cambios(BaseModel):
    cambios: dict


class Pausa(BaseModel):
    pausado: bool = True


class Olvido(BaseModel):
    contador: str
    clave: str


class Semilla(BaseModel):
    semilla: str = "promos_epicas"
    perfil: str | None = None      # None = el perfil activo
    forzar: bool = False


def _vista() -> dict:
    d = E.cargar()
    return {"aprendizaje": d.get("aprendizaje", True), "resumen": E.resumen(d), "manual": d.get("manual", {}),
            "contadores": d["c"], "eventos": d["eventos"], "recientes": d["recientes"][:15],
            "para_ia": E.resumen_para_ia(), "defaults": E.defaults_plantilla(), "ruta": E.ruta(),
            "editables": list(E.MANUAL), "actualizado": d.get("actualizado"), "semillas": d.get("semillas", {})}


@router.get("/api/estilo")
def estilo_ver():
    return _vista()


@router.get("/api/estilo/para_ia", response_class=PlainTextResponse)
def estilo_para_ia(corto: bool = False):
    return E.resumen_para_ia(corto=corto)


@router.get("/api/estilo/defaults")
def estilo_defaults():
    return E.defaults_plantilla()


@router.post("/api/estilo/registrar")
def estilo_registrar(e: Evento):
    return {"registrado": E.registrar(e.evento, e.datos or {})}


@router.post("/api/estilo/manual")
def estilo_manual(c: Cambios):
    try:
        E.editar(c.cambios)
    except ValueError as ex:
        raise HTTPException(400, str(ex))
    return _vista()


@router.post("/api/estilo/olvidar")
def estilo_olvidar(o: Olvido):
    E.olvidar(o.contador, o.clave)
    return _vista()


@router.post("/api/estilo/pausar")
def estilo_pausar(p: Pausa):
    E.pausar(p.pausado)
    return _vista()


@router.get("/api/estilo/semillas")
def estilo_semillas():
    """Semillas de gustos disponibles (estilo/semillas/*.json)."""
    return {"semillas": E.semillas()}


@router.post("/api/estilo/sembrar")
def estilo_sembrar(s: Semilla):
    """Siembra una semilla de gustos sin pisar lo que el perfil ya tiene (idempotente). Docs: docs/estilo.md §6."""
    try:
        res = E.sembrar(s.perfil, s.semilla, forzar=s.forzar)
    except (ValueError, OSError) as ex:
        raise HTTPException(400, f"No se pudo sembrar: {ex}")
    return {**_vista(), "sembrado": res}


@router.post("/api/estilo/borrar")
def estilo_borrar():
    E.borrar()
    return _vista()


@router.get("/api/estilo/exportar")
def estilo_exportar():
    ruta = os.path.join(tempfile.gettempdir(), f"estilo_{uuid.uuid4().hex[:6]}.json")
    E.exportar(ruta)
    return FileResponse(ruta, filename="mi_estilo.deveyes-estilo.json", media_type="application/json")


@router.post("/api/estilo/importar")
async def estilo_importar(archivo: UploadFile = File(...), mezclar: bool = False):
    ruta = os.path.join(tempfile.gettempdir(), f"estilo_imp_{uuid.uuid4().hex[:6]}.json")
    with open(ruta, "wb") as fh:
        fh.write(await archivo.read())
    try:
        E.importar(ruta, mezclar)
    except (ValueError, OSError) as ex:
        raise HTTPException(400, str(ex))
    finally:
        os.remove(ruta)
    return _vista()
