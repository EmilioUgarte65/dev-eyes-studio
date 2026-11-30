# -*- coding: utf-8 -*-
"""Integración análisis <-> cerebro <-> motor.

Resuelve los pendientes que dejó docs/analisis-y-cerebro.md (sección 5):

1. Tiempos de música: el motor convierte `compas_desde` con `primer_beat + compás * s_compás`, y el cerebro
   dice a Claude "compás 0 = primer downbeat". Para que coincidan, `musica.primer_beat` DEBE ser el primer
   downbeat del análisis (no el primer beat). `preparar_plan()` lo fuerza siempre (3 decimales) aunque el
   modelo o un ajuste lo hayan tocado. `en_compas` cuenta desde el segundo 0 de la salida (sin offset).
2. Recorte: el análisis da un crop exacto (w, h, x, y). Se traduce a `recorte` = N (bordes iguales) o
   [izq, arriba, der, abajo] (asimétrico, exacto), que el schema acepta desde el 29-sep-2026.
3. Validación plan + análisis: `validar_plan_con_analisis()` revisa, además del motor, que cada toma quede
   dentro de su fuente, que no caiga en tramos muertos (aviso) ni en los tramos que el cuestionario pidió
   evitar (error), y que no se repitan tramos (aviso).
"""
from __future__ import annotations

import copy
import json
import os
import re
import tempfile

from videostudio.brain.planificador import completar_deterministico

TOL = 0.05


# ====================================================================== utilidades
def _leer(x):
    if isinstance(x, (dict, list)):
        return x
    with open(x, encoding="utf-8-sig") as fh:
        return json.load(fh)


def medios_por_id(analisis: dict) -> dict:
    return {m["id"]: m for m in analisis.get("medios", [])}


def _seg_beat(plan: dict) -> float | None:
    mus = plan.get("musica") if isinstance(plan.get("musica"), dict) else {}
    bpm = _f(mus.get("bpm"), 0.0)
    return 60.0 / bpm if bpm > 0 else None


def _f(v, defecto: float = 0.0) -> float:
    """float tolerante: None, bool o texto raro -> defecto (datos escritos por la IA)."""
    if isinstance(v, bool) or v is None:
        return defecto
    try:
        return float(v)
    except (TypeError, ValueError):
        return defecto


def dur_toma(t: dict, plan: dict) -> float:
    if not isinstance(t, dict):
        return 0.0
    if "dur" in t:
        return max(0.0, _f(t["dur"]))
    try:
        sb = _seg_beat(plan)
    except (TypeError, ValueError, ZeroDivisionError):
        sb = None
    return max(0.0, _f(t.get("beats", 0))) * (sb or 0.5)


def consumo_fuente(t: dict, d: float) -> float:
    """Segundos de fuente que consume una toma de duración de salida d."""
    if t.get("congelar"):
        return 0.1
    r = t.get("rampa")
    if isinstance(r, dict) and r:
        tc = min(d, _f(r.get("cambio"), d))
        return _f(r.get("v1"), 1.0) * tc + _f(r.get("v2"), 1.0) * max(0.0, d - tc)
    return d * (_f(t.get("velocidad", 1.0), 1.0) or 1.0)


def tomas_planas(plan: dict):
    """Itera (ruta_json, toma_efectiva, dur_salida) expandiendo las series."""
    for gi, g in enumerate(plan.get("timeline") or []):
        if not isinstance(g, dict):
            continue
        for ti, t in enumerate(g.get("tomas") or []):
            if not isinstance(t, dict):
                continue
            if "serie" in t:
                comun = {k: v for k, v in t.items() if k != "serie"}
                for si, it in enumerate(t["serie"] if isinstance(t["serie"], list) else []):
                    if isinstance(it, (list, tuple)) and len(it) >= 2:
                        a, ini = it[0], _f(it[1])
                    elif isinstance(it, dict) and "fuente" in it:
                        a, ini = it["fuente"], _f(it.get("inicio", 0))
                    else:
                        continue
                    tt = {**comun, "fuente": a, "inicio": ini}
                    yield f"/timeline/{gi}/tomas/{ti}/serie/{si}", tt, dur_toma(tt, plan)
            else:
                yield f"/timeline/{gi}/tomas/{ti}", t, dur_toma(t, plan)


def total_timeline(plan: dict) -> float:
    return round(sum(d for _, _, d in tomas_planas(plan)), 6)


def _hms(txt: str) -> float:
    if ":" in txt:
        m, s = txt.split(":", 1)
        return int(m) * 60 + float(s)
    return float(txt)


_RE_RANGO = re.compile(r"\b([A-Z])\b\s*[@ ]?\s*(\d+(?::\d+(?:\.\d+)?)?(?:\.\d+)?)\s*s?\s*(?:-|–|a|hasta)\s*"
                       r"(\d+(?::\d+(?:\.\d+)?)?(?:\.\d+)?)\s*s?")


def rangos_evitar(cuestionario: dict | None) -> list[tuple[str, float, float, str]]:
    """Convierte `tomas_evitar` ("A 2:20-2:45 anuncio", "B 0-10s") en (alias, t0, t1, texto)."""
    out = []
    for txt in (cuestionario or {}).get("tomas_evitar") or []:
        for m in _RE_RANGO.finditer(str(txt)):
            a, t0, t1 = m.group(1), _hms(m.group(2)), _hms(m.group(3))
            if t1 > t0:
                out.append((a, t0, t1, str(txt)))
    return out


# ====================================================================== preparar
def recorte_desde_crop(crop: dict | None, w: int, h: int):
    """crop exacto del análisis -> `recorte` del plan: entero si los 4 bordes son iguales (±2 px) o
    [izq, arriba, der, abajo] si es asimétrico (el schema lo admite desde la integración del 29-sep-2026).
    Devuelve (recorte, aviso) por compatibilidad; el aviso ya siempre es None."""
    from videostudio.engine.recorte import desde_crop
    return desde_crop(crop, w, h), None


def preparar_plan(plan: dict, analisis: dict, cuestionario: dict | None = None,
                  carpeta_proyecto: str | None = None) -> tuple[dict, list[str]]:
    """Deja el plan listo para el motor (sin gastar tokens). Devuelve (plan_nuevo, notas). `carpeta_proyecto` (si se
    da) manda sobre analisis["carpeta_salida"] (que falta en proyectos sin videos)."""
    from .normalizar import normalizar_plan
    plan, notas = normalizar_plan(plan, analisis)   # copia tolerante: defaults, tipos, beat:N, sfx, efectos…
    notas = [f"normalizado: {a}" for a in notas]
    analisis = analisis if isinstance(analisis, dict) else {}
    completar_deterministico(plan, analisis, cuestionario or {})
    # imágenes del proyecto que no son el logo (img1, img2…; ver Proyecto.cuestionario_para_claude): quedan en
    # `fuentes` para usarse como overlay o como toma de imagen fija (Ken Burns); no pisan un alias del plan
    imgs = (cuestionario or {}).get("imagenes") or {}
    if isinstance(imgs, dict) and imgs:
        fu0 = plan.setdefault("fuentes", {})
        for a, r in imgs.items():
            fu0.setdefault(a, str(r).replace("\\", "/"))
    med = medios_por_id(analisis)
    # recorte exacto -> recorte por borde
    fu = plan.get("fuentes") or {}
    for alias, m in med.items():
        if m.get("tipo") != "video" or alias not in fu:
            continue
        a = m.get("analisis") or {}
        meta_v = (m.get("meta") or {}).get("video") or {}
        px, aviso = recorte_desde_crop(a.get("crop"), meta_v.get("w") or a.get("w"), meta_v.get("h") or a.get("h"))
        ruta = fu[alias] if isinstance(fu[alias], str) else fu[alias].get("ruta")
        if not ruta:
            continue
        fu[alias] = {"ruta": ruta, "recorte": px} if px else ruta
        if px:
            notas.append(f"fuente {alias}: recorte {px} (px; [izq, arriba, der, abajo] si es asimétrico) "
                         "desde el crop del análisis")
        if aviso:
            notas.append(f"fuente {alias}: {aviso}")
    # formato: un plan vertical (9:16) con fuentes horizontales lleva siempre reencuadre global
    from .gusto import regla_formato
    notas += regla_formato(plan, analisis)
    notas += _componer_escenas(plan, analisis, carpeta_proyecto)
    # música: compás 0 = primer downbeat, con 3 decimales
    mus = plan.get("musica")
    if isinstance(mus, dict) and mus.get("primer_beat") is not None:
        mus["primer_beat"] = round(_f(mus["primer_beat"]), 3)
        if mus.get("bpm"):
            mus["bpm"] = round(_f(mus["bpm"]), 3)
    return plan, notas


def _componer_escenas(plan: dict, analisis: dict, carpeta_proyecto: str | None = None) -> list[str]:
    """Overlays con `guion` (escena de alto nivel escrita por la IA) → escena compuesta + sonidos en `sfx`
    (videostudio/animacion/compositor.py). También normaliza alias y rutas de las escenas escritas a mano."""
    if not any(isinstance(o, dict) and ("guion" in o or isinstance(o.get("escena"), dict))
               for o in plan.get("overlays") or []):
        return []
    from videostudio.animacion.compositor import expandir_plan
    carpeta = carpeta_proyecto or (analisis or {}).get("carpeta_salida")
    if not carpeta or not os.path.isdir(carpeta):
        return ["escenas: sin carpeta de proyecto, el guion se compone al renderizar"]
    medios = None
    try:
        from videostudio.analysis.compacto import _medios_proyecto
        medios = _medios_proyecto(analisis)
    except Exception:
        pass

    def registrar(txt):
        from videostudio.chat import registrar_evento
        registrar_evento(carpeta, "escena", txt, clave="escena_compuesta", oculto=True)
    try:
        return expandir_plan(plan, carpeta, medios, registrar=registrar)
    except Exception as e:  # noqa: BLE001
        return [f"escenas: no se pudo componer el guion ({e})"]


def reparar_plan(plan: dict, analisis: dict) -> tuple[dict, list[str]]:
    """Reparaciones deterministas y baratas (sin LLM). Devuelve (plan_nuevo, cambios)."""
    plan = copy.deepcopy(plan)
    cambios = []
    med = medios_por_id(analisis)
    # 1) tomas que se salen del final de su fuente: se adelanta el inicio
    for ruta, t, d in list(tomas_planas(plan)):
        m = med.get(t.get("fuente"))
        if not m or t.get("negro"):
            continue
        dur_f = _f(m.get("dur"))
        c = consumo_fuente(t, d)
        ini = _f(t.get("inicio", 0))
        if dur_f and ini + c > dur_f - TOL:
            nuevo = round(max(0.0, dur_f - c - 0.25), 2)
            _poner_inicio(plan, ruta, nuevo)
            cambios.append(f"{ruta}: inicio {ini} -> {nuevo} (se salía del final de {t['fuente']}, {dur_f:.1f} s)")
        elif ini < 0:
            _poner_inicio(plan, ruta, 0.0)
            cambios.append(f"{ruta}: inicio negativo -> 0")
    # 2) duración total declarada distinta de la suma del timeline (las transiciones no restan tiempo)
    pr = plan.get("proyecto") or {}
    if "duracion" in pr:
        tot = total_timeline(plan)
        if abs(tot - _f(pr["duracion"])) > 1e-3 and tot > 0:
            cambios.append(f"proyecto.duracion {pr['duracion']} -> {tot:.3f} (suma real del timeline)")
            pr["duracion"] = round(tot, 3)
    return plan, cambios


def _poner_inicio(plan: dict, ruta: str, valor: float):
    p = ruta.strip("/").split("/")
    t = plan["timeline"][int(p[1])]["tomas"][int(p[3])]
    if len(p) > 4:
        it = t["serie"][int(p[5])]
        if isinstance(it, list):
            it[1] = valor
        else:
            it["inicio"] = valor
    else:
        t["inicio"] = valor


# ====================================================================== validar
def validar_con_motor(plan: dict | str, base_dir: str | None = None) -> tuple[list[str], list[str]]:
    """Valida con el motor (schema + reglas). Devuelve (errores, avisos)."""
    from videostudio.engine.plan import PlanError, cargar_plan
    if isinstance(plan, str):
        ruta, borrar = plan, False
    else:
        d = base_dir or tempfile.gettempdir()
        fd, ruta = tempfile.mkstemp(prefix=".validar_", suffix=".json", dir=d)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(plan, fh, ensure_ascii=False)
        borrar = True
    try:
        _, avisos = cargar_plan(ruta)
        return [], avisos
    except PlanError as e:
        return list(e.errores), []
    finally:
        if borrar:
            try:
                os.remove(ruta)
            except OSError:
                pass


def validar_plan_con_analisis(plan, analisis, cuestionario: dict | None = None) -> tuple[list[str], list[str]]:
    """Reglas que necesitan el análisis. Devuelve (errores, avisos). `plan`/`analisis` = dict o ruta."""
    plan, analisis = _leer(plan), _leer(analisis)
    if cuestionario is None and isinstance(analisis, dict):
        cuestionario = {}
    errores, avisos = [], []
    med = medios_por_id(analisis)
    evitar = rangos_evitar(cuestionario)
    usados = []
    for ruta, t, d in tomas_planas(plan):
        if t.get("negro") or "fuente" not in t:
            continue
        a = t["fuente"]
        m = med.get(a)
        if not m:
            if a not in (plan.get("fuentes") or {}):
                errores.append(f"{ruta}: la fuente '{a}' no está en el análisis ni en 'fuentes'")
            continue
        if m.get("tipo") != "video":
            errores.append(f"{ruta}: la fuente '{a}' es {m.get('tipo')}, no video")
            continue
        ini = _f(t.get("inicio", 0))
        c = consumo_fuente(t, d)
        fin = ini + c
        dur_f = _f(m.get("dur"))
        if ini < 0 or (dur_f and fin > dur_f + TOL):
            errores.append(f"{ruta}: {a}@{ini:.2f}s + {c:.2f}s de fuente se sale del video ({dur_f:.2f} s)")
        for (ea, e0, e1, txt) in evitar:
            if ea == a and ini < e1 and fin > e0:
                errores.append(f"{ruta}: {a} {ini:.1f}-{fin:.1f}s cae en un tramo a evitar ({txt})")
        for mu in (m.get("analisis") or {}).get("muertos", []):
            sol = min(fin, mu["t1"]) - max(ini, mu["t0"])
            if c > 0 and sol > 0.5 * c:
                avisos.append(f"{ruta}: {a} {ini:.1f}-{fin:.1f}s cae en un tramo {mu['tipo']} "
                              f"({mu['t0']}-{mu['t1']} s)")
                break
        for (ua, u0, u1, ur) in usados:
            if ua == a and c > 0 and min(fin, u1) - max(ini, u0) > 0.5 * c:
                avisos.append(f"{ruta}: repite el tramo {a} {ini:.1f}-{fin:.1f}s ya usado en {ur}")
                break
        usados.append((a, ini, fin, ruta))
    # música: tramos dentro de la pista
    mus = plan.get("musica") if isinstance(plan.get("musica"), dict) else {}
    sb = _seg_beat(plan)
    for i, tr in enumerate(mus.get("tramos") or []):
        if not isinstance(tr, dict):
            continue
        alias = tr.get("fuente", mus.get("fuente"))
        m = med.get(alias)
        if not m or not sb:
            continue
        sc = sb * (_f(mus.get("beats_por_compas"), 4) or 4)
        pb = _f(mus.get("primer_beat"))
        hasta = _f(tr["hasta"]) if "hasta" in tr else pb + _f(tr.get("compas_hasta", 0)) * sc
        if hasta > _f(m.get("dur")) + 0.5:
            avisos.append(f"/musica/tramos/{i}: termina en {hasta:.2f}s pero {alias} dura {m.get('dur')} s")
        if alias != mus.get("fuente") and "fuente" in tr and tr.get("compas_desde") is not None:
            a2 = (m.get("analisis") or {})
            if a2.get("bpm") and abs(_f(a2["bpm"]) - _f(mus.get("bpm"))) > 0.5:
                avisos.append(f"/musica/tramos/{i}: usa compases con {alias} ({a2['bpm']} BPM) pero la rejilla "
                              f"es la de la música principal ({mus.get('bpm')} BPM); mejor 'desde'/'hasta' en s")
    return errores, avisos


def validar_todo(plan: dict, analisis: dict, cuestionario: dict | None, base_dir: str | None = None):
    """Motor + análisis. Devuelve (errores, avisos)."""
    e1, a1 = validar_con_motor(plan, base_dir)
    e2, a2 = validar_plan_con_analisis(plan, analisis, cuestionario)
    return e1 + e2, a1 + a2
