# -*- coding: utf-8 -*-
"""Rutas públicas de revisión (las mismas para la red local y para la app):

    GET  {base}/{token}/info                     proyecto, versión, comentarios y aprobaciones (sin rutas de disco)
    GET  {base}/{token}/video[?v=V002]           el video de la versión (con Range para poder adelantar)
    POST {base}/{token}/comentarios {t, texto, autor}
    POST {base}/{token}/aprobar {estado, autor, nota}

La app las monta en /api/revision; el servidor de la red local (app_lan) en /r y además sirve la página en
GET /r/{token}. El servidor de la red local NO expone nada más de la app.
"""
from __future__ import annotations

import os

from fastapi import APIRouter, FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, Response
from pydantic import BaseModel, Field

from . import revision

PAGINA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app", "static", "revision.html")


class Comentario(BaseModel):
    t: float = 0
    texto: str = Field(..., max_length=1000)
    autor: str = Field("", max_length=40)


class Aprobar(BaseModel):
    estado: str
    autor: str = Field("", max_length=40)
    nota: str = Field("", max_length=300)


def router(prefijo: str, local: bool = False) -> APIRouter:
    r = APIRouter(prefix=prefijo)

    def _p(tok):
        try:
            return revision.proyecto_de_token(tok)
        except KeyError:
            raise HTTPException(404, "Este enlace de revisión no existe o ya expiró")

    @r.get("/{token}/info")
    def info(token: str):
        _p(token)
        return revision.info_publica(token)

    @r.get("/{token}/video")
    def video(token: str, v: str | None = None):
        proy, d = _p(token)
        vid = v or d["version"]
        if vid in ("final", "preview") and not local:
            raise HTTPException(404, "Versión no disponible")
        try:
            ruta = revision.ruta_version(proy, vid)
        except (KeyError, FileNotFoundError):
            raise HTTPException(404, "Versión no disponible")
        return FileResponse(ruta, media_type="video/mp4", headers={"Cache-Control": "no-cache"})

    @r.post("/{token}/comentarios")
    def comentar(token: str, c: Comentario):
        proy, d = _p(token)
        perfil = None
        autor = c.autor
        if local:   # desde la app: el autor es el perfil activo
            from videostudio import perfiles
            p = perfiles.leer()
            perfil, autor = p["id"], autor or p["nombre"]
        try:
            return revision.comentar(proy, token, c.t, c.texto, autor, perfil=perfil)
        except ValueError as e:
            raise HTTPException(400, str(e))

    @r.post("/{token}/aprobar")
    def aprobar(token: str, a: Aprobar):
        proy, d = _p(token)
        perfil, autor = None, a.autor
        if local:
            from videostudio import perfiles
            p = perfiles.leer()
            perfil, autor = p["id"], autor or p["nombre"]
        try:
            return revision.aprobar(proy, a.estado, autor, a.nota, tok=token, perfil=perfil)
        except ValueError as e:
            raise HTTPException(400, str(e))
    return r


def app_lan() -> FastAPI:
    app = FastAPI(title="Dev-eyes Studio · revisión", docs_url=None, redoc_url=None, openapi_url=None)
    app.include_router(router("/r"))

    @app.get("/r/{token}")
    def pagina(token: str):
        try:
            revision.proyecto_de_token(token)
        except KeyError:
            return HTMLResponse("<meta charset=utf-8><body style='font-family:sans-serif;background:#111;color:#eee;padding:40px'>"
                                "<h2>Enlace no válido</h2><p>Este enlace de revisión no existe o ya expiró.</p>", 404)
        with open(PAGINA, encoding="utf-8") as fh:
            return HTMLResponse(fh.read(), headers={"Cache-Control": "no-cache", "X-Robots-Tag": "noindex"})

    @app.get("/")
    def raiz():
        return HTMLResponse("<meta charset=utf-8><body style='font-family:sans-serif;background:#111;color:#eee;padding:40px'>"
                            "<h2>Dev-eyes Studio</h2><p>Abre el enlace de revisión completo que te compartieron.</p>")

    @app.get("/favicon.ico")
    def fav():
        return Response(status_code=204)
    return app
