# -*- coding: utf-8 -*-
"""Perfil de estilo del usuario: aprende de lo que hace (planes aceptados, ediciones a mano, ajustes pedidos a la
IA, cosas deshechas o descartadas, plugins, formatos y duraciones) y lo resume para la IA y para las plantillas
sin IA. Archivo: <carpeta del perfil>/estilo.json (videostudio.perfiles; override DEVEYES_ESTILO para pruebas).

Semillas (9-nov-2026): `sembrar(perfil_id, "promos_epicas")` llena el perfil con gustos de partida (estilo/semillas/*.json)
sin pisar nada de lo que el perfil ya tenga (a mano o aprendido); repetirla no cambia nada."""
from __future__ import annotations

import copy
import datetime as _dt
import json
import math
import os
import re
import threading
from collections import Counter
from videostudio import legado as _legado

FORMATO = "deveyes-estilo/1"
_LOCK = threading.RLock()
CONTADORES = ("tipografias", "colores", "colores_acento", "estilos_texto", "posiciones", "anims_texto",
              "transiciones", "transiciones_evitadas", "efectos", "efectos_evitados", "looks", "luts", "musica",
              "cierres", "logos", "formatos", "frases", "palabras", "plugins", "plugins_creados", "descartes")
NUMEROS = ("tamano_texto", "dur_toma", "beats_por_toma", "dur_video", "dur_transicion", "bpm", "cortes_por_min")
MANUAL = ("tipografia", "color_texto", "color_acento", "tamano_texto", "posicion_texto", "anim_texto",
          "transicion", "dur_transicion", "dur_toma", "efectos", "evitar", "lut", "formato", "duracion", "musica",
          "cierre", "logo", "notas")
_VACIAS = {"de", "la", "el", "los", "las", "que", "y", "a", "en", "un", "una", "con", "por", "para", "más", "mas",
           "pon", "ponle", "haz", "hazlo", "quiero", "del", "al", "lo", "le", "se", "me", "es", "su", "sus", "muy",
           "este", "esta", "eso", "esto", "otra", "otro", "vez", "todo", "todos", "poco", "pero", "como", "sin"}
_COLORES_BASE = {"blanco": "#FFFFFF", "white": "#FFFFFF", "negro": "#000000", "black": "#000000",
                 "acento": "#FFD23F", "amarillo": "#FFD23F"}
_ESTILOS_BASE_TAM = {"barra": 130, "acento": 130, "frase": 110, "cumbre": 190, "clave": 250, "titulo": 150,
                     "cierre": 80, "presenta": 54}


def ruta(pid: str | None = None) -> str:
    """estilo.json del perfil `pid` (None = el activo). DEVEYES_ESTILO (pruebas) manda siempre."""
    r = os.environ.get("DEVEYES_ESTILO")
    if r:
        return r
    from videostudio.perfiles import carpeta_perfil
    return os.path.join(carpeta_perfil(pid), "estilo.json")


def ahora() -> str:
    return _dt.datetime.now().isoformat(timespec="seconds")


def nuevo() -> dict:
    return {"formato": FORMATO, "aprendizaje": True, "creado": ahora(), "actualizado": ahora(),
            "eventos": {}, "c": {k: {} for k in CONTADORES}, "num": {k: {"n": 0, "s": 0.0, "s2": 0.0} for k in NUMEROS},
            "manual": {}, "recientes": []}


def _completar(d: dict) -> dict:
    base = nuevo()
    for k, v in base.items():
        d.setdefault(k, v)
    for k in CONTADORES:
        d["c"].setdefault(k, {})
    for k in NUMEROS:
        d["num"].setdefault(k, {"n": 0, "s": 0.0, "s2": 0.0})
    return d


def cargar(pid: str | None = None) -> dict:
    with _LOCK:
        try:
            with open(ruta(pid), encoding="utf-8") as fh:
                d = json.load(fh)
            if isinstance(d, dict) and _legado.formato(d.get("formato")) == FORMATO:
                d["formato"] = FORMATO                     # perfiles guardados con el nombre de antes (legado.py)
                if isinstance(d.get("semillas"), dict):
                    d["semillas"] = {_legado.semilla(k): v for k, v in d["semillas"].items()}
                return _completar(d)
        except (OSError, ValueError):
            pass
        return nuevo()


def guardar(d: dict, pid: str | None = None) -> None:
    with _LOCK:
        d["actualizado"] = ahora()
        p = ruta(pid)
        os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
        tmp = p + f".tmp{os.getpid()}"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(d, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, p)


# ============================================================================================== registro
def _inc(d: dict, cont: str, clave, peso: float = 1.0) -> None:
    if clave is None or clave == "":
        return
    k = str(clave)[:80]
    c = d["c"][cont]
    c[k] = round(c.get(k, 0) + peso, 3)
    if len(c) > 200:   # poda: se quedan los 150 más usados
        for kk, _ in sorted(c.items(), key=lambda x: x[1])[: len(c) - 150]:
            del c[kk]


def _num(d: dict, clave: str, v) -> None:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        return
    x = d["num"][clave]
    x["n"] += 1
    x["s"] = round(x["s"] + v, 4)
    x["s2"] = round(x["s2"] + v * v, 4)


def _formato(ancho, alto) -> str:
    try:
        r = ancho / alto
    except (TypeError, ZeroDivisionError):
        return ""
    for nom, v in (("16:9", 16 / 9), ("9:16", 9 / 16), ("1:1", 1.0), ("4:5", 0.8), ("21:9", 21 / 9), ("4:3", 4 / 3)):
        if abs(r - v) < 0.03:
            return nom
    return f"{ancho}x{alto}"


def _nombre_efecto(e):
    if isinstance(e, str):
        return e.split("?", 1)[0]
    if isinstance(e, dict):
        return e.get("efecto") or (("preset:" + e["preset"]) if e.get("preset") else None)
    return None


def _tipo_transicion(tr):
    if isinstance(tr, str):
        return tr.split("?", 1)[0], 0.4
    if isinstance(tr, dict) and tr.get("tipo"):
        return str(tr["tipo"]).split("?", 1)[0], tr.get("dur", 0.4)
    return None, None


def _base_ruta(v) -> str:
    if isinstance(v, dict):
        v = v.get("ruta", "")
    return os.path.basename(str(v or "")).rsplit(".", 1)[0][:60]


def _de_plan(d: dict, plan: dict, peso: float = 1.0) -> None:
    pr = plan.get("proyecto") or {}
    ancho, alto = pr.get("ancho", 1920), pr.get("alto", 1080)
    _inc(d, "formatos", _formato(ancho, alto), peso)
    esc = 1920.0 / max(ancho, alto) if max(ancho, alto) else 1.0
    look = pr.get("look")
    if isinstance(look, dict) and look:
        _inc(d, "looks", ",".join(f"{k}={look[k]}" for k in sorted(look))[:80], peso)
    colores = {**_COLORES_BASE, **(plan.get("colores") or {})}
    estilos = plan.get("estilos") or {}
    tipos = plan.get("tipografias") or {}
    musica = plan.get("musica") or {}
    fuentes = plan.get("fuentes") or {}
    bpm = musica.get("bpm")
    if musica.get("fuente"):
        _inc(d, "musica", _base_ruta(fuentes.get(musica["fuente"], musica["fuente"])), peso)
    _num(d, "bpm", bpm)
    spb = 60.0 / bpm if bpm else None
    total, n_tomas = 0.0, 0
    for g in plan.get("timeline", []) or []:
        tipo, dur = _tipo_transicion(g.get("transicion"))
        if tipo:
            _inc(d, "transiciones", tipo, peso)
            _num(d, "dur_transicion", dur)
        for e in g.get("efectos") or []:
            _inc(d, "efectos", _nombre_efecto(e), peso)
        for t in g.get("tomas", []) or []:
            reps = len(t.get("serie") or []) or 1
            dt = t.get("dur")
            if dt is None and t.get("beats") and spb:
                dt = t["beats"] * spb
            if isinstance(dt, (int, float)):
                for _ in range(reps):
                    _num(d, "dur_toma", dt)
                    if spb:
                        _num(d, "beats_por_toma", dt / spb)
                total += dt * reps
                n_tomas += reps
            for e in t.get("efectos") or []:
                n = _nombre_efecto(e)
                _inc(d, "efectos", n, peso)
                if isinstance(e, dict) and n == "lut":
                    _inc(d, "luts", e.get("nombre"), peso)
    for e in plan.get("efectos") or []:
        n = _nombre_efecto(e)
        _inc(d, "efectos", n, peso)
        if isinstance(e, dict) and n == "lut":
            _inc(d, "luts", e.get("nombre"), peso)
    if total > 0:
        _num(d, "dur_video", pr.get("duracion") or total)
        _num(d, "cortes_por_min", n_tomas / total * 60)
    ovs = plan.get("overlays") or []
    fin = pr.get("duracion") or total
    for o in ovs:
        if not isinstance(o, dict):
            continue
        if o.get("texto"):
            st = estilos.get(o.get("estilo"), {}) if o.get("estilo") else {}
            tipo_letra = o.get("tipografia") or st.get("tipografia") or "titulo"
            _inc(d, "tipografias", tipos.get(tipo_letra, tipo_letra) if tipo_letra != "titulo" else "titulo", peso)
            col = o.get("color") or st.get("color")
            if col is None and o.get("estilo") in ("acento", "clave", "cierre"):
                col = "acento"
            col = colores.get(col, col) if col else "#FFFFFF"
            _inc(d, "colores", str(col).upper(), peso)
            if o.get("estilo") in ("acento", "clave", "cierre") or (col and str(col).upper() != "#FFFFFF"):
                _inc(d, "colores_acento", str(col).upper(), peso)
            _inc(d, "estilos_texto", o.get("estilo"), peso)
            _inc(d, "posiciones", o.get("pos") or "centro", peso)
            _inc(d, "anims_texto", o.get("anim"), peso)
            tam = o.get("tamano") or st.get("tamano") or _ESTILOS_BASE_TAM.get(o.get("estilo"))
            if isinstance(tam, (int, float)):
                _num(d, "tamano_texto", tam * esc)
            t_in = o.get("t_in")
            if o.get("estilo") == "cierre":
                _inc(d, "cierres", str(o["texto"])[:60], 2 * peso)
            elif isinstance(t_in, (int, float)) and fin and fin > 8 and t_in >= fin - 3:
                _inc(d, "cierres", str(o["texto"])[:60], peso)
        elif o.get("imagen"):
            _inc(d, "logos", _base_ruta(fuentes.get(o["imagen"], o["imagen"])), peso)
    ma = pr.get("marca_agua")
    if isinstance(ma, dict) and ma.get("imagen"):
        _inc(d, "logos", _base_ruta(fuentes.get(ma["imagen"], ma["imagen"])), peso)
    try:
        from videostudio.plugins import refs_en_plan
        for r in refs_en_plan(plan):
            _inc(d, "plugins", r.split("@")[0], peso)
    except Exception:
        pass


def _frase(d: dict, texto: str) -> None:
    t = re.sub(r"\s+", " ", str(texto or "").strip().lower())[:200]
    if not t:
        return
    _inc(d, "frases", t[:80])
    for w in re.findall(r"[a-záéíóúñü0-9]{4,}", t):
        if w not in _VACIAS:
            _inc(d, "palabras", w)


def _nombres_en(x) -> Counter:
    """Efectos y transiciones presentes en un fragmento de plan (para detectar lo que se quitó)."""
    c = Counter()

    def rec(o):
        if isinstance(o, dict):
            if "efecto" in o:
                c["efecto:" + str(o["efecto"])] += 1
            if "preset" in o:
                c["efecto:preset:" + str(o["preset"])] += 1
            if "transicion" in o:
                tp, _ = _tipo_transicion(o["transicion"])
                if tp:
                    c["transicion:" + tp] += 1
            for k, v in o.items():
                if k == "efectos" and isinstance(v, list):
                    for e in v:
                        if isinstance(e, str):
                            c["efecto:" + e] += 1
                        else:
                            rec(e)
                elif k != "transicion":
                    rec(v)
        elif isinstance(o, list):
            for v in o:
                rec(v)
    rec(x)
    return c


def registrar(evento: str, datos=None) -> bool:
    """Registra un evento de uso. Devuelve False si el aprendizaje está en pausa.

    Eventos reconocidos (datos):
      plan_aceptado / plan_final  {"plan": plan_crudo}  (o el plan directamente)
      edicion_manual              {"antes": obj|None, "despues": obj|None, "desc": str}  (overlay, grupo, plan...)
      ajuste_ia                   {"texto": "lo que pidió el usuario"}
      deshacer / descartado       {"tipo": "efecto"|"transicion"|"texto"|..., "nombre": str}  o {"antes","despues"}
      plugin_creado / plugin_usado / plugin_aceptado / plugin_descartado   {"id": ..., "tipo": ...}
      render / exportar           {"ancho", "alto", "duracion"}
      musica_elegida / logo / cierre   {"nombre": ...}
    Cualquier otro evento solo se cuenta."""
    with _LOCK:
        d = cargar()
        if not d.get("aprendizaje", True):
            return False
        datos = datos if datos is not None else {}
        d["eventos"][evento] = d["eventos"].get(evento, 0) + 1
        resumen = ""
        if evento in ("plan_aceptado", "plan_final", "plan", "video_funciono"):
            plan = datos.get("plan", datos) if isinstance(datos, dict) else {}
            if isinstance(plan, dict) and plan.get("timeline") is not None:
                # "este video funcionó" (métricas, docs/perfiles.md §5) pesa el triple que un plan aceptado
                _de_plan(d, plan, 3.0 if evento == "video_funciono" else 1.0)
                resumen = f"{len(plan.get('timeline') or [])} grupos"
                if evento == "video_funciono":
                    resumen = "funcionó: " + (str(datos.get("nombre") or "") + " " + str(datos.get("nota") or "")).strip()[:70]
        elif evento == "edicion_manual":
            antes, despues = datos.get("antes"), datos.get("despues")
            quitados = _nombres_en(antes) - _nombres_en(despues)
            for k in quitados:
                tipo, _, nom = k.partition(":")
                _inc(d, "efectos_evitados" if tipo == "efecto" else "transiciones_evitadas", nom)
            if isinstance(despues, dict):
                if despues.get("texto") is not None or despues.get("timeline") is not None:
                    _de_plan(d, {"overlays": [despues]} if despues.get("texto") is not None else despues, 0.5)
                else:
                    for k, v in (_nombres_en(despues) - _nombres_en(antes)).items():
                        tipo, _, nom = k.partition(":")
                        _inc(d, "efectos" if tipo == "efecto" else "transiciones", nom, 0.5)
            resumen = str(datos.get("desc", ""))[:80]
        elif evento in ("ajuste_ia", "ajuste", "pedido_ia"):
            _frase(d, datos.get("texto") if isinstance(datos, dict) else datos)
            resumen = str(datos.get("texto") if isinstance(datos, dict) else datos)[:80]
        elif evento in ("deshacer", "descartado", "descarte"):
            tipo, nom = datos.get("tipo"), datos.get("nombre")
            if tipo == "transicion" and nom:
                _inc(d, "transiciones_evitadas", nom)
            elif tipo in ("efecto", "preset") and nom:
                _inc(d, "efectos_evitados", nom)
            elif nom:
                _inc(d, "descartes", f"{tipo}:{nom}")
            if "antes" in datos:
                for k in _nombres_en(datos.get("antes")) - _nombres_en(datos.get("despues")):
                    tp, _, n = k.partition(":")   # lo que el deshacer QUITÓ (estaba antes y ya no está)
                    _inc(d, "efectos_evitados" if tp == "efecto" else "transiciones_evitadas", n)
            resumen = f"{tipo}:{nom}"
        elif evento.startswith("plugin_"):
            pid = (datos.get("id") or datos.get("ref") or "").split("@")[0]
            if evento in ("plugin_creado", "plugin_aceptado"):
                _inc(d, "plugins_creados", pid)
            elif evento == "plugin_usado":
                _inc(d, "plugins", pid)
            elif evento == "plugin_descartado":
                _inc(d, "descartes", f"plugin:{pid}")
            resumen = pid
        elif evento in ("render", "exportar"):
            _inc(d, "formatos", _formato(datos.get("ancho"), datos.get("alto")))
            _num(d, "dur_video", datos.get("duracion"))
        elif evento in ("musica_elegida", "logo", "cierre"):
            cont = {"musica_elegida": "musica", "logo": "logos", "cierre": "cierres"}[evento]
            _inc(d, cont, datos.get("nombre"))
        d["recientes"] = ([{"ts": ahora(), "evento": evento, "resumen": resumen}] + d["recientes"])[:30]
        guardar(d)
        return True


# ============================================================================================== resumen
def _top(c: dict, n: int = 3, menos: dict | None = None, minimo: float = 0.5) -> list:
    menos = menos or {}
    items = [(k, v - 1.5 * menos.get(k, 0)) for k, v in c.items()]
    return [k for k, v in sorted(items, key=lambda x: -x[1]) if v >= minimo][:n]


def _media(x: dict):
    return round(x["s"] / x["n"], 2) if x.get("n") else None


def resumen(d: dict | None = None) -> dict:
    d = d or cargar()
    c, num, man = d["c"], d["num"], d.get("manual") or {}
    ev_t = c["transiciones_evitadas"]
    ev_e = c["efectos_evitados"]
    r = {
        "n_planes": d["eventos"].get("plan_aceptado", 0) + d["eventos"].get("plan_final", 0),
        "n_funcionaron": d["eventos"].get("video_funciono", 0),
        "n_eventos": sum(d["eventos"].values()),
        "tipografia": (_top(c["tipografias"], 1) or [None])[0],
        "colores": _top(c["colores"], 3),
        "color_acento": (_top(c["colores_acento"], 1) or [None])[0],
        "tamano_texto": _media(num["tamano_texto"]),
        "posicion_texto": (_top(c["posiciones"], 1) or [None])[0],
        "anims_texto": _top(c["anims_texto"], 3),
        "dur_toma": _media(num["dur_toma"]),
        "beats_por_toma": _media(num["beats_por_toma"]),
        "cortes_por_min": _media(num["cortes_por_min"]),
        "transiciones": _top(c["transiciones"], 3, ev_t),
        "dur_transicion": _media(num["dur_transicion"]),
        "transiciones_evitadas": _top(ev_t, 3, minimo=1),
        "efectos": _top(c["efectos"], 5, ev_e),
        "efectos_evitados": _top(ev_e, 4, minimo=1),
        "looks": _top(c["looks"], 2) + _top(c["luts"], 2),
        "musica": _top(c["musica"], 2),
        "bpm": _media(num["bpm"]),
        "cierre": (_top(c["cierres"], 1) or [None])[0],
        "logo": (_top(c["logos"], 1) or [None])[0],
        "formato": (_top(c["formatos"], 1) or [None])[0],
        "duracion": _media(num["dur_video"]),
        "frases": [k for k, v in sorted(c["frases"].items(), key=lambda x: -x[1]) if v >= 2][:4],
        "palabras": [k for k, v in sorted(c["palabras"].items(), key=lambda x: -x[1]) if v >= 2][:6],
        "plugins": _top({**c["plugins"], **{k: v + c["plugins"].get(k, 0) for k, v in c["plugins_creados"].items()}}, 4),
    }
    for k in MANUAL:   # lo que el usuario fijó a mano manda
        v = man.get(k)
        if v not in (None, "", []):
            if k in ("efectos",) and isinstance(v, list):
                r["efectos"] = v + [e for e in r["efectos"] if e not in v]
            elif k == "evitar":
                r["evitar"] = v
            elif k == "transicion":
                r["transiciones"] = [v] + [t for t in r["transiciones"] if t != v]
            elif k == "lut":
                r["looks"] = [v] + [x for x in r["looks"] if x != v]
            elif k == "anim_texto":
                r["anims_texto"] = [v] + [x for x in r["anims_texto"] if x != v]
            elif k == "musica":   # lista, como lo aprendido (un texto suelto se unía letra por letra en el resumen)
                vs = [str(x) for x in v] if isinstance(v, list) else [str(v)]
                r["musica"] = vs + [x for x in r["musica"] if x not in vs]
            else:
                r[k] = v
    if man.get("notas"):
        r["notas"] = man["notas"]
    return r


def resumen_para_ia(corto: bool = False, maximo: int = 1400) -> str:
    """Texto compacto (< 400 tokens; ~1400 caracteres) para inyectarlo en la sesión de Claude. '' si no hay datos."""
    d = cargar()
    r = resumen(d)
    if not r["n_eventos"] and not d.get("manual"):
        return ""
    p = []
    if r.get("formato") or r.get("duracion"):
        p.append("formato " + " ".join(x for x in (r.get("formato") or "",
                                                     f"~{round(r['duracion'])} s" if r.get("duracion") else "") if x))
    if r.get("tipografia") or r.get("colores"):
        p.append("textos: " + ", ".join(x for x in (
            r.get("tipografia"), "colores " + "/".join(r["colores"]) if r.get("colores") else "",
            f"acento {r['color_acento']}" if r.get("color_acento") else "",
            f"~{round(r['tamano_texto'])} px (ref. 1920)" if r.get("tamano_texto") else "",
            f"en {r['posicion_texto']}" if r.get("posicion_texto") else "",
            "anim " + "/".join(r["anims_texto"]) if r.get("anims_texto") else "") if x))
    if r.get("dur_toma"):
        p.append(f"ritmo: toma media {r['dur_toma']} s" + (f" (~{r['beats_por_toma']} beats por corte)" if r.get("beats_por_toma") else "")
                 + (f", {round(r['cortes_por_min'])} cortes/min" if r.get("cortes_por_min") else ""))
    if r.get("transiciones") or r.get("transiciones_evitadas"):
        p.append("transiciones: " + ", ".join(r.get("transiciones") or ["corte"])
                 + (f" (~{r['dur_transicion']} s)" if r.get("dur_transicion") else "")
                 + (f"; evita {', '.join(r['transiciones_evitadas'])}" if r.get("transiciones_evitadas") else ""))
    if r.get("efectos") or r.get("efectos_evitados"):
        p.append("efectos: " + ", ".join(r.get("efectos") or ["pocos"])
                 + (f"; evita {', '.join(r['efectos_evitados'])}" if r.get("efectos_evitados") else ""))
    if r.get("evitar"):
        p.append("NUNCA: " + ", ".join(map(str, r["evitar"]))[:160])
    if r.get("looks"):
        p.append("look: " + ", ".join(r["looks"])[:120])
    if not corto:
        if r.get("musica"):
            p.append("música: " + ", ".join(r["musica"]) + (f" (~{round(r['bpm'])} bpm)" if r.get("bpm") else ""))
        if r.get("cierre"):
            p.append(f"cierre típico: \"{r['cierre']}\"")
        if r.get("logo"):
            p.append(f"logo: {r['logo']}")
        if r.get("frases") or r.get("palabras"):
            p.append("pide seguido: " + "; ".join([f"\"{f}\"" for f in r.get("frases", [])] + r.get("palabras", []))[:220])
        if r.get("plugins"):
            p.append("plugins favoritos: " + ", ".join(r["plugins"]))
        if r.get("notas"):
            p.append("notas: " + str(r["notas"])[:200])
    fun = f", {r['n_funcionaron']} marcados como «funcionó», que pesan más" if r.get("n_funcionaron") else ""
    base = f"Estilo del usuario (de {r['n_planes']} planes{fun}; úsalo salvo que pida otra cosa): " if not corto else ""
    s = base + "; ".join(p) + "."
    return s if len(s) <= maximo else s[: maximo - 1] + "…"


def defaults_plantilla() -> dict:
    """Valores para las plantillas SIN IA, partiendo de las preferencias (con defaults de la app si no hay datos)."""
    r = resumen()
    ancho, alto = {"9:16": (1080, 1920), "1:1": (1080, 1080), "4:5": (1080, 1350)}.get(r.get("formato") or "", (1920, 1080))
    tr = (r.get("transiciones") or [None])[0]
    efs = [e for e in (r.get("efectos") or []) if e not in (r.get("efectos_evitados") or [])
           and e not in (r.get("evitar") or [])][:3]
    return {
        "tipografia": r.get("tipografia") or "titulo",
        "color_texto": (r.get("colores") or ["#FFFFFF"])[0],
        "color_acento": r.get("color_acento") or "#FFD23F",
        "tamano_texto": round(r["tamano_texto"]) if r.get("tamano_texto") else 130,
        "posicion_texto": r.get("posicion_texto") or "barra_inferior",
        "anim_texto": (r.get("anims_texto") or ["punch"])[0],
        "dur_toma": r.get("dur_toma") or 2.0,
        "beats_por_toma": round(r["beats_por_toma"]) if r.get("beats_por_toma") else 4,
        "transicion": {"tipo": tr, "dur": r.get("dur_transicion") or 0.4} if tr else None,
        "efectos": efs,
        "lut": next((x for x in (r.get("looks") or []) if "=" not in x), None),
        "formato": {"ancho": ancho, "alto": alto, "nombre": r.get("formato") or "16:9"},
        "duracion": r.get("duracion") or 30,
        "musica": (r.get("musica") or [None])[0],
        "cierre": r.get("cierre"),
        "logo": r.get("logo"),
    }


# ============================================================================================== gestión
def pausar(pausado: bool = True) -> dict:
    with _LOCK:
        d = cargar()
        d["aprendizaje"] = not pausado
        guardar(d)
        return d


def editar(cambios: dict) -> dict:
    """Fija preferencias a mano (claves de MANUAL; None o "" borra la preferencia)."""
    malas = [k for k in cambios if k not in MANUAL]
    if malas:
        raise ValueError(f"claves no editables: {', '.join(malas)} (válidas: {', '.join(MANUAL)})")
    with _LOCK:
        d = cargar()
        for k, v in cambios.items():
            if v in (None, "", []):
                d["manual"].pop(k, None)
            else:
                d["manual"][k] = v
        guardar(d)
        return d


def olvidar(contador: str, clave: str) -> dict:
    """Borra un dato aprendido concreto (p. ej. olvidar('efectos', 'vhs'))."""
    with _LOCK:
        d = cargar()
        if contador in d["c"]:
            d["c"][contador].pop(clave, None)
        guardar(d)
        return d


def borrar() -> dict:
    """Borra todo lo aprendido (conserva la pausa)."""
    with _LOCK:
        pausa = cargar().get("aprendizaje", True)
        d = nuevo()
        d["aprendizaje"] = pausa
        guardar(d)
        return d


def exportar(destino: str) -> str:
    d = cargar()
    with open(destino, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=1)
    return destino


# ============================================================================================== semillas
DIR_SEMILLAS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "semillas")
_RE_SEMILLA = re.compile(r"^[a-z0-9_]{1,40}$")
# clave manual -> clave de resumen() con lo aprendido: si el perfil ya aprendió algo ahí, la semilla no lo pisa
_APRENDIDO = {"tipografia": "tipografia", "color_texto": "colores", "color_acento": "color_acento",
              "tamano_texto": "tamano_texto", "posicion_texto": "posicion_texto", "anim_texto": "anims_texto",
              "transicion": "transiciones", "dur_transicion": "dur_transicion", "dur_toma": "dur_toma",
              "efectos": "efectos", "lut": "looks", "formato": "formato", "duracion": "duracion", "musica": "musica",
              "cierre": "cierre", "logo": "logo"}


def leer_semilla(nombre: str) -> dict:
    """estilo/semillas/<nombre>.json: un `deveyes-estilo/1` con `manual` (claves de MANUAL), `version` y `descripcion`."""
    nombre = _legado.semilla(nombre)
    if not _RE_SEMILLA.match(str(nombre or "")):
        raise ValueError(f"nombre de semilla no válido: {nombre!r}")
    archivo = os.path.join(DIR_SEMILLAS, f"{nombre}.json")
    if not os.path.isfile(archivo):
        raise ValueError(f"no existe la semilla {nombre!r}")
    with open(archivo, encoding="utf-8") as fh:
        s = json.load(fh)
    if not isinstance(s, dict) or _legado.formato(s.get("formato")) != FORMATO or not isinstance(s.get("manual"), dict):
        raise ValueError(f"la semilla {nombre!r} no es un perfil de estilo ({FORMATO}) con «manual»")
    malas = [k for k in s["manual"] if k not in MANUAL]
    if malas:
        raise ValueError(f"la semilla {nombre!r} trae claves no editables: {', '.join(malas)}")
    return s


def semillas() -> list[dict]:
    """Semillas disponibles: [{id, version, descripcion, claves}]."""
    out = []
    try:
        nombres = sorted(os.listdir(DIR_SEMILLAS))
    except OSError:
        return out
    for n in nombres:
        if not n.endswith(".json"):
            continue
        try:
            s = leer_semilla(n[:-5])
        except (OSError, ValueError):
            continue   # archivo ajeno o roto: no se ofrece
        out.append({"id": n[:-5], "version": s.get("version", 1), "descripcion": s.get("descripcion", ""),
                    "claves": sorted(s["manual"])})
    return out


def sembrar(perfil_id: str | None = None, semilla: str = "promos_epicas", forzar: bool = False) -> dict:
    """Siembra los gustos de `semilla` en el perfil `perfil_id` (None = el activo) SIN pisar nada:
      * una clave que el perfil ya fijó a mano, o en la que ya aprendió algo de sus videos, se queda como está;
      * `evitar` se une (se agregan solo los que falten);
      * idempotente: si esa semilla (misma versión) ya se sembró, no cambia nada (`forzar=True` la vuelve a pasar,
        con las mismas reglas de no pisar).
    Devuelve {semilla, perfil, ya_sembrada, aplicadas: {clave: valor}, omitidas: {clave: por qué}}.
    ValueError si la semilla o el perfil no existen."""
    semilla = _legado.semilla(semilla)
    s = leer_semilla(semilla)
    if perfil_id and not os.environ.get("DEVEYES_ESTILO"):
        from videostudio.perfiles import existe
        if not existe(perfil_id):
            raise ValueError(f"no existe el perfil {perfil_id!r}")
    version = s.get("version", 1)
    with _LOCK:
        d = cargar(perfil_id)
        hechas = d.get("semillas") if isinstance(d.get("semillas"), dict) else {}
        previa = hechas.get(semilla) or {}
        if previa.get("version") == version and not forzar:
            return {"semilla": semilla, "perfil": perfil_id, "ya_sembrada": True, "aplicadas": {}, "omitidas": {},
                    "fecha": previa.get("fecha")}
        aprendido = resumen({**d, "manual": {}})   # solo lo aprendido (sin lo fijado a mano)
        man = d["manual"]
        aplicadas, omitidas = {}, {}
        for k, v in s["manual"].items():
            if v in (None, "", []):
                continue
            actual = man.get(k)
            if k == "evitar":
                previo = list(actual) if isinstance(actual, list) else ([actual] if actual else [])
                nuevos = [x for x in (v if isinstance(v, list) else [v]) if x not in previo]
                if nuevos:
                    man[k] = previo + nuevos
                    aplicadas[k] = nuevos
                else:
                    omitidas[k] = "ya estaban"
            elif actual not in (None, "", []):
                omitidas[k] = "ya lo tenía fijado a mano"
            elif _APRENDIDO.get(k) and aprendido.get(_APRENDIDO[k]) not in (None, "", []):
                omitidas[k] = "ya lo aprendió de sus videos"
            else:
                man[k] = copy.deepcopy(v)
                aplicadas[k] = v
        hechas[semilla] = {"version": version, "fecha": ahora(), "claves": sorted(aplicadas)}
        d["semillas"] = hechas
        d["recientes"] = ([{"ts": ahora(), "evento": "semilla", "resumen": f"{semilla}: {len(aplicadas)} gustos"}]
                          + d["recientes"])[:30]
        guardar(d, perfil_id)
        return {"semilla": semilla, "perfil": perfil_id, "ya_sembrada": False, "aplicadas": aplicadas,
                "omitidas": omitidas}


def importar(origen: str, mezclar: bool = False) -> dict:
    with open(origen, encoding="utf-8") as fh:
        nuevo_d = json.load(fh)
    if not isinstance(nuevo_d, dict) or _legado.formato(nuevo_d.get("formato")) != FORMATO:
        raise ValueError(f"no es un perfil de estilo ({FORMATO})")
    nuevo_d = _completar(nuevo_d)
    with _LOCK:
        if mezclar:
            d = cargar()
            for k in CONTADORES:
                for kk, v in nuevo_d["c"][k].items():
                    d["c"][k][kk] = round(d["c"][k].get(kk, 0) + v, 3)
            for k in NUMEROS:
                for kk in ("n", "s", "s2"):
                    d["num"][k][kk] += nuevo_d["num"][k][kk]
            for k, v in nuevo_d.get("eventos", {}).items():
                d["eventos"][k] = d["eventos"].get(k, 0) + v
            for k, v in nuevo_d.get("manual", {}).items():
                d["manual"].setdefault(k, v)
        else:
            d = copy.deepcopy(nuevo_d)
        guardar(d)
        return d
