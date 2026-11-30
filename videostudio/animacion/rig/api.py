# -*- coding: utf-8 -*-
"""API HTTP del rigging 2D (router FastAPI, prefijo /api/rig). La lógica está en construir.py.

  GET    /api/rig                      lista de rigs de la biblioteca (assets/rigs)
  POST   /api/rig/crear                multipart: archivo (imagen) o ruta (local) + tipo, cuadro, n_huesos, raiz,
                                       eje, pesos, nombre, max_lado, usar_ia -> resumen del rig creado
  GET    /api/rig/{id}                 rig.json
  PUT    /api/rig/{id}                 guarda el rig editado (se valida; la textura no cambia)
  POST   /api/rig/{id}/pesos           {huesos, metodo, remallar} -> rig con pesos recalculados (no guarda)
  GET    /api/rig/{id}/archivo/{nom}   rig.json | textura.png | vista.png
  …      /api/rig/animaciones…         biblioteca de animaciones (api_anim.py; docs/rigging.md §9)
Registro (una línea en videostudio/app/server.py, antes del mount de estáticos):
  from videostudio.animacion.rig.api import router as _router_rig; app.include_router(_router_rig)
"""
from __future__ import annotations

import json
import os
import re

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse

from . import construir
from .api_anim import router as _router_anim

router = APIRouter(prefix="/api/rig", tags=["rig"])
router.include_router(_router_anim)  # /api/rig/animaciones… (antes de /api/rig/{id}); ver api_anim.py
ARCHIVOS = {"rig.json": "application/json", "textura.png": "image/png", "vista.png": "image/png"}


def _base() -> str:
    return os.environ.get("DEVEYES_RIGS") or construir.DIR_RIGS


def _carpeta(rid: str) -> str:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", rid or ""):
        raise HTTPException(400, "id de rig inválido")
    c = os.path.join(_base(), rid)
    if not os.path.isfile(os.path.join(c, "rig.json")):
        raise HTTPException(404, f"No existe el rig '{rid}'")
    return c


def _leer(rid: str) -> dict:
    with open(os.path.join(_carpeta(rid), "rig.json"), encoding="utf-8") as f:
        return json.load(f)


@router.get("")
def lista():
    base = _base()
    out = []
    if os.path.isdir(base):
        for rid in sorted(os.listdir(base)):
            ruta = os.path.join(base, rid, "rig.json")
            if not os.path.isfile(ruta):
                continue
            try:
                with open(ruta, encoding="utf-8") as f:
                    r = json.load(f)
                out.append(construir.resumen(r) | {"id": rid, "viejo": construir.es_viejo(r), "vista": f"/api/rig/{rid}/archivo/vista.png",
                                                    "url": f"/api/rig/{rid}/archivo/rig.json",
                                                    "ruta": ruta.replace("\\", "/")})
            except Exception:
                continue
    return {"rigs": out, "carpeta": base}


@router.post("/crear")
def crear(archivo: UploadFile | None = File(None), ruta: str | None = Form(None), nombre: str | None = Form(None),
          tipo: str = Form("auto"), cuadro: int | None = Form(None), n_huesos: int = Form(6), raiz: str = Form("auto"),
          eje: str = Form("auto"), pesos: str = Form("auto"), max_lado: int = Form(1024), usar_ia: bool = Form(True)):
    if tipo not in ("auto", "humanoide", "cuadrupedo", "objeto"):
        raise HTTPException(400, "tipo: auto | humanoide | cuadrupedo | objeto")
    if archivo is not None:
        imagen = archivo.file.read()
        nombre = nombre or os.path.splitext(archivo.filename or "rig")[0]
    elif ruta:
        if not os.path.isfile(ruta):
            raise HTTPException(404, f"No existe {ruta}")
        imagen = ruta
    else:
        raise HTTPException(400, "manda 'archivo' o 'ruta'")
    try:
        r = construir.crear_rig(imagen, nombre=nombre, carpeta_base=_base(), tipo=tipo, cuadro=cuadro,
                                n_huesos=max(1, min(40, n_huesos)), raiz=raiz, eje=eje, metodo_pesos=pesos,
                                max_lado=max(128, min(2048, max_lado)), usar_ia=usar_ia)
    except ValueError as e:
        raise HTTPException(422, str(e))
    rid = r["id"]
    return r | {"url": f"/api/rig/{rid}/archivo/rig.json", "vista": f"/api/rig/{rid}/archivo/vista.png",
                "ruta": r["ruta"].replace("\\", "/")}


@router.get("/{rid}")
def obtener(rid: str):
    return _leer(rid)


@router.put("/{rid}")
async def guardar(rid: str, request: Request):
    carpeta = _carpeta(rid)
    rig = await request.json()
    errores = construir.validar(rig)
    if errores:
        raise HTTPException(422, "; ".join(errores))
    rig["id"] = rid
    if not os.path.isfile(os.path.join(carpeta, rig.get("textura", "textura.png"))):
        raise HTTPException(422, f"falta la textura {rig.get('textura')}")
    construir.guardar(rig, None, carpeta)
    construir.limpiar_texturas(rig, carpeta)
    try:
        import numpy as np
        from PIL import Image
        tex = construir.original_de(rig, carpeta) if rig.get("malla", {}).get("uv") else \
            np.array(Image.open(os.path.join(carpeta, rig.get("textura", "textura.png"))).convert("RGBA"))
        construir.vista_previa(rig, tex).convert("RGB").save(os.path.join(carpeta, "vista.png"))
    except Exception:
        pass
    return construir.resumen(rig, carpeta)


@router.post("/{rid}/pesos")
async def pesos_(rid: str, request: Request):
    carpeta = _carpeta(rid)
    cuerpo = await request.json()
    rig = cuerpo.get("rig") or _leer(rid)
    if cuerpo.get("huesos"):
        rig["huesos"] = cuerpo["huesos"]
    metodo = cuerpo.get("metodo", "calor")
    if metodo not in ("calor", "distancia", "piezas", "auto"):
        raise HTTPException(400, "metodo: piezas | calor | distancia")
    try:
        rig = construir.remallar(rig, carpeta, metodo) if cuerpo.get("remallar") else construir.recalcular_pesos(rig, metodo, carpeta)
    except Exception as e:  # huesos degenerados, etc.
        raise HTTPException(422, f"no se pudieron calcular los pesos: {e}")
    return rig


@router.get("/{rid}/archivo/{nombre}")
def archivo(rid: str, nombre: str):
    if nombre not in ARCHIVOS and not re.fullmatch(r"(textura_[0-9]+|original)[.]png", nombre):
        raise HTTPException(404, "archivo no permitido")
    ruta = os.path.join(_carpeta(rid), nombre)
    if not os.path.isfile(ruta):
        raise HTTPException(404, "no existe")
    return FileResponse(ruta, media_type=ARCHIVOS.get(nombre, "image/png"), headers={"Cache-Control": "no-cache"})


@router.post("/{rid}/regenerar")
def regenerar_(rid: str):
    """Rehace el rig con la versión nueva (piezas, huesos corregidos, calidad) y lo guarda (respaldo rig.v1.json)."""
    carpeta = _carpeta(rid)
    try:
        rig = construir.regenerar(carpeta)
    except Exception as e:
        raise HTTPException(422, f"No se pudo regenerar el rig: {e}")
    return construir.resumen(rig, carpeta) | {"calidad": rig.get("calidad"), "estilo": rig.get("estilo"), "vista": rig.get("vista")}


@router.get("/{rid}/calidad")
def calidad_(rid: str):
    """Semáforo de calidad del rig: validación de la pose de reposo + prueba de deformación de las animaciones."""
    from . import calidad
    carpeta = _carpeta(rid)
    return calidad.evaluar(_leer(rid), carpeta)


@router.post("/{rid}/exportar")
async def exportar_(rid: str, request: Request):
    """Exporta el personaje animado: {animacion, formato: "hoja" (PNG + JSON) | "webm" | "mov", fps=12, alto=256,
    dur, params (extra del actor), destino (carpeta; por defecto salidas/personajes)} → {salida, meta?, cuadros}."""
    from . import exportar as X
    carpeta = _carpeta(rid)
    try:
        b = await request.json()
    except Exception:
        b = {}
    anim = b.get("animacion") or "idle"
    fmt = b.get("formato", "hoja")
    ext = {"hoja": ".png", "webm": ".webm", "mov": ".mov"}.get(fmt)
    if not ext:
        raise HTTPException(400, "formato: hoja | webm | mov")
    destino = b.get("destino") or os.path.join(os.path.dirname(os.path.dirname(_base())), "salidas", "personajes")
    nombre = re.sub(r"[^a-z0-9_-]+", "_", f"{rid}_{anim if isinstance(anim, str) else 'mezcla'}".lower())
    try:
        return X.exportar(os.path.join(carpeta, "rig.json"), anim, os.path.join(destino, nombre + ext),
                          fps=float(b.get("fps", 12)), alto=int(b.get("alto", 256)), dur=b.get("dur"), params=b.get("params"))
    except Exception as e:
        raise HTTPException(422, f"No se pudo exportar el personaje: {e}")
