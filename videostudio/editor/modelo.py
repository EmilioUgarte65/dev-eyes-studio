# -*- coding: utf-8 -*-
"""Vista calculada del plan para el editor de línea de tiempo.

Trabaja sobre el plan CRUDO (dict tal como está en plan.json) de forma genérica y tolerante: no exige que el
plan sea válido, así el editor puede mostrarlo incluso a media edición. Las claves que no conoce se conservan.

Direccionamiento de tomas: (g, k) = índice del grupo y posición "plana" de la toma dentro del grupo (las
series cuentan una posición por elemento). `localizar(plan, g, k)` lo traduce a (ti, si) del JSON.
"""
from __future__ import annotations

import copy

SFX_DUR = {"boom": 1.8, "golpe": 0.5, "hit": 0.5, "riser": 2.0, "whoosh": 0.45}
DUR_MIN = 1 / 30   # duración mínima de una toma o un overlay (1 cuadro a 30 fps)


def r3(x: float) -> float:
    return round(float(x) + 0.0, 3)


# ====================================================================== música / beats
def seg_beat(plan: dict) -> float | None:
    bpm = (plan.get("musica") or {}).get("bpm")
    return 60.0 / float(bpm) if bpm else None


def seg_compas(plan: dict) -> float | None:
    sb = seg_beat(plan)
    return sb * (plan.get("musica") or {}).get("beats_por_compas", 4) if sb else None


def tramos_musica(plan: dict) -> list[dict]:
    """Tramos de música en segundos: [{i, fuente, a, b, en, fin, vol, crossfade, etiqueta, en_compases}]."""
    m = plan.get("musica") or {}
    sc = seg_compas(plan)
    pb = float(m.get("primer_beat", 0.0))
    out = []
    for i, t in enumerate(m.get("tramos") or []):
        def seg(ks, kc):
            if ks in t:
                return float(t[ks])
            if kc in t and sc:
                return pb + float(t[kc]) * sc
            return 0.0
        a, b = seg("desde", "compas_desde"), seg("hasta", "compas_hasta")
        if "en" in t:
            en = float(t["en"])
        elif "en_compas" in t and sc:
            en = float(t["en_compas"]) * sc
        else:
            en = 0.0
        out.append(dict(i=i, fuente=t.get("fuente", m.get("fuente")), a=r3(a), b=r3(b), en=r3(en),
                        fin=r3(en + max(0.0, b - a)), vol=t.get("volumen", m.get("volumen", 1.0)),
                        crossfade=t.get("crossfade", 0.0), etiqueta=t.get("etiqueta", ""),
                        fade_in=t.get("fade_in", 0.008), fade_out=t.get("fade_out", 0.012),
                        en_compases=any(k in t for k in ("compas_desde", "compas_hasta", "en_compas"))))
    return out


def beats(plan: dict, total: float) -> tuple[list, float | None, int]:
    """Rejilla de beats de SALIDA [(t, es_compas)] (mismo criterio que efectos.integracion.rejilla_beats:
    los beats siguen a cada tramo de música en su posición de salida)."""
    m = plan.get("musica") or {}
    bpc = int(m.get("beats_por_compas", 4) or 4)
    ritmo = plan.get("ritmo") or {}
    if ritmo.get("beats"):
        bs = sorted(float(b) + ritmo.get("desfase", 0.0) for b in ritmo["beats"])
        return [(r3(b), i % bpc == 0) for i, b in enumerate(bs) if 0 <= b <= total], None, bpc
    spb = seg_beat(plan)
    if not spb:
        return [], None, bpc
    pb = float(m.get("primer_beat", 0.0)) + ritmo.get("desfase", 0.0)
    out = {}
    for tr in tramos_musica(plan):
        k = int(max(0, (tr["a"] - pb) // spb))
        while True:
            tb = pb + k * spb
            if tb >= tr["b"] - 1e-6:
                break
            if tb >= tr["a"] - 1e-6:
                ts = tr["en"] + tb - tr["a"]
                if 0 <= ts <= total + 1e-6:
                    out[round(ts, 2)] = (r3(ts), k % bpc == 0)
            k += 1
    if not out:
        t, k = pb % spb, 0
        while t <= total + 1e-6:
            out[round(t, 2)] = (r3(t), k % bpc == 0)
            t += spb
            k += 1
    return sorted(out.values()), spb, bpc


# ====================================================================== tomas
def dur_toma(t: dict, plan: dict) -> float:
    if "dur" in t:
        return float(t["dur"])
    sb = seg_beat(plan)
    return float(t.get("beats", 0)) * (sb or 0.5)


def consumo_fuente(t: dict, d: float | None = None, plan: dict | None = None) -> float:
    """Segundos de FUENTE que consume la toma (o sus primeros `d` segundos de salida)."""
    if d is None:
        d = dur_toma(t, plan or {})
    if t.get("congelar") or t.get("negro"):
        return 0.0
    r = t.get("rampa")
    if r:
        tc = min(d, float(r["cambio"]))
        return float(r["v1"]) * tc + float(r["v2"]) * max(0.0, d - tc)
    return d * float(t.get("velocidad", 1.0))


def elemento_serie(t: dict, si: int) -> dict:
    comun = {k: copy.deepcopy(v) for k, v in t.items() if k != "serie"}
    it = t["serie"][si]
    a, ini = (it[0], it[1]) if isinstance(it, list) else (it["fuente"], it["inicio"])
    return {**comun, "fuente": a, "inicio": ini}


def tomas_planas(plan: dict, gi: int) -> list[tuple[int, int | None, dict]]:
    """[(ti, si, toma_efectiva)] del grupo gi, con las series expandidas."""
    out = []
    g = plan["timeline"][gi]
    for ti, t in enumerate(g.get("tomas") or []):
        if "serie" in t:
            for si in range(len(t["serie"])):
                out.append((ti, si, elemento_serie(t, si)))
        else:
            out.append((ti, None, t))
    return out


def localizar(plan: dict, g: int, k: int) -> tuple[int, int | None]:
    planas = tomas_planas(plan, g)
    if not 0 <= k < len(planas):
        raise IndexError(f"No existe la toma {k} del grupo {g}")
    ti, si, _ = planas[k]
    return ti, si


def total(plan: dict) -> float:
    return r3(sum(dur_toma(t, plan) for gi in range(len(plan.get("timeline") or []))
                  for _, _, t in tomas_planas(plan, gi)))


def transicion(g: dict):
    tr = g.get("transicion")
    if isinstance(tr, str):
        return {"tipo": tr, "dur": 0.4}
    if isinstance(tr, dict):
        return {"tipo": tr.get("tipo"), "dur": float(tr.get("dur", 0.4))}
    return None


def nombre_efecto(e) -> str:
    if isinstance(e, str):
        return e
    if isinstance(e, dict):
        return e.get("efecto") or e.get("preset") or "?"
    return "?"


def mapa_tiempo(plan: dict) -> list[dict]:
    """Lista plana de tomas con su intervalo de salida: [{g, k, ti, si, t0, t1, toma}]."""
    out, t = [], 0.0
    for gi in range(len(plan.get("timeline") or [])):
        for k, (ti, si, tt) in enumerate(tomas_planas(plan, gi)):
            d = dur_toma(tt, plan)
            out.append(dict(g=gi, k=k, ti=ti, si=si, t0=t, t1=t + d, toma=tt))
            t += d
    return out


def toma_en(plan: dict, t: float) -> dict | None:
    m = mapa_tiempo(plan)
    for x in m:
        if x["t0"] - 1e-6 <= t < x["t1"] - 1e-6:
            return x
    return m[-1] if m and t >= m[-1]["t0"] else None


def tiempo_fuente(toma: dict, dt: float) -> float:
    """Segundo de la fuente que se ve `dt` segundos después del corte."""
    return float(toma.get("inicio", 0.0)) + consumo_fuente(toma, max(0.0, dt))


# ====================================================================== overlays y listas con tiempo
def etiqueta_overlay(o: dict) -> str:
    if "texto" in o:
        return str(o["texto"])
    if "imagen" in o:
        return f"🖼 {o['imagen']}"
    if "resplandor" in o:
        return "✦ resplandor"
    if "escena" in o:
        esc = o["escena"]
        if isinstance(esc, dict):
            n = len(esc.get("actores") or [])
            nom = esc.get("nombre") or o.get("nombre")
            return f"✨ {nom or 'Escena'} ({n} actor{'es' if n != 1 else ''})"
        return f"✨ Escena ({str(esc).replace(chr(92), '/').rsplit('/', 1)[-1]})"
    return "?"


def t_out(o: dict, tot: float) -> float:
    v = o.get("t_out", "fin")
    return tot if v == "fin" or not isinstance(v, (int, float)) else float(v)


def dimensiones(plan: dict) -> dict:
    pr = plan.get("proyecto") or {}
    W, H = int(pr.get("ancho", 1920)), int(pr.get("alto", 1080))
    lb = pr.get("letterbox")
    VH = int(lb["alto_imagen"]) if isinstance(lb, dict) and lb.get("alto_imagen") else H
    return dict(W=W, H=H, VW=W, VH=min(VH, H), pad_y=(H - min(VH, H)) // 2, fps=int(pr.get("fps", 30)))


def posiciones(plan: dict) -> dict:
    d = dimensiones(plan)
    W, H, VH, pad = d["W"], d["H"], d["VH"], d["pad_y"]
    try:   # mismas posiciones que el motor (vertical/cuadrado: dentro del área segura de la plataforma)
        from videostudio.engine.formatos import posiciones as _pos_formato
        pos = dict(_pos_formato(W, H, VH, pad, (plan.get("proyecto") or {}).get("plataforma")))
    except Exception:
        pos = {"centro": H / 2, "arriba": H * 0.15, "abajo": H * 0.85, "tercio_inferior": H * 0.8}
        if pad > 0:
            pos["barra_superior"] = pad / 2
            pos["barra_inferior"] = (pad + VH + H) / 2
        else:
            pos["barra_superior"] = H * 0.07
            pos["barra_inferior"] = H * 0.9
    pos.update((plan.get("proyecto") or {}).get("posiciones") or {})
    return pos


def camara(tt: dict) -> list:
    """[z0, z1, [px0, px1], [py0, py1]] de una toma (preset de movimiento + zoom/pan explícitos), como el motor."""
    k = float(tt.get("intensidad", 1.0))
    z, px, py = (1.0, 1.0), (0.0, 0.0), (0.0, 0.0)
    mov = tt.get("movimiento", "fijo")
    if mov == "push":
        z = (1.02, round(1.02 + 0.13 * k, 4))
    elif mov == "pull":
        z = (round(1.02 + 0.13 * k, 4), 1.02)
    elif mov in ("pan_izq", "pan_der", "pan_arriba", "pan_abajo"):
        zz = round(1.0 + 0.12 * k, 4)
        z = (zz, zz)
        a = 0.7
        px = {"pan_der": (-a, a), "pan_izq": (a, -a)}.get(mov, px)
        py = {"pan_abajo": (-a, a), "pan_arriba": (a, -a)}.get(mov, py)
    if isinstance(tt.get("zoom"), list):
        z = tuple(tt["zoom"])
    if isinstance(tt.get("pan_x"), list):
        px = tuple(tt["pan_x"])
    if isinstance(tt.get("pan_y"), list):
        py = tuple(tt["pan_y"])
    return [max(1.0, float(z[0])), max(1.0, float(z[1])), [float(px[0]), float(px[1])], [float(py[0]), float(py[1])]]


def vista(plan: dict) -> dict:
    """Todo lo que la línea de tiempo necesita dibujar, ya en segundos de salida."""
    tot = total(plan)
    dims = dimensiones(plan)
    bs, spb, bpc = beats(plan, tot)
    m = plan.get("musica") or {}
    grupos, t = [], 0.0
    voz = plan.get("voz")
    for gi, g in enumerate(plan.get("timeline") or []):
        tomas, t0g = [], t
        planas = tomas_planas(plan, gi)
        for k, (ti, si, tt) in enumerate(planas):
            d = dur_toma(tt, plan)
            tomas.append(dict(
                g=gi, k=k, ti=ti, si=si, serie_n=len(g["tomas"][ti]["serie"]) if si is not None else 0,
                t0=r3(t), dur=r3(d), fuente=tt.get("fuente"), inicio=tt.get("inicio"), negro=bool(tt.get("negro")),
                velocidad=tt.get("velocidad", 1.0), rampa=tt.get("rampa"), beats=tt.get("beats"),
                consumo=r3(consumo_fuente(tt, d)), movimiento=tt.get("movimiento"), zoom=tt.get("zoom"),
                shake=tt.get("shake", 0), efectos=[nombre_efecto(e) for e in tt.get("efectos") or []],
                cam=camara(tt), keyframes=tt.get("keyframes") or [], congelar=bool(tt.get("congelar")),
                desenfoque=tt.get("desenfoque") or 0, oscurecer=tt.get("oscurecer") or 0,
                voz=(voz is not None and tt.get("voz", True) is not False and not tt.get("negro"))))
            t += d
        grupos.append(dict(g=gi, id=g.get("id", f"g{gi}"), etiqueta=g.get("etiqueta", ""), t0=r3(t0g),
                           dur=r3(t - t0g), transicion=transicion(g) if gi > 0 else None,
                           efectos=[nombre_efecto(e) for e in g.get("efectos") or []], tomas=tomas))
        if g.get("efectos"):
            for x in tomas:
                x["fx_grupo"] = True
    overlays = []
    for i, o in enumerate(plan.get("overlays") or []):
        tipo = next((k for k in ("texto", "imagen", "resplandor", "escena") if k in o), "?")
        overlays.append(dict(i=i, id=o.get("id"), auto=str(o.get("id", "")).startswith("auto_"), tipo=tipo,
                             etiqueta=etiqueta_overlay(o), t_in=r3(o.get("t_in", 0)),
                             t_out=r3(t_out(o, tot)), anim=o.get("anim", "fade"), estilo=o.get("estilo"),
                             fin=o.get("t_out") == "fin" or "t_out" not in o, pista=int(o.get("pista", 1) or 1),
                             escala=o.get("escala", 1.0), opacidad=o.get("opacidad", 1.0),
                             rotacion=o.get("rotacion", 0.0), keyframes=o.get("keyframes") or []))
    efectos = []
    for i, e in enumerate(plan.get("efectos") or []):
        d = e if isinstance(e, dict) else {}
        a = d.get("desde", d.get("t", 0.0)) or 0.0
        b = d.get("hasta")
        if b is None:
            b = tot if "desde" in d or "t" not in d else float(a) + 0.5
        efectos.append(dict(i=i, nombre=nombre_efecto(e), preset="preset" in d, desde=r3(a), hasta=r3(b),
                            todo="desde" not in d and "hasta" not in d and "t" not in d))
    flashes = []
    for i, f in enumerate(plan.get("flashes") or []):
        if "t" in f:
            flashes.append(dict(i=i, desde=r3(f["t"]), hasta=r3(f["t"] + f.get("dur", 0.13)), serie=False))
        else:
            flashes.append(dict(i=i, desde=r3(f.get("desde", 0)), hasta=r3(f.get("hasta", tot)), serie=True,
                                cada=f.get("cada")))
    sfx = []
    for i, s in enumerate(plan.get("sfx") or []):
        tipo = s.get("tipo") or ("archivo" if s.get("archivo") else "?")
        tt = float(s.get("t", 0))
        # los sfx con archivo propio (blips y efectos 8-bit de las escenas) toman su duración real en editor_api
        sfx.append(dict(i=i, tipo=tipo, t=r3(tt), dur=SFX_DUR.get(tipo, 0.5), volumen=s.get("volumen", 0.8),
                        archivo=s.get("archivo"),
                        nombre=str(s.get("archivo") or "").replace("\\", "/").rsplit("/", 1)[-1].rsplit(".", 1)[0] or None))
    vz = None
    if voz is not None:
        vz = dict(sincronizada=voz.get("sincronizada", True) is not False,
                  continua=[dict(i=i, fuente=c.get("fuente"), desde=c.get("desde", 0), hasta=c.get("hasta", 0),
                                 volumen=c.get("volumen", 1.0), fundido=c.get("fundido", 0.05),
                                 en=r3(c.get("en", 0)), fin=r3(c.get("en", 0) + c.get("hasta", 0) - c.get("desde", 0)))
                            for i, c in enumerate(voz.get("continua") or [])])
    duracion = (plan.get("proyecto") or {}).get("duracion")
    return dict(total=tot, duracion=duracion, **dims, bpm=m.get("bpm"), spb=spb, bpc=bpc, **vista_pistas(plan),
                primer_beat=m.get("primer_beat"), beats=bs, grupos=grupos, overlays=overlays, efectos=efectos,
                flashes=flashes, musica=tramos_musica(plan), sfx=sfx, voz=vz, posiciones=posiciones(plan),
                look=(plan.get("proyecto") or {}).get("look") or {},
                fundidos=[(plan.get("proyecto") or {}).get("fundido_entrada", 0.3),
                          (plan.get("proyecto") or {}).get("fundido_salida", 1.3)])


# ====================================================================== pistas libres, marcadores y secuencias
def vista_clip(i: int, c: dict) -> dict:
    tipo = c.get("tipo") or "video"
    en, d = float(c.get("en", 0)), float(c.get("dur", 0))
    return dict(i=i, id=c.get("id"), tipo=tipo, pista=int(c.get("pista", 1) or 1), fuente=c.get("fuente"),
                secuencia=c.get("secuencia"), inicio=float(c.get("inicio", 0) or 0), en=r3(en), dur=r3(d),
                a=r3(en), b=r3(en + d), velocidad=c.get("velocidad", 1.0), enlace=c.get("enlace"),
                opacidad=c.get("opacidad", 1.0), fusion=c.get("fusion") or "normal", escala=c.get("escala", 1.0),
                x=c.get("x", 0), y=c.get("y", 0), rotacion=c.get("rotacion", 0), mascaras=c.get("mascaras") or [],
                mate=c.get("mate"), ajuste=c.get("ajuste"), volumen=c.get("volumen", 1.0),
                volumen_kf=c.get("volumen_kf") or [], opacidad_kf=c.get("opacidad_kf") or [],
                fade_in=c.get("fade_in", 0), fade_out=c.get("fade_out", 0), etiqueta=c.get("etiqueta", ""),
                deshabilitado=bool(c.get("deshabilitado")), rol=c.get("rol"),
                audio=tipo == "audio", visual=tipo in ("video", "imagen", "secuencia", "ajuste"))


def vista_pistas(plan: dict) -> dict:
    clips = [vista_clip(i, c) for i, c in enumerate(plan.get("clips") or []) if isinstance(c, dict)]
    marc = []
    for i, m in enumerate(plan.get("marcadores") or []):
        if isinstance(m, dict) and "t" in m:
            marc.append(dict(i=i, t=r3(m["t"]), dur=m.get("dur", 0), nombre=m.get("nombre", ""),
                             color=m.get("color") or "#3DD68C", nota=m.get("nota", "")))
    sec = plan.get("secuencia") or {}
    secs = [dict(id=sec.get("id") or "principal", nombre=sec.get("nombre") or "Secuencia principal", activa=True)]
    for s in plan.get("secuencias") or []:
        if isinstance(s, dict) and s.get("id"):
            secs.append(dict(id=s["id"], nombre=s.get("nombre") or s["id"], activa=False))
    area = plan.get("area_trabajo") or None
    return dict(clips=clips, marcadores=marc, secuencias=secs, area_trabajo=area,
                pistas_audio=max([c["pista"] for c in clips if c["audio"]] or [0]),
                pistas_video=max([c["pista"] for c in clips if c["visual"]] or [0]))
