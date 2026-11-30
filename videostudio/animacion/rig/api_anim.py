# -*- coding: utf-8 -*-
"""API de la biblioteca de animaciones (clips de-anim). Se monta dentro de /api/rig (ver api.py) ANTES de las
rutas /api/rig/{id}, así que queda en /api/rig/animaciones. Contrato completo: docs/rigging.md §9.

  GET    /api/rig/animaciones?rig=&tipo_rig=&etiqueta=&q=&proyecto=   lista compatible con el rig
  POST   /api/rig/animaciones                  {clip, proyecto?} → guarda con id libre
  POST   /api/rig/animaciones/validar          {clip} → {clip, errores, avisos}
  POST   /api/rig/animaciones/combinar         {spec, proyecto?, guardar?} → {clip, avisos}
  POST   /api/rig/animaciones/ia               {texto, duracion?, modelo?} → {clip, avisos, uso, costo_usd}
  POST   /api/rig/animaciones/mocap            multipart archivo|ruta + raiz, bucle, desde, hasta… → {tarea}
  GET    /api/rig/animaciones/tareas/{tid}     {estado, progreso, mensaje, resultado: {clip, informe}}
  GET    /api/rig/animaciones/{id}?proyecto=   clip (+ ambito, ruta)
  GET    /api/rig/animaciones/{id}/preview.gif|png
  PUT    /api/rig/animaciones/{id}?proyecto=   guarda (valida y recorta a límites articulares)
  POST   /api/rig/animaciones/{id}/duplicar    {nuevo_id?, nombre?, proyecto?, destino_proyecto?}
  POST   /api/rig/animaciones/{id}/renombrar   {nuevo_id?, nombre?, proyecto?}
  DELETE /api/rig/animaciones/{id}?proyecto=&forzar=
"""
from __future__ import annotations

import asyncio
import json
import os
import tempfile
import threading
import time
import uuid

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse

from . import clips as C
from . import construir

router = APIRouter(prefix="/animaciones", tags=["animaciones"])
_TAREAS: dict = {}


def _err(e: Exception) -> HTTPException:
    if isinstance(e, HTTPException):
        return e
    if isinstance(e, FileNotFoundError):
        return HTTPException(404, str(e))
    if isinstance(e, FileExistsError):
        return HTTPException(409, str(e))
    return HTTPException(422 if isinstance(e, ValueError) else 500, str(e))


def _tipo_de_rig(rid: str) -> str | None:
    base = os.environ.get("DEVEYES_RIGS") or construir.DIR_RIGS
    ruta = os.path.join(base, rid, "rig.json")
    if not os.path.isfile(ruta) or ".." in rid:
        return None
    with open(ruta, encoding="utf-8") as fh:
        return json.load(fh).get("tipo")


def _resumen(c: dict, pid: str | None) -> dict:
    return C.resumen(c, "proyecto" if pid else "global", C.ruta_clip(c["id"], pid), pid)


@router.get("")
def listar(rig: str | None = None, tipo_rig: str | None = None, etiqueta: str | None = None, q: str | None = None,
           proyecto: str | None = None):
    """[{id, nombre, etiquetas, duracion, bucle, preview_url, tipo_rig, ambito, ruta, url, …}]."""
    tipo = _tipo_de_rig(rig) if rig else None
    if tipo_rig and not tipo:
        tipo = {"cadena": "objeto", "cualquiera": "objeto"}.get(tipo_rig, tipo_rig)
    return C.listar(proyecto, tipo, etiqueta, q)


@router.post("")
async def crear(request: Request):
    b = await request.json()
    clip, pid = b.get("clip") or {}, b.get("proyecto")
    clip.pop("predeterminada", None)  # lo que guarda el usuario nunca es predeterminado
    try:
        clip["id"] = C.id_libre(clip.get("id") or clip.get("nombre") or "animacion", pid)
        c, avisos = C.guardar(clip, pid)
    except Exception as e:
        raise _err(e)
    return {"animacion": _resumen(c, pid), "avisos": avisos}


@router.post("/validar")
async def validar(request: Request):
    clip, errores, avisos = C.validar((await request.json()).get("clip"))
    return {"clip": clip, "errores": errores, "avisos": avisos}


@router.post("/combinar")
async def combinar(request: Request):
    b = await request.json()
    pid = b.get("proyecto")
    try:
        clip = C.combinar(b.get("spec") or {}, lambda i: C.leer(i, pid)[0])
        clip, errores, avisos = C.validar(clip)
        if errores:
            raise ValueError("; ".join(errores))
        if b.get("guardar"):
            clip["id"] = C.id_libre(clip.get("id") or "combinada", pid)
            clip, av = C.guardar(clip, pid)
            avisos += av
    except Exception as e:
        raise _err(e)
    return {"clip": clip, "avisos": avisos}


@router.post("/ia")
async def ia(request: Request):
    from . import ia_anim
    b = await request.json()
    try:
        return await asyncio.to_thread(ia_anim.generar, b.get("texto", ""), b.get("duracion"), None, b.get("modelo"))
    except ValueError as e:
        raise HTTPException(422, str(e))
    except Exception as e:  # ErrorClaude: mensaje en español
        raise HTTPException(502, f"No se pudo generar con IA: {e}")


@router.post("/mocap")
def mocap(archivo: UploadFile | None = File(None), ruta: str | None = Form(None), nombre: str | None = Form(None),
          raiz: str = Form("fija"), bucle: bool = Form(False), desde: float = Form(0.0), hasta: float | None = Form(None),
          suavizado: float = Form(1.5), umbral: float = Form(0.3), proyecto: str | None = Form(None),
          guardar: bool = Form(False)):
    tmp = None
    if archivo is not None:
        ext = os.path.splitext(archivo.filename or "v.mp4")[1] or ".mp4"
        fd, tmp = tempfile.mkstemp(prefix="deveyes_mocap_", suffix=ext)
        with os.fdopen(fd, "wb") as fh:
            fh.write(archivo.file.read())
        video = tmp
        nombre = nombre or os.path.splitext(archivo.filename or "captura")[0]
    elif ruta:
        if not os.path.isfile(ruta):
            raise HTTPException(404, f"No existe {ruta}")
        video = ruta
    else:
        raise HTTPException(400, "manda 'archivo' o 'ruta'")
    if raiz not in ("fija", "libre"):
        raise HTTPException(400, "raiz: fija | libre")
    tid = uuid.uuid4().hex[:12]
    T = _TAREAS[tid] = {"id": tid, "estado": "en_curso", "progreso": 0.0, "mensaje": "Preparando…",
                        "inicio": time.time(), "resultado": None, "error": None}

    def correr():
        from . import mocap as M
        try:
            def prog(f, m):
                T["progreso"], T["mensaje"] = round(float(f), 3), m
            cid = C.slug(nombre or "captura")
            clip, info = M.capturar(video, cid, nombre or "Captura", progreso=prog, raiz=raiz, bucle=bucle,
                                    desde=desde, hasta=hasta, suavizado=suavizado, umbral=umbral)
            clip, _, avisos = C.validar(clip)
            if guardar:
                clip["id"] = C.id_libre(cid, proyecto)
                clip, av = C.guardar(clip, proyecto)
                avisos += av
            T.update(estado="listo", progreso=1.0, mensaje="Listo", resultado={"clip": clip, "informe": info, "avisos": avisos})
        except Exception as e:
            T.update(estado="error", error=str(e), mensaje=str(e))
        finally:
            T["duracion_s"] = round(time.time() - T["inicio"], 2)
            if tmp:
                try:
                    os.remove(tmp)
                except OSError:
                    pass

    threading.Thread(target=correr, daemon=True).start()
    return {"tarea": tid, "estado_url": f"/api/rig/animaciones/tareas/{tid}"}


@router.get("/tareas/{tid}")
def tarea(tid: str):
    T = _TAREAS.get(tid)
    if not T:
        raise HTTPException(404, "tarea desconocida")
    return T


@router.get("/{cid}")
def leer(cid: str, proyecto: str | None = None):
    try:
        c, amb, r = C.leer(cid, proyecto)
    except Exception as e:
        raise _err(e)
    return c | {"ambito": amb, "ruta": r.replace("\\", "/")}


@router.get("/{cid}/preview.{ext}")
def preview(cid: str, ext: str, proyecto: str | None = None):
    if ext not in ("gif", "png"):
        raise HTTPException(404, "no existe")
    try:
        _, _, r = C.leer(cid, proyecto)
    except Exception as e:
        raise _err(e)
    f = r[: -len(C.EXT)] + "." + ext
    if not os.path.isfile(f):
        raise HTTPException(404, "sin vista previa")
    return FileResponse(f, media_type="image/" + ext, headers={"Cache-Control": "no-cache"})


@router.put("/{cid}")
async def guardar(cid: str, request: Request, proyecto: str | None = None):
    if not C.id_valido(cid):
        raise HTTPException(400, "id inválido (a-z, 0-9, _ y -)")
    clip = await request.json()
    clip["id"] = cid
    try:
        c, avisos = C.guardar(clip, proyecto)
    except Exception as e:
        raise _err(e)
    return {"animacion": _resumen(c, proyecto), "avisos": avisos}


@router.post("/{cid}/duplicar")
async def duplicar(cid: str, request: Request):
    b = (await request.json()) if await request.body() else {}
    try:
        c = C.duplicar(cid, b.get("nuevo_id"), b.get("nombre"), b.get("proyecto"), b.get("destino_proyecto"))
    except Exception as e:
        raise _err(e)
    return _resumen(c, b.get("destino_proyecto", b.get("proyecto")))


@router.post("/{cid}/renombrar")
async def renombrar(cid: str, request: Request):
    b = await request.json()
    try:
        c = C.renombrar(cid, b.get("nuevo_id"), b.get("nombre"), b.get("proyecto"))
    except Exception as e:
        raise _err(e)
    return _resumen(c, b.get("proyecto"))


@router.delete("/{cid}")
def borrar(cid: str, proyecto: str | None = None, forzar: bool = False):
    try:
        c, amb, _ = C.leer(cid, proyecto)
        if c.get("predeterminada") and amb == "global" and not forzar:
            raise HTTPException(409, "Es una animación predeterminada: duplícala para editarla (o usa forzar=1)")
        C.borrar(cid, proyecto if amb == "proyecto" else None)
    except Exception as e:
        raise _err(e)
    return {"borrada": cid}
