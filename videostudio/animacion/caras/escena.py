"""Integración con las escenas: agrega actores `cara` a los personajes rig2d (boca con los blips de sus globos,
emociones por tramos, mirada al que habla, parpadeo) y arma "fotos que hablan".

Uso típico (lo llama el compositor después de `componer`, o la IA desde un guion):

    from videostudio.animacion.caras.escena import agregar_caras
    r = componer(guion, ...)
    agregar_caras(r["escena"], emociones={"N": [{"desde": 4, "hasta": 7, "emocion": "feliz"}]})
"""
from __future__ import annotations

import copy
import json
import os
from urllib.parse import parse_qs, urlparse

from . import deteccion as D
from .expresiones import ALIAS, EXPRESIONES, capa_emocion, nombre
from .visemas import mezclar_listas, visemas, visemas_blips

RAIZ = D.RAIZ
DIR_RIGS = os.path.join(RAIZ, "assets", "rigs")


def _ruta_rig(ref, recursos: dict) -> str | None:
    if isinstance(ref, dict):
        return None
    r = recursos.get(ref, ref) if isinstance(ref, str) else None
    if not isinstance(r, str):
        return None
    if r.startswith("/api/") or r.startswith("http"):
        q = parse_qs(urlparse(r).query).get("ruta")
        r = q[0] if q else r
    if os.path.isfile(r):
        return r
    cand = os.path.join(DIR_RIGS, r, "rig.json")      # id de rig
    return cand if os.path.isfile(cand) else None


def spec_de_rig(ref, recursos: dict | None = None) -> tuple[dict | None, str | None]:
    """(spec, ruta del .cara.json) del rig; detecta y guarda la primera vez (assets/caras/<id>.cara.json)."""
    ruta = _ruta_rig(ref, recursos or {})
    if not ruta:
        return None, None
    spec = D.cara_para_rig(ruta)
    rid = spec.get("rig") or os.path.basename(os.path.dirname(ruta))
    return spec, os.path.join(D.DIR_CARAS, f"{rid}.cara.json")


def poses_emocion(tramos: list, frente: float = 1.0, base: list | None = None) -> list:
    """Tramos de emoción → keyframes `poses` de rig2d (cabeza y torso; se suman a la animación)."""
    sg = 1 if frente >= 0 else -1
    out = list(base or [])
    for tr in tramos:
        p = capa_emocion(tr.get("emocion"), tr.get("intensidad", 1.0))
        a, b, f = float(tr.get("desde", 0)), tr.get("hasta"), float(tr.get("fundido", 0.3))
        h = {"cabeza": round(p["cabeza"] * 0.6 * sg, 2), "torso": round(p["torso"] * sg, 2)}
        cero = {k: 0 for k in h}
        out += [{"t": round(max(0, a - 0.01), 3), "huesos": cero}, {"t": round(a + f, 3), "huesos": h, "ease": "suave"}]
        if b is not None:
            out += [{"t": round(float(b), 3), "huesos": h}, {"t": round(float(b) + f, 3), "huesos": cero, "ease": "suave"}]
    return sorted(out, key=lambda k: k["t"])


def actor_cara(rig_actor: dict, cara, *, visemas_: list | None = None, hablar: list | None = None,
               emociones: list | None = None, emocion: str = "normal", mirada=None, parpadeo: bool = True,
               ident: str | None = None, **extra) -> dict:
    """Actor `cara` (modo adaptador) pegado al actor rig2d `rig_actor`."""
    ra = {k: copy.deepcopy(rig_actor.get(k)) for k in ("id", "params", "pivote", "t_in") if k in rig_actor}
    p = {"sobre": rig_actor["id"], "rig_actor": ra, "cara": cara, "parpadeo": parpadeo, "emocion": emocion}
    if visemas_:
        p["visemas"] = visemas_
    if hablar:
        p["hablar"] = hablar
    if emociones:
        p["emociones"] = emociones
    if mirada is not None:
        p["mirada"] = mirada
    p.update(extra)
    act = {"id": ident or f"cara_{rig_actor['id']}", "tipo": "cara", "x": 0, "y": 0, "z": (rig_actor.get("z") or 0) + 0.5,
           "params": p}
    for k in ("t_in", "t_out"):
        if rig_actor.get(k) is not None:
            act[k] = rig_actor[k]
    return act


def agregar_caras(esc: dict, *, emociones: dict | None = None, voces: dict | None = None, mirar: bool = True,
                  postura: bool = True, solo: list | None = None) -> list[str]:
    """Agrega una `cara` a cada personaje rig2d humanoide de la escena (in situ). Devuelve los ids agregados.

    - Boca: con los blips de sus globos (`globo.params.objetivo == id`), mismo conteo de letras que sonidos.py; o
      con `voces[id] = {"audio": ruta, "t": inicio, "texto"?: …, "palabras"?: …}` (lip-sync de una pista de voz).
    - Emoción: la del globo (amor → enamorado, grito → enojado…) mientras habla, más `emociones[id]` (tramos
      [{desde, hasta, emocion, intensidad}]); con `postura` también inclina cabeza y torso (rig2d.params.poses).
    - Mirada: al otro personaje si hay dos; si hay más, al que habla."""
    recursos = esc.get("recursos") or {}
    acts = esc.get("actores") or []
    rigs = [a for a in acts if a.get("tipo") == "rig2d" and (solo is None or a.get("id") in solo)]
    ids = [a["id"] for a in rigs]
    globos = [a for a in acts if a.get("tipo") == "globo"]
    ya = {a.get("params", {}).get("sobre") for a in acts if a.get("tipo") == "cara"}
    nuevos = []
    for ra in rigs:
        if ra["id"] in ya:
            continue
        spec, ruta_spec = spec_de_rig(ra.get("params", {}).get("rig"), recursos)
        if not spec:
            continue
        hablar, tramos = [], []
        for g in globos:
            gp = g.get("params", {})
            if gp.get("objetivo") != ra["id"] or gp.get("tipo") == "pensamiento":
                continue
            hablar.append({"texto": gp.get("texto", ""), "desde": gp.get("desde", 0), "cps": gp.get("cps", 16)})
            e = nombre(gp.get("emocion"))
            if e != "normal":
                tramos.append({"desde": gp.get("desde", 0), "hasta": gp.get("hasta"), "emocion": e, "intensidad": 1.0})
        tramos += list((emociones or {}).get(ra["id"], []))
        tramos.sort(key=lambda x: x.get("desde", 0))
        vis = None
        v = (voces or {}).get(ra["id"])
        if v:
            vis = visemas(audio=v["audio"], texto=v.get("texto"), palabras=v.get("palabras"), inicio=float(v.get("t", 0)),
                          whisper=v.get("whisper", True))
        mirada = None
        otros = [i for i in ids if i != ra["id"]]
        if mirar and len(otros) == 1:
            mirada = {"a": otros[0]}
        elif mirar and otros:
            mirada = [{"t": round(float(g["params"].get("desde", 0)), 3), "a": g["params"]["objetivo"]}
                      for g in sorted(globos, key=lambda g: g.get("params", {}).get("desde", 0))
                      if g.get("params", {}).get("objetivo") in otros]
            mirada = mirada or None
        if postura and tramos and not ra.get("params", {}).get("poses"):
            frente = 1.0
            ruta = _ruta_rig(ra["params"].get("rig"), recursos)
            if ruta:
                with open(ruta, encoding="utf-8") as f:
                    frente = float(json.load(f).get("frente", 1))
            ra["params"]["poses"] = poses_emocion(tramos, frente)
        act = actor_cara(ra, ruta_spec, visemas_=vis, hablar=None if vis else hablar, emociones=tramos, mirada=mirada)
        acts.append(act)
        nuevos.append(act["id"])
    esc["actores"] = acts
    return nuevos


def foto_que_habla(ruta_foto: str, *, audio: str | None = None, texto: str | None = None, palabras=None,
                   inicio: float = 0.0, x: float = 960, y: float = 540, ancho: float = 600, emociones=None,
                   ident: str = "foto", spec: dict | None = None, **extra) -> dict:
    """Actor `cara` en modo foto: la imagen con la boca deformada al ritmo de la voz (audio → visemas)."""
    spec = spec or D.detectar(ruta_foto)
    vis = visemas(audio=audio, texto=texto, palabras=palabras, inicio=inicio) if audio else (
        visemas(texto=texto, inicio=inicio) if texto else [])
    p = {"src": ruta_foto, "ancho": ancho, "cara": spec, "visemas": vis, "parpadeo": True}
    if emociones:
        p["emociones"] = emociones
    p.update(extra)
    return {"id": ident, "tipo": "cara", "x": x, "y": y, "pivote": [0.5, 0.5], "params": p}


def guion_a_caras(guion: dict) -> dict:
    """Lee del guion de la IA las emociones por personaje: diálogos con emoción ("feliz", "triste"…) y acciones
    `{quien, hace: "expresion", emocion, t, dur}` → {id: [tramos]} para `agregar_caras(emociones=…)`."""
    out: dict[str, list] = {}
    for a in guion.get("acciones", []) or []:
        if isinstance(a, dict) and (a.get("hace") in ("expresion", "emocion") or nombre(a.get("hace")) != "normal"):
            e = a.get("emocion") or a.get("hace")
            if nombre(e) == "normal":
                continue
            t = float(a.get("t", 0)) if not isinstance(a.get("t"), str) else 0.0
            out.setdefault(str(a.get("quien")), []).append(
                {"desde": t, "hasta": t + float(a.get("dur", 2)), "emocion": nombre(e), "intensidad": float(a.get("intensidad", 1))})
    return out


__all__ = ["agregar_caras", "actor_cara", "foto_que_habla", "spec_de_rig", "poses_emocion", "guion_a_caras",
           "visemas_blips", "mezclar_listas", "EXPRESIONES", "ALIAS"]
