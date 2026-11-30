# -*- coding: utf-8 -*-
"""Formato del bloque `toma.cuadro.camara`: validación (errores en español para la IA y el usuario), valores por
defecto y traducción de los campos clásicos de una toma (`movimiento/zoom/pan/keyframes/shake`).

Tiempos `t` = segundos DESDE EL INICIO DE LA TOMA; `cue` = id de un cue del plan (tiempo absoluto de salida, F lo
resuelve). Cada golpe, clave, whip, tilt o sacudida lleva uno de los dos.

    from videostudio.camara import spec
    errs = spec.validar({"modo": "sujeto", "golpes": [{"cue": "c1", "zoom": 0.08}]}, "tomas[0].cuadro.camara")
"""
from __future__ import annotations

import difflib
import math

from .curvas import EASES

MODOS = ("fijo", "sujeto")
SUJETOS = ("cara", "cursor", "acciones", "movimiento", "auto")
DIRS = {"derecha": (1, 0), "izquierda": (-1, 0), "abajo": (0, 1), "arriba": (0, -1)}

# amplitudes por fuerza 1–3 (camara_v2.py)
AMP_GOLPE = {1: 0.05, 2: 0.08, 3: 0.12}
AMP_TILT = {1: 2.2, 2: 3.8, 3: 5.5}
FUERZA_SACUDIDA = {1: 0.3, 2: 0.55, 3: 1.0}
PX_SACUDIDA = 26.0                 # sacudida con fuerza 1.0 (px@1080)

DEF_GOLPE = {"ataque": 0.06, "mantener": 0.0, "soltar": 0.6}
DEF_WHIP_DUR = 0.22
DEF_TILT_DUR = 0.75
DEF_SACUDIDA_DUR = 0.5
DEF_ACCIONES = {"anticipo": 0.25, "ir": 0.45, "mantener": 1.0, "soltar": 0.6, "llenar": 0.45, "zoom_max": 2.2,
                "agrupar": 1.6}
DEF_SEGUIR = {"zona_muerta": 0.035, "suavizado": 0.35}
DEF_ENCUADRE = {"tercios": True, "aire_cabeza": 0.08, "aire_mirada": 0.06, "tam_cara": 0.20}

_CLAVES_RAIZ = {
    "modo", "sujeto", "zoom_base", "zoom_max", "encuadre", "deriva_mano", "asentar_tras_corte", "golpes", "claves",
    "whip", "tilt", "sacudidas", "acciones", "seguir", "auto_cues", "desenfoque_cortes", "centro", "semilla",
    "nota", "clasica",
}
_CLAVES_ENCUADRE = {"tercios", "aire_cabeza", "aire_mirada", "tam_cara", "x", "y"}
_CLAVES_GOLPE = {"cue", "t", "desfase", "zoom", "fuerza", "ataque", "mantener", "soltar", "doble", "desenfoque",
                 "rebote", "nota"}
_CLAVES_CLAVE = {"cue", "t", "desfase", "zoom", "x", "y", "sujeto_x", "sujeto_y", "pan_x", "pan_y", "rot", "ease",
                 "nota"}
_CLAVES_WHIP = {"cue", "t", "desfase", "dir", "dur", "fuerza", "nota"}
_CLAVES_TILT = {"cue", "t", "desfase", "grados", "dur", "fuerza", "nota"}
_CLAVES_SACUDIDA = {"cue", "t", "desfase", "fuerza", "px", "dur", "giro", "estilo", "nota"}
_CLAVES_ACCIONES = set(DEF_ACCIONES)
_CLAVES_SEGUIR = set(DEF_SEGUIR)


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))


def _desconocidas(d: dict, permitidas: set, donde: str, errs: list):
    for k in d:
        if k not in permitidas:
            sug = difflib.get_close_matches(str(k), sorted(permitidas), n=1)
            errs.append(f"{donde}: clave desconocida '{k}'" + (f" (¿quisiste decir '{sug[0]}'?)" if sug else ""))


def _rango(d: dict, k: str, lo: float, hi: float, donde: str, errs: list):
    if k in d:
        v = d[k]
        if not _num(v) or not (lo <= float(v) <= hi):
            errs.append(f"{donde}.{k}: debe ser un número entre {lo:g} y {hi:g} (vale {v!r})")


def _ancla(d: dict, donde: str, errs: list):
    tiene_t, tiene_cue = "t" in d, "cue" in d
    if tiene_t == tiene_cue:
        errs.append(f"{donde}: necesita 't' (s desde el inicio de la toma) o 'cue' (id de un cue), uno de los dos")
    if tiene_t and (not _num(d["t"]) or float(d["t"]) < -5 or float(d["t"]) > 36000):
        errs.append(f"{donde}.t: debe ser un número de segundos (vale {d['t']!r})")
    if tiene_cue and (not isinstance(d["cue"], str) or not d["cue"].strip()):
        errs.append(f"{donde}.cue: debe ser el id (texto) de un cue del plan")
    _rango(d, "desfase", -5, 5, donde, errs)


def _fuerza(d: dict, donde: str, errs: list):
    if "fuerza" in d and (not _num(d["fuerza"]) or int(d["fuerza"]) != d["fuerza"] or not 1 <= d["fuerza"] <= 3):
        errs.append(f"{donde}.fuerza: debe ser 1, 2 o 3 (vale {d['fuerza']!r})")


def _lista(spec: dict, k: str, donde: str, errs: list) -> list:
    v = spec.get(k)
    if v is None:
        return []
    if not isinstance(v, list):
        errs.append(f"{donde}.{k}: debe ser una lista de objetos")
        return []
    out = []
    for i, it in enumerate(v):
        if not isinstance(it, dict):
            errs.append(f"{donde}.{k}[{i}]: debe ser un objeto")
        else:
            out.append((i, it))
    return out


def validar(spec, donde: str) -> list[str]:
    """Errores del bloque `cuadro.camara` (lista vacía = válido). No resuelve cues: eso lo avisa el render."""
    errs: list[str] = []
    if spec is None:
        return errs
    if not isinstance(spec, dict):
        return [f"{donde}: 'camara' debe ser un objeto"]
    _desconocidas(spec, _CLAVES_RAIZ, donde, errs)
    if "modo" in spec and spec["modo"] not in MODOS:
        errs.append(f"{donde}.modo: debe ser uno de {', '.join(MODOS)} (vale {spec['modo']!r})")
    if "sujeto" in spec and spec["sujeto"] not in SUJETOS:
        errs.append(f"{donde}.sujeto: debe ser uno de {', '.join(SUJETOS)} (vale {spec['sujeto']!r})")
    if "zoom_base" in spec and spec["zoom_base"] != "auto":
        _rango(spec, "zoom_base", 1.0, 4.0, donde, errs)
    _rango(spec, "zoom_max", 1.0, 6.0, donde, errs)
    _rango(spec, "deriva_mano", 0.0, 3.0, donde, errs)
    _rango(spec, "desenfoque_cortes", 0.0, 1.0, donde, errs)
    if "semilla" in spec and (not _num(spec["semilla"]) or int(spec["semilla"]) != spec["semilla"]):
        errs.append(f"{donde}.semilla: debe ser un entero")
    for k in ("auto_cues", "clasica"):
        if k in spec and not isinstance(spec[k], bool):
            errs.append(f"{donde}.{k}: debe ser true o false")
    if "centro" in spec:
        c = spec["centro"]
        if not (isinstance(c, (list, tuple)) and len(c) == 2 and all(_num(x) and 0 <= x <= 1 for x in c)):
            errs.append(f"{donde}.centro: debe ser [x, y] normalizado 0..1 (centro de la ventana en la fuente)")
    a = spec.get("asentar_tras_corte")
    if a is not None and not isinstance(a, bool):
        if isinstance(a, dict):
            _desconocidas(a, {"dur", "zoom"}, donde + ".asentar_tras_corte", errs)
            _rango(a, "dur", 0.05, 3.0, donde + ".asentar_tras_corte", errs)
            _rango(a, "zoom", 0.0, 0.3, donde + ".asentar_tras_corte", errs)
        else:
            _rango(spec, "asentar_tras_corte", 0.0, 3.0, donde, errs)
    for k, perm in (("encuadre", _CLAVES_ENCUADRE), ("acciones", _CLAVES_ACCIONES), ("seguir", _CLAVES_SEGUIR)):
        sub = spec.get(k)
        if sub is None:
            continue
        if not isinstance(sub, dict):
            errs.append(f"{donde}.{k}: debe ser un objeto")
            continue
        dd = f"{donde}.{k}"
        _desconocidas(sub, perm, dd, errs)
        if k == "encuadre":
            if "tercios" in sub and not isinstance(sub["tercios"], bool):
                errs.append(f"{dd}.tercios: debe ser true o false")
            _rango(sub, "aire_cabeza", 0.0, 0.4, dd, errs)
            _rango(sub, "aire_mirada", 0.0, 0.3, dd, errs)
            _rango(sub, "tam_cara", 0.03, 0.8, dd, errs)
            _rango(sub, "x", 0.0, 1.0, dd, errs)
            _rango(sub, "y", 0.0, 1.0, dd, errs)
        elif k == "acciones":
            _rango(sub, "anticipo", 0.0, 1.5, dd, errs)
            _rango(sub, "ir", 0.1, 3.0, dd, errs)
            _rango(sub, "mantener", 0.0, 10.0, dd, errs)
            _rango(sub, "soltar", 0.1, 5.0, dd, errs)
            _rango(sub, "llenar", 0.05, 1.0, dd, errs)
            _rango(sub, "zoom_max", 1.0, 6.0, dd, errs)
            _rango(sub, "agrupar", 0.0, 10.0, dd, errs)
        else:
            _rango(sub, "zona_muerta", 0.0, 0.4, dd, errs)
            _rango(sub, "suavizado", 0.0, 3.0, dd, errs)
    for i, g in _lista(spec, "golpes", donde, errs):
        dd = f"{donde}.golpes[{i}]"
        _desconocidas(g, _CLAVES_GOLPE, dd, errs)
        _ancla(g, dd, errs)
        _fuerza(g, dd, errs)
        _rango(g, "zoom", -0.5, 1.0, dd, errs)
        _rango(g, "ataque", 0.0, 2.0, dd, errs)
        _rango(g, "mantener", 0.0, 10.0, dd, errs)
        _rango(g, "soltar", 0.0, 5.0, dd, errs)
        for b in ("doble", "desenfoque", "rebote"):
            if b in g and not isinstance(g[b], bool):
                errs.append(f"{dd}.{b}: debe ser true o false")
    for i, k in _lista(spec, "claves", donde, errs):
        dd = f"{donde}.claves[{i}]"
        _desconocidas(k, _CLAVES_CLAVE, dd, errs)
        _ancla(k, dd, errs)
        _rango(k, "zoom", 1.0, 6.0, dd, errs)
        for p in ("x", "y", "sujeto_x", "sujeto_y"):
            _rango(k, p, 0.0, 1.0, dd, errs)
        for p in ("pan_x", "pan_y"):
            _rango(k, p, -1.0, 1.0, dd, errs)
        _rango(k, "rot", -45.0, 45.0, dd, errs)
        if "ease" in k and k["ease"] not in EASES:
            errs.append(f"{dd}.ease: debe ser una de {', '.join(EASES)} (vale {k['ease']!r})")
        if not any(p in k for p in ("zoom", "x", "y", "sujeto_x", "sujeto_y", "pan_x", "pan_y", "rot")):
            errs.append(f"{dd}: una clave necesita al menos una de zoom, x, y, sujeto_x, sujeto_y, pan_x, pan_y, rot")
    for i, w in _lista(spec, "whip", donde, errs):
        dd = f"{donde}.whip[{i}]"
        _desconocidas(w, _CLAVES_WHIP, dd, errs)
        _ancla(w, dd, errs)
        _fuerza(w, dd, errs)
        if "dir" in w and w["dir"] not in DIRS:
            errs.append(f"{dd}.dir: debe ser una de {', '.join(DIRS)} (vale {w['dir']!r})")
        _rango(w, "dur", 0.06, 1.5, dd, errs)
    for i, w in _lista(spec, "tilt", donde, errs):
        dd = f"{donde}.tilt[{i}]"
        _desconocidas(w, _CLAVES_TILT, dd, errs)
        _ancla(w, dd, errs)
        _fuerza(w, dd, errs)
        _rango(w, "grados", -20.0, 20.0, dd, errs)
        _rango(w, "dur", 0.1, 4.0, dd, errs)
    for i, w in _lista(spec, "sacudidas", donde, errs):
        dd = f"{donde}.sacudidas[{i}]"
        _desconocidas(w, _CLAVES_SACUDIDA, dd, errs)
        _ancla(w, dd, errs)
        if "fuerza" in w and (not _num(w["fuerza"]) or not 0 <= w["fuerza"] <= 1):
            errs.append(f"{dd}.fuerza: debe ser un número entre 0 y 1 (1 = sacudida fuerte de {PX_SACUDIDA:g} "
                        f"px@1080; vale {w['fuerza']!r})")
        _rango(w, "px", 0.0, 120.0, dd, errs)
        _rango(w, "dur", 0.05, 3.0, dd, errs)
        if "giro" in w and not isinstance(w["giro"], bool):
            errs.append(f"{dd}.giro: debe ser true o false")
        if "estilo" in w and w["estilo"] not in ("normal", "clasica"):
            errs.append(f"{dd}.estilo: debe ser normal o clasica")
    return errs


# ---------------------------------------------------------------------------------------------- toma clásica
_EASE_CLASICA = {"lineal": "lineal", "entrada": "entrada", "salida": "salida", "suave": "suave",
                 "mantener": "corte"}


def desde_toma_clasica(sh) -> dict:
    """Traduce los campos clásicos de una `engine.plan.Toma` (zoom z0→z1 con ease-out, pan lineal, keyframes,
    shake) a un spec de cámara equivalente (modo fijo, sin deriva ni asentamiento). Lo usa N cuando una toma con
    `cuadro` no trae `cuadro.camara`."""
    d = float(getattr(sh, "d", 0.0) or 0.0)
    z0, z1 = (max(1.0, float(v)) for v in (getattr(sh, "z", (1.0, 1.0)) or (1.0, 1.0)))
    p0, p1 = (float(v) for v in (getattr(sh, "px", (0, 0)) or (0, 0)))
    q0, q1 = (float(v) for v in (getattr(sh, "py", (0, 0)) or (0, 0)))
    kf = list(getattr(sh, "kf", None) or [])
    claves: list[dict] = []

    def _por_prop(prop: str, defecto: list[dict]):
        ks = sorted((k for k in kf if k.get(prop) is not None), key=lambda k: float(k["t"]))
        if not ks:
            claves.extend(defecto)
            return
        claves.append({"t": 0.0, prop: float(ks[0][prop]), "ease": "corte"})
        for a, b in zip(ks, ks[1:]):
            # en el formato clásico el ease de la clave A gobierna el tramo A→B; aquí es «cómo se llega a B»
            claves.append({"t": float(b["t"]), prop: float(b[prop]),
                           "ease": _EASE_CLASICA.get(a.get("ease") or "suave", "suave")})
        if float(ks[0]["t"]) > 0:
            claves.append({"t": float(ks[0]["t"]), prop: float(ks[0][prop]), "ease": "corte"})

    _por_prop("zoom", [{"t": 0.0, "zoom": z0, "ease": "corte"}] +
              ([{"t": d, "zoom": z1, "ease": "salida"}] if z1 != z0 and d > 0 else []))
    _por_prop("pan_x", [{"t": 0.0, "pan_x": p0, "ease": "corte"}] +
              ([{"t": d, "pan_x": p1, "ease": "lineal"}] if p1 != p0 and d > 0 else []))
    _por_prop("pan_y", [{"t": 0.0, "pan_y": q0, "ease": "corte"}] +
              ([{"t": d, "pan_y": q1, "ease": "lineal"}] if q1 != q0 and d > 0 else []))
    out = {"modo": "fijo", "clasica": True, "deriva_mano": 0.0, "asentar_tras_corte": 0.0,
           "claves": sorted(claves, key=lambda k: k["t"])}
    shake = float(getattr(sh, "sh", 0) or 0)
    if shake > 0:
        out["sacudidas"] = [{"t": 0.0, "px": min(120.0, shake), "estilo": "clasica", "dur": 1.0}]
    return out
