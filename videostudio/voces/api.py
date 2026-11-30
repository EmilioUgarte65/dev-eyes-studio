# -*- coding: utf-8 -*-
"""Endpoints /api/voces (TTS, voces del perfil, efectos, diseño, clonación con consentimiento, Fish Audio y elección de
tomas). Contrato: docs/voces.md."""
from __future__ import annotations

import os
import shutil
import tempfile

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from . import clonacion, diseno, efectos, modelos, motores, perfil, procedencia
from . import plan as P
from .nucleo import resultado, ruta_de, voz as _voz
from .util import VocesError

router = APIRouter()


def _e(f, *a, **k):
    try:
        return f(*a, **k)
    except VocesError as e:
        raise HTTPException(400, str(e))


class Pedido(BaseModel):
    texto: str
    voz: str | dict | None = None
    velocidad: float | None = None
    tono: float | None = None
    emocion: str | None = None
    efectos: list | str | None = None
    alinear: str = "auto"
    proyecto: str | None = None


class VozDef(BaseModel):
    voz: dict


class Cadena(BaseModel):
    nombre: str
    efectos: list


class Diseno(BaseModel):
    descripcion: str | dict
    nombre: str | None = None
    semilla: str = ""
    guardar: bool = False
    id: str | None = None
    probar: str | None = "Hola, esta es mi nueva voz para los videos de la empresa."


class AlPlan(BaseModel):
    texto: str | None = None
    voz: str | dict | None = None
    id: str | None = None          # o una locución ya generada
    en: float = 0.0
    volumen: float = 1.0
    subtitulos: bool = False
    emocion: str | None = None
    efectos: list | str | None = None
    tomas: int = 0                 # > 0: elige la mejor de N tomas (voces.tomas; cada toma es una petición al motor)
    hueco_s: float | None = None   # con tomas: duración máxima de la voz en el video
    marca_fonetica: dict | None = None
    redacciones: list[str] | None = None


class Clonar(BaseModel):
    consentimiento: str
    nombre: str
    motor: str = "chatterbox"
    id: str | None = None


class Revocar(BaseModel):
    motivo: str = ""
    por: str = ""


class ElevenCfg(BaseModel):
    activo: bool | None = None
    clave: str | None = None


class FishCfg(BaseModel):
    activo: bool | None = None
    clave: str | None = None           # se guarda cifrada (DPAPI); "" la borra de Ajustes
    borrar_clave: bool = False
    modelo: str | None = None
    velocidad: float | None = None
    voz_defecto: str | None = None
    voces: list[dict] | None = None    # [{nombre, reference_id, descripcion}] propias
    probar: bool = False               # comprueba la llave (GET /model, no gasta créditos)

    def __repr__(self) -> str:         # que la llave no salga ni en un registro accidental
        return "FishCfg(…)"

    __str__ = __repr__


class Tomas(BaseModel):
    texto: str
    voz: str | dict | None = None
    n: int = 3
    hueco_s: float | None = None
    marca_fonetica: dict | None = None
    redacciones: list[str] | None = None
    emocion: str | None = None


# ------------------------------------------------------------------ motores y modelos
@router.get("/api/voces/motores")
def voces_motores():
    return {"motores": motores.listar(), "modelos": modelos.estado()}


@router.get("/api/voces/motores/{mid}/voces")
def voces_del_motor(mid: str):
    m = _e(motores.motor, mid)
    return {"voces": _e(m.voces)}


@router.post("/api/voces/modelos/{mid}/descargar")
def voces_descargar(mid: str):
    return _e(modelos.descargar_en_fondo, mid)


@router.get("/api/voces/modelos")
def voces_modelos():
    return modelos.estado()


# ------------------------------------------------------------------ generar
@router.post("/api/voces/decir")
def voces_decir(p: Pedido):
    return _e(_voz, p.texto, p.voz, velocidad=p.velocidad, tono=p.tono, emocion=p.emocion, efectos=p.efectos,
              alinear=p.alinear, proyecto=p.proyecto)


@router.get("/api/voces/audio/{nombre}")
def voces_audio(nombre: str):
    k = nombre[:-4] if nombre.endswith(".wav") else nombre
    r = ruta_de(k)
    if not r:
        raise HTTPException(404, "No existe esa locución")
    return FileResponse(r, media_type="audio/wav", filename=f"voz_{k}.wav")


@router.get("/api/voces/locucion/{k}")
def voces_locucion(k: str):
    r = resultado(k) if ruta_de(k) else None
    if not r:
        raise HTTPException(404, "No existe esa locución")
    return r


# ------------------------------------------------------------------ voces del perfil
@router.get("/api/voces/perfil")
def voces_perfil():
    return {"voces": perfil.listar(), "resumen": perfil.voces_del_perfil(), "predeterminada": perfil.narrador_defecto()}


@router.get("/api/voces/perfil/resumen")
def voces_perfil_resumen():
    """Para la ficha de personaje y el chat: [{id, nombre, personaje, motor, origen, descripcion, emocion}]."""
    return perfil.voces_del_perfil()


@router.put("/api/voces/perfil/{vid}")
def voces_guardar(vid: str, v: VozDef):
    return _e(perfil.guardar, v.voz, vid)


@router.delete("/api/voces/perfil/{vid}")
def voces_borrar(vid: str):
    perfil.borrar(vid)
    return {"ok": True}


@router.post("/api/voces/perfil/{vid}/restaurar")
def voces_restaurar(vid: str):
    return _e(perfil.restaurar, vid)


# ------------------------------------------------------------------ efectos
@router.get("/api/voces/efectos")
def voces_efectos():
    return {**efectos.catalogo(), "cadenas_perfil": perfil.cadenas()}


@router.post("/api/voces/efectos/cadenas")
def voces_cadena_guardar(c: Cadena):
    return _e(perfil.guardar_cadena, c.nombre, c.efectos)


@router.delete("/api/voces/efectos/cadenas/{nombre}")
def voces_cadena_borrar(nombre: str):
    return perfil.borrar_cadena(nombre)


# ------------------------------------------------------------------ diseño
@router.get("/api/voces/disenar/opciones")
def voces_diseno_opciones():
    return diseno.OPCIONES


@router.post("/api/voces/disenar")
def voces_disenar(d: Diseno):
    v = _e(diseno.disenar, d.descripcion, d.nombre, d.semilla)
    out = {"voz": v}
    if d.probar:
        out["prueba"] = _e(_voz, d.probar, v)
    if d.guardar:
        out["guardada"] = _e(perfil.guardar, v, d.id)
    return out


@router.post("/api/voces/disenar/elevenlabs")
def voces_disenar_eleven(d: Diseno):
    if not isinstance(d.descripcion, str):
        raise HTTPException(400, "ElevenLabs necesita una descripción en texto")
    return {"previews": _e(diseno.disenar_elevenlabs, d.descripcion, d.probar)}


# ------------------------------------------------------------------ clonación con consentimiento
def _guardar_tmp(up: UploadFile | None, d: str) -> str | None:
    if not up or not up.filename:
        return None
    p = os.path.join(d, os.path.basename(up.filename))
    with open(p, "wb") as f:
        shutil.copyfileobj(up.file, f)
    return p


@router.get("/api/voces/consentimientos")
def voces_consentimientos():
    return {"consentimientos": clonacion.listar(), "declaraciones": clonacion.DECLARACIONES, "usos": clonacion.USOS,
            "frase": clonacion.FRASE}


@router.post("/api/voces/consentimientos")
def voces_consentimiento_nuevo(nombre: str = Form(...), fecha: str = Form(...), alcance: str = Form(...),
                               registrado_por: str = Form(...), relacion: str = Form("empleado"),
                               usos: str = Form("clonar,narracion"), proyectos: str = Form("todos"),
                               vence: str | None = Form(None), es_del_equipo: bool = Form(False),
                               mayor_de_edad: bool = Form(False), acepta_ia: bool = Form(False),
                               puede_revocar: bool = Form(False), sin_uso_enganoso: bool = Form(False),
                               muestra: UploadFile = File(...), autorizacion: UploadFile | None = File(None),
                               frase_grabada: UploadFile | None = File(None)):
    d = tempfile.mkdtemp(prefix="deveyes_consent_")
    try:
        dec = {"es_del_equipo": es_del_equipo, "mayor_de_edad": mayor_de_edad, "acepta_ia": acepta_ia,
               "puede_revocar": puede_revocar, "sin_uso_enganoso": sin_uso_enganoso}
        pro = "todos" if proyectos.strip() in ("", "todos") else [x.strip() for x in proyectos.split(",") if x.strip()]
        return _e(clonacion.registrar_consentimiento, nombre, fecha, alcance, registrado_por, relacion, dec,
                  _guardar_tmp(muestra, d), usos=[u.strip() for u in usos.split(",")], proyectos=pro, vence=vence or None,
                  autorizacion=_guardar_tmp(autorizacion, d), frase_grabada=_guardar_tmp(frase_grabada, d))
    finally:
        shutil.rmtree(d, ignore_errors=True)


@router.post("/api/voces/consentimientos/{cid}/revocar")
def voces_revocar(cid: str, r: Revocar):
    return _e(clonacion.revocar, cid, r.motivo, r.por)


@router.post("/api/voces/clonar")
def voces_clonar(c: Clonar):
    return _e(clonacion.clonar_voz, c.consentimiento, c.nombre, c.motor, c.id)


@router.get("/api/voces/auditoria")
def voces_auditoria(limite: int = 200):
    return procedencia.auditoria(limite)


@router.post("/api/voces/procedencia/verificar")
def voces_verificar(archivo: UploadFile = File(...)):
    d = tempfile.mkdtemp(prefix="deveyes_ver_")
    try:
        p = _guardar_tmp(archivo, d)
        from .util import leer_metadatos
        return {"marca": procedencia.detectar_marca(p), "metadatos": leer_metadatos(p)}
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ------------------------------------------------------------------ ElevenLabs (opcional)
@router.get("/api/voces/elevenlabs")
def voces_eleven():
    from .motores.elevenlabs import config
    return {k: v for k, v in config().items() if not k.startswith("_")}


@router.post("/api/voces/elevenlabs")
def voces_eleven_cfg(c: ElevenCfg):
    from .motores.elevenlabs import config_guardar
    return config_guardar(c.activo, c.clave)


# ------------------------------------------------------------------ Fish Audio (voz de las promos épicas)
@router.get("/api/voces/fish")
def voces_fish():
    """{configurada, activo, disponible, clave_de, modelo, velocidad, voz_defecto, voces, modelos}: nunca la llave."""
    from .motores.fish import config
    return config()


@router.post("/api/voces/fish")
def voces_fish_cfg(c: FishCfg):
    from .motores.fish import config_guardar, probar_clave
    out = _e(config_guardar, c.activo, c.clave, c.modelo, c.velocidad, c.voz_defecto, c.voces, c.borrar_clave)
    if c.probar:
        out["prueba"] = probar_clave()
    return out


# ------------------------------------------------------------------ elección de tomas
@router.post("/api/voces/tomas")
def voces_tomas(t: Tomas):
    """La mejor de N tomas (cada toma es una petición al motor). Devuelve una locución como /api/voces/decir."""
    from .tomas import voz_con_tomas
    return _e(voz_con_tomas, t.texto, t.voz, n=t.n, hueco_s=t.hueco_s, marca_fonetica=t.marca_fonetica,
              redacciones=t.redacciones, emocion=t.emocion)


# ------------------------------------------------------------------ plan del proyecto
def _proy(pid: str):
    from videostudio.pipeline.proyecto import PROYECTOS_DEFECTO, Proyecto
    carpeta = os.path.join(PROYECTOS_DEFECTO, pid)
    if os.sep in pid or "/" in pid or not os.path.isfile(os.path.join(carpeta, "proyecto.json")):
        raise HTTPException(404, f"No existe el proyecto '{pid}'")
    return Proyecto(carpeta)


@router.get("/api/voces/plan/{pid}")
def voces_plan_listar(pid: str):
    return {"locuciones": P.locuciones(_proy(pid).plan() or {})}


@router.post("/api/voces/plan/{pid}/agregar")
def voces_plan_agregar(pid: str, a: AlPlan):
    proy = _proy(pid)
    plan = proy.plan()
    if plan is None:
        raise HTTPException(404, "Todavía no hay plan")
    if a.id:
        r = resultado(a.id) if ruta_de(a.id) else None
        if not r:
            raise HTTPException(404, "No existe esa locución")
    elif a.tomas > 0:
        from .tomas import voz_con_tomas
        r = _e(voz_con_tomas, a.texto or "", a.voz, n=a.tomas, hueco_s=a.hueco_s, marca_fonetica=a.marca_fonetica,
               redacciones=a.redacciones, emocion=a.emocion)
    else:
        r = _e(_voz, a.texto or "", a.voz, emocion=a.emocion, efectos=a.efectos, proyecto=pid)
    ruta = P.copiar_a_proyecto(r, proy.ruta())
    info = P.agregar_a_plan(plan, r, a.en, a.volumen, a.subtitulos, ruta=ruta)
    v = proy.guardar_version(plan, "voz_ia", resumen=f"Voz IA: {r['texto'][:60]}")
    return {"locucion": r, **info, "version": v}


@router.delete("/api/voces/plan/{pid}/{rid}")
def voces_plan_quitar(pid: str, rid: str):
    proy = _proy(pid)
    plan = proy.plan() or {}
    n = P.quitar_de_plan(plan, rid)
    if n:
        proy.guardar_version(plan, "voz_ia_quitar")
    return {"quitadas": n}
