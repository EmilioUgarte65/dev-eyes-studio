# -*- coding: utf-8 -*-
"""Endpoints del motor de animación (router FastAPI; se monta en app/server.py).

GET  /api/anim/tipos                  actores y comportamientos disponibles
GET  /api/anim/presets                lista de presets de un clic
POST /api/anim/preset                 {preset, params} → {escena}
POST /api/anim/validar                {escena} → {errores}
POST /api/anim/cuadro                 {escena, t, escala} → PNG del cuadro exacto (render headless)
POST /api/anim/render                 {escena, salida?, formato, fps, dur, escala} → {id}  (en segundo plano)
GET  /api/anim/render/{id}            {estado, pct, info, archivo, error}
POST /api/anim/firma                  multipart: archivo (imagen o SVG) | texto [+ fuente] → {firma, actor}
GET  /api/anim/recurso?ruta=          sirve un archivo local de imagen/JSON/fuente/modelo para el runtime
"""
from __future__ import annotations

import os
import tempfile
import threading
import uuid

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from . import escena as E
from . import firma as F
from . import presets as P
from . import render as R

router = APIRouter()
_TAREAS: dict[str, dict] = {}
SALIDAS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "salidas", "anim")


@router.get("/api/anim/tipos")
def anim_tipos():
    return {"actores": E.tipos_actor(), "comportamientos": sorted(E.COMPORTAMIENTOS),
            "camara": sorted(E.COMPORTAMIENTOS_CAMARA), "formato": E.FORMATO, "navegador": R.disponible()}


@router.get("/api/anim/presets")
def anim_presets():
    return {"presets": P.lista()}


@router.post("/api/anim/preset")
def anim_preset(cuerpo: dict):
    try:
        return {"escena": P.crear(cuerpo.get("preset", ""), **(cuerpo.get("params") or {}))}
    except KeyError as e:
        raise HTTPException(404, str(e).strip("'\""))
    except TypeError as e:
        raise HTTPException(400, f"parámetros inválidos: {e}")


@router.get("/api/anim/escenas")
def anim_escenas_presets():
    """Presets del compositor de escenas (guion de alto nivel → escena + sonidos)."""
    from .compositor import lista_presets
    return {"presets": lista_presets()}


@router.post("/api/anim/componer")
def anim_componer(cuerpo: dict):
    """{guion, ancho, alto, dur?, carpeta? (proyecto: usa sus medios con rol)} → {escena, sonidos, informe}."""
    from .compositor import componer
    g = cuerpo.get("guion")
    if not isinstance(g, dict):
        raise HTTPException(400, "falta 'guion'")
    medios, carpeta = None, cuerpo.get("carpeta")
    if carpeta and os.path.isfile(os.path.join(carpeta, "proyecto.json")):
        from videostudio.pipeline.proyecto import Proyecto, medios_para_ia
        medios = medios_para_ia(Proyecto(carpeta))
    try:
        r = componer(g, ancho=int(cuerpo.get("ancho", 1920)), alto=int(cuerpo.get("alto", 1080)), dur=cuerpo.get("dur"),
                     medios=medios, fuentes=cuerpo.get("fuentes"),
                     carpeta=os.path.join(carpeta, "escenas") if medios else None)
    except (ValueError, TypeError, KeyError) as e:
        raise HTTPException(400, f"guion inválido: {e}")
    return r


@router.get("/api/anim/apariciones")
def anim_apariciones():
    """Estilos de aparición animada de imágenes (y los de firma descrita)."""
    from .aparicion import lista
    from .firma_estilo import DEFECTO
    return {"estilos": lista(), "firma_opciones": DEFECTO}


@router.post("/api/anim/interpretar")
def anim_interpretar(cuerpo: dict):
    """{tipo: "firma"|"aparicion", texto} → opciones entendidas (para mostrar/ajustar los controles)."""
    from . import aparicion, firma_estilo
    mod = firma_estilo if cuerpo.get("tipo") == "firma" else aparicion
    return {"opciones": mod.interpretar(cuerpo.get("texto") or "")}


@router.post("/api/anim/aparicion")
def anim_aparicion(cuerpo: dict):
    """{imagen (ruta), estilo?, descripcion?, ancho, alto, dur?, ancho_img?, fondo?, forma?, direccion?, color?}
    → {escena, sonidos, info}. Los sonidos van al plan como sfx con archivo (t + t_in del overlay)."""
    from .aparicion import escena as esc_ap
    img = cuerpo.get("imagen")
    if not img or not os.path.isfile(img):
        raise HTTPException(400, "falta 'imagen' (ruta de un archivo que exista)")
    kw = {k: cuerpo[k] for k in ("forma", "direccion", "color", "bloques", "n", "sonido") if k in cuerpo}
    try:
        return esc_ap(img, cuerpo.get("estilo"), cuerpo.get("descripcion"), int(cuerpo.get("ancho", 1920)),
                      int(cuerpo.get("alto", 1080)), cuerpo.get("dur"), cuerpo.get("ancho_img"), cuerpo.get("fondo"), **kw)
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.post("/api/anim/firma_descrita")
def anim_firma_descrita(cuerpo: dict):
    """{texto | trazos | imagen | svg, descripcion?, opciones?, ancho, alto, ancho_firma?}
    → {escena, sonidos, opciones, entendido}. `opciones` (controles del panel) mandan sobre la descripción."""
    from .firma_estilo import escena as esc_f
    try:
        return esc_f(trazos=cuerpo.get("trazos"), texto=cuerpo.get("texto"), imagen=cuerpo.get("imagen"),
                     svg=cuerpo.get("svg"), descripcion=cuerpo.get("descripcion"), opciones=cuerpo.get("opciones"),
                     ancho=int(cuerpo.get("ancho", 1920)), alto=int(cuerpo.get("alto", 1080)),
                     ancho_firma=cuerpo.get("ancho_firma"))
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.post("/api/anim/validar")
def anim_validar(cuerpo: dict):
    return {"errores": E.validar(cuerpo.get("escena"))}


def _escena(cuerpo: dict) -> dict:
    esc = cuerpo.get("escena")
    if esc is None:
        raise HTTPException(400, "falta 'escena'")
    try:
        esc = E.resolver_rutas(E.cargar(esc, cuerpo.get("base_dir")), cuerpo.get("base_dir"))
    except (OSError, ValueError) as e:
        raise HTTPException(400, f"no se pudo leer la escena: {e}")
    errs = E.validar(esc)
    if errs:
        raise HTTPException(422, "; ".join(errs[:8]))
    return esc


@router.post("/api/anim/cuadro")
def anim_cuadro(cuerpo: dict):
    esc = _escena(cuerpo)
    t = float(cuerpo.get("t", 0))
    escala = float(cuerpo.get("escala", 0.5))
    k = E.clave(esc, 0, 0, 0, 0, t) + f"_{escala:g}"
    out = os.path.join(tempfile.gettempdir(), "deveyes_anim_cuadros", f"{k}.png")
    if not os.path.isfile(out):
        try:
            R.renderizar(esc, out, desde=t, escala=escala)
        except R.RenderError as e:
            raise HTTPException(500, str(e))
    return FileResponse(out, media_type="image/png")


@router.post("/api/anim/render")
def anim_render(cuerpo: dict):
    esc = _escena(cuerpo)
    formato = cuerpo.get("formato", "mov").lstrip(".")
    tid = uuid.uuid4().hex[:10]
    salida = cuerpo.get("salida") or os.path.join(SALIDAS, f"escena_{tid}" + ("" if formato == "png" else "." + formato))
    tarea = _TAREAS[tid] = {"id": tid, "estado": "trabajando", "pct": 0.0, "archivo": salida}

    def trabajo():
        try:
            info = R.renderizar(esc, salida, fps=float(cuerpo.get("fps", 30)), dur=cuerpo.get("dur"),
                                escala=float(cuerpo.get("escala", 1.0)),
                                progreso=lambda p: tarea.__setitem__("pct", round(p, 3)))
            tarea.update(estado="listo", pct=1.0, info=info, archivo=info.get("archivo", salida))
        except Exception as e:   # noqa: BLE001 - se reporta a la interfaz
            tarea.update(estado="error", error=str(e))

    threading.Thread(target=trabajo, daemon=True).start()
    return {"id": tid, "archivo": salida}


@router.get("/api/anim/render/{tid}")
def anim_render_estado(tid: str):
    if tid not in _TAREAS:
        raise HTTPException(404, "tarea desconocida")
    return _TAREAS[tid]


@router.post("/api/anim/firma")
async def anim_firma(archivo: UploadFile | None = File(None), texto: str | None = Form(None),
                     fuente: str | None = Form(None), ancho: float = Form(900), color: str = Form("#F4F4F8")):
    try:
        if archivo is not None:
            datos = await archivo.read()
            if (archivo.filename or "").lower().endswith(".svg") or datos[:200].lstrip().startswith((b"<svg", b"<?xml")):
                f = F.desde_svg(datos.decode("utf-8", "replace"))
                params = {"svg": f["svg"]}
            else:
                f = F.desde_imagen(datos)
                params = {"trazos": {"ancho": f["ancho"], "alto": f["alto"], "trazos": f["trazos"]}}
        elif texto:
            f = F.desde_texto(texto, fuente)
            params = {"trazos": {"ancho": f["ancho"], "alto": f["alto"], "trazos": f["trazos"]}}
        else:
            raise HTTPException(400, "manda una imagen/SVG en 'archivo' o un 'texto'")
    except (OSError, ValueError) as e:
        raise HTTPException(400, f"no se pudo leer la firma: {e}")
    actor = {"id": "firma", "tipo": "firma", "x": 960, "y": 540,
             "params": {**params, "ancho": ancho, "color": color, "brillo": True}}
    resumen = {k: v for k, v in f.items() if k not in ("trazos", "svg")}
    return {"firma": resumen, "actor": actor}


@router.get("/api/anim/recurso")
def anim_recurso(ruta: str):
    ext = os.path.splitext(ruta)[1].lower()
    if ext not in R.MIME or ext in (".html", ".js", ".mjs", ".css") or not os.path.isfile(ruta):
        raise HTTPException(404, "recurso no disponible")
    return FileResponse(ruta, media_type=R.MIME[ext])


# ====================================================================== fondos creados por IA (docs/fondos-ia.md)
_TAREAS_FONDO: dict = {}


@router.get("/api/anim/fondos")
def fondos_lista(tipo: str | None = None):
    from .fondos import listar
    from .fondos.imagen import estado
    return {"fondos": listar(tipo), "tipos": ["svg", "pixel", "shader", "3d"], "imagen": estado()}


@router.get("/api/anim/fondos/tarea/{tid}")
def fondos_tarea(tid: str):
    if tid not in _TAREAS_FONDO:
        raise HTTPException(404, "no existe la tarea")
    return _TAREAS_FONDO[tid]


def _tarea_fondo(fn, **kw) -> dict:
    tid = uuid.uuid4().hex[:10]
    _TAREAS_FONDO[tid] = t = {"id": tid, "estado": "trabajando", "fondo": None, "error": None}

    def trabajo():
        try:
            t["fondo"] = fn(**kw)
            t["estado"] = "listo"
        except Exception as e:  # noqa: BLE001
            t.update(estado="error", error=str(e)[:500])
    threading.Thread(target=trabajo, daemon=True).start()
    return t


@router.post("/api/anim/fondos/crear")
def fondos_crear(cuerpo: dict):
    """{descripcion, tipo: svg|pixel|shader|3d, ancho, alto, modelo?, reusar?} → tarea (consultar /fondos/tarea/{id})."""
    from .fondos import crear
    if not (cuerpo.get("descripcion") or "").strip():
        raise HTTPException(400, "falta 'descripcion'")
    return _tarea_fondo(crear, descripcion=cuerpo["descripcion"], tipo=cuerpo.get("tipo", "svg"),
                        ancho=int(cuerpo.get("ancho", 1920)), alto=int(cuerpo.get("alto", 1080)),
                        modelo=cuerpo.get("modelo"), reusar=cuerpo.get("reusar", True))


@router.post("/api/anim/fondos/{fid}/variante")
def fondos_variante(fid: str, cuerpo: dict):
    from .fondos import variante
    return _tarea_fondo(variante, fid=fid, instruccion=cuerpo.get("instruccion") or "", modelo=cuerpo.get("modelo"))


@router.get("/api/anim/fondos/{fid}")
def fondos_obtener(fid: str):
    from .fondos import cargar
    try:
        return cargar(fid)
    except (KeyError, OSError):
        raise HTTPException(404, "no existe el fondo")


@router.get("/api/anim/fondos/{fid}/vista")
def fondos_vista(fid: str):
    from .fondos import ruta
    p = os.path.join(os.path.dirname(ruta(fid)), "vista.png")
    if not os.path.isfile(p):
        p = os.path.join(os.path.dirname(ruta(fid)), "imagen.png")
    if not os.path.isfile(p):
        raise HTTPException(404, "sin vista previa")
    return FileResponse(p, media_type="image/png")


@router.post("/api/anim/fondos/{fid}/actor")
def fondos_actor(fid: str, cuerpo: dict):
    """{ancho, alto} → actor listo para insertar en una escena (z = -100)."""
    from .fondos import actor
    return {"actor": actor(fid, int(cuerpo.get("ancho", 1920)), int(cuerpo.get("alto", 1080)))}


@router.delete("/api/anim/fondos/{fid}")
def fondos_borrar(fid: str):
    from .fondos import borrar
    return {"ok": borrar(fid)}


@router.post("/api/anim/fondos/imagen")
def fondos_imagen(cuerpo: dict):
    """Fondo como imagen de pago. Sin confirmar: {ok: false, motivo: "confirmar"|"Configura tu clave de OpenAI",
    estimacion}. Con confirmar=true genera (si cabe en el tope)."""
    from .fondos.imagen import generar
    return generar(cuerpo.get("descripcion") or "", int(cuerpo.get("ancho", 1920)), int(cuerpo.get("alto", 1080)),
                   cuerpo.get("calidad"), confirmar=bool(cuerpo.get("confirmar")))


@router.post("/api/anim/fondos/imagen/clave")
def fondos_imagen_clave(cuerpo: dict):
    from .fondos.imagen import estado, guardar_clave
    try:
        guardar_clave(cuerpo.get("clave") or "", cuerpo.get("proveedor", "openai"))
    except ValueError as e:
        raise HTTPException(400, str(e))
    return estado()


@router.put("/api/anim/fondos/imagen/config")
def fondos_imagen_config(cuerpo: dict):
    from .fondos.imagen import guardar_config
    return guardar_config(cuerpo)


# ====================================================================== interacciones (docs/interacciones.md §3)
@router.get("/api/anim/interacciones/tipos")
def interacciones_tipos():
    from . import interacciones as I
    return {"predisenadas": list(I.PREDISENADAS), "disparadores": list(I.DISPARADORES), "acciones": list(I.ACCIONES_REGLA),
            "miradas": ["mira", "sigue", "huye"], "parenting": "pegar"}


@router.post("/api/anim/interacciones/interpretar")
def interacciones_interpretar(cuerpo: dict):
    """{texto} → {"interacciones": [...]} (lo que entiende la app de una descripción en lenguaje alto)."""
    from . import interacciones as I
    return {"interacciones": I.normalizar([str(cuerpo.get("texto") or "")])}
