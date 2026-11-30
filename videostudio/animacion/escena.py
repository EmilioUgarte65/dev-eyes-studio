# -*- coding: utf-8 -*-
"""Escenas animadas (`deveyes/escena@1`): carga, validación, rutas, ritmo y clave de caché.

El dibujo lo hace el runtime JS (`videostudio/app/static/anim`); aquí solo se prepara el JSON."""
from __future__ import annotations

import copy
import difflib
import hashlib
import json
import os
from videostudio import legado as _legado

FORMATO = "deveyes/escena@1"
RAIZ_ANIM = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app", "static", "anim")
VERSION = "anim1"   # súbela si cambia el formato de la secuencia (además se hashea el código JS)

COMPORTAMIENTOS = {"fisica", "flotar", "oscilar", "wiggle", "ruta", "orbita", "mirar", "seguir", "resorte",
                   "aparecer", "desaparecer", "squash", "disparador", "pulso", "llegar", "parpadeo",
                   "pegar", "arco", "encarar", "perseguir", "huir"}    # interacciones (docs/interacciones.md)
COMPORTAMIENTOS_CAMARA = {"seguir", "shake", "zoom", "pulso"}
CLAVES_ACTOR = {"id", "tipo", "params", "x", "y", "escala", "escala_x", "escala_y", "rot", "opacidad", "pivote",
                "z", "padre", "t_in", "t_out", "keyframes", "comportamientos", "mezcla", "nombre", "bloqueado"}
EXT_RECURSO = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg", ".json", ".glb", ".gltf", ".bin",
               ".ttf", ".otf", ".woff", ".woff2", ".ktx2")
CLAVES_RUTA = ("src", "sprite", "trazos", "modelo", "url_fuente", "imagen", "atlas", "textura", "rig", "hdr", "entorno")


def tipos_actor() -> list[str]:
    d = os.path.join(RAIZ_ANIM, "actores")
    tipos = sorted(f[:-3] for f in os.listdir(d) if f.endswith(".js")) if os.path.isdir(d) else []
    return tipos + ["sprite"]


_VER = {"firma": None, "v": None}


def version_runtime() -> str:
    """Hash del código JS del runtime (core + actores + vendor): si cambia, se re-renderizan las escenas."""
    arch = []
    for sub in ("core", "actores", "vendor"):
        for raiz, dirs, fs in os.walk(os.path.join(RAIZ_ANIM, sub)):
            dirs.sort()
            for f in sorted(fs):
                if f.endswith((".js", ".mjs")):
                    p = os.path.join(raiz, f)
                    st = os.stat(p)
                    arch.append((os.path.relpath(raiz, RAIZ_ANIM), f, st.st_size, st.st_mtime_ns))
    firma = repr(arch)
    if _VER["firma"] != firma:
        h = hashlib.sha256(VERSION.encode())
        for sub, f, _, _ in arch:
            with open(os.path.join(RAIZ_ANIM, sub, f), "rb") as fh:
                h.update(sub.encode() + f.encode() + fh.read())
        _VER.update(firma=firma, v=h.hexdigest()[:16])
    return _VER["v"]


def cargar(valor, base_dir: str | None = None) -> dict:
    """Escena desde un dict o la ruta a un .escena.json (relativa a base_dir)."""
    if isinstance(valor, str):
        ruta = valor if os.path.isabs(valor) or not base_dir else os.path.join(base_dir, valor)
        with open(ruta, encoding="utf-8-sig") as fh:
            esc = json.load(fh)
        esc.setdefault("_base", os.path.dirname(os.path.abspath(ruta)))
        return esc
    return copy.deepcopy(valor)


def _sug(x, opciones):
    s = difflib.get_close_matches(str(x), list(opciones), n=1)
    return f" (¿quisiste decir '{s[0]}'?)" if s else ""


def validar(esc: dict, donde: str = "escena") -> list[str]:
    """Errores de estructura (en español, con sugerencias). Lista vacía = válida."""
    err = []
    if not isinstance(esc, dict):
        return [f"{donde}: debe ser un objeto"]
    if _legado.formato(esc.get("formato", FORMATO)) != FORMATO:
        err.append(f"{donde}.formato: se esperaba '{FORMATO}'")
    actores = esc.get("actores")
    if not isinstance(actores, list):
        return err + [f"{donde}.actores: debe ser una lista"]
    tipos = set(tipos_actor())
    ids = set()
    for i, a in enumerate(actores):
        d = f"{donde}.actores[{i}]"
        if not isinstance(a, dict):
            err.append(f"{d}: debe ser un objeto")
            continue
        for k in a:
            if k not in CLAVES_ACTOR and not k.startswith("_"):
                err.append(f"{d}: campo no reconocido '{k}'{_sug(k, CLAVES_ACTOR)}")
        aid = a.get("id", f"a{i}")
        if aid in ids:
            err.append(f"{d}.id: '{aid}' está repetido")
        ids.add(aid)
        tipo = a.get("tipo", "forma")
        if tipo not in tipos:
            err.append(f"{d}.tipo: el actor '{tipo}' no existe{_sug(tipo, tipos)}")
        if "keyframes" in a and (not isinstance(a["keyframes"], list)
                                 or any(not isinstance(k, dict) or not isinstance(k.get("t"), (int, float)) for k in a["keyframes"])):
            err.append(f"{d}.keyframes: cada keyframe necesita 't' numérico")
        for j, c in enumerate(a.get("comportamientos") or []):
            t = c.get("tipo") if isinstance(c, dict) else None
            if t not in COMPORTAMIENTOS:
                err.append(f"{d}.comportamientos[{j}]: el comportamiento '{t}' no existe{_sug(t, COMPORTAMIENTOS)}")
    for i, a in enumerate(actores):
        if isinstance(a, dict):
            if a.get("padre") and a["padre"] not in ids:
                err.append(f"{donde}.actores[{i}].padre: no existe el actor '{a['padre']}'")
            for j, c in enumerate(a.get("comportamientos") or []):
                if isinstance(c, dict) and c.get("objetivo") and c["objetivo"] not in ids:
                    err.append(f"{donde}.actores[{i}].comportamientos[{j}].objetivo: no existe el actor '{c['objetivo']}'")
    for j, c in enumerate((esc.get("camara") or {}).get("comportamientos") or []):
        t = c.get("tipo") if isinstance(c, dict) else None
        if t not in COMPORTAMIENTOS_CAMARA:
            err.append(f"{donde}.camara.comportamientos[{j}]: '{t}' no existe{_sug(t, COMPORTAMIENTOS_CAMARA)}")
    return err


def _parece_ruta(v) -> bool:
    return isinstance(v, str) and (v.lower().endswith(EXT_RECURSO)) and not v.startswith(("http:", "https:", "data:", "/api/"))


def resolver_rutas(esc: dict, base_dir: str | None) -> dict:
    """Vuelve absolutas las rutas relativas (recursos y params de ruta), respecto de base_dir o de `_base`."""
    base = esc.get("_base") or base_dir
    if not base:
        return esc

    def absol(v):
        v = os.path.expandvars(v)
        return v if os.path.isabs(v) else os.path.normpath(os.path.join(base, v))

    rec = esc.get("recursos") or {}
    for k, v in list(rec.items()):
        if _parece_ruta(v):
            rec[k] = absol(v)
    for a in esc.get("actores") or []:
        p = a.get("params") or {}
        for k in CLAVES_RUTA:
            v = p.get(k)
            if _parece_ruta(v) and v not in rec:
                p[k] = absol(v)
    esc.pop("_base", None)
    return esc


def archivos(esc: dict) -> list[str]:
    """Rutas locales que usa la escena (para la clave de caché y para el servidor de recursos)."""
    out = []
    rec = esc.get("recursos") or {}
    for v in rec.values():
        if _parece_ruta(v):
            out.append(v)
    for a in esc.get("actores") or []:
        for k in CLAVES_RUTA:
            v = (a.get("params") or {}).get(k)
            if _parece_ruta(v) and v not in rec:
                out.append(v)
    return sorted(set(out))


def clave(esc: dict, ancho: int, alto: int, fps: float, dur: float, desde: float = 0.0) -> str:
    ids = []
    for r in archivos(esc):
        try:
            st = os.stat(r)
            ids.append((r, st.st_size, st.st_mtime_ns))
        except OSError:
            ids.append((r, None))
    txt = json.dumps([esc, ancho, alto, fps, round(dur, 4), round(desde, 4), ids, version_runtime()],
                     sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(txt.encode("utf-8")).hexdigest()[:24]


# ------------------------------------------------------------------ integración con el plan (engine)
def spec_overlay(o: dict, base_dir: str, W: int, H: int, fps: float, dur: float, donde: str, err: list,
                 fuentes: dict | None = None) -> dict:
    """Spec del overlay `escena` para el motor. Añade errores a `err`. `fuentes` (las del plan): los alias
    (logo, img1, A…) usados como ruta en recursos o params de los actores se cambian por su archivo."""
    try:
        esc = cargar(o["escena"], base_dir)
    except (OSError, ValueError) as e:
        err.append(f"{donde}.escena: no se pudo leer la escena ({e})")
        return {}
    if fuentes:
        from .compositor import normalizar_escena
        normalizar_escena(esc, fuentes, None)
    for k in ("guion_hash", "sonidos", "informe", "interacciones"):   # metadatos: no afectan el dibujo ni la caché
        esc.pop(k, None)
    if esc.get("ancho") and esc.get("alto") and (int(esc["ancho"]), int(esc["alto"])) != (int(W), int(H)) \
            and esc.get("reescalar", True) is not False:
        esc = reescalar(esc, W, H)    # escena hecha para otro formato ("Crear versión para…"): coordenadas relativas
    errs = validar(esc, donde + ".escena")
    err.extend(errs)
    esc = resolver_rutas(esc, base_dir)
    esc.setdefault("ancho", W)
    esc.setdefault("alto", H)
    for r in archivos(esc):
        if not os.path.exists(r):
            err.append(f"{donde}.escena: no existe el archivo {r}")
    return dict(escena=esc, salida=[W, H], fps=fps, dur=round(dur, 6))


def completar_ritmo(plan) -> None:
    """Pone en cada escena sin `ritmo` la rejilla de beats del plan, en segundos de la escena (0 = t_in)."""
    try:
        from videostudio.efectos.integracion import rejilla_beats
        rejilla, spb, _ = rejilla_beats(plan)
    except Exception:
        return
    for ov in plan.overlays:
        if ov.tipo != "escena":
            continue
        esc = ov.spec.get("escena") or {}
        if esc.get("ritmo") or not rejilla:
            continue
        bs = [round(tb - ov.t_in, 4) for tb, _ in rejilla if ov.t_in - 2 <= tb <= ov.t_out + 2]
        if bs:
            esc["ritmo"] = {"beats": bs}


def nueva(ancho: int = 1920, alto: int = 1080, dur: float = 5.0, semilla: int = 1) -> dict:
    return {"formato": FORMATO, "ancho": ancho, "alto": alto, "duracion": dur, "semilla": semilla,
            "recursos": {}, "actores": []}


# ------------------------------------------------------------------ escenas independientes de la resolución
_TAM = ("ancho", "alto", "radio", "radio_y", "radio_interior", "tamano", "ancho_max", "grosor", "grosor_marcador",
        "ancho_img", "amplitud_px", "altura", "fuerza", "distancia", "margen_pantalla")
_TAM_COMP = ("amplitud", "altura", "fuerza", "distancia", "radio")
_POS_X = ("x",)
_POS_Y = ("y", "suelo")


def reescalar(esc: dict, W2: int, H2: int, modo: str = "relativo", area=None) -> dict:
    """Copia de la escena llevada a W2×H2. Posiciones RELATIVAS (x/ancho, y/alto: lo que estaba al 88 % de la
    altura sigue ahí), tamaños con min(W2/W, H2/H) (nada se deforma ni se sale), fondos a cubrir el cuadro y
    globos dentro del área segura del nuevo formato. modo "ajustar": todo con el mismo factor y centrado."""
    import copy
    e = copy.deepcopy(esc)
    W, H = float(e.get("ancho") or 1920), float(e.get("alto") or 1080)
    sx, sy = W2 / W, H2 / H
    s = min(sx, sy)
    if modo == "ajustar":
        ox, oy = (W2 - W * s) / 2, (H2 - H * s) / 2
        fx, fy = (lambda v: v * s + ox), (lambda v: v * s + oy)
    else:
        fx, fy = (lambda v: v * sx), (lambda v: v * sy)
    if area is None:
        try:
            from videostudio.engine.formatos import area_segura
            area = [float(v) for v in area_segura(int(W2), int(H2), e.get("plataforma"))]
        except Exception:  # noqa: BLE001
            area = [W2 * 0.04, H2 * 0.04, W2 * 0.96, H2 * 0.96]

    def num(v):
        return isinstance(v, (int, float)) and not isinstance(v, bool)

    def punto(o):   # [x, y] o {x, y} o keyframes de objetivo
        if isinstance(o, list) and len(o) >= 2 and num(o[0]) and num(o[1]):
            return [round(fx(o[0]), 2), round(fy(o[1]), 2)] + o[2:]
        if isinstance(o, list):
            return [punto(k) for k in o]
        if isinstance(o, dict):
            o = dict(o)
            if num(o.get("x")):
                o["x"] = round(fx(o["x"]), 2)
            if num(o.get("y")):
                o["y"] = round(fy(o["y"]), 2)
            return o
        return o
    for a in e.get("actores") or []:
        fondo = a.get("tipo") in ("fondo", "fondo_codigo") or (a.get("z", 0) <= -100 and a.get("tipo") == "imagen")
        for k in ("x",):
            if num(a.get(k)):
                a[k] = round(W2 / 2 if fondo else fx(a[k]), 2)
        if num(a.get("y")):
            a["y"] = round(H2 / 2 if fondo else fy(a["y"]), 2)
        for kf in a.get("keyframes") or []:
            if num(kf.get("x")):
                kf["x"] = round(fx(kf["x"]), 2)
            if num(kf.get("y")):
                kf["y"] = round(fy(kf["y"]), 2)
        p = a.get("params") or {}
        if fondo and a.get("tipo") == "imagen" and num(p.get("ancho")):
            p["ancho"] = round(p["ancho"] * max(sx, sy), 1)
        elif not fondo:
            for k in _TAM:
                if num(p.get(k)):
                    p[k] = round(p[k] * s, 2)
            if isinstance(p.get("area"), list):
                p["area"] = [round(v * s, 2) if num(v) else v for v in p["area"]]
            if num(p.get("suelo")):
                p["suelo"] = round(fy(p["suelo"]), 2)
        if a.get("tipo") == "globo":
            p["area_segura"] = [round(v, 1) for v in area]
            if num(p.get("ancho_max")):
                p["ancho_max"] = round(min(p["ancho_max"], (area[2] - area[0]) * 0.92), 1)
        if isinstance(p.get("cola"), list):
            p["cola"] = punto(p["cola"])
        iks = p.get("ik")
        for q in (iks if isinstance(iks, list) else [iks] if isinstance(iks, dict) else []):
            if q.get("espacio") == "escena" and not (isinstance(q.get("objetivo"), dict) and q["objetivo"].get("actor")):
                q["objetivo"] = punto(q.get("objetivo"))
            elif q.get("espacio", "local") == "local" and q.get("objetivo") is not None:
                pass   # local: ya escala con el actor
        for c in a.get("comportamientos") or []:
            for k in _TAM_COMP:
                if num(c.get(k)) and not (k == "amplitud" and c.get("prop") in ("escala", "escala_x", "escala_y", "rot", "opacidad")):
                    c[k] = round(c[k] * s, 2)
            if isinstance(c.get("offset"), list):
                c["offset"] = [round(v * s, 2) if num(v) else v for v in c["offset"]]
    cam = e.get("camara")
    if isinstance(cam, dict):
        if num(cam.get("x")):
            cam["x"] = round(fx(cam["x"]), 2)
        if num(cam.get("y")):
            cam["y"] = round(fy(cam["y"]), 2)
        for kf in cam.get("keyframes") or []:
            if num(kf.get("x")):
                kf["x"] = round(fx(kf["x"]), 2)
            if num(kf.get("y")):
                kf["y"] = round(fy(kf["y"]), 2)
        for c in cam.get("comportamientos") or []:
            if num(c.get("fuerza")):
                c["fuerza"] = round(c["fuerza"] * s, 2)
    fis = e.get("fisica")
    if isinstance(fis, dict):
        if num(fis.get("suelo")):
            fis["suelo"] = round(fy(fis["suelo"]), 2)
        if num(fis.get("gravedad")):
            fis["gravedad"] = round(fis["gravedad"] * s, 2)
    e["ancho"], e["alto"] = int(W2), int(H2)
    e["reescalada_de"] = [int(W), int(H)]
    return e
