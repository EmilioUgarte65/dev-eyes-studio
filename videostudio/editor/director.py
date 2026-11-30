# -*- coding: utf-8 -*-
"""IA dentro del editor (bloque B, 5-oct-2026): sugerencias proactivas, «revisión de director», versiones A/B y
textos para publicar. Todo es local y rápido (heurísticas sobre el plan y el análisis); lo que necesita lenguaje
(título creativo, traducción) usa brain.proveedores en editor_api y, si no hay IA, queda este respaldo.

    sugerencias(plan, analisis)         [{id, tipo, titulo, detalle, t, gravedad, arreglo: op|None}]
    revision(plan, analisis)            {puntaje, notas: {ritmo, claridad, legibilidad, audio}, arreglos}
    op_version_ab(plan, {variante})     secuencia nueva «Versión B …» (rápida | tranquila | corta)
    publicacion(plan, brief)            {titulo, descripcion, hashtags, capitulos}
"""
from __future__ import annotations

import copy
import re

from . import modelo as M
from .modelo import r3

LECTURA_CPS = 17.0          # caracteres por segundo que se leen cómodamente (subtítulos: 15-20)
TOMA_LARGA = {"vertical": 3.5, "horizontal": 6.0}


def _O():
    from . import operaciones
    return operaciones


def _textos(plan):
    tot = M.total(plan)
    for i, o in enumerate(plan.get("overlays") or []):
        if "texto" not in o or not str(o.get("texto") or "").strip():
            continue
        yield i, o, float(o.get("t_in", 0)), M.t_out(o, tot)


def _vertical(plan) -> bool:
    d = M.dimensiones(plan)
    return d["H"] > d["W"]


def _medio_de(analisis: dict, ruta: str | None):
    if not analisis or not ruta:
        return None
    import os
    n = os.path.normcase(os.path.abspath(ruta))
    for m in analisis.get("medios") or []:
        if m.get("ruta") and os.path.normcase(os.path.abspath(m["ruta"])) == n:
            return m
    return None


def _ruta(plan, alias):
    v = (plan.get("fuentes") or {}).get(alias)
    return v if isinstance(v, str) else (v or {}).get("ruta")


# ====================================================================== sugerencias proactivas
def sugerencias(plan: dict, analisis: dict | None = None, ignoradas: set | None = None) -> list:
    out = []
    ign = ignoradas or set()
    mapa = M.mapa_tiempo(plan)
    tot = M.total(plan)
    larga = TOMA_LARGA["vertical" if _vertical(plan) else "horizontal"]

    def add(sid, tipo, titulo, detalle, t, gravedad="media", arreglo=None, accion=None):
        if sid not in ign:
            out.append(dict(id=sid, tipo=tipo, titulo=titulo, detalle=detalle, t=r3(t), gravedad=gravedad,
                            arreglo=arreglo, accion=accion))

    # 1) tomas repetidas: la misma fuente y más de la mitad del tramo en común
    vistos = []
    for x in mapa:
        t = x["toma"]
        if t.get("negro") or not t.get("fuente"):
            continue
        s0 = float(t.get("inicio", 0))
        s1 = s0 + M.consumo_fuente(t, x["t1"] - x["t0"])
        for (src, a0, a1, y) in vistos:
            com = min(s1, a1) - max(s0, a0)
            if src == t["fuente"] and com > 0.5 * min(s1 - s0, a1 - a0) and com > 0.4:
                add(f"rep_{x['g']}_{x['k']}", "repetida", "Toma repetida",
                    f"El clip en {x['t0']:.1f} s muestra lo mismo que el de {y['t0']:.1f} s.", x["t0"], "media",
                    {"op": "toma_borrar", "g": x["g"], "k": x["k"], "ripple": True, "desc": "quitar toma repetida"})
                break
        vistos.append((t["fuente"], s0, s1, x))
    # 2) tramos aburridos: tomas muy largas o sobre partes «muertas» del análisis (estático, negro, carga)
    for x in mapa:
        t, d = x["toma"], x["t1"] - x["t0"]
        if t.get("negro") or t.get("congelar"):
            continue
        muerto = None
        med = _medio_de(analisis, _ruta(plan, t.get("fuente")))
        if med:
            s0 = float(t.get("inicio", 0))
            s1 = s0 + M.consumo_fuente(t, d)
            for mu in (med.get("analisis") or {}).get("muertos") or []:
                if min(s1, mu["t1"]) - max(s0, mu["t0"]) > 0.6 * min(d, mu["t1"] - mu["t0"]) and mu["t1"] - mu["t0"] > 1:
                    muerto = mu
                    break
        vel = float(t.get("velocidad", 1.0) or 1.0)
        if muerto:
            add(f"muerto_{x['g']}_{x['k']}", "aburrido", "Tramo sin acción",
                f"En {x['t0']:.1f} s la imagen se queda {'quieta' if muerto.get('tipo') == 'estatico' else 'en negro'}.",
                x["t0"], "media", {"op": "toma_velocidad", "g": x["g"], "k": x["k"], "velocidad": r3(max(2.0, vel * 2)),
                                   "mantener_fuente": True, "ripple": True, "desc": "acelerar tramo sin acción"})
        elif d > larga * 1.6 and vel <= 1.0:
            add(f"larga_{x['g']}_{x['k']}", "aburrido", "Clip largo",
                f"El clip en {x['t0']:.1f} s dura {d:.1f} s; puede cansar.", x["t0"], "baja",
                {"op": "toma_velocidad", "g": x["g"], "k": x["k"], "velocidad": 1.5, "mantener_fuente": True,
                 "ripple": True, "desc": "acelerar clip largo"})
    # 3) textos ilegibles: muy rápidos para leerse o fuera del video
    for i, o, a, b in _textos(plan):
        n = len(str(o["texto"]).replace("\n", ""))
        d = max(0.01, b - a)
        if a >= tot - 1e-3:
            add(f"fuera_{i}", "texto", "Texto fuera del video", f"«{str(o['texto'])[:30]}» empieza después del final.",
                tot, "alta", {"op": "lista_borrar", "lista": "overlays", "i": i, "desc": "quitar texto fuera del video"})
        elif n / d > LECTURA_CPS and n > 6:
            nd = r3(min(tot - a, n / LECTURA_CPS + 0.4))
            if nd > d + 0.15:
                add(f"rapido_{i}", "texto", "Texto difícil de leer",
                    f"«{str(o['texto'])[:30]}» dura {d:.1f} s; se lee bien en {nd:.1f} s.", a, "alta",
                    {"op": "lista_props", "lista": "overlays", "i": i, "props": {"t_out": r3(a + nd)},
                     "desc": "dar más tiempo a un texto"})
    # 4) audio saturado
    mz = plan.get("mezcla") or {}
    if float(mz.get("ganancia_final_db", -1.3) or 0) > 0:
        add("audio_gan", "audio", "Audio saturado", "La ganancia final está arriba de 0 dB: puede distorsionar.", 0,
            "alta", {"op": "seccion_props", "seccion": "mezcla", "props": {"ganancia_final_db": -1.3},
                     "desc": "bajar la ganancia final"})
    for j, tr in enumerate((plan.get("musica") or {}).get("tramos") or []):
        if isinstance(tr, dict) and float(tr.get("volumen", 1.0) or 1.0) > 1.3:
            add(f"musica_{j}", "audio", "Música muy fuerte", f"El tramo de música {j + 1} está al "
                f"{int(float(tr['volumen']) * 100)} %.", float(tr.get("en", 0) or 0), "media",
                {"op": "lista_props", "lista": "musica", "i": j, "props": {"volumen": 1.0}, "desc": "bajar la música"})
    if analisis:
        for x in mapa:
            med = _medio_de(analisis, _ruta(plan, x["toma"].get("fuente")))
            if not med:
                continue
            for s in (med.get("analisis") or {}).get("segmentos") or []:
                s0 = float(x["toma"].get("inicio", 0))
                if s0 <= s.get("t0", -1) < s0 + (x["t1"] - x["t0"]) and (s.get("pico") or -99) > -0.1 and s.get("db", -99) > -6:
                    add(f"pico_{x['g']}_{x['k']}", "audio", "Sonido saturado",
                        f"El audio del clip en {x['t0']:.1f} s llega al máximo.", x["t0"], "baja")
                    break
    orden = {"alta": 0, "media": 1, "baja": 2}
    out.sort(key=lambda s: (orden.get(s["gravedad"], 3), s["t"]))
    return out


# ====================================================================== revisión de director
def _nota(x: float) -> float:
    return round(max(0.0, min(10.0, x)), 1)


def revision(plan: dict, analisis: dict | None = None) -> dict:
    tot = max(0.1, M.total(plan))
    mapa = [x for x in M.mapa_tiempo(plan) if not x["toma"].get("negro")]
    durs = [x["t1"] - x["t0"] for x in mapa] or [tot]
    prom = sum(durs) / len(durs)
    vertical = _vertical(plan)
    ideal = (1.2, 3.0) if vertical else (2.0, 5.0)
    notas, arreglos = {}, []
    # ritmo
    if ideal[0] <= prom <= ideal[1]:
        r = 9.0
    else:
        r = 9.0 - min(6.0, abs(prom - (ideal[0] if prom < ideal[0] else ideal[1])) * 1.6)
    largas = [x for x in mapa if x["t1"] - x["t0"] > ideal[1] * 1.8]
    r -= min(3.0, 0.6 * len(largas))
    com = [f"Cada clip dura {prom:.1f} s en promedio (lo cómodo para este formato: {ideal[0]:g}-{ideal[1]:g} s)."]
    if largas:
        com.append(f"{len(largas)} clip(s) largos frenan el ritmo.")
        arreglos.append({"id": "ritmo_largas", "nota": "ritmo", "titulo": "Acelerar los clips largos",
                         "op": {"op": "lote", "desc": "acelerar clips largos", "ops": [
                             {"op": "toma_velocidad", "g": x["g"], "k": x["k"], "velocidad": 1.5, "mantener_fuente": True}
                             for x in sorted(largas, key=lambda m: (m["g"], m["k"]), reverse=True)]}})
    if M.beats(plan, tot)[0] and len(mapa) < tot / (ideal[1] * 1.5):
        arreglos.append({"id": "ritmo_beat", "nota": "ritmo", "titulo": "Cortar al ritmo de la música",
                         "op": {"op": "cortes_beat", "a": 0, "b": tot, "cada": 4 if not vertical else 2}})
    notas["ritmo"] = {"nota": _nota(r), "comentarios": com}
    # claridad del mensaje: título al inicio, llamada a la acción al final, textos por minuto
    textos = list(_textos(plan))
    c, com = 10.0, []
    if not any(a < 3.5 for _i, _o, a, _b in textos):
        c -= 3
        com.append("No hay un texto que diga de qué trata el video en los primeros 3 s.")
        arreglos.append({"id": "claridad_titulo", "nota": "claridad", "titulo": "Agregar título al inicio",
                         "op": {"op": "lista_nuevo", "lista": "overlays", "item": {
                             "texto": (plan.get("titulo") or "Tu título aquí")[:40], "t_in": 0.3, "t_out": 3.0,
                             "anim": "punch", "pos": "centro"}, "desc": "título al inicio"}})
    cta = re.compile(r"(s[ií]gue|suscr|visita|compra|llama|escr[ií]be|link|enlace|descarga|reg[ií]strate|whats|pide|aprovecha)", re.I)
    if not any(b > tot - 6 and cta.search(str(o.get("texto"))) for _i, o, _a, b in textos):
        c -= 2
        com.append("Falta una llamada a la acción al final («síguenos», «visita…»).")
        arreglos.append({"id": "claridad_cta", "nota": "claridad", "titulo": "Agregar llamada a la acción",
                         "op": {"op": "lista_nuevo", "lista": "overlays", "item": {
                             "texto": "¡Síguenos para más!", "t_in": r3(max(0, tot - 3.5)), "t_out": "fin",
                             "anim": "slide", "pos": "abajo"}, "desc": "llamada a la acción"}})
    por_min = len(textos) / (tot / 60)
    if por_min > 30:
        c -= 2
        com.append(f"Hay muchos textos ({por_min:.0f} por minuto): el mensaje se diluye.")
    if not com:
        com.append("El mensaje se entiende: título al inicio y llamada a la acción al final.")
    notas["claridad"] = {"nota": _nota(c), "comentarios": com}
    # legibilidad
    malos = [(i, o, a, b) for i, o, a, b in textos
             if len(str(o["texto"])) / max(0.01, b - a) > LECTURA_CPS and len(str(o["texto"])) > 6]
    largos = [(i, o) for i, o, _a, _b in textos if max(len(ln) for ln in str(o["texto"]).split("\n")) > 38]
    lg = 10.0 - min(6.0, 1.5 * len(malos)) - min(3.0, 0.8 * len(largos))
    com = []
    if malos:
        com.append(f"{len(malos)} texto(s) duran muy poco para leerse.")
        arreglos.append({"id": "leg_tiempo", "nota": "legibilidad", "titulo": "Dar tiempo de lectura a los textos",
                         "op": {"op": "lote", "desc": "más tiempo de lectura", "ops": [
                             {"op": "lista_props", "lista": "overlays", "i": i,
                              "props": {"t_out": r3(min(tot, a + len(str(o["texto"])) / LECTURA_CPS + 0.4))}}
                             for i, o, a, b in malos]}})
    if largos:
        com.append(f"{len(largos)} texto(s) tienen renglones muy largos (más de 38 letras).")
    if not com:
        com.append("Los textos se leen bien.")
    notas["legibilidad"] = {"nota": _nota(lg), "comentarios": com}
    # audio
    au, com = 10.0, []
    mus = (plan.get("musica") or {})
    if not (mus.get("tramos") or mus.get("archivo") or mus.get("fuente")):
        au -= 2.5
        com.append("El video no tiene música.")
    mz = plan.get("mezcla") or {}
    if float(mz.get("ganancia_final_db", -1.3) or 0) > 0:
        au -= 3
        com.append("La ganancia final pasa de 0 dB: puede saturar.")
    lufs = float(mz.get("lufs", -14) or -14)
    if lufs > -9 or lufs < -24:
        au -= 2
        com.append(f"El nivel objetivo ({lufs:g} LUFS) está fuera de lo recomendado (-14 para redes).")
        arreglos.append({"id": "audio_lufs", "nota": "audio", "titulo": "Nivelar a -14 LUFS (redes)",
                         "op": {"op": "seccion_props", "seccion": "mezcla", "props": {"lufs": -14},
                                "desc": "nivelar a -14 LUFS"}})
    if plan.get("voz") is not None and not mz.get("ducking", True):
        au -= 1.5
        com.append("La música no baja cuando hablas (ducking apagado).")
    if not com:
        com.append("Mezcla en buen nivel para redes.")
    notas["audio"] = {"nota": _nota(au), "comentarios": com}
    puntaje = round(sum(n["nota"] for n in notas.values()) / len(notas), 1)
    return {"puntaje": puntaje, "notas": notas, "arreglos": arreglos}


# ====================================================================== versiones A/B
VARIANTES = {
    "rapida": "Más rápida (clips cortos y acelerados)",
    "tranquila": "Más tranquila (sin destellos, transiciones suaves)",
    "corta": "Versión corta (≈ 30 s)",
}


NOMBRES_AB = {"rapida": "Versión B · rápida", "tranquila": "Versión B · tranquila", "corta": "Versión B · corta"}


def _transformar(cuerpo: dict, plan: dict, variante: str):
    tl = cuerpo.get("timeline") or []
    if variante == "rapida":
        for g in tl:
            for t in g.get("tomas") or []:
                if "serie" in t or t.get("negro"):
                    continue
                d = M.dur_toma(t, plan)
                if d > 2.0:
                    t["velocidad"] = r3(float(t.get("velocidad", 1.0)) * 1.25)
                    t["dur"] = r3(max(0.6, d * 0.7))
                    t.pop("beats", None)
    elif variante == "tranquila":
        cuerpo["flashes"] = []
        for g in tl[1:]:
            g["transicion"] = {"tipo": "fade", "dur": 0.6}
        for t in (x for g in tl for x in g.get("tomas") or []):
            t.pop("shake", None)
    elif variante == "corta":
        tot = sum(M.dur_toma(t, plan) for g in tl for t in g.get("tomas") or [])
        f = min(1.0, 30.0 / max(tot, 0.1))
        if f < 1.0:
            for g in tl:
                for t in g.get("tomas") or []:
                    if "serie" in t:
                        continue
                    t["dur"] = r3(max(0.5, M.dur_toma(t, plan) * f))
                    t.pop("beats", None)
            tot2 = sum(M.dur_toma(t, plan) for g in tl for t in g.get("tomas") or [])
            for o in cuerpo.get("overlays") or []:
                if isinstance(o.get("t_in"), (int, float)):
                    o["t_in"] = r3(o["t_in"] * f)
                if isinstance(o.get("t_out"), (int, float)):
                    o["t_out"] = r3(min(tot2, o["t_out"] * f))
            cuerpo["sfx"] = [dict(s, t=r3(float(s.get("t", 0)) * f)) for s in cuerpo.get("sfx") or []]
            cuerpo["flashes"] = [x for x in cuerpo.get("flashes") or [] if "t" in x and x["t"] * f < tot2]
            for x in cuerpo["flashes"]:
                x["t"] = r3(x["t"] * f)
    else:
        raise _O().OpError(f"Variante desconocida: {variante}")


def op_version_ab(plan, op, ctx, info):
    from . import pistas as P
    var = op.get("variante") or "rapida"
    if var not in VARIANTES:
        raise _O().OpError(f"Variante desconocida: {var}")
    sub = {"avisos": []}
    P.op_secuencia_nueva(plan, {"duplicar": True, "activar": False, "id": f"ab_{var}",
                                "nombre": op.get("nombre") or NOMBRES_AB[var]}, ctx, sub)
    sec = next(s for s in plan["secuencias"] if s.get("id") == sub["secuencia"])
    _transformar(sec, plan, var)
    dur = sum(M.dur_toma(t, plan) for g in sec.get("timeline") or [] for t in g.get("tomas") or [] if "serie" not in t)
    if sec.get("proyecto", {}).get("duracion") is not None:
        sec["proyecto"]["duracion"] = r3(dur)
    info["secuencia"] = sub["secuencia"]
    info["desc"] = f"versión B: {VARIANTES[var]}"


OPS = {"version_ab": op_version_ab}


# ====================================================================== publicar: título, descripción, hashtags, capítulos
def _hms(t: float) -> str:
    t = int(round(t))
    return f"{t // 3600}:{t // 60 % 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60}:{t % 60:02d}"


STOP = set("de la el los las un una y o a en con por para que se su sus al del lo es mas más tu tus mi mis este esta "
           "como pero muy ya no si sí te le les nos fue son ser hay".split())


def capitulos(plan: dict, min_s: float = 10.0) -> list:
    v = M.vista(plan)
    caps = []
    for g in v["grupos"]:
        nombre = (g.get("etiqueta") or "").strip()
        if not caps or (g["t0"] - caps[-1]["t"] >= min_s and nombre):
            caps.append({"t": g["t0"], "titulo": nombre or "Inicio"})
        elif nombre and caps[-1]["titulo"] in ("Inicio", ""):
            caps[-1]["titulo"] = nombre
    caps[0]["t"] = 0.0
    if len(caps) < 3:        # YouTube pide al menos 3 capítulos de 10 s
        return []
    return [{"t": c["t"], "tc": _hms(c["t"]), "titulo": c["titulo"]} for c in caps]


def publicacion(plan: dict, brief: dict | None = None) -> dict:
    brief = brief or {}
    textos = [str(o.get("texto")) for _i, o, _a, _b in _textos(plan)]
    titulo = (brief.get("nombre") or plan.get("titulo") or (textos[0] if textos else "Mi video")).strip()
    tema = brief.get("objetivo") or brief.get("tema") or brief.get("descripcion") or ""
    cuerpo = " ".join(t.replace("\n", " ") for t in textos[:6])
    desc = (f"{tema.strip()}\n\n" if tema else "") + (cuerpo[:300] if cuerpo else titulo)
    pal = {}
    for w in re.findall(r"[A-Za-zÁÉÍÓÚÑáéíóúñ0-9]{4,}", f"{titulo} {tema} {cuerpo}"):
        k = w.lower()
        if k not in STOP:
            pal[k] = pal.get(k, 0) + 1
    tags = ["#" + re.sub(r"\W", "", w) for w, _n in sorted(pal.items(), key=lambda x: -x[1])[:6]]
    caps = capitulos(plan)
    if caps:
        desc += "\n\nCapítulos:\n" + "\n".join(f"{c['tc']} {c['titulo']}" for c in caps)
    return {"titulo": titulo[:100], "descripcion": desc.strip(), "hashtags": tags, "capitulos": caps, "fuente": "local"}


# ====================================================================== subtítulos, ortografía y búsqueda
def subtitulos(palabras: list, estilo: str = "reels", max_palabras: int = 3) -> list:
    """Overlays de subtítulos desde las palabras de salida. reels: 1-3 palabras grandes al centro con golpe;
    clasico: renglones de hasta 8 palabras abajo."""
    items, grupo = [], []
    reels = estilo == "reels"
    maxp = max(1, max_palabras if reels else 8)

    def cerrar():
        if not grupo:
            return
        txt = " ".join(p["w"] for p in grupo).strip()
        items.append({"id": f"sub_{len(items) + 1}", "texto": txt.upper() if reels else txt, "t_in": grupo[0]["t0"],
                      "t_out": r3(max(grupo[-1]["t1"], grupo[0]["t0"] + 0.35)), "estilo": "reels" if reels else "subtitulo",
                      "anim": "punch" if reels else "fade", "pos": "centro" if reels else "abajo"})
        grupo.clear()
    for p in palabras:
        if grupo and (len(grupo) >= maxp or p["t0"] - grupo[-1]["t1"] > 0.5
                      or grupo[-1]["w"].endswith((".", "?", "!", ","))):
            cerrar()
        grupo.append(p)
    cerrar()
    return items


_SIN_ACENTO = {"tambien": "también", "facil": "fácil", "dificil": "difícil", "rapido": "rápido", "rapida": "rápida",
               "unico": "único", "unica": "única", "mas facil": "más fácil", "aqui": "aquí", "asi": "así", "despues": "después",
               "ademas": "además", "numero": "número", "pagina": "página", "musica": "música", "video": "video",
               "ultimo": "último", "ultima": "última", "practico": "práctico", "increible": "increíble",
               "camara": "cámara", "dia": "día", "dias": "días", "telefono": "teléfono", "informacion": "información",
               "promocion": "promoción", "edicion": "edición", "accion": "acción", "atencion": "atención",
               "solucion": "solución", "sesion": "sesión", "version": "versión", "publico": "público",
               "codigo": "código", "exito": "éxito", "mexico": "México", "economico": "económico"}


def ortografia_local(plan: dict) -> list:
    """Correcciones seguras sin IA: palabras repetidas, espacios dobles, signos de apertura y acentos comunes."""
    out = []
    for i, o, _a, _b in _textos(plan):
        t0 = str(o["texto"])
        t = re.sub(r"[ \t]{2,}", " ", t0)
        t = re.sub(r"\b(\w+) \1\b", r"\1", t, flags=re.I)

        def acento(m):
            w = m.group(0)
            r = _SIN_ACENTO.get(w.lower())
            if not r or r.lower() == w.lower():
                return w
            return r.upper() if w.isupper() else (r[0].upper() + r[1:] if w[0].isupper() else r)
        t = re.sub(r"[A-Za-zñÑ]+", acento, t)
        if t.rstrip().endswith("?") and "¿" not in t:
            t = "¿" + t.lstrip()
        if t.rstrip().endswith("!") and "¡" not in t:
            t = "¡" + t.lstrip()
        if t != t0:
            out.append({"i": i, "antes": t0, "texto": t, "origen": "local"})
    return out


def _norm(s) -> str:
    import unicodedata
    s = unicodedata.normalize("NFD", str(s or "").lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def buscar(plan: dict, analisis: dict, palabras: list, q: str, carpeta: str) -> list:
    """Búsqueda por contenido (G1): voz, escenas y etiquetas del análisis, y textos en pantalla."""
    import os
    from . import medios
    nq = _norm(q).strip()
    if len(nq) < 2:
        return []
    out = []
    for m in analisis.get("medios") or []:
        nom = m.get("nombre") or os.path.basename(m.get("ruta") or "")
        for s in (m.get("analisis") or {}).get("segmentos") or []:
            if nq in _norm(s.get("etq")):
                out.append({"tipo": "imagen", "medio": nom, "ruta": m.get("ruta"), "t0": s["t0"], "t1": s["t1"],
                            "texto": s.get("etq")})
        for ln in (m.get("contenido") or {}).get("lineas") or []:
            mt = re.match(r"\s*([\d.]+)-([\d.]+)\s+(.*)", str(ln))
            if mt and nq in _norm(mt.group(3)):
                out.append({"tipo": "escena", "medio": nom, "ruta": m.get("ruta"), "t0": float(mt.group(1)),
                            "t1": float(mt.group(2)), "texto": mt.group(3)})
    ws = [_norm(p["w"]).strip(".,;:!?¿¡\"'") for p in palabras]
    qs = nq.split()
    for k in range(len(ws) - len(qs) + 1):
        if all(qs[j] in ws[k + j] for j in range(len(qs))):
            out.append({"tipo": "voz", "medio": palabras[k]["fuente"], "salida": palabras[k]["t0"], "t0": palabras[k]["t0"],
                        "t1": palabras[k + len(qs) - 1]["t1"],
                        "texto": " ".join(p["w"] for p in palabras[max(0, k - 3):k + len(qs) + 3])})
    for i, o in enumerate(plan.get("overlays") or []):
        if nq in _norm(o.get("texto")):
            out.append({"tipo": "texto", "salida": o.get("t_in", 0), "t0": o.get("t_in", 0), "texto": o.get("texto"), "i": i})
    if plan.get("timeline"):
        rutas = {a: os.path.normcase(medios.resolver_fuente(plan, a, carpeta)[0] or "") for a in plan.get("fuentes") or {}}
        mapa = M.mapa_tiempo(plan)
        for r in out:
            if "salida" in r or not r.get("ruta"):
                continue
            nr = os.path.normcase(os.path.abspath(r["ruta"]))
            for x in mapa:
                tt = x["toma"]
                if tt.get("negro") or rutas.get(tt.get("fuente")) != nr:
                    continue
                s0 = float(tt.get("inicio", 0))
                s1 = s0 + M.consumo_fuente(tt, x["t1"] - x["t0"])
                if s0 <= r["t0"] < s1 or s0 < r["t1"] <= s1:
                    r["salida"] = r3(x["t0"] + max(0.0, r["t0"] - s0) / float(tt.get("velocidad", 1.0) or 1.0))
                    break
    return out[:200]
