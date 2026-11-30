# -*- coding: utf-8 -*-
"""Cues del plan (`plan.cues`): validar y resolver a tiempo de SALIDA.

    from videostudio.edicion import resolver_cues, validar_cues
    avisos = []
    cues = resolver_cues(plan_raw, linea, avisos=avisos)   # [{"id","t","tipo","fuerza","ancla",...}] por t

Formas de ancla (una por cue):
    {"id": "c1", "t": 7.86}                                         s de salida
    {"id": "c2", "palabra": {"medio": "A", "i": 88, "lado": "fin"}} inicio | fin | centro de esa palabra en la salida
    {"id": "c3", "toma": "g2.t0", "en": 0.4}                        s desde el inicio de la toma (ref de la línea)
    {"id": "c4", "accion": {"medio": "B", "i": 3}}                  evento i de <video de B>.eventos.json (A2)
Opcionales: `desfase` (s, se suma), `tipo` (golpe, remate, titulo, whip, click, logo, pregunta…), `fuerza` 1–3,
`nota`. Una palabra que quedó fuera del corte (o un evento en una parte quitada) deja el cue FUERA, con aviso.
El `texto` de un evento de A2 es dato no confiable: no se copia al cue.
"""
from __future__ import annotations

import os

from ._util import leer_json, r3, ruta_fuente

ANCLAS = ("t", "palabra", "toma", "accion")
LADOS = ("inicio", "fin", "centro")
CAMPOS = {"id", "t", "palabra", "toma", "en", "accion", "desfase", "tipo", "fuerza", "nota"}


def _num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _ent(x) -> bool:
    return isinstance(x, int) and not isinstance(x, bool)


def validar_cues(cues, donde: str = "plan.cues") -> list[str]:
    """Errores (en español) de la lista `cues`."""
    if cues is None:
        return []
    if not isinstance(cues, list):
        return [f"{donde}: debe ser una lista de cues"]
    err, ids = [], set()
    for j, c in enumerate(cues):
        d = f"{donde}[{j}]"
        if not isinstance(c, dict):
            err.append(f"{d}: cada cue es un objeto")
            continue
        cid = c.get("id")
        if not isinstance(cid, str) or not cid:
            err.append(f"{d}.id: falta el id (texto)")
        elif cid in ids:
            err.append(f"{d}.id: '{cid}' está repetido")
        else:
            ids.add(cid)
            d = f"{donde}[{j}] ({cid})"
        anclas = [a for a in ANCLAS if a in c]
        if len(anclas) != 1:
            err.append(f"{d}: necesita exactamente una ancla de {', '.join(ANCLAS)} (tiene {anclas or 'ninguna'})")
        if "t" in c and (not _num(c["t"]) or c["t"] < 0):
            err.append(f"{d}.t: segundos de salida >= 0")
        if "palabra" in c:
            p = c["palabra"]
            if not isinstance(p, dict) or not isinstance(p.get("medio"), str) or not _ent(p.get("i")) or p["i"] < 0:
                err.append(f"{d}.palabra: {{\"medio\": alias, \"i\": índice >= 0, \"lado\": inicio|fin|centro}}")
            elif p.get("lado", "inicio") not in LADOS:
                err.append(f"{d}.palabra.lado: inicio, fin o centro")
        if "toma" in c:
            if not isinstance(c["toma"], str) or "." not in c["toma"]:
                err.append(f"{d}.toma: ref de toma «<grupo>.t<k>» (p. ej. \"g2.t0\")")
            if "en" in c and (not _num(c["en"]) or c["en"] < 0):
                err.append(f"{d}.en: segundos >= 0 desde el inicio de la toma")
        elif "en" in c:
            err.append(f"{d}.en: solo va con 'toma'")
        if "accion" in c:
            a = c["accion"]
            if not isinstance(a, dict) or not isinstance(a.get("medio"), str) or not _ent(a.get("i")) or a["i"] < 0:
                err.append(f"{d}.accion: {{\"medio\": alias del video grabado, \"i\": índice del evento}}")
        if "desfase" in c and (not _num(c["desfase"]) or abs(c["desfase"]) > 10):
            err.append(f"{d}.desfase: segundos entre -10 y 10")
        if "fuerza" in c and (not _num(c["fuerza"]) or not 1 <= c["fuerza"] <= 3):
            err.append(f"{d}.fuerza: de 1 a 3")
        if "tipo" in c and not isinstance(c["tipo"], str):
            err.append(f"{d}.tipo: texto (golpe, remate, titulo, whip, click, logo, pregunta…)")
    return err


def _ref_toma(ref: str, tomas: list) -> dict | None:
    """Toma por ref «<grupo>.t<k>»; el grupo puede ser su id o «g<n>» por posición."""
    for t in tomas:
        if t.get("ref") == ref:
            return t
    g, _, k = ref.rpartition(".t")
    if g.startswith("g") and g[1:].isdigit() and k.isdigit():
        for t in tomas:
            if t.get("gi") == int(g[1:]) and t.get("ti") == int(k):
                return t
    return None


def eventos_accion(plan_raw: dict, medio: str, base_dir: str | None) -> list | None:
    """Eventos de A2 de un medio (`<video>.eventos.json`), o None si no hay."""
    r = ruta_fuente(plan_raw, medio, base_dir)
    if not r:
        return None
    ev = leer_json(os.path.splitext(r)[0] + ".eventos.json")
    return ev if isinstance(ev, list) else None


def resolver_cues(plan_raw: dict, linea, *, base_dir: str | None = None, avisos: list | None = None) -> list[dict]:
    """Cues con `t` absoluto de salida (+ `ancla`), ordenados por t. Los que no se pueden resolver quedan fuera y se
    explica en `avisos`."""
    from .linea import Mapa, tomas_de_plan
    avisos = avisos if avisos is not None else []
    cues = (plan_raw or {}).get("cues") or []
    if not isinstance(cues, list):
        return []
    base_dir = base_dir or getattr(linea, "base_dir", None)
    tomas = tomas_de_plan(plan_raw)
    dur = tomas[-1]["t1"] if tomas else (getattr(linea, "dur", 0.0) or 0.0)
    mp = None
    out = []
    for j, c in enumerate(cues):
        if not isinstance(c, dict):
            continue
        cid = str(c.get("id") or f"cue{j}")
        t, ancla = None, None
        if "t" in c and _num(c["t"]):
            t, ancla = float(c["t"]), "t"
        elif isinstance(c.get("palabra"), dict):
            ancla = "palabra"
            p = c["palabra"]
            if linea is None:
                avisos.append(f"cue {cid}: no hay línea de palabras (¿falta ia/palabras/{p.get('medio')}.json?); "
                              "se omite")
                continue
            w = linea.palabra(str(p.get("medio")), int(p.get("i", -1))) if _ent(p.get("i")) else None
            if w is None:
                avisos.append(f"cue {cid}: la palabra {p.get('medio')}#{p.get('i')} quedó fuera del corte; se omite")
                continue
            lado = p.get("lado", "inicio")
            t = w["t1"] if lado == "fin" else (w["t0"] + w["t1"]) / 2 if lado == "centro" else w["t0"]
        elif isinstance(c.get("toma"), str):
            ancla = "toma"
            tm = _ref_toma(c["toma"], tomas)
            if tm is None:
                avisos.append(f"cue {cid}: la toma '{c['toma']}' no existe en el timeline; se omite")
                continue
            en = float(c.get("en") or 0.0)
            if en > tm["d"] + 1e-6:
                avisos.append(f"cue {cid}: 'en' ({en:g} s) pasa del final de la toma {c['toma']} ({tm['d']:.2f} s)")
            t = tm["t0"] + min(en, tm["d"])
        elif isinstance(c.get("accion"), dict):
            ancla = "accion"
            a = c["accion"]
            ev = eventos_accion(plan_raw, str(a.get("medio")), base_dir)
            i = a.get("i")
            if ev is None or not _ent(i) or not 0 <= i < len(ev) or not _num((ev[i] or {}).get("t")):
                avisos.append(f"cue {cid}: no encuentro el evento {a.get('medio')}#{i} en su .eventos.json; se omite")
                continue
            mp = mp or Mapa(plan_raw, base_dir)
            t = mp.a_salida(str(a["medio"]), float(ev[i]["t"]))
            if t is None:
                avisos.append(f"cue {cid}: el evento {a['medio']}#{i} cae en una parte quitada del video; se omite")
                continue
        else:
            avisos.append(f"cue {cid}: sin ancla (t, palabra, toma o accion); se omite")
            continue
        t += float(c.get("desfase") or 0.0) if _num(c.get("desfase")) else 0.0
        if t < -1e-6 or (dur and t > dur + 1e-6):
            avisos.append(f"cue {cid}: cae en {t:.2f} s, fuera del video (0–{dur:.2f} s); se omite")
            continue
        d = {k: v for k, v in c.items() if k not in ("t", "palabra", "toma", "en", "accion", "desfase")}
        d.update({"id": cid, "t": r3(max(0.0, t)), "tipo": c.get("tipo", "golpe"),
                  "fuerza": c.get("fuerza", 1), "ancla": ancla})
        out.append(d)
    out.sort(key=lambda x: x["t"])
    return out
