# -*- coding: utf-8 -*-
"""Operaciones de edición "pro" (paridad con Premiere): pistas libres, insertar y sobrescribir desde el monitor de
origen, ripple/roll/slip/slide, enlazar video y audio, fundido cruzado de audio y varias secuencias por proyecto.

Se registran en `operaciones.OPS` (mismo contrato: fn(plan, op, ctx, info) sobre una copia del plan crudo).

Modelo (aditivo, ver docs/paridad-premiere-ae.md):
  * V1 sigue siendo `timeline` (grupos de tomas, secuencial y magnético, como la "pista principal").
  * `clips`: clips libres en V2+ (`pista` = 1 → V2, igual que `overlays.pista`) y en A1+ (`tipo: "audio"`).
  * `secuencia` {id, nombre}: la secuencia activa (la raíz del plan). `secuencias`: las demás, cada una con su
    timeline, overlays, clips, audio y marcadores. Cambiar de pestaña intercambia la raíz con la guardada.
"""
from __future__ import annotations

import copy

from . import modelo as M
from .modelo import DUR_MIN, r3


def _O():
    from . import operaciones
    return operaciones


def _err(msg):
    return _O().OpError(msg)


def _clips(plan) -> list:
    return plan.setdefault("clips", [])


def _ids(plan) -> set:
    return {c.get("id") for c in plan.get("clips") or [] if isinstance(c, dict)}


def _nuevo_id(plan, base: str) -> str:
    ids = _ids(plan)
    if base not in ids:
        return base
    return _O()._id_unico(ids, base)


def _es_audio(c: dict) -> bool:
    return (c.get("tipo") or "video") == "audio"


def _en_pista(plan, pista: int, audio: bool) -> list[dict]:
    return [c for c in plan.get("clips") or [] if isinstance(c, dict) and int(c.get("pista", 1) or 1) == pista
            and _es_audio(c) == audio]


def _iv(c: dict) -> tuple[float, float]:
    en = float(c.get("en", 0))
    return en, en + float(c.get("dur", 0))


# ====================================================================== tallar / abrir hueco en una pista
def _tallar(plan, pista: int, audio: bool, a: float, b: float):
    """Deja libre [a, b) en la pista: recorta, divide o borra lo que se cruza (sobrescribir)."""
    O = _O()
    tot = M.total(plan)
    ls = _clips(plan)
    for c in list(_en_pista(plan, pista, audio)):
        ca, cb = _iv(c)
        if cb <= a + 1e-6 or ca >= b - 1e-6:
            continue
        if ca >= a - 1e-6 and cb <= b + 1e-6:          # dentro: se borra
            ls.remove(c)
        elif ca < a and cb > b:                       # lo cruza entero: se parte en dos
            c2 = copy.deepcopy(c)
            c2["id"] = _nuevo_id(plan, str(c.get("id") or "clip"))
            c2.pop("enlace", None)
            O._poner_borde("clips", c, "fin", a, tot)
            O._poner_borde("clips", c2, "inicio", b, tot)
            ls.insert(ls.index(c) + 1, c2)
        elif ca < a:                                  # se sale por la izquierda: se recorta su final
            O._poner_borde("clips", c, "fin", a, tot)
        else:                                         # por la derecha: se recorta su inicio
            O._poner_borde("clips", c, "inicio", b, tot)


def _abrir(plan, pista: int, audio: bool, t: float, d: float):
    """Inserta un hueco de `d` s en `t` en la pista: divide lo que cruza t y corre todo lo posterior."""
    O = _O()
    tot = M.total(plan)
    ls = _clips(plan)
    for c in list(_en_pista(plan, pista, audio)):
        ca, cb = _iv(c)
        if ca < t - 1e-6 < cb - 2e-6 and cb > t + 1e-6:
            c2 = copy.deepcopy(c)
            c2["id"] = _nuevo_id(plan, str(c.get("id") or "clip"))
            O._poner_borde("clips", c, "fin", t, tot)
            O._poner_borde("clips", c2, "inicio", t, tot)
            ls.insert(ls.index(c) + 1, c2)
    for c in _en_pista(plan, pista, audio):
        if _iv(c)[0] >= t - 1e-6:
            c["en"] = r3(float(c.get("en", 0)) + d)


# ====================================================================== insertar / sobrescribir (monitor de origen)
def op_clip_colocar(plan, op, ctx, info):
    """Coloca un tramo de una fuente (o una secuencia) en el cabezal, en las pistas focalizadas.

    op: {fuente | secuencia, inicio, dur, t, modo: "insertar"|"sobrescribir", destino_v: 0 (V1) | n (V n+1) | None,
         destino_a: n (An) | None, video: bool, audio: bool, tipo?: "imagen"}"""
    O = _O()
    t = r3(max(0.0, float(op.get("t", 0))))
    d = r3(float(op.get("dur", 0)))
    if d < DUR_MIN:
        raise _err("Marca una entrada y una salida con al menos un cuadro de duración")
    modo = op.get("modo", "sobrescribir")
    if modo not in ("insertar", "sobrescribir"):
        raise _err("modo debe ser 'insertar' o 'sobrescribir'")
    fuente, sec = op.get("fuente"), op.get("secuencia")
    if not fuente and not sec:
        raise _err("Falta el medio de origen")
    if fuente and fuente not in (plan.get("fuentes") or {}):
        raise _err(f"La fuente '{fuente}' no está en el proyecto")
    ini = r3(max(0.0, float(op.get("inicio", 0))))
    dv, da = op.get("destino_v"), op.get("destino_a")
    con_video = op.get("video", True) and dv is not None
    con_audio = op.get("audio", True) and da is not None and op.get("tipo") != "imagen"
    if not con_video and not con_audio:
        raise _err("Activa una pista de destino (V o A) en las cabeceras de la línea de tiempo")
    enlace = _nuevo_id(plan, "enl") if con_video and con_audio and dv else None
    nuevos = []
    if con_video and dv == 0:                                      # V1: la pista principal (tomas)
        if sec:
            raise _err("Una secuencia anidada va en V2 o más arriba (V1 es la pista principal de tomas)")
        tot = M.total(plan)
        if modo == "insertar":
            if t < tot - 1e-6:
                x = M.toma_en(plan, t)
                if x and x["t0"] + DUR_MIN < t < x["t1"] - DUR_MIN:
                    O.op_toma_dividir(plan, {"t": t}, ctx, {"avisos": []})
                x = M.toma_en(plan, t)
                g, k = (x["g"], x["k"]) if x else (len(plan["timeline"]) - 1, len(M.tomas_planas(plan, len(plan["timeline"]) - 1)))
            else:
                g = len(plan["timeline"]) - 1
                k = len(M.tomas_planas(plan, g))
            toma = {"fuente": fuente, "inicio": ini, "dur": d}
            O._insertar_antes(plan, g, O._ancla(plan, g, k), toma)
            O._ripple(plan, t, d)                               # lo que venía después se recorre (sincronizado)
        else:
            _sobrescribir_v1(plan, t, d, {"fuente": fuente, "inicio": ini, "dur": d}, ctx)
        info["sel"] = None
    elif con_video:
        p = max(1, int(dv))
        tipo = "secuencia" if sec else (op.get("tipo") or "video")
        c = {"id": _nuevo_id(plan, "clip" if tipo == "video" else tipo), "tipo": tipo, "pista": p, "en": t, "dur": d}
        if sec:
            c["secuencia"] = sec
            c["inicio"] = ini
        else:
            c["fuente"] = fuente
            if tipo != "imagen":
                c["inicio"] = ini
        if enlace:
            c["enlace"] = enlace
        if modo == "insertar":
            _abrir(plan, p, False, t, d)
        else:
            _tallar(plan, p, False, t, t + d)
        _clips(plan).append(c)
        nuevos.append(c)
    if con_audio:
        p = max(1, int(da))
        c = {"id": _nuevo_id(plan, "audio"), "tipo": "audio", "pista": p, "en": t, "dur": d, "inicio": ini}
        if sec:
            c["secuencia"] = sec
        else:
            c["fuente"] = fuente
        if op.get("rol"):
            c["rol"] = op["rol"]
        if enlace:
            c["enlace"] = enlace
        if modo == "insertar":
            _abrir(plan, p, True, t, d)
        else:
            _tallar(plan, p, True, t, t + d)
        _clips(plan).append(c)
        nuevos.append(c)
    if nuevos:
        ls = plan["clips"]
        idx = [next(i for i, x in enumerate(ls) if x is c) for c in nuevos]
        info["sel"] = {"tipo": "clips", "i": idx[0]}
        info["nuevos"] = {"lista": "clips", "i": idx}
    info["desc"] = f"{'insertar' if modo == 'insertar' else 'sobrescribir'} desde el origen"


def _sobrescribir_v1(plan, t: float, d: float, toma: dict, ctx):
    """Reemplaza [t, t+d) de V1 por `toma` (la duración total solo crece si pasa del final)."""
    O = _O()
    tot = M.total(plan)
    for corte in (t, t + d):
        if corte < tot - DUR_MIN:
            x = M.toma_en(plan, corte)
            if x and x["t0"] + DUR_MIN < corte < x["t1"] - DUR_MIN:
                O.op_toma_dividir(plan, {"t": corte}, ctx, {"avisos": []})
    # borra las tomas que quedan dentro de [t, t+d)
    for x in reversed(M.mapa_tiempo(plan)):
        if x["t0"] >= t - 1e-6 and x["t1"] <= t + d + 1e-6:
            tomas = plan["timeline"][x["g"]]["tomas"]
            obj = O._toma_mut(plan, x["g"], x["k"])
            tomas.remove(obj)
    O._limpiar_grupos(plan)
    if not plan.get("timeline"):
        plan["timeline"] = [{"id": "g1", "tomas": [toma]}]
        return
    if t >= M.total(plan) - 1e-6:
        g = len(plan["timeline"]) - 1
        O._insertar_antes(plan, g, None, toma)
        return
    x = M.toma_en(plan, t)
    O._insertar_antes(plan, x["g"], O._ancla(plan, x["g"], x["k"]), toma)


# ====================================================================== ripple, roll, slip, slide
def op_clip_ripple_borrar(plan, op, ctx, info):
    """Borra el clip i y cierra el hueco en su pista (y en la de sus enlazados)."""
    O = _O()
    ls = plan.get("clips") or []
    i = op["i"]
    if not 0 <= i < len(ls):
        raise _err("No existe ese clip")
    grupo = [ls[j] for j in [i] + O._enlazados(plan, i)]
    for c in grupo:
        a, b = _iv(c)
        p, au = int(c.get("pista", 1) or 1), _es_audio(c)
        ls.remove(c)
        for o in _en_pista(plan, p, au):
            if _iv(o)[0] >= b - 1e-6:
                o["en"] = r3(max(0.0, float(o["en"]) - (b - a)))
    info["sel"] = None
    info["desc"] = "borrado con ripple"


def op_pista_cerrar_hueco(plan, op, ctx, info):
    """Cierra el hueco en `t` de la pista (clips posteriores se corren hacia atrás hasta el clip anterior)."""
    p, au, t = int(op["pista"]), bool(op.get("audio")), float(op["t"])
    cs = sorted(_en_pista(plan, p, au), key=lambda c: _iv(c)[0])
    antes = [c for c in cs if _iv(c)[1] <= t + 1e-6]
    despues = [c for c in cs if _iv(c)[0] >= t - 1e-6]
    if not despues:
        raise _err("No hay nada después del hueco")
    fin_prev = max([_iv(c)[1] for c in antes] or [0.0])
    d = _iv(despues[0])[0] - fin_prev
    if d <= 1e-6:
        raise _err("No hay hueco en ese punto")
    for c in despues:
        c["en"] = r3(float(c["en"]) - d)
    info["desc"] = "cerrar hueco"


def _siguiente_toma(plan, g, k):
    m = M.mapa_tiempo(plan)
    idx = next((j for j, x in enumerate(m) if x["g"] == g and x["k"] == k), None)
    if idx is None:
        raise _err("No existe esa toma")
    return m, idx


def op_toma_roll(plan, op, ctx, info):
    """Edición de rodillo (roll): mueve el corte entre la toma (g, k) y la siguiente; la duración total no cambia."""
    O = _O()
    m, idx = _siguiente_toma(plan, op["g"], op["k"])
    if idx + 1 >= len(m):
        raise _err("Esta es la última toma: no hay corte que rodar")
    x, y = m[idx], m[idx + 1]
    delta = float(op["delta"])
    delta = max(-(x["t1"] - x["t0"]) + DUR_MIN, min(delta, (y["t1"] - y["t0"]) - DUR_MIN))
    if y["toma"].get("negro") is None and delta < 0 and float(y["toma"].get("inicio", 0)) < -delta * float(y["toma"].get("velocidad", 1)):
        delta = -float(y["toma"].get("inicio", 0)) / float(y["toma"].get("velocidad", 1) or 1)
    O.op_toma_recortar(plan, {"g": x["g"], "k": x["k"], "lado": "fin", "delta": delta}, ctx, {"avisos": []})
    O.op_toma_recortar(plan, {"g": y["g"], "k": y["k"], "lado": "inicio", "delta": delta}, ctx, {"avisos": []})
    info["sel"] = {"tipo": "toma", "g": x["g"], "k": x["k"]}
    info["desc"] = "rodillo (roll)"


def op_toma_slip(plan, op, ctx, info):
    """Deslizar contenido (slip): cambia qué parte de la fuente se ve sin mover ni cambiar la duración."""
    O = _O()
    t = O._toma_mut(plan, op["g"], op["k"])
    if t.get("negro"):
        raise _err("Una pantalla negra no tiene contenido que deslizar")
    ini = float(t.get("inicio", 0)) + float(op["delta"])
    df = (ctx.get("duraciones") or {}).get(t.get("fuente"))
    consumo = M.consumo_fuente(t, None, plan)
    if df:
        ini = min(ini, max(0.0, df - consumo - 0.05))
    t["inicio"] = r3(max(0.0, ini))
    info["sel"] = {"tipo": "toma", "g": op["g"], "k": op["k"]}
    info["desc"] = "deslizar contenido (slip)"


def op_toma_slide(plan, op, ctx, info):
    """Deslizar clip (slide): la toma conserva su contenido y se mueve; la anterior se alarga o acorta y la siguiente
    compensa. La duración total no cambia."""
    O = _O()
    m, idx = _siguiente_toma(plan, op["g"], op["k"])
    if idx == 0 or idx + 1 >= len(m):
        raise _err("Deslizar necesita una toma antes y otra después")
    p, x, y = m[idx - 1], m[idx], m[idx + 1]
    delta = float(op["delta"])
    delta = max(-(p["t1"] - p["t0"]) + DUR_MIN, min(delta, (y["t1"] - y["t0"]) - DUR_MIN))
    O.op_toma_recortar(plan, {"g": p["g"], "k": p["k"], "lado": "fin", "delta": delta}, ctx, {"avisos": []})
    O.op_toma_recortar(plan, {"g": y["g"], "k": y["k"], "lado": "inicio", "delta": delta}, ctx, {"avisos": []})
    info["sel"] = {"tipo": "toma", "g": x["g"], "k": x["k"]}
    info["desc"] = "deslizar clip (slide)"


def _vecinos_clip(plan, c):
    p, au = int(c.get("pista", 1) or 1), _es_audio(c)
    a, b = _iv(c)
    otros = [o for o in _en_pista(plan, p, au) if o is not c]
    prev = next((o for o in otros if abs(_iv(o)[1] - a) < 2e-3), None)
    sig = next((o for o in otros if abs(_iv(o)[0] - b) < 2e-3), None)
    return prev, sig


def op_clip_slip(plan, op, ctx, info):
    ls = plan.get("clips") or []
    c = ls[op["i"]]
    if (c.get("tipo") or "video") in ("imagen", "ajuste"):
        raise _err("Este clip no tiene contenido que deslizar")
    ini = max(0.0, float(c.get("inicio", 0)) + float(op["delta"]))
    df = (ctx.get("duraciones") or {}).get(c.get("fuente"))
    if df:
        ini = min(ini, max(0.0, df - float(c["dur"]) * float(c.get("velocidad", 1) or 1) - 0.05))
    c["inicio"] = r3(ini)
    for j in _O()._enlazados(plan, op["i"]):
        ls[j]["inicio"] = r3(ini)
    info["sel"] = {"tipo": "clips", "i": op["i"]}
    info["desc"] = "deslizar contenido (slip)"


def op_clip_roll(plan, op, ctx, info):
    """Roll entre el clip i y el que empieza justo donde él termina (misma pista)."""
    O = _O()
    ls = plan.get("clips") or []
    c = ls[op["i"]]
    _, sig = _vecinos_clip(plan, c)
    if sig is None:
        raise _err("No hay un clip pegado después de este en la pista")
    a, b = _iv(c)
    sa, sb = _iv(sig)
    t = max(a + DUR_MIN, min(b + float(op["delta"]), sb - DUR_MIN))
    tot = M.total(plan)
    O._poner_borde("clips", c, "fin", t, tot)
    O._poner_borde("clips", sig, "inicio", t, tot)
    info["sel"] = {"tipo": "clips", "i": op["i"]}
    info["desc"] = "rodillo (roll)"


def op_clip_slide(plan, op, ctx, info):
    O = _O()
    ls = plan.get("clips") or []
    c = ls[op["i"]]
    prev, sig = _vecinos_clip(plan, c)
    a, b = _iv(c)
    d = float(op["delta"])
    if prev is not None:
        d = max(d, -(_iv(prev)[1] - _iv(prev)[0]) + DUR_MIN)
    else:
        d = max(d, -a)
    if sig is not None:
        d = min(d, (_iv(sig)[1] - _iv(sig)[0]) - DUR_MIN)
    tot = M.total(plan)
    if prev is not None:
        O._poner_borde("clips", prev, "fin", a + d, tot)
    if sig is not None:
        O._poner_borde("clips", sig, "inicio", b + d, tot)
    c["en"] = r3(a + d)
    info["sel"] = {"tipo": "clips", "i": op["i"]}
    info["desc"] = "deslizar clip (slide)"


# ====================================================================== enlaces y audio
def op_clips_enlazar(plan, op, ctx, info):
    ls = plan.get("clips") or []
    idx = [i for i in op.get("is") or [] if 0 <= i < len(ls)]
    if len(idx) < 2:
        raise _err("Selecciona al menos dos clips (por ejemplo un video y su audio)")
    ids_enl = {c.get("enlace") for c in ls if isinstance(c, dict)}
    e = _O()._id_unico(ids_enl, "enl") if "enl" in ids_enl else "enl"
    for i in idx:
        ls[i]["enlace"] = e
    info["desc"] = "enlazar clips"


def op_clips_desenlazar(plan, op, ctx, info):
    ls = plan.get("clips") or []
    for i in op.get("is") or []:
        if 0 <= i < len(ls):
            for j in [i] + _O()._enlazados(plan, i):
                ls[j].pop("enlace", None)
    info["desc"] = "desenlazar clips"


def op_audio_fundido_cruzado(plan, op, ctx, info):
    """Fundido cruzado entre el clip de audio i y el siguiente de su pista: se solapan `dur` s con fundidos."""
    ls = plan.get("clips") or []
    c = ls[op["i"]]
    if not _es_audio(c):
        raise _err("El fundido cruzado es para clips de audio")
    p = int(c.get("pista", 1) or 1)
    a, b = _iv(c)
    sig = min((o for o in _en_pista(plan, p, True) if o is not c and _iv(o)[0] >= b - 0.5),
              key=lambda o: _iv(o)[0], default=None)
    if sig is None:
        raise _err("No hay otro clip de audio después en la misma pista")
    d = max(0.05, float(op.get("dur", 1.0)))
    medio = d / 2
    sa = _iv(sig)[0]
    hueco = max(0.0, sa - b)
    # el clip i se alarga hasta la mitad del cruce y el siguiente empieza antes (tomando fuente anterior)
    c["dur"] = r3(float(c["dur"]) + hueco + medio)
    retro = min(medio, float(sig.get("inicio", 0)) / float(sig.get("velocidad", 1) or 1))
    sig["en"] = r3(sa - hueco - retro) if hueco else r3(sa - retro)
    sig["inicio"] = r3(max(0.0, float(sig.get("inicio", 0)) - retro * float(sig.get("velocidad", 1) or 1)))
    sig["dur"] = r3(float(sig["dur"]) + retro)
    c["fade_out"] = r3(d)
    sig["fade_in"] = r3(d)
    info["sel"] = {"tipo": "clips", "i": op["i"]}
    info["desc"] = "fundido cruzado de audio"


# ====================================================================== secuencias
CLAVES_SEC = ("timeline", "overlays", "efectos", "flashes", "sfx", "musica", "voz", "clips", "marcadores",
              "area_trabajo", "ritmo")


def _sec_activa(plan) -> dict:
    s = plan.get("secuencia") or {}
    return {"id": s.get("id") or "principal", "nombre": s.get("nombre") or "Secuencia principal"}


def _extraer(plan) -> dict:
    d = {k: plan.pop(k) for k in CLAVES_SEC if k in plan}
    dur = (plan.get("proyecto") or {}).get("duracion")
    if dur is not None:
        d["proyecto"] = {"duracion": dur}
    return d


def _poner(plan, d: dict):
    for k in CLAVES_SEC:
        if k in d:
            plan[k] = d[k]
    pr = plan.setdefault("proyecto", {})
    dur = (d.get("proyecto") or {}).get("duracion")
    if dur is not None:
        pr["duracion"] = dur
    else:
        pr.pop("duracion", None)


def _ids_sec(plan) -> set:
    return {_sec_activa(plan)["id"]} | {s.get("id") for s in plan.get("secuencias") or [] if isinstance(s, dict)}


def op_secuencia_nueva(plan, op, ctx, info):
    """Crea una secuencia: vacía (5 s en negro), o copia de la activa (`duplicar`). Con `activar`, pasa a la raíz."""
    ids = _ids_sec(plan)
    nombre = (op.get("nombre") or "").strip() or f"Secuencia {len(ids) + 1}"
    sid = op.get("id") or "sec"
    if sid in ids:
        sid = _O()._id_unico(ids, sid)
    if op.get("duplicar"):
        cuerpo = copy.deepcopy({k: plan[k] for k in CLAVES_SEC if k in plan})
    else:
        cuerpo = {"timeline": [{"id": "g1", "tomas": [{"negro": True, "dur": float(op.get("dur", 5.0))}]}]}
    nueva = {"id": sid, "nombre": nombre, **cuerpo}
    plan.setdefault("secuencias", []).append(nueva)
    if op.get("activar", True):
        op_secuencia_activar(plan, {"id": sid}, ctx, info)
    info["secuencia"] = sid
    info["desc"] = f"secuencia nueva: {nombre}"


def op_secuencia_activar(plan, op, ctx, info):
    sid = op["id"]
    act = _sec_activa(plan)
    if sid == act["id"]:
        info["desc"] = "secuencia (sin cambio)"
        return
    secs = plan.setdefault("secuencias", [])
    j = next((i for i, s in enumerate(secs) if isinstance(s, dict) and s.get("id") == sid), None)
    if j is None:
        raise _err(f"No existe la secuencia '{sid}'")
    destino = secs.pop(j)
    guardada = {"id": act["id"], "nombre": act["nombre"], **_extraer(plan)}
    secs.insert(j, guardada)
    _poner(plan, destino)
    plan["secuencia"] = {"id": destino["id"], "nombre": destino.get("nombre") or destino["id"]}
    if not plan.get("secuencias"):
        plan.pop("secuencias", None)
    info["sel"] = None
    info["desc"] = f"abrir secuencia {plan['secuencia']['nombre']}"


def op_secuencia_renombrar(plan, op, ctx, info):
    nombre = (op.get("nombre") or "").strip()
    if not nombre:
        raise _err("Escribe un nombre")
    if op["id"] == _sec_activa(plan)["id"]:
        plan["secuencia"] = {**_sec_activa(plan), "nombre": nombre}
    else:
        s = next((s for s in plan.get("secuencias") or [] if s.get("id") == op["id"]), None)
        if not s:
            raise _err("No existe esa secuencia")
        s["nombre"] = nombre
    info["desc"] = f"renombrar secuencia: {nombre}"


def op_secuencia_borrar(plan, op, ctx, info):
    if op["id"] == _sec_activa(plan)["id"]:
        raise _err("No se puede borrar la secuencia abierta: cambia a otra pestaña primero")
    secs = plan.get("secuencias") or []
    antes = len(secs)
    plan["secuencias"] = [s for s in secs if s.get("id") != op["id"]]
    if len(plan["secuencias"]) == antes:
        raise _err("No existe esa secuencia")
    usos = [c for c in plan.get("clips") or [] if c.get("secuencia") == op["id"]]
    if usos:
        raise _err("Esa secuencia está anidada en esta línea de tiempo: borra primero sus clips")
    if not plan["secuencias"]:
        plan.pop("secuencias")
    info["desc"] = "borrar secuencia"


def duracion_secuencia(plan, sid: str) -> float | None:
    s = next((s for s in plan.get("secuencias") or [] if isinstance(s, dict) and s.get("id") == sid), None)
    if not s:
        return None
    tmp = {"musica": s.get("musica") or plan.get("musica") or {}, "timeline": s.get("timeline") or []}
    return M.total(tmp)


def op_secuencia_anidar(plan, op, ctx, info):
    """Anida otra secuencia como clip (precomp) en el cabezal, en la pista V indicada (2 = V3...)."""
    sid = op["id"]
    if sid == _sec_activa(plan)["id"]:
        raise _err("Una secuencia no se puede anidar dentro de sí misma")
    d = duracion_secuencia(plan, sid)
    if not d:
        raise _err("No existe esa secuencia o está vacía")
    sub = {"secuencia": sid, "inicio": 0.0, "dur": r3(d), "t": op.get("t", 0), "modo": op.get("modo", "sobrescribir"),
           "destino_v": max(1, int(op.get("pista", 1))), "destino_a": op.get("destino_a"),
           "audio": op.get("audio", True)}
    op_clip_colocar(plan, sub, ctx, info)
    info["desc"] = "anidar secuencia"


# ====================================================================== área de trabajo y estabilizar
def op_area_trabajo(plan, op, ctx, info):
    """Barra de área de trabajo: {desde, hasta} o {quitar: true}."""
    if op.get("quitar"):
        plan.pop("area_trabajo", None)
        info["desc"] = "quitar área de trabajo"
        return
    a, b = sorted((max(0.0, float(op["desde"])), max(0.0, float(op["hasta"]))))
    if b - a < DUR_MIN:
        raise _err("El área de trabajo es demasiado corta")
    plan["area_trabajo"] = {"desde": r3(a), "hasta": r3(b)}
    info["desc"] = "área de trabajo"


def op_estabilizado_aplicar(plan, op, ctx, info):
    """Cambia la fuente de una toma (V1) o de un clip por su versión estabilizada (el tramo empieza en 0 s)."""
    O = _O()
    alias = O._alias_para(plan, op["ruta"], "video")
    d = op["destino"]
    if d.get("tipo") == "toma":
        t = O._toma_mut(plan, d["g"], d["k"])
        t["fuente"], t["inicio"] = alias, 0.0
        info["sel"] = {"tipo": "toma", "g": d["g"], "k": d["k"]}
    else:
        c = (plan.get("clips") or [])[d["i"]]
        orig = {"fuente": c.get("fuente"), "inicio": c.get("inicio", 0)}
        c["fuente"], c["inicio"] = alias, 0.0
        c["estabilizado"] = orig
        info["sel"] = {"tipo": "clips", "i": d["i"]}
    info["desc"] = "estabilizar clip"


OPS = {k[3:]: v for k, v in globals().items() if k.startswith("op_") and callable(v)}
