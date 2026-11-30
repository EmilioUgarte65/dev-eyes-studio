# -*- coding: utf-8 -*-
"""Servidor local de Dev-eyes Studio (FastAPI). Solo escucha en 127.0.0.1.

Las tareas largas (generar, ajustar, render) corren en un hilo por proyecto; la interfaz consulta
/api/proyectos/{id}/estado cada segundo (lee <proyecto>/estado.json). El chat con la IA (videostudio.chat)
decide cuándo generar o ajustar. Los ajustes por usuario viven en %APPDATA%\\DevEyesStudio\\config.json.
"""
from __future__ import annotations

# la configuración se traduce a variables DEVEYES_* ANTES de importar el pipeline (las lee al importarse)
from videostudio.ajustes import config as _config
from videostudio.ajustes import sistema as _sistema

_config.aplicar_entorno()
_sistema.cargar_token_en_entorno()

import datetime as _dt  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402
import shutil  # noqa: E402
import string  # noqa: E402
import subprocess  # noqa: E402
import threading  # noqa: E402

from fastapi import FastAPI, File, Form, HTTPException, UploadFile  # noqa: E402
from fastapi.responses import FileResponse, JSONResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from pydantic import BaseModel  # noqa: E402

from videostudio.pipeline.pasos import ejecutar, validar  # noqa: E402
from videostudio.pipeline.proyecto import PROYECTOS_DEFECTO, EXT, Proyecto, rol_por_extension, slug  # noqa: E402

DIR = os.path.dirname(os.path.abspath(__file__))
CUESTIONARIO = os.path.join(os.path.dirname(DIR), "brain", "cuestionario.json")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

app = FastAPI(title="Dev-eyes Studio", docs_url="/api/docs", redoc_url=None)
_tareas: dict[str, threading.Thread] = {}   # editor_api también registra aquí sus tareas
_errores: dict[str, str] = {}
_cancelar: set[str] = set()


class TareaCancelada(Exception):
    pass


# ====================================================================== utilidades
def _proy(pid: str) -> Proyecto:
    carpeta = os.path.join(PROYECTOS_DEFECTO, pid)
    if os.sep in pid or "/" in pid or ".." in pid or not os.path.isfile(os.path.join(carpeta, "proyecto.json")):
        raise HTTPException(404, f"No existe el proyecto '{pid}'")
    return Proyecto(carpeta)


def _ocupado(pid: str) -> bool:
    t = _tareas.get(pid)
    return bool(t and t.is_alive())


def _modelo(m: str | None) -> str | None:
    return m or _config.valor("modelo") or None


def _ahora() -> str:
    return _dt.datetime.now().isoformat(timespec="seconds")


class NuevoProyecto(BaseModel):
    nombre: str


class Renombrar(BaseModel):
    nombre: str


class NuevoMedio(BaseModel):
    ruta: str
    rol: str | None = None
    nota: str | None = None


class CambioMedio(BaseModel):
    ruta: str
    rol: str | None = None
    nota: str | None = None


class Tarea(BaseModel):
    instruccion: str | None = None
    modelo: str | None = None
    forzar: bool = False
    calidad: str | None = None          # final / lote: "rapida" | "normal" | "maxima" (engine/calidad.py)
    plataforma: str | None = None       # final: id de engine.calidad.PLATAFORMAS (tope de peso/bitrate)
    trabajos: list[dict] | None = None  # lote: [{plataforma?, formato?, calidad?, nombre?}]


class MensajeChat(BaseModel):
    texto: str


class EventoChat(BaseModel):
    tipo: str
    texto: str = ""


# ====================================================================== proyectos
def _info_salida(p: Proyecto) -> dict | None:
    """Último render (el más nuevo entre final y vista previa) con su duración."""
    mejor = None
    for cual, prev in (("final", False), ("preview", True)):
        r = p.salida(prev)
        if os.path.isfile(r) and (mejor is None or os.path.getmtime(r) > mejor[2]):
            mejor = (cual, r, os.path.getmtime(r))
    if not mejor:
        return None
    cual, ruta, mt = mejor
    info = {}
    try:
        with open(os.path.splitext(ruta)[0] + ".render.json", encoding="utf-8") as fh:
            info = json.load(fh)
    except (OSError, ValueError):
        pass
    return {"cual": cual, "mtime": mt, "duracion": info.get("duracion"), "resolucion": info.get("resolucion")}


@app.get("/api/proyectos")
def proyectos():
    out = []
    for d in Proyecto.listar():
        p = Proyecto(d["carpeta"])
        d.update({"salida": _info_salida(p), "tiene_plan": os.path.isfile(p.ruta("plan.json")),
                  "tiene_chat": os.path.isfile(p.ruta("chat.json")), "ocupado": _ocupado(d["id"]),
                  "aprobacion": _leer_json(p.ruta("colab", "aprobacion.json")).get("estado"),
                  "plantilla": os.path.isfile(p.ruta("plantilla.json"))})
        out.append(d)
    return {"raiz": PROYECTOS_DEFECTO, "proyectos": out, "perfil": _perfil_breve()}


def _leer_json(ruta: str) -> dict:
    try:
        with open(ruta, encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _perfil_breve() -> dict:
    from videostudio import perfiles
    p = perfiles.leer()
    return {"id": p["id"], "nombre": p["nombre"], "color": p["color"], "avatar": p["avatar"]}


@app.post("/api/proyectos")
def crear(d: NuevoProyecto):
    nombre = d.nombre.strip()
    if not nombre:
        raise HTTPException(400, "Escribe un nombre para el proyecto")
    base, n = nombre, 2
    while os.path.exists(os.path.join(PROYECTOS_DEFECTO, slug(nombre))):
        nombre, n = f"{base} {n}", n + 1
    try:
        p = Proyecto.crear(nombre, os.path.join(PROYECTOS_DEFECTO, slug(nombre)))
    except FileExistsError as e:
        raise HTTPException(409, str(e))
    try:   # todo video nuevo usa el kit de marca del perfil o de la empresa (docs/marca.md)
        from videostudio.marca import aplicar_a_proyecto
        aplicar_a_proyecto(p)
    except Exception as e:  # el kit nunca impide crear el proyecto
        print(f"[marca] no se aplicó el kit: {e}", flush=True)
    return p.resumen()


@app.get("/api/proyectos/{pid}")
def proyecto(pid: str):
    r = _proy(pid).resumen()
    r["ocupado"] = _ocupado(pid)
    return r


@app.put("/api/proyectos/{pid}/nombre")
def renombrar(pid: str, d: Renombrar):
    p = _proy(pid)
    nombre = d.nombre.strip()
    if not nombre:
        raise HTTPException(400, "El nombre no puede quedar vacío")
    meta = p.meta
    meta["nombre"] = nombre[:120]
    p._guardar_meta(meta)
    return {"ok": True, "nombre": meta["nombre"]}


@app.post("/api/proyectos/{pid}/duplicar")
def duplicar(pid: str):
    p = _proy(pid)
    if _ocupado(pid):
        raise HTTPException(409, "Espera a que termine la tarea en curso")
    nombre = f"{p.meta.get('nombre') or pid} (copia)"
    base, n = nombre, 2
    while os.path.exists(os.path.join(PROYECTOS_DEFECTO, slug(nombre))):
        nombre, n = f"{base} {n}", n + 1
    dest = os.path.join(PROYECTOS_DEFECTO, slug(nombre))
    shutil.copytree(p.carpeta, dest, ignore=shutil.ignore_patterns("salidas", ".cache*", "estado.json", "*.tmp",
                                                                 "colab", "autoguardado"))
    os.makedirs(os.path.join(dest, "salidas"), exist_ok=True)
    # las rutas dentro de los JSON que apuntan a la carpeta vieja pasan a la nueva
    viejo, nuevo = json.dumps(p.carpeta)[1:-1], json.dumps(dest)[1:-1]
    for raiz, _dirs, archivos in os.walk(dest):
        for a in archivos:
            if a.endswith(".json"):
                r = os.path.join(raiz, a)
                with open(r, encoding="utf-8") as fh:
                    t = fh.read()
                if viejo in t:
                    with open(r, "w", encoding="utf-8") as fh:
                        fh.write(t.replace(viejo, nuevo))
    q = Proyecto(dest)
    meta = q.meta
    meta["nombre"] = nombre
    q._guardar_meta(meta)
    return q.resumen()


@app.delete("/api/proyectos/{pid}")
def borrar(pid: str, confirmar: str = ""):
    p = _proy(pid)
    if confirmar != pid:
        raise HTTPException(400, "Falta confirmar el borrado")
    if _ocupado(pid):
        raise HTTPException(409, "Espera a que termine la tarea en curso")
    if os.path.dirname(os.path.abspath(p.carpeta)) != os.path.abspath(PROYECTOS_DEFECTO):
        raise HTTPException(400, "Ruta de proyecto inesperada")
    shutil.rmtree(p.carpeta)
    return {"ok": True}


@app.get("/api/proyectos/{pid}/miniatura")
def miniatura(pid: str):
    p = _proy(pid)
    s = _info_salida(p)
    if not s:
        raise HTTPException(404, "Sin render todavía")
    video = p.salida(s["cual"] == "preview")
    jpg = p.ruta("salidas", "miniatura.jpg")
    if not os.path.isfile(jpg) or os.path.getmtime(jpg) < os.path.getmtime(video):
        seg = max(0.0, min(3.0, (s.get("duracion") or 6) * 0.3))
        try:
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{seg:.2f}", "-i", video, "-frames:v", "1",
                            "-vf", "scale=480:-2", "-q:v", "4", jpg], timeout=30, creationflags=NO_WINDOW)
        except (OSError, subprocess.TimeoutExpired):
            pass
    if not os.path.isfile(jpg):
        raise HTTPException(404, "No se pudo crear la miniatura")
    return FileResponse(jpg, media_type="image/jpeg", headers={"Cache-Control": "no-cache"})


@app.post("/api/proyectos/{pid}/medios")
def agregar_medio(pid: str, d: NuevoMedio):
    p = _proy(pid)
    from videostudio.lienzo import recursos
    try:
        if not rol_por_extension(d.ruta.strip().strip('"')) and recursos.tipo_de(d.ruta.strip().strip('"')):
            return recursos.agregar(p, d.ruta.strip().strip('"'), d.nota or "")
        return p.agregar_medio(d.ruta.strip().strip('"'), d.rol or None, nota=d.nota)
    except (FileNotFoundError, ValueError) as e:
        raise HTTPException(400, str(e))


def _destino_subida(p: Proyecto, nombre: str, tam: int | None) -> str:
    """Ruta en media/ para un archivo subido. Si ya hay otro archivo con ese nombre (distinto tamaño), usa
    «nombre_2.ext», «nombre_3.ext»… para no pisarlo (antes dos «imagen.png» distintas quedaban en una sola)."""
    base, ext = os.path.splitext(nombre)
    dest, n = p.ruta("media", nombre), 1
    while os.path.exists(dest) and (tam is None or os.path.getsize(dest) != tam):
        n += 1
        dest = p.ruta("media", f"{base}_{n}{ext}")
    return dest


@app.post("/api/proyectos/{pid}/subir")
async def subir(pid: str, archivo: UploadFile = File(...), rol: str = Form(""), nota: str = Form("")):
    p = _proy(pid)
    nombre = os.path.basename(archivo.filename or "archivo")
    from videostudio.lienzo import recursos
    if not (rol or rol_por_extension(nombre) or recursos.tipo_de(nombre)):
        raise HTTPException(400, f"No reconozco el tipo de «{nombre}». Usa video, audio, imagen, SVG, un modelo 3D "
                                 "(glb, obj, stl, fbx…) o una letra (ttf, otf).")
    os.makedirs(p.ruta("media"), exist_ok=True)
    tam = getattr(archivo, "size", None)
    dest = _destino_subida(p, nombre, tam)
    tmp = dest + ".subiendo"
    with open(tmp, "wb") as fh:
        shutil.copyfileobj(archivo.file, fh, length=4 * 1024 * 1024)
    os.replace(tmp, dest)
    try:
        if not rol_por_extension(nombre):
            return recursos.agregar(p, dest, nota)
        return p.agregar_medio(dest, rol or None, nota=nota or None)
    except ValueError as e:
        raise HTTPException(400, str(e))


# ---------------------------------------------------------------- modo Simple del editor (static/editor_simple.js)
class RutasSimple(BaseModel):
    rutas: list[str]


def _medida_simple(ruta: str) -> dict:
    """Ancho y alto ya girados, duración y si tiene audio. Lo usa el modo Simple para acomodar cada video en el cuadro."""
    from videostudio.editor.medios import tipo_archivo
    tipo = tipo_archivo(ruta)
    d = {"ruta": ruta, "tipo": tipo, "ancho": 0, "alto": 0, "dur": None, "audio": False}
    if tipo == "imagen":
        from PIL import Image, ImageOps
        with Image.open(ruta) as im:
            d["ancho"], d["alto"] = ImageOps.exif_transpose(im).size
        return d
    from videostudio.engine.ffmpeg import duracion, probe_cache
    flujos = probe_cache(ruta).get("streams", [])
    d["dur"] = duracion(ruta)
    d["audio"] = any(x.get("codec_type") == "audio" for x in flujos)
    v = next((x for x in flujos if x.get("codec_type") == "video"), None)
    if v:
        w, h = int(v.get("width") or 0), int(v.get("height") or 0)
        giro = next((int(float(x["rotation"])) for x in v.get("side_data_list") or [] if "rotation" in x), 0)
        d["ancho"], d["alto"] = (h, w) if abs(giro) % 180 == 90 else (w, h)
    return d


def _medidas_simple(p: Proyecto, rutas: list[str]) -> list[dict]:
    """Solo mide archivos que ya son del proyecto (sus medios o las fuentes de su plan)."""
    from videostudio.editor.medios import resolver_fuente
    plan = p.plan() or {}
    propias = {os.path.normcase(os.path.abspath(m["ruta"])) for m in p.medios()}
    for a in plan.get("fuentes") or {}:
        r, _ = resolver_fuente(plan, a, p.carpeta)
        if r:
            propias.add(os.path.normcase(os.path.abspath(r)))
    out = []
    for r in rutas:
        if os.path.normcase(os.path.abspath(r)) not in propias or not os.path.isfile(r):
            continue
        try:
            out.append(_medida_simple(r))
        except Exception as e:  # noqa: BLE001  (un archivo dañado no debe impedir usar los demás)
            print(f"[simple] no se pudo leer {r}: {e}", flush=True)
    return out


def _toma_simple(m: dict, alias: str, W: int, H: int) -> dict:
    """Toma de un archivo recién agregado: completa y, si su forma no es la del cuadro, entera sobre fondo desenfocado."""
    if m["tipo"] == "imagen":
        return {"fuente": alias, "inicio": 0, "dur": 3.0, "movimiento": "push", "intensidad": 0.6}
    t = {"fuente": alias, "inicio": 0.0, "dur": round(max(0.2, (m["dur"] or 2.0) - 0.05), 3)}
    if m["ancho"] and m["alto"] and abs((W / H) / (m["ancho"] / m["alto"]) - 1) >= 0.08:
        t["efectos"] = [{"efecto": "reencuadre", "modo": "fondo", "hud": "no"}]
    return t


VOZ_TAL_CUAL = {"pista": 0, "separar": False, "limpiar": False, "normalizar": False}


@app.post("/api/proyectos/{pid}/simple/medidas")
def simple_medidas(pid: str, d: RutasSimple):
    return {"medidas": _medidas_simple(_proy(pid), d.rutas)}


@app.post("/api/proyectos/{pid}/simple/inicio")
def simple_inicio(pid: str, d: RutasSimple):
    """Primer corte sin IA: los videos y fotos, uno tras otro y con su sonido. Solo si el proyecto no tiene video."""
    from videostudio.editor import guardado
    from videostudio.editor.operaciones import _alias_para
    p = _proy(pid)
    if p.plan() is not None:
        raise HTTPException(409, "Este proyecto ya tiene un video")
    if _ocupado(pid):
        raise HTTPException(409, "La IA está trabajando en este proyecto; espera a que termine")
    ms = [m for m in _medidas_simple(p, d.rutas) if m["tipo"] in ("video", "imagen") and m["ancho"] and m["alto"]]
    if not ms:
        raise HTTPException(400, "Para empezar agrega al menos un video o una foto que se pueda abrir")
    guia = next((m for m in ms if m["tipo"] == "video"), ms[0])
    forma = guia["ancho"] / guia["alto"]
    W, H = (1920, 1080) if forma > 1.15 else (1080, 1920) if forma < 0.87 else (1080, 1080)
    plan = {"formato": "deveyes/plan@1", "titulo": p.meta.get("nombre") or p.id, "_hecho_en_simple": True,
            "proyecto": {"ancho": W, "alto": H, "fps": 30, "fundido_entrada": 0, "fundido_salida": 0},
            "fuentes": {}, "timeline": [{"id": "g1", "tomas": []}], "overlays": []}
    voces = {}
    for m in ms:
        a = _alias_para(plan, m["ruta"], "video" if m["tipo"] == "video" else "imagen")
        plan["timeline"][0]["tomas"].append(_toma_simple(m, a, W, H))
        if m["audio"]:
            voces[a] = dict(VOZ_TAL_CUAL)
    if voces:
        plan["voz"] = {"velocidad": "atempo", "fuentes": voces, "fuentes_solo_declaradas": True}
    errores, avisos = guardado.validar(p, plan)
    if errores:
        raise HTTPException(422, "No se pudo armar el video: " + "; ".join(errores[:3]))
    p.guardar_version(plan, "edicion", instruccion="primer corte en modo Simple", resumen="Primer corte con tus archivos",
                      cambios=["primer corte"], n_cambios=1, validacion={"errores": [], "avisos": avisos[:20], "editor": True})
    return {"ok": True}


@app.patch("/api/proyectos/{pid}/medios")
def cambiar_medio(pid: str, d: CambioMedio):
    """Cambia el rol y/o la nota («¿Cómo te gustaría usarlo?») de un medio y deja un evento
    «medio_actualizado» pendiente para la conversación con la IA (ver _evento_medio)."""
    p = _proy(pid)
    try:
        m = p.actualizar_medio(d.ruta, rol=d.rol, nota=d.nota)
    except KeyError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))
    if m.get("cambios"):
        _evento_medio(pid, p, m)
    return m


def _evento_medio(pid: str, p: Proyecto, m: dict):
    """Evento «medio_actualizado» para la conversación: usa Chat.agregar_evento (videostudio/chat, del chat). No
    llama a Claude: queda pendiente y se antepone al siguiente mensaje del usuario; con clave por medio, varios
    cambios seguidos del mismo archivo se funden en uno. Campos extra: tipo_evento, medio={alias, nombre, tipo,
    rol, nota}, cambios={campo: [antes, después]}."""
    try:
        from videostudio.chat import Chat
        from videostudio.pipeline.proyecto import ETIQUETA_ROL
        alias = p.alias_medios().get(m["ruta"])
        # el texto describe el estado completo (rol + nota): si se funde con un evento previo del mismo medio,
        # sigue siendo correcto
        nota = f"cómo usarlo: «{m['nota']}»" if m.get("nota") else "sin nota (decides tú cómo usarlo)"
        texto = (f"El usuario actualizó el archivo {alias or ''} «{m['nombre']}»: rol "
                 f"{ETIQUETA_ROL.get(m['rol'], m['rol']).lower()}; {nota}.")
        Chat(p).agregar_evento(texto.replace("  ", " "), clave=f"medio:{os.path.normcase(m['ruta'])}", icono="✎",
                               tipo_evento="medio_actualizado",
                               medio={"alias": alias, "nombre": m["nombre"], "tipo": m["tipo"], "rol": m["rol"],
                                      "nota": m.get("nota", "")},
                               cambios=m["cambios"])
    except Exception:   # el chat es opcional: un fallo aquí no debe impedir guardar el medio
        pass


@app.delete("/api/proyectos/{pid}/medios")
def quitar_medio(pid: str, ruta: str):
    _proy(pid).quitar_medio(ruta)
    return {"ok": True}


# ---------------------------------------------------------------------- recursos (personajes con huesos, 3D…)
@app.get("/api/proyectos/{pid}/recursos")
def recursos(pid: str):
    """Todo lo que el usuario tiene disponible además de los medios (pipeline.proyecto.recursos_para_ia)."""
    from videostudio.pipeline.proyecto import recursos_para_ia
    return recursos_para_ia(_proy(pid))


@app.post("/api/proyectos/{pid}/personajes")
def registrar_personaje(pid: str, d: dict):
    """{rig: id o ruta de rig.json, nombre?} -> registra el personaje con huesos como recurso del proyecto (al
    crearlo o insertarlo en Animar) y deja el evento «Agregaste el personaje «M» (con huesos)» en el chat."""
    from videostudio.pipeline.proyecto import registrar_personaje as _reg
    p = _proy(pid)
    try:
        x = _reg(p, str(d.get("rig") or ""), d.get("nombre"))
    except KeyError as e:
        raise HTTPException(404, str(e))
    if x.get("nuevo") or x.get("renombrado"):
        try:
            from videostudio.chat import Chat
            verbo = "Agregaste el personaje" if x["nuevo"] else "Renombraste el personaje a"
            # el alias (pj:…) llega a Claude con la lista de recursos actualizada en el siguiente turno
            Chat(p).agregar_evento(f"{verbo} «{x['nombre']}» (con huesos).", clave=f"personaje:{x['rig']}", icono="🦴",
                                   tipo_evento="personaje", personaje={"alias": x["alias"], "nombre": x["nombre"],
                                                                        "rig": x["rig"]})
        except Exception:
            pass
    return x


# ====================================================================== cuestionario (lo llena el chat)
@app.get("/api/cuestionario")
def cuestionario():
    with open(CUESTIONARIO, encoding="utf-8") as fh:
        return json.load(fh)


@app.put("/api/proyectos/{pid}/cuestionario")
def guardar_cuestionario(pid: str, respuestas: dict):
    _proy(pid).guardar_cuestionario(respuestas)
    return {"ok": True}


# ====================================================================== tareas
TAREAS = ("generar", "ajustar", "preview", "final", "analizar", "lote", "programa")


def _lanzar(pid: str, p: Proyecto, tarea: str, kw: dict):
    _cancelar.discard(pid)

    def log(m):
        print(f"[{pid}] {m}", flush=True)
        if pid in _cancelar:
            raise TareaCancelada("Cancelado por el usuario")

    def correr():
        from videostudio.engine import procesos
        procesos.iniciar(pid)   # registro de procesos de la tarea: «Cancelar» los detiene (engine/procesos.py)
        try:
            ejecutar(p, tarea, log=log, **kw)
            _errores.pop(pid, None)
            if tarea == "final":   # evento para la conversación (se junta con el del chat por la clave)
                from videostudio.chat import registrar_evento
                registrar_evento(p, "render", "Render final en alta calidad terminado.", clave="render:final")
        except Exception as e:  # queda en estado.json
            _errores[pid] = str(e)
        finally:
            _cancelar.discard(pid)
            procesos.terminar(pid)
    th = threading.Thread(target=correr, name=f"tarea-{pid}", daemon=True)
    _tareas[pid] = th
    th.start()


def _lanzar_despues(pid: str, p: Proyecto, tarea: str, kw: dict):
    """Lanza `tarea` cuando termine la tarea en curso del proyecto (p. ej. «generar» tras el análisis por perfil)."""
    previo = _tareas.get(pid)

    def esperar():
        if previo is not None:
            previo.join()
        _lanzar(pid, p, tarea, kw)
    th = threading.Thread(target=esperar, name=f"espera-{pid}", daemon=True)
    _tareas[pid] = th
    th.start()


@app.post("/api/proyectos/{pid}/tareas/{tarea}")
def lanzar(pid: str, tarea: str, d: Tarea | None = None):
    """Tareas: generar | ajustar | preview | final | analizar | lote. Cuerpo (todo opcional): instruccion (ajustar),
    modelo, forzar, calidad ("rapida" | "normal" | "maxima", final y lote), plataforma (final), trabajos (lote:
    [{plataforma?, formato?, calidad?, nombre?}]). Ver docs/uso-app.md («Render: calidad, cola y cancelar»)."""
    d = d or Tarea()
    if tarea not in TAREAS:
        raise HTTPException(404, "Tarea desconocida")
    if tarea == "programa":   # la captura necesita su liga: POST /api/proyectos/{pid}/programa (docs/programa.md)
        raise HTTPException(400, "Para capturar un programa usa POST /api/proyectos/{pid}/programa {url} o pega la "
                                 "liga en el chat")
    p = _proy(pid)
    if _ocupado(pid):
        raise HTTPException(409, "Ya hay una tarea en curso en este proyecto")
    if tarea == "ajustar" and not (d.instruccion or "").strip():
        raise HTTPException(400, "Escribe qué quieres cambiar")
    kw = {"modelo": _modelo(d.modelo), "forzar": d.forzar}
    if tarea == "ajustar":
        kw["instruccion"] = d.instruccion.strip()
    if tarea in ("final", "lote"):
        from videostudio.engine.calidad import PLATAFORMAS, modo
        kw["calidad"] = modo(d.calidad) if d.calidad else None
        if d.plataforma and d.plataforma not in PLATAFORMAS:
            raise HTTPException(400, f"Plataforma desconocida: {d.plataforma}")
        kw["plataforma"] = d.plataforma
    if tarea == "lote":
        if not d.trabajos:
            raise HTTPException(400, "La cola está vacía: elige al menos un formato o plataforma")
        kw["trabajos"] = d.trabajos
    _lanzar(pid, p, tarea, kw)
    return {"ok": True, "tarea": tarea}


@app.post("/api/proyectos/{pid}/reintentar")
def reintentar_sin_ia(pid: str):
    """«Reintentar sin volver a llamar a la IA»: retoma la última tarea generar/ajustar que quedó «recuperable» con el
    plan de la IA ya guardado (ia/recuperable.json). No gasta tokens."""
    p = _proy(pid)
    if _ocupado(pid):
        raise HTTPException(409, "Ya hay una tarea en curso en este proyecto")
    from videostudio.pipeline.recuperar import leer_crudo
    d = leer_crudo(p)
    if not d or d.get("tarea") not in ("generar", "ajustar"):
        raise HTTPException(404, "No hay trabajo de la IA guardado para retomar. Usa «Intentar de nuevo».")
    _lanzar(pid, p, d["tarea"], {"desde_guardado": True})
    return {"ok": True, "tarea": d["tarea"], "fase": d.get("fase"), "fecha": d.get("fecha")}


@app.get("/api/proyectos/{pid}/recuperable")
def recuperable(pid: str):
    """¿Hay trabajo de la IA guardado que se puede retomar sin volver a llamarla?"""
    from videostudio.pipeline.recuperar import leer_crudo
    d = leer_crudo(_proy(pid))
    if not d:
        return {"recuperable": False}
    return {"recuperable": d.get("tarea") in ("generar", "ajustar"), "tarea": d.get("tarea"), "fase": d.get("fase"),
            "fecha": d.get("fecha"), "copia": d.get("copia")}


@app.get("/api/proyectos/{pid}/soporte")
def soporte(pid: str):
    """Texto para «Copiar detalles para soporte» (estado de la última tarea + traza + log; ruta de errores.jsonl)."""
    from videostudio.pipeline.errores import detalle_soporte
    return {"texto": detalle_soporte(_proy(pid).estado() or {})}


@app.get("/api/render/presets")
def presets_render():
    """Calidades (Rápida/Normal/Máxima) y plataformas del motor, para los selectores del editor."""
    from videostudio.engine import calidad as Q
    return {"calidades": Q.CALIDADES, "plataformas": Q.PLATAFORMAS, "por_defecto": Q.modo(None)}


@app.get("/api/proyectos/{pid}/estimar")
def estimar_render(pid: str, calidad: str = "", preview: bool = False):
    """Tiempo estimado del render con la caché actual: {modo, segundos, frio_s, tomas, tomas_nuevas, ...}."""
    p = _proy(pid)
    if not os.path.isfile(p.ruta("plan.json")):
        raise HTTPException(404, "No hay plan")
    from videostudio.engine.calidad import estimar
    try:
        return estimar(p.ruta("plan.json"), calidad or None, preview=preview)
    except Exception as e:  # noqa: BLE001  (un plan inválido no debe tirar la estimación con 500)
        return {"segundos": None, "error": str(e)[:500]}


def _arbol_procesos() -> dict:
    """{pid: (ppid, nombre, línea de comando)} de todo el sistema (una sola consulta CIM)."""
    try:
        out = subprocess.run(["powershell.exe", "-NoProfile", "-Command",
                              "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-CimInstance Win32_Process | "
                              "Select-Object ProcessId,ParentProcessId,Name,CommandLine | ConvertTo-Json -Compress"],
                             capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=25,
                             creationflags=NO_WINDOW).stdout.strip()
        d = json.loads(out) if out else []
        d = d if isinstance(d, list) else [d]
        return {int(x.get("ProcessId") or 0): (int(x.get("ParentProcessId") or 0), str(x.get("Name") or ""),
                                                str(x.get("CommandLine") or "")) for x in d if isinstance(x, dict)}
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):
        return {}


def _hijos() -> list[dict]:
    """Descendientes (hijos, nietos…) de este servidor."""
    arbol = _arbol_procesos()
    por_padre = {}
    for k, (pp, _, _) in arbol.items():
        por_padre.setdefault(pp, []).append(k)
    out, pila = [], [os.getpid()]
    while pila:
        for h in por_padre.get(pila.pop(), []):
            if h not in (os.getpid(),) and all(o["ProcessId"] != h for o in out):
                out.append({"ProcessId": h, "Name": arbol[h][1], "CommandLine": arbol[h][2]})
                pila.append(h)
    return out


_PESADOS = ("ffmpeg.exe", "ffprobe.exe", "claude.exe", "node.exe", "msedge.exe", "chrome.exe",
            "chrome-headless-shell.exe")


@app.post("/api/proyectos/{pid}/cancelar")
def cancelar(pid: str):
    """Cancela la tarea en curso del proyecto. Nunca responde 500: {"ok", "procesos_detenidos", "detalle"?}.

    1) Marca la tarea (los pasos y los hilos de trabajo ya no lanzan procesos nuevos: engine/procesos.py).
    2) Mata el árbol de cada proceso registrado por la tarea (ffmpeg, navegadores headless de escenas, libplacebo).
    3) Respaldo: los descendientes del servidor (ffmpeg, Claude CLI, navegadores) cuya línea de comando menciona la
       carpeta del proyecto, o todos si es la única tarea en curso (procesos lanzados fuera del registro)."""
    p = _proy(pid)
    if not _ocupado(pid):
        return {"ok": False, "detalle": "No hay tarea en curso"}
    _cancelar.add(pid)
    matados = 0
    detalle = None
    try:
        from videostudio.engine import procesos
        matados += procesos.cancelar(pid)
    except Exception as e:  # noqa: BLE001
        detalle = f"registro: {e}"
    try:
        solo_una = sum(1 for k in list(_tareas) if _ocupado(k)) == 1
        carpeta = p.carpeta.lower()
        for h in _hijos():
            nombre = (h.get("Name") or "").lower()
            if nombre not in _PESADOS:
                continue
            linea = (h.get("CommandLine") or "").lower()
            # los navegadores de escenas del motor (perfil deveyes_anim_) también se cortan si es la única tarea
            if solo_una or carpeta in linea:
                try:
                    subprocess.run(["taskkill", "/PID", str(h["ProcessId"]), "/T", "/F"], capture_output=True,
                                   timeout=10, creationflags=NO_WINDOW)
                    matados += 1
                except (OSError, subprocess.SubprocessError):
                    pass
    except Exception as e:  # noqa: BLE001  (el cancelar nunca debe devolver 500)
        detalle = (detalle + "; " if detalle else "") + f"respaldo: {e}"
    r = {"ok": True, "procesos_detenidos": matados}
    if detalle:
        r["detalle"] = detalle
    return r


@app.get("/api/proyectos/{pid}/estado")
def estado(pid: str):
    p = _proy(pid)
    e = p.estado()
    e["corriendo"] = _ocupado(pid)
    e["cancelando"] = pid in _cancelar
    if e.get("fin") is None and not e["corriendo"] and e.get("tarea"):
        e["interrumpida"] = True  # el servidor se reinició a media tarea
        if e.get("tarea") in ("generar", "ajustar"):
            from videostudio.pipeline.recuperar import leer_crudo
            e["recuperable"] = bool(leer_crudo(p, e["tarea"]))
    if e.get("error"):
        e["sugerencia"] = sugerencia(e.get("error_tecnico") or e["error"]) or sugerencia(e["error"])
    return e


# ====================================================================== chat con la IA
def _chat(pid: str):
    from videostudio.chat import Chat
    p = _proy(pid)
    return p, Chat(p)


@app.get("/api/proyectos/{pid}/chat")
def chat(pid: str):
    p, c = _chat(pid)
    m = c.sincronizar(p.estado(), _ocupado(pid))
    _chat_api.despues_de_sincronizar(p, c, m)   # reglas automáticas sobre la versión nueva
    d = c.cargar()
    from videostudio.chat.conversacion import proveedor_tarea
    prov = proveedor_tarea("chat", p)
    return {"mensajes": d["mensajes"], "brief": d["brief"], "pendiente": d.get("pendiente"),
            "ocupado": _ocupado(pid), "tiene_video": p.plan() is not None,
            "medios": [{"nombre": m["nombre"], "rol": m["rol"]} for m in p.medios()],
            "trabajando": _chat_api.trabajando(pid), "proveedor": prov,
            "proveedor_nombre": _chat_api.nombre_proveedor(prov)}


def _recursos_del_mensaje(p, c, texto: str) -> None:
    """Archivos o carpetas que el usuario nombró por su ruta en el mensaje: quedan listos para usarse en el video."""
    from videostudio.lienzo import recursos
    try:
        r = recursos.agregar_del_texto(p, texto)
    except Exception as e:  # noqa: BLE001  (el mensaje sigue aunque un archivo no se pueda leer)
        r = {"nuevos": [], "errores": [str(e)[:160]]}
    if r["nuevos"]:
        c.agregar_evento("Archivos que nombró el usuario, ya agregados: " + "; ".join(f"{x['nombre']} ({x['tipo']})" for x in r["nuevos"][:20])
                         + ". Los usan el mock-up y la película; menciónalos en el «pedido» con lo que el usuario quiere de cada uno.", icono="+")
    if r["errores"]:
        c.agregar_evento("No se pudieron usar: " + "; ".join(r["errores"][:5]), icono="!")


@app.post("/api/proyectos/{pid}/chat")
def chat_mensaje(pid: str, d: MensajeChat):
    """Un mensaje del usuario a la conversación del proyecto (una sola sesión de Claude Code: entrevista, plan,
    ajustes y dudas). Si Claude editó ia/plan.json en el turno, se lanza «ajustar» (validar + vista previa)."""
    from videostudio.brain.sesion_claude import SesionOcupada
    p, c = _chat(pid)
    _recursos_del_mensaje(p, c, d.texto)
    try:
        # liga de un programa en el mensaje: la captura arranca ANTES de llamar a la IA (tarea «programa», con
        # barra de progreso y Cancelar); la IA recibe un [App] con lo que pasó (chat/conversacion.py)
        r = c.turno(d.texto, al_pegar_liga=lambda url: _chat_api.lanzar_captura(p, c, url))
    except SesionOcupada as e:
        raise HTTPException(409, str(e))
    lanzada = "programa" if (r.get("liga") or {}).get("lanzada") else None
    # si solo está corriendo el análisis (p. ej. el del tipo de video), «generar» espera a que termine
    encadenar = (r["accion"] == "generar" and _ocupado(pid) and (p.estado() or {}).get("tarea") == "analizar")
    if r["accion"] in ("generar", "ajustar"):
        if _ocupado(pid) and not encadenar:
            c.agregar("ia", "Estoy terminando otra tarea; en cuanto acabe, vuelve a pedírmelo.")
            if r["accion"] == "ajustar":
                c.agregar_evento("Tu último cambio a ia/plan.json NO se aplicó porque había otra tarea en curso.",
                                 oculto=True)
        else:
            if r["accion"] == "generar":
                cuest = {**(p.cuestionario() or {}), **r["brief"]}
                cuest.setdefault("nombre", p.meta.get("nombre") or pid)
                p.guardar_cuestionario(cuest)
                kw = {"modelo": _modelo(None), "chat": True}
            else:
                kw = {"modelo": _modelo(None), "instruccion": r["instruccion"], "desde_chat": True,
                      "resumen": r["mensaje"]["texto"]}
            c.marcar_pendiente(r["accion"], _ahora(), desde_chat=True)
            (_lanzar_despues if encadenar else _lanzar)(pid, p, r["accion"], kw)
            lanzada = r["accion"]
    elif r["brief"] and r["brief"] != (p.cuestionario() or {}):
        p.guardar_cuestionario({**(p.cuestionario() or {}), **r["brief"]})   # el brief queda en el proyecto
    if r["accion"] in ("regla", "version_formato", "crear", "crear_efecto", "voz", "programa", "guion", "elemento", "movimiento", "hyperframes",
                       "remotion"):
        lanzada = _chat_api.acciones_extra(p, c, r) or lanzada
    if r.get("analizar") and lanzada is None and not _ocupado(pid):
        # el tipo de video cambió: análisis por perfil en segundo plano (centro de tareas) mientras sigue la plática
        c.marcar_pendiente("analizar", _ahora())
        _lanzar(pid, p, "analizar", {})
        lanzada = "analizar"
    if r["brief"].get("nombre") and (p.meta.get("nombre") or "").startswith("Video nuevo"):
        meta = p.meta
        meta["nombre"] = str(r["brief"]["nombre"])[:120]
        p._guardar_meta(meta)
    return {"mensaje": r["mensaje"], "tarea": lanzada, "brief": r["brief"]}


def _evento_version(p: Proyecto, v: dict, como: str):
    from videostudio.chat import registrar_evento
    registrar_evento(p, "deshacer", f"El usuario {como}: ahora está la versión {v.get('n')} "
                     f"({v.get('resumen') or v.get('accion') or ''}). ia/plan.json ya refleja esa versión.",
                     clave="version")


@app.post("/api/proyectos/{pid}/chat/evento")
def chat_evento(pid: str, d: EventoChat):
    """Eventos de la interfaz que quedan en la conversación: archivos agregados, deshacer, render final y
    «Nueva conversación» (reiniciar)."""
    p, c = _chat(pid)
    if d.tipo == "adjunto":
        c.agregar_evento(d.texto or "Agregaste archivos.", icono="📎", tipo="adjunto")
        lanzo = False
        if not _ocupado(pid) and p.medios("video"):
            c.marcar_pendiente("analizar", _ahora())
            _lanzar(pid, p, "analizar", {})  # así la IA ya ve duración y escenas
            lanzo = True
        return {"ok": True, "tarea": "analizar" if lanzo else None}
    if d.tipo == "reiniciar":
        from videostudio.brain.sesion_claude import SesionOcupada
        if _ocupado(pid):
            raise HTTPException(409, "Espera a que termine la tarea en curso")
        try:
            c.reiniciar()
        except SesionOcupada as e:
            raise HTTPException(409, str(e))
        return {"ok": True, "tarea": None}
    if d.tipo in ("deshacer", "final") and _ocupado(pid):
        raise HTTPException(409, "Espera a que termine la tarea en curso")
    if d.tipo == "deshacer":
        try:
            v = p.deshacer()
        except ValueError as e:
            raise HTTPException(400, str(e))
        c.agregar("ia", f"Listo, regresé a la versión {v['n']}. Estoy actualizando la vista previa.")
        _evento_version(p, v, "deshizo el último cambio")
        from videostudio.chat.conversacion import registrar_estilo
        registrar_estilo("descartado", {"desc": "deshizo un cambio de la IA desde el chat"})
        c.marcar_pendiente("preview", _ahora())
        _lanzar(pid, p, "preview", {})
        return {"ok": True, "tarea": "preview"}
    if d.tipo == "final":
        pr = (p.plan() or {}).get("proyecto") or {}
        medida = f" ({pr['ancho']}x{pr['alto']})" if pr.get("ancho") and pr.get("alto") else ""
        c.agregar("ia", f"Voy con el video final en alta calidad{medida}. Tarda unos minutos; al terminar lo reviso "
                        "(volumen, picos, primer y último cuadro).")
        if p.plan() is not None:
            from videostudio.chat.conversacion import registrar_estilo
            registrar_estilo("plan_aceptado", {"plan": p.plan()})
        c.marcar_pendiente("final", _ahora())
        _lanzar(pid, p, "final", {})
        return {"ok": True, "tarea": "final"}
    extra = _chat_api.evento_extra(p, c, d.tipo, d.texto)   # reintentar_sin_ia, quitar_regla, me_gusta
    if extra is not None:
        return extra
    raise HTTPException(400, "Evento desconocido")


# cerebro (proveedores), reglas automáticas, vocabulario y acciones nuevas del chat: videostudio/chat/api.py
from videostudio.chat import api as _chat_api  # noqa: E402

_chat_api.montar(app, proy=_proy, lanzar=_lanzar, ocupado=_ocupado, modelo=_modelo, ahora=_ahora)


# ====================================================================== plan e historial
@app.get("/api/proyectos/{pid}/plan")
def plan(pid: str):
    pl = _proy(pid).plan()
    if pl is None:
        raise HTTPException(404, "Todavía no hay plan")
    return pl


@app.get("/api/proyectos/{pid}/validar")
def validar_plan(pid: str):
    try:
        return validar(_proy(pid))
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/proyectos/{pid}/deshacer")
def deshacer(pid: str):
    if _ocupado(pid):
        raise HTTPException(409, "Espera a que termine la tarea en curso")
    p = _proy(pid)
    try:
        d = p.deshacer()
    except ValueError as e:
        raise HTTPException(400, str(e))
    _evento_version(p, d, "deshizo el último cambio")
    return {"n": d["n"], "accion": d["accion"]}


@app.post("/api/proyectos/{pid}/version/{n}")
def ir_version(pid: str, n: int):
    if _ocupado(pid):
        raise HTTPException(409, "Espera a que termine la tarea en curso")
    p = _proy(pid)
    try:
        d = p.ir_a_version(n)
    except KeyError as e:
        raise HTTPException(404, str(e))
    _evento_version(p, d, "volvió a una versión anterior desde Versiones")
    return {"n": d["n"], "accion": d["accion"]}


# ====================================================================== archivos
@app.get("/api/proyectos/{pid}/video/{cual}")
def video(pid: str, cual: str):
    if cual not in ("preview", "final"):
        raise HTTPException(404)
    ruta = _proy(pid).salida(cual == "preview")
    if not os.path.isfile(ruta):
        raise HTTPException(404, "Todavía no hay video")
    return FileResponse(ruta, media_type="video/mp4", headers={"Cache-Control": "no-store"})


@app.get("/api/proyectos/{pid}/mosaico")
def mosaico(pid: str, ruta: str):
    p = _proy(pid)
    real = os.path.abspath(ruta if os.path.isabs(ruta) else p.ruta(ruta))
    if not real.startswith(p.ruta("mosaicos")) or not os.path.isfile(real):
        raise HTTPException(404)
    return FileResponse(real)


@app.get("/api/explorar")
def explorar(dir: str = ""):
    """Explorador de archivos local para elegir medios sin copiarlos."""
    if not dir:
        unidades = [f"{u}:\\" for u in string.ascii_uppercase if os.path.exists(f"{u}:\\")]
        casa = os.path.expanduser("~")
        return {"dir": "", "padre": None,
                "entradas": [{"nombre": n, "ruta": os.path.join(casa, n), "dir": True}
                             for n in ("Videos", "Downloads", "Desktop", "Music", "Pictures")
                             if os.path.isdir(os.path.join(casa, n))]
                + [{"nombre": u, "ruta": u, "dir": True} for u in unidades]}
    dir = os.path.abspath(dir)
    if not os.path.isdir(dir):
        raise HTTPException(404, "No existe la carpeta")
    todas = set().union(*EXT.values())
    ents = []
    try:
        nombres = sorted(os.listdir(dir), key=str.lower)
    except PermissionError:
        raise HTTPException(403, "Sin permiso para leer la carpeta")
    for n in nombres:
        if n.startswith(("$", ".")):
            continue
        r = os.path.join(dir, n)
        if os.path.isdir(r):
            ents.append({"nombre": n, "ruta": r, "dir": True})
        elif os.path.splitext(n)[1].lower() in todas:
            try:
                tam = os.path.getsize(r)
            except OSError:
                tam = 0
            ents.append({"nombre": n, "ruta": r, "dir": False, "bytes": tam, "rol": rol_por_extension(n)})
    padre = os.path.dirname(dir)
    return {"dir": dir, "padre": padre if padre != dir else "", "entradas": ents}


@app.get("/api/uso")
def uso(n: int = 30):
    """Últimas llamadas a Claude (log del cerebro)."""
    from videostudio.brain import ruta_log
    ruta = ruta_log()
    filas = []
    if os.path.isfile(ruta):
        with open(ruta, encoding="utf-8") as fh:
            for linea in fh.readlines()[-n:]:
                try:
                    filas.append(json.loads(linea))
                except json.JSONDecodeError:
                    pass
    return {"log": ruta, "llamadas": filas[::-1]}


# ====================================================================== diálogo nativo de Windows (elegir sin copiar)
class Elegir(BaseModel):
    tipo: str = "archivos"          # "archivos" | "carpeta"
    filtro: str = "medios"          # medios | videos | audio | imagenes | ejecutable | todo
    multiple: bool = True
    titulo: str | None = None
    inicial: str | None = None


_FILTROS = {
    "videos": [("Videos", EXT["video"])], "audio": [("Audio", EXT["musica"])],
    "imagenes": [("Imágenes", EXT["imagen"])], "ejecutable": [("Programas", {".exe", ".cmd", ".bat"})],
    "medios": [("Videos, audio e imágenes", EXT["video"] | EXT["musica"] | EXT["imagen"]),
               ("Videos", EXT["video"]), ("Audio", EXT["musica"]), ("Imágenes", EXT["imagen"])],
    "todo": [],
}
# Se ejecuta en un proceso aparte (Tk no se lleva bien con los hilos del servidor). La ventana dueña es invisible y
# «siempre encima»; un hilo busca el diálogo (#32770) del proceso y lo trae al frente con el truco de la tecla Alt.
_SCRIPT_ELEGIR = r"""
import ctypes, json, os, sys, threading, time
import tkinter as tk
from tkinter import filedialog
a = json.loads(sys.argv[1])
def al_frente():
    u = ctypes.windll.user32; pid = os.getpid()
    PROTO = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    for _ in range(60):
        hallado = []
        def cb(h, _l):
            p = ctypes.c_ulong(); u.GetWindowThreadProcessId(h, ctypes.byref(p))
            if p.value == pid and u.IsWindowVisible(h):
                n = ctypes.create_unicode_buffer(64); u.GetClassNameW(h, n, 64)
                if n.value == "#32770": hallado.append(h)
            return True
        u.EnumWindows(PROTO(cb), 0)
        if hallado:
            h = hallado[0]
            u.keybd_event(0x12, 0, 0, 0); u.keybd_event(0x12, 0, 2, 0)
            u.SetWindowPos(h, -1, 0, 0, 0, 0, 0x0003); u.ShowWindow(h, 5); u.SetForegroundWindow(h); u.BringWindowToTop(h)
            return
        time.sleep(0.1)
threading.Thread(target=al_frente, daemon=True).start()
r = tk.Tk(); r.withdraw(); r.attributes("-topmost", True); r.update(); r.lift(); r.focus_force()
op = {"parent": r, "title": a.get("titulo") or ""}
if a.get("inicial") and os.path.isdir(a["inicial"]): op["initialdir"] = a["inicial"]
if a["tipo"] == "carpeta":
    x = filedialog.askdirectory(mustexist=True, **op); rutas = [x] if x else []
else:
    ft = [(n, " ".join("*" + e for e in sorted(ex))) for n, ex in a["filtros"]] + [("Todos los archivos", "*.*")]
    if a.get("multiple"):
        rutas = list(filedialog.askopenfilenames(filetypes=ft, **op) or [])
    else:
        x = filedialog.askopenfilename(filetypes=ft, **op); rutas = [x] if x else []
r.destroy()
sys.stdout.write(json.dumps([os.path.normpath(x) for x in rutas]))
"""
_elegir_lock = threading.Lock()


@app.post("/api/sistema/elegir")
def elegir(d: Elegir):
    """Abre el diálogo nativo de Windows para elegir archivos o una carpeta y devuelve las rutas (no copia nada).
    Espera a que el usuario cierre el diálogo. Solo uno a la vez (409 si ya hay uno abierto)."""
    if d.tipo not in ("archivos", "carpeta"):
        raise HTTPException(400, "tipo debe ser «archivos» o «carpeta»")
    if not _elegir_lock.acquire(blocking=False):
        raise HTTPException(409, "Ya hay una ventana para elegir archivos abierta; búscala en la barra de tareas.")
    try:
        titulo = d.titulo or ("Elige una carpeta" if d.tipo == "carpeta" else "Elige tus archivos")
        if not d.inicial and d.filtro != "ejecutable":
            d.inicial = os.path.join(os.path.expanduser("~"), "Videos")
        filtros = [(n, sorted(ex)) for n, ex in _FILTROS.get(d.filtro, _FILTROS["medios"])]
        arg = json.dumps({"tipo": d.tipo, "multiple": d.multiple, "titulo": titulo, "inicial": d.inicial or "",
                          "filtros": filtros})
        import sys as _sys
        exe = _sys.executable
        if exe.lower().endswith("python.exe") and os.path.isfile(exe[:-10] + "pythonw.exe"):
            exe = exe[:-10] + "pythonw.exe"      # sin ventana de consola
        try:
            r = subprocess.run([exe, "-c", _SCRIPT_ELEGIR, arg], capture_output=True, text=True,
                               encoding="utf-8", timeout=1800, creationflags=NO_WINDOW)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise HTTPException(500, f"No se pudo abrir la ventana de Windows: {e}")
        if r.returncode != 0:
            raise HTTPException(500, "No se pudo abrir la ventana de Windows: " + (r.stderr or "").strip()[-300:])
        try:
            rutas = json.loads(r.stdout or "[]")
        except ValueError:
            rutas = []
        return {"rutas": rutas, "cancelado": not rutas}
    finally:
        _elegir_lock.release()


# ====================================================================== errores legibles
_SUGERENCIAS = [
    (r"ClaudeNoInstalado|No encontré Claude Code|No se pudo ejecutar Claude", "claude_no_instalado",
     "Claude Code no está instalado en esta PC.", {"ir": "ajustes/claude", "etiqueta": "Instalar en Ajustes"}),
    (r"ClaudeSinSesion|no tiene una sesión|not logged in|/login", "claude_sin_sesion",
     "Claude Code no tiene tu sesión iniciada.", {"ir": "ajustes/claude", "etiqueta": "Iniciar sesión"}),
    (r"ClaudeLimiteUso|límite de uso", "claude_limite", "Se alcanzó el límite de uso de tu licencia de Claude.", None),
    (r"Cancelado por el usuario|Cancelaste la tarea", "cancelado", "Cancelaste la tarea.", None),
    (r"ffmpeg|ffprobe|WinError 2", "ffmpeg", "Falta ffmpeg o no se encontró.",
     {"ir": "ajustes", "etiqueta": "Revisar en Ajustes"}),
]


def sugerencia(texto: str) -> dict | None:
    for patron, codigo, titulo, accion in _SUGERENCIAS:
        if re.search(patron, texto or "", re.I):
            return {"codigo": codigo, "titulo": titulo, "accion": accion}
    return None


@app.exception_handler(Exception)
async def _error(request, exc):
    from videostudio.brain.cli_claude import ErrorClaude
    texto = f"{type(exc).__name__}: {exc}"
    es_claude = isinstance(exc, ErrorClaude)
    return JSONResponse({"detail": str(exc) if es_claude else texto, **(sugerencia(texto) or {})},
                        status_code=503 if es_claude else 500)


from videostudio.ajustes.api import router as _router_ajustes  # noqa: E402

from .editor_api import router as _router_editor  # noqa: E402  (espacio de trabajo del editor)

app.include_router(_router_ajustes)
app.include_router(_router_editor)
from videostudio.animacion.api import router as _router_anim  # noqa: E402  (motor de animación, docs/animacion.md)
app.include_router(_router_anim)
from videostudio.animacion.rig.api import router as _router_rig  # noqa: E402  (rigging 2D/3D; editor en /anim/rig/editor.html)
app.include_router(_router_rig)
from videostudio.plugins.api import router as _router_plugins  # noqa: E402  (plugins de efectos, docs/plugins.md)
app.include_router(_router_plugins)
from videostudio.estilo.api import router as _router_estilo  # noqa: E402  (perfil de estilo, docs/estilo.md)
app.include_router(_router_estilo)
from videostudio.ajustes.perfiles_api import router as _router_perfiles  # noqa: E402  (perfiles, docs/perfiles.md)
app.include_router(_router_perfiles)
from videostudio.marca.api import router as _router_marca  # noqa: E402  (kit de marca y plantillas, docs/marca.md)
app.include_router(_router_marca)
from videostudio.colab.api import router as _router_colab  # noqa: E402  (revisión, .deproj, recuperación, docs/colaboracion.md)
app.include_router(_router_colab)
from videostudio.animacion.caras.api import router as _router_caras  # noqa: E402  (caras animadas, MediaPipe)
app.include_router(_router_caras)
from videostudio.voces.api import router as _router_voces  # noqa: E402  (TTS, voces del perfil, efectos y clonación, docs/voces.md)
app.include_router(_router_voces)
from videostudio.programa.api import router as _router_programa  # noqa: E402  (captura de programas, docs/programa.md)
app.include_router(_router_programa)
from videostudio.motores_externos.api import router as _router_motores  # noqa: E402  (HyperFrames y Remotion, docs/motores-externos.md)
app.include_router(_router_motores)


@app.middleware("http")
async def _historial_cambios(request, call_next):
    """Quién cambió qué (docs/colaboracion.md §4): cada petición que modifica un proyecto y sale bien queda en
    <proyecto>/colab/historial.jsonl con el perfil activo."""
    resp = await call_next(request)
    if request.method in ("POST", "PUT", "PATCH", "DELETE") and resp.status_code < 400:
        m = re.match(r"^/api/proyectos/([^/]+)/(.+)$", request.url.path)
        if m:
            try:
                from videostudio.colab import historial as _h
                accion = _h.describir(m.group(2))
                carpeta = os.path.join(PROYECTOS_DEFECTO, m.group(1))
                if accion and os.path.isfile(os.path.join(carpeta, "proyecto.json")):
                    _h.registrar(carpeta, accion, m.group(2))
            except Exception:
                pass
    return resp
@app.middleware("http")
async def _revalidar_estaticos(request, call_next):
    """La interfaz (html/js/css) se revalida siempre (ETag → 304): tras actualizar la app no quedan versiones viejas
    en la caché del navegador."""
    resp = await call_next(request)
    if not request.url.path.startswith("/api/") and "cache-control" not in resp.headers:
        resp.headers["Cache-Control"] = "no-cache"
    return resp


app.mount("/", StaticFiles(directory=os.path.join(DIR, "static"), html=True), name="static")
