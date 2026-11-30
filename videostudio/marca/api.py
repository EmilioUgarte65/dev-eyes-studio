# -*- coding: utf-8 -*-
"""Endpoints del kit de marca y de las plantillas de proyecto (docs/marca.md §5)."""
from __future__ import annotations

import os
import shutil
import tempfile

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import kit, plantillas

router = APIRouter()


def _amb(ambito: str) -> str:
    if ambito not in kit.AMBITOS:
        raise HTTPException(404, "Ámbito no válido (perfil o empresa)")
    return ambito


@router.get("/api/marca")
def leer():
    act = kit.kit_actual()
    return {"origen": kit.origen_preferido(), "perfil": kit.leer("perfil"), "empresa": kit.leer("empresa"),
            "activo": act and act["origen"], "para_ia": kit.resumen_para_ia(act), "tipos": {k: list(v) for k, v in kit.TIPOS.items()},
            "posiciones": list(kit.POSICIONES_MARCA_AGUA)}


@router.put("/api/marca/origen")
def origen(d: dict):
    try:
        return {"origen": kit.poner_origen(str(d.get("origen")))}
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.put("/api/marca/{ambito}")
def editar(ambito: str, cambios: dict):
    try:
        return kit.editar(_amb(ambito), cambios)
    except (ValueError, TypeError) as e:
        raise HTTPException(400, str(e))


@router.post("/api/marca/{ambito}/archivo")
async def subir(ambito: str, tipo: str = Form(...), archivo: UploadFile = File(...)):
    _amb(ambito)
    d = tempfile.mkdtemp(prefix="marca_")
    r = os.path.join(d, os.path.basename(archivo.filename or "archivo"))
    with open(r, "wb") as fh:
        while True:
            b = await archivo.read(1024 * 1024)
            if not b:
                break
            fh.write(b)
    try:
        return kit.agregar_archivo(ambito, tipo, r, archivo.filename)
    except (ValueError, FileNotFoundError) as e:
        raise HTTPException(400, str(e))
    finally:
        shutil.rmtree(d, ignore_errors=True)


class PorRuta(BaseModel):
    tipo: str
    ruta: str


@router.post("/api/marca/{ambito}/archivo_ruta")
def por_ruta(ambito: str, d: PorRuta):
    try:
        return kit.agregar_archivo(_amb(ambito), d.tipo, d.ruta.strip().strip('"'))
    except (ValueError, FileNotFoundError) as e:
        raise HTTPException(400, str(e))


@router.delete("/api/marca/{ambito}/archivo")
def quitar(ambito: str, tipo: str, archivo: str):
    try:
        return kit.quitar_archivo(_amb(ambito), tipo, archivo)
    except KeyError:
        raise HTTPException(404, "No existe ese archivo en el kit")
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.get("/api/marca/{ambito}/archivo/{nombre}")
def archivo(ambito: str, nombre: str):
    try:
        return FileResponse(kit.ruta_archivo(_amb(ambito), nombre), headers={"Cache-Control": "no-cache"})
    except FileNotFoundError:
        raise HTTPException(404, "No existe")


# ====================================================================== plantillas
def _proy(pid: str):
    from videostudio.colab.api import _proy as p
    return p(pid)


@router.get("/api/plantillas")
def listar():
    return {"plantillas": plantillas.listar()}


@router.delete("/api/plantillas/{pid}")
def borrar(pid: str):
    try:
        plantillas.borrar(pid)
    except KeyError:
        raise HTTPException(404, "No existe la plantilla")
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


class DesdePlantilla(BaseModel):
    nombre: str = Field("", max_length=120)


@router.post("/api/plantillas/{plid}/proyecto")
def crear_desde(plid: str, d: DesdePlantilla):
    from videostudio.pipeline import proyecto as pp
    try:
        pl = plantillas.obtener(plid)
    except KeyError:
        raise HTTPException(404, "No existe la plantilla")
    nombre = (d.nombre or pl.get("nombre") or "Proyecto").strip()
    base, n = nombre, 2
    while os.path.exists(os.path.join(pp.PROYECTOS_DEFECTO, pp.slug(nombre))):
        nombre, n = f"{base} {n}", n + 1
    p = pp.Proyecto.crear(nombre, os.path.join(pp.PROYECTOS_DEFECTO, pp.slug(nombre)))
    cambios = kit.aplicar_a_proyecto(p)
    st = plantillas.aplicar_a_proyecto(p, plid)
    try:
        from videostudio.colab import historial
        historial.registrar(p.carpeta, "creó el proyecto desde la plantilla", pl.get("nombre"))
    except Exception:
        pass
    return {**p.resumen(), "plantilla": st, "marca": cambios}


@router.get("/api/proyectos/{pid}/plantilla")
def estado(pid: str):
    return {"plantilla": plantillas.estado(_proy(pid))}


class Hueco(BaseModel):
    hueco: str
    ruta: str | None = None


@router.put("/api/proyectos/{pid}/plantilla/hueco")
def hueco(pid: str, d: Hueco):
    try:
        return plantillas.rellenar(_proy(pid), d.hueco, d.ruta)
    except KeyError as e:
        raise HTTPException(404, str(e))
    except (ValueError, FileNotFoundError) as e:
        raise HTTPException(400, str(e))


@router.post("/api/proyectos/{pid}/plantilla/hueco_subir")
async def hueco_subir(pid: str, hueco: str = Form(...), archivo: UploadFile = File(...)):
    p = _proy(pid)
    os.makedirs(p.ruta("media"), exist_ok=True)
    nombre = os.path.basename(archivo.filename or "archivo")
    destino = p.ruta("media", nombre)
    base, ext = os.path.splitext(nombre)
    i = 2
    while os.path.exists(destino):
        destino, i = p.ruta("media", f"{base}_{i}{ext}"), i + 1
    with open(destino, "wb") as fh:
        while True:
            b = await archivo.read(1024 * 1024)
            if not b:
                break
            fh.write(b)
    try:
        return plantillas.rellenar(p, hueco, destino)
    except (KeyError, ValueError) as e:
        os.remove(destino)
        raise HTTPException(400, str(e))


class Textos(BaseModel):
    textos: dict


@router.put("/api/proyectos/{pid}/plantilla/textos")
def textos(pid: str, d: Textos):
    try:
        return plantillas.poner_textos(_proy(pid), d.textos)
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.post("/api/proyectos/{pid}/plantilla/armar")
def armar(pid: str, preview: bool = True):
    from videostudio import perfiles
    from videostudio.app import server
    p = _proy(pid)
    if server._ocupado(pid):
        raise HTTPException(409, "Espera a que termine la tarea en curso")
    try:
        r = plantillas.armar(p, perfiles.id_actual())
    except ValueError as e:
        raise HTTPException(400, str(e))
    try:
        from videostudio.colab import historial
        historial.registrar(p.carpeta, "armó el video con la plantilla", f"{r['duracion']} s")
    except Exception:
        pass
    if preview:
        server._lanzar(pid, p, "preview", {})
    return {**r, "preview": preview}


class GuardarPlantilla(BaseModel):
    nombre: str = Field(..., max_length=60)
    ambito: str = "perfil"
    desde: float | None = None
    hasta: float | None = None
    descripcion: str = Field("", max_length=200)


@router.post("/api/proyectos/{pid}/guardar_plantilla")
def guardar_plantilla(pid: str, d: GuardarPlantilla):
    p = _proy(pid)
    plan = p.plan()
    if not plan:
        raise HTTPException(400, "El proyecto aún no tiene video")
    try:
        r = plantillas.guardar_desde_plan(plan, d.nombre, d.ambito, d.desde, d.hasta, d.descripcion, p.medios())
    except ValueError as e:
        raise HTTPException(400, str(e))
    try:
        from videostudio.colab import historial
        historial.registrar(p.carpeta, "guardó una plantilla", r["nombre"])
    except Exception:
        pass
    return r
