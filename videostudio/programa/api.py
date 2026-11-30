# -*- coding: utf-8 -*-
"""API HTTP de la captura de programas (la monta el integrador con `app.include_router(router)`).

- `POST /api/proyectos/{pid}/programa` {url, opciones?, integrar?=true, evento?=true}: lanza la captura como
  TAREA del proyecto (hilo «tarea-<pid>», registrado en `server._tareas`, progreso en estado.json con el paso
  «captura», «Cancelar» la detiene: /api/proyectos/{pid}/cancelar). 400 liga u opciones inválidas, 409 ocupado.
- `GET  /api/proyectos/{pid}/programa`: {ficha, corriendo, trabajo} (404 si nunca se capturó).
- `POST /api/proyectos/{pid}/programa/integrar` {max_imagenes?=4}: vuelve a agregar lo capturado como medios.
- `GET  /api/proyectos/{pid}/programa/captura/{n}`, `/programa/recorrido/{n}`, `/programa/logo`: los archivos.

    from videostudio.programa.api import router, lanzar
    app.include_router(router)
    lanzar(pid, proyecto, "https://miapp.com")      # lo mismo desde Python (p. ej. desde el chat)
"""
from __future__ import annotations

import datetime as _dt
import os
import sys
import threading

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import ficha as F

router = APIRouter()
_trabajos: dict[str, dict] = {}
_hilos: dict[str, threading.Thread] = {}      # solo si el router corre fuera del servidor (pruebas)
_MIME = {".jpg": "image/jpeg", ".png": "image/png", ".mp4": "video/mp4"}


class PedidoPrograma(BaseModel):
    url: str
    opciones: dict = Field(default_factory=dict)
    integrar: bool = True
    evento: bool = True


class PedidoIntegrar(BaseModel):
    max_imagenes: int = 4


def _ahora() -> str:
    return _dt.datetime.now().isoformat(timespec="seconds")


def _server():
    """El servidor solo si ya está cargado (este router vive dentro de él; en pruebas puede no estarlo)."""
    return sys.modules.get("videostudio.app.server")


def _proy(pid: str):
    from videostudio.pipeline import proyecto as pp
    carpeta = os.path.join(pp.PROYECTOS_DEFECTO, pid)
    if os.sep in pid or "/" in pid or ".." in pid or not os.path.isfile(os.path.join(carpeta, "proyecto.json")):
        raise HTTPException(404, f"No existe el proyecto '{pid}'")
    return pp.Proyecto(carpeta)


def ocupado(pid: str) -> bool:
    srv = _server()
    if srv is not None:
        return srv._ocupado(pid)
    t = _hilos.get(pid)
    return bool(t and t.is_alive())


def _cancelado(pid: str) -> bool:
    from videostudio.engine import procesos
    srv = _server()
    return procesos.cancelada(pid) or bool(srv is not None and pid in getattr(srv, "_cancelar", set()))


def resumen(ficha: dict) -> str:
    caps = len(ficha.get("capturas") or [])
    recs = ficha.get("recorridos") or []
    partes = [f"{caps} pantallas"]
    if recs:
        partes.append(f"{len(recs)} recorrido{'s' if len(recs) > 1 else ''} ("
                      + ", ".join(f"{F.NOMBRE_VISTA.get(r['vista'], r['vista'])} {r['dur']:.0f} s" for r in recs) + ")")
    if ficha.get("logo"):
        partes.append("logo")
    return f"«{ficha.get('nombre') or ficha.get('url')}»: " + ", ".join(partes)


def lanzar(pid: str, proy, url: str, opciones: dict | None = None, *, integrar: bool = True,
           evento: bool = True) -> threading.Thread:
    """Corre captura (+ integración + evento para el chat) en el hilo de tarea del proyecto."""
    from .integrar import integrar as _integrar
    from .nucleo import capturar
    trabajo = {"estado": "en_curso", "url": url, "inicio": _ahora(), "fin": None, "error": None}
    _trabajos[pid] = trabajo

    def correr():
        from videostudio.engine import procesos
        from videostudio.pipeline.pasos import Reporte
        procesos.iniciar(pid)
        rep = Reporte(proy, "programa", ["captura"], log=lambda m: print(f"[{pid}] {m}", flush=True))
        try:
            rep.empezar("captura", url)
            fic = capturar(url, proy.carpeta, opciones=opciones, cancelar=lambda: _cancelado(pid), log=rep.log,
                           progreso=lambda f, d: rep.progreso("captura", f, d))
            if integrar:
                r = _integrar(proy.carpeta, fic)
                rep.log(f"   agregué {len(r['agregados'])} medios al proyecto")
            if evento:
                from videostudio.chat import registrar_evento
                registrar_evento(proy, "programa", "Programa capturado " + resumen(fic) + ".\n"
                                 + F.texto_para_ia(fic, maximo=1500), clave="programa", oculto=True)
            rep.terminar("captura", resumen(fic))
            trabajo.update(estado="listo", fin=_ahora())
            rep.cerrar(True)
        except procesos.Cancelado as e:
            trabajo.update(estado="cancelado", fin=_ahora(), error=str(e))
            rep.log("Cancelado por el usuario")
            rep.cerrar(False, "Cancelado por el usuario")
        except Exception as e:  # noqa: BLE001  (queda en estado.json para la interfaz)
            trabajo.update(estado="error", fin=_ahora(), error=str(e))
            rep.log(f"ERROR: {e}")
            rep.cerrar(False, str(e))
        finally:
            procesos.terminar(pid)
            srv = _server()
            if srv is not None:
                getattr(srv, "_cancelar", set()).discard(pid)
    th = threading.Thread(target=correr, name=f"tarea-{pid}", daemon=True)
    srv = _server()
    if srv is not None:
        getattr(srv, "_cancelar", set()).discard(pid)     # un «Cancelar» viejo no frena esta captura
        srv._tareas[pid] = th
    else:
        _hilos[pid] = th
    th.start()
    return th


@router.post("/api/proyectos/{pid}/programa")
def programa_capturar(pid: str, d: PedidoPrograma):
    from .nucleo import opciones_de
    from .seguridad import validar_url
    p = _proy(pid)
    try:
        url = validar_url(d.url)
        op = opciones_de(d.opciones)
    except ValueError as e:
        raise HTTPException(400, str(e))
    if ocupado(pid):
        raise HTTPException(409, "Ya hay una tarea en curso en este proyecto")
    lanzar(pid, p, url, op, integrar=d.integrar, evento=d.evento)
    return {"ok": True, "url": url, "tarea": "programa"}


@router.get("/api/proyectos/{pid}/programa")
def programa_ficha(pid: str):
    p = _proy(pid)
    f = F.cargar_ficha(p.carpeta)
    t = _trabajos.get(pid)
    if f is None and t is None:
        raise HTTPException(404, "Todavía no hay captura del programa en este proyecto")
    return {"ficha": f, "corriendo": ocupado(pid) and (t or {}).get("estado") == "en_curso", "trabajo": t}


@router.post("/api/proyectos/{pid}/programa/integrar")
def programa_integrar(pid: str, d: PedidoIntegrar | None = None):
    from .integrar import integrar as _integrar
    p = _proy(pid)
    if ocupado(pid):
        raise HTTPException(409, "Ya hay una tarea en curso en este proyecto")
    try:
        return _integrar(p.carpeta, max_imagenes=max(0, min(12, (d or PedidoIntegrar()).max_imagenes)))
    except FileNotFoundError as e:
        raise HTTPException(404, str(e))


def _archivo(p, rel: str):
    ruta = os.path.realpath(F.ruta_abs(p.carpeta, rel))
    base = os.path.realpath(F.carpeta_programa(p.carpeta))
    if not ruta.startswith(base + os.sep) or not os.path.isfile(ruta):
        raise HTTPException(404, "No existe ese archivo de la captura")
    return FileResponse(ruta, media_type=_MIME.get(os.path.splitext(ruta)[1].lower(), "application/octet-stream"),
                        headers={"Cache-Control": "no-store"})


def _ficha_o_404(p) -> dict:
    f = F.cargar_ficha(p.carpeta)
    if not f:
        raise HTTPException(404, "Todavía no hay captura del programa en este proyecto")
    return f


@router.get("/api/proyectos/{pid}/programa/captura/{n}")
def programa_captura(pid: str, n: int):
    p = _proy(pid)
    caps = _ficha_o_404(p).get("capturas") or []
    if not 0 <= n < len(caps):
        raise HTTPException(404, "No existe esa captura")
    return _archivo(p, caps[n]["ruta"])


@router.get("/api/proyectos/{pid}/programa/recorrido/{n}")
def programa_recorrido(pid: str, n: int):
    p = _proy(pid)
    recs = _ficha_o_404(p).get("recorridos") or []
    if not 0 <= n < len(recs):
        raise HTTPException(404, "No existe ese recorrido")
    return _archivo(p, recs[n]["ruta"])


@router.get("/api/proyectos/{pid}/programa/recorrido/{n}/eventos")
def programa_recorrido_eventos(pid: str, n: int):
    """Las marcas de acciones del recorrido n (`recorrido_<n>.eventos.json`, formato fijo de eventos.py)."""
    from .eventos import leer
    p = _proy(pid)
    recs = _ficha_o_404(p).get("recorridos") or []
    if not 0 <= n < len(recs):
        raise HTTPException(404, "No existe ese recorrido")
    ruta = os.path.realpath(F.ruta_abs(p.carpeta, recs[n]["ruta"]))
    if not ruta.startswith(os.path.realpath(F.carpeta_programa(p.carpeta)) + os.sep):
        raise HTTPException(404, "No existe ese recorrido")
    return {"eventos": leer(ruta)}


@router.get("/api/proyectos/{pid}/programa/logo")
def programa_logo(pid: str):
    p = _proy(pid)
    f = _ficha_o_404(p)
    if not f.get("logo"):
        raise HTTPException(404, "La captura no encontró logo")
    return _archivo(p, f["logo"])
