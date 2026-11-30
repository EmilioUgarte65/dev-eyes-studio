"""Router FastAPI `/api/caras/…` (para el inspector del editor y el editor de huesos). Se monta en app/server.py:

    from ..animacion.caras.api import router as _router_caras
    app.include_router(_router_caras)
"""
from __future__ import annotations

import os

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from . import deteccion as D
from .expresiones import ALIAS, EXPRESIONES
from .visemas import FORMAS, NOMBRES, visemas

router = APIRouter(prefix="/api/caras", tags=["caras"])
DIR_RIGS = os.path.join(D.RAIZ, "assets", "rigs")


def _rig_json(rid: str) -> str:
    r = os.path.join(DIR_RIGS, os.path.basename(rid), "rig.json")
    if not os.path.isfile(r):
        raise HTTPException(404, f"no existe el rig '{rid}'")
    return r


@router.get("/catalogo")
def catalogo():
    """Visemas, expresiones y sinónimos (para los menús del inspector)."""
    return {"visemas": [{"id": k, "nombre": NOMBRES[k], "forma": FORMAS[k]} for k in FORMAS],
            "expresiones": list(EXPRESIONES), "alias": ALIAS}


@router.get("/rig/{rid}")
def cara_de_rig(rid: str, redetectar: bool = False):
    """Spec de-cara del rig (la detecta y guarda en assets/caras/<id>.cara.json la primera vez)."""
    try:
        return D.cara_para_rig(_rig_json(rid), forzar=redetectar)
    except ValueError as e:
        raise HTTPException(422, str(e))


class Detectar(BaseModel):
    ruta: str
    estilo: str = "auto"
    caja: list[float] | None = None
    frente: float = 1.0


@router.post("/detectar")
def detectar(q: Detectar):
    """Cara de una imagen o foto cualquiera (no se guarda)."""
    if not os.path.isfile(q.ruta):
        raise HTTPException(404, "no existe la imagen")
    try:
        return D.detectar(q.ruta, estilo=q.estilo, caja=q.caja, frente=q.frente)
    except ValueError as e:
        raise HTTPException(422, str(e))


class Ajustar(BaseModel):
    rig: str | None = None
    spec: dict | None = None
    imagen: str | None = None
    cambios: dict


@router.post("/ajustar")
def ajustar(q: Ajustar):
    """Ajuste manual (arrastrar boca/ojos/cejas). Con `rig` guarda en assets/caras/<rig>.cara.json."""
    if q.rig:
        rj = _rig_json(q.rig)
        spec = D.cara_para_rig(rj)
        import json
        with open(rj, encoding="utf-8") as f:
            tex = os.path.join(os.path.dirname(rj), json.load(f).get("textura") or "textura.png")
        s = D.ajustar(spec, q.cambios, tex)
        D.guardar_spec(s, os.path.join(D.DIR_CARAS, f"{spec.get('rig') or q.rig}.cara.json"))
        return s
    if not q.spec:
        raise HTTPException(400, "falta rig o spec")
    return D.ajustar(q.spec, q.cambios, q.imagen if q.imagen and os.path.isfile(q.imagen) else None)


class Visemas(BaseModel):
    audio: str | None = None
    texto: str | None = None
    palabras: list | None = None
    inicio: float = 0.0
    dur: float | None = None
    cps: float | None = None
    blips: bool = False
    whisper: bool = True


@router.post("/visemas")
def calcular_visemas(q: Visemas):
    """visemas(audio | texto+tiempos) → {"visemas": [[t, v]]}."""
    if q.audio and not os.path.isfile(q.audio):
        raise HTTPException(404, "no existe el audio")
    kw = {"whisper": q.whisper} if q.audio else {}
    return {"visemas": visemas(audio=q.audio, texto=q.texto, palabras=q.palabras, inicio=q.inicio, dur=q.dur,
                               cps=q.cps, blips=q.blips, **kw)}
