# -*- coding: utf-8 -*-
"""Endpoints de colaboración, revisión, .deproj, autoguardado/recuperación y métricas por proyecto
(docs/colaboracion.md §6)."""
from __future__ import annotations

import os
import tempfile

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import historial, lan, deproj, recuperacion, revision

router = APIRouter()
router.include_router(lan.router("/api/revision", local=True))


def _proy(pid: str):
    from videostudio.pipeline import proyecto as pp
    carpeta = os.path.join(pp.PROYECTOS_DEFECTO, pid)
    if os.sep in pid or "/" in pid or ".." in pid or not os.path.isfile(os.path.join(carpeta, "proyecto.json")):
        raise HTTPException(404, f"No existe el proyecto '{pid}'")
    return pp.Proyecto(carpeta)


def _perfil_id() -> str | None:
    try:
        from videostudio import perfiles
        return perfiles.id_actual()
    except Exception:
        return None


def _ocupados() -> set:
    try:
        from videostudio.app import server
        return {k for k, t in server._tareas.items() if t.is_alive()}
    except Exception:
        return set()


# ====================================================================== latido, cierre y recuperación (J1)
class Latido(BaseModel):
    sesion: str = Field(..., max_length=64)
    activo: bool = True


@router.post("/api/proyectos/{pid}/latido")
def latido(pid: str, d: Latido):
    return recuperacion.latido(_proy(pid), d.sesion, d.activo, _perfil_id())


@router.post("/api/proyectos/{pid}/cerrar")
async def cerrar(pid: str, request: Request):
    sesion = None
    try:   # sendBeacon manda texto plano
        import json
        sesion = (json.loads((await request.body()) or b"{}") or {}).get("sesion")
    except Exception:
        pass
    recuperacion.cerrar(_proy(pid), sesion)
    return {"ok": True}


@router.get("/api/recuperacion")
def pendientes():
    from videostudio.pipeline import proyecto as pp
    proys = []
    for d in pp.Proyecto.listar(pp.PROYECTOS_DEFECTO):
        try:
            proys.append(pp.Proyecto(d["carpeta"]))
        except Exception:
            pass
    return {"pendientes": recuperacion.pendientes(proys, _ocupados()), "servidor": recuperacion.SERVIDOR_ID}


@router.get("/api/proyectos/{pid}/autoguardado")
def puntos(pid: str):
    return {"puntos": recuperacion.puntos(_proy(pid))}


class Recuperar(BaseModel):
    archivo: str


@router.post("/api/proyectos/{pid}/recuperar")
def recuperar(pid: str, d: Recuperar):
    p = _proy(pid)
    if pid in _ocupados():
        raise HTTPException(409, "Espera a que termine la tarea en curso")
    try:
        v = recuperacion.restaurar(p, d.archivo, _perfil_id())
    except ValueError as e:
        raise HTTPException(400, str(e))
    historial.registrar(p.carpeta, "recuperó trabajo", f"autoguardado {d.archivo} → v{v['n']}")
    return {"ok": True, "version": v}


@router.post("/api/proyectos/{pid}/recuperar/descartar")
def descartar(pid: str):
    recuperacion.descartar(_proy(pid))
    return {"ok": True}


@router.post("/api/proyectos/{pid}/recuperar/retomar")
def retomar(pid: str):
    """Vuelve a lanzar la tarea que quedó a medias (generar/ajustar desde el plan guardado de la IA, sin tokens)."""
    from videostudio.app import server
    p = _proy(pid)
    if pid in _ocupados():
        raise HTTPException(409, "Ya hay una tarea en curso")
    t = (recuperacion._tarea_interrumpida(p, False) or {})
    tarea = t.get("tarea")
    if tarea not in ("generar", "ajustar", "preview", "final", "analizar"):
        raise HTTPException(400, "No hay una tarea que retomar")
    kw = {"modelo": server._modelo(None)}
    if tarea in ("generar", "ajustar"):
        if not t.get("recuperable"):
            raise HTTPException(400, "La IA no alcanzó a devolver el plan; vuelve a pedirlo desde el chat")
        kw["desde_guardado"] = True
        if tarea == "ajustar":
            kw["instruccion"] = "(retomado)"
    recuperacion.descartar(p)
    server._lanzar(pid, p, tarea, kw)
    historial.registrar(p.carpeta, "retomó una tarea interrumpida", tarea)
    return {"ok": True, "tarea": tarea}


# ====================================================================== historial (H4)
@router.get("/api/proyectos/{pid}/historial_cambios")
def cambios(pid: str, n: int = 200):
    return {"cambios": historial.leer(_proy(pid).carpeta, min(n, 1000))}


# ====================================================================== versiones, revisión y aprobación (H1-H3)
@router.get("/api/proyectos/{pid}/versiones_video")
def versiones(pid: str):
    return {"versiones": revision.versiones(_proy(pid))}


class NuevaVersion(BaseModel):
    fuente: str = "auto"
    nota: str = Field("", max_length=200)


@router.post("/api/proyectos/{pid}/versiones_video")
def nueva_version(pid: str, d: NuevaVersion | None = None):
    d = d or NuevaVersion()
    p = _proy(pid)
    try:
        v = revision.guardar_version(p, d.fuente if d.fuente in ("auto", "final", "preview") else "auto", d.nota)
    except FileNotFoundError as e:
        raise HTTPException(400, str(e))
    historial.registrar(p.carpeta, "fijó una versión del video", v["id"])
    return v


@router.get("/api/proyectos/{pid}/versiones_video/{vid}")
def video_version(pid: str, vid: str):
    try:
        r = revision.ruta_version(_proy(pid), vid)
    except (KeyError, FileNotFoundError):
        raise HTTPException(404, "No existe esa versión")
    return FileResponse(r, media_type="video/mp4", headers={"Cache-Control": "no-cache"})


@router.get("/api/proyectos/{pid}/revision")
def revision_estado(pid: str):
    p = _proy(pid)
    return {"enlaces": revision.enlaces(p), "comentarios": revision.comentarios(p), "aprobacion": revision.aprobacion(p),
            "servidor": revision.SERVIDOR.estado(), "versiones": revision.versiones(p)}


class NuevoEnlace(BaseModel):
    version: str | None = None
    nota: str = Field("", max_length=200)


@router.post("/api/proyectos/{pid}/revision")
def revision_crear(pid: str, d: NuevoEnlace | None = None):
    d = d or NuevoEnlace()
    p = _proy(pid)
    try:
        e = revision.crear_enlace(p, d.version, d.nota)
    except (FileNotFoundError, KeyError) as ex:
        raise HTTPException(400, str(ex) if isinstance(ex, FileNotFoundError) else "No existe esa versión")
    historial.registrar(p.carpeta, "creó un enlace de revisión", e["version"])
    return e


@router.delete("/api/proyectos/{pid}/revision/{tok}")
def revision_desactivar(pid: str, tok: str):
    try:
        return revision.desactivar_enlace(_proy(pid), tok)
    except KeyError:
        raise HTTPException(404, "No existe ese enlace")


class Resolver(BaseModel):
    token: str
    resuelto: bool = True


@router.post("/api/proyectos/{pid}/revision/comentarios/{cid}")
def revision_resolver(pid: str, cid: str, d: Resolver):
    try:
        return revision.resolver_comentario(_proy(pid), d.token, cid, d.resuelto)
    except KeyError:
        raise HTTPException(404, "No existe ese comentario")


class Aprobacion(BaseModel):
    estado: str
    nota: str = Field("", max_length=300)


@router.get("/api/proyectos/{pid}/aprobacion")
def aprobacion(pid: str):
    return revision.aprobacion(_proy(pid))


@router.post("/api/proyectos/{pid}/aprobacion")
def aprobar(pid: str, d: Aprobacion):
    from videostudio import perfiles
    pf = perfiles.leer()
    try:
        return revision.aprobar(_proy(pid), d.estado, pf["nombre"], d.nota, perfil=pf["id"])
    except ValueError as e:
        raise HTTPException(400, str(e))


class Servidor(BaseModel):
    activo: bool
    puerto: int = revision.PUERTO_DEFECTO
    confirmado: bool = False


@router.get("/api/colab/servidor")
def servidor_estado():
    return revision.SERVIDOR.estado()


@router.post("/api/colab/servidor")
def servidor(d: Servidor):
    if not d.activo:
        return revision.SERVIDOR.detener()
    if not d.confirmado:
        raise HTTPException(400, "Confirma que quieres exponer la revisión en tu red local")
    if not 1024 <= d.puerto <= 65535:
        raise HTTPException(400, "Puerto no válido")
    try:
        return revision.SERVIDOR.iniciar(d.puerto)
    except RuntimeError as e:
        raise HTTPException(409, str(e))


# ====================================================================== métricas del proyecto (L)
class Funciono(BaseModel):
    valor: bool = True
    nota: str = Field("", max_length=300)


@router.post("/api/proyectos/{pid}/funciono")
def funciono(pid: str, d: Funciono):
    """"Este video funcionó": queda en las métricas del proyecto y alimenta el estilo del perfil (pesa el triple)."""
    p = _proy(pid)
    plan = p.plan()
    import datetime as _dt
    marca = {"valor": d.valor, "nota": d.nota, "ts": _dt.datetime.now().isoformat(timespec="seconds"), "perfil": _perfil_id()}
    recuperacion.guardar_metricas(p, {"funciono": marca})
    aprendido = False
    if d.valor and plan:
        try:
            from videostudio import estilo
            aprendido = estilo.registrar("video_funciono", {"plan": plan, "nombre": p.meta.get("nombre"), "nota": d.nota})
        except Exception:
            aprendido = False
    elif not d.valor:
        try:
            from videostudio import estilo
            estilo.registrar("video_no_funciono", {"nombre": p.meta.get("nombre")})
        except Exception:
            pass
    return {"ok": True, "funciono": marca, "estilo_actualizado": bool(aprendido)}


@router.get("/api/proyectos/{pid}/metricas")
def metricas(pid: str):
    from videostudio.ajustes import metricas as m
    p = _proy(pid)
    return m.proyecto(p, m.tokens_por_proyecto([p]).get(p.id))


# ====================================================================== .deproj (H5)
@router.get("/api/proyectos/{pid}/deproj")
def exportar_deproj(pid: str, medios: bool = True, renders: bool = False):
    p = _proy(pid)
    d = tempfile.mkdtemp(prefix="deproj_")
    nombre = f"{pid}.deproj"
    try:
        info = deproj.exportar(p, os.path.join(d, nombre), incluir_medios=medios, incluir_renders=renders)
    except OSError as e:
        raise HTTPException(500, f"No se pudo exportar: {e}")
    historial.registrar(p.carpeta, "exportó el proyecto (.deproj)", f"{info['bytes'] / 1e6:.1f} MB")
    return FileResponse(info["ruta"], media_type="application/zip", filename=nombre)


class GuardarDeproj(BaseModel):
    destino: str
    medios: bool = True
    renders: bool = False


@router.post("/api/proyectos/{pid}/deproj")
def exportar_a_ruta(pid: str, d: GuardarDeproj):
    """Exporta directo a una carpeta de la PC (elegida con la ventana nativa): sin pasar GB por el navegador."""
    p = _proy(pid)
    destino = d.destino.strip().strip('"')
    if not os.path.isabs(destino):
        raise HTTPException(400, "La ruta debe ser completa")
    if os.path.isdir(destino):
        destino = os.path.join(destino, f"{pid}.deproj")
    if not destino.lower().endswith(".deproj"):
        destino += ".deproj"
    info = deproj.exportar(p, destino, incluir_medios=d.medios, incluir_renders=d.renders)
    historial.registrar(p.carpeta, "exportó el proyecto (.deproj)", destino)
    return info


class ImportarRuta(BaseModel):
    ruta: str
    nombre: str | None = None


def _importar(ruta: str, nombre: str | None):
    from videostudio.pipeline import proyecto as pp
    try:
        r = deproj.importar(ruta, pp.PROYECTOS_DEFECTO, nombre)
    except (ValueError, OSError) as e:
        raise HTTPException(400, str(e))
    historial.registrar(r["carpeta"], "importó el proyecto (.deproj)", os.path.basename(ruta))
    return r


@router.post("/api/deproj/importar")
def importar_ruta(d: ImportarRuta):
    if not os.path.isfile(d.ruta):
        raise HTTPException(404, "No existe el archivo")
    return _importar(d.ruta, d.nombre)


@router.post("/api/deproj/subir")
async def importar_subida(archivo: UploadFile = File(...)):
    d = tempfile.mkdtemp(prefix="deproj_in_")
    r = os.path.join(d, "subido.deproj")
    with open(r, "wb") as fh:
        while True:
            b = await archivo.read(1024 * 1024)
            if not b:
                break
            fh.write(b)
    try:
        return _importar(r, None)
    finally:
        try:
            os.remove(r)
        except OSError:
            pass
