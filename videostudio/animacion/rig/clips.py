# -*- coding: utf-8 -*-
"""Clips de animación retargeteables para rigs 2D (formato `de-anim` v1, archivos `<id>.anim.json`).

Un clip guarda keyframes de ROTACIÓN por nombre de hueso estándar (los 15 del auto-rig humanoide) o por posición
relativa en una cadena ("@0.5" = mitad de la cadena), más pistas de la raíz. Convención (igual que nucleo.js):

- rotación local en grados, sentido horario en pantalla, SUMADA al reposo del dibujo;
- el clip está escrito para un personaje que MIRA A LA DERECHA (frente = 1); al aplicarlo a un rig con
  frente = -1 se niegan rotaciones, dx y giro (espejo);
- raíz: dx, dy en fracción del ALTO del rig (dy < 0 = sube), giro en grados alrededor del ancla, ex/ey escala;
- "torso.sl" / "torso.sa": estiramiento a lo largo / ancho del hueso (factor, 1 = nada).

    {"formato": "de-anim", "version": 1, "id": "caminar", "nombre": "Caminar", "tipo_rig": "humanoide",
     "duracion": 1.1, "bucle": true, "bucle_desde": 0, "fps": 30, "easing": "curva",
     "pistas": {"muslo_i": [[0, -24], [0.55, 24, "suave"], ...]},   # [t, valor, ease?] (ease del tramo que sale)
     "raiz": {"dy": [[0, 0], ...]}, "eventos": [{"t": 0.3, "nombre": "paso"}], "etiquetas": ["locomoción"],
     "ritmo": {"beats": 2}   (opcional: el clip dura N beats y se estira al beat de la escena),
     "reposo": {"brazo_i": 90, ...}  (opcional: ángulos de reposo del esqueleto de origen, para "ajuste_reposo"),
     "ajuste_reposo": 0..1, "origen": "procedural|poses|titere|video|ia|combinado", "preview": "<id>.gif"}

Easings: los de anim/core/ease.js + "curva" (Hermite por los keyframes vecinos: suave y sin paradas).
"""
from __future__ import annotations

import copy
import datetime as _dt
import json
import math
import os
import re

import numpy as np

from .construir import RAIZ_REPO
from videostudio import legado as _legado

FORMATO, VERSION = "de-anim", 1
DIR_ANIMS = os.environ.get("DEVEYES_ANIMACIONES") or os.path.join(RAIZ_REPO, "assets", "animaciones")
EXT = ".anim.json"

HUESOS_HUMANOIDE = ["pelvis", "torso", "cabeza", "brazo_i", "antebrazo_i", "mano_i", "brazo_d", "antebrazo_d",
                    "mano_d", "muslo_i", "pierna_i", "pie_i", "muslo_d", "pierna_d", "pie_d"]
PADRES = {"pelvis": None, "torso": "pelvis", "cabeza": "torso"}
for _s in ("_i", "_d"):
    PADRES.update({"brazo" + _s: "torso", "antebrazo" + _s: "brazo" + _s, "mano" + _s: "antebrazo" + _s,
                   "muslo" + _s: "pelvis", "pierna" + _s: "muslo" + _s, "pie" + _s: "pierna" + _s})

# ángulo de reposo canónico en el mundo (grados, y hacia abajo, mirando a la derecha)
REPOSO = {"pelvis": -90, "torso": -90, "cabeza": -90, "brazo": 90, "antebrazo": 90, "mano": 90,
          "muslo": 90, "pierna": 90, "pie": 0}
# límites articulares (rotación local sumada al reposo, convención frente = 1). Signo y significado:
LIMITES = {"pelvis": (-30, 30), "torso": (-40, 75), "cabeza": (-45, 45), "brazo": (-200, 80),
           "antebrazo": (-160, 10), "mano": (-70, 70), "muslo": (-130, 50), "pierna": (-5, 160), "pie": (-75, 90)}
SIGNIFICADO = {"torso": "+ inclina adelante", "cabeza": "+ baja la cabeza (asiente)",
               "brazo": "- adelante/arriba (-90 horizontal al frente, -180 arriba), + atrás",
               "antebrazo": "- dobla el codo hacia adelante/arriba", "mano": "- adelante",
               "muslo": "- levanta la pierna adelante", "pierna": "+ dobla la rodilla", "pie": "+ punta abajo",
               "pelvis": "gira caderas y piernas"}
LIMITES_RAIZ = {"dx": (-3, 3), "dy": (-1.5, 0.6), "giro": (-360, 360), "ex": (0.3, 2), "ey": (0.3, 2)}
TIPOS_RIG = ("humanoide", "cadena", "cuadrupedo", "cualquiera")
# esqueleto canónico (px; alto 1000, pies en y = 1000) para previsualizar, hornear y convertir mocap
CANONICO = {
    "pelvis": ((200, 500), (200, 445)), "torso": ((200, 500), (200, 200)), "cabeza": ((200, 200), (212, 20)),
    "brazo_i": ((212, 210), (212, 380)), "antebrazo_i": ((212, 380), (212, 530)), "mano_i": ((212, 530), (212, 600)),
    "brazo_d": ((188, 210), (188, 380)), "antebrazo_d": ((188, 380), (188, 530)), "mano_d": ((188, 530), (188, 600)),
    "muslo_i": ((210, 500), (210, 730)), "pierna_i": ((210, 730), (210, 950)), "pie_i": ((210, 950), (290, 985)),
    "muslo_d": ((190, 500), (190, 730)), "pierna_d": ((190, 730), (190, 950)), "pie_d": ((190, 950), (270, 985)),
}


def base_de(nombre: str) -> str:
    return re.sub(r"_[id]$", "", nombre)


def limite(nombre: str):
    return LIMITES.get(base_de(nombre))


def rig_canonico() -> dict:
    """Rig humanoide canónico (de-rig2d mínimo, sin textura real) para previsualizar y probar."""
    H = [{"nombre": n, "padre": PADRES[n], "inicio": list(CANONICO[n][0]), "fin": list(CANONICO[n][1])}
         for n in HUESOS_HUMANOIDE]
    return {"formato": "de-rig2d", "version": 1, "tipo": "humanoide", "ancho": 400, "alto": 1000,
            "ancla": [200, 1000], "frente": 1, "huesos": H,
            "malla": {"vertices": [0, 0, 1, 0, 0, 1], "triangulos": [0, 1, 2]},
            "pesos": {"k": 4, "indices": [0] * 12, "valores": [1, 0, 0, 0] * 3}}


def cadena_canonica(n: int = 8) -> dict:
    H, padre = [], None
    for i in range(n):
        H.append({"nombre": f"seg_{i + 1}", "padre": padre, "inicio": [i * 100, 100], "fin": [(i + 1) * 100, 100]})
        padre = f"seg_{i + 1}"
    return {"formato": "de-rig2d", "version": 1, "tipo": "objeto", "ancho": n * 100, "alto": 200, "ancla": [0, 100],
            "frente": 1, "huesos": H, "malla": {"vertices": [0, 0, 1, 0, 0, 1], "triangulos": [0, 1, 2]},
            "pesos": {"k": 4, "indices": [0] * 12, "valores": [1, 0, 0, 0] * 3}}


# ------------------------------------------------------------------ easing (mismos nombres que core/ease.js)
_C1 = 1.70158
_C3 = _C1 + 1


def _rebote(p):
    n1, d1 = 7.5625, 2.75
    if p < 1 / d1:
        return n1 * p * p
    if p < 2 / d1:
        p -= 1.5 / d1
        return n1 * p * p + 0.75
    if p < 2.5 / d1:
        p -= 2.25 / d1
        return n1 * p * p + 0.9375
    p -= 2.625 / d1
    return n1 * p * p + 0.984375


EASES = {
    "lineal": lambda p: p, "entrada": lambda p: p * p, "salida": lambda p: 1 - (1 - p) ** 2,
    "suave": lambda p: p * p * (3 - 2 * p), "mantener": lambda p: 0.0,
    "entrada_salida": lambda p: 4 * p ** 3 if p < 0.5 else 1 - (-2 * p + 2) ** 3 / 2,
    "cubica_salida": lambda p: 1 - (1 - p) ** 3,
    "atras": lambda p: 1 + _C3 * (p - 1) ** 3 + _C1 * (p - 1) ** 2,
    "atras_entrada": lambda p: _C3 * p ** 3 - _C1 * p * p,
    "elastico": lambda p: p if p in (0, 1) else 2 ** (-10 * p) * math.sin((p * 10 - 0.75) * (2 * math.pi / 3)) + 1,
    "rebote": _rebote, "expo_salida": lambda p: 1 if p == 1 else 1 - 2 ** (-10 * p),
    "seno": lambda p: -(math.cos(math.pi * p) - 1) / 2,
}
EASE_NOMBRES = list(EASES) + ["curva"]


def valor_pista(keys: list, t: float, ease_def: str = "curva") -> float:
    """Valor de una pista [[t, v, ease?], ...] (ordenada) en t (ya en tiempo del clip)."""
    n = len(keys)
    if n == 0:
        return 0.0
    if t <= keys[0][0] or n == 1:
        return float(keys[0][1])
    if t >= keys[-1][0]:
        return float(keys[-1][1])
    lo, hi = 0, n - 1
    while hi - lo > 1:
        m = (lo + hi) // 2
        if keys[m][0] <= t:
            lo = m
        else:
            hi = m
    a, b = keys[lo], keys[lo + 1]
    dt = max(1e-9, b[0] - a[0])
    u = (t - a[0]) / dt
    e = a[2] if len(a) > 2 and a[2] else ease_def
    if e == "curva":
        p = keys[lo - 1] if lo > 0 else a
        q = keys[lo + 2] if lo + 2 < n else b
        m0 = (b[1] - p[1]) / max(1e-9, b[0] - p[0]) * dt
        m1 = (q[1] - a[1]) / max(1e-9, q[0] - a[0]) * dt
        u2, u3 = u * u, u * u * u
        return float((2 * u3 - 3 * u2 + 1) * a[1] + (u3 - 2 * u2 + u) * m0 + (-2 * u3 + 3 * u2) * b[1] + (u3 - u2) * m1)
    f = EASES.get(e, EASES["suave"])
    return float(a[1] + (b[1] - a[1]) * f(min(1.0, max(0.0, u))))


def tiempo_clip(clip: dict, tc: float) -> float:
    """Tiempo local → tiempo dentro del clip (bucle con `bucle_desde`, o se queda en el último cuadro)."""
    dur = max(1e-6, float(clip.get("duracion", 1)))
    if clip.get("bucle"):
        ini = min(max(0.0, float(clip.get("bucle_desde") or 0)), dur * 0.999)
        if tc < ini:
            return max(0.0, tc)
        return ini + (tc - ini) % (dur - ini)
    return min(dur, max(0.0, tc))


def muestrear(clip: dict, t: float, bucle: bool = True) -> dict:
    """{"rot": {hueso: grados}, "raiz": {dx, dy, giro, ex, ey}, "esc": {"torso.sl": f}} en el tiempo local t."""
    tt = tiempo_clip(clip, t) if bucle else min(float(clip["duracion"]), max(0.0, t))
    e = clip.get("easing", "curva")
    rot, esc, prof = {}, {}, {}
    for n, k in (clip.get("pistas") or {}).items():
        if n.endswith(".z"):  # profundidad por pieza (2.5D): solo la usa el runtime al ordenar las capas
            prof[n] = valor_pista(k, tt, e)
            continue
        (esc if n.endswith((".sl", ".sa")) else rot)[n] = valor_pista(k, tt, e)
    raiz = {n: valor_pista(k, tt, e) for n, k in (clip.get("raiz") or {}).items()}
    return {"rot": rot, "raiz": raiz, "esc": esc, "z": prof}


# ------------------------------------------------------------------ retarget por nombres
_IZQ = {"l", "left", "izq", "izquierdo", "izquierda", "i", "lft"}
_DER = {"r", "right", "der", "derecho", "derecha", "d", "rgt"}
_ALIAS = {
    "pelvis": ["pelvis", "hips", "hip", "cadera", "caderas", "root", "raiz", "pelvic"],
    "torso": ["torso", "spine", "spine1", "chest", "pecho", "columna", "tronco", "body", "upperbody", "espalda"],
    "cabeza": ["cabeza", "head", "neck", "cuello", "craneo"],
    "brazo": ["brazo", "upperarm", "arm", "uparm", "hombro", "shoulder", "biceps"],
    "antebrazo": ["antebrazo", "forearm", "lowerarm", "lowarm", "elbow", "codo"],
    "mano": ["mano", "hand", "wrist", "muneca", "palm"],
    "muslo": ["muslo", "thigh", "upleg", "upperleg", "femur"],
    "pierna": ["pierna", "shin", "calf", "leg", "lowerleg", "lowleg", "knee", "rodilla", "espinilla", "canilla"],
    "pie": ["pie", "foot", "ankle", "tobillo", "toe", "pies"],
}
_BASE_DE_ALIAS = {a: b for b, lista in _ALIAS.items() for a in lista}


def normalizar_nombre(nombre: str) -> str | None:
    """'LeftForeArm' | 'forearm.L' | 'mixamorig:LeftUpLeg' | 'brazo_izq' → nombre estándar ('antebrazo_i'…)."""
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", nombre.split(":")[-1])
    toks = [x for x in re.split(r"[_\.\-\s]+", s.lower()) if x and x != "mixamorig"]
    lado = ""
    resto = []
    for x in toks:
        if x in _IZQ and not lado:
            lado = "_i"
        elif x in _DER and not lado:
            lado = "_d"
        else:
            resto.append(x)
    if not resto:
        return None
    clave = "".join(resto)
    clave = re.sub(r"\d+$", "", clave) if clave not in _BASE_DE_ALIAS else clave
    b = _BASE_DE_ALIAS.get(clave)
    if b is None:
        return None
    if b in ("pelvis", "torso", "cabeza"):
        return b if not lado else None
    return b + lado if lado else None


def mapa_huesos(nombres: list[str]) -> dict:
    """{nombre estándar: nombre en el rig}. El primero que coincide gana (Spine antes que Spine1; Head antes que Neck)."""
    out = {}
    for n in nombres:
        if n in PADRES and n not in out:
            out[n] = n
    for n in nombres:
        std = normalizar_nombre(n)
        if std and std not in out:
            out[std] = n
    # si hay cuello y cabeza, "cabeza" debe ser la cabeza
    heads = [n for n in nombres if normalizar_nombre(n) == "cabeza" and re.search(r"head|cabeza", n, re.I)]
    if heads and out.get("cabeza") not in heads and "cabeza" not in nombres:
        out["cabeza"] = heads[0]
    return out


def profundidades(rig: dict) -> dict:
    H = rig["huesos"]
    idx = {b["nombre"]: b for b in H}
    d = {}
    for b in H:
        k, q = 0, b
        while q.get("padre") and k < 64:
            q = idx.get(q["padre"]) or {}
            k += 1
        d[b["nombre"]] = k
    return d


def _pistas_cadena(clip: dict) -> list:
    return sorted((float(n[1:]), n) for n in (clip.get("pistas") or {}) if n.startswith("@"))


def _ang(v) -> float:
    return math.degrees(math.atan2(v[1][1] - v[0][1], v[1][0] - v[0][0]))


def _envolver(a: float) -> float:
    return (a + 180) % 360 - 180


def aplicar_a_rig(clip: dict, rig: dict, t: float, ajuste_reposo: float | None = None) -> dict:
    """Rotaciones que el clip da a CADA hueso del rig en t (retarget por nombres/cadena, espejo por frente).

    Devuelve {"rot": {hueso_del_rig: grados}, "dx": px, "dy": px, "giro": grados, "ex", "ey", "esc": {..}}.
    Es la referencia en Python de clips.js (mismas reglas); lo usan las pruebas y la validación."""
    m = muestrear(clip, t)
    f = -1.0 if (rig.get("frente") or 1) < 0 else 1.0
    nombres = [b["nombre"] for b in rig["huesos"]]
    rot = {}
    if _pistas_cadena(clip):
        prof = profundidades(rig)
        mx = max(prof.values()) or 1
        pos = _pistas_cadena(clip)
        xs = [p for p, _ in pos]
        for n in nombres:
            if prof[n] == 0:
                continue
            u = prof[n] / mx
            vals = [m["rot"][k] for _, k in pos]
            v = float(np.interp(u, xs, vals))
            rot[n] = v * (-1 if n.startswith("seg_b") else 1)
    mapa = mapa_huesos(nombres)
    for std, v in m["rot"].items():
        if std.startswith("@"):
            continue
        dest = mapa.get(std)
        if dest:
            rot[dest] = rot.get(dest, 0) + v
    inv = {v: k for k, v in mapa.items()}
    g = signos(rig, mapa)
    frontal = vista_de(rig) == "frente" and "frente" not in (clip.get("etiquetas") or [])
    out = {}
    for n, v in rot.items():
        std = inv.get(n)
        k = FRENTE_ESCALA.get(base_de(std), 1.0) if (frontal and std) else 1.0
        out[n] = v * g.get(n, f) * k
    reposo = clip.get("reposo")
    solo = None if reposo else EXTREMIDADES
    ar = ajuste_reposo if ajuste_reposo is not None else clip.get("ajuste_reposo")
    if ar is None:
        ar = 1.0 if desvio_reposo(rig, mapa, g) else 0.0
    if ar:
        for n, c in correcciones(rig, mapa, g, reposo or REPOSO_STD, solo).items():
            out[n] = out.get(n, 0.0) + ar * c
    alto = float(rig.get("alto", 1000))
    rz = m["raiz"]
    return {"rot": out, "dx": rz.get("dx", 0) * alto * f, "dy": rz.get("dy", 0) * alto,
            "giro": rz.get("giro", 0) * f, "ex": rz.get("ex", 1), "ey": rz.get("ey", 1),
            "esc": {mapa.get(k.split(".")[0], k.split(".")[0]) + "." + k.split(".")[1]: v for k, v in m["esc"].items()}}


EXTREMIDADES = ("brazo", "antebrazo", "muslo", "pierna")
REPOSO_STD = {h: REPOSO[base_de(h)] for h in HUESOS_HUMANOIDE}
# de frente, lo que en el clip es "adelante" (perfil) se vuelve un movimiento lateral: tronco y piernas más contenidos
FRENTE_ESCALA = {"torso": 0.3, "pelvis": 0.3, "cabeza": 0.5, "muslo": 0.35, "pierna": 0.35, "pie": 0.35}


def angulo_desde_abajo(b: dict) -> float:
    """0 = el hueso cuelga vertical; 90 = horizontal (hacia cualquier lado)."""
    return abs(_envolver(_mundo(b) - 90))


def tipo_reposo(rig: dict, mapa: dict | None = None) -> str:
    """'abajo' | 'A' | 'T' según el ángulo de los brazos en reposo (o lo elegido a mano en rig.reposo.modo)."""
    modo = (rig.get("reposo") or {}).get("modo")
    if modo in ("abajo", "A", "T"):
        return modo
    mapa = mapa or mapa_huesos([b["nombre"] for b in rig["huesos"]])
    por = {b["nombre"]: b for b in rig["huesos"]}
    angs = [angulo_desde_abajo(por[mapa[s]]) for s in ("brazo_i", "brazo_d") if mapa.get(s) in por]
    if not angs:
        return "abajo"
    m = max(angs)
    return "abajo" if m < 25 else ("A" if m < 60 else "T")


def info_reposo(rig: dict) -> dict:
    """Lo que se guarda en rig.json: {"tipo", "modo", "brazos": {hueso: grados desde la vertical}}."""
    mapa = mapa_huesos([b["nombre"] for b in rig["huesos"]])
    por = {b["nombre"]: b for b in rig["huesos"]}
    return {"tipo": tipo_reposo(dict(rig, reposo={}), mapa), "modo": (rig.get("reposo") or {}).get("modo", "auto"),
            "brazos": {s: round(angulo_desde_abajo(por[mapa[s]]), 1) for s in ("brazo_i", "brazo_d", "muslo_i", "muslo_d") if mapa.get(s) in por}}


def vista_de(rig: dict) -> str:
    """Vista guardada o, en rigs viejos, detectada al vuelo (migración sin reescribir el archivo)."""
    if rig.get("vista"):
        return rig["vista"]
    if rig.get("tipo") != "humanoide":
        return "perfil"
    from .construir import detectar_vista
    return detectar_vista(rig["huesos"], rig.get("pose"))


def signos(rig: dict, mapa: dict | None = None) -> dict:
    """Signo por hueso del rig: el frente (espejo) en perfil; DE FRENTE, las extremidades del lado izquierdo de la
    imagen se reflejan para que "adelante/arriba" del clip abra hacia afuera en los dos lados."""
    f = -1.0 if (rig.get("frente") or 1) < 0 else 1.0
    out = {b["nombre"]: f for b in rig["huesos"]}
    mapa = mapa or mapa_huesos([b["nombre"] for b in rig["huesos"]])
    # de frente, o con los brazos abiertos a los dos lados (pose en A o en T), cada lado se refleja
    if vista_de(rig) != "frente" and tipo_reposo(rig, mapa) == "abajo":
        return out
    por = {b["nombre"]: b for b in rig["huesos"]}
    t = por.get(mapa.get("torso")) or por.get(mapa.get("pelvis"))
    if not t:
        return out
    cx = t["inicio"][0]
    inv = {v: k for k, v in mapa.items()}
    for n, b in por.items():
        std = inv.get(n)
        if std and std.endswith(("_i", "_d")):
            raiz = b
            while raiz.get("padre") and inv.get(raiz["padre"], "").endswith(("_i", "_d")):
                raiz = por[raiz["padre"]]
            out[n] = 1.0 if raiz["inicio"][0] >= cx else -1.0
    return out


def _mundo(b) -> float:
    return math.degrees(math.atan2(b["fin"][1] - b["inicio"][1], b["fin"][0] - b["inicio"][0]))


def _ang_clip(reposo: dict, std: str, g: float) -> float:
    return reposo[std] if g > 0 else 180 - reposo[std]


def desvio_reposo(rig: dict, mapa: dict, g: dict | None = None) -> bool:
    """True si el reposo del dibujo no es "brazos abajo" (pose en A o en T): los clips se aplican contra la pose
    canónica sumando el desfase de reposo de cada hueso."""
    return tipo_reposo(rig, mapa) != "abajo"


def correcciones(rig: dict, mapa: dict, g: dict, reposo: dict, solo=None) -> dict:
    """Grados a sumar por hueso para que su ángulo en el MUNDO coincida con el del esqueleto de origen del clip."""
    inv = {v: k for k, v in mapa.items()}
    por = {b["nombre"]: b for b in rig["huesos"]}
    usa = lambda std: std in reposo and (solo is None or base_de(std) in solo)  # noqa: E731
    out = {}
    for n, b in por.items():
        std = inv.get(n)
        if not std or not usa(std):
            continue
        c = _envolver(_ang_clip(reposo, std, g.get(n, 1)) - _mundo(b))
        pn = b.get("padre")
        ps = inv.get(pn) if pn else None
        if ps and usa(ps):
            c -= _envolver(_ang_clip(reposo, ps, g.get(pn, 1)) - _mundo(por[pn]))
        out[n] = _envolver(c)
    return out


def intercambiar_lados(d: dict) -> dict:
    """Espejo izquierda-derecha de una pose o de las pistas: brazo_i ↔ brazo_d (los valores no cambian de signo)."""
    out = {}
    for k, v in d.items():
        b, sfx = (k.split(".", 1) + [""])[:2]
        if b.endswith("_i"):
            b = b[:-2] + "_d"
        elif b.endswith("_d"):
            b = b[:-2] + "_i"
        out[b + ("." + sfx if sfx else "")] = v
    return out


def voltear(clip: dict) -> dict:
    """El mismo clip mirando a la izquierda: niega rotaciones, dx y giro."""
    c = copy.deepcopy(clip)
    for n, k in c.get("pistas", {}).items():
        if not n.endswith((".sl", ".sa", ".z")):
            for kf in k:
                kf[1] = -kf[1]
    for n in ("dx", "giro"):
        for kf in c.get("raiz", {}).get(n, []):
            kf[1] = -kf[1]
    return c


# ------------------------------------------------------------------ validación
def validar(clip: dict, recortar: bool = True) -> tuple[dict, list[str], list[str]]:
    """(clip normalizado, errores, avisos). Con recortar=True las rotaciones fuera de rango se recortan (aviso)."""
    errores, avisos = [], []
    if not isinstance(clip, dict):
        return clip, ["el clip no es un objeto"], avisos
    c = copy.deepcopy(clip)
    c.setdefault("formato", FORMATO)
    c.setdefault("version", VERSION)
    if _legado.formato(c["formato"]) != FORMATO:
        errores.append(f"formato debe ser '{FORMATO}'")
    try:
        c["duracion"] = float(c.get("duracion", 0))
    except (TypeError, ValueError):
        c["duracion"] = 0
    if not 0.05 <= c["duracion"] <= 600:
        errores.append("duracion fuera de rango (0.05-600 s)")
    c["bucle"] = bool(c.get("bucle", False))
    c["fps"] = int(c.get("fps") or 30)
    c.setdefault("easing", "curva")
    if c["easing"] not in EASE_NOMBRES:
        avisos.append(f"easing '{c['easing']}' desconocido: se usa 'curva'")
        c["easing"] = "curva"
    c.setdefault("tipo_rig", "humanoide")
    if c["tipo_rig"] not in TIPOS_RIG:
        errores.append("tipo_rig: " + " | ".join(TIPOS_RIG))
    for campo in ("pistas", "raiz"):
        if not isinstance(c.get(campo, {}), dict):
            errores.append(f"{campo} debe ser un objeto")
            c[campo] = {}
        c.setdefault(campo, {})
    if not c["pistas"] and not c["raiz"]:
        errores.append("el clip no tiene pistas")
    D = c["duracion"]

    def _pista(nombre, keys, lim):
        if not isinstance(keys, list) or not keys:
            errores.append(f"pista '{nombre}' vacía o inválida")
            return []
        out = []
        for kf in keys:
            if isinstance(kf, dict):
                kf = [kf.get("t"), kf.get("v", kf.get("valor"))] + ([kf["ease"]] if kf.get("ease") else [])
            if not isinstance(kf, (list, tuple)) or len(kf) < 2:
                errores.append(f"keyframe inválido en '{nombre}'")
                continue
            try:
                t, v = float(kf[0]), float(kf[1])
            except (TypeError, ValueError):
                errores.append(f"keyframe no numérico en '{nombre}'")
                continue
            if not (math.isfinite(t) and math.isfinite(v)):
                errores.append(f"keyframe no finito en '{nombre}'")
                continue
            if t < -1e-6 or t > D + 1e-6:
                avisos.append(f"'{nombre}': keyframe en t={t:g} fuera de la duración; se ajusta")
                t = min(D, max(0.0, t))
            if lim and not lim[0] <= v <= lim[1]:
                if recortar:
                    avisos.append(f"'{nombre}' {v:.0f}° fuera del límite {lim}; recortado")
                    v = min(lim[1], max(lim[0], v))
                else:
                    errores.append(f"'{nombre}' {v:.0f}° fuera del límite {lim}")
            e = kf[2] if len(kf) > 2 and kf[2] else None
            if e and e not in EASE_NOMBRES:
                avisos.append(f"ease '{e}' desconocido en '{nombre}'")
                e = None
            out.append([round(t, 4), round(v, 3)] + ([e] if e else []))
        out.sort(key=lambda k: k[0])
        ded = []
        for kf in out:  # mismo t: gana el último
            if ded and abs(ded[-1][0] - kf[0]) < 1e-6:
                ded[-1] = kf
            else:
                ded.append(kf)
        return ded

    pistas = {}
    for n, k in c["pistas"].items():
        if n.startswith("@"):
            try:
                float(n[1:])
            except ValueError:
                errores.append(f"pista de cadena inválida '{n}'")
                continue
            pistas[n] = _pista(n, k, (-180, 180))
        elif n.endswith((".sl", ".sa")):
            pistas[n] = _pista(n, k, (0.3, 2.5))
        elif n.endswith(".z"):
            pistas[n] = _pista(n, k, (-3, 3))
        else:
            if c["tipo_rig"] == "humanoide" and n not in PADRES:
                avisos.append(f"hueso '{n}' no es estándar: solo se aplicará a rigs que lo tengan")
            pistas[n] = _pista(n, k, limite(n) if n in PADRES else (-360, 360))
    c["pistas"] = {k: v for k, v in pistas.items() if v}
    c["raiz"] = {n: _pista("raiz." + n, k, LIMITES_RAIZ.get(n)) for n, k in c["raiz"].items() if n in LIMITES_RAIZ}
    c["raiz"] = {k: v for k, v in c["raiz"].items() if v}
    ev = []
    for e in c.get("eventos") or []:
        try:
            ev.append({"t": round(min(D, max(0.0, float(e["t"]))), 4), "nombre": str(e.get("nombre", "evento"))[:40]})
        except (KeyError, TypeError, ValueError):
            avisos.append("evento inválido descartado")
    c["eventos"] = sorted(ev, key=lambda e: e["t"])
    c["etiquetas"] = [str(x)[:30] for x in (c.get("etiquetas") or [])][:12]
    if c.get("ritmo") and not isinstance(c["ritmo"], dict):
        c.pop("ritmo")
    if not c.get("nombre"):
        c["nombre"] = c.get("id") or "Animación"
    return c, errores, avisos


# ------------------------------------------------------------------ reducción y horneado
def reducir(keys: list, tol: float) -> list:
    """Ramer-Douglas-Peucker sobre [[t, v], ...] (conserva extremos). tol en las unidades del valor."""
    if len(keys) <= 2:
        return [list(k) for k in keys]
    arr = np.asarray([[k[0], k[1]] for k in keys], float)
    keep = np.zeros(len(arr), bool)
    keep[0] = keep[-1] = True
    pila = [(0, len(arr) - 1)]
    while pila:
        a, b = pila.pop()
        if b - a < 2:
            continue
        t0, v0 = arr[a]
        t1, v1 = arr[b]
        seg = arr[a + 1:b]
        interp = v0 + (v1 - v0) * (seg[:, 0] - t0) / max(1e-9, t1 - t0)
        err = np.abs(seg[:, 1] - interp)
        i = int(np.argmax(err))
        if err[i] > tol:
            keep[a + 1 + i] = True
            pila += [(a, a + 1 + i), (a + 1 + i, b)]
    return [[round(float(t), 4), round(float(v), 3)] for (t, v), k in zip(arr, keep) if k]


def hornear(muestras: dict, fps: float, tol_rot: float = 0.35, tol_raiz: float = 0.0015, bucle: bool = False,
            quitar_constantes: bool = True, bucle_desde: float = 0.0) -> tuple[dict, dict]:
    """muestras {pista: array por cuadro} → (pistas, raiz) reducidas. Los nombres dx/dy/giro/ex/ey van a raiz.
    Con bucle=True corrige la deriva lineal para que el último cuadro empate con el primero."""
    pistas, raiz = {}, {}
    for n, vals in muestras.items():
        v = np.asarray(vals, float)
        i0 = int(round(bucle_desde * fps))
        if bucle and len(v) - i0 > 2:
            v = v.copy()
            v[i0:] = v[i0:] - (v[-1] - v[i0]) * np.linspace(0, 1, len(v) - i0)
        es_raiz = n in LIMITES_RAIZ
        tol = (tol_raiz if n in ("dx", "dy", "ex", "ey") else tol_rot) if es_raiz else (0.002 if n.endswith((".sl", ".sa")) else tol_rot)
        neutro = 1.0 if n in ("ex", "ey") or n.endswith((".sl", ".sa")) else 0.0
        if quitar_constantes and np.max(np.abs(v - neutro)) < tol:
            continue
        keys = reducir([[i / fps, float(x)] for i, x in enumerate(v)], tol)
        (raiz if es_raiz else pistas)[n] = keys
    return pistas, raiz


def nuevo_clip(id_: str, nombre: str, duracion: float, pistas: dict, raiz: dict | None = None, **extra) -> dict:
    c = {"formato": FORMATO, "version": VERSION, "id": id_, "nombre": nombre, "tipo_rig": "humanoide",
         "duracion": round(float(duracion), 4), "bucle": False, "fps": 30, "easing": "curva",
         "pistas": pistas, "raiz": raiz or {}, "eventos": [], "etiquetas": []}
    c.update(extra)
    return c


# ------------------------------------------------------------------ combinar (encadenar, capas, velocidad)
def combinar(spec: dict, resolver) -> dict:
    """Hornea una combinación en un clip nuevo.

    spec: {"secuencia": [{"id"|"clip", "velocidad": 1, "repeticiones": 1, "duracion": s?}], "mezcla": 0.3,
           "capas": [{"id"|"clip", "mascara": ["brazo_i", ...], "modo": "reemplazar"|"sumar", "peso": 1,
                      "desde": 0, "hasta": null, "velocidad": 1, "fundido": 0.2}],
           "velocidad": 1, "fps": 30, "id", "nombre", "bucle"}
    resolver(id) → clip. Las transiciones se mezclan con fundido cruzado normalizado (sin saltos)."""
    fps = int(spec.get("fps") or 30)
    mezcla = max(0.0, float(spec.get("mezcla", 0.3)))
    vel_g = max(0.05, float(spec.get("velocidad", 1)))
    tramos, t = [], 0.0
    for s in spec.get("secuencia") or []:
        c = s.get("clip") or resolver(s["id"])
        v = max(0.05, float(s.get("velocidad", 1)))
        rep = max(1, int(s.get("repeticiones", 1)))
        dur = float(s.get("duracion") or (c["duracion"] * rep / v))
        tramos.append({"c": c, "v": v, "desde": t, "hasta": t + dur})
        t += dur
    if not tramos:
        raise ValueError("la secuencia está vacía")
    total = t
    capas = []
    for L in spec.get("capas") or []:
        c = L.get("clip") or resolver(L["id"])
        capas.append({"c": c, "mask": set(L.get("mascara") or []), "modo": L.get("modo", "reemplazar"),
                      "peso": float(L.get("peso", 1)), "desde": float(L.get("desde", 0)),
                      "hasta": float(L["hasta"]) if L.get("hasta") is not None else total,
                      "v": max(0.05, float(L.get("velocidad", 1))), "fu": float(L.get("fundido", 0.2))})
    n = max(2, int(round(total / vel_g * fps)) + 1)
    muestras: dict = {}
    nombres = set()
    for tr in tramos + capas:
        nombres |= set(tr["c"].get("pistas", {})) | set(tr["c"].get("raiz", {}))
    for nm in nombres:
        muestras[nm] = np.zeros(n)
    for i in range(n):
        ts = i / fps * vel_g  # tiempo de la combinación
        acc, wsum = {}, 0.0
        for tr in tramos:
            w = _peso_rampa(ts, tr["desde"], tr["hasta"], mezcla, tr is tramos[0], tr is tramos[-1])
            if w <= 0:
                continue
            m = muestrear(tr["c"], (ts - tr["desde"]) * tr["v"])
            for k, v in list(m["rot"].items()) + list(m["esc"].items()) + list(m["raiz"].items()):
                acc[k] = acc.get(k, 0.0) + (v - _neutro(k)) * w
            wsum += w
        base = {k: _neutro(k) + v / max(1.0, wsum) if wsum > 1 else _neutro(k) + v for k, v in acc.items()}
        for L in capas:
            w = L["peso"] * _peso_rampa(ts, L["desde"], L["hasta"], L["fu"] * 2, False, False)
            if w <= 0:
                continue
            m = muestrear(L["c"], (ts - L["desde"]) * L["v"])
            for k, v in list(m["rot"].items()) + list(m["esc"].items()):
                hb = k.split(".")[0]
                if L["mask"] and hb not in L["mask"]:
                    continue
                b0 = base.get(k, _neutro(k))
                base[k] = b0 + (v - _neutro(k)) * w if L["modo"] == "sumar" else b0 + (v - b0) * w
        for k in nombres:
            muestras[k][i] = base.get(k, _neutro(k))
    bucle = bool(spec.get("bucle", False))
    pistas, raiz = hornear(muestras, fps, bucle=bucle)
    c = nuevo_clip(spec.get("id") or "combinada", spec.get("nombre") or "Combinada", (n - 1) / fps, pistas, raiz,
                   bucle=bucle, origen="combinado", fps=fps, easing="curva",
                   tipo_rig=tramos[0]["c"].get("tipo_rig", "humanoide"),
                   etiquetas=sorted({e for tr in tramos for e in tr["c"].get("etiquetas", [])})[:8])
    c["eventos"] = sorted(({"t": round((tr["desde"] + e["t"] / tr["v"]) / vel_g, 4), "nombre": e["nombre"]}
                           for tr in tramos for e in tr["c"].get("eventos", []) if tr["desde"] + e["t"] / tr["v"] <= tr["hasta"]),
                          key=lambda e: e["t"])
    c["combinacion"] = {k: v for k, v in spec.items() if k != "capas" and k != "secuencia"} | {
        "secuencia": [{k: v for k, v in s.items() if k != "clip"} for s in spec.get("secuencia", [])],
        "capas": [{k: v for k, v in s.items() if k != "clip"} for s in spec.get("capas", [])]}
    return c


def _neutro(k: str) -> float:
    return 1.0 if k in ("ex", "ey") or k.endswith((".sl", ".sa")) else 0.0


def _peso_rampa(t, desde, hasta, m, primero, ultimo) -> float:
    """1 dentro de [desde, hasta], con rampas de ancho m centradas en los bordes (salvo al inicio/fin)."""
    if m <= 0:
        return 1.0 if desde <= t < hasta or (ultimo and t >= hasta) else 0.0
    h = m / 2
    a = 1.0 if primero else min(1.0, max(0.0, (t - (desde - h)) / m))
    b = 1.0 if ultimo else min(1.0, max(0.0, ((hasta + h) - t) / m))
    return a * b


# ------------------------------------------------------------------ cinemática directa (maniquí, mocap, pruebas)
def _mul(m, n):
    return m @ n


def _T(x, y):
    return np.array([[1, 0, x], [0, 1, y], [0, 0, 1]], float)


def _R(g):
    c, s = math.cos(math.radians(g)), math.sin(math.radians(g))
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]], float)


def articulaciones(rig: dict, rot: dict, dx=0.0, dy=0.0, giro=0.0, ex=1.0, ey=1.0) -> dict:
    """{hueso: (inicio, fin)} posados (px del rig), igual que nucleo.matrices + articulaciones."""
    ax, ay = rig.get("ancla") or [rig["ancho"] / 2, rig["alto"] / 2]
    G = _T(ax + dx, ay + dy) @ _R(giro) @ np.diag([ex, ey, 1.0]) @ _T(-ax, -ay)
    M, out = {}, {}
    for b in rig["huesos"]:
        ix, iy = b["inicio"]
        L = _T(ix, iy) @ _R(rot.get(b["nombre"], 0.0)) @ _T(-ix, -iy)
        P = M[b["padre"]] if b.get("padre") in M else G
        M[b["nombre"]] = P @ L
        pa = (P @ np.array([ix, iy, 1.0]))[:2]
        pb = (M[b["nombre"]] @ np.array([b["fin"][0], b["fin"][1], 1.0]))[:2]
        out[b["nombre"]] = (pa, pb)
    return out


def dibujar_maniqui(clip: dict, t: float, tam: int = 160, rig: dict | None = None):
    """PIL.Image RGBA con el maniquí canónico (o la cadena canónica) en la pose del clip."""
    from PIL import Image, ImageDraw
    esc = 3
    W = tam * esc
    im = Image.new("RGBA", (W, W), (29, 31, 35, 255))
    d = ImageDraw.Draw(im)
    cad = bool(_pistas_cadena(clip)) or clip.get("tipo_rig") in ("cadena",)
    rig = rig or (cadena_canonica(8) if cad else rig_canonico())
    p = aplicar_a_rig(clip, rig, t)
    J = articulaciones(rig, p["rot"], p["dx"], p["dy"], p["giro"], p["ex"], p["ey"])
    if cad:
        k, ox, oy = W * 0.8 / rig["ancho"], W * 0.1, W * 0.5 - rig["alto"] / 2 * W * 0.8 / rig["ancho"]
        # suelo
    else:
        k = W * 0.78 / 1000
        ox, oy = W / 2 - 200 * k, W * 0.92 - 1000 * k
        d.line([(W * 0.08, W * 0.92), (W * 0.92, W * 0.92)], fill=(58, 61, 68, 255), width=esc * 2)
    P = lambda q: (ox + q[0] * k, oy + q[1] * k)  # noqa: E731
    orden = sorted(J, key=lambda n: (0 if n.endswith("_i") else 2 if n.endswith("_d") else 1))
    for n in orden:
        a, b = J[n]
        lejos = n.endswith("_i") and not cad
        col = (245, 184, 46, 255) if n in ("torso", "cabeza", "pelvis") or cad else ((150, 118, 50, 255) if lejos else (236, 237, 239, 255))
        grosor = {"torso": 26, "cabeza": 0, "pelvis": 20}.get(base_de(n), 14 if not cad else 22) * esc * tam / 480
        if n == "cabeza":
            c = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
            r = math.hypot(b[0] - a[0], b[1] - a[1]) * 0.5 * k
            d.ellipse([P(c)[0] - r, P(c)[1] - r, P(c)[0] + r, P(c)[1] + r], fill=col)
            continue
        d.line([P(a), P(b)], fill=col, width=max(2, int(grosor)))
        for q in (a, b):
            r = grosor / 2
            d.ellipse([P(q)[0] - r, P(q)[1] - r, P(q)[0] + r, P(q)[1] + r], fill=col)
    return im.resize((tam, tam), Image.LANCZOS)


def generar_preview(clip: dict, carpeta: str, tam: int = 160, fps: int = 12, max_s: float = 4.0) -> dict:
    """<id>.gif (bucle) y <id>.png (miniatura) junto al clip."""
    dur = float(clip["duracion"])
    if clip.get("ritmo"):
        dur = clip["duracion"]
    n = max(2, int(min(dur, max_s) * fps))
    cuadros = [dibujar_maniqui(clip, i / fps if clip.get("bucle") else min(dur, i / fps * dur / min(dur, max_s)), tam).convert("RGB")
               for i in range(n)]
    if not clip.get("bucle"):
        cuadros += [cuadros[-1]] * int(fps * 0.6)
    gif = os.path.join(carpeta, clip["id"] + ".gif")
    pal = [c.quantize(colors=32, method=2) for c in cuadros]
    pal[0].save(gif, save_all=True, append_images=pal[1:], duration=int(1000 / fps), loop=0, optimize=True)
    png = os.path.join(carpeta, clip["id"] + ".png")
    dibujar_maniqui(clip, dur * (0.45 if clip.get("bucle") else 0.999), tam).convert("RGB").save(png)
    return {"gif": gif, "png": png}


# ------------------------------------------------------------------ biblioteca (global + por proyecto)
def slug(txt: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", str(txt)).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return s[:48] or "animacion"


def id_valido(i: str) -> bool:
    return bool(re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", i or ""))


def dir_proyecto(pid: str) -> str:
    try:
        from videostudio.pipeline.proyecto import PROYECTOS_DEFECTO as raiz
    except Exception:  # pragma: no cover
        raiz = os.environ.get("DEVEYES_PROYECTOS") or os.path.join(RAIZ_REPO, "proyectos")
    if not re.fullmatch(r"[\w\-. ]{1,120}", pid or "") or ".." in pid:
        raise ValueError("id de proyecto inválido")
    base = os.path.join(raiz, pid)
    if not os.path.isdir(base):
        raise FileNotFoundError(f"No existe el proyecto '{pid}'")
    return os.path.join(base, "animaciones")


def carpeta(proyecto: str | None = None) -> str:
    return dir_proyecto(proyecto) if proyecto else (os.environ.get("DEVEYES_ANIMACIONES") or DIR_ANIMS)


def ruta_clip(cid: str, proyecto: str | None = None) -> str:
    return os.path.join(carpeta(proyecto), cid + EXT)


def compatibles(tipo_rig_del_rig: str) -> set:
    t = tipo_rig_del_rig or "objeto"
    if t == "humanoide":
        return {"humanoide", "cadena", "cualquiera"}
    if t == "cuadrupedo":
        return {"cuadrupedo", "cadena", "cualquiera"}
    return {"cadena", "cualquiera"}


def resumen(c: dict, ambito: str, ruta: str, proyecto: str | None = None) -> dict:
    q = f"?proyecto={proyecto}" if proyecto else ""
    base = f"/api/rig/animaciones/{c['id']}"
    tiene = os.path.isfile(os.path.splitext(os.path.splitext(ruta)[0])[0] + ".gif")
    return {"id": c["id"], "nombre": c.get("nombre", c["id"]), "etiquetas": c.get("etiquetas", []),
            "duracion": c.get("duracion"), "bucle": bool(c.get("bucle")), "tipo_rig": c.get("tipo_rig", "humanoide"),
            "origen": c.get("origen", ""), "descripcion": c.get("descripcion", ""), "ambito": ambito,
            "ritmo": c.get("ritmo"), "eventos": len(c.get("eventos", [])),
            "preview_url": f"{base}/preview.gif{q}" if tiene else None,
            "miniatura_url": f"{base}/preview.png{q}" if tiene else None,
            "url": base + q, "ruta": ruta.replace("\\", "/")}


def listar(proyecto: str | None = None, tipo_rig: str | None = None, etiqueta: str | None = None,
           q: str | None = None) -> list[dict]:
    out, vistos = [], set()
    fuentes = []
    if proyecto:
        try:
            fuentes.append(("proyecto", dir_proyecto(proyecto), proyecto))
        except (ValueError, FileNotFoundError):
            pass
    fuentes.append(("global", carpeta(None), None))
    ok = compatibles(tipo_rig) if tipo_rig else None
    for ambito, d, pid in fuentes:
        if not os.path.isdir(d):
            continue
        for f in sorted(os.listdir(d)):
            if not f.endswith(EXT):
                continue
            ruta = os.path.join(d, f)
            try:
                with open(ruta, encoding="utf-8") as fh:
                    c = json.load(fh)
            except Exception:
                continue
            c["id"] = f[: -len(EXT)]
            if c["id"] in vistos:
                continue
            if ok and c.get("tipo_rig", "humanoide") not in ok:
                continue
            if etiqueta and etiqueta not in c.get("etiquetas", []):
                continue
            if q and q.lower() not in (c.get("nombre", "") + " " + c["id"] + " " + " ".join(c.get("etiquetas", []))).lower():
                continue
            vistos.add(c["id"])
            out.append(resumen(c, ambito, ruta, pid))
    return out


def leer(cid: str, proyecto: str | None = None) -> tuple[dict, str, str]:
    """(clip, ámbito, ruta). Busca primero en el proyecto y luego en la biblioteca global."""
    if not id_valido(cid):
        raise ValueError("id de animación inválido")
    candidatos = []
    if proyecto:
        candidatos.append(("proyecto", ruta_clip(cid, proyecto)))
    candidatos.append(("global", ruta_clip(cid)))
    for amb, r in candidatos:
        if os.path.isfile(r):
            with open(r, encoding="utf-8") as fh:
                c = json.load(fh)
            c["id"] = cid
            return c, amb, r
    raise FileNotFoundError(f"No existe la animación '{cid}'")


def guardar(clip: dict, proyecto: str | None = None, preview: bool = True, sobrescribir: bool = True) -> tuple[dict, list]:
    c, errores, avisos = validar(clip)
    if errores:
        raise ValueError("; ".join(errores))
    c["id"] = c.get("id") if id_valido(c.get("id", "")) else slug(c.get("nombre") or "animacion")
    d = carpeta(proyecto)
    os.makedirs(d, exist_ok=True)
    ruta = os.path.join(d, c["id"] + EXT)
    if not sobrescribir and os.path.exists(ruta):
        raise FileExistsError(f"Ya existe '{c['id']}'")
    c.setdefault("creado", _dt.datetime.now().isoformat(timespec="seconds"))
    c["modificado"] = _dt.datetime.now().isoformat(timespec="seconds")
    if preview:
        try:
            generar_preview(c, d)
            c["preview"] = c["id"] + ".gif"
        except Exception as e:  # la vista previa nunca impide guardar
            avisos.append(f"sin vista previa: {e}")
    with open(ruta, "w", encoding="utf-8") as fh:
        json.dump(c, fh, ensure_ascii=False, separators=(",", ":"))
    return c, avisos


def id_libre(base: str, proyecto: str | None = None) -> str:
    base = slug(base)
    i, cid = 2, base
    while os.path.exists(ruta_clip(cid, proyecto)):
        cid = f"{base}_{i}"
        i += 1
    return cid


def _archivos(cid: str, proyecto: str | None) -> list[str]:
    d = carpeta(proyecto)
    return [os.path.join(d, cid + x) for x in (EXT, ".gif", ".png")]


def borrar(cid: str, proyecto: str | None = None) -> None:
    r = ruta_clip(cid, proyecto)
    if not os.path.isfile(r):
        raise FileNotFoundError(f"No existe la animación '{cid}'")
    for f in _archivos(cid, proyecto):
        if os.path.isfile(f):
            os.remove(f)


def renombrar(cid: str, nuevo_id: str | None = None, nombre: str | None = None, proyecto: str | None = None) -> dict:
    c, _, r = leer(cid, proyecto)
    if nombre:
        c["nombre"] = str(nombre)[:80]
    if nuevo_id and nuevo_id != cid:
        if not id_valido(nuevo_id):
            raise ValueError("id nuevo inválido (a-z, 0-9, _ y -)")
        if os.path.exists(ruta_clip(nuevo_id, proyecto)):
            raise FileExistsError(f"Ya existe '{nuevo_id}'")
        for viejo, nuevo in zip(_archivos(cid, proyecto), _archivos(nuevo_id, proyecto)):
            if os.path.isfile(viejo):
                os.replace(viejo, nuevo)
        c["id"] = nuevo_id
        if c.get("preview"):
            c["preview"] = nuevo_id + ".gif"
    with open(ruta_clip(c["id"], proyecto), "w", encoding="utf-8") as fh:
        json.dump(c, fh, ensure_ascii=False, separators=(",", ":"))
    return c


def duplicar(cid: str, nuevo_id: str | None = None, nombre: str | None = None, proyecto: str | None = None,
             destino_proyecto: str | None = None) -> dict:
    """Copia (p. ej. una predeterminada global a un proyecto para editarla)."""
    c, _, _ = leer(cid, proyecto)
    dest = destino_proyecto if destino_proyecto is not None else proyecto
    c = copy.deepcopy(c)
    c["id"] = nuevo_id if nuevo_id and id_valido(nuevo_id) else id_libre(cid + "_copia", dest)
    c["nombre"] = nombre or (c.get("nombre", cid) + " (copia)")
    c["copia_de"] = cid
    c.pop("creado", None)
    c.pop("predeterminada", None)
    return guardar(c, dest)[0]
