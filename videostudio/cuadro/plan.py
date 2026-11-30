# -*- coding: utf-8 -*-
"""El compositor por cuadro visto desde el plan: validación de `toma.cuadro` y `cuadro` (raíz), mezcla con los
defectos, reglas comunes de `graficos` y marcado de las tomas que pasan por el compositor.

    from videostudio.cuadro import plan as cplan
    errs = cplan.validar_toma({"look": {"curva_s": 0.25}, "grano": 0.2}, "plan.timeline[0].tomas[0].cuadro")
    spec = cplan.combinar(toma_raw.get("cuadro"), plan_raw.get("cuadro"))   # toma + cuadro.defectos
    cplan.completar(plan, avisos)    # marca con cuadro = {} las tomas que tocan graficos / luz (o todas)

Una toma pasa por el compositor si trae `cuadro`, si `cuadro.todas` es true, o si la toca un ítem de `graficos` o un
evento de `luz`. Las demás siguen el camino clásico (mismo filtro, misma clave de caché que siempre).
"""
from __future__ import annotations

import copy
import difflib
import re

CLAVES_TOMA = ("camara", "persona", "look", "grano", "desenfoque_movimiento", "fondo", "nitidez", "luz",
               "interpolacion")
CLAVES_RAIZ = ("todas", "defectos", "tramo")
PLANOS = ("fondo", "detras_persona", "delante", "texto", "post")
ZONAS = ("arriba", "centro", "abajo", "auto")
MODOS = ("normal", "pantalla", "agregar", "multiplicar")
CLAVES_GRAFICO = ("id", "elemento", "t_in", "t_out", "dur", "cue", "desfase", "desde_palabra", "hasta_palabra",
                  "plano", "zona", "escala", "opacidad", "modo", "evitar_caras", "fuente_texto", "sonido", "params",
                  "nota", "etiqueta")
_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")


def _sug(k, opciones) -> str:
    s = difflib.get_close_matches(str(k), list(opciones), n=1, cutoff=0.6)
    return f" (¿quisiste decir '{s[0]}'?)" if s else ""


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


# ====================================================================== toma.cuadro
def validar_toma(spec, donde: str) -> list[str]:
    """Errores de `toma.cuadro` (N valida lo suyo; `camara` lo valida G y `persona` H, si están instalados)."""
    if spec is None:
        return []
    if not isinstance(spec, dict):
        return [f"{donde}: 'cuadro' debe ser un objeto (p. ej. {{\"look\": {{...}}, \"grano\": 0.2}})"]
    errs = []
    for k in spec:
        if k not in CLAVES_TOMA and not str(k).startswith("_"):
            errs.append(f"{donde}: campo no reconocido '{k}'{_sug(k, CLAVES_TOMA)}")
    from . import color, grano
    errs += color.validar(spec.get("look"), f"{donde}.look")
    errs += grano.validar(spec.get("grano"), f"{donde}.grano")
    mb = spec.get("desenfoque_movimiento")
    if mb is not None and mb is not False:
        if not isinstance(mb, dict):
            errs.append(f"{donde}.desenfoque_movimiento: usa {{\"subcuadros\": 4, \"solo_rapidos\": true}}")
        else:
            for k, v in mb.items():
                if k == "subcuadros":
                    if not isinstance(v, int) or isinstance(v, bool) or not 1 <= v <= 8:
                        errs.append(f"{donde}.desenfoque_movimiento.subcuadros: entero de 1 a 8 (vale {v!r})")
                elif k == "solo_rapidos":
                    if not isinstance(v, bool):
                        errs.append(f"{donde}.desenfoque_movimiento.solo_rapidos: true o false")
                else:
                    errs.append(f"{donde}.desenfoque_movimiento: campo no reconocido '{k}'")
    f = spec.get("fondo")
    if f is not None and not (isinstance(f, str) and (_HEX.match(f) or f in ("negro", "blanco"))):
        errs.append(f"{donde}.fondo: color #RRGGBB (p. ej. \"#101830\")")
    ni = spec.get("nitidez")
    if ni is not None and ni not in ("auto", True, False):
        errs.append(f"{donde}.nitidez: \"auto\", true o false")
    ip = spec.get("interpolacion")
    if ip is not None and ip not in ("lineal", "cubica", "lanczos"):
        errs.append(f"{donde}.interpolacion: \"lineal\", \"cubica\" (defecto) o \"lanczos\"")
    lz = spec.get("luz")
    if lz is not None and not isinstance(lz, bool):
        errs.append(f"{donde}.luz: true o false (false = esta toma sin luz)")
    if spec.get("camara") is not None:
        try:
            from videostudio import camara
            errs += camara.validar(spec["camara"], f"{donde}.camara")
        except ImportError:
            pass
        except Exception as e:  # noqa: BLE001
            errs.append(f"{donde}.camara: no se pudo validar ({e})")
    if spec.get("persona") is not None:
        try:
            from videostudio import recortes
            errs += recortes.validar(spec["persona"], f"{donde}.persona")
        except ImportError:
            pass
        except Exception as e:  # noqa: BLE001
            errs.append(f"{donde}.persona: no se pudo validar ({e})")
    return errs


def validar_raiz(spec, donde: str = "plan.cuadro") -> list[str]:
    """Errores del bloque raíz `cuadro` ({todas, defectos, tramo})."""
    if spec is None:
        return []
    if not isinstance(spec, dict):
        return [f"{donde}: debe ser un objeto {{\"todas\": false, \"defectos\": {{...}}}}"]
    errs = []
    for k in spec:
        if k not in CLAVES_RAIZ:
            errs.append(f"{donde}: campo no reconocido '{k}'{_sug(k, CLAVES_RAIZ)}")
    if "todas" in spec and not isinstance(spec["todas"], bool):
        errs.append(f"{donde}.todas: true o false")
    if "tramo" in spec and (not isinstance(spec["tramo"], int) or not 8 <= spec["tramo"] <= 600):
        errs.append(f"{donde}.tramo: entero de 8 a 600 (cuadros por proceso)")
    d = spec.get("defectos")
    if d is not None:
        errs += validar_toma(d, f"{donde}.defectos")
    return errs


def combinar(spec_toma, raiz) -> dict:
    """`toma.cuadro` mezclado con `cuadro.defectos` (look se mezcla campo a campo; lo demás, la toma manda)."""
    d = copy.deepcopy((raiz or {}).get("defectos") or {}) if isinstance(raiz, dict) else {}
    s = copy.deepcopy(spec_toma) if isinstance(spec_toma, dict) else {}
    out = dict(d)
    for k, v in s.items():
        if k == "look" and isinstance(v, dict) and isinstance(d.get("look"), dict):
            out["look"] = {**d["look"], **v}
        elif k == "persona" and isinstance(v, dict) and isinstance(d.get("persona"), dict):
            out["persona"] = {**d["persona"], **v}
        else:
            out[k] = v
    return out


# ====================================================================== graficos (reglas comunes)
def validar_graficos(items, donde: str = "plan.graficos") -> list[str]:
    """Reglas comunes de `graficos` (N). Los parámetros de cada elemento los valida el Taller (S2)."""
    if items is None:
        return []
    if not isinstance(items, list):
        return [f"{donde}: debe ser una lista de ítems {{\"id\", \"elemento\", ...}}"]
    errs, ids = [], set()
    for i, it in enumerate(items):
        d = f"{donde}[{i}]"
        if not isinstance(it, dict):
            errs.append(f"{d}: cada gráfico es un objeto {{\"id\", \"elemento\", \"t_in\", ...}}")
            continue
        for k in it:
            if k not in CLAVES_GRAFICO and not str(k).startswith("_"):
                errs.append(f"{d}: campo no reconocido '{k}'{_sug(k, CLAVES_GRAFICO)}")
        if not isinstance(it.get("elemento"), str) or not it.get("elemento"):
            errs.append(f"{d}: falta 'elemento' (ref del Taller, p. ej. \"de.texto_slam@1.0.0\")")
        gid = it.get("id")
        if gid is not None:
            if not isinstance(gid, str):
                errs.append(f"{d}.id: debe ser un texto")
            elif gid in ids:
                errs.append(f"{d}.id: '{gid}' está repetido")
            ids.add(gid)
        tiene_t = "t_in" in it
        tiene_cue = "cue" in it
        tiene_pal = "desde_palabra" in it
        if sum((tiene_t, tiene_cue, tiene_pal)) != 1:
            errs.append(f"{d}: el tiempo va con UNA forma: t_in + (t_out | dur), cue + dur, o desde_palabra + "
                        "hasta_palabra")
        if tiene_t:
            if not _num(it["t_in"]) or it["t_in"] < 0:
                errs.append(f"{d}.t_in: segundos de salida ≥ 0")
            if "t_out" not in it and "dur" not in it:
                errs.append(f"{d}: con t_in falta 't_out' (o \"fin\") o 'dur'")
        if tiene_cue and "dur" not in it:
            errs.append(f"{d}: con 'cue' falta 'dur'")
        if tiene_pal and "hasta_palabra" not in it:
            errs.append(f"{d}: con 'desde_palabra' falta 'hasta_palabra'")
        for k in ("desde_palabra", "hasta_palabra"):
            v = it.get(k)
            if v is not None and not (isinstance(v, dict) and "medio" in v and isinstance(v.get("i"), int)):
                errs.append(f"{d}.{k}: usa {{\"medio\": \"A\", \"i\": 12}}")
        to = it.get("t_out")
        if to is not None and not (_num(to) or to == "fin"):
            errs.append(f"{d}.t_out: segundos o \"fin\"")
        if _num(to) and _num(it.get("t_in")) and to <= it["t_in"]:
            errs.append(f"{d}.t_out: debe ser mayor que t_in")
        if "dur" in it and (not _num(it["dur"]) or it["dur"] <= 0):
            errs.append(f"{d}.dur: segundos > 0")
        if it.get("plano") is not None and it["plano"] not in PLANOS:
            errs.append(f"{d}.plano: '{it['plano']}' no existe{_sug(it['plano'], PLANOS)}; opciones: "
                        f"{', '.join(PLANOS)}")
        z = it.get("zona")
        if z is not None and not (z in ZONAS or (isinstance(z, list) and len(z) == 4 and all(_num(x) for x in z))):
            errs.append(f"{d}.zona: arriba | centro | abajo | auto | [x, y, w, h] normalizado")
        if "escala" in it and (not _num(it["escala"]) or not 0.05 <= it["escala"] <= 5):
            errs.append(f"{d}.escala: número de 0.05 a 5")
        if "opacidad" in it and (not _num(it["opacidad"]) or not 0 <= it["opacidad"] <= 1):
            errs.append(f"{d}.opacidad: número de 0 a 1")
        if it.get("modo") is not None and it["modo"] not in MODOS:
            errs.append(f"{d}.modo: opciones {', '.join(MODOS)}")
        if "evitar_caras" in it and not isinstance(it["evitar_caras"], bool):
            errs.append(f"{d}.evitar_caras: true o false")
        if it.get("fuente_texto") is not None and it["fuente_texto"] != "linea":
            errs.append(f"{d}.fuente_texto: solo \"linea\" (karaoke desde las palabras)")
        if "params" in it and not isinstance(it["params"], dict):
            errs.append(f"{d}.params: debe ser un objeto")
        so = it.get("sonido")
        if so is not None and not (so is False or isinstance(so, str)):
            errs.append(f"{d}.sonido: \"auto\", false o una ref de sonido")
        if isinstance(it.get("params"), dict) and "trozos" in it["params"]:
            errs.append(f"{d}.params.trozos: es un parámetro reservado (lo llena el motor con fuente_texto)")
    return errs


def tiempos_grafico(it: dict, total: float, cues_por_id: dict, mapa=None) -> tuple[float, float] | None:
    """(t_in, t_out) absolutos de un ítem de `graficos`, o None si no se puede resolver (cue o palabra fuera)."""
    try:
        if "t_in" in it:
            a = float(it["t_in"])
            to = it.get("t_out")
            b = total if to == "fin" else (float(to) if to is not None else a + float(it.get("dur", 1.0)))
        elif "cue" in it:
            c = cues_por_id.get(it["cue"])
            if not c or c.get("t") is None:
                return None
            a = float(c["t"]) + float(it.get("desfase", 0.0) or 0.0)
            b = a + float(it.get("dur", 1.0))
        elif "desde_palabra" in it and mapa is not None:
            a, b = mapa(it["desde_palabra"], "inicio"), mapa(it["hasta_palabra"], "fin")
            if a is None or b is None:
                return None
        else:
            return None
    except (TypeError, ValueError):
        return None
    a, b = max(0.0, a), min(float(total), b)
    return (a, b) if b > a + 1e-6 else None


# ====================================================================== marcar tomas
def _tomas_con_tiempo(plan):
    for g in plan.grupos:
        t = g.inicio
        for sh in g.tomas:
            yield sh, t, t + sh.d
            t += sh.d


def completar(plan, avisos: list) -> None:
    """Marca con `cuadro` las tomas que debe componer N: todas si `cuadro.todas`, las que toca un ítem de
    `graficos` o un evento de `luz`. El spec queda mezclado con `cuadro.defectos`. Lo demás se lee de `plan.raw`."""
    raw = getattr(plan, "raw", None) or {}
    raiz = raw.get("cuadro") if isinstance(raw.get("cuadro"), dict) else {}
    graf = raw.get("graficos") or []
    luz = raw.get("luz") if isinstance(raw.get("luz"), dict) else None
    if not (raiz.get("todas") or graf or luz):
        return
    from . import contexto
    pc = contexto.de_plan(plan, avisos)
    ventanas = [(it["t_in"], it["t_out"]) for it in pc.graficos]
    from .luz import ventana as ventana_luz
    for sh, a, b in _tomas_con_tiempo(plan):
        if sh.cuadro is not None:
            continue
        toca = bool(raiz.get("todas"))
        if not toca:
            toca = any(ti < b - 1e-6 and to > a + 1e-6 for ti, to in ventanas)
        if not toca and pc.luz_eventos:
            toca = bool(ventana_luz(pc.luz_eventos, a, b))
        if not toca and pc.luz_todas:
            toca = True
        if toca:
            sh.cuadro = combinar({}, raiz)
