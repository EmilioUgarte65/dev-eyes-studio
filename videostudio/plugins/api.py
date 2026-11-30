# -*- coding: utf-8 -*-
"""Endpoints /api/plugins (se monta en app/server.py). Contrato en docs/plugins.md §8."""
from __future__ import annotations

import os
import re
import tempfile
import threading
import time
import uuid

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel

from . import biblioteca as bib
from . import motores
from .manifest import PluginError, normalizar, validar_manifest

router = APIRouter()
_TMP = os.path.join(tempfile.gettempdir(), "deveyes_plugins_tmp")
_TRABAJOS: dict = {}
_LOCK = threading.Lock()


def _err(e: Exception, cod: int = 400):
    raise HTTPException(cod, str(e))


def _plugin(ref: str):
    try:
        return bib.cargar(ref)
    except PluginError as e:
        _err(e, 404)


class Codigo(BaseModel):
    manifest: dict
    codigo: str
    valores: dict | None = None
    dur: float | None = None
    origen: str = "personal"


class Config(BaseModel):
    empresa: str | None = None


class Crear(BaseModel):
    descripcion: str
    tipo: str | None = None


class Variante(BaseModel):
    ref: str
    instruccion: str
    como_nuevo: bool = False


class Aceptar(BaseModel):
    manifest: dict | None = None
    codigo: str | None = None
    origen: str = "personal"


# ---------------------------------------------------------------------------------------------- biblioteca
@router.get("/api/plugins")
def plugins_listar(tipo: str | None = None):
    return {"plugins": bib.listar(tipo), "bibliotecas": [{"origen": o, "ruta": r} for o, r in bib.raices()],
            "libplacebo": motores.libplacebo_disponible()}


@router.get("/api/plugins/config")
def plugins_config():
    return {"empresa": bib.config().get("empresa", ""), "personal": bib.dir_personal(), "incluida": bib.INCLUIDA}


@router.post("/api/plugins/config")
def plugins_config_guardar(c: Config):
    try:
        return bib.guardar_config({"empresa": c.empresa or ""})
    except PluginError as e:
        _err(e)


@router.get("/api/plugins/catalogo_llm", response_class=PlainTextResponse)
def plugins_catalogo_llm():
    from . import catalogo_llm
    return catalogo_llm()


@router.get("/api/plugins/muestras/{nombre}")
def plugins_muestra(nombre: str):
    if nombre not in ("a.mp4", "b.mp4"):
        raise HTTPException(404, "no")
    return FileResponse(os.path.join(bib.MUESTRAS, nombre), media_type="video/mp4")


# ---------------------------------------------------------------------------------------------- código a mano
@router.post("/api/plugins/validar")
def plugins_validar(c: Codigo):
    errs = validar_manifest(c.manifest)
    if not errs:
        try:
            motores.compilar_prueba(normalizar(c.manifest), c.codigo)
        except PluginError as e:
            errs.append(str(e))
    return {"ok": not errs, "errores": errs}


@router.post("/api/plugins/shader_webgl", response_class=PlainTextResponse)
def plugins_shader_webgl_post(c: Codigo):
    return motores.glsl_webgl(normalizar(c.manifest), c.codigo)


@router.post("/api/plugins/worker", response_class=PlainTextResponse)
def plugins_worker_post(c: Codigo):
    from .motor_js import worker_js
    from .sandbox import validar_js
    try:
        validar_js(c.codigo)
    except PluginError as e:
        _err(e)
    return PlainTextResponse(worker_js(c.codigo), media_type="text/javascript")


@router.post("/api/plugins/preview")
def plugins_preview(c: Codigo):
    """Render de muestra (motor real) de un código sin guardar -> {url}. Tarda 2-6 s."""
    from .prueba import render_muestra
    errs = validar_manifest(c.manifest)
    if errs:
        raise HTTPException(400, "; ".join(errs))
    os.makedirs(_TMP, exist_ok=True)
    nombre = f"{uuid.uuid4().hex[:12]}.mp4"
    try:
        info = render_muestra(c.manifest, c.codigo, os.path.join(_TMP, nombre), vals=c.valores or {}, dur=c.dur)
    except PluginError as e:
        _err(e)
    _limpiar_tmp()
    return {**info, "url": f"/api/plugins/tmp/{nombre}"}


@router.get("/api/plugins/tmp/{nombre}")
def plugins_tmp(nombre: str):
    if not re.fullmatch(r"[0-9a-f]{12}\.mp4", nombre) or not os.path.isfile(os.path.join(_TMP, nombre)):
        raise HTTPException(404, "no")
    return FileResponse(os.path.join(_TMP, nombre), media_type="video/mp4")


def _limpiar_tmp():
    lim = time.time() - 3600
    for f in os.listdir(_TMP):
        try:
            if os.path.getmtime(os.path.join(_TMP, f)) < lim:
                os.remove(os.path.join(_TMP, f))
        except OSError:
            pass


@router.post("/api/plugins/guardar")
def plugins_guardar(c: Codigo):
    try:
        pl = bib.guardar(c.manifest, c.codigo, c.origen)
    except PluginError as e:
        _err(e)
    return pl.resumen()


@router.post("/api/plugins/importar")
async def plugins_importar(archivo: UploadFile = File(...), origen: str = "personal"):
    os.makedirs(_TMP, exist_ok=True)
    ruta = os.path.join(_TMP, f"imp_{uuid.uuid4().hex[:8]}.defx")
    with open(ruta, "wb") as fh:
        fh.write(await archivo.read())
    try:
        return {"instalados": [p.resumen() for p in bib.importar(ruta, origen)]}
    except (PluginError, OSError, ValueError) as e:
        _err(e)
    finally:
        try:
            os.remove(ruta)
        except OSError:
            pass


# ---------------------------------------------------------------------------------------------- IA (trabajos)
def _lanzar(fn, *a, **k) -> dict:
    tid = uuid.uuid4().hex[:10]
    t = {"id": tid, "estado": "trabajando", "inicio": time.time(), "resultado": None, "error": None}
    with _LOCK:
        _TRABAJOS[tid] = t

    def run():
        try:
            r = fn(*a, **k)
            t["resultado"] = {kk: v for kk, v in r.items() if kk != "carpeta"}
            if r.get("ok"):
                t["resultado"]["preview_url"] = f"/api/plugins/borradores/{r['borrador']}/preview.mp4"
            t["estado"] = "listo" if r.get("ok") else "error"
            if not r.get("ok"):
                t["error"] = "; ".join(r.get("errores") or ["no se pudo crear"])
        except Exception as e:  # noqa: BLE001
            t["estado"], t["error"] = "error", str(e)[:800]
        t["segundos"] = round(time.time() - t["inicio"], 1)
    threading.Thread(target=run, daemon=True).start()
    return {"trabajo": tid}


@router.post("/api/plugins/ia/crear")
def plugins_ia_crear(c: Crear):
    from .ia import crear
    return _lanzar(crear, c.descripcion, c.tipo)


@router.post("/api/plugins/ia/variante")
def plugins_ia_variante(v: Variante):
    from .ia import variante
    _plugin(v.ref)
    return _lanzar(variante, v.ref, v.instruccion, v.como_nuevo)


@router.get("/api/plugins/trabajos/{tid}")
def plugins_trabajo(tid: str):
    t = _TRABAJOS.get(tid)
    if not t:
        raise HTTPException(404, "trabajo no encontrado")
    return t


@router.get("/api/plugins/borradores/{bid}/{archivo}")
def plugins_borrador_archivo(bid: str, archivo: str):
    from .ia import borrador
    if archivo not in ("preview.mp4", "miniatura.png"):
        raise HTTPException(404, "no")
    try:
        b = borrador(bid)
    except PluginError as e:
        _err(e, 404)
    return FileResponse(os.path.join(b["carpeta"], archivo))


@router.post("/api/plugins/borradores/{bid}/aceptar")
def plugins_borrador_aceptar(bid: str, a: Aceptar):
    from .ia import aceptar
    try:
        return aceptar(bid, a.origen, a.manifest, a.codigo).resumen()
    except PluginError as e:
        _err(e)


@router.post("/api/plugins/borradores/{bid}/descartar")
def plugins_borrador_descartar(bid: str):
    from .ia import descartar
    try:
        descartar(bid)
    except PluginError as e:
        _err(e, 404)
    return {"ok": True}


# ---------------------------------------------------------------------------------------------- un plugin
@router.get("/api/plugins/{ref}")
def plugins_uno(ref: str):
    pl = _plugin(ref)
    return {**pl.resumen(), "manifest": pl.manifest, "codigo": pl.codigo,
            "versiones": [p.version for p in bib.versiones(pl.id)]}


@router.get("/api/plugins/{ref}/archivo/{nombre}")
def plugins_archivo(ref: str, nombre: str):
    pl = _plugin(ref)
    if nombre not in ("preview.mp4", "miniatura.png"):
        raise HTTPException(404, "no")
    p = os.path.join(pl.carpeta, nombre)
    if not os.path.isfile(p):
        raise HTTPException(404, "sin vista previa")
    return FileResponse(p)


@router.get("/api/plugins/{ref}/shader_webgl", response_class=PlainTextResponse)
def plugins_shader_webgl(ref: str):
    pl = _plugin(ref)
    if pl.motor != "glsl":
        raise HTTPException(400, "no es un plugin GLSL")
    return motores.glsl_webgl(pl.manifest, pl.codigo)


@router.get("/api/plugins/{ref}/worker.js")
def plugins_worker(ref: str):
    from .motor_js import worker_js
    pl = _plugin(ref)
    if pl.motor != "js":
        raise HTTPException(400, "no es un plugin JS")
    return PlainTextResponse(worker_js(pl.codigo), media_type="text/javascript",
                             headers={"Content-Security-Policy": "default-src 'none'"})


@router.get("/api/plugins/{ref}/exportar")
def plugins_exportar(ref: str):
    pl = _plugin(ref)
    os.makedirs(_TMP, exist_ok=True)
    ruta = bib.exportar(pl.ref, os.path.join(_TMP, f"{pl.id}@{pl.version}.defx"))
    return FileResponse(ruta, filename=os.path.basename(ruta), media_type="application/zip")


@router.delete("/api/plugins/{ref}")
def plugins_borrar(ref: str, origen: str = "personal"):
    try:
        bib.borrar(ref, origen)
    except PluginError as e:
        _err(e)
    return {"ok": True}
