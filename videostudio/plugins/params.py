# -*- coding: utf-8 -*-
"""Parámetros de un plugin: validación de los valores del plan y animación (keyframes y "al beat").

Formas de un valor en el plan (parámetros `animable`):
    0.5                                               constante
    {"kf": [[0, 0.2], [0.5, 1.0, "suave"], [2, 0.3]]} keyframes: [segundo desde el inicio del efecto, valor, ease]
    {"al_beat": true, "base": 0.2, "pico": 1.0, "caida": 8, "cada": 1}
                                                      golpe en cada beat: base + (pico-base)·e^(-caida·Δt)
ease: lineal (defecto) | suave | entrada | salida. Los tiempos de keyframes son relativos al inicio de la ventana
del efecto (su `desde`) o de la transición.

Todo se resuelve a "valor animado" = dict con la forma normalizada; luego cada motor lo traduce:
expr_ffmpeg() (variable t), expr_glsl() (variable tiempo) o valores por cuadro (motor JS, visor)."""
from __future__ import annotations

import math
import re

from .manifest import PluginError

EASES = ("lineal", "suave", "entrada", "salida")


def _es_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _chequear_num(p: dict, v, donde: str) -> float:
    if not _es_num(v):
        raise PluginError(f"{donde}: debe ser un número (vale {v!r})")
    if p.get("min") is not None and v < p["min"]:
        raise PluginError(f"{donde}: debe ser >= {p['min']} (vale {v})")
    if p.get("max") is not None and v > p["max"]:
        raise PluginError(f"{donde}: debe ser <= {p['max']} (vale {v})")
    return float(v)


def resolver(manifest: dict, dados: dict, donde: str = "plugin", ignorar=()) -> dict:
    """{param: valor} con defaults. Valores animados quedan como dict normalizado ({"kf": ...} o {"beat": ...})."""
    ps = {p["id"]: p for p in manifest.get("parametros", [])}
    out = {k: p.get("defecto") for k, p in ps.items()}
    for k, v in (dados or {}).items():
        if k in ignorar or k.startswith("_"):
            continue
        if k not in ps:
            import difflib
            sug = difflib.get_close_matches(k, list(ps), n=1, cutoff=0.5)
            raise PluginError(f"{donde}: '{manifest.get('id')}' no tiene el parámetro '{k}'"
                              + (f" (¿quisiste decir '{sug[0]}'?)" if sug else "")
                              + (f"; parámetros: {', '.join(ps)}" if ps else "; no tiene parámetros"))
        out[k] = valor(ps[k], v, f"{donde}.{k}")
    return out


def valor(p: dict, v, donde: str):
    tipo = p.get("tipo", "num")
    if isinstance(v, dict):
        if tipo not in ("num", "int") or not p.get("animable", True):
            raise PluginError(f"{donde}: este parámetro no es animable")
        if "kf" in v:
            kf = v["kf"]
            if not isinstance(kf, list) or not kf:
                raise PluginError(f"{donde}.kf: lista de [segundo, valor(, ease)]")
            pts = []
            for i, it in enumerate(kf):
                if isinstance(it, dict):
                    it = [it.get("t"), it.get("v"), it.get("ease", "lineal")]
                if not isinstance(it, list) or len(it) < 2 or not _es_num(it[0]):
                    raise PluginError(f"{donde}.kf[{i}]: usa [segundo, valor] o [segundo, valor, ease]")
                e = it[2] if len(it) > 2 else "lineal"
                if e not in EASES:
                    raise PluginError(f"{donde}.kf[{i}]: ease '{e}' no válido ({', '.join(EASES)})")
                pts.append((float(it[0]), _chequear_num(p, it[1], f"{donde}.kf[{i}]"), e))
            return {"kf": sorted(pts)}
        if v.get("al_beat"):
            base = _chequear_num(p, v.get("base", p.get("min", 0) if p.get("min") is not None else 0), f"{donde}.base")
            pico = _chequear_num(p, v.get("pico", p.get("defecto")), f"{donde}.pico")
            caida = v.get("caida", 8.0)
            cada = v.get("cada", 1)
            if not _es_num(caida) or caida <= 0 or not _es_num(cada) or cada < 0.25:
                raise PluginError(f"{donde}: caida > 0 y cada >= 0.25")
            return {"beat": {"base": base, "pico": pico, "caida": float(caida), "cada": float(cada)}}
        raise PluginError(f"{donde}: un valor animado lleva 'kf' o 'al_beat'")
    if tipo in ("num", "int"):
        x = _chequear_num(p, v, donde)
        return int(round(x)) if tipo == "int" else x
    if tipo == "bool":
        if not isinstance(v, bool):
            raise PluginError(f"{donde}: true o false")
        return v
    if tipo == "color":
        if not (isinstance(v, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", v)):
            raise PluginError(f"{donde}: color #RRGGBB")
        return v
    if tipo == "enum":
        if v not in p.get("opciones", []):
            raise PluginError(f"{donde}: {v!r} no válido; opciones: {', '.join(map(str, p.get('opciones', [])))}")
        return v
    if tipo == "str":
        if not isinstance(v, str) or len(v) > 500:
            raise PluginError(f"{donde}: texto (máx. 500)")
        return v
    if tipo.startswith("vec"):
        n = int(tipo[3])
        if not (isinstance(v, list) and len(v) == n and all(_es_num(x) for x in v)):
            raise PluginError(f"{donde}: lista de {n} números")
        return [float(x) for x in v]
    if tipo in ("texto", "lista", "lista_texto", "imagen", "trozos"):
        return valor_dato(tipo, v, donde)
    return v


def valor_dato(tipo: str, v, donde: str):
    """Parámetros de DATO de defx/2 (texto que muestra el video, listas de una gráfica, imagen, trozos de karaoke).
    Nunca se vuelven código: el runtime los entrega como datos (fillText/textContent)."""
    from .manifest import LIMITE_LISTA, LIMITE_LISTA_TEXTO, LIMITE_TEXTO
    if tipo == "texto":
        if not isinstance(v, str) or len(v) > LIMITE_TEXTO:
            raise PluginError(f"{donde}: texto de hasta {LIMITE_TEXTO} caracteres")
        if any(ord(c) < 32 and c not in "\n\t" for c in v):
            raise PluginError(f"{donde}: el texto tiene caracteres de control")
        return v
    if tipo == "lista":
        if not (isinstance(v, list) and len(v) <= LIMITE_LISTA and all(_es_num(x) for x in v)):
            raise PluginError(f"{donde}: lista de hasta {LIMITE_LISTA} números")
        return [float(x) for x in v]
    if tipo == "lista_texto":
        n, c = LIMITE_LISTA_TEXTO
        if not (isinstance(v, list) and len(v) <= n and all(isinstance(x, str) and len(x) <= c for x in v)):
            raise PluginError(f"{donde}: lista de hasta {n} textos de {c} caracteres")
        return list(v)
    if tipo == "imagen":
        if v is None or v == "":
            return None
        if not isinstance(v, str) or len(v) > 260 or "://" in v or ".." in v.replace("\\", "/").split("/") \
                or v.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", v):
            raise PluginError(f"{donde}: imagen = alias de una fuente del plan (p. ej. 'logo') o ruta relativa al "
                              "proyecto, sin '..' ni rutas absolutas")
        return v
    if tipo == "trozos":
        if v is None:
            return []
        if not (isinstance(v, list) and len(v) <= 5000 and all(isinstance(x, dict) for x in v)):
            raise PluginError(f"{donde}: trozos = lista de {{t0, t1, palabras}} (la llena el compositor)")
        return v
    return v


def es_animado(v) -> bool:
    return isinstance(v, dict) and ("kf" in v or "beat" in v)


def usa_beat(vals: dict) -> dict:
    """{param: cada} de los parámetros al beat."""
    return {k: v["beat"]["cada"] for k, v in vals.items() if isinstance(v, dict) and "beat" in v}


# ---------------------------------------------------------------------------------------------- evaluación
def _ease_py(e: str, p: float) -> float:
    if e == "suave":
        return p * p * (3 - 2 * p)
    if e == "entrada":
        return p * p
    if e == "salida":
        return 1 - (1 - p) * (1 - p)
    return p


def evaluar(v, t: float, beats: list | None = None):
    """Valor en el segundo t (relativo al inicio de la ventana). `beats`: tiempos de golpe (mismo origen)."""
    if not es_animado(v):
        return v
    if "kf" in v:
        kf = v["kf"]
        if t <= kf[0][0]:
            return kf[0][1]
        for (ta, va, e), (tb, vb, _) in zip(kf, kf[1:]):
            if t < tb:
                p = (t - ta) / max(tb - ta, 1e-9)
                return va + (vb - va) * _ease_py(e, p)
        return kf[-1][1]
    b = v["beat"]
    g = sum(math.exp(-(t - x) * b["caida"]) for x in (beats or []) if t >= x)
    return b["base"] + (b["pico"] - b["base"]) * min(1.0, g)


def _n(x: float) -> str:
    x = round(float(x), 6)
    return str(int(x)) if x.is_integer() else f"{x:.6f}".rstrip("0").rstrip(".")


_EASE_FF = {"lineal": "{p}", "suave": "({p})*({p})*(3-2*({p}))", "entrada": "({p})*({p})",
            "salida": "(1-(1-{p})*(1-{p}))"}


def expr_ffmpeg(v, var: str = "t", t0: float = 0.0, beats: list | None = None) -> str:
    """Expresión de ffmpeg del valor en función de `var` (segundos locales a la toma). t0 = inicio de la ventana."""
    if not es_animado(v):
        return _n(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else str(v)
    if "kf" in v:
        kf = [(ta + t0, va, e) for ta, va, e in v["kf"]]
        out = _n(kf[-1][1])
        for (ta, va, e), (tb, vb, _) in reversed(list(zip(kf, kf[1:]))):
            p = f"(({var}-{_n(ta)})/{_n(max(tb - ta, 1e-6))})"
            tramo = f"{_n(va)}+({_n(vb - va)})*{_EASE_FF[e].format(p=p)}"
            out = f"if(lt({var},{_n(tb)}),{tramo},{out})"
        return f"if(lt({var},{_n(kf[0][0])}),{_n(kf[0][1])},{out})"
    b = v["beat"]
    ts = [x + t0 for x in (beats or [])]
    if not ts:
        return _n(b["base"])
    g = "+".join(f"gte({var},{_n(x)})*exp(-({var}-{_n(x)})*{_n(b['caida'])})" for x in ts[:200])
    return f"({_n(b['base'])}+({_n(b['pico'] - b['base'])})*min(1,{g}))"


_EASE_GL = {"lineal": "{p}", "suave": "smoothstep(0.0,1.0,{p})", "entrada": "({p})*({p})",
            "salida": "(1.0-(1.0-{p})*(1.0-{p}))"}


def _f(x: float) -> str:
    s = _n(x)
    return s if "." in s or "e" in s else s + ".0"


def expr_glsl(v, var: str = "tiempo", t0: float = 0.0, beats: list | None = None) -> str:
    """Expresión GLSL (float) del valor animado en función de `var` (segundos)."""
    if "kf" in v:
        kf = [(ta + t0, va, e) for ta, va, e in v["kf"]]
        out = _f(kf[-1][1])
        for (ta, va, e), (tb, vb, _) in reversed(list(zip(kf, kf[1:]))):
            p = f"clamp(({var}-{_f(ta)})/{_f(max(tb - ta, 1e-6))},0.0,1.0)"
            tramo = f"({_f(va)}+({_f(vb - va)})*{_EASE_GL[e].format(p=p)})"
            out = f"({var}<{_f(tb)}?{tramo}:{out})"
        return f"({var}<{_f(kf[0][0])}?{_f(kf[0][1])}:{out})"
    b = v["beat"]
    ts = [x + t0 for x in (beats or [])][:200]
    if not ts:
        return _f(b["base"])
    g = "+".join(f"step({_f(x)},{var})*exp(-max({var}-{_f(x)},0.0)*{_f(b['caida'])})" for x in ts)
    return f"({_f(b['base'])}+({_f(b['pico'] - b['base'])})*min(1.0,{g}))"
