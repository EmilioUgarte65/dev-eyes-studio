# -*- coding: utf-8 -*-
"""Proyecto de Dev-eyes Studio = una carpeta:

    <carpeta>/
      proyecto.json        nombre, medios (rutas locales o copiadas), fechas
      media/               archivos subidos desde la interfaz (las rutas locales NO se copian)
      cuestionario.json    respuestas {id: valor} (preguntas en brain/cuestionario.json)
      analisis.json        análisis local (+ analisis.llm.json, mosaicos/, .cache_analisis/)
      plan.json            versión actual del plan
      plan.history/        v001_generar.json, v002_ajuste.json, ... + indice.json (versión actual)
      salidas/             preview.mp4, final.mp4 (+ .render.json)
      estado.json          progreso de la tarea en curso (lo lee la interfaz)
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import time
import re
import shutil
import threading
from videostudio import legado as _legado

RAIZ_APP = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _carpeta_proyectos_perfil() -> str:
    """Carpeta de proyectos del perfil activo (videostudio.perfiles, docs/perfiles.md). Al cambiar de perfil,
    `perfiles.activar()` actualiza PROYECTOS_DEFECTO en este y en los demás módulos ya importados."""
    try:
        from videostudio.perfiles import carpeta_proyectos
        return carpeta_proyectos(crear=False)
    except Exception:
        return os.environ.get("DEVEYES_PROYECTOS") or os.path.join(RAIZ_APP, "proyectos")


PROYECTOS_DEFECTO = _carpeta_proyectos_perfil()
# ---------------------------------------------------------------- medios: tipo (por extensión) + rol (editable)
# Cada medio de proyecto.json es {ruta, nombre, tipo, rol, nota, rol_origen, bytes, copiado, agregado}.
#   tipo: "video" | "audio" | "imagen" (sale de la extensión, no cambia)
#   rol : lo que el usuario quiere que sea (editable en el panel de medios). Por tipo:
#         video  -> "video" (gameplay / toma)
#         audio  -> "musica" (defecto) | "voz" | "efecto"
#         imagen -> "imagen" (defecto) | "logo" | "fondo" | "personaje" | "marca_agua"
#   nota: «¿Cómo te gustaría usarlo?» (texto libre del usuario; vacío = la IA decide)
#   rol_origen: "defecto" | "sugerido" (por el nombre del archivo) | "usuario" (lo eligió a mano)
# Compatibilidad: "video" y "musica" conservan su valor de siempre (medios("video") / medios("musica") siguen
# funcionando) y un medio viejo {"rol": "logo"} se lee como tipo imagen con rol logo (migración al leer).
TIPOS = ("video", "audio", "imagen")
ROLES_POR_TIPO = {"video": ("video",),
                  "audio": ("musica", "voz", "efecto"),
                  "imagen": ("imagen", "logo", "fondo", "personaje", "marca_agua")}
ROLES = tuple(r for rs in ROLES_POR_TIPO.values() for r in rs)
ROL_DEFECTO = {"video": "video", "audio": "musica", "imagen": "imagen"}
TIPO_DE_ROL = {r: t for t, rs in ROLES_POR_TIPO.items() for r in rs}
ETIQUETA_ROL = {"video": "Gameplay / toma", "musica": "Música", "voz": "Voz", "efecto": "Efecto de sonido",
                "imagen": "Imagen", "logo": "Logo", "fondo": "Fondo", "personaje": "Personaje",
                "marca_agua": "Marca de agua"}
_SINONIMOS_ROL = {"toma": "video", "gameplay": "video", "gameplay/toma": "video", "música": "musica",
                  "music": "musica", "sfx": "efecto", "efectos": "efecto", "marca de agua": "marca_agua",
                  "marca": "marca_agua", "watermark": "marca_agua", "img": "imagen", "foto": "imagen"}
EXT_TIPO = {"video": {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v"},
            "audio": {".wav", ".mp3", ".m4a", ".flac", ".ogg", ".aac"},
            "imagen": {".png", ".webp", ".jpg", ".jpeg"}}
# compatibilidad (server.py / explorador): claves viejas con el rol por defecto de cada tipo
EXT = {"video": EXT_TIPO["video"], "musica": EXT_TIPO["audio"], "imagen": EXT_TIPO["imagen"]}
MAX_NOTA = 600

_lock = threading.RLock()


def ahora() -> str:
    return _dt.datetime.now().isoformat(timespec="seconds")


def _leer(p, defecto=None):
    try:
        with open(p, encoding="utf-8-sig") as fh:
            return json.load(fh)
    except (OSError, json.JSONDecodeError):
        return defecto


def _escribir(p, d):
    os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
    tmp = f"{p}.{os.getpid()}-{threading.get_ident()}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(d, fh, ensure_ascii=False, indent=1)
        for n in range(8):
            try:
                os.replace(tmp, p)
                return
            except PermissionError:      # Windows: alguien lo está leyendo justo ahora
                if n == 7:
                    raise
                time.sleep(0.04 * (n + 1))
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def slug(nombre: str) -> str:
    s = re.sub(r"[^A-Za-z0-9áéíóúñÁÉÍÓÚÑ_-]+", "_", nombre.strip()).strip("_")
    return s[:48] or "proyecto"


def tipo_por_extension(ruta: str) -> str | None:
    ext = os.path.splitext(ruta)[1].lower()
    return next((t for t, exts in EXT_TIPO.items() if ext in exts), None)


def rol_por_extension(ruta: str) -> str | None:
    """Rol POR DEFECTO según la extensión ("video", "musica" o "imagen"). Una imagen nunca es logo por defecto."""
    t = tipo_por_extension(ruta)
    return ROL_DEFECTO.get(t) if t else None


def normalizar_rol(rol: str | None) -> str | None:
    if rol is None:
        return None
    r = str(rol).strip().lower()
    return _SINONIMOS_ROL.get(r, r) or None


def sugerir_rol(ruta: str, tipo: str | None = None) -> str | None:
    """Sugerencia por el nombre del archivo (solo sugerencia; None si no hay nada claro).
    Imagen: «logo» -> logo; «fondo/background/bg» -> fondo; «marca de agua/watermark» -> marca_agua;
    «personaje/character» -> personaje. Audio: «voz/voice/narr» -> voz; «sfx/efecto» -> efecto."""
    tipo = tipo or tipo_por_extension(ruta)
    n = re.sub(r"[^a-z0-9]+", " ", os.path.splitext(os.path.basename(ruta))[0].lower())
    pal = set(n.split())
    if tipo == "imagen":
        if "logo" in n:
            return "logo"
        if "watermark" in n or "marca agua" in n or "marcadeagua" in n.replace(" ", ""):
            return "marca_agua"
        if pal & {"fondo", "background", "bg", "wallpaper"}:
            return "fondo"
        if pal & {"personaje", "character", "char", "avatar"}:
            return "personaje"
    elif tipo == "audio":
        if pal & {"voz", "voice", "narracion", "narration", "locucion", "vo"}:
            return "voz"
        if pal & {"sfx", "efecto", "fx", "whoosh", "boom"}:
            return "efecto"
    return None


def migrar_medio(m: dict) -> dict:
    """Completa un medio viejo ({ruta, rol: video|musica|logo, ...}) con tipo, rol válido y nota (en sitio)."""
    rol = normalizar_rol(m.get("rol"))
    tipo = m.get("tipo") if m.get("tipo") in TIPOS else (TIPO_DE_ROL.get(rol) or tipo_por_extension(m.get("ruta", ""))
                                                         or "video")
    if rol not in ROLES_POR_TIPO[tipo]:
        rol = ROL_DEFECTO[tipo]
    m["tipo"], m["rol"] = tipo, rol
    m.setdefault("nota", "")
    m.setdefault("rol_origen", "usuario" if rol == "logo" else "defecto")   # un logo viejo ya se eligió a mano
    m.setdefault("nombre", os.path.basename(m.get("ruta", "")))
    return m


def medios_para_ia(proy: "Proyecto") -> list[dict]:
    """Lista de medios para el contexto de la IA (chat, planificador, resumen compacto). Contrato estable:

        [{"alias": "A"|"M1"|"logo"|"img1"|"voz1"|"sfx1", "tipo": "video"|"audio"|"imagen",
          "rol": "video"|"musica"|"voz"|"efecto"|"imagen"|"logo"|"fondo"|"personaje"|"marca_agua",
          "rol_texto": "Gameplay / toma"…, "nota": str ("" = la IA decide), "nombre": str, "ruta": str (con /),
          "duracion": float|None, "n_escenas": int|None, "bpm": float|None, "res": "WxH"|None,
          "perfil": str, "mapa": [str]  (solo videos con análisis de contenido por tipo de video)}, ...]

    Alias: videos A, B… y música M1, M2… (los del análisis); imágenes: la primera con rol logo = "logo", las demás
    img1, img2… (en el orden del proyecto); voces voz1…, efectos sfx1…. Son los alias que el plan debe usar en
    `fuentes` (preparar_plan agrega las imágenes a `fuentes` con esos alias)."""
    an = {os.path.normcase(m.get("ruta", "")): m for m in ((proy.analisis() or {}).get("medios") or [])}
    alias = proy.alias_medios()
    out = []
    for m in proy.medios():
        a = an.get(os.path.normcase(m["ruta"])) or {}
        x = a.get("analisis") or {}
        dur = a.get("dur") or x.get("dur")
        d = {"alias": alias.get(m["ruta"]), "tipo": m["tipo"], "rol": m["rol"],
             "rol_texto": ETIQUETA_ROL.get(m["rol"], m["rol"]), "nota": (m.get("nota") or "").strip(),
             "nombre": m.get("nombre") or os.path.basename(m["ruta"]), "ruta": m["ruta"].replace("\\", "/"),
             "duracion": round(float(dur), 2) if dur else None, "n_escenas": x.get("n_escenas"),
             "bpm": x.get("bpm"), "res": None}
        cont = a.get("contenido") or {}
        if cont.get("lineas"):   # mapa de contenido del perfil (analysis/perfiles)
            d["perfil"] = cont.get("perfil")
            d["mapa"] = list(cont["lineas"])
        if x.get("w") and x.get("h"):
            d["res"] = f"{x['w']}x{x['h']}"
        elif m["tipo"] == "imagen":
            try:
                from PIL import Image
                with Image.open(m["ruta"]) as im:
                    d["res"] = f"{im.width}x{im.height}"
            except Exception:
                pass
        out.append(d)
    return out


# ---------------------------------------------------------------- recursos: TODO lo que el usuario tiene disponible
# Además de los medios: personajes con huesos (rigs), modelos 3D, escenas ya creadas, fondos creados por IA, plugins
# personales y firmas/apariciones. Alias estables: "pj:M", "3d:fox", "esc:1", "fondo:<id>", "plugin:<ref>".
# El compositor resuelve "rig": "pj:M" (o un id de rig o la ruta de un rig.json) con resolver_rig().
_GENERICOS_SPRITE = {"idle", "run", "walk", "jump", "throw", "death", "die", "attack", "hurt", "hit", "fall", "fly",
                     "sprite", "sprites", "sheet", "spritesheet", "frame", "frames", "image", "imagen", "img", "pose",
                     "hammer", "shoot", "dash", "climb", "crouch", "land", "personaje", "character", "transparente",
                     "transparentes", "png", "stand", "correr", "caminar", "saltar", "morir", "lanzar"}
_cache_json: dict = {}


def dir_rigs() -> str:
    return os.environ.get("DEVEYES_RIGS") or os.path.join(RAIZ_APP, "assets", "rigs")


def _json_cache(ruta: str):
    """json.load con caché por mtime (los planes del historial se releen en cada turno del chat)."""
    try:
        mt = os.path.getmtime(ruta)
    except OSError:
        return None
    k = os.path.normcase(os.path.abspath(ruta))
    c = _cache_json.get(k)
    if c and c[0] == mt:
        return c[1]
    d = _leer(ruta)
    _cache_json[k] = (mt, d)
    return d


def _limpiar_nombre(n: str) -> str:
    n = re.sub(r"[-_ ](?=[0-9a-f]*\d)[0-9a-f]{6}$", "", str(n or "").strip())   # «M-d40699» -> «M»
    return re.sub(r"(?i)[ _-]*(sprites?|transparentes?|spritesheet|sheet)(?=[ _-]|$)", "", n).strip(" _-") or n


def nombre_personaje(rig: dict, ruta_rig: str | None = None) -> str:
    """Nombre legible de un rig: su nombre sin el sufijo de hash; si es genérico («idle», «throw»… de una hoja de
    sprites) se usa la carpeta del archivo original («M_sprites_transparentes\\throw.png» -> «M»)."""
    n = _limpiar_nombre(rig.get("nombre") or rig.get("id") or "")
    if not n or n.lower() in _GENERICOS_SPRITE:
        arch = (rig.get("fuente") or {}).get("archivo") or ""
        carpeta = _limpiar_nombre(os.path.basename(os.path.dirname(arch.replace("\\", "/")))) if arch else ""
        if carpeta and carpeta.lower() not in _GENERICOS_SPRITE and len(carpeta) <= 40:
            return carpeta
    return n or (os.path.basename(os.path.dirname(ruta_rig)) if ruta_rig else "personaje")


def _slug_alias(n: str) -> str:
    return re.sub(r"[^\wáéíóúñÁÉÍÓÚÑ-]+", "_", str(n).strip()).strip("_")[:40] or "x"


def _recorrer(o, fn):
    if isinstance(o, dict):
        fn(o)
        for v in o.values():
            _recorrer(v, fn)
    elif isinstance(o, list):
        for v in o:
            _recorrer(v, fn)


def _usados_en_proyecto(proy: "Proyecto") -> tuple[dict, dict]:
    """Rigs y modelos 3D que el usuario ya insertó en el editor (plan actual, historial y escenas del proyecto).
    -> ({ruta rig.json normalizada: {ruta, nombre, ts}}, {ruta modelo: {ruta, nombre, ts}})."""
    rigs, mods = {}, {}
    archivos = [proy.ruta("plan.json")]
    for sub, ext in (("plan.history", ".json"), ("escenas", ".escena.json")):
        d = proy.ruta(sub)
        if os.path.isdir(d):
            archivos += [os.path.join(d, f) for f in os.listdir(d) if f.endswith(ext) and f != "indice.json"]
    for a in archivos:
        data = _json_cache(a)
        if data is None:
            continue
        try:
            ts = os.path.getmtime(a)
        except OSError:
            ts = 0

        def ver(o, ts=ts):
            p = o.get("params") if isinstance(o.get("params"), dict) else {}
            if o.get("tipo") == "rig2d" and isinstance(p.get("rig"), str) and p["rig"].endswith("rig.json"):
                k = os.path.normcase(os.path.abspath(p["rig"]))
                if k not in rigs or ts > rigs[k]["ts"]:
                    rigs[k] = {"ruta": os.path.abspath(p["rig"]), "nombre": o.get("nombre"), "ts": ts}
            elif o.get("tipo") == "modelo3d" and isinstance(p.get("src"), str):
                k = os.path.normcase(p["src"])
                if k not in mods or ts > mods[k]["ts"]:
                    mods[k] = {"ruta": p["src"], "nombre": o.get("nombre"), "ts": ts}
        _recorrer(data, ver)
    return rigs, mods


def _info_rig(ruta: str) -> dict | None:
    r = _json_cache(ruta)
    if not isinstance(r, dict) or _legado.formato(r.get("formato")) not in (None, "de-rig2d"):
        return None
    rid = os.path.basename(os.path.dirname(os.path.abspath(ruta)))
    f = r.get("fuente") or {}
    return {"rig": rid, "ruta": os.path.abspath(ruta).replace("\\", "/"), "nombre": nombre_personaje(r, ruta),
            "tipo": "humanoide" if r.get("tipo") in ("humanoide", "cuadrupedo") else "objeto",
            "tipo_rig": r.get("tipo"), "huesos": len(r.get("huesos") or []), "sprites": bool(r.get("sprites")),
            "vista": f"/api/rig/{rid}/archivo/vista.png", "creado": r.get("creado") or "",
            "fuente": f.get("archivo"), "_huella": (os.path.normcase(f.get("archivo") or ruta), f.get("cuadro"))}


def personajes_proyecto(proy: "Proyecto | None" = None, biblioteca: bool = True) -> list[dict]:
    """Personajes con huesos disponibles: primero los del proyecto (registrados al crearlos en Animar o insertados
    en el editor, aunque luego se haya regenerado el plan) y luego la biblioteca (assets/rigs). Cada uno:
        {alias: "pj:M", nombre, rig (id), ruta (rig.json), tipo: humanoide|objeto, tipo_rig, huesos, sprites (bool),
         vista (url), en_proyecto (bool), origen: registrado|usado|biblioteca, creado, fuente}
    Los repetidos (mismo archivo original y cuadro) salen una vez; alias únicos (pj:M, pj:M-2…) y estables
    mientras no cambien los personajes del proyecto."""
    cands = []   # (prioridad, ruta, nombre del usuario)
    if proy is not None:
        for r in reversed(proy.meta.get("personajes") or []):
            if isinstance(r, dict) and r.get("ruta"):
                cands.append((0, r["ruta"], r.get("nombre")))
        usados, _ = _usados_en_proyecto(proy)
        for u in sorted(usados.values(), key=lambda u: -u["ts"]):
            cands.append((1, u["ruta"], None))
    base = dir_rigs()
    lib = []
    if biblioteca and os.path.isdir(base):
        for rid in os.listdir(base):
            p = os.path.join(base, rid, "rig.json")
            if not rid.startswith("_") and os.path.isfile(p):
                lib.append(p)
    out, vistos, huellas = [], set(), set()
    infos_lib = sorted(filter(None, (_info_rig(p) for p in lib)), key=lambda x: x["creado"], reverse=True)
    for prio, ruta, nombre in cands + [(2, x["ruta"], None) for x in infos_lib]:
        k = os.path.normcase(os.path.abspath(ruta))
        if k in vistos:
            continue
        info = _info_rig(ruta) if os.path.isfile(ruta) else None
        if not info:
            continue
        vistos.add(k)
        if prio == 2 and info["_huella"] in huellas:
            continue
        huellas.add(info["_huella"])
        if nombre:
            info["nombre"] = str(nombre).strip()[:60]
        info.update(en_proyecto=prio < 2, origen=("registrado", "usado", "biblioteca")[prio])
        out.append(info)
    alias_usados = set()
    for x in out:
        s = _slug_alias(x["nombre"])
        a, n = f"pj:{s}", 1
        while a.lower() in alias_usados:
            n += 1
            a = f"pj:{s}-{n}"
        alias_usados.add(a.lower())
        x["alias"] = a
        x.pop("_huella", None)
    return out


def resolver_rig(ref: str, carpeta: str | None = None, solo_proyecto: bool = False) -> dict | None:
    """Rig de un personaje del guion: "pj:M" (alias de recursos), el nombre («M»), un id de rig («m-d40699») o la
    ruta de un rig.json. `carpeta` = carpeta del proyecto (o su subcarpeta escenas/) para usar sus personajes.
    solo_proyecto=True: solo personajes del proyecto (para un personaje del guion que no trae "rig" ni "medio").
    -> {"ruta": rig.json (con /), "rig": dict, "imagen": imagen de referencia o None, "nombre"} o None."""
    if not isinstance(ref, str) or not ref.strip():
        return None
    ref = ref.strip()
    proy = None
    for c in (carpeta, os.path.dirname(os.path.abspath(carpeta)) if carpeta else None):
        if c and os.path.isfile(os.path.join(c, "proyecto.json")):
            try:
                proy = Proyecto(c)
            except Exception:
                proy = None
            break
    ruta = None
    if ref.lower().endswith("rig.json"):
        ref = _legado.ruta_asset(ref)
        ruta = ref if os.path.isfile(ref) else None
    elif proy is not None or not solo_proyecto:
        lista = personajes_proyecto(proy, biblioteca=not solo_proyecto)
        if solo_proyecto:
            lista = [x for x in lista if x["en_proyecto"]]
        r = ref.lower()
        sin = r[3:] if r.startswith("pj:") else r
        for prueba in (lambda x: x["alias"].lower() in (r, "pj:" + sin),
                       lambda x: x["rig"].lower() == sin,
                       lambda x: _slug_alias(x["nombre"]).lower() == _slug_alias(sin).lower()):
            x = next((x for x in lista if prueba(x)), None)
            if x:
                ruta = x["ruta"]
                break
    if not ruta:
        return None
    rig = _leer(ruta)
    if not isinstance(rig, dict):
        return None
    d = os.path.dirname(os.path.abspath(ruta))
    img = next((p for p in (os.path.join(d, "original.png"), (rig.get("fuente") or {}).get("archivo") or "",
                            os.path.join(d, rig.get("textura") or "textura.png")) if p and os.path.isfile(p)), None)
    return {"ruta": os.path.abspath(ruta).replace("\\", "/"), "rig": rig, "imagen": img,
            "nombre": nombre_personaje(rig, ruta)}


def registrar_personaje(proy: "Proyecto", rig: str, nombre: str | None = None) -> dict:
    """Registra un personaje con huesos como recurso del proyecto (al crearlo o insertarlo en Animar).
    rig = id de rig o ruta de rig.json. Devuelve el personaje (como personajes_proyecto) + nuevo (bool) y
    renombrado (bool)."""
    ruta = rig if str(rig).lower().endswith("rig.json") else os.path.join(dir_rigs(), str(rig), "rig.json")
    info = _info_rig(ruta) if os.path.isfile(ruta) else None
    if not info:
        raise KeyError(f"No existe el personaje (rig) {rig}")
    nombre = (str(nombre).strip()[:60] if nombre and str(nombre).strip() else "") or info["nombre"]
    k = os.path.normcase(os.path.abspath(ruta))
    with _lock:
        d = proy.meta
        lista = [r for r in (d.get("personajes") or []) if isinstance(r, dict)]
        previo = next((r for r in lista if os.path.normcase(os.path.abspath(r.get("ruta", ""))) == k), None)
        nuevo, renombrado = previo is None, False
        if nuevo:
            lista.append({"rig": info["rig"], "ruta": os.path.abspath(ruta), "nombre": nombre, "agregado": ahora()})
        elif previo.get("nombre") != nombre:
            previo["nombre"], renombrado = nombre, True
        if nuevo or renombrado:
            d["personajes"] = lista
            proy._guardar_meta(d)
    x = next((p for p in personajes_proyecto(proy, biblioteca=False)
              if os.path.normcase(os.path.abspath(p["ruta"])) == k), None) or {**info, "alias": "pj:" + _slug_alias(nombre)}
    x.pop("_huella", None)
    return {**x, "nuevo": nuevo, "renombrado": renombrado}


def _animaciones_por_tipo(proy: "Proyecto | None") -> dict:
    """{"humanoide": [ids], "objeto": [ids]}: la biblioteca de /api/rig/animaciones (global + del proyecto)."""
    out = {}
    try:
        from videostudio.animacion.rig import clips as _C
    except Exception:
        return out
    for t in ("humanoide", "objeto"):
        for pid in ((proy.id if proy else None), None):
            try:
                out[t] = [a["id"] for a in _C.listar(pid, t)]
                break
            except Exception:
                continue
    return out


def recursos_para_ia(proy: "Proyecto", biblioteca: bool = True) -> dict:
    """Todo lo que el usuario tiene disponible además de los medios, con alias estables:
        {"personajes": [personajes_proyecto() + animaciones], "animaciones": {tipo: [ids]},
         "modelos3d": [{alias, nombre, ruta, ejemplo}], "escenas": [{alias, nombre, t_in, t_out, personajes, guion}],
         "firmas": [{alias, nombre, tipo}], "fondos": [{alias, nombre, tipo, descripcion}],
         "plugins": [{alias, ref, tipo, descripcion}]}"""
    out = {"personajes": personajes_proyecto(proy, biblioteca=biblioteca)}
    anims = _animaciones_por_tipo(proy)
    for p in out["personajes"]:
        p["animaciones"] = anims.get(p["tipo"], [])
    out["animaciones"] = anims
    _, mods = _usados_en_proyecto(proy)
    ejemplo = os.path.join(RAIZ_APP, "videostudio", "app", "static", "anim", "rig", "modelos")
    todos = [(m["ruta"], m.get("nombre")) for m in mods.values()]
    if os.path.isdir(ejemplo):
        todos += [("/anim/rig/modelos/" + f, None) for f in sorted(os.listdir(ejemplo))
                  if f.lower().endswith((".glb", ".gltf"))]
    m3, vistos = [], set()
    for ruta, nombre in todos:
        base = os.path.splitext(os.path.basename(ruta))[0]
        a = "3d:" + _slug_alias(base).lower()
        if a in vistos:
            continue
        vistos.add(a)
        m3.append({"alias": a, "nombre": nombre or base, "ruta": ruta, "ejemplo": ruta.startswith("/anim/")})
    out["modelos3d"] = m3
    esc, firmas = [], []
    for i, o in enumerate(((proy.plan() or {}).get("overlays") or [])):
        if not isinstance(o, dict) or not (o.get("escena") or o.get("guion")):
            continue
        e = o.get("escena") if isinstance(o.get("escena"), dict) else {}
        g = o.get("guion") if isinstance(o.get("guion"), dict) else {}
        acts = [a for a in (e.get("actores") or []) if isinstance(a, dict)]
        pjs = [a.get("nombre") or a.get("id") for a in acts if a.get("tipo") == "rig2d"]
        pjs += [str(p.get("id")) for p in (g.get("personajes") or []) if isinstance(p, dict) and p.get("id")]
        nombre = e.get("nombre") or (f"escena {g.get('preset')}" if g.get("preset") else "") or f"escena {len(esc) + 1}"
        alias = f"esc:{len(esc) + 1}"
        esc.append({"alias": alias, "nombre": nombre, "overlay": i, "t_in": o.get("t_in"), "t_out": o.get("t_out"),
                    "personajes": pjs[:6], "guion": bool(g)})
        for a in acts:
            if a.get("tipo") in ("firma", "aparicion"):
                firmas.append({"alias": alias, "nombre": a.get("nombre") or nombre, "tipo": a["tipo"]})
    out["escenas"], out["firmas"] = esc, firmas
    try:
        from videostudio.animacion.fondos import biblioteca as _fb
        out["fondos"] = [{"alias": f"fondo:{f['id']}", "nombre": f.get("nombre") or f["id"], "tipo": f.get("tipo"),
                          "descripcion": (f.get("descripcion") or "")[:80]} for f in _fb.listar()][:12]
    except Exception:
        out["fondos"] = []
    try:
        from videostudio.plugins import biblioteca as _pb
        out["plugins"] = [{"alias": f"plugin:{r['ref']}", "ref": r["ref"], "tipo": r.get("tipo"),
                           "descripcion": (r.get("descripcion") or "")[:70]}
                          for r in _pb.listar() if r.get("origen") in ("personal", "empresa")][:15]
    except Exception:
        out["plugins"] = []
    return out


def recursos_txt(rec: dict, max_biblio: int = 8) -> str:
    """Texto compacto de recursos_para_ia para la sesión de Claude (semilla y eventos)."""
    L = []
    pjs = rec.get("personajes") or []
    if pjs:
        L.append('Personajes con huesos (YA están en el proyecto o la biblioteca; en una escena úsalos con "rig": '
                 'alias, p. ej. "personajes": [{"id": "M", "rig": "pj:M"}]; NUNCA pidas que los vuelvan a subir):')
        for p in pjs:
            if p.get("en_proyecto"):
                L.append(f"- {p['alias']} «{p['nombre']}»: {p['tipo']}, {p['huesos']} huesos"
                         + (", con sprites reales" if p.get("sprites") else "") + ", del proyecto")
        lib = [p for p in pjs if not p.get("en_proyecto")]
        if lib:
            L.append("- Biblioteca: " + "; ".join(f"{p['alias']} «{p['nombre']}» ({p['tipo']}"
                                                  + (", sprites reales" if p.get("sprites") else "") + ")"
                                                  for p in lib[:max_biblio])
                     + (f"; y {len(lib) - max_biblio} más" if len(lib) > max_biblio else ""))
        an = rec.get("animaciones") or {}
        if any(an.values()):
            L.append("- Movimientos (\"hace\" en acciones): "
                     + " | ".join(f"{t}: {', '.join(v)}" for t, v in an.items() if v))
    if rec.get("modelos3d"):
        L.append("Modelos 3D (actor modelo3d, params.src): " + "; ".join(
            f"{m['alias']} «{m['nombre']}» {m['ruta']}" + (" (ejemplo)" if m.get("ejemplo") else "")
            for m in rec["modelos3d"]))
    if rec.get("escenas"):
        L.append("Escenas ya en el video: " + "; ".join(
            f"{e['alias']} «{e['nombre']}» {e.get('t_in')}-{e.get('t_out')} s"
            + (f" con {', '.join(map(str, e['personajes']))}" if e.get("personajes") else "") for e in rec["escenas"]))
    if rec.get("firmas"):
        L.append("Firmas y apariciones: " + "; ".join(f"«{f['nombre']}» ({f['tipo']}, en {f['alias']})"
                                                     for f in rec["firmas"]))
    if rec.get("fondos"):
        L.append("Fondos creados por IA: " + "; ".join(f"{f['alias']} «{f['nombre']}»" for f in rec["fondos"]))
    if rec.get("plugins"):
        L.append("Efectos/plugins personales: " + "; ".join(f"{p['ref']} ({p.get('tipo')})" for p in rec["plugins"]))
    try:
        from videostudio import semilla as _sem
        ids_sem = _sem.ids()
        if ids_sem:
            L.append("Biblioteca Semilla incluida (para \"graficos\", \"efectos\" y \"audio_pro.sfx\"): "
                     + ", ".join(f"{i}@1.0.0" for i in ids_sem))
    except Exception:
        pass
    return "\n".join(L)


class Proyecto:
    def __init__(self, carpeta: str):
        self.carpeta = os.path.abspath(carpeta)
        if not os.path.isfile(self.ruta("proyecto.json")):
            raise FileNotFoundError(f"No hay un proyecto en {self.carpeta} (falta proyecto.json)")

    # ------------------------------------------------------------------ creación
    @classmethod
    def crear(cls, nombre: str, carpeta: str | None = None) -> "Proyecto":
        carpeta = os.path.abspath(carpeta or os.path.join(PROYECTOS_DEFECTO, slug(nombre)))
        if os.path.isfile(os.path.join(carpeta, "proyecto.json")):
            raise FileExistsError(f"Ya existe un proyecto en {carpeta}")
        for sub in ("media", "plan.history", "salidas"):
            os.makedirs(os.path.join(carpeta, sub), exist_ok=True)
        _escribir(os.path.join(carpeta, "proyecto.json"),
                  {"formato": "deveyes/proyecto@1", "nombre": nombre, "creado": ahora(),
                   "modificado": ahora(), "medios": []})
        return cls(carpeta)

    @staticmethod
    def listar(raiz: str | None = None) -> list[dict]:
        raiz = raiz or PROYECTOS_DEFECTO
        out = []
        if not os.path.isdir(raiz):
            return out
        for n in sorted(os.listdir(raiz)):
            p = os.path.join(raiz, n, "proyecto.json")
            d = _leer(p)
            if d:
                out.append({"id": n, "nombre": d.get("nombre", n), "carpeta": os.path.dirname(p),
                            "modificado": d.get("modificado"), "medios": len(d.get("medios", []))})
        out.sort(key=lambda x: x.get("modificado") or "", reverse=True)
        return out

    # ------------------------------------------------------------------ archivos
    def ruta(self, *partes) -> str:
        return os.path.join(self.carpeta, *partes)

    @property
    def id(self) -> str:
        return os.path.basename(self.carpeta)

    @property
    def meta(self) -> dict:
        d = _leer(self.ruta("proyecto.json"), {})
        for m in d.get("medios", []) or []:   # migración al leer: medios viejos sin tipo/nota
            migrar_medio(m)
        return d

    def _guardar_meta(self, d: dict):
        d["modificado"] = ahora()
        _escribir(self.ruta("proyecto.json"), d)

    # ------------------------------------------------------------------ medios
    def medios(self, rol: str | None = None, tipo: str | None = None) -> list[dict]:
        """Medios del proyecto (migrados). `rol` filtra por rol ("video", "musica", "logo", "imagen"…);
        `tipo` por tipo ("video", "audio", "imagen")."""
        rol = normalizar_rol(rol)
        return [m for m in self.meta.get("medios", [])
                if (rol is None or m["rol"] == rol) and (tipo is None or m["tipo"] == tipo)]

    def _buscar(self, d: dict, ruta: str) -> dict | None:
        nr = os.path.normcase(os.path.abspath(ruta))
        return next((m for m in d.get("medios", []) if os.path.normcase(os.path.abspath(m["ruta"])) == nr), None)

    def agregar_medio(self, ruta: str, rol: str | None = None, copiar: bool = False, nota: str | None = None) -> dict:
        """Agrega un archivo (se pueden agregar varios de cada tipo). Por defecto guarda la ruta local (no copia GB
        de video). Sin `rol`, usa el de defecto del tipo o la sugerencia por nombre (p. ej. «logo.png» -> logo si
        el proyecto aún no tiene logo); nunca convierte otras imágenes en logo. Si la ruta ya estaba, devuelve ese
        medio (y actualiza rol/nota si se pasaron)."""
        ruta = os.path.abspath(os.path.expandvars(ruta.strip().strip('"')))
        if not os.path.isfile(ruta):
            raise FileNotFoundError(f"No existe el archivo: {ruta}")
        rol = normalizar_rol(rol)
        tipo = TIPO_DE_ROL.get(rol) if rol else None
        tipo_ext = tipo_por_extension(ruta)
        if tipo_ext and tipo and tipo != tipo_ext:
            tipo = tipo_ext   # la extensión manda sobre un rol incompatible (p. ej. rol «logo» para un .mp4)
            rol = None
        tipo = tipo or tipo_ext
        if tipo is None or (rol is not None and rol not in ROLES):
            raise ValueError(f"No sé qué es {os.path.basename(ruta)}; usa un video, un audio (música, voz o "
                             "efecto) o una imagen (PNG, JPG o WEBP)")
        with _lock:
            d = self.meta
            if copiar and not ruta.startswith(self.ruta("media")):
                dest = self.ruta("media", os.path.basename(ruta))
                shutil.copy2(ruta, dest)
                ruta = dest
            previo = self._buscar(d, ruta)
            if previo is not None:
                if rol or nota is not None:
                    return self.actualizar_medio(ruta, rol=rol, nota=nota)
                return previo
            origen = "usuario" if rol else "defecto"
            if not rol:
                rol = ROL_DEFECTO[tipo]
                sug = sugerir_rol(ruta, tipo)
                if sug and not (sug == "logo" and any(m["rol"] == "logo" for m in d["medios"])):
                    rol, origen = sug, "sugerido"
            m = {"ruta": ruta, "tipo": tipo, "rol": rol, "nota": (nota or "").strip()[:MAX_NOTA],
                 "rol_origen": origen, "nombre": os.path.basename(ruta), "bytes": os.path.getsize(ruta),
                 "copiado": ruta.startswith(self.ruta("media")), "agregado": ahora()}
            d["medios"].append(m)
            self._guardar_meta(d)
            return m

    def actualizar_medio(self, ruta: str, rol: str | None = None, nota: str | None = None) -> dict:
        """Cambia el rol y/o la nota de un medio. Devuelve el medio con `cambios` = {campo: [antes, después]}
        (vacío si no cambió nada). Lanza KeyError si no existe y ValueError si el rol no va con su tipo."""
        with _lock:
            d = self.meta
            m = self._buscar(d, ruta)
            if m is None:
                raise KeyError(f"El medio no está en el proyecto: {ruta}")
            cambios = {}
            if rol is not None:
                rol = normalizar_rol(rol)
                if rol not in ROLES_POR_TIPO[m["tipo"]]:
                    raise ValueError(f"Rol «{rol}» no válido para {m['tipo']}; usa uno de: "
                                     + ", ".join(ROLES_POR_TIPO[m["tipo"]]))
                if rol != m["rol"]:
                    cambios["rol"] = [m["rol"], rol]
                    m["rol"] = rol
                m["rol_origen"] = "usuario"
            if nota is not None:
                nota = str(nota).strip()[:MAX_NOTA]
                if nota != m.get("nota", ""):
                    cambios["nota"] = [m.get("nota", ""), nota]
                    m["nota"] = nota
            if cambios or rol is not None:
                m["editado"] = ahora()
                self._guardar_meta(d)
            return {**m, "cambios": cambios}

    def quitar_medio(self, ruta: str):
        with _lock:
            d = self.meta
            d["medios"] = [m for m in d["medios"] if os.path.normcase(m["ruta"]) != os.path.normcase(ruta)]
            self._guardar_meta(d)

    def alias_medios(self) -> dict:
        """Ruta -> alias. Videos A, B... y música M1, M2... (los que asigna el análisis, en el orden del proyecto);
        imágenes: la primera con rol logo = "logo" y las demás img1, img2...; voces voz1...; efectos sfx1..."""
        out, letra, n = {}, 0, 0
        ms = self.medios()
        for m in ms:
            if m["rol"] == "video":
                out[m["ruta"]] = chr(ord("A") + letra) if letra < 26 else f"A{letra}"
                letra += 1
        for m in ms:
            if m["rol"] == "musica":
                n += 1
                out[m["ruta"]] = f"M{n}"
        cont = {"voz": 0, "efecto": 0, "imagen": 0}
        hay_logo = False
        for m in ms:
            if m["rol"] == "logo" and not hay_logo:
                out[m["ruta"]], hay_logo = "logo", True
            elif m["tipo"] == "imagen":
                cont["imagen"] += 1
                out[m["ruta"]] = f"img{cont['imagen']}"
            elif m["rol"] in ("voz", "efecto"):
                cont[m["rol"]] += 1
                out[m["ruta"]] = f"{'voz' if m['rol'] == 'voz' else 'sfx'}{cont[m['rol']]}"
        return out

    # ------------------------------------------------------------------ cuestionario / análisis
    def cuestionario(self) -> dict:
        return _leer(self.ruta("cuestionario.json"), {}) or {}

    def guardar_cuestionario(self, resp: dict):
        _escribir(self.ruta("cuestionario.json"), resp)
        with _lock:
            self._guardar_meta(self.meta)

    def cuestionario_para_claude(self) -> dict:
        """Respuestas + lo que sale de los medios (material, música y logo) sin rutas largas."""
        c = dict(self.cuestionario())
        alias = self.alias_medios()
        vids = self.medios("video")
        if vids:
            c["material"] = [f"{alias[m['ruta']]}: {m['nombre']}" for m in vids]
        mus = self.medios("musica")
        if mus:
            c["musica"] = [f"{alias[m['ruta']]}: {m['nombre']}" for m in mus]
        logo = self.medios("logo")
        if logo:
            c["logo"] = logo[0]["ruta"].replace("\\", "/")
        else:
            c.pop("logo", None)
        # imágenes que no son el logo (alias img1..., o "logo" para logos extra): preparar_plan las pone en `fuentes`
        imgs = {alias[m["ruta"]]: m["ruta"].replace("\\", "/") for m in self.medios(tipo="imagen")
                if alias.get(m["ruta"]) and alias[m["ruta"]] != "logo"}
        if imgs:
            c["imagenes"] = imgs
        else:
            c.pop("imagenes", None)
        return c

    def analisis(self) -> dict | None:
        return _leer(self.ruta("analisis.json"))

    # ------------------------------------------------------------------ plan e historial
    def plan(self) -> dict | None:
        return _leer(self.ruta("plan.json"))

    def _indice(self) -> dict:
        return _leer(self.ruta("plan.history", "indice.json"), {"actual": None, "versiones": []})

    def historial(self) -> list[dict]:
        idx = self._indice()
        out = []
        for v in idx["versiones"]:
            d = dict(v)
            d["actual"] = v["n"] == idx["actual"]
            out.append(d)
        return out

    def guardar_version(self, plan: dict, accion: str, **meta) -> dict:
        """Guarda `plan` como nueva versión (hija de la actual) y la vuelve la actual."""
        with _lock:
            idx = self._indice()
            n = max([v["n"] for v in idx["versiones"]] or [0]) + 1
            nombre = f"v{n:03d}_{slug(accion)}.json"
            info = {"n": n, "archivo": nombre, "accion": accion, "ts": ahora(), "padre": idx["actual"],
                    **{k: v for k, v in meta.items() if k != "plan"}}
            _escribir(self.ruta("plan.history", nombre), {**info, "plan": plan})
            _escribir(self.ruta("plan.json"), plan)
            idx["versiones"].append(info)
            idx["actual"] = n
            _escribir(self.ruta("plan.history", "indice.json"), idx)
            self._guardar_meta(self.meta)
            return info

    def actualizar_version(self, n: int, plan: dict, **meta) -> dict:
        """Reescribe la versión `n` en su lugar (sin crear una nueva): actualiza su entrada del índice con `meta`
        (y ts = ahora), su archivo de historial y, si es la versión actual, plan.json. Devuelve la entrada."""
        with _lock:
            idx = self._indice()
            info = next((v for v in idx["versiones"] if v["n"] == n), None)
            if info is None:
                raise KeyError(f"No existe la versión {n}")
            info.update({k: v for k, v in meta.items() if k not in ("plan", "n", "archivo")})
            info["ts"] = ahora()
            _escribir(self.ruta("plan.history", info["archivo"]), {**info, "plan": plan})
            if idx["actual"] == n:
                _escribir(self.ruta("plan.json"), plan)
            _escribir(self.ruta("plan.history", "indice.json"), idx)
            self._guardar_meta(self.meta)
            return dict(info)

    def version(self, n: int) -> dict:
        v = next((x for x in self._indice()["versiones"] if x["n"] == n), None)
        if not v:
            raise KeyError(f"No existe la versión {n}")
        return _leer(self.ruta("plan.history", v["archivo"]))

    def ir_a_version(self, n: int) -> dict:
        with _lock:
            d = self.version(n)
            idx = self._indice()
            idx["actual"] = n
            _escribir(self.ruta("plan.json"), d["plan"])
            _escribir(self.ruta("plan.history", "indice.json"), idx)
            return d

    def deshacer(self) -> dict:
        """Vuelve a la versión padre de la actual (el historial no se borra: se puede volver con ir_a_version)."""
        idx = self._indice()
        act = next((v for v in idx["versiones"] if v["n"] == idx["actual"]), None)
        if not act or not act.get("padre"):
            raise ValueError("No hay nada que deshacer")
        return self.ir_a_version(act["padre"])

    # ------------------------------------------------------------------ salidas / estado
    def salida(self, preview: bool) -> str:
        return self.ruta("salidas", "preview.mp4" if preview else "final.mp4")

    def estado(self) -> dict:
        return _leer(self.ruta("estado.json"), {}) or {}

    def guardar_estado(self, d: dict):
        _escribir(self.ruta("estado.json"), d)

    def resumen(self) -> dict:
        m = self.meta
        out = {"id": self.id, "carpeta": self.carpeta, "nombre": m.get("nombre"), "medios": m.get("medios", []),
               "alias": {v: k for k, v in self.alias_medios().items()},
               "cuestionario": self.cuestionario(), "tiene_analisis": os.path.isfile(self.ruta("analisis.json")),
               "tiene_plan": os.path.isfile(self.ruta("plan.json")), "historial": self.historial(), "salidas": {}}
        for nombre, prev in (("preview", True), ("final", False)):
            p = self.salida(prev)
            if os.path.isfile(p):
                info = _leer(os.path.splitext(p)[0] + ".render.json", {}) or {}
                out["salidas"][nombre] = {"bytes": os.path.getsize(p), "mtime": os.path.getmtime(p),
                                          "tiempos_s": info.get("tiempos_s"), "resolucion": info.get("resolucion")}
        return out
