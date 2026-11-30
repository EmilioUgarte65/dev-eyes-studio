# -*- coding: utf-8 -*-
"""Carga, validación (JSON Schema + reglas semánticas) y normalización del plan de edición.

La salida de `cargar_plan()` es un objeto `Plan` ya "expandido": sin series, sin compases,
sin estilos por nombre y con rutas absolutas. El resto del motor solo trabaja con eso.
"""
from __future__ import annotations

import difflib
import json
import math
import os
from videostudio import legado as _legado
from dataclasses import dataclass, field
from typing import Any

from . import recorte as _rec

try:
    import jsonschema
except ImportError:  # pragma: no cover
    jsonschema = None

FORMATO = "deveyes/plan@1"
SCHEMA_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "schema", "plan.schema.json")
FONTS_WIN = r"C:\Windows\Fonts"

COLORES_BASE = {"blanco": "#FFFFFF", "white": "#FFFFFF", "negro": "#000000", "black": "#000000",
                "acento": "#FFD23F", "amarillo": "#FFD23F"}
# Tipografías y estilos de texto PREDEFINIDOS: un plan puede usarlos por nombre sin declararlos (así el LLM
# escribe menos). Lo que el plan declare en "tipografias"/"estilos"/"colores" con el mismo nombre tiene
# prioridad, así que los planes existentes (p. ej. trailer_v2_1, que define barra/acento/cumbre) no cambian.
# Tamaños en px para 1920x1080 (los de la v2.1 hecha a mano).
TIPOGRAFIAS_BASE = {"titulo": "seguibl.ttf"}          # Segoe UI Black
ESTILOS_BASE = {
    "barra":    {"tipografia": "titulo", "tamano": 130, "color": "blanco"},   # palabra suelta en la barra inferior
    "acento":   {"tipografia": "titulo", "tamano": 130, "color": "acento"},   # igual, en el color de la marca
    "frase":    {"tipografia": "titulo", "tamano": 110, "color": "blanco"},   # frase de 3-4 palabras en la barra
    "cumbre":   {"tipografia": "titulo", "tamano": 190, "color": "blanco"},   # mensaje clave al centro
    "clave":    {"tipografia": "titulo", "tamano": 250, "color": "acento"},   # golpe final del mensaje clave
    "titulo":   {"tipografia": "titulo", "tamano": 150, "color": "blanco"},   # nombre del juego/marca en el cierre
    "cierre":   {"tipografia": "titulo", "tamano": 80, "color": "acento"},    # PRÓXIMAMENTE / CTA bajo el título
    "presenta": {"tipografia": "titulo", "tamano": 54, "color": "blanco"},    # "PRESENTA" bajo el logo de apertura
    # texto tipo reels / subtítulo (30-sep-2026): 2-3 palabras grandes con contorno fuerte; `resaltar` en el overlay
    # colorea la palabra activa
    "reels":    {"tipografia": "titulo", "tamano": 120, "color": "blanco", "borde": 12},
    "subtitulo": {"tipografia": "titulo", "tamano": 56, "color": "blanco",
                  "caja": {"color": "#000000", "opacidad": 0.55, "relleno": 16, "radio": 12}},
}
# Tamaños por formato (px para un cuadro de 1080 de ancho): en vertical, palabras grandes que usan el alto; el ajuste
# automático (engine/formatos.py) parte en líneas o reduce si algo no cabe en el área segura.
_TAM_VERTICAL = {"barra": 150, "acento": 150, "frase": 120, "cumbre": 170, "clave": 210, "titulo": 140,
                 "cierre": 80, "presenta": 54, "reels": 140, "subtitulo": 60}
_TAM_CUADRADO = {"barra": 120, "acento": 120, "frase": 100, "cumbre": 150, "clave": 190, "titulo": 120,
                 "cierre": 70, "presenta": 48, "reels": 110, "subtitulo": 52}


def estilos_base(W: int = 1920, H: int = 1080) -> dict:
    """ESTILOS_BASE con los tamaños relativos al formato: 1920x1080 = los de siempre; otro horizontal escala por el
    lado corto (alto/1080); vertical y cuadrado usan tamaños propios por ancho (ancho/1080)."""
    from .formatos import es_horizontal
    if es_horizontal(W, H):
        f = H / 1080.0
        tams = {k: e["tamano"] for k, e in ESTILOS_BASE.items()}
    else:
        f = W / 1080.0
        tams = _TAM_VERTICAL if H / max(W, 1) >= 1.5 else _TAM_CUADRADO
    out = {}
    for k, e in ESTILOS_BASE.items():
        e = dict(e)
        e["tamano"] = max(8, int(round(tams.get(k, e["tamano"]) * f)))
        if "borde" in e:
            e["borde"] = max(2, int(round(e["borde"] * e["tamano"] / ESTILOS_BASE[k]["tamano"])))
        out[k] = e
    return out
ANIMS = ("fade", "punch", "slam", "slide", "ninguna")


# ====================================================================== cuadros y keyframes (API pública)
def cuadro(t: float, fps: float) -> int:
    """Índice de cuadro de un tiempo de salida: redondeo hacia arriba en la mitad, con tolerancia de 1e-6
    para el ruido de coma flotante. Todo el motor usa esto para pasar de segundos a cuadros."""
    return int(math.floor(t * fps + 0.5 + 1e-6))


EASES = {
    "lineal": lambda p: p,
    "entrada": lambda p: p * p,
    "salida": lambda p: 1 - (1 - p) * (1 - p),
    "suave": lambda p: p * p * (3 - 2 * p),
    "mantener": lambda p: 0.0,
}
EASE_DEFECTO = "suave"


def interpolar(keyframes: list, prop: str, t: float, defecto: float) -> float:
    """Valor de `prop` en el instante `t` según `keyframes` (lista de dicts con 't' y, opcionalmente, `prop` y
    'ease'). Solo cuentan los keyframes que definen `prop`, ordenados por t. Antes del primero vale el primero,
    después del último vale el último; entre k y k+1: v_k + (v_{k+1} - v_k) * EASES[ease_k](p). Sin ningún
    keyframe con `prop`, devuelve `defecto`."""
    ks = sorted((k for k in (keyframes or []) if k.get(prop) is not None), key=lambda k: k["t"])
    if not ks:
        return defecto
    if t <= ks[0]["t"]:
        return float(ks[0][prop])
    for a, b in zip(ks, ks[1:]):
        if t < b["t"]:
            span = b["t"] - a["t"]
            p = (t - a["t"]) / span if span > 0 else 1.0
            e = EASES.get(a.get("ease") or EASE_DEFECTO, EASES[EASE_DEFECTO])
            return float(a[prop]) + (float(b[prop]) - float(a[prop])) * e(min(1.0, max(0.0, p)))
    return float(ks[-1][prop])


class PlanError(Exception):
    """Error de plan con una lista de mensajes en español."""

    def __init__(self, errores: list[str]):
        self.errores = errores
        super().__init__("El plan tiene errores:\n" + "\n".join(f"  - {e}" for e in errores))


# ====================================================================== estructuras normalizadas
@dataclass
class Toma:
    d: float                      # duración nominal en la salida
    negro: bool = False
    src: str | None = None        # ruta absoluta del video
    recorte: Any = 0              # int | (izq, arriba, der, abajo) | "w:h:x:y" (ver engine/recorte.py)
    ss: float = 0.0
    vel: float = 1.0
    ramp: tuple | None = None     # (v1, v2, t_cambio)
    z: tuple = (1.0, 1.0)
    px: tuple = (0, 0)
    py: tuple = (0, 0)
    sh: float = 0
    freeze: bool = False
    blur: float = 0               # radio de boxblur (0 = no)
    dark: float = 0               # fundido a negro final (s)
    ref: str = ""                 # ruta en el plan, para mensajes
    kf: list | None = None        # keyframes de cámara [{t, zoom?, pan_x?, pan_y?, ease}] (None = curva normal)
    rellenar: bool = False        # la fuente se acaba antes que la toma: se repite el último cuadro (tpad)
    color: dict | None = None     # corrección de color (engine/color_correccion.py) o None
    cuadro: dict | None = None    # compositor por cuadro (videostudio/cuadro, docs/cuadro.md) o None = toma clásica


@dataclass
class Grupo:
    id: str
    tomas: list
    transicion: tuple | None      # (tipo, dur) de ENTRADA
    inicio: float = 0.0
    dur: float = 0.0


@dataclass
class Overlay:
    tipo: str                     # texto | imagen | resplandor | escena
    spec: dict                    # parámetros para generar el PNG
    t_in: float
    t_out: float
    anim: str
    y: float
    x: float | None = None        # centro x explícito
    alinear: str = "centro"
    margen: float = 40
    linea: str | None = None
    separacion: float = 0
    ref: str = ""
    pista: int = 1                # capa (V2 = 1, V3 = 2...): se dibuja por pista, estable dentro de cada una


@dataclass
class Tramo:
    src: str
    a: float
    b: float
    en: float
    fade_in: float
    fade_out: float
    vol: float


@dataclass
class Plan:
    ruta: str
    base_dir: str
    titulo: str
    W: int
    H: int
    fps: int
    VW: int
    VH: int
    pad_y: int
    total: float
    look: dict
    fundido_entrada: float
    fundido_salida: float
    grupos: list
    overlays: list
    flashes: list                 # [(t, intensidad, dur)]
    sfx: list                     # [(tipo, t, volumen)]
    tramos: list
    mezcla: dict
    cod: dict
    raw: dict = field(repr=False, default_factory=dict)


# ====================================================================== utilidades
def _ruta_legible(path) -> str:
    s = "plan"
    for p in path:
        s += f"[{p}]" if isinstance(p, int) else f".{p}"
    return s


def _vocabulario(schema: dict) -> set:
    voc = set()

    def rec(o):
        if isinstance(o, dict):
            props = o.get("properties")
            if isinstance(props, dict):
                voc.update(props.keys())
            for v in o.values():
                rec(v)
        elif isinstance(o, list):
            for v in o:
                rec(v)
    rec(schema)
    return voc


_TIPOS = {"object": "un objeto {...}", "array": "una lista [...]", "string": "un texto", "number": "un número",
          "integer": "un número entero", "boolean": "true o false", "null": "null"}


def _mensaje(err, voc) -> str:
    v = err.validator
    donde = _ruta_legible(err.absolute_path)
    inst = err.instance
    if v == "required":
        faltan = [r for r in err.validator_value if isinstance(inst, dict) and r not in inst]
        return f"{donde}: falta el campo obligatorio {', '.join(repr(f) for f in faltan)}"
    if v in ("additionalProperties", "unevaluatedProperties"):
        import re
        extras = re.findall(r"'([^']+)'", err.message)
        extras = [e for e in extras if isinstance(inst, dict) and e in inst] or extras
        partes = []
        for e in extras:
            sug = difflib.get_close_matches(e, voc, n=1, cutoff=0.6)
            partes.append(f"'{e}'" + (f" (¿quisiste decir '{sug[0]}'?)" if sug else ""))
        return f"{donde}: campo no reconocido {', '.join(partes)}"
    if v == "type":
        tipos = err.validator_value if isinstance(err.validator_value, list) else [err.validator_value]
        return f"{donde}: debe ser {' o '.join(_TIPOS.get(t, t) for t in tipos)} (vale {json.dumps(inst, ensure_ascii=False)[:60]})"
    if v == "enum":
        return f"{donde}: valor {json.dumps(inst, ensure_ascii=False)} no válido; opciones: {', '.join(map(str, err.validator_value))}"
    if v == "const":
        return f"{donde}: debe ser exactamente {json.dumps(err.validator_value)}"
    if v == "minimum":
        return f"{donde}: debe ser >= {err.validator_value} (vale {inst})"
    if v == "exclusiveMinimum":
        return f"{donde}: debe ser > {err.validator_value} (vale {inst})"
    if v == "maximum":
        return f"{donde}: debe ser <= {err.validator_value} (vale {inst})"
    if v in ("minItems", "maxItems"):
        return f"{donde}: la lista debe tener {'al menos' if v == 'minItems' else 'como máximo'} {err.validator_value} elementos"
    if v == "minLength":
        return f"{donde}: no puede estar vacío"
    if v == "minProperties":
        return f"{donde}: debe tener al menos {err.validator_value} elemento(s)"
    if v == "pattern":
        return f"{donde}: formato inválido {json.dumps(inst, ensure_ascii=False)} (se espera {err.validator_value}, p. ej. #FFD23F)"
    if v == "oneOf":
        return f"{donde}: no tiene una forma válida ({json.dumps(inst, ensure_ascii=False)[:60]}); revisa docs/plan-formato.md"
    return f"{donde}: {err.message}"


def validar_schema(data: dict) -> list[str]:
    if jsonschema is None:
        return ["falta la librería 'jsonschema' (pip install -r requirements.txt)"]
    with open(SCHEMA_PATH, encoding="utf-8") as fh:
        schema = json.load(fh)
    _legado.formatos_en(data)          # planes guardados con los nombres de formato de antes
    val = jsonschema.Draft202012Validator(schema)
    voc = _vocabulario(schema)
    errs = sorted(val.iter_errors(data), key=lambda e: [str(p) for p in e.absolute_path])
    out = []
    for e in errs:
        m = _mensaje(e, voc)
        if m not in out:
            out.append(m)
    return out


def validar_efectos(data: dict) -> list[str]:
    """Parámetros de efectos, presets y transiciones del catálogo (videostudio/efectos). El schema solo valida
    la forma; esto da los errores de parámetros (con sugerencias) antes del render."""
    if not (data.get("efectos") or any(g.get("efectos") or any(t.get("efectos") for t in g.get("tomas", []))
                                       for g in data.get("timeline", []) if isinstance(g, dict))):
        return []
    try:
        from videostudio.efectos import validar_plan
    except Exception as e:  # pragma: no cover
        return [f"no se pudieron validar los efectos: {e}"]
    return validar_plan(data)


_CLAVES_EXT = ("cuadro", "cues", "edicion", "graficos", "luz", "audio_pro", "critico")


def validar_extensiones(data: dict, base_dir: str) -> list[str]:
    """Claves de la ronda 2 (cuadro, cues, edicion, graficos, luz, audio_pro, critico y toma.cuadro): cada módulo
    valida lo suyo (videostudio/cuadro/registro.py); un módulo que aún no existe se salta sin error."""
    if not (any(k in data for k in _CLAVES_EXT) or any(
            isinstance(t, dict) and "cuadro" in t for g in data.get("timeline") or [] if isinstance(g, dict)
            for t in g.get("tomas") or [])):
        return []
    try:
        from videostudio.cuadro.registro import validar
    except ImportError:
        return []
    return validar(data, base_dir)


def _hex_rgb(h: str) -> tuple:
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


# ====================================================================== normalización
XFADE_NATIVAS = set("""fade wipeleft wiperight wipeup wipedown slideleft slideright slideup slidedown circlecrop rectcrop
distance fadeblack fadewhite radial smoothleft smoothright smoothup smoothdown circleopen circleclose vertopen
vertclose horzopen horzclose dissolve pixelize diagtl diagtr diagbl diagbr hlslice hrslice vuslice vdslice hblur
fadegrays wipetl wipetr wipebl wipebr squeezeh squeezev zoomin fadefast fadeslow hlwind hrwind vuwind vdwind coverleft
coverright coverup coverdown revealleft revealright revealup revealdown""".split())


def transicion_conocida(nombre) -> bool:
    """xfade de ffmpeg, transición del catálogo de efectos o plugin ('id@ver', 'usr.x', 'gl.x')."""
    n = str(nombre or "")
    if n in XFADE_NATIVAS or n.startswith(("custom:", "defx:")) or "." in n or "@" in n:
        return True
    try:
        from videostudio.efectos.transiciones import TRANSICIONES
        return n in TRANSICIONES
    except Exception:  # noqa: BLE001
        return True


class _Norm:
    def __init__(self, data: dict, ruta: str):
        self.d = data
        self.ruta = ruta
        self.base = os.path.dirname(os.path.abspath(ruta))
        self.err: list[str] = []
        self.avisos: list[str] = []

    # ------------------------------------------------------------ rutas y alias
    def abs(self, p: str) -> str:
        p = os.path.expandvars(os.path.expanduser(p))
        if not os.path.isabs(p):
            p = os.path.join(self.base, p)
        return os.path.normpath(_legado.ruta_asset(p))   # rutas guardadas con el nombre de antes (legado.py)

    def fuente(self, alias: str, donde: str, debe_existir=True):
        """Devuelve (ruta_abs, recorte) de un alias o ruta."""
        fu = self.d.get("fuentes", {})
        if alias in fu:
            v = fu[alias]
            ruta, rec = (v, 0) if isinstance(v, str) else (v["ruta"], v.get("recorte", 0))
            try:
                rec = _rec.normalizar(rec)
            except ValueError as e:
                self.err.append(f"plan.fuentes.{alias}.{e}")
                rec = 0
            ruta = self._efectiva(self.abs(ruta))
        else:
            ruta, rec = self.abs(alias), 0
            if not os.path.exists(ruta):
                sug = difflib.get_close_matches(alias, list(fu), n=1)
                self.err.append(f"{donde}: '{alias}' no es un alias de 'fuentes' ni un archivo"
                                + (f" (¿quisiste decir '{sug[0]}'?)" if sug else ""))
                return None, 0
        if debe_existir and not os.path.exists(ruta):
            self.err.append(f"{donde}: el archivo de '{alias}' no existe: {ruta}")
        return ruta, rec

    _NO_VIDEO = (".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".png", ".jpg", ".jpeg", ".webp", ".bmp",
                 ".gif", ".svg", ".json", ".txt", ".srt", ".ttf", ".otf")

    def _efectiva(self, ruta: str) -> str:
        """Proxy de ingesta YA hecho (HDR/VFR/rotado → SDR/CFR, videostudio/cuadro/ingesta.py) o la misma ruta. Solo
        busca archivos (sin ffmpeg); un video normal nunca tiene proxy, así que su ruta y sus claves no cambian."""
        if not ruta or os.path.splitext(ruta)[1].lower() in self._NO_VIDEO or not os.path.isfile(ruta):
            return ruta
        try:
            from videostudio.cuadro.ingesta import ruta_efectiva
        except ImportError:
            return ruta
        try:
            return ruta_efectiva(ruta, fps=(self.d.get("proyecto") or {}).get("fps") or 30)
        except Exception:  # noqa: BLE001  (buscar un proxy nunca tumba la carga del plan)
            return ruta

    def _cuadro_toma(self, t: dict, donde: str) -> dict | None:
        """`toma.cuadro` mezclado con `cuadro.defectos` (None si la toma no lo trae: camino clásico)."""
        if not isinstance(t.get("cuadro"), dict):
            return None
        try:
            from videostudio.cuadro.plan import combinar
        except ImportError:
            self.avisos.append(f"{donde}.cuadro: el compositor por cuadro no está instalado; se ignora")
            return None
        return combinar(t["cuadro"], self.d.get("cuadro"))

    def color(self, c: str, donde: str) -> tuple:
        cols = {**COLORES_BASE, **{k.lower(): v for k, v in self.d.get("colores", {}).items()}}
        v = cols.get(str(c).lower(), c)
        if isinstance(v, str) and len(v) == 7 and v.startswith("#"):
            try:
                return _hex_rgb(v)
            except ValueError:
                pass
        self.err.append(f"{donde}: color '{c}' desconocido (usa un nombre de 'colores' o #RRGGBB)")
        return (255, 255, 255)

    def tipografia(self, t: str, donde: str) -> str:
        tip = {**TIPOGRAFIAS_BASE, **self.d.get("tipografias", {})}
        p = tip.get(t, t)
        cands = [self.abs(p), os.path.join(FONTS_WIN, p), os.path.join(FONTS_WIN, os.path.basename(p))]
        for c in cands:
            if os.path.isfile(c):
                return c
        self.err.append(f"{donde}: no encuentro la tipografía '{t}' ({p})")
        return p

    # ------------------------------------------------------------ música / beats
    def seg_beat(self):
        bpm = self.d.get("musica", {}).get("bpm")
        return 60.0 / bpm if bpm else None

    def seg_compas(self):
        m = self.d.get("musica", {})
        sb = self.seg_beat()
        return sb * m.get("beats_por_compas", 4) if sb else None

    # ------------------------------------------------------------ tomas
    def toma(self, t: dict, donde: str) -> Toma | None:
        if "dur" in t and "beats" in t:
            self.err.append(f"{donde}: usa 'dur' o 'beats', no ambos")
        if "dur" in t:
            d = float(t["dur"])
        elif "beats" in t:
            sb = self.seg_beat()
            if sb is None:
                self.err.append(f"{donde}: 'beats' requiere musica.bpm")
                return None
            d = t["beats"] * sb
        else:
            self.err.append(f"{donde}: falta la duración ('dur' en segundos o 'beats')")
            return None
        if t.get("negro"):
            return Toma(d=d, negro=True, ref=donde, cuadro=self._cuadro_toma(t, donde))
        if "fuente" not in t or "inicio" not in t:
            self.err.append(f"{donde}: una toma necesita 'fuente' e 'inicio' (o \"negro\": true)")
            return Toma(d=d, negro=True, ref=donde)  # conserva la duración para no provocar errores en cascada
        src, rec = self.fuente(t["fuente"], donde + ".fuente")
        if "rampa" in t and "velocidad" in t:
            self.err.append(f"{donde}: usa 'velocidad' o 'rampa', no ambos")
        ramp = None
        if "rampa" in t:
            r = t["rampa"]
            ramp = (r["v1"], r["v2"], r["cambio"])
        # movimiento de cámara: preset + override explícito
        k = t.get("intensidad", 1.0)
        z, px, py = (1.0, 1.0), (0, 0), (0, 0)
        mov = t.get("movimiento", "fijo")
        if mov == "push":
            z = (1.02, round(1.02 + 0.13 * k, 4))
        elif mov == "pull":
            z = (round(1.02 + 0.13 * k, 4), 1.02)
        elif mov in ("pan_izq", "pan_der", "pan_arriba", "pan_abajo"):
            zz = round(1.0 + 0.12 * k, 4)
            z = (zz, zz)
            a = 0.7
            if mov == "pan_der":
                px = (-a, a)
            elif mov == "pan_izq":
                px = (a, -a)
            elif mov == "pan_abajo":
                py = (-a, a)
            else:
                py = (a, -a)
        if "zoom" in t:
            z = tuple(t["zoom"])
        if "pan_x" in t:
            px = tuple(t["pan_x"])
        if "pan_y" in t:
            py = tuple(t["pan_y"])
        blur = t.get("desenfoque", False)
        blur = 18 if blur is True else (float(blur) if blur else 0)
        if t.get("oscurecer", 0) >= d:
            self.err.append(f"{donde}: 'oscurecer' ({t['oscurecer']}) debe ser menor que la duración ({d})")
        corta = self._inicio_dentro(src, float(t["inicio"]), d, ramp, float(t.get("velocidad", 1.0)),
                                    bool(t.get("congelar")), t["fuente"], donde)
        kf = None
        if t.get("keyframes"):
            kf = []
            for j, k in enumerate(sorted(t["keyframes"], key=lambda k: k["t"])):
                e = {"t": float(k["t"]), "ease": k.get("ease", EASE_DEFECTO)}
                for p in ("zoom", "pan_x", "pan_y"):
                    if k.get(p) is not None:
                        e[p] = max(1.0, float(k[p])) if p == "zoom" else float(k[p])
                kf.append(e)
            if kf and kf[-1]["t"] > d + 1e-6:
                self.avisos.append(f"{donde}.keyframes: hay keyframes después del final de la toma ({d:g} s)")
        return Toma(d=d, src=src, recorte=rec, ss=float(t["inicio"]), vel=float(t.get("velocidad", 1.0)),
                    ramp=ramp, z=z, px=px, py=py, sh=t.get("shake", 0), freeze=bool(t.get("congelar")),
                    blur=blur, dark=t.get("oscurecer", 0), ref=donde, kf=kf, rellenar=corta,
                    color=self._color_toma(t.get("color"), donde), cuadro=self._cuadro_toma(t, donde))

    def _color_toma(self, c, donde: str) -> dict | None:
        if not isinstance(c, dict) or not c:
            return None
        try:
            from .color_correccion import filtro
            if not filtro(c):
                return None
        except (ValueError, TypeError) as e:
            self.err.append(f"{donde}.color: {e}")
            return None
        return dict(c)

    def _inicio_dentro(self, src, ss: float, d: float, ramp, vel: float, congelar: bool, alias, donde: str) -> bool:
        """El «inicio» de una toma debe caer dentro de su fuente (antes fallaba tarde, en la unión, con un error de
        ffmpeg). Si la toma se acaba la fuente antes de terminar, avisa y devuelve True (se repite el último cuadro)."""
        if not src or os.path.splitext(str(src))[1].lower() in (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"):
            return False
        if ss < 0:
            self.err.append(f"{donde}.inicio: {ss:g} s es negativo (el primer segundo de la fuente es 0)")
            return False
        from .ffmpeg import duracion
        dur = duracion(src) if os.path.isfile(src) else None
        if not dur:
            return False
        if ss >= dur - 1.0 / 30:
            self.err.append(f"{donde}.inicio: {ss:g} s pasa del final de la fuente '{alias}' (dura {dur:.2f} s); "
                            f"usa un inicio menor que {max(0.0, dur - d * (1 if ramp else vel)):.2f} s")
            return False
        usa = 0.0 if congelar else (ramp[0] * ramp[2] + ramp[1] * max(0.0, d - ramp[2]) if ramp else d * vel)
        if ss + usa > dur + 0.05:
            self.avisos.append(f"{donde}: la toma usa la fuente '{alias}' hasta el segundo {ss + usa:.2f}, pero dura "
                               f"{dur:.2f} s; el final de la toma repite el último cuadro")
            return True
        return False

    def grupos(self) -> list:
        out = []
        for gi, g in enumerate(self.d["timeline"]):
            dg = f"plan.timeline[{gi}]"
            tomas = []
            for ti, t in enumerate(g["tomas"]):
                dt = f"{dg}.tomas[{ti}]"
                if "serie" in t:
                    comun = {k: v for k, v in t.items() if k != "serie"}
                    for si, it in enumerate(t["serie"]):
                        a, ini = (it[0], it[1]) if isinstance(it, list) else (it["fuente"], it["inicio"])
                        tt = self.toma({**comun, "fuente": a, "inicio": ini}, f"{dt}.serie[{si}]")
                        if tt:
                            tomas.append(tt)
                else:
                    tt = self.toma(t, dt)
                    if tt:
                        tomas.append(tt)
            tr = g.get("transicion")
            if isinstance(tr, str):
                tr = (tr, 0.4)
            elif isinstance(tr, dict):
                tr = (tr["tipo"], float(tr.get("dur", 0.4)))
            if tr and tr[1] <= 0:
                tr = None
            if tr and not transicion_conocida(tr[0]):
                self.avisos.append(f"{dg}.transicion: '{tr[0]}' no existe; se usa 'fade'")
                tr = ("fade", tr[1])
            if gi == 0 and tr:
                self.avisos.append(f"{dg}.transicion: el primer grupo no tiene grupo anterior; se ignora")
                tr = None
            out.append(Grupo(id=g.get("id", f"g{gi}"), tomas=tomas, transicion=tr,
                             dur=sum(t.d for t in tomas)))
        t = 0.0
        for gi, g in enumerate(out):
            g.inicio = t
            t += g.dur
            if g.transicion and g.dur > 0 and out[gi - 1].dur > 0:
                prev = out[gi - 1]
                if g.transicion[1] >= min(g.dur, prev.dur):
                    self.err.append(f"plan.timeline[{gi}].transicion: dura {g.transicion[1]} s, más que el grupo "
                                    f"({g.dur:.2f} s) o el anterior ({prev.dur:.2f} s)")
        return out

    # ------------------------------------------------------------ overlays
    def plataforma(self):
        return (self.d.get("proyecto") or {}).get("plataforma")

    def posiciones(self, W, H, VH, pad_y) -> dict:
        """Posiciones con nombre por formato (engine/formatos.py): en horizontal, las de siempre; en vertical y
        cuadrado, repartidas dentro del área segura de la plataforma (fuera de su interfaz)."""
        from .formatos import posiciones as _pos_formato
        pos = _pos_formato(W, H, VH, pad_y, self.plataforma())
        pos.update(self.d["proyecto"].get("posiciones", {}))
        return pos

    def _y(self, o, pos, donde):
        p = o.get("pos", "centro")
        if isinstance(p, str):
            if p not in pos:
                sug = difflib.get_close_matches(p, list(pos), n=1)
                self.err.append(f"{donde}.pos: posición '{p}' desconocida; opciones: {', '.join(pos)}"
                                + (f" (¿quisiste decir '{sug[0]}'?)" if sug else ""))
                return 0
            y = pos[p]
        else:
            y = p
        return y + o.get("dy", 0)

    def overlay(self, o, i, pos, total, W) -> Overlay | None:
        donde = f"plan.overlays[{i}]"
        tipos = [k for k in ("texto", "imagen", "resplandor", "escena") if k in o]
        if len(tipos) != 1:
            self.err.append(f"{donde}: debe tener exactamente uno de 'texto', 'imagen', 'resplandor' o 'escena' (tiene {tipos or 'ninguno'})")
            return None
        tipo = tipos[0]
        t_in = float(o["t_in"])
        t_out = o.get("t_out", "fin")
        t_out = total if t_out == "fin" else t_out
        if not isinstance(t_out, (int, float)):
            self.err.append(f"{donde}.t_out: debe ser un número o \"fin\"")
            return None
        if t_out <= t_in:
            self.err.append(f"{donde}: t_out ({t_out}) debe ser mayor que t_in ({t_in})")
        if t_out > total + 1e-6:
            self.avisos.append(f"{donde}: t_out ({t_out}) pasa del final ({total}); se recorta")
            t_out = total
        if tipo == "escena":   # escena animada (videostudio/animacion): capa de cuadro completo, sin transformaciones
            return self._overlay_escena(o, t_in, float(t_out), donde, W)
        if tipo == "texto":
            est_n = o.get("estilo")
            est = {}
            if est_n is not None:
                pr_ = self.d.get("proyecto") or {}
                estilos = {**estilos_base(pr_.get("ancho", 1920), pr_.get("alto", 1080)), **self.d.get("estilos", {})}
                est = estilos.get(est_n)
                if est is None:
                    sug = difflib.get_close_matches(est_n, list(estilos), n=1)
                    self.err.append(f"{donde}.estilo: el estilo '{est_n}' no existe"
                                    + (f" (¿quisiste decir '{sug[0]}'?)" if sug else ""))
                    est = {}
            e = {**est, **{k: o[k] for k in ("tamano", "color", "tipografia") if k in o}}
            size = int(e.get("tamano", 120))
            spec = self._spec_texto(e, o["texto"], size, donde, o.get("resaltar"))
            if not self.err:
                spec = self._ajustar_texto(spec, e, o, est_n, donde, W)
        elif tipo == "imagen":
            ruta, _ = self.fuente(o["imagen"], donde + ".imagen")
            spec = dict(imagen=ruta, ancho=o.get("ancho"))
        else:
            r = o["resplandor"]
            spec = dict(resplandor=True, ancho=r.get("ancho", 1700), alto=r.get("alto", 760),
                        margen_x=r.get("margen_x", 200), margen_y=r.get("margen_y", 150),
                        desenfoque=r.get("desenfoque", 120), opacidad=r.get("opacidad", 0.85))
        x = o.get("x")
        if x is not None:
            x = x + o.get("dx", 0)
        elif o.get("dx"):
            x = W / 2 + o["dx"]
        ov = Overlay(tipo=tipo, spec=spec, t_in=t_in, t_out=float(t_out), anim=o.get("anim", "fade"),
                     y=self._y(o, pos, donde), x=x, alinear=o.get("alinear", "centro"),
                     margen=o.get("margen", 40), linea=o.get("linea"), separacion=o.get("separacion", 0),
                     ref=donde)
        if "pista" in o:
            ov.pista = int(o["pista"])
        esc, op, rot = float(o.get("escala", 1.0)), float(o.get("opacidad", 1.0)), float(o.get("rotacion", 0.0))
        if not self.err:
            self._dentro_del_cuadro(ov, o, esc, W)
        if o.get("keyframes"):
            self._keyframes_overlay(ov, o, esc, op, rot, W, donde)
        elif (esc, op, rot) != (1.0, 1.0, 0.0):
            spec["tf"] = dict(escala=esc, opacidad=op, rotacion=rot)
        return ov

    # ------------------------------------------------------------ texto que siempre cabe (engine/formatos.py)
    def _spec_texto(self, e: dict, texto: str, size: int, donde: str, resaltar=None) -> dict:
        spec = dict(texto=texto,
                    fuente=self.tipografia(e.get("tipografia", "seguibl.ttf"), donde),
                    tamano=size,
                    color=self.color(e.get("color", "blanco"), donde),
                    borde=int(e.get("borde", max(4, size // 16))),
                    borde_color=self.color(e.get("borde_color", "#0A0A14"), donde),
                    sombra=bool(e.get("sombra", True)),
                    sombra_alfa=int(round(e.get("sombra_opacidad", 0.784) * 255)))
        # campos de texto avanzado: solo entran al spec si el estilo los usa (los demás PNG no cambian)
        if "alineacion" in e:
            spec["alineacion"] = e["alineacion"]
        if "interlineado" in e:
            spec["interlineado"] = float(e["interlineado"])
        if "espaciado" in e:
            spec["espaciado"] = float(e["espaciado"])
        if "resplandor" in e:
            r = e["resplandor"] or {}
            spec["resplandor"] = dict(color=self.color(r.get("color", e.get("color", "blanco")), donde),
                                      radio=float(r.get("radio", size / 6)), opacidad=float(r.get("opacidad", 0.8)))
        if "degradado" in e:
            g = e["degradado"]
            spec["degradado"] = dict(desde=self.color(g["desde"], donde), hasta=self.color(g["hasta"], donde),
                                     angulo=float(g.get("angulo", 90)))
        if "caja" in e:
            c = e["caja"] or {}
            spec["caja"] = dict(color=self.color(c.get("color", "#000000"), donde),
                                opacidad=float(c.get("opacidad", 0.6)), relleno=float(c.get("relleno", size / 4)),
                                radio=float(c.get("radio", 12)))
        if resaltar is not None and resaltar is not False:
            r = resaltar if isinstance(resaltar, dict) else {"palabra": int(resaltar)}
            spec["resaltar"] = dict(palabra=int(r.get("palabra", 0)),
                                    color=self.color(r.get("color", "acento"), donde))
        return spec

    def _ajustar_texto(self, spec, e, o, est_n, donde, W) -> dict:
        """Ajusta el texto al área segura del formato: líneas balanceadas, luego tamaño (hasta un mínimo legible) y,
        como último recurso, aviso. Si ya cabe, el spec no cambia (PNG y caché de siempre)."""
        from . import formatos as F
        pr = self.d.get("proyecto") or {}
        H = pr.get("alto", 1080)
        plat = self.plataforma()
        esc = max(1.0, float(o.get("escala", 1.0)))
        x0, y0, x1, y1 = F.area_segura(W, H, plat)
        ancho = F.ancho_util(W, H, plat) / esc
        alto = (y1 - y0) / esc
        if not F.es_horizontal(W, H) and ("x" in o or o.get("alinear") in ("izquierda", "derecha")):
            ancho = (x1 - x0) / esc
        max_l = int(e.get("lineas", F.MAX_LINEAS.get(est_n or "", F.MAX_LINEAS_DEFECTO)))
        tam_min = max(16, int(round(F.TAM_MIN_REL * min(W, H))))
        t0 = max(1, int(e.get("tamano", 120)))

        def rehacer(texto, size):
            f = size / t0
            e2 = dict(e)
            e2["tamano"] = size
            if "borde" in e:
                e2["borde"] = max(2, int(round(e["borde"] * f)))
            if isinstance(e.get("caja"), dict):
                c = dict(e["caja"])
                for kk in ("relleno", "radio"):
                    if kk in c:
                        c[kk] = float(c[kk]) * f
                e2["caja"] = c
            if isinstance(e.get("resplandor"), dict) and "radio" in e["resplandor"]:
                e2["resplandor"] = {**e["resplandor"], "radio": float(e["resplandor"]["radio"]) * f}
            if "espaciado" in e:
                e2["espaciado"] = float(e["espaciado"]) * f
            return self._spec_texto(e2, texto, size, donde, o.get("resaltar"))
        try:
            nuevo, av = F.ajustar(spec, ancho, alto, max_l, tam_min, rehacer)
        except OSError:                         # tipografía ilegible: el error ya lo reportó tipografia()
            return spec
        self._ajustado = nuevo is not spec
        if av:
            nom = F.preset(W, H, plat)["nombre"]
            txt = spec["texto"].replace("\n", " ")[:40]
            self.avisos.append(f"{donde}: texto demasiado largo para {nom} ('{txt}'): se redujo a {nuevo['tamano']} "
                               f"px, por debajo del mínimo legible ({tam_min} px); acórtalo o divídelo en pantallas")
        return nuevo

    def _dentro_del_cuadro(self, ov: Overlay, o: dict, esc: float, W: int):
        """Mueve el centro del texto (y ajusta las imágenes en vertical/cuadrado) para que su tinta quede dentro del
        área segura (vertical/cuadrado) o, en horizontal, dentro del cuadro. En horizontal no toca lo que ya cabe."""
        from . import formatos as F
        if ov.tipo not in ("texto", "imagen"):
            return
        pr = self.d.get("proyecto") or {}
        H = pr.get("alto", 1080)
        plat = self.plataforma()
        horiz = F.es_horizontal(W, H)
        if ov.tipo == "imagen":
            if horiz:
                return
            try:
                from .texto import medir
                w, h = medir("imagen", ov.spec)
            except Exception:
                return
            amax = F.ancho_util(W, H, plat)
            if w * esc > amax and not o.get("keyframes"):
                ov.spec["ancho"] = int(amax / esc)
                h = h * ov.spec["ancho"] / max(w, 1)
                w = ov.spec["ancho"]
        else:
            try:
                w, h = F.medir_texto(ov.spec)
            except OSError:
                return
        ajustado = ov.tipo == "texto" and getattr(self, "_ajustado", False)
        if ov.tipo == "texto" and (ajustado or not horiz):
            h += 0.12 * ov.spec["tamano"]          # la tinta no queda centrada exacta en el PNG (acentos, ¿?, ñ)
        w, h = w * esc, h * esc
        self._ajustado = False
        if horiz and ajustado:     # texto que se partió o redujo: al área segura
            x0, y0, x1, y1 = F.area_segura(W, H, plat)
        elif horiz:        # horizontal: solo se corrige lo que se sale CLARAMENTE del cuadro (planes de siempre)
            tol = 0.015 * H
            x0, y0, x1, y1 = 0.0, -tol, float(W), H + tol
        else:
            x0, y0, x1, y1 = F.area_segura(W, H, plat)
        if h <= y1 - y0:
            if ov.y - h / 2 < y0:
                ov.y = y0 + h / 2
            elif ov.y + h / 2 > y1:
                ov.y = y1 - h / 2
        if horiz or ov.linea:
            return
        if ov.alinear in ("izquierda", "derecha") and ov.x is None:
            ov.margen = max(ov.margen, x0 if ov.alinear == "izquierda" else W - x1)
        elif ov.x is not None and w <= x1 - x0:
            ov.x = min(max(ov.x, x0 + w / 2), x1 - w / 2)

    def _overlay_escena(self, o, t_in, t_out, donde, W):
        from videostudio.animacion.escena import spec_overlay
        pr = self.d.get("proyecto", {})
        H, fps = pr.get("alto", 1080), pr.get("fps", 30)
        spec = spec_overlay(o, self.base, W, H, fps, t_out - t_in, donde, self.err, fuentes=self.d.get("fuentes"))
        ov = Overlay(tipo="escena", spec=spec, t_in=t_in, t_out=t_out, anim=o.get("anim", "ninguna"), y=H / 2,
                     x=W / 2, ref=donde)
        if "pista" in o:
            ov.pista = int(o["pista"])
        return ov

    def _keyframes_overlay(self, ov: Overlay, o: dict, esc, op, rot, W, donde):
        """Overlay con keyframes: se hornea como secuencia PNG del recuadro que envuelve el movimiento; la pasada
        final solo lo coloca (x/y = centro del recuadro, sin anim: la de entrada/salida va horneada)."""
        from .texto import medir, recuadro_kf
        pr = self.d.get("proyecto", {})
        H, fps = pr.get("alto", 1080), pr.get("fps", 30)
        kfs = []
        for k in sorted(o["keyframes"], key=lambda k: k["t"]):
            e = {"t": float(k["t"]), "ease": k.get("ease", EASE_DEFECTO)}
            for p in ("dx", "dy", "escala", "opacidad", "rotacion"):
                if k.get(p) is not None:
                    e[p] = float(k[p])
            kfs.append(e)
        dur = round(ov.t_out - ov.t_in, 6)
        if kfs and kfs[-1]["t"] > dur + 1e-6:
            self.avisos.append(f"{donde}.keyframes: hay keyframes después de t_out (dura {dur:g} s)")
        try:
            w0, h0 = medir(ov.tipo, ov.spec)
        except Exception as ex:   # imagen o tipografía inexistente: el error ya está (o estará) en self.err
            if not self.err:
                self.err.append(f"{donde}: no se pudo medir el overlay ({ex})")
            return
        w = w0 * esc
        if ov.x is not None:
            cx = ov.x
        elif ov.alinear == "derecha":
            cx = W - ov.margen - w / 2
        elif ov.alinear == "izquierda":
            cx = ov.margen + w / 2
        else:
            cx = W / 2
        k = dict(lienzo=[W, H], centro=[float(cx), float(ov.y)], keyframes=kfs, escala=esc, opacidad=op,
                 rotacion=rot, anim=ov.anim, dur=dur, fps=fps)
        k["recuadro"] = recuadro_kf(k, w0, h0)
        ov.spec["kf"] = k
        x0, y0, x1, y1 = k["recuadro"]
        ov.x, ov.y = (x0 + x1) / 2, (y0 + y1) / 2
        ov.alinear, ov.linea, ov.anim = "centro", None, "ninguna"

    # ------------------------------------------------------------ música
    def tramos(self, total) -> list:
        m = self.d.get("musica")
        if not m:
            return []
        sc = self.seg_compas()
        pb = m.get("primer_beat", 0.0)
        vol_def = m.get("volumen", 1.0)
        crudos = []
        for i, t in enumerate(m.get("tramos", [])):
            donde = f"plan.musica.tramos[{i}]"
            alias = t.get("fuente", m.get("fuente"))
            if not alias:
                self.err.append(f"{donde}: falta 'fuente' (en el tramo o en musica.fuente)")
                continue
            src, _ = self.fuente(alias, donde + ".fuente")

            def seg(k_seg, k_comp):
                if k_seg in t:
                    return float(t[k_seg])
                if k_comp in t:
                    if sc is None:
                        self.err.append(f"{donde}.{k_comp}: requiere musica.bpm")
                        return 0.0
                    return pb + t[k_comp] * sc
                self.err.append(f"{donde}: falta '{k_seg}' (o '{k_comp}')")
                return 0.0
            a, b = seg("desde", "compas_desde"), seg("hasta", "compas_hasta")
            if "en" in t:
                en = float(t["en"])
            elif "en_compas" in t and sc:
                en = t["en_compas"] * sc
            else:
                self.err.append(f"{donde}: falta 'en' (segundo de salida) o 'en_compas'")
                en = 0.0
            if b <= a:
                self.err.append(f"{donde}: 'hasta' ({b}) debe ser mayor que 'desde' ({a})")
            crudos.append(dict(src=src, a=a, b=b, en=en, fi=t.get("fade_in", 0.008), fo=t.get("fade_out", 0.012),
                               cf=t.get("crossfade", 0.0), vol=t.get("volumen", vol_def)))
        # crossfade: el tramo i empieza cf/2 antes y el anterior termina cf/2 después, con fundidos de cf
        out = []
        for i, c in enumerate(crudos):
            a, b, en, fi, fo = c["a"], c["b"], c["en"], c["fi"], c["fo"]
            cf = c["cf"]
            if cf > 0 and i > 0:
                h = cf / 2
                a, en, fi = max(0.0, a - h), max(0.0, en - h), cf
            if i + 1 < len(crudos) and crudos[i + 1]["cf"] > 0:
                h = crudos[i + 1]["cf"] / 2
                b, fo = b + h, crudos[i + 1]["cf"]
            out.append(Tramo(src=c["src"], a=a, b=b, en=en, fade_in=fi, fade_out=fo, vol=c["vol"]))
        return out


def _geometria(data: dict):
    pr = data.get("proyecto", {}) or {}
    W, H = pr.get("ancho", 1920), pr.get("alto", 1080)
    lb = pr.get("letterbox")
    from .formatos import es_horizontal
    VH = lb["alto_imagen"] if lb and es_horizontal(W, H) else H     # letterbox cinemascope: solo en horizontal
    return W, H, VH, (H - VH) // 2


def normalizar_overlay(data: dict, o: dict, i: int = 0, ruta_plan: str | None = None,
                       total: float | None = None) -> Overlay:
    """Normaliza UN overlay igual que cargar_plan (estilos base, colores, tipografías, posiciones con letterbox,
    transformaciones y keyframes). `ruta_plan` resuelve rutas relativas (por defecto, el directorio actual);
    `total` resuelve t_out = "fin" (por defecto, t_in + 1 s... o la suma del timeline si se puede calcular).
    Lanza PlanError con los mensajes."""
    data = dict(data)
    data.setdefault("proyecto", {})
    n = _Norm(data, ruta_plan or os.path.join(os.getcwd(), "plan.json"))
    W, H, VH, pad_y = _geometria(data)
    if total is None:
        try:
            total = round(sum(g.dur for g in n.grupos()), 6) if data.get("timeline") else 0.0
        except Exception:
            total = 0.0
        n.err = []
        total = max(total, float(o.get("t_in", 0)) + 1.0)
    ov = n.overlay(o, i, n.posiciones(W, H, VH, pad_y), total, W)
    if n.err or ov is None:
        raise PlanError(n.err or [f"plan.overlays[{i}]: overlay inválido"])
    return ov


def _avisar_lineas(overlays, W, H, plataforma, avisos):
    """Grupos `linea` (varias piezas en una línea) que no caben a lo ancho del área segura: aviso (el motor no los
    parte; en vertical/cuadrado conviene apilarlos, como hace "Crear versión para…")."""
    from . import formatos as F
    grupos = {}
    for ov in overlays:
        if ov.linea and ov.tipo == "texto":
            grupos.setdefault(ov.linea, []).append(ov)
    for nom, g in grupos.items():
        try:
            w = sum(F.medir_texto(o.spec)[0] for o in g) + max(o.separacion for o in g) * (len(g) - 1)
        except OSError:
            continue
        if w > F.ancho_util(W, H, plataforma) + 1:
            avisos.append(f"línea '{nom}' ({' + '.join(o.spec['texto'] for o in g)}) no cabe a lo ancho del área "
                          f"segura ({int(w)} px): apila las piezas o acórtalas")


def cargar_plan(ruta: str) -> tuple[Plan, list[str]]:
    """Lee, valida y normaliza. Lanza PlanError con todos los errores. Devuelve (plan, avisos)."""
    ruta = os.path.abspath(ruta)
    if not os.path.isfile(ruta):
        raise PlanError([f"no existe el archivo del plan: {ruta}"])
    try:
        try:
            with open(ruta, encoding="utf-8-sig") as fh:
                data = json.load(fh)
        except UnicodeDecodeError:   # guardado en ANSI (cp1252) por otro programa: se lee igual
            with open(ruta, encoding="cp1252") as fh:
                data = json.load(fh)
    except json.JSONDecodeError as e:
        raise PlanError([f"el plan no es JSON válido: línea {e.lineno}, columna {e.colno}: {e.msg}"])
    errs = validar_schema(data)
    if errs:
        raise PlanError(errs)
    errs = validar_efectos(data)
    if errs:
        raise PlanError(errs)
    errs = validar_extensiones(data, os.path.dirname(ruta))
    if errs:
        raise PlanError(errs)

    if any(isinstance(o, dict) and "guion" in o and "escena" not in o for o in data.get("overlays") or []):
        # guion de escena sin componer (p. ej. un plan escrito a mano): el compositor lo vuelve escena + sonidos
        from videostudio.animacion.compositor import expandir_plan
        try:
            expandir_plan(data, os.path.dirname(ruta))
        except Exception as e:  # noqa: BLE001
            raise PlanError([f"plan.overlays: no se pudo componer el guion de escena ({e})"])
    pr = data["proyecto"]
    impar = None
    W0, H0 = pr.get("ancho", 1920), pr.get("alto", 1080)
    if isinstance(W0, int) and isinstance(H0, int) and (W0 % 2 or H0 % 2):
        # H.264 4:2:0 necesita medidas pares (antes ffmpeg fallaba con «width not divisible by 2»). Se corrige en el
        # plan leído (no en el archivo) antes de normalizar, así textos y posiciones usan las medidas reales.
        impar = (f"plan.proyecto: {W0}x{H0} no es par; se usa {W0 - W0 % 2}x{H0 - H0 % 2} "
                 "(el video H.264 necesita medidas pares)")
        pr["ancho"], pr["alto"] = W0 - W0 % 2, H0 - H0 % 2
    n = _Norm(data, ruta)
    if impar:
        n.avisos.append(impar)
    W, H, fps = pr.get("ancho", 1920), pr.get("alto", 1080), pr.get("fps", 30)
    lb = pr.get("letterbox")
    from .formatos import es_horizontal
    if lb and not es_horizontal(W, H):
        n.avisos.append("plan.proyecto.letterbox: el letterbox cinematográfico es solo para formatos horizontales; "
                        "en vertical y cuadrado se ignora")
        lb = None
    VH = lb["alto_imagen"] if lb else H
    if VH > H:
        n.err.append(f"plan.proyecto.letterbox.alto_imagen ({VH}) no puede ser mayor que alto ({H})")
    pad_y = (H - VH) // 2
    grupos = n.grupos()
    total = round(sum(g.dur for g in grupos), 6)
    if "duracion" in pr and abs(pr["duracion"] - total) > 1e-3:
        n.err.append(f"plan.proyecto.duracion es {pr['duracion']} s pero el timeline suma {total:.3f} s "
                     f"(duraciones por grupo: {', '.join(f'{g.id}={g.dur:.2f}' for g in grupos)})")
    look = pr.get("look", {})
    vin = look.get("vineta", False)
    if vin is True:
        vin = "PI/5"
    look = dict(contraste=look.get("contraste", 1.0), saturacion=look.get("saturacion", 1.0),
                brillo=look.get("brillo", 0.0), vineta=vin)
    pos = n.posiciones(W, H, VH, pad_y)
    overlays = []
    for i, o in enumerate(data.get("overlays", [])):
        ov = n.overlay(o, i, pos, total, W)
        if ov:
            overlays.append(ov)
    overlays.sort(key=lambda ov: ov.pista)   # estable: pista 1 en el orden de la lista, luego pista 2...
    _avisar_lineas(overlays, W, H, pr.get("plataforma"), n.avisos)
    wm = pr.get("marca_agua")
    if wm:
        o = dict(imagen=wm["imagen"], ancho=wm.get("ancho", 190), t_in=wm.get("desde", 0),
                 t_out=wm.get("hasta", "fin"), anim=wm.get("anim", "fade"), pos=wm.get("pos", "barra_superior"),
                 alinear=wm.get("alinear", "derecha"), margen=wm.get("margen", 40))
        if wm.get("opacidad") is not None and float(wm["opacidad"]) < 1:
            o["opacidad"] = float(wm["opacidad"])
        ov = n.overlay(o, len(overlays), pos, total, W)
        if ov:
            ov.ref = "plan.proyecto.marca_agua"
            overlays.append(ov)
    flashes = []
    for i, f in enumerate(data.get("flashes", [])):
        if "t" in f:
            flashes.append((f["t"], f.get("intensidad", 0.5), f.get("dur", 0.13)))
        else:
            t = f["desde"]
            while t <= f["hasta"] + 1e-9:
                flashes.append((round(t, 6), f.get("intensidad", 0.45), f.get("dur", 0.13)))
                t += f["cada"]
    for t, _, _ in flashes:
        if t > total:
            n.avisos.append(f"flash en t={t} pasa del final ({total})")
    sfx = []
    for i, s in enumerate(data.get("sfx", [])):
        if s.get("archivo"):   # sonido propio (p. ej. blips 8-bit del compositor): tipo "@<ruta absoluta>"
            ra = s["archivo"] if os.path.isabs(s["archivo"]) else os.path.join(n.base, s["archivo"])
            if not os.path.isfile(ra):
                n.err.append(f"plan.sfx[{i}].archivo: no existe {ra}")
            sfx.append(("@" + os.path.normpath(ra), s["t"], s.get("volumen", 0.8)))
        elif s.get("tipo"):
            sfx.append(("hit" if s["tipo"] == "golpe" else s["tipo"], s["t"], s.get("volumen", 0.8)))
        else:   # {"archivo": ""} pasa el schema pero no dice qué sonar
            n.avisos.append(f"plan.sfx[{i}]: sin 'tipo' ni 'archivo'; se ignora")
    tramos = n.tramos(total)
    mz = data.get("mezcla", {})
    # nivelado (9-nov-2026, docs/calidad.md §3): "medido" = se mide la mezcla y se lleva EXACTA a `lufs` con pico
    # verdadero <= true_peak (ganancia lineal + limitador); "dinamico" = el loudnorm de una pasada de antes (daba
    # -15.3/-15.5 con objetivo -14). `_nivelado` en el plan o DEVEYES_NIVELADO eligen el modo.
    nivelado = str(mz.get("_nivelado") or os.environ.get("DEVEYES_NIVELADO") or "medido").strip().lower()
    mezcla = dict(lufs=mz.get("lufs", -14), tp=mz.get("true_peak", -1.5), lra=mz.get("lra", 11),
                  gan=mz.get("ganancia_final_db", -1.3), fout=mz.get("fundido_salida", 2.5),
                  nivelado="dinamico" if nivelado in ("dinamico", "dinámico", "loudnorm") else "medido")
    cd = pr.get("codificacion", {})
    cod = dict(codec=cd.get("codec", "auto"), calidad=cd.get("calidad", 18), preset=cd.get("preset_x264", "slow"),
               codec_int=cd.get("codec_intermedio", "libx264"), calidad_int=cd.get("calidad_intermedia", 12),
               audio_kbps=cd.get("audio_kbps", 256))
    if n.err:
        raise PlanError(n.err)
    plan = Plan(ruta=ruta, base_dir=n.base, titulo=data.get("titulo", os.path.basename(ruta)), W=W, H=H, fps=fps,
                VW=W, VH=VH, pad_y=pad_y, total=total, look=look,
                fundido_entrada=pr.get("fundido_entrada", 0.3), fundido_salida=pr.get("fundido_salida", 1.3),
                grupos=grupos, overlays=overlays, flashes=flashes, sfx=sfx, tramos=tramos, mezcla=mezcla, cod=cod,
                raw=data)
    if any(ov.tipo == "escena" for ov in overlays):   # escenas animadas: la rejilla de beats del plan
        from videostudio.animacion.escena import completar_ritmo
        completar_ritmo(plan)
    if data.get("graficos") or data.get("luz") or (data.get("cuadro") or {}).get("todas"):
        try:   # tomas que tocan graficos / luz (o todas): pasan por el compositor por cuadro (docs/cuadro.md)
            from videostudio.cuadro.plan import completar
        except ImportError:
            n.avisos.append("plan: 'graficos'/'luz' necesitan el compositor por cuadro (no instalado); se ignoran")
        else:
            completar(plan, n.avisos)
    return plan, n.avisos
