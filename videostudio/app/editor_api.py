# -*- coding: utf-8 -*-
"""API HTTP del editor de línea de tiempo (pestaña "Editor"). La lógica está en videostudio/editor.

Rutas bajo /api/proyectos/{pid}/editor y /api/editor. Cada edición:
  1. comprueba que el cliente editó la versión vigente (`base` = hash del plan; si no, 409 y el cliente recarga),
  2. aplica la operación (editor.operaciones), 3. valida con el motor + análisis + efectos y
  4. guarda en plan.json y en plan.history (las ediciones de una misma sesión se juntan en una versión).
Una edición que agrega errores de validación se rechaza (422) y el plan no cambia.
"""
from __future__ import annotations

import json
import os
import threading
import urllib.parse

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel

from videostudio.editor import guardado, medios, modelo, proxies, rango, texto_vivo
from videostudio.editor import catalogo as _catalogo
from videostudio.editor.operaciones import OpError, aplicar
from videostudio.pipeline.proyecto import PROYECTOS_DEFECTO, Proyecto

router = APIRouter()
_locks: dict[str, threading.Lock] = {}
_lock_locks = threading.Lock()


def _lock(pid: str) -> threading.Lock:
    with _lock_locks:
        return _locks.setdefault(pid, threading.Lock())


def _proy(pid: str) -> Proyecto:
    carpeta = os.path.join(PROYECTOS_DEFECTO, pid)
    if os.sep in pid or "/" in pid or not os.path.isfile(os.path.join(carpeta, "proyecto.json")):
        raise HTTPException(404, f"No existe el proyecto '{pid}'")
    return Proyecto(carpeta)


def _server():
    from videostudio.app import server
    return server


def _tarea_bloquea(pid: str, proy: Proyecto) -> str | None:
    """Nombre de la tarea en curso que impide editar (generar/ajustar reescriben el plan)."""
    if not _server()._ocupado(pid):
        return None
    t = proy.estado().get("tarea")
    return t if t in ("generar", "ajustar") else None


def _plan(proy: Proyecto) -> dict:
    p = proy.plan()
    if p is None:
        raise HTTPException(404, "Todavía no hay plan: genera uno en la pestaña 'Generar y ajustar'")
    return p


def _fuentes(plan: dict, proy: Proyecto) -> dict:
    out = {}
    for a, v in (plan.get("fuentes") or {}).items():
        ruta, rec = medios.resolver_fuente(plan, a, proy.carpeta)
        tipo = medios.tipo_archivo(ruta or (v if isinstance(v, str) else v.get("ruta", "")))
        out[a] = {"ruta": ruta, "existe": bool(ruta), "tipo": tipo, "recorte": rec,
                  "dur": medios.duracion(ruta) if ruta and tipo in ("video", "musica") else None}
    return out


def _ruta_sfx(proy: Proyecto, archivo: str) -> str:
    r = os.path.expandvars(str(archivo))
    return os.path.normpath(r if os.path.isabs(r) else os.path.join(proy.carpeta, r))


def _vista(proy: Proyecto, plan: dict) -> dict:
    v = modelo.vista(plan)
    for s in v.get("sfx") or []:          # sfx con archivo propio: su duración real (WAV/MP3)
        if s.get("archivo"):
            d = medios.duracion(_ruta_sfx(proy, s["archivo"]))
            if d:
                s["dur"] = round(d, 3)
    return v


def _respuesta(proy: Proyecto, plan: dict, extra: dict | None = None) -> dict:
    errores, avisos = guardado.validar(proy, plan)
    act = guardado.version_actual(proy)
    return {"plan": plan, "hash": guardado.hash_plan(plan), "vista": _vista(proy, plan),
            "fuentes": _fuentes(plan, proy), "errores": errores, "avisos": avisos,
            "version": act and {k: act.get(k) for k in ("n", "accion", "sesion", "resumen", "ts")},
            **(extra or {})}


# ====================================================================== estado y edición
@router.get("/api/proyectos/{pid}/editor")
def editor_estado(pid: str):
    proy = _proy(pid)
    return _respuesta(proy, _plan(proy), {"medios": proy.medios(), "bloqueado": _tarea_bloquea(pid, proy)})


class Op(BaseModel):
    op: dict
    base: str
    sesion: str


class PlanEntero(BaseModel):
    plan: dict
    base: str
    sesion: str
    desc: str = "deshacer/rehacer"


def _guardar(pid: str, proy: Proyecto, base: str, sesion: str, calcular):
    """calcular(plan_actual) -> (plan_nuevo, info). Valida, compara errores y guarda."""
    t = _tarea_bloquea(pid, proy)
    if t:
        raise HTTPException(409, f"Claude está trabajando en el plan ({t}); espera a que termine")
    with _lock(pid):
        actual = _plan(proy)
        if guardado.hash_plan(actual) != base:
            return JSONResponse({"detail": "El plan cambió fuera del editor (p. ej. un ajuste de Claude). "
                                           "Se recargó la versión actual.", "conflicto": True}, status_code=409)
        try:
            nuevo, info = calcular(actual)
        except OpError as e:
            raise HTTPException(400, str(e))
        err0, _ = guardado.validar(proy, actual)
        err1, av1 = guardado.validar(proy, nuevo)
        if len(err1) > len(err0):
            nuevos = [e for e in err1 if e not in err0] or err1
            return JSONResponse({"detail": "El cambio deja el plan con errores:\n- " + "\n- ".join(nuevos[:6]),
                                 "errores": nuevos}, status_code=422)
        guardado.guardar(proy, nuevo, sesion, info.get("desc", "edición"),
                         {"errores": err1, "avisos": av1[:20], "valido_a_la_primera": not err1, "editor": True})
        try:   # la conversación con la IA se entera en el siguiente mensaje (no se llama a Claude aquí)
            from videostudio.chat import Chat
            Chat(proy).evento_edicion(actual, nuevo, info.get("desc", ""))
        except Exception:
            pass
        return _respuesta(proy, nuevo, {"info": info})


@router.post("/api/proyectos/{pid}/editor/op")
def editor_op(pid: str, d: Op):
    proy = _proy(pid)
    ctx = {}

    def calc(actual):
        ctx["duraciones"] = medios.duraciones_fuentes(actual, proy.carpeta)
        return aplicar(actual, d.op, ctx)
    return _guardar(pid, proy, d.base, d.sesion, calc)


@router.put("/api/proyectos/{pid}/editor/plan")
def editor_plan(pid: str, d: PlanEntero):
    proy = _proy(pid)
    if not d.plan.get("timeline"):
        raise HTTPException(400, "El plan no tiene timeline")
    return _guardar(pid, proy, d.base, d.sesion, lambda actual: (d.plan, {"desc": d.desc, "avisos": []}))


# ====================================================================== visor
def _jpeg(b: bytes, info: dict | None = None) -> Response:
    h = {"Cache-Control": "no-store"}
    if info:
        h["X-Info"] = urllib.parse.quote(json.dumps(info, ensure_ascii=False))
    return Response(b, media_type="image/jpeg", headers=h)


@router.get("/api/proyectos/{pid}/editor/cuadro")
def editor_cuadro(pid: str, t: float, w: int = 640):
    proy = _proy(pid)
    try:
        b, info = medios.cuadro_timeline(_plan(proy), t, proy.carpeta, max(64, min(1280, w)))
    except FileNotFoundError as e:
        raise HTTPException(404, str(e))
    return _jpeg(b, info)


@router.get("/api/proyectos/{pid}/editor/miniatura")
def editor_miniatura(pid: str, fuente: str, t: float = 0.0, w: int = 160):
    proy = _proy(pid)
    plan = proy.plan() or {}
    ruta, rec = medios.resolver_fuente(plan, fuente, proy.carpeta)
    if not ruta:
        m = next((x for x in proy.medios() if os.path.normcase(x["ruta"]) == os.path.normcase(fuente)), None)
        ruta, rec = (m["ruta"], 0) if m else (None, 0)
    if not ruta:
        raise HTTPException(404, "No existe la fuente")
    if medios.tipo_archivo(ruta) == "imagen":
        return FileResponse(ruta)
    try:
        return FileResponse(medios.cuadro(ruta, t, max(32, min(640, w)), rec), media_type="image/jpeg",
                            headers={"Cache-Control": "max-age=86400"})
    except FileNotFoundError as e:
        raise HTTPException(404, str(e))


def _url_png(ruta: str) -> str:
    return "/api/editor/png?ruta=" + urllib.parse.quote(ruta)


@router.get("/api/proyectos/{pid}/editor/overlays")
def editor_overlays(pid: str, t: float):
    proy = _proy(pid)
    out = texto_vivo.activos(_plan(proy), t, proy.carpeta)
    for o in out:
        if "png" in o:
            o["url"] = _url_png(o.pop("png"))
    return {"t": t, "overlays": out}


class TextoVivo(BaseModel):
    overlay: dict
    i: int = 0
    t_rel: float | None = None
    estilos: dict | None = None    # estilos en edición (sin guardar)


@router.post("/api/proyectos/{pid}/editor/texto")
def editor_texto(pid: str, d: TextoVivo):
    """PNG del texto tal como lo dibuja el motor (para el visor, mientras se escribe)."""
    proy = _proy(pid)
    plan = dict(_plan(proy))
    if d.estilos:
        plan["estilos"] = {**(plan.get("estilos") or {}), **d.estilos}
    try:
        ruta, geo = texto_vivo.render_overlay(plan, d.overlay, d.i, proy.carpeta, d.t_rel)
    except Exception as e:
        raise HTTPException(400, str(e))
    with open(ruta, "rb") as fh:
        b = fh.read()
    return Response(b, media_type="image/png", headers={"X-Geom": json.dumps(geo), "Cache-Control": "no-store"})


@router.get("/api/editor/png")
def editor_png(ruta: str):
    real = os.path.abspath(ruta)
    from videostudio.engine.cache import CACHE_DEFECTO
    raices = [os.path.abspath(medios.CACHE), os.path.abspath(CACHE_DEFECTO)]
    if not any(os.path.normcase(real).startswith(os.path.normcase(r)) for r in raices) or not os.path.isfile(real):
        raise HTTPException(404)
    return FileResponse(real, media_type="image/png", headers={"Cache-Control": "max-age=3600"})


@router.get("/api/proyectos/{pid}/editor/onda")
def editor_onda(pid: str, fuente: str, por_s: int = 40):
    proy = _proy(pid)
    ruta, _ = medios.resolver_fuente(proy.plan() or {}, fuente, proy.carpeta)
    if not ruta:
        raise HTTPException(404, "No existe la fuente")
    return medios.forma_onda(ruta, max(10, min(200, por_s)))


# ====================================================================== vista previa de un rango
class Rango(BaseModel):
    a: float
    b: float


@router.post("/api/proyectos/{pid}/editor/rango")
def editor_rango(pid: str, d: Rango):
    srv = _server()
    proy = _proy(pid)
    if srv._ocupado(pid):
        raise HTTPException(409, "Ya hay una tarea en curso en este proyecto")
    nativo = _rango_nativo()
    if nativo:
        ruta_plan = proy.ruta("plan.json")
        if d.b - d.a < 0.2:
            raise HTTPException(400, "El rango es demasiado corto (mínimo 0.2 s)")
    else:
        try:
            sub = rango.subplan(_plan(proy), d.a, d.b)
        except ValueError as e:
            raise HTTPException(400, str(e))
        ruta_plan = proy.ruta(".editor_rango.plan.json")
        with open(ruta_plan, "w", encoding="utf-8") as fh:
            json.dump(sub, fh, ensure_ascii=False, indent=1)
    salida = proy.ruta("salidas", "rango.mp4")

    def correr():
        from videostudio.pipeline.pasos import Reporte
        rep = Reporte(proy, "preview_rango", ["preview"], log=lambda m: print(f"[{pid}] {m}", flush=True))
        try:
            from videostudio.engine.render import render
            rep.empezar("preview", f"rango {d.a:.2f}-{d.b:.2f} s")
            pesos = {"tomas": (0.0, 0.55), "union": (0.55, 0.65), "audio": (0.65, 0.7), "png": (0.7, 0.72),
                     "final": (0.72, 1.0)}

            def prog(etapa, f):
                a, b = pesos.get(etapa, (0, 1))
                rep.progreso("preview", a + (b - a) * f, f"{etapa} {int(f * 100)}%")
            kw = {"rango": (d.a, d.b)} if nativo else {}
            info = render(ruta_plan, salida, preview=True, log=lambda m: rep.log("   " + m), progreso=prog, **kw)
            rep.terminar("preview", f"{info['resolucion']} · {info['tiempos_s']['total']} s")
            rep.d["rango"] = [d.a, d.b]
            rep.cerrar(True)
        except Exception as e:
            rep.log(f"ERROR: {e}")
            rep.cerrar(False, str(e))
    th = threading.Thread(target=correr, name=f"rango-{pid}", daemon=True)
    srv._tareas[pid] = th
    th.start()
    return {"ok": True}


def _rango_nativo() -> bool:
    """True si engine.render acepta rango=(a, b) (render nativo de un tramo; si no, se usa el sub-plan)."""
    import inspect
    from videostudio.engine.render import render
    return "rango" in inspect.signature(render).parameters


@router.get("/api/proyectos/{pid}/editor/rango/video")
def editor_rango_video(pid: str):
    ruta = _proy(pid).ruta("salidas", "rango.mp4")
    if not os.path.isfile(ruta):
        raise HTTPException(404, "Todavía no hay vista previa del rango")
    return FileResponse(ruta, media_type="video/mp4", headers={"Cache-Control": "no-store"})


# ====================================================================== catálogo
_cat = {}


@router.get("/api/editor/catalogo")
def editor_catalogo(request: Request):
    if "c" not in _cat:
        c = _catalogo.catalogo()
        c["tipografias"] = texto_vivo.fuentes_sistema()
        _cat["c"] = c
    return _cat["c"]


# ====================================================================== reproducción en vivo
@router.get("/api/proyectos/{pid}/editor/proxies")
def editor_proxies(pid: str, generar: bool = False):
    """Estado de los proxies de baja resolución ({alias: {estado, pct}}); generar=1 lanza los que falten."""
    proy = _proy(pid)
    return {"proxies": proxies.proxies_plan(_plan(proy), proy.carpeta, generar)}


@router.get("/api/proyectos/{pid}/editor/proxy")
def editor_proxy(pid: str, fuente: str):
    proy = _proy(pid)
    ruta = proxies.archivo_proxy(_plan(proy), fuente, proy.carpeta)
    if not ruta:
        raise HTTPException(404, "Proxy no disponible")
    return FileResponse(ruta, media_type="video/mp4", headers={"Cache-Control": "max-age=86400"})


@router.get("/api/proyectos/{pid}/editor/audio")
def editor_audio(pid: str, fuente: str):
    """Archivo de audio (música) tal cual, para mezclarlo en el navegador con WebAudio."""
    proy = _proy(pid)
    ruta, _ = medios.resolver_fuente(_plan(proy), fuente, proy.carpeta)
    if not ruta or not os.path.isfile(ruta):
        raise HTTPException(404, "No existe la fuente")
    return FileResponse(ruta, headers={"Cache-Control": "max-age=86400"})


@router.get("/api/editor/sfx/{tipo}")
def editor_sfx(tipo: str):
    try:
        return FileResponse(proxies.sfx_wav(tipo), media_type="audio/wav", headers={"Cache-Control": "max-age=86400"})
    except KeyError:
        raise HTTPException(404, "SFX desconocido")


@router.get("/api/proyectos/{pid}/editor/overlays_todos")
def editor_overlays_todos(pid: str):
    proy = _proy(pid)
    out = texto_vivo.todos(_plan(proy), proy.carpeta)
    for o in out:
        if "png" in o:
            o["url"] = _url_png(o.pop("png"))
    return {"overlays": out}


# ====================================================================== versiones (con miniatura)
_DESC_ACCION = {"generar": "Primera versión creada por la IA", "edicion": "Cambios hechos en el editor",
                "ajuste": "Ajuste pedido a la IA"}


@router.get("/api/proyectos/{pid}/editor/versiones")
def editor_versiones(pid: str):
    proy = _proy(pid)
    out = []
    for v in reversed(proy.historial()):
        cer = v.get("cerebro") or {}
        usos = [cer.get("uso") or {}] + [ll.get("uso") or {} for ll in cer.get("llamadas") or []]
        tokens = sum(int(u.get(k, 0) or 0) for u in usos for k in ("entrada", "salida", "cache_lectura", "cache_escritura"))
        out.append({"n": v["n"], "accion": v.get("accion"), "ts": v.get("ts"), "actual": v.get("actual"),
                    "descripcion": v.get("resumen") or v.get("instruccion") or _DESC_ACCION.get(v.get("accion"), ""),
                    "instruccion": v.get("instruccion"), "tokens": tokens or None})
    return {"versiones": out}


@router.get("/api/proyectos/{pid}/editor/version_mini")
def editor_version_mini(pid: str, n: int, w: int = 160):
    proy = _proy(pid)
    try:
        plan = proy.version(n)["plan"]
    except (KeyError, TypeError):
        raise HTTPException(404, "No existe la versión")
    t = max(0.0, modelo.total(plan) * 0.35)
    try:
        b, _ = medios.cuadro_timeline(plan, t, proy.carpeta, max(64, min(320, w)))
    except Exception as e:
        raise HTTPException(404, str(e))
    return Response(b, media_type="image/jpeg", headers={"Cache-Control": "max-age=3600"})


# ====================================================================== exportar a Premiere / DaVinci
_export: dict[str, dict] = {}
ETAPAS_EXPORT = ["tomas", "capas", "overlays", "audio", "listo"]


class Exportar(BaseModel):
    formato: str = "todos"
    destino: str | None = None


@router.post("/api/proyectos/{pid}/editor/exportar")
def editor_exportar(pid: str, d: Exportar | None = None):
    d = d or Exportar()
    srv = _server()
    proy = _proy(pid)
    if srv._ocupado(pid):
        raise HTTPException(409, "Ya hay una tarea en curso en este proyecto")
    _plan(proy)
    import datetime as _dt
    destino = d.destino or proy.ruta("exportar", _dt.datetime.now().strftime("%Y-%m-%d_%H%M%S"))
    _export[pid] = {"estado": "en_curso", "destino": destino, "etapa": "tomas", "pct": 0.0}

    def correr():
        from videostudio.pipeline.pasos import Reporte
        rep = Reporte(proy, "exportar", ["exportar"], log=lambda m: print(f"[{pid}] {m}", flush=True))
        try:
            from videostudio.exportar import exportar_proyecto
            rep.empezar("exportar", "Premiere / DaVinci")

            def prog(etapa, f):
                k = ETAPAS_EXPORT.index(etapa) if etapa in ETAPAS_EXPORT else 0
                tot = min(1.0, (k + max(0.0, min(1.0, float(f or 0)))) / (len(ETAPAS_EXPORT) - 1))
                _export[pid].update(etapa=etapa, pct=round(tot, 3))
                rep.progreso("exportar", tot, f"{etapa} {int(float(f or 0) * 100)}%")
            info = exportar_proyecto(proy.ruta("plan.json"), destino, d.formato, progreso=prog,
                                     log=lambda m: rep.log("   " + str(m)))
            val = (info or {}).get("validacion") or {}
            _export[pid].update(estado="listo", pct=1.0, ok=bool(val.get("ok")),
                                leeme=os.path.isfile(os.path.join(destino, "LEEME.txt")),
                                validacion=json.loads(json.dumps(val, default=str)))
            rep.terminar("exportar", "validación OK" if val.get("ok") else "validación con avisos")
            rep.cerrar(True)
            from videostudio.chat import registrar_evento
            registrar_evento(proy, "exportar", f"Exportó el proyecto para Premiere/DaVinci ({d.formato}).",
                             clave="exportar")
        except Exception as e:
            _export[pid].update(estado="error", error=str(e))
            rep.log(f"ERROR: {e}")
            rep.cerrar(False, str(e))
    th = threading.Thread(target=correr, name=f"exportar-{pid}", daemon=True)
    srv._tareas[pid] = th
    th.start()
    return {"ok": True, "destino": destino}


@router.get("/api/proyectos/{pid}/editor/exportar")
def editor_exportar_estado(pid: str):
    return _export.get(pid) or {"estado": "ninguno"}


class Abrir(BaseModel):
    que: str = "carpeta"      # carpeta | leeme


@router.post("/api/proyectos/{pid}/editor/exportar/abrir")
def editor_exportar_abrir(pid: str, d: Abrir):
    """Abre la carpeta de la última exportación (o su LEEME.txt) en el Explorador de Windows."""
    e = _export.get(pid) or {}
    proy = _proy(pid)
    destino = e.get("destino")
    if not destino or not os.path.isdir(destino):
        raise HTTPException(404, "Todavía no hay exportación")
    if not os.path.normcase(os.path.abspath(destino)).startswith(os.path.normcase(os.path.abspath(proy.carpeta))):
        raise HTTPException(403)
    import subprocess
    leeme = os.path.join(destino, "LEEME.txt")
    if d.que == "leeme" and os.path.isfile(leeme) and hasattr(os, "startfile"):
        os.startfile(leeme)
    else:
        subprocess.Popen(["explorer", os.path.normpath(destino)])
    return {"ok": True}


@router.get("/api/proyectos/{pid}/editor/exportar/leeme")
def editor_exportar_leeme(pid: str):
    e = _export.get(pid) or {}
    p = os.path.join(e.get("destino") or "", "LEEME.txt")
    if not os.path.isfile(p):
        raise HTTPException(404, "No hay LEEME")
    return FileResponse(p, media_type="text/plain; charset=utf-8")


# ====================================================================== formatos (30-sep-2026, engine/formatos.py)
@router.get("/api/editor/formatos")
def editor_formatos(ancho: int = 1920, alto: int = 1080, plataforma: str | None = None):
    """Área segura, zonas de interfaz y posiciones del formato (guías del visor) + la lista de plataformas."""
    from videostudio.engine import formatos as F
    return {"formato": F.info_formato(ancho, alto, plataforma),
            "plataformas": {k: {"nombre": v["nombre"], "ancho": v["ancho"], "alto": v["alto"]}
                            for k, v in F.PRESETS.items()},
            "versiones": list(F.FORMATOS_VERSION)}


class VersionFormato(BaseModel):
    formato: str = "9:16"
    plataforma: str | None = None


@router.post("/api/proyectos/{pid}/editor/version_formato")
def editor_version_formato(pid: str, d: VersionFormato):
    """"Crear versión para…": duplica el plan como versión nueva adaptada al formato (pipeline/formatos.py)."""
    from videostudio.pipeline.formatos import crear_version_proyecto
    proy = _proy(pid)
    t = _tarea_bloquea(pid, proy)
    if t:
        raise HTTPException(409, f"Claude está trabajando en el plan ({t}); espera a que termine")
    with _lock(pid):
        try:
            r = crear_version_proyecto(proy, d.formato, d.plataforma)
        except ValueError as e:
            raise HTTPException(400, str(e))
    return _respuesta(proy, _plan(proy), {"info": {"desc": f"versión {d.formato}", "cambios": r["cambios"]}})


# ====================================================================== paridad Premiere: bandejas, voz, estabilizar
class Bandejas(BaseModel):
    bandejas: list = []
    asignacion: dict = {}
    vista: dict = {}


def _ruta_bandejas(proy: Proyecto) -> str:
    return os.path.join(proy.carpeta, "editor_bandejas.json")


@router.get("/api/proyectos/{pid}/editor/bandejas")
def editor_bandejas(pid: str):
    """Bandejas (carpetas) del panel Proyecto: [{id, nombre, color}] y asignación {ruta_normalizada: id}."""
    proy = _proy(pid)
    try:
        with open(_ruta_bandejas(proy), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {"bandejas": [], "asignacion": {}, "vista": {}}


@router.put("/api/proyectos/{pid}/editor/bandejas")
def editor_bandejas_guardar(pid: str, d: Bandejas):
    proy = _proy(pid)
    datos = {"bandejas": d.bandejas[:200], "asignacion": dict(list(d.asignacion.items())[:5000]), "vista": d.vista}
    tmp = _ruta_bandejas(proy) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(datos, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, _ruta_bandejas(proy))
    return datos


@router.post("/api/proyectos/{pid}/editor/grabar")
async def editor_grabar(pid: str, archivo: UploadFile = File(...), nombre: str = Form("")):
    """Voz en off grabada con el micrófono (MediaRecorder, webm/opus): se convierte a WAV 48 kHz en media/ y se
    agrega a los medios del proyecto con rol «voz». Devuelve el medio y su duración."""
    import subprocess
    import time as _time
    proy = _proy(pid)
    os.makedirs(proy.ruta("media"), exist_ok=True)
    base = (nombre or f"voz_{_time.strftime('%Y%m%d_%H%M%S')}").replace("/", "_").replace("\\", "_")
    crudo = proy.ruta("media", base + ".grabando")
    with open(crudo, "wb") as fh:
        while True:
            b = await archivo.read(1 << 20)
            if not b:
                break
            fh.write(b)
    dest = proy.ruta("media", base + ".wav")
    p = subprocess.run(["ffmpeg", "-hide_banner", "-v", "error", "-y", "-i", crudo, "-ac", "1", "-ar", "48000",
                        "-c:a", "pcm_s16le", dest], capture_output=True, text=True, creationflags=medios._NO_VENTANA)
    try:
        os.remove(crudo)
    except OSError:
        pass
    if p.returncode != 0 or not os.path.exists(dest):
        raise HTTPException(400, "No se pudo convertir la grabación: " + (p.stderr or "")[-300:])
    try:
        m = proy.agregar_medio(dest, "voz", nota="Voz en off grabada en el editor")
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {**m, "ruta": dest, "dur": medios.duracion(dest)}


class Estabilizar(BaseModel):
    fuente: str
    inicio: float = 0.0
    dur: float
    suavizado: int = 15
    zoom: int = 0


@router.post("/api/proyectos/{pid}/editor/estabilizar")
def editor_estabilizar(pid: str, d: Estabilizar):
    """Lanza la estabilización (vid.stab, dos pasadas) del tramo [inicio, inicio+dur] de una fuente."""
    from videostudio.editor import estabilizar as est
    proy = _proy(pid)
    if not est.disponible():
        raise HTTPException(501, "Tu ffmpeg no trae vid.stab (vidstabdetect/vidstabtransform)")
    ruta, rec = medios.resolver_fuente(_plan(proy), d.fuente, proy.carpeta)
    if not ruta or not os.path.isfile(ruta):
        raise HTTPException(404, "No existe el video de ese clip")
    if medios.tipo_archivo(ruta) != "video":
        raise HTTPException(400, "Solo se estabilizan clips de video")
    k = est.estabilizar(ruta, rec, max(0.0, d.inicio), max(0.1, d.dur), max(1, min(120, d.suavizado)), d.zoom)
    return {"clave": k, **est.estado(k)}


@router.get("/api/proyectos/{pid}/editor/estabilizar")
def editor_estabilizar_estado(pid: str, clave: str):
    from videostudio.editor import estabilizar as est
    _proy(pid)
    e = est.estado(clave)
    if e.get("ruta"):
        e["ruta"] = e["ruta"].replace("\\", "/")
    return e


@router.get("/api/proyectos/{pid}/editor/audio_ext")
def editor_audio_ext(pid: str, fuente: str):
    """Audio de cualquier fuente (también de un video) como M4A ligero para WebAudio (caché del editor)."""
    import subprocess
    proy = _proy(pid)
    ruta, _ = medios.resolver_fuente(_plan(proy), fuente, proy.carpeta)
    if not ruta or not os.path.isfile(ruta):
        raise HTTPException(404, "No existe la fuente")
    if medios.tipo_archivo(ruta) == "musica" and ruta.lower().endswith((".wav", ".mp3", ".m4a", ".ogg")):
        return FileResponse(ruta, headers={"Cache-Control": "max-age=86400"})
    out = medios._ruta_cache("audio_ext", medios._id(ruta) + ".m4a")
    if not os.path.exists(out):
        tmp = out[:-4] + ".tmp.m4a"
        p = subprocess.run(["ffmpeg", "-hide_banner", "-v", "error", "-y", "-i", ruta, "-vn", "-ac", "2", "-ar", "48000",
                            "-c:a", "aac", "-b:a", "128k", tmp], capture_output=True, text=True,
                           creationflags=medios._NO_VENTANA)
        if p.returncode != 0:
            raise HTTPException(404, "Esta fuente no tiene audio")
        os.replace(tmp, out)
    return FileResponse(out, media_type="audio/mp4", headers={"Cache-Control": "max-age=86400"})


@router.get("/api/editor/modulos")
def editor_modulos():
    """Módulos opcionales del editor que existen en static/ (de otros equipos): el editor solo carga los que hay."""
    base = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
    opcionales = ["editor_guias.js", "plugins_panel.js", "estilo_panel.js", "voces_panel.js"]
    return {"modulos": [m for m in opcionales if os.path.isfile(os.path.join(base, m))]}


@router.get("/api/proyectos/{pid}/editor/sfx_archivo")
def editor_sfx_archivo(pid: str, i: int):
    """Archivo de un sfx con `archivo` propio (blips y efectos de las escenas), para WebAudio."""
    proy = _proy(pid)
    sfx = (_plan(proy).get("sfx") or [])
    if not 0 <= i < len(sfx) or not sfx[i].get("archivo"):
        raise HTTPException(404, "Ese sonido no tiene archivo")
    ruta = _ruta_sfx(proy, sfx[i]["archivo"])
    if not os.path.isfile(ruta):
        raise HTTPException(404, "No existe el archivo del sonido")
    return FileResponse(ruta, headers={"Cache-Control": "max-age=3600"})


@router.get("/api/proyectos/{pid}/editor/contenido")
def editor_contenido(pid: str):
    """Mapa de contenido del análisis por tipo de video (analysis/eventos.py, tipo «escena»): tramos anotados de cada
    medio con su etiqueta, confianza y clase (clave | accion | neutra | evitar), con el alias del plan si lo tiene."""
    proy = _proy(pid)
    an = proy.analisis() or {}
    try:
        from videostudio.analysis.eventos import eventos
        evs = eventos(an, ("escena",))
    except Exception:
        evs = []
    plan = proy.plan() or {}
    norm = lambda r: os.path.normcase(os.path.abspath(r)) if r else ""
    alias_de = {}
    for a in (plan.get("fuentes") or {}):
        ruta, _ = medios.resolver_fuente(plan, a, proy.carpeta)
        if ruta:
            alias_de[norm(ruta)] = a
    out = []
    for m in an.get("medios") or []:
        es = [{"t0": e["t0"], "t1": e["t1"], "valor": e["valor"], "conf": e.get("conf", 1), "clase": e.get("clase") or "neutra"}
              for e in evs if e["medio"] == m.get("id")]
        if es:
            out.append({"id": m.get("id"), "ruta": m.get("ruta"), "alias": alias_de.get(norm(m.get("ruta"))), "tramos": es})
    return {"medios": out}


# ====================================================================== mejoras del editor (5-oct-2026): bloques A, B, C, G, I, J
# Lógica en videostudio/editor/{rapida, director, salida}.py; aquí solo las rutas. Ver docs/editor.md §9.
from videostudio.editor import director as _director, rapida as _rapida, salida as _salida  # noqa: E402

_trans: dict[str, dict] = {}        # pid -> {estado, pct, error, fuentes: {alias: transcripción}}


def _leer_json(ruta: str, defecto):
    try:
        with open(ruta, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return defecto


def _escribir_json(ruta: str, d):
    tmp = ruta + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, ruta)


class Transcribir(BaseModel):
    modelo: str = "small"
    idioma: str = "es"


@router.post("/api/proyectos/{pid}/editor/transcripcion")
def editor_transcribir(pid: str, d: Transcribir | None = None):
    """Transcribe (faster-whisper, con caché) la voz de las fuentes de V1 en segundo plano."""
    d = d or Transcribir()
    proy = _proy(pid)
    plan = _plan(proy)
    e = _trans.get(pid)
    if e and e.get("estado") == "trabajando":
        return {k: v for k, v in e.items() if k != "fuentes"}
    rutas = _rapida.fuentes_con_voz(plan, proy.carpeta)
    if not rutas:
        raise HTTPException(400, "El video no tiene clips con audio para transcribir")
    _trans[pid] = e = {"estado": "trabajando", "pct": 0.0, "error": None, "fuentes": {}, "total": len(rutas)}

    def correr():
        try:
            for n, (a, ruta) in enumerate(rutas.items()):
                e["actual"] = a
                e["fuentes"].update(_rapida.transcribir_fuentes({a: ruta}, d.modelo, d.idioma))
                e["pct"] = round((n + 1) / len(rutas), 3)
            e["estado"] = "listo"
        except Exception as ex:  # noqa: BLE001
            e["estado"], e["error"] = "error", str(ex)[:400]
    threading.Thread(target=correr, name=f"transcribir-{pid}", daemon=True).start()
    return {k: v for k, v in e.items() if k != "fuentes"}


@router.get("/api/proyectos/{pid}/editor/transcripcion")
def editor_transcripcion(pid: str, silencio: float = 0.7, muletillas: bool = True):
    """Palabras de la voz en segundos de SALIDA (se recalculan con el plan actual) y la propuesta de limpieza."""
    proy = _proy(pid)
    e = _trans.get(pid) or {"estado": "falta"}
    base = {k: v for k, v in e.items() if k != "fuentes"}
    if e.get("estado") != "listo":
        return {**base, "palabras": []}
    plan = _plan(proy)
    pal = _rapida.palabras_salida(plan, e["fuentes"])
    return {**base, "palabras": pal, "total": modelo.total(plan),
            "limpieza": _rapida.propuesta_limpieza(pal, modelo.total(plan), silencio, muletillas=muletillas)}


class Escenas(BaseModel):
    fuente: str
    g: int | None = None
    k: int | None = None
    umbral: float = 0.32


@router.post("/api/proyectos/{pid}/editor/escenas")
def editor_escenas(pid: str, d: Escenas):
    """Cambios de escena de una fuente en segundos de SALIDA (los del análisis si existen; si no, ffmpeg scene)."""
    proy = _proy(pid)
    plan = _plan(proy)
    ruta, _ = medios.resolver_fuente(plan, d.fuente, proy.carpeta)
    if not ruta or medios.tipo_archivo(ruta) != "video":
        raise HTTPException(400, "Esa fuente no es un video")
    cortes, origen = None, "ffmpeg"
    for m in (proy.analisis() or {}).get("medios") or []:
        if m.get("ruta") and os.path.normcase(os.path.abspath(m["ruta"])) == os.path.normcase(ruta):
            cortes = (m.get("analisis") or {}).get("cortes")
            origen = "análisis"
    if not cortes:
        cortes = _rapida.escenas_fuente(ruta, d.umbral)
        origen = "ffmpeg"
    return {"origen": origen, "fuente": cortes,
            "salida": _rapida.cortes_de_escena_salida(plan, d.fuente, cortes, d.g, d.k)}


def _ruta_multicam(proy) -> str:
    return proy.ruta("editor_multicam.json")


@router.get("/api/proyectos/{pid}/editor/multicam")
def editor_multicam(pid: str):
    return _leer_json(_ruta_multicam(_proy(pid)), {})


class Multicam(BaseModel):
    fuentes: list[str]
    ref: str | None = None


@router.post("/api/proyectos/{pid}/editor/multicam")
def editor_multicam_sync(pid: str, d: Multicam):
    """Sincroniza varias tomas por su audio (correlación, como PluralEyes) y guarda los desfases."""
    proy = _proy(pid)
    plan = _plan(proy)
    rutas = {}
    for a in d.fuentes:
        r, _ = medios.resolver_fuente(plan, a, proy.carpeta)
        if not r:
            raise HTTPException(400, f"No encuentro el archivo de {a}")
        rutas[a] = r
    try:
        res = _rapida.sincronizar_multicam(rutas, d.ref)
    except ValueError as e:
        raise HTTPException(400, str(e))
    _escribir_json(_ruta_multicam(proy), res)
    return res


@router.get("/api/proyectos/{pid}/editor/proxies_medios")
def editor_proxies_medios(pid: str, generar: bool = True, mb: int = 150):
    """Proxies automáticos al importar: genera la versión ligera de los videos del proyecto que pesan más de `mb`
    MB (aunque todavía no estén en la línea de tiempo)."""
    proy = _proy(pid)
    out = {}
    for m in proy.medios(tipo="video"):
        ruta = m.get("ruta")
        if not ruta or not os.path.isfile(ruta) or os.path.getsize(ruta) <= mb * 1048576:
            continue
        e = proxies.asegurar(ruta, 0) if generar else proxies.estado(ruta, 0)
        out[m.get("nombre") or os.path.basename(ruta)] = {k: v for k, v in e.items() if k != "ruta"}
    return {"proxies": out}


# ---------------------------------------------------------------- B: sugerencias, revisión, versiones, publicar
@router.get("/api/proyectos/{pid}/editor/sugerencias")
def editor_sugerencias(pid: str):
    proy = _proy(pid)
    return {"sugerencias": _director.sugerencias(_plan(proy), proy.analisis())}


@router.get("/api/proyectos/{pid}/editor/revision")
def editor_revision(pid: str):
    proy = _proy(pid)
    return _director.revision(_plan(proy), proy.analisis())


class Publicar(BaseModel):
    ia: bool = False


ESQ_PUB = {"type": "object", "required": ["titulo", "descripcion", "hashtags"],
           "properties": {"titulo": {"type": "string"}, "descripcion": {"type": "string"},
                          "hashtags": {"type": "array", "items": {"type": "string"}}}}


@router.post("/api/proyectos/{pid}/editor/publicacion")
def editor_publicacion(pid: str, d: Publicar | None = None):
    """Título, descripción, hashtags y capítulos. Local (instantáneo) o con la IA (`ia: true`)."""
    d = d or Publicar()
    proy = _proy(pid)
    plan = _plan(proy)
    brief = proy.cuestionario() or {}
    r = _director.publicacion(plan, brief)
    if d.ia:
        try:
            from videostudio.brain import proveedores as pv
            textos = [o.get("texto") for o in plan.get("overlays") or [] if o.get("texto")][:25]
            prompt = ("Escribe en español de México los textos para publicar este video en redes. Devuelve SOLO JSON "
                      '{"titulo": "...", "descripcion": "...", "hashtags": ["#..."]}. Título de máx. 70 caracteres '
                      "con gancho; descripción de 2-4 frases con llamada a la acción; 5-8 hashtags.\n\n"
                      f"Brief: {json.dumps(brief, ensure_ascii=False)[:2000]}\nTextos en pantalla: "
                      f"{json.dumps(textos, ensure_ascii=False)}\nDuración: {modelo.total(plan):.0f} s")
            q = pv.ejecutar(prompt, tarea="ajuste", proyecto=proy, esperar_json=True, schema=ESQ_PUB,
                            etiqueta="editor|publicacion", timeout=180)
            j = q.get("json") or {}
            r.update({k: j[k] for k in ("titulo", "descripcion", "hashtags") if j.get(k)})
            if r["capitulos"]:
                r["descripcion"] += "\n\nCapítulos:\n" + "\n".join(f"{c['tc']} {c['titulo']}" for c in r["capitulos"])
            r["fuente"] = "ia"
        except Exception as e:  # noqa: BLE001
            r["aviso"] = f"La IA no respondió ({str(e)[:160]}); te dejo una propuesta automática."
    _escribir_json(proy.ruta("publicacion.json"), r)
    return r


# ---------------------------------------------------------------- C: subtítulos, traducción y ortografía
class Subtitulos(BaseModel):
    estilo: str = "reels"        # reels (1-3 palabras, grande, al centro) | clasico (renglones abajo)
    max_palabras: int = 3


@router.post("/api/proyectos/{pid}/editor/subtitulos")
def editor_subtitulos(pid: str, d: Subtitulos | None = None):
    """Overlays de subtítulos desde la transcripción (no los aplica: el editor los agrega con un `lote`)."""
    d = d or Subtitulos()
    proy = _proy(pid)
    e = _trans.get(pid) or {}
    if e.get("estado") != "listo":
        raise HTTPException(409, "Primero transcribe la voz (Edición por texto)")
    pal = _rapida.palabras_salida(_plan(proy), e["fuentes"])
    return {"items": _director.subtitulos(pal, d.estilo, d.max_palabras)}


class Traducir(BaseModel):
    idioma: str = "inglés"
    indices: list[int] | None = None


def _ia_textos(proy, plan, indices, instruccion: str, etiqueta: str) -> list:
    from videostudio.brain import proveedores as pv
    ovs = plan.get("overlays") or []
    idx = [i for i in (indices if indices is not None else range(len(ovs)))
           if 0 <= i < len(ovs) and str(ovs[i].get("texto") or "").strip()]
    if not idx:
        raise HTTPException(400, "No hay textos en pantalla")
    entrada = [{"i": i, "texto": ovs[i]["texto"]} for i in idx]
    esq = {"type": "object", "required": ["textos"], "properties": {"textos": {"type": "array", "items": {
        "type": "object", "required": ["i", "texto"], "properties": {"i": {"type": "integer"}, "texto": {"type": "string"}}}}}}
    prompt = (f"{instruccion}\nConserva los saltos de línea y una longitud parecida (es texto en pantalla de un video). "
              'Devuelve SOLO JSON {"textos": [{"i": n, "texto": "..."}]} con los mismos i.\n\n'
              + json.dumps(entrada, ensure_ascii=False))
    try:
        q = pv.ejecutar(prompt, tarea="ajuste", proyecto=proy, esperar_json=True, schema=esq, etiqueta=etiqueta,
                        timeout=240)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(503, f"La IA no respondió: {str(e)[:200]}")
    validos = set(idx)
    return [t for t in (q.get("json") or {}).get("textos") or [] if t.get("i") in validos]


@router.post("/api/proyectos/{pid}/editor/traducir")
def editor_traducir(pid: str, d: Traducir):
    proy = _proy(pid)
    plan = _plan(proy)
    return {"textos": _ia_textos(proy, plan, d.indices, f"Traduce estos textos al {d.idioma}, naturales y breves.",
                                 "editor|traducir")}


@router.post("/api/proyectos/{pid}/editor/ortografia")
def editor_ortografia(pid: str, ia: bool = True):
    """Revisión ortográfica de los textos en pantalla: reglas locales + la IA si está disponible."""
    proy = _proy(pid)
    plan = _plan(proy)
    locales = _director.ortografia_local(plan)
    cambios, aviso = [], None
    if ia:
        try:
            res = _ia_textos(proy, plan, None, "Corrige SOLO la ortografía, acentos y puntuación de estos textos en "
                             "español (no cambies el estilo ni las mayúsculas intencionales). Si un texto está bien, "
                             "devuélvelo igual.", "editor|ortografia")
            ovs = plan.get("overlays") or []
            cambios = [{"i": t["i"], "antes": ovs[t["i"]]["texto"], "texto": t["texto"], "origen": "ia"}
                       for t in res if t["texto"].strip() != str(ovs[t["i"]]["texto"]).strip()]
        except HTTPException as e:
            aviso = e.detail
    vistos = {c["i"] for c in cambios}
    return {"cambios": cambios + [c for c in locales if c["i"] not in vistos], "aviso": aviso}


# ---------------------------------------------------------------- G: organización de medios
def _ruta_meta_medios(proy) -> str:
    return proy.ruta("editor_medios_meta.json")


@router.get("/api/proyectos/{pid}/editor/medios_meta")
def editor_medios_meta(pid: str):
    return _leer_json(_ruta_meta_medios(_proy(pid)), {"medios": {}, "papelera": []})


class MediosMeta(BaseModel):
    medios: dict = {}
    papelera: list = []


@router.put("/api/proyectos/{pid}/editor/medios_meta")
def editor_medios_meta_guardar(pid: str, d: MediosMeta):
    proy = _proy(pid)
    _escribir_json(_ruta_meta_medios(proy), {"medios": d.medios, "papelera": d.papelera[-200:]})
    return {"ok": True}


@router.get("/api/proyectos/{pid}/editor/buscar")
def editor_buscar(pid: str, q: str):
    """Búsqueda por contenido: lo que dice la voz (transcripción), lo que se ve (contenido y etiquetas del
    análisis) y los textos en pantalla. Cada acierto trae el segundo de la fuente y, si se usa, el de salida."""
    proy = _proy(pid)
    plan = proy.plan() or {}
    e = _trans.get(pid) or {}
    pal = _rapida.palabras_salida(plan, e["fuentes"]) if e.get("estado") == "listo" and plan else []
    return {"resultados": _director.buscar(plan, proy.analisis() or {}, pal, q, proy.carpeta)}


class Consolidar(BaseModel):
    carpeta: str | None = None


@router.post("/api/proyectos/{pid}/editor/consolidar")
def editor_consolidar(pid: str, d: Consolidar | None = None):
    """Copia los medios del plan a <proyecto>/medios_consolidados (o `carpeta`) y devuelve el mapa alias → copia
    (el editor lo aplica con seccion_props fuentes, así se puede deshacer)."""
    import shutil
    proy = _proy(pid)
    plan = _plan(proy)
    dest = os.path.abspath(d.carpeta if d and d.carpeta else proy.ruta("medios_consolidados"))
    os.makedirs(dest, exist_ok=True)
    nuevas, faltan, bytes_ = {}, [], 0
    for a, v in (plan.get("fuentes") or {}).items():
        ruta, _ = medios.resolver_fuente(plan, a, proy.carpeta)
        if not ruta:
            faltan.append(a)
            continue
        if os.path.normcase(os.path.dirname(ruta)) == os.path.normcase(dest):
            continue
        out = os.path.join(dest, os.path.basename(ruta))
        if not os.path.isfile(out) or os.path.getsize(out) != os.path.getsize(ruta):
            shutil.copy2(ruta, out)
        bytes_ += os.path.getsize(out)
        nuevas[a] = out if isinstance(v, str) else {**v, "ruta": out}
    return {"carpeta": dest, "fuentes": nuevas, "faltan": faltan, "mb": round(bytes_ / 1048576, 1)}


# ---------------------------------------------------------------- I: exportación, cola y derivados
@router.get("/api/editor/exportar/presets")
def editor_presets():
    return _salida.presets()


@router.get("/api/proyectos/{pid}/editor/cola")
def editor_cola(pid: str):
    proy = _proy(pid)
    _salida.reparar(proy)
    return {"cola": _salida.leer_cola(proy)}


class Encolar(BaseModel):
    trabajos: list[dict]


@router.post("/api/proyectos/{pid}/editor/cola")
def editor_encolar(pid: str, d: Encolar):
    """Encola uno o varios renders (plataforma × calidad). El plan se congela al encolar: puedes seguir editando."""
    proy = _proy(pid)
    if not d.trabajos:
        raise HTTPException(400, "Elige al menos un formato")
    try:
        return {"nuevos": _salida.encolar(proy, _plan(proy), d.trabajos[:12]), "cola": _salida.leer_cola(proy)}
    except ValueError as e:
        raise HTTPException(400, str(e))


class Trabajo(BaseModel):
    id: str


@router.post("/api/proyectos/{pid}/editor/cola/cancelar")
def editor_cola_cancelar(pid: str, d: Trabajo):
    proy = _proy(pid)
    return {"ok": _salida.cancelar(proy, d.id), "cola": _salida.leer_cola(proy)}


@router.post("/api/proyectos/{pid}/editor/cola/reintentar")
def editor_cola_reintentar(pid: str, d: Trabajo):
    proy = _proy(pid)
    if not _salida.reintentar(proy, d.id, proy.plan()):
        raise HTTPException(404, "No existe ese trabajo")
    return {"ok": True, "cola": _salida.leer_cola(proy)}


@router.post("/api/proyectos/{pid}/editor/cola/limpiar")
def editor_cola_limpiar(pid: str):
    proy = _proy(pid)
    _salida.limpiar_cola(proy)
    return {"cola": _salida.leer_cola(proy)}


@router.get("/api/proyectos/{pid}/editor/cola/archivo")
def editor_cola_archivo(pid: str, id: str, descargar: bool = False):
    proy = _proy(pid)
    j = next((x for x in _salida.leer_cola(proy) if x["id"] == id), None)
    if not j or not os.path.isfile(j.get("salida") or ""):
        raise HTTPException(404, "Ese video todavía no está listo")
    return FileResponse(j["salida"], media_type="video/mp4",
                        filename=os.path.basename(j["salida"]) if descargar else None)


def _origen_mp4(proy, id: str | None) -> str:
    if id:
        j = next((x for x in _salida.leer_cola(proy) if x["id"] == id), None)
        if j and os.path.isfile(j.get("salida") or ""):
            return j["salida"]
    for nombre in ("final.mp4", "preview.mp4"):
        r = proy.ruta("salidas", nombre)
        if os.path.isfile(r):
            return r
    raise HTTPException(404, "Primero exporta el video (MP4) para sacar GIF, audio o fotogramas")


class Derivado(BaseModel):
    tipo: str                    # gif | audio | fotogramas
    id: str | None = None        # trabajo de la cola; si no, final.mp4
    a: float = 0.0
    b: float | None = None
    cada: float = 1.0
    formato: str = "m4a"


@router.post("/api/proyectos/{pid}/editor/derivado")
def editor_derivado(pid: str, d: Derivado):
    proy = _proy(pid)
    origen = _origen_mp4(proy, d.id)
    try:
        ruta = _salida.derivado(origen, d.tipo, proy.ruta("salidas", "extras"), d.a, d.b, d.cada, d.formato)
    except (ValueError, RuntimeError) as e:
        raise HTTPException(400, str(e))
    nom = os.path.basename(ruta)
    return {"ruta": ruta, "nombre": nom, "mb": round(os.path.getsize(ruta) / 1048576, 2),
            "url": f"/api/proyectos/{urllib.parse.quote(pid)}/editor/extra?nombre={urllib.parse.quote(nom)}"}


@router.get("/api/proyectos/{pid}/editor/extra")
def editor_extra(pid: str, nombre: str, descargar: bool = True):
    proy = _proy(pid)
    ruta = os.path.join(proy.ruta("salidas", "extras"), os.path.basename(nombre))
    if not os.path.isfile(ruta):
        raise HTTPException(404, "No existe ese archivo")
    return FileResponse(ruta, filename=os.path.basename(ruta) if descargar else None,
                        headers={"Cache-Control": "no-store"})


class Portada(BaseModel):
    titulo: str | None = None


@router.post("/api/proyectos/{pid}/editor/portada")
def editor_portada(pid: str, d: Portada | None = None):
    proy = _proy(pid)
    try:
        r = _salida.portada(_plan(proy), proy.carpeta, proy.ruta("salidas", "extras", "portada.jpg"),
                            d.titulo if d else None)
    except (ValueError, FileNotFoundError) as e:
        raise HTTPException(400, str(e))
    r["url"] = f"/api/proyectos/{urllib.parse.quote(pid)}/editor/extra?nombre=portada.jpg&descargar=false"
    return r


# ---------------------------------------------------------------- J3: advertencias tempranas
@router.get("/api/proyectos/{pid}/editor/diagnostico")
def editor_diagnostico(pid: str):
    proy = _proy(pid)
    return {"problemas": _salida.diagnostico(proy, _plan(proy))}


# ---------------------------------------------------------------- J2: render de fondo de los tramos con efectos
class Fondo(BaseModel):
    rangos: list[list[float]]
    hash: str


@router.post("/api/proyectos/{pid}/editor/fondo")
def editor_fondo(pid: str, d: Fondo):
    proy = _proy(pid)
    plan = _plan(proy)
    if guardado.hash_plan(plan) != d.hash:
        return {"rangos": [], "viejo": True}
    rangos = [(a, b) for a, b in d.rangos[:30]]
    if _server()._ocupado(pid) or any(j["estado"] == "renderizando" for j in _salida.leer_cola(proy)):
        return {"rangos": _salida.fondo_estado(proy, d.hash, rangos), "esperando": True}   # no compite con otro render
    return {"rangos": _salida.fondo_lanzar(proy, plan, d.hash, rangos)}


@router.get("/api/proyectos/{pid}/editor/estimar")
def editor_estimar(pid: str, calidad: str = "normal"):
    """Tiempo estimado del render (engine.calidad.estimar, del motor) para mostrarlo en Exportar."""
    proy = _proy(pid)
    try:
        from videostudio.engine.calidad import estimar
    except ImportError:
        return {"segundos": None}
    try:
        return estimar(proy.ruta("plan.json"), calidad)
    except Exception as e:  # noqa: BLE001
        return {"segundos": None, "error": str(e)[:200]}


@router.get("/api/proyectos/{pid}/editor/fondo/video")
def editor_fondo_video(pid: str, clave: str):
    proy = _proy(pid)
    ruta = os.path.join(proy.carpeta, "salidas", "fondo", os.path.basename(clave) + ".mp4")
    if not os.path.isfile(ruta):
        raise HTTPException(404, "Ese tramo todavía no está renderizado")
    return FileResponse(ruta, media_type="video/mp4", headers={"Cache-Control": "max-age=3600"})
