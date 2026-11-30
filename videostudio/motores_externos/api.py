# -*- coding: utf-8 -*-
"""API HTTP local (`/api/motores`) para consultar y renderizar composiciones HyperFrames y Remotion."""
from __future__ import annotations

import os
import uuid

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from . import (HyperFramesError, RemotionError, estado, integrar_clip_en_proyecto, plantilla_titulo_hf,
               plantilla_tsx, preparar_remotion, renderizar_hyperframes, renderizar_remotion)

router = APIRouter(prefix="/api/motores", tags=["motores"])


class PedidoHyperFrames(BaseModel):
    html: str | None = None
    css: str = ""
    js: str = ""
    titulo: str | None = None
    subtitulo: str = ""
    carpeta: str | None = None
    duracion_s: float = 4.0
    ancho: int = 1080
    alto: int = 1920
    fps: int = 30
    modo: str = "ligero"          # "ligero" (540p rápido) | "final" (1080p)
    motor: str = "nativo"         # "nativo" | "cli"
    salida: str | None = None
    proyecto_id: str | None = None
    nota: str = "Escena HyperFrames"


class PedidoRemotion(BaseModel):
    codigo_tsx: str | None = None
    titulo: str | None = None
    subtitulo: str = ""
    carpeta_proyecto: str | None = None
    punto_entrada: str = "src/index.ts"
    composicion_id: str = "Principal"
    props: dict | None = None
    duracion_s: float = 4.0
    ancho: int = 1080
    alto: int = 1920
    fps: int = 30
    modo: str = "ligero"
    instalar_si_falta: bool = False
    salida: str | None = None
    proyecto_id: str | None = None
    nota: str = "Escena Remotion"


class PedidoPreparar(BaseModel):
    reinstalar: bool = False


def _ruta_salida_defecto(prefijo: str, proyecto_id: str | None) -> tuple[str, object | None]:
    from videostudio.pipeline.proyecto import PROYECTOS_DEFECTO, Proyecto
    proy = None
    if proyecto_id:
        carpeta = os.path.join(PROYECTOS_DEFECTO, proyecto_id)
        if os.sep in proyecto_id or "/" in proyecto_id or ".." in proyecto_id or not os.path.isfile(
            os.path.join(carpeta, "proyecto.json")
        ):
            raise HTTPException(404, f"No existe el proyecto '{proyecto_id}'")
        proy = Proyecto(carpeta)
        return proy.ruta("media", f"{prefijo}_{uuid.uuid4().hex[:8]}.mp4"), proy
    raiz = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    out_dir = os.path.join(raiz, "salidas", "motores")
    os.makedirs(out_dir, exist_ok=True)
    return os.path.join(out_dir, f"{prefijo}_{uuid.uuid4().hex[:8]}.mp4"), None


@router.get("")
def motores_estado():
    """Estado de HyperFrames, Remotion, límites de CPU/RAM/VRAM y avisos de licencia."""
    return estado()


@router.post("/hyperframes/render")
def api_render_hyperframes(d: PedidoHyperFrames):
    salida, proy = _ruta_salida_defecto("hyperframes", d.proyecto_id)
    if d.salida:
        salida = os.path.abspath(d.salida)
    html = d.html
    if not (html or d.carpeta):
        html = plantilla_titulo_hf(d.titulo or "Dev-eyes Studio", d.subtitulo, duracion_s=d.duracion_s,
                                   ancho=d.ancho, alto=d.alto)
    try:
        res = renderizar_hyperframes(
            salida=salida, html=html, css=d.css, js=d.js, carpeta=d.carpeta,
            duracion_s=d.duracion_s, ancho=d.ancho, alto=d.alto, fps=d.fps,
            modo=d.modo, motor=d.motor,
        )
        if proy is not None:
            res["integrado"] = integrar_clip_en_proyecto(proy, res["salida"], nota=d.nota)
        return res
    except HyperFramesError as e:
        raise HTTPException(400, str(e))


@router.post("/remotion/preparar")
def api_preparar_remotion(d: PedidoPreparar | None = None):
    try:
        return preparar_remotion(reinstalar=bool(d and d.reinstalar))
    except (RemotionError, RuntimeError) as e:
        raise HTTPException(400, str(e))


@router.post("/remotion/render")
def api_render_remotion(d: PedidoRemotion):
    salida, proy = _ruta_salida_defecto("remotion", d.proyecto_id)
    if d.salida:
        salida = os.path.abspath(d.salida)
    codigo = d.codigo_tsx
    if not (codigo or d.carpeta_proyecto):
        codigo = plantilla_tsx(d.titulo or "Dev-eyes Studio", d.subtitulo or "Hecho con Remotion")
    try:
        res = renderizar_remotion(
            salida=salida, codigo_tsx=codigo, carpeta_proyecto=d.carpeta_proyecto,
            punto_entrada=d.punto_entrada, composicion_id=d.composicion_id, props=d.props,
            duracion_s=d.duracion_s, ancho=d.ancho, alto=d.alto, fps=d.fps,
            modo=d.modo, instalar_si_falta=d.instalar_si_falta,
        )
        if proy is not None:
            res["integrado"] = integrar_clip_en_proyecto(proy, res["salida"], nota=d.nota)
        return res
    except (RemotionError, RuntimeError) as e:
        raise HTTPException(400, str(e))
