# -*- coding: utf-8 -*-
"""Bus «evento visual → sonido»: junta todo lo que pasa en la imagen y le da su sonido (regla del usuario: cada acción
con su sonido), desamontona y quita del final lo que suena a campanita, fanfarria o latido.

Fuentes de eventos (todas en segundos de SALIDA):
- `cues` del plan (resueltos por F; los de `t`, `toma` y `accion` se resuelven aquí si F todavía no los da),
- `graficos` (los `eventos_sonido` del elemento del Taller, `sonido: "auto"|false|ref`, o un sonido por defecto según
  el elemento), piezas del Taller (`expandir_pieza(...)["sonidos"]`),
- `luz.eventos` (flash, leak, rgb…; `pulso` y `vineta` NO suenan: nada que parezca latido),
- cámara de G en `toma.cuadro.camara` (`whip`, `tilt`, `golpes`),
- acciones de A2 (`<video>.eventos.json` junto a cada fuente: click, escribir, trazo, arrastrar, scroll, navegar, aparece),
- `sfx` clásico del plan y `audio_pro.sfx.eventos` (lista manual, manda sobre todo).

Formato de salida `deveyes-eventos-sonido/1` (como `sfx_v2.json` de la entrevista):
    [{"t": 0.24, "tipo": "golpe", "fuerza": 3, "origen": "cues:c_gancho", "sonido": "musica_original:impacto",
      "gan_db": 0.0, "pan": 0.0, "prioridad": 3}]
`t` es el ANCLA (el instante del evento); el archivo empieza en `t - ancla` (whoosh: su centro; riser: su final).

    from videostudio.audio_pro.eventos import recolectar, a_sonidos, desamontonar, limpiar_final
"""
from __future__ import annotations

import json
import os
import re

FORMATO = "deveyes-eventos-sonido/1"
FUERZA_DB = {1: -5.0, 2: 0.0, 3: 3.0}
PRIORIDAD = {"manual": 4, "cues": 3, "graficos": 2, "acciones": 2, "clasico": 2, "pieza": 2, "camara": 1, "luz": 1}
MO = "musica_original:"

# tipo de evento → [(sonido, dt respecto al ancla, dB base, params)] (≤ 2 sonidos por evento: no amontonar)
RECETAS = {
    "golpe": {3: [("impacto", 0.0, 0.0, {})], 2: [("golpe", 0.0, -2.0, {})], 1: [("golpe", 0.0, -4.0, {})]},
    "remate": {3: [("impacto", 0.0, 0.0, {})], 2: [("golpe", 0.0, -1.0, {})], 1: [("pop", 0.0, -3.0, {})]},
    "titulo": {0: [("golpe", 0.0, -2.0, {}), ("whoosh", -0.12, -9.0, {"dur": 0.3})]},
    "slam": {0: [("golpe", 0.0, -1.0, {}), ("whoosh", -0.12, -8.0, {"dur": 0.3})]},
    "pregunta": {0: [("swish", 0.0, -5.0, {}), ("pop", 0.0, -6.0, {})]},
    "whip": {0: [("whoosh", 0.0, -2.0, {"dur": 0.3})]},
    "tilt": {0: [("whoosh", 0.0, -9.0, {"dur": 0.35})]},
    "zoom": {0: [("swish", 0.0, -10.0, {"dur": 0.3, "ataque": 0.2})]},
    "corte": {3: [("golpe", 0.0, -3.0, {})], 0: [("whoosh", -0.05, -10.0, {"dur": 0.3})]},
    "click": {0: [("clic_ui", 0.0, -4.0, {})]},
    "clic": {0: [("clic_ui", 0.0, -4.0, {})]},
    "escribir": {0: [("clic_ui", 0.0, -9.0, {"f": 3200.0})]},
    "trazo": {0: [("swish", 0.0, -5.0, {})]},
    "arrastrar": {0: [("swish", 0.0, -6.0, {"dur": 0.6, "ataque": 0.45})]},
    "scroll": {0: [("whoosh", 0.0, -12.0, {"dur": 0.3})]},
    "navegar": {0: [("whoosh", 0.0, -7.0, {"dur": 0.4})]},
    "aparece": {0: [("pop", 0.0, -4.0, {})]},
    "pop": {0: [("pop", 0.0, -3.0, {})]},
    "sticker": {0: [("pop", 0.0, -1.0, {}), ("whoosh", -0.1, -9.0, {"dur": 0.3})]},
    "freeze": {0: [("golpe", 0.0, -3.0, {}), ("platillo_reves", 0.0, -10.0, {"dur": 0.5})]},
    "texto_detras": {0: [("golpe", 0.0, -1.0, {}), ("platillo_reves", 0.0, -8.0, {"dur": 0.6})]},
    "logo": {0: [("impacto", 0.0, 0.0, {}), ("cristal", 0.05, -12.0, {})]},
    "cierre": {0: [("impacto", 0.0, 0.0, {})]},
    "confeti": {0: [("confeti", 0.0, -3.0, {})]},
    "monedas": {0: [("cristal", 0.0, -4.0, {}), ("pop", 0.0, -8.0, {})]},
    "brillo": {0: [("cristal", 0.0, -9.0, {})]},
    "glitch": {0: [("glitch", 0.0, -5.0, {})]},
    "riser": {0: [("riser", 0.0, -4.0, {"dur": 1.0})]},
    "subida": {0: [("riser", 0.0, -4.0, {"dur": 1.0})]},
    "notificacion": {0: [("notificacion", 0.0, -6.0, {}), ("clic_ui", 0.0, -10.0, {})]},
    "exito": {0: [("check", 0.0, -3.0, {})]},
    "check": {0: [("check", 0.0, -3.0, {})]},
    "tick": {0: [("clic_ui", 0.0, -10.0, {})]},
    "whoosh": {0: [("whoosh", 0.0, -5.0, {})]},
    "boom": {0: [("boom", 0.0, -3.0, {})]},
}
ALIAS_TIPO = {"impacto": "golpe", "hit": "golpe", "punch": "golpe", "golpe_titulo": "slam", "titulo_slam": "slam",
              "snap_zoom": "zoom", "push": "zoom", "whip_pan": "whip", "telefono_entra": "whoosh",
              "telefono_sale": "whoosh", "logro": "exito", "racha": "golpe", "riser_hacia": "riser", "flash": "flash",
              "destello": "brillo", "shimmer": "brillo", "chispas": "brillo", "estrellas": "brillo", "ui": "click",
              "contador": "tick", "moneda": "monedas", "teclear": "escribir", "dibujar": "trazo"}
# efectos de luz → sonido (pulso y viñeta NO suenan: nada que parezca latido)
LUZ = {"flash": [("whoosh", 0.0, -12.0, {"dur": 0.25})], "leak": [("cristal", 0.02, -13.0, {})],
       "flare": [("cristal", 0.02, -12.0, {})], "rayos": [("cristal", 0.05, -13.0, {})],
       "bloom": [("cristal", 0.02, -14.0, {})], "rgb": [("glitch", 0.0, -7.0, {})],
       "quemado": [("glitch", 0.0, -9.0, {"bits": 4})], "pulso": [], "vineta": []}
# sonido por defecto de un gráfico del Taller sin `eventos_sonido`, por palabras en su id (karaoke y fondos: mudos)
POR_ELEMENTO = (("karaoke", None), ("fondo", None), ("subtitulo", None), ("slam", "slam"), ("logo", "logo"),
                ("confeti", "confeti"), ("moneda", "monedas"), ("destello", "brillo"), ("brillo", "brillo"),
                ("lineas_velocidad", "whoosh"), ("velocidad", "whoosh"), ("notificacion", "click"),
                ("telefono", "whoosh"), ("contador", "tick"), ("pregunta", "pregunta"), ("titulo", "titulo"),
                ("pop", "pop"), ("texto", "pop"), ("sticker", "sticker"))
FAMILIA = {"whoosh": "aire", "swish": "aire", "golpe": "golpe", "impacto": "golpe", "boom": "golpe",
           "pop": "pop", "clic_ui": "clic", "riser": "subida", "platillo_reves": "subida", "caida": "subida",
           "glitch": "glitch", "cristal": "brillo", "confeti": "brillo", "notificacion": "ui", "exito": "ui",
           "check": "ui", "moneda": "brillo", "brillo": "brillo"}
PESADAS = {"golpe"}


# ====================================================================== tiempos de las tomas
def colocaciones(plan) -> list[dict]:
    """[{gi, k, ref, src, ss, vel, t, d, negro, congelar, rampa, voz}] (la misma aritmética que el motor)."""
    from ..voz.mapeo import colocaciones as _col
    col = _col(plan)
    raw_tl = (plan.raw or {}).get("timeline") or []
    out = []
    j = 0
    for gi, g in enumerate(plan.grupos):
        crudas = raw_tl[gi].get("tomas", []) if gi < len(raw_tl) and isinstance(raw_tl[gi], dict) else []
        sin_serie = len(crudas) == len(g.tomas) and not any(isinstance(t, dict) and "serie" in t for t in crudas)
        for k, sh in enumerate(g.tomas):
            c = dict(col[j])
            cuadro = getattr(sh, "cuadro", None)
            if cuadro is None and sin_serie and isinstance(crudas[k], dict):
                cuadro = crudas[k].get("cuadro")    # antes de que N agregue Toma.cuadro
            c.update(gi=gi, k=k, id=f"g{gi}.t{k}", cuadro=cuadro)
            out.append(c)
            j += 1
    return out


def _alias_de_ruta(plan) -> dict:
    """{ruta_normalizada: alias} de `plan.raw.fuentes`."""
    from ..engine.audio import _ruta_alias
    out = {}
    for a in (plan.raw.get("fuentes") or {}):
        try:
            out[_ruta_alias(plan, a)] = a
        except Exception:  # noqa: BLE001 - fuente rara: no tiene alias útil
            continue
    return out


def _toma_por_id(col: list, ref: str) -> dict | None:
    for c in col:
        if c["id"] == ref or c.get("ref") == ref:
            return c
    m = re.match(r"^g(\d+)\.t(\d+)$", str(ref or ""))
    if m:
        gi, k = int(m.group(1)), int(m.group(2))
        for c in col:
            if c["gi"] == gi and c["k"] == k:
                return c
    return None


# ====================================================================== línea y cues
def linea_de(plan, ctx=None):
    """Línea de salida de F (objeto o dict) o None. Busca primero en `ctx`, luego `edicion.linea_salida`, luego
    `<proyecto>/ia/linea.json`."""
    if isinstance(ctx, dict) and ctx.get("linea") is not None:
        return ctx["linea"]
    if ctx is not None and getattr(ctx, "linea", None) is not None:
        return ctx.linea
    try:
        from .. import edicion
        ln = edicion.linea_salida(plan.raw, plan.base_dir)
        if ln is not None and palabras_de(ln):
            return ln
    except Exception:  # noqa: BLE001 - F ausente o con error: se sigue sin línea
        pass
    ruta = os.path.join(plan.base_dir, "ia", "linea.json")
    if os.path.isfile(ruta):
        try:
            with open(ruta, encoding="utf-8") as fh:
                d = json.load(fh)
            if isinstance(d, dict) and d.get("palabras"):
                return d
        except (OSError, ValueError):
            pass
    return None


def palabras_de(linea) -> list[dict]:
    if linea is None:
        return []
    p = linea.get("palabras") if isinstance(linea, dict) else getattr(linea, "palabras", None)
    out = []
    for w in p or []:
        try:
            out.append({"k": w.get("k", len(out)), "p": w.get("p", ""), "t0": float(w["t0"]), "t1": float(w["t1"]),
                        "medio": w.get("medio"), "i": w.get("i"), "hablante": w.get("hablante"),
                        "toma": w.get("toma")})
        except (KeyError, TypeError, ValueError):
            continue
    return out


def _eventos_accion(ruta_video: str) -> list[dict]:
    """`<video>.eventos.json` de A2 (tiempo y px de la grabación). El `texto` es dato no confiable: solo se usa su largo."""
    base, _ = os.path.splitext(ruta_video)
    ruta = base + ".eventos.json"
    if not os.path.isfile(ruta):
        return []
    try:
        with open(ruta, encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        return []
    if isinstance(d, dict):
        d = d.get("eventos") or []
    out = []
    for e in d if isinstance(d, list) else []:
        if isinstance(e, dict) and isinstance(e.get("t"), (int, float)):
            out.append(e)
    return out


def _wh_video(ruta: str) -> tuple[int, int] | None:
    try:
        from ..engine import ffmpeg as ff
        for s in ff.probe_cache(ruta).get("streams", []):
            if s.get("codec_type") == "video":
                return int(s["width"]), int(s["height"])
    except Exception:  # noqa: BLE001
        return None
    return None


def acciones_en_salida(plan, col: list) -> list[dict]:
    """Eventos de A2 de todas las tomas, llevados a tiempo de salida: [{t, tipo, x (0..1), medio, i, n_texto}]."""
    out = []
    alias = _alias_de_ruta(plan)
    cache_ev: dict = {}
    for c in col:
        if not c["src"] or c["negro"] or c["congelar"]:
            continue
        if c["src"] not in cache_ev:
            cache_ev[c["src"]] = (_eventos_accion(c["src"]), _wh_video(c["src"]))
        evs, wh = cache_ev[c["src"]]
        a0, a1 = c["ss"], c["ss"] + c["d"] * c["vel"]
        for i, e in enumerate(evs):
            ts = float(e["t"])
            if not (a0 - 1e-6 <= ts < a1):
                continue
            x = None
            caja = e.get("caja")
            if isinstance(caja, (list, tuple)) and len(caja) == 4 and wh:
                try:
                    x = (float(caja[0]) + float(caja[2]) / 2) / wh[0]
                except (TypeError, ValueError):
                    x = None
            texto = e.get("texto")
            out.append({"t": c["t"] + (ts - a0) / c["vel"], "tipo": str(e.get("tipo", "aparece")), "x": x,
                        "medio": alias.get(c["src"]), "i": i, "n_texto": len(texto) if isinstance(texto, str) else 0})
    return out


def resolver_cues(plan, linea, col: list, acciones: list) -> tuple[list[dict], list[str]]:
    """Cues con `t` de salida. Usa F (`edicion.resolver_cues`) y completa aquí los de `t`, `toma` y `accion` que F no
    haya resuelto. Un cue de palabra sin línea queda fuera con aviso."""
    avisos = []
    crudos = [c for c in (plan.raw.get("cues") or []) if isinstance(c, dict)]
    res = {}
    try:
        from .. import edicion
        for c in edicion.resolver_cues(plan.raw, linea) or []:
            if isinstance(c, dict) and isinstance(c.get("t"), (int, float)):
                res[c.get("id") or f"_{len(res)}"] = dict(c)
    except Exception as e:  # noqa: BLE001
        avisos.append(f"audio_pro: no pude resolver cues con edicion ({e}); resuelvo los de tiempo fijo")
    pal = palabras_de(linea)
    for j, c in enumerate(crudos):
        cid = c.get("id") or f"_{j}"
        if cid in res:
            continue
        des = float(c.get("desfase") or 0.0)
        t = None
        if isinstance(c.get("t"), (int, float)):
            t = float(c["t"])
        elif c.get("toma"):
            tm = _toma_por_id(col, c["toma"])
            if tm is not None:
                t = tm["t"] + float(c.get("en") or 0.0)
        elif isinstance(c.get("accion"), dict):
            a = c["accion"]
            cand = [x for x in acciones if x["medio"] == a.get("medio") and x["i"] == a.get("i")]
            if cand:
                t = cand[0]["t"]
        elif isinstance(c.get("palabra"), dict) and pal:
            p = c["palabra"]
            cand = [w for w in pal if w["medio"] == p.get("medio") and w["i"] == p.get("i")]
            if cand:
                w = cand[0]
                lado = p.get("lado", "inicio")
                t = w["t0"] if lado == "inicio" else w["t1"] if lado == "fin" else (w["t0"] + w["t1"]) / 2
        if t is None:
            avisos.append(f"audio_pro: el cue '{cid}' no tiene tiempo en la salida (palabra cortada o sin línea); "
                          f"se queda sin sonido")
            continue
        d = dict(c)
        d["t"] = t + des
        res[cid] = d
    out = []
    for cid, c in res.items():
        c.setdefault("id", cid)
        if 0.0 <= c["t"] <= plan.total + 1e-6:
            out.append(c)
    out.sort(key=lambda c: c["t"])
    return out, avisos


def tiempo_ancla(a, cues: list, defecto: float | None = None) -> float | None:
    """Ancla {t} | {cue, desfase?} | número → segundo de salida."""
    if isinstance(a, (int, float)) and not isinstance(a, bool):
        return float(a)
    if not isinstance(a, dict):
        return defecto
    des = float(a.get("desfase") or 0.0)
    if isinstance(a.get("t"), (int, float)):
        return float(a["t"]) + des
    if a.get("cue"):
        for c in cues:
            if c.get("id") == a["cue"]:
                return float(c["t"]) + des
    return defecto


# ====================================================================== recolección
def _item_t0(it: dict, cues: list, pal: list, total: float) -> float | None:
    if isinstance(it.get("t_in"), (int, float)):
        return float(it["t_in"])
    if it.get("cue"):
        return tiempo_ancla({"cue": it["cue"], "desfase": it.get("desfase")}, cues)
    dp = it.get("desde_palabra")
    if isinstance(dp, dict):
        for w in pal:
            if w["medio"] == dp.get("medio") and w["i"] == dp.get("i"):
                return w["t0"]
    return None


def _pan_zona(zona) -> float:
    if isinstance(zona, (list, tuple)) and len(zona) == 4:
        try:
            return max(-0.6, min(0.6, (float(zona[0]) + float(zona[2]) / 2 - 0.5) * 1.2))
        except (TypeError, ValueError):
            return 0.0
    return 0.0


def _elemento(ref: str, base_dir: str):
    try:
        from .. import taller
        return taller.resolver(ref, base_dir)
    except Exception:  # noqa: BLE001 - Taller ausente o elemento no instalado
        return None


def _eventos_escena(el, it: dict, W: int, H: int, dur: float) -> list[dict]:
    """Eventos [{t, tipo, fuerza}] (t local) de una escena html de S1, si S1 está disponible."""
    try:
        from .. import escenas
        if not escenas.disponible():
            return []
        evs = escenas.eventos(el.carpeta, it.get("params") or {}, W=W, H=H, dur=dur)
        return [e for e in evs or [] if isinstance(e, dict) and isinstance(e.get("t"), (int, float))]
    except Exception:  # noqa: BLE001
        return []


def recolectar(plan, ctx=None) -> tuple[list[dict], dict]:
    """Eventos visuales crudos [{t, tipo, fuerza, origen, prioridad, pan, sonido?, gan_db?, params?, dur?}] +
    contexto {cues, linea, palabras, col, acciones, avisos}."""
    raw = plan.raw or {}
    ap = raw.get("audio_pro") or {}
    linea = linea_de(plan, ctx)
    pal = palabras_de(linea)
    col = colocaciones(plan)
    acciones = acciones_en_salida(plan, col)
    cues, avisos = resolver_cues(plan, linea, col, acciones)
    total = float(plan.total)
    evs: list[dict] = []

    def add(t, tipo, fuerza=2, origen="", fuente="cues", pan=0.0, **extra):
        if t is None or not (-0.5 <= t <= total + 0.05):
            return
        try:
            f = int(round(float(fuerza)))
        except (TypeError, ValueError):
            f = 2
        evs.append({"t": round(float(t), 4), "tipo": str(tipo).lower(), "fuerza": max(1, min(3, f)),
                    "origen": origen, "prioridad": PRIORIDAD.get(fuente, 1), "pan": float(pan), **extra})

    # 1. cues
    for c in cues:
        tp = c.get("tipo") or "golpe"
        add(c["t"], tp, c.get("fuerza", 2), f"cues:{c.get('id')}", "cues", nota=c.get("nota"),
            dur=c.get("dur"), cue=c.get("id"), sonido=c.get("sonido"))
    ids_cue = {c.get("id") for c in cues}

    # 2. gráficos (eventos_sonido del Taller) y piezas
    W, H = int(getattr(plan, "VW", 1080) or 1080), int(getattr(plan, "VH", 1920) or 1920)
    for j, it in enumerate(raw.get("graficos") or []):
        if not isinstance(it, dict):
            continue
        gid = it.get("id") or f"g{j}"
        son = it.get("sonido", "auto")
        if son is False or son == "ninguno":
            continue
        t0 = _item_t0(it, cues, pal, total)
        if t0 is None:
            continue
        pan = _pan_zona(it.get("zona"))
        orig = f"graficos:{gid}"
        if isinstance(son, str) and son not in ("auto", ""):
            add(t0, "grafico", it.get("fuerza", 2), orig, "graficos", pan, sonido=son)
            continue
        if isinstance(it.get("eventos_sonido"), list):        # explícitos en el plan
            for e in it["eventos_sonido"]:
                if isinstance(e, dict):
                    tt = t0 + float(e.get("t") or 0.0) if e.get("en", "t") in ("t", "aparece") else t0
                    add(tt, e.get("tipo", "pop"), e.get("fuerza", 2), orig, "graficos", e.get("pan", pan),
                        sonido=e.get("sonido"), gan_extra=float(e.get("gan_db") or 0.0))
            continue
        ref = str(it.get("elemento") or "")
        el = _elemento(ref, plan.base_dir) if ref else None
        man = getattr(el, "manifest", None) or {}
        if el is not None and getattr(el, "tipo", "") == "pieza":
            try:
                from .. import taller
                piezas = taller.expandir_pieza(it, ctx) or {}
            except Exception:  # noqa: BLE001
                piezas = {}
            for e in piezas.get("sonidos") or []:
                if isinstance(e, dict) and isinstance(e.get("t"), (int, float)):
                    add(float(e["t"]), e.get("tipo", "golpe"), e.get("fuerza", 2), f"pieza:{gid}", "pieza",
                        e.get("pan", pan), sonido=e.get("sonido"), gan_extra=float(e.get("gan_db") or 0.0))
            continue
        es = man.get("eventos_sonido") if isinstance(man, dict) else None
        if isinstance(es, list) and es:
            golpes = None
            for e in es:
                if not isinstance(e, dict):
                    continue
                en = e.get("en", "aparece")
                if en == "t":
                    tts = [t0 + float(e.get("t") or 0.0)]
                elif en == "golpe":
                    if golpes is None:
                        dur_it = float(it.get("dur") or 2.0)
                        golpes = [t0 + float(x["t"]) for x in _eventos_escena(el, it, W, H, dur_it)
                                  if str(x.get("tipo", "golpe")) in ("golpe", "impacto", "aterriza")] or [t0]
                    tts = golpes
                else:
                    tts = [t0]
                for tt in tts:
                    add(tt, e.get("tipo", "golpe" if en == "golpe" else "aparece"), e.get("fuerza", 2), orig,
                        "graficos", pan, sonido=e.get("sonido"), gan_extra=float(e.get("gan_db") or 0.0))
            continue
        # sin eventos declarados: sonido por defecto según el elemento (karaoke y fondos, mudos)
        tipo = "aparece"
        low = (ref + " " + gid).lower()
        for clave, tp in POR_ELEMENTO:
            if clave in low:
                tipo = tp
                break
        if tipo:
            add(t0, tipo, it.get("fuerza", 2), orig, "graficos", pan)

    # 3. luz
    luz = raw.get("luz") or {}
    for e in (luz.get("eventos") if isinstance(luz, dict) else luz) or []:
        if not isinstance(e, dict):
            continue
        t = tiempo_ancla(e, cues)
        ef = str(e.get("efecto", "")).lower()
        if t is None or not LUZ.get(ef, [("x", 0, 0, {})]):
            continue
        add(t, f"luz_{ef}", e.get("fuerza", 2), f"luz:{ef}@{t:.3f}", "luz", float(e.get("x", 0.5) - 0.5)
            if isinstance(e.get("x"), (int, float)) else 0.0)

    # 4. cámara de G (whip, tilt, golpes) dentro de toma.cuadro.camara
    for c in col:
        cam = (c.get("cuadro") or {}).get("camara") if isinstance(c.get("cuadro"), dict) else None
        if not isinstance(cam, dict):
            continue
        for tipo, lista in (("whip", cam.get("whip")), ("tilt", cam.get("tilt")), ("zoom", cam.get("golpes"))):
            for e in lista or []:
                if not isinstance(e, dict):
                    continue
                if e.get("cue") in ids_cue and tipo == "zoom":
                    continue     # el golpe de cámara cae en un cue que ya suena
                t = tiempo_ancla({"cue": e["cue"]}, cues) if e.get("cue") else \
                    (c["t"] + float(e["t"]) if isinstance(e.get("t"), (int, float)) else None)
                d = str(e.get("dir", "")).lower()
                pan = 0.4 if d.startswith("der") else -0.4 if d.startswith("izq") else 0.0
                add(t, tipo, e.get("fuerza", 2), f"camara:{c['id']}:{tipo}", "camara", pan)

    # 5. acciones de A2
    for a in acciones:
        pan = max(-0.6, min(0.6, (a["x"] - 0.5) * 1.2)) if a["x"] is not None else 0.0
        tipo = a["tipo"]
        if tipo == "escribir" and a["n_texto"] > 1:       # tecleo: un clic por tecla, 0.09 s, máx. 10
            for k in range(min(10, a["n_texto"])):
                add(a["t"] + 0.09 * k, "escribir", 1, f"acciones:{a['medio']}#{a['i']}", "acciones", pan)
            continue
        add(a["t"], tipo, 2, f"acciones:{a['medio']}#{a['i']}", "acciones", pan)

    # 6. sfx clásico del plan
    for tp, t, vol in getattr(plan, "sfx", []) or []:
        g = 20 * __import__("math").log10(max(float(vol), 1e-4)) + 2.0
        if tp.startswith("@"):
            add(t, "archivo", 2, f"clasico:{os.path.basename(tp[1:])}", "clasico", sonido="archivo:" + tp[1:],
                gan_extra=g, ancla=0.0)
        else:
            mapa = {"boom": ("boom", 0.0), "hit": ("golpe", 0.0), "riser": ("riser", 2.0), "whoosh": ("whoosh", 0.225)}
            n, dt = mapa.get(tp, ("golpe", 0.0))
            add(t + dt, n, 2, f"clasico:{tp}", "clasico", gan_extra=g, params={"dur": 2.0} if n == "riser" else {})

    # 7. cortes de video (solo si se piden)
    if (ap.get("sfx") or {}).get("cortes"):
        for c in col[1:]:
            add(c["t"], "corte", 1, f"corte:{c['id']}", "camara")

    # 8. lista manual (manda)
    for e in (ap.get("sfx") or {}).get("eventos") or []:
        if isinstance(e, dict) and isinstance(e.get("t"), (int, float)):
            add(float(e["t"]), e.get("tipo", "manual"), e.get("fuerza", 2), e.get("origen") or "manual", "manual",
                e.get("pan", 0.0), sonido=e.get("sonido"), gan_extra=float(e.get("gan_db") or 0.0),
                ancla=e.get("ancla"), params=e.get("params"))
    evs.sort(key=lambda e: e["t"])
    return evs, {"cues": cues, "linea": linea, "palabras": pal, "col": col, "acciones": acciones, "avisos": avisos}


# ====================================================================== evento → sonido(s)
def _receta(tipo: str, fuerza: int) -> list:
    tipo = ALIAS_TIPO.get(tipo, tipo)
    if tipo.startswith("luz_"):
        return LUZ.get(tipo[4:], [])
    r = RECETAS.get(tipo)
    if r is None:
        return [("pop", 0.0, -6.0, {})]
    if fuerza in r:
        return r[fuerza]
    if 0 in r:
        return r[0]
    return r[max(k for k in r if k <= max(fuerza, min(r)))]


_RE_TALLER = re.compile(r"^(de|usr|emp|gl)\.[\w.-]+(@\d+\.\d+\.\d+)?$|@\d+\.\d+\.\d+$")


def normalizar_ref(s) -> str:
    """Ref de sonido con motor: 'de.sfx_golpe@1.0.0' → 'taller:de.sfx_golpe@1.0.0'; 'whoosh' → 'musica_original:…'."""
    s = str(s).strip()
    if ":" in s.split("@")[0]:
        return s
    return ("taller:" if _RE_TALLER.search(s) else MO) + s


def a_sonidos(evs: list[dict]) -> list[dict]:
    """Eventos visuales → entradas `deveyes-eventos-sonido/1` (cada una es UN sonido)."""
    out = []
    for e in evs:
        f = e["fuerza"]
        base_f = FUERZA_DB[f]
        if e.get("sonido"):
            s = normalizar_ref(e["sonido"])
            item = {"t": e["t"], "tipo": e["tipo"], "fuerza": f, "origen": e["origen"], "sonido": s,
                    "gan_db": round(-3.0 + base_f + float(e.get("gan_extra") or 0.0), 2), "pan": e.get("pan", 0.0),
                    "prioridad": e["prioridad"]}
            if e.get("params"):
                item["params"] = e["params"]
            if e.get("ancla") is not None:
                item["ancla"] = float(e["ancla"])
            out.append(item)
            continue
        receta = _receta(e["tipo"], f)
        if e["tipo"] in ("riser", "subida") and e.get("dur"):
            receta = [(n, dt, g, {**p, "dur": max(0.3, min(4.0, float(e["dur"])))}) for n, dt, g, p in receta]
        for n, dt, g, p in receta:
            item = {"t": round(e["t"] + dt, 4), "tipo": e["tipo"], "fuerza": f, "origen": e["origen"],
                    "sonido": MO + n, "gan_db": round(g + base_f + float(e.get("gan_extra") or 0.0), 2),
                    "pan": round(float(e.get("pan", 0.0)), 3), "prioridad": e["prioridad"]}
            pp = dict(p, **(e.get("params") or {}))
            if pp:
                item["params"] = pp
            out.append(item)
    out.sort(key=lambda x: x["t"])
    return out


def nombre_sonido(s: dict) -> str:
    """Nombre corto del sonido (para familias y prohibidos): 'impacto', 'de.sfx_whoosh', 'ding'…"""
    ref = str(s.get("sonido") or "")
    nom = ref.split(":", 1)[-1]
    nom = os.path.splitext(os.path.basename(nom.split("@")[0]))[0]
    return nom.lower()


def familia(s: dict) -> str:
    n = nombre_sonido(s)
    for k, f in FAMILIA.items():
        if k in n:
            return f
    return n


def max_en_ventana(ts: list[float], w: float) -> int:
    """Máximo de instantes de `ts` dentro de cualquier ventana de largo `w`."""
    ts = sorted(ts)
    mx, j = 0, 0
    for i, t in enumerate(ts):
        while t - ts[j] > w - 1e-9:
            j += 1
        mx = max(mx, i - j + 1)
    return mx


def desamontonar(sonidos: list[dict], ventana_s: float = 0.12, max_simultaneos: int = 2,
                 misma_familia_s: float = 0.08) -> tuple[list[dict], list[str]]:
    """Del más fuerte al más débil (fuerza, prioridad, nivel): misma familia de OTRO evento a < `misma_familia_s`
    (0.15 s entre golpes) → se quita; si en alguna ventana de `ventana_s` ya hay `max_simultaneos` → se quita;
    si suena otra familia muy cerca → −6 dB (como `depurar()` de la entrevista v2)."""
    orden = sorted(range(len(sonidos)), key=lambda i: (sonidos[i]["fuerza"], sonidos[i]["prioridad"],
                                                       sonidos[i]["gan_db"], -sonidos[i]["t"]), reverse=True)
    acept: list[int] = []
    notas = []
    for i in orden:
        x = sonidos[i]
        fx = familia(x)
        mismo = None
        cerca = False
        for j in acept:
            y = sonidos[j]
            dt = abs(y["t"] - x["t"])
            if y["origen"] != x["origen"]:
                w = 0.15 if (fx == familia(y) and fx in PESADAS) else misma_familia_s
                if dt <= w and familia(y) == fx:
                    mismo = y
                    break
                if dt <= misma_familia_s:
                    cerca = True
        if mismo is not None:
            notas.append(f"{x['origen']}: quitado {nombre_sonido(x)} @{x['t']:.3f} (ya suena {nombre_sonido(mismo)} "
                         f"de {mismo['origen']})")
            continue
        vecinos = [sonidos[j]["t"] for j in acept if abs(sonidos[j]["t"] - x["t"]) < ventana_s]
        if max_en_ventana(vecinos + [x["t"]], ventana_s) > max_simultaneos:
            notas.append(f"{x['origen']}: quitado {nombre_sonido(x)} @{x['t']:.3f} (ya hay {max_simultaneos} "
                         f"sonidos en {ventana_s * 1000:.0f} ms)")
            continue
        if cerca:
            x = dict(x, gan_db=round(x["gan_db"] - 6.0, 2), origen=x["origen"] + " (-6 dB, amontonado)")
            sonidos[i] = x
        acept.append(i)
    return [sonidos[i] for i in sorted(acept, key=lambda i: (sonidos[i]["t"], i))], notas


REEMPLAZO_FINAL = {"notificacion": "clic_ui", "exito": "swish", "logro": "swish"}


def es_prohibido(s: dict, prohibidos) -> bool:
    n = nombre_sonido(s)            # lo que SUENA (el tipo del evento visual no importa)
    return any(p and p in n for p in prohibidos)


def limpiar_final(sonidos: list[dict], total: float, prohibidos, final_s: float = 3.0) -> tuple[list[dict], list[str]]:
    """En los últimos `final_s` s nada de campanitas, fanfarrias ni latidos: lo de musica_original se cambia por un
    sonido seco (notificación → clic, éxito → trazo); un archivo o elemento prohibido se cambia por un golpe."""
    out, notas = [], []
    lim = total - final_s
    for s in sonidos:
        if s["t"] >= lim and es_prohibido(s, prohibidos):
            n = nombre_sonido(s)
            nuevo = REEMPLAZO_FINAL.get(n) if str(s.get("sonido", "")).startswith(MO) else None
            nuevo = nuevo or ("golpe" if s.get("fuerza", 2) >= 2 else "swish")
            notas.append(f"{s['origen']}: {n} @{s['t']:.2f} está en los últimos {final_s:g} s → {nuevo}")
            s = dict(s, sonido=MO + nuevo, params={}, origen=s["origen"] + f" (antes {n})")
            s.pop("ancla", None)
        out.append(s)
    return out, notas


def silencios_de(spec: dict, cues: list) -> list[list[float]]:
    """Silencios dramáticos [[a, b]]: la música calla en [t_cue − dur, t_cue] y regresa con el golpe del cue."""
    out = []
    for s in spec.get("silencios_dramaticos") or []:
        if not isinstance(s, dict):
            continue
        t = tiempo_ancla(s, cues)
        if t is None:
            continue
        d = max(0.08, min(3.0, float(s.get("dur", 0.35))))
        out.append([max(0.0, t - d), t])
    return out


def eventos_sonido(plan, spec: dict, ctx=None, info: tuple | None = None) -> tuple[list[dict], dict]:
    """Lista final `deveyes-eventos-sonido/1` (desamontonada y sin prohibidos al final) + contexto de recolección.
    `info` = (eventos, contexto) de una llamada previa a `recolectar` (para no repetirla)."""
    evs, info = info if info is not None else recolectar(plan, ctx)
    sf = spec["sfx"]
    info["silencios"] = silencios_de(spec, info["cues"])
    if sf.get("bus") == "ninguno":
        return [], info
    if sf.get("bus") == "solo_lista":
        evs = [e for e in evs if e["prioridad"] >= PRIORIDAD["manual"]]
    son = a_sonidos(evs)
    # silencios dramáticos: lo que caiga dentro calla; un platillo al revés sube hacia el golpe que regresa
    sil = info["silencios"]
    if sil:
        son = [s for s in son if not any(a + 0.02 <= s["t"] < b - 0.02 for a, b in sil)]
        for a, b in sil:
            son.append({"t": round(b, 4), "tipo": "silencio_dramatico", "fuerza": 2, "origen": f"silencio@{b:.3f}",
                        "sonido": MO + "platillo_reves", "gan_db": -9.0, "pan": 0.0, "prioridad": PRIORIDAD["cues"],
                        "params": {"dur": round(max(0.3, min(1.0, b - a + 0.1)), 3)}})
        son.sort(key=lambda x: x["t"])
    dm = sf.get("desamontonar") or {}
    son, notas = desamontonar(son, float(dm.get("ventana_s", 0.12)), int(dm.get("max_simultaneos", 2)),
                              float(dm.get("misma_familia_s", 0.08)))
    son, notas_f = limpiar_final(son, float(plan.total), sf.get("prohibidos_al_final") or [],
                                 float(sf.get("final_s", 3.0)))
    son = [s for s in son if s["t"] < plan.total - 0.02]
    info["notas_desamontonar"] = notas
    info["notas_final"] = notas_f
    info["n_crudos"] = len(evs)
    return son, info
