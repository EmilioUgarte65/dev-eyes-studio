# -*- coding: utf-8 -*-
"""Núcleo del sistema de efectos: parámetros, registro, contexto de una toma y utilidades para
escribir expresiones de ffmpeg (easing, golpes al beat, ruido suave).

Conceptos:
  * Un EFECTO es un nombre + parámetros con valores por defecto. Se registra con `@efecto(...)` y su
    función recibe (inst, ctx, comp): la instancia (parámetros ya resueltos y ventana local), el
    contexto de la toma (tamaño, fps, beats locales...) y la compilación, donde deja sus filtros.
  * Las fases de la compilación de una toma son, en orden:
        fuente  -> filtros sobre el video original (reencuadre 9:16)
        tiempo  -> filtros sobre los cuadros ya a fps de salida y antes de la cámara (reversa, stutter)
        camara  -> modifican las expresiones de zoompan (zoom, x, y) y la rotación
        post    -> filtros sobre la toma ya encuadrada (color, glitch, distorsión, partículas, destellos)
  * Los tiempos de un efecto son LOCALES a la toma (0 = primer cuadro de la toma). El compilador
    convierte los rangos globales y de grupo a locales antes de llamar a la función del efecto.
"""
from __future__ import annotations

import difflib
import hashlib
import math
import os
from dataclasses import dataclass, field
from typing import Any, Callable

VERSION = "fx1.2"   # súbelo si cambia la forma de generar filtros o capas (invalida la caché de tomas con efectos)

RAIZ_PROYECTO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ASSETS = os.path.join(RAIZ_PROYECTO, "assets", "efectos")

CATEGORIAS = {
    "camara": "Cámara",
    "tiempo": "Tiempo",
    "estilo": "Estilo y glitch",
    "color": "Color",
    "distorsion": "Distorsión",
    "particulas": "Partículas y overlays",
}
COSTOS = ("bajo", "medio", "alto")


class EfectoError(ValueError):
    """Error de configuración de un efecto (mensaje en español, listo para mostrar)."""


# ====================================================================== parámetros y registro
@dataclass
class Param:
    defecto: Any
    desc: str = ""
    tipo: str = "num"            # num | int | bool | str | enum | color | lista
    opciones: tuple = ()
    minimo: float | None = None
    maximo: float | None = None


@dataclass
class Efecto:
    nombre: str
    categoria: str
    fn: Callable
    params: dict
    desc: str
    costo: str = "bajo"
    disparo: bool = False        # admite t / al_beat / cada (se dispara en instantes)
    ejemplo: dict | None = None
    alias: tuple = ()


REGISTRO: dict[str, Efecto] = {}
ALIAS: dict[str, str] = {}

# Parámetros comunes a todos los efectos (ventana de tiempo local a la toma)
PARAMS_VENTANA = {
    "desde": Param(None, "Segundo (local a la toma; global si el efecto es global) donde empieza", "num"),
    "hasta": Param(None, "Segundo donde termina (por defecto, el final)", "num"),
}
# Parámetros comunes de los efectos que se disparan en instantes
PARAMS_DISPARO = {
    "t": Param(None, "Instante del golpe (por defecto, el inicio de la ventana: el corte)", "num"),
    "al_beat": Param(False, "Repetir en cada beat de la música dentro de la ventana", "bool"),
    "cada": Param(1, "Con al_beat: cada cuántos beats (0.5, 1, 2, 4 = cada compás)", "num", minimo=0.25),
}


def efecto(_nombre: str, _categoria: str, _desc: str, /, costo: str = "bajo", disparo: bool = False,
           ejemplo: dict | None = None, alias: tuple = (), **params: Param):
    """Decorador que registra un efecto."""
    assert _categoria in CATEGORIAS, _categoria
    assert costo in COSTOS, costo

    def deco(fn):
        ps = dict(params)
        REGISTRO[_nombre] = Efecto(_nombre, _categoria, fn, ps, _desc, costo, disparo, ejemplo, alias)
        for a in alias:
            ALIAS[a] = _nombre
        return fn
    return deco


def buscar(nombre: str) -> Efecto:
    n = ALIAS.get(nombre, nombre)
    if n in REGISTRO:
        return REGISTRO[n]
    from videostudio.plugins import buscar_efecto as _plugin   # plugins de usuario 'id@versión' (docs/plugins.md)
    if (ef := _plugin(nombre)) is not None:
        return ef
    sug = difflib.get_close_matches(nombre, list(REGISTRO) + list(ALIAS), n=1, cutoff=0.6)
    raise EfectoError(f"efecto '{nombre}' desconocido" + (f" (¿quisiste decir '{sug[0]}'?)" if sug else ""))


def params_de(ef: Efecto) -> dict:
    ps = dict(PARAMS_VENTANA)
    if ef.disparo:
        ps.update(PARAMS_DISPARO)
    ps.update(ef.params)          # un efecto puede cambiar el default de t/al_beat/cada
    return ps


def resolver_params(ef: Efecto, dado: dict, donde: str) -> dict:
    """Mezcla defaults + dados, valida tipos básicos y rangos. Lanza EfectoError con sugerencias."""
    ps = params_de(ef)
    out = {k: p.defecto for k, p in ps.items()}
    for k, v in dado.items():
        if k.startswith("_") or k in ("efecto", "preset"):
            continue
        if k not in ps:
            sug = difflib.get_close_matches(k, list(ps), n=1, cutoff=0.5)
            raise EfectoError(f"{donde}: el efecto '{ef.nombre}' no tiene el parámetro '{k}'"
                              + (f" (¿quisiste decir '{sug[0]}'?)" if sug else "")
                              + f"; parámetros: {', '.join(sorted(ef.params))}")
        p = ps[k]
        if v is None:
            out[k] = None
            continue
        if p.tipo in ("num", "int"):
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise EfectoError(f"{donde}.{k}: debe ser un número (vale {v!r})")
            if p.minimo is not None and v < p.minimo:
                raise EfectoError(f"{donde}.{k}: debe ser >= {p.minimo} (vale {v})")
            if p.maximo is not None and v > p.maximo:
                raise EfectoError(f"{donde}.{k}: debe ser <= {p.maximo} (vale {v})")
        elif p.tipo == "bool" and not isinstance(v, bool):
            raise EfectoError(f"{donde}.{k}: debe ser true o false (vale {v!r})")
        elif p.tipo == "enum" and v not in p.opciones:
            raise EfectoError(f"{donde}.{k}: valor {v!r} no válido; opciones: {', '.join(map(str, p.opciones))}")
        elif p.tipo == "color" and not (isinstance(v, str) and len(v) == 7 and v.startswith("#")):
            raise EfectoError(f"{donde}.{k}: color {v!r} inválido (usa #RRGGBB)")
        out[k] = v
    return out


# ====================================================================== instancia y contexto
@dataclass
class Inst:
    """Un efecto concreto aplicado a una toma, con parámetros resueltos y ventana LOCAL [a, b)."""
    ef: Efecto
    p: dict
    a: float
    b: float
    origen: str = ""             # 'toma' | 'grupo' | 'global' | 'transicion'
    donde: str = ""
    t_global0: float = 0.0       # segundo global del instante local 0 (para capas continuas)
    ventana_global: tuple | None = None   # (desde, hasta) global del efecto, para simulaciones continuas
    idx: int = 0                 # índice dentro de la toma (semillas distintas)

    @property
    def nombre(self):
        return self.ef.nombre

    def __getitem__(self, k):
        return self.p[k]


@dataclass
class Ctx:
    VW: int
    VH: int
    fps: int
    dur: float                   # duración real de la toma (incluye la cola de transición)
    t0: float = 0.0              # segundo global donde empieza la toma
    beats: list = field(default_factory=list)   # [(t_local, indice_global)]; índice % bpc == 0 -> compás
    bpc: int = 4
    periodo_beat: float = 0.5
    s: float = 1.0               # escala de píxeles (1.0 = referencia 1920 px de lado mayor)
    ref: str = ""
    cache_dir: str = ""
    negro: bool = False
    src: str | None = None
    ss: float = 0.0
    vel: float = 1.0
    recorte: object = 0            # int | (izq, arriba, der, abajo) | "w:h:x:y" (engine/recorte.py)
    congelar: bool = False
    rampa: tuple | None = None
    fuentes: dict = field(default_factory=dict)   # alias -> (ruta_abs, recorte), para pantalla dividida / PiP

    @property
    def N(self) -> int:
        return int(round(self.dur * self.fps))

    def px(self, v: float) -> float:
        return v * self.s

    def semilla(self, *extra) -> int:
        h = hashlib.sha256(repr((self.ref, self.t0, extra)).encode()).hexdigest()
        return int(h[:8], 16)

    def ventana(self, inst: Inst) -> tuple[float, float]:
        return inst.a, inst.b

    def beats_en(self, a: float, b: float, cada: float = 1) -> list[float]:
        """Tiempos locales de beat en [a, b), cada `cada` beats (0.5 = corcheas, 4 = compases)."""
        if not self.beats:
            per = self.periodo_beat * cada
            out, t = [], a
            while t < b - 1e-6:
                out.append(round(t, 4))
                t += per
            return out
        out = []
        if cada >= 1:
            c = int(round(cada))
            for t, k in self.beats:
                if a - 1e-6 <= t < b - 1e-6 and k % c == 0:
                    out.append(round(t, 4))
        else:
            sub = int(round(1 / cada))
            per = self.periodo_beat / sub
            for t, _ in self.beats:
                for j in range(sub):
                    tt = t + j * per
                    if a - 1e-6 <= tt < b - 1e-6:
                        out.append(round(tt, 4))
        return sorted(set(out))

    def disparos(self, inst: Inst) -> list[float]:
        """Instantes locales en los que se dispara un efecto de golpe."""
        a, b = inst.a, inst.b
        if inst.p.get("al_beat"):
            return self.beats_en(a, b, inst.p.get("cada", 1) or 1)
        t = inst.p.get("t")
        if t is None:
            return [a]
        return [t] if a - 1e-6 <= t < b else []


# ====================================================================== utilidades de expresiones
def n(x) -> str:
    """Número compacto para expresiones (6 decimales como máximo)."""
    if isinstance(x, bool):
        return "1" if x else "0"
    if isinstance(x, int):
        return str(x)
    x = round(float(x), 6)
    if x.is_integer():
        return str(int(x))
    return f"{x:.6f}".rstrip("0").rstrip(".")


def ruta_ff(p: str) -> str:
    """Ruta de Windows escapada para un parámetro de filtro dentro de comillas simples."""
    return "'" + os.path.abspath(p).replace("\\", "/").replace(":", "\\:").replace("'", "\\'") + "'"


def clip01(e: str) -> str:
    return f"clip({e},0,1)"


def prog(v: str, a: float, b: float) -> str:
    """Progreso 0..1 de la variable v entre a y b."""
    d = max(b - a, 1e-6)
    return clip01(f"({v}-{n(a)})/{n(d)}")


def frac(e: str) -> str:
    return f"(({e})-floor({e}))"


def hash01(e: str, sem: float = 0.0) -> str:
    """Pseudoaleatorio 0..1 determinista de una expresión entera (sin estado)."""
    return frac(f"sin(({e})*12.9898+{n(sem % 1000)})*43758.5453")


EASINGS = ("lineal", "ease_in", "ease_out", "ease_in_out", "back", "elastico", "rebote", "expo")


def ease(nombre: str, p: str) -> str:
    """Expresión de easing de p (0..1 ya acotado)."""
    q = f"({p})"
    if nombre == "lineal":
        return q
    if nombre == "ease_in":
        return f"pow({q},3)"
    if nombre == "ease_out":
        return f"(1-pow(1-{q},3))"
    if nombre == "ease_in_out":
        return f"if(lt({q},0.5),4*pow({q},3),1-pow(2-2*{q},3)/2)"
    if nombre == "back":
        return f"(1+2.70158*pow({q}-1,3)+1.70158*pow({q}-1,2))"
    if nombre == "elastico":
        return f"if(gte({q},1),1,1-pow(2,-10*{q})*cos({q}*20.944))"
    if nombre == "rebote":   # rebote al final (bounce out) aproximado con 3 arcos
        return (f"if(lt({q},0.5454),7.5625*{q}*{q},if(lt({q},0.909),7.5625*pow({q}-0.7272,2)+0.9375,"
                f"7.5625*pow({q}-0.9545,2)+0.984375))")
    if nombre == "expo":
        return f"if(gte({q},1),1,1-pow(2,-10*{q}))"
    raise EfectoError(f"curva '{nombre}' desconocida; opciones: {', '.join(EASINGS)}")


def golpes(tiempos: list, v: str, caida: float = 8.0, ataque: float = 0.0) -> str:
    """Suma de envolventes que saltan a 1 en cada tiempo y decaen exp(-caida·Δt).

    Con `ataque` > 0 la subida es lineal en ese tiempo (evita saltos secos). Si los tiempos son
    equiespaciados y muchos, usa una forma periódica compacta con mod()."""
    if not tiempos:
        return "0"
    ts = sorted(tiempos)

    def env(d):
        e = f"exp(-({d})*{n(caida)})"
        if ataque > 0:
            e = f"min(1,({d})/{n(ataque)})*{e}"
        return e
    if len(ts) >= 5:
        difs = [b - a for a, b in zip(ts, ts[1:])]
        P = sum(difs) / len(difs)
        if max(abs(d - P) for d in difs) < 0.004:
            fin = ts[-1] + P
            d = f"mod({v}-{n(ts[0])},{n(P)})"
            return f"(gte({v},{n(ts[0])})*lt({v},{n(fin)})*{env(d)})"
    partes = [f"gte({v},{n(t)})*{env(f'{v}-{n(t)}')}" for t in ts]
    return "(" + "+".join(partes) + ")"


def ventanas(tiempos: list, v: str, dur: float) -> str:
    """1 durante [t, t+dur) para algún t; 0 fuera. Útil para enable=."""
    if not tiempos:
        return "0"
    ts = sorted(tiempos)
    if len(ts) >= 5:
        difs = [b - a for a, b in zip(ts, ts[1:])]
        P = sum(difs) / len(difs)
        if max(abs(d - P) for d in difs) < 0.004 and dur < P:
            return f"(gte({v},{n(ts[0])})*lt({v},{n(ts[-1] + dur)})*lt(mod({v}-{n(ts[0])},{n(P)}),{n(dur)}))"
    return "(" + "+".join(f"between({v},{n(t)},{n(t + dur - 1e-4)})" for t in ts) + ")"


def ruido_suave(v: str, sem: int, vel: float = 1.0) -> str:
    """Ruido suave tipo perlin (-1..1 aprox) como suma de 3 senos de frecuencias no conmensurables."""
    r = [(sem >> (i * 5)) % 97 / 97 * 6.283 for i in range(3)]
    f = [1.13 * vel, 2.71 * vel, 5.37 * vel]
    return (f"(0.55*sin({v}*{n(f[0])}+{n(r[0])})+0.3*sin({v}*{n(f[1])}+{n(r[1])})"
            f"+0.15*sin({v}*{n(f[2])}+{n(r[2])}))")


def en_ventana(v: str, a: float, b: float) -> str:
    return f"between({v},{n(a)},{n(b - 1e-4)})"


def par(x: float) -> int:
    return max(2, int(round(x / 2.0)) * 2)


def hex_rgb(h: str) -> tuple:
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


_LOCKS: dict = {}
import threading as _th
_LOCK_GLOBAL = _th.Lock()


def preparar_archivo(ruta: str, generar) -> None:
    """Genera `ruta` una sola vez aunque varias tomas en paralelo la pidan (candado por archivo)."""
    if os.path.exists(ruta):
        return
    with _LOCK_GLOBAL:
        lk = _LOCKS.setdefault(os.path.normcase(os.path.abspath(ruta)), _th.Lock())
    with lk:
        if not os.path.exists(ruta):
            generar()


def sufijo_tmp() -> str:
    return f".tmp{os.getpid()}_{_th.get_ident()}"


def hash_corto(*partes) -> str:
    import json
    s = json.dumps([VERSION, *partes], sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:18]


def ease_pico(p: str) -> str:
    """0 -> 1 -> 0 suave (seno) para p en 0..1."""
    return f"sin(PI*{clip01(p)})"


def rad(grados: float) -> float:
    return grados * math.pi / 180.0
