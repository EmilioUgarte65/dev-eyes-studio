# -*- coding: utf-8 -*-
"""Plantillas de proyecto (F2-F3, docs/marca.md §3): videos reutilizables con HUECOS para reemplazar medios.

Una plantilla (`deveyes-plantilla/1`) es un JSON con:
    id, nombre, descripcion, icono, formato_video {ancho, alto}, huecos [{id, tipo: video|imagen|medio|audio, rol,
    titulo, nota, dur, opcional}], textos {clave: valor de ejemplo}, cuestionario {…}, plan (esqueleto) y
    overlays relativos a un grupo: {"grupo": "g1", "t_in": 0.2, "t_out": "fin" | s, "texto": "{{producto}}", …}.
Fuentes del esqueleto: "{{hueco:ID}}". Al ARMAR (sin IA) se ponen las rutas, se recortan las tomas a la duración
real de cada medio, se calculan los tiempos absolutos, se sustituyen los {{textos}} y se aplica el kit de marca
(color de acento, logo de cierre y marca de agua). También se puede pasar la plantilla a la IA (cuestionario y
notas de los huecos) con "Crear con IA".

Dónde viven: incluidas en `videostudio\\marca\\plantillas\\` (ids `de.*`), del perfil en `<perfil>\\plantillas\\`
(`usr.*`) y de la empresa en `<empresa>\\plantillas\\` (`emp.*`). Estado de un proyecto creado desde plantilla:
`<proyecto>\\plantilla.json` {plantilla, huecos {id: ruta|null}, textos}.
"""
from __future__ import annotations

import copy
import json
import os
import re
import subprocess
import unicodedata

from . import kit as _kit
from videostudio import legado as _legado

FORMATO = "deveyes-plantilla/1"
DIR_INCLUIDAS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "plantillas")
PREFIJOS = {"incluida": "de.", "perfil": "usr.", "empresa": "emp."}
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_RE_TXT = re.compile(r"\{\{([a-z0-9_]+)\}\}")
MARCA_AGUA_POS = {"esquina_sup_der": ("arriba", "derecha"), "esquina_sup_izq": ("arriba", "izquierda"),
                  "esquina_inf_der": ("abajo", "derecha"), "esquina_inf_izq": ("abajo", "izquierda"),
                  "barra_superior": ("barra_superior", "derecha")}


def _dir(ambito: str) -> str:
    from videostudio import perfiles
    if ambito == "incluida":
        return DIR_INCLUIDAS
    base = perfiles.carpeta_perfil() if ambito == "perfil" else perfiles.dir_empresa()
    d = os.path.join(base, "plantillas")
    os.makedirs(d, exist_ok=True)
    return d


def _slug(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")[:40] or "plantilla"


def _leer(ruta: str) -> dict | None:
    try:
        with open(ruta, encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) and _legado.formato(d.get("formato")) == FORMATO else None
    except (OSError, ValueError):
        return None


def listar() -> list[dict]:
    out = []
    for amb in ("incluida", "empresa", "perfil"):
        try:
            nombres = sorted(os.listdir(_dir(amb)))
        except OSError:
            continue
        for n in nombres:
            if not n.endswith(".json"):
                continue
            d = _leer(os.path.join(_dir(amb), n))
            if not d:
                continue
            fv = d.get("formato_video") or {}
            out.append({"id": PREFIJOS[amb] + n[:-5], "nombre": d.get("nombre") or n[:-5], "ambito": amb,
                        "descripcion": d.get("descripcion", ""), "icono": d.get("icono", "layout-template"),
                        "huecos": [{k: h.get(k) for k in ("id", "tipo", "titulo", "opcional")} for h in d.get("huecos", [])],
                        "textos": d.get("textos", {}), "ancho": fv.get("ancho"), "alto": fv.get("alto"),
                        "duracion": d.get("duracion"), "con_plan": bool(d.get("plan"))})
    return out


def _ruta_de(pid: str) -> tuple[str, str]:
    pid = _legado.id_plugin(pid)          # plantillas incluidas con el prefijo de antes
    for amb, pre in PREFIJOS.items():
        if pid.startswith(pre):
            nombre = pid[len(pre):]
            if not re.fullmatch(r"[a-z0-9_]{1,60}", nombre):
                break
            return amb, os.path.join(_dir(amb), nombre + ".json")
    raise KeyError(f"No existe la plantilla {pid}")


def obtener(pid: str) -> dict:
    amb, r = _ruta_de(pid)
    d = _leer(r)
    if not d:
        raise KeyError(f"No existe la plantilla {pid}")
    d["id"], d["ambito"] = pid, amb
    return d


def borrar(pid: str) -> None:
    amb, r = _ruta_de(pid)
    if amb == "incluida":
        raise ValueError("Las plantillas incluidas no se pueden borrar")
    if not os.path.isfile(r):
        raise KeyError(pid)
    os.remove(r)


# ====================================================================== proyecto desde plantilla
def _estado(proy) -> dict | None:
    try:
        with open(proy.ruta("plantilla.json"), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _guardar_estado(proy, st: dict) -> None:
    with open(proy.ruta("plantilla.json"), "w", encoding="utf-8") as fh:
        json.dump(st, fh, ensure_ascii=False, indent=2)


def estado(proy) -> dict | None:
    """Estado de la plantilla del proyecto para la interfaz (huecos con su archivo y textos)."""
    st = _estado(proy)
    if not st:
        return None
    pl = st["plantilla"]
    huecos = []
    for h in pl.get("huecos", []):
        r = st["huecos"].get(h["id"])
        huecos.append({**{k: h.get(k) for k in ("id", "tipo", "rol", "titulo", "nota", "dur", "opcional")},
                       "ruta": r, "nombre": os.path.basename(r) if r else None, "existe": bool(r and os.path.isfile(r))})
    faltan = [h["id"] for h in huecos if not h["ruta"] and not h.get("opcional")]
    return {"plantilla": {"id": pl.get("id"), "nombre": pl.get("nombre"), "descripcion": pl.get("descripcion")},
            "huecos": huecos, "textos": st.get("textos", {}), "etiquetas": pl.get("etiquetas_textos", {}),
            "faltan": faltan, "listo": not faltan, "armado": st.get("armado"), "con_plan": bool(pl.get("plan"))}


def aplicar_a_proyecto(proy, pid: str) -> dict:
    """Prepara un proyecto recién creado con la plantilla `pid` (cuestionario, estado de huecos y kit de marca)."""
    pl = obtener(pid)
    cu = dict(proy.cuestionario() or {})
    for k, v in (pl.get("cuestionario") or {}).items():
        cu.setdefault(k, v)
    notas = "; ".join(f"{h['id']} = {h.get('titulo', '')}" for h in pl.get("huecos", []))
    cu["notas"] = (cu.get("notas", "") + f"\nCreado con la plantilla «{pl['nombre']}». Huecos: {notas}").strip()
    proy.guardar_cuestionario(cu)
    st = {"plantilla": pl, "huecos": {h["id"]: None for h in pl.get("huecos", [])},
          "textos": dict(pl.get("textos") or {}), "armado": None}
    _guardar_estado(proy, st)
    try:
        from videostudio import perfiles
        perfiles.registrar_reciente("plantillas", pid)
    except Exception:
        pass
    return estado(proy)


def rellenar(proy, hueco: str, ruta: str | None) -> dict:
    """Pone (o quita, con ruta=None) el archivo de un hueco: lo agrega a los medios del proyecto con su rol y nota."""
    st = _estado(proy)
    if not st:
        raise ValueError("Este proyecto no se creó desde una plantilla")
    h = next((x for x in st["plantilla"].get("huecos", []) if x["id"] == hueco), None)
    if not h:
        raise KeyError(f"No existe el hueco {hueco}")
    viejo = st["huecos"].get(hueco)
    if ruta:
        from videostudio.pipeline.proyecto import tipo_por_extension
        t = tipo_por_extension(ruta)
        esperado = {"video": ("video",), "imagen": ("imagen",), "medio": ("video", "imagen"), "audio": ("audio",)}.get(h.get("tipo", "medio"), ())
        if t not in esperado:
            raise ValueError(f"El hueco «{h.get('titulo', hueco)}» espera {' o '.join(esperado)}")
        rol = h.get("rol") or {"video": "video", "imagen": "imagen", "audio": "musica"}[t]
        if t == "video" and rol not in ("video",):
            rol = "video"
        if t == "imagen" and rol not in ("imagen", "logo", "fondo", "personaje", "marca_agua"):
            rol = "imagen"
        m = proy.agregar_medio(ruta, rol=rol, nota=f"Plantilla, hueco {hueco}: {h.get('titulo', '')}. {h.get('nota', '')}".strip())
        st["huecos"][hueco] = m["ruta"]
    else:
        st["huecos"][hueco] = None
    if viejo and viejo != st["huecos"][hueco] and viejo not in st["huecos"].values():
        try:
            proy.quitar_medio(viejo)
        except Exception:
            pass
    _guardar_estado(proy, st)
    return estado(proy)


def poner_textos(proy, textos: dict) -> dict:
    st = _estado(proy)
    if not st:
        raise ValueError("Este proyecto no se creó desde una plantilla")
    for k, v in (textos or {}).items():
        if k in st["textos"]:
            st["textos"][k] = str(v or "")[:200]
    _guardar_estado(proy, st)
    return estado(proy)


def duracion_medio(ruta: str) -> float | None:
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", ruta],
                           capture_output=True, text=True, timeout=20, creationflags=NO_WINDOW)
        return float(r.stdout.strip())
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def _sustituir(o, textos: dict):
    if isinstance(o, str):
        return _RE_TXT.sub(lambda m: str(textos.get(m.group(1), "")), o)
    if isinstance(o, list):
        return [_sustituir(x, textos) for x in o]
    if isinstance(o, dict):
        return {k: _sustituir(v, textos) for k, v in o.items()}
    return o


def construir_plan(pl: dict, huecos: dict, textos: dict, k: dict | None = None, duraciones: dict | None = None) -> dict:
    """Esqueleto + archivos + textos (+ kit) -> plan del motor (sin IA). `duraciones`: {ruta: s} (si falta, ffprobe)."""
    plan = copy.deepcopy(pl["plan"])
    duraciones = dict(duraciones or {})
    tipos = {h["id"]: h for h in pl.get("huecos", [])}
    usados = set()
    fuentes = {}
    for alias, v in (plan.get("fuentes") or {}).items():
        m = re.fullmatch(r"\{\{hueco:([A-Za-z0-9_]+)\}\}", str(v))
        if not m:
            fuentes[alias] = v
            continue
        r = huecos.get(m.group(1))
        if r:
            fuentes[alias] = r if tipos.get(m.group(1), {}).get("tipo") == "audio" or _es_imagen(r) else {"ruta": r}
    plan["fuentes"] = fuentes
    # tomas: quitar las de huecos vacíos (opcionales), recortar a la duración real
    grupos = []
    for g in plan.get("timeline") or []:
        tomas = []
        for t in g.get("tomas") or []:
            f = t.get("fuente")
            if f and f not in fuentes:
                continue
            if f:
                r = fuentes[f]["ruta"] if isinstance(fuentes[f], dict) else fuentes[f]
                usados.add(f)
                if not _es_imagen(r):
                    if r not in duraciones:
                        duraciones[r] = duracion_medio(r)
                    dm = duraciones.get(r)
                    if dm:
                        ini = min(float(t.get("inicio", 0)), max(0.0, dm - 0.5))
                        t["inicio"] = round(ini, 3)
                        t["dur"] = round(max(0.4, min(float(t.get("dur", 2)), dm - ini - 0.05)), 3)
            tomas.append(t)
        if tomas:
            g["tomas"] = tomas
            grupos.append(g)
    plan["timeline"] = grupos
    # tiempos de cada grupo
    ini, t0 = {}, 0.0
    for g in grupos:
        d = sum(float(t.get("dur", 0)) for t in g["tomas"])
        ini[g.get("id")] = (t0, t0 + d)
        t0 += d
    total = round(t0, 3)
    plan.setdefault("proyecto", {})["duracion"] = total
    ovs = []
    for o in pl.get("overlays") or []:
        o = copy.deepcopy(o)
        g = o.pop("grupo", None)
        if g is not None and g not in ini:
            continue
        a, b = ini.get(g, (0.0, total))
        if o.get("imagen") and o["imagen"] not in fuentes:
            continue
        o["t_in"] = round(a + float(o.get("t_in", 0)), 3)
        tout = o.get("t_out", "fin")
        o["t_out"] = round(b if tout == "fin" else min(b, a + float(tout)), 3)
        if o["t_out"] - o["t_in"] >= 0.3:
            ovs.append(o)
    plan["overlays"] = ovs
    plan = _sustituir(plan, textos)
    plan["overlays"] = [o for o in plan["overlays"] if o.get("texto") is None or str(o["texto"]).strip()]
    if "musica" in plan and plan["musica"].get("fuente") not in fuentes:
        plan.pop("musica")
    # kit de marca
    if k:
        col = k.get("colores") or {}
        if col.get("acento") or col.get("primario"):
            plan.setdefault("colores", {})["acento"] = col.get("acento") or col.get("primario")
        logo = (k.get("logo") or {}).get("ruta")
        if logo and os.path.isfile(logo):
            plan["fuentes"]["logo"] = logo
            W = plan["proyecto"].get("ancho", 1920)
            ultimo = list(ini.values())[-1] if ini else (0, total)
            plan["overlays"].append({"imagen": "logo", "ancho": int(W * 0.42), "t_in": round(max(ultimo[0], total - 2.2), 3),
                                     "t_out": total, "anim": "punch", "pos": "centro", "dy": -int(W * 0.12)})
            ma = k.get("marca_agua") or {}
            if ma.get("activa") and total > 4:
                pos, alin = MARCA_AGUA_POS.get(ma.get("pos"), ("arriba", "derecha"))
                plan["proyecto"]["marca_agua"] = {"imagen": "logo", "ancho": int(ma.get("ancho", 190) * W / 1920 * 1.6),
                                                  "desde": 0.8, "hasta": round(max(1.0, total - 2.4), 2),
                                                  "pos": pos, "alinear": alin, "margen": int(40 * W / 1920 * 1.4)}
        tit = (k.get("tipografias_rutas") or {}).get("titulos")
        if tit and os.path.isfile(tit):
            plan.setdefault("tipografias", {})["marca"] = tit
            for o in plan["overlays"]:
                if o.get("texto") and o.get("estilo") in ("titulo", "clave", "cierre", "cumbre"):
                    o["tipografia"] = "marca"
    plan["_plantilla"] = {"id": pl.get("id"), "nombre": pl.get("nombre")}
    return plan


def _es_imagen(r: str) -> bool:
    return os.path.splitext(str(r))[1].lower() in (".png", ".jpg", ".jpeg", ".webp")


def armar(proy, perfil: str | None = None) -> dict:
    """Arma el video SIN IA con los huecos llenos. Guarda una versión del plan ("plantilla") y la devuelve."""
    st = _estado(proy)
    if not st:
        raise ValueError("Este proyecto no se creó desde una plantilla")
    pl = st["plantilla"]
    if not pl.get("plan"):
        raise ValueError("Esta plantilla no trae video armado; usa «Crear con IA»")
    faltan = [h.get("titulo") or h["id"] for h in pl.get("huecos", []) if not st["huecos"].get(h["id"]) and not h.get("opcional")]
    if faltan:
        raise ValueError("Faltan archivos: " + ", ".join(faltan))
    k = _kit.kit_proyecto(proy.carpeta) or _kit.kit_actual()
    huecos = dict(st["huecos"])
    musica_kit = ((k or {}).get("musica_defecto") or {}).get("ruta")
    for h in pl.get("huecos", []):   # hueco de música vacío: la música por defecto del kit de marca
        if h.get("tipo") == "audio" and not huecos.get(h["id"]) and musica_kit and os.path.isfile(musica_kit):
            huecos[h["id"]] = musica_kit
    plan = construir_plan(pl, huecos, st.get("textos") or {}, k)
    errores = []
    try:
        from videostudio.engine.plan import validar_schema
        errores = validar_schema(plan)
    except Exception as e:  # el motor no está disponible: se guarda igual y la validación normal avisará
        errores = []
        plan.setdefault("_notas", []).append(f"sin validar: {e}")
    if errores:
        raise ValueError("La plantilla generó un plan inválido: " + "; ".join(errores[:4]))
    info = proy.guardar_version(plan, "plantilla", desc=f"Armado con la plantilla «{pl.get('nombre')}»",
                                perfil=perfil, validacion={"errores": [], "avisos": []})
    st["armado"] = {"ts": info["ts"], "version": info["n"]}
    _guardar_estado(proy, st)
    return {"version": info, "duracion": plan["proyecto"]["duracion"], "grupos": len(plan["timeline"])}


# ====================================================================== guardar como plantilla (F3)
def guardar_desde_plan(plan: dict, nombre: str, ambito: str = "perfil", desde: float | None = None,
                       hasta: float | None = None, descripcion: str = "", medios: list | None = None) -> dict:
    """Convierte el plan (o el tramo [desde, hasta) por grupos completos) en una plantilla: cada fuente de video o
    imagen se vuelve un hueco, los textos se vuelven campos editables y los overlays quedan relativos a su grupo."""
    if ambito not in ("perfil", "empresa"):
        raise ValueError("Ámbito no válido")
    nombre = (nombre or "").strip()[:60]
    if not nombre:
        raise ValueError("Escribe un nombre para la plantilla")
    tl = plan.get("timeline") or []
    if not tl:
        raise ValueError("El proyecto aún no tiene video")
    ini, t0 = [], 0.0
    for g in tl:
        d = 0.0
        for t in g.get("tomas") or []:
            d += float(t.get("dur") or 0) if "serie" not in t else sum(float(x.get("dur") or 0) for x in t["serie"])
        ini.append((t0, t0 + d))
        t0 += d
    a = 0.0 if desde is None else float(desde)
    b = t0 if hasta is None else float(hasta)
    sel = [i for i, (x, y) in enumerate(ini) if y > a + 1e-6 and x < b - 1e-6]
    if not sel:
        raise ValueError("El tramo elegido no tiene video")
    roles = {os.path.normcase(os.path.abspath(m["ruta"])): m for m in (medios or []) if m.get("ruta")}
    fuentes_plan = plan.get("fuentes") or {}
    nuevas, huecos, alias_hueco = {}, [], {}

    def ruta_de(v):
        return v.get("ruta") if isinstance(v, dict) else v
    grupos = []
    for n_, i in enumerate(sel):
        g = copy.deepcopy(tl[i])
        g["id"] = f"g{n_ + 1}"
        if n_ == 0:
            g["transicion"] = None
        for t in g.get("tomas") or []:
            for tt in (t.get("serie") or [t]):
                f = tt.get("fuente")
                if f and f in fuentes_plan and f not in alias_hueco and f not in ("musica",):
                    r = ruta_de(fuentes_plan[f])
                    hid = f"H{len(huecos) + 1}"
                    alias_hueco[f] = hid
                    m = roles.get(os.path.normcase(os.path.abspath(r))) if r else None
                    tipo = "imagen" if _es_imagen(r or "") else "video"
                    nota = re.sub(r"^Plantilla, hueco [A-Za-z0-9_]+: ", "", (m or {}).get("nota") or "").split(". ")[0].strip()
                    huecos.append({"id": hid, "tipo": tipo, "rol": (m or {}).get("rol") or tipo,
                                   "titulo": (nota or f"{tipo.capitalize()} {len(huecos) + 1}")[:80],
                                   "nota": f"Reemplaza a «{os.path.basename(r or f)}»"})
                    nuevas[hid] = "{{hueco:" + hid + "}}"
                if f in alias_hueco:
                    tt["fuente"] = alias_hueco[f]
        grupos.append(g)
    textos, overlays, n_txt = {}, [], 0
    for o in plan.get("overlays") or []:
        t_in = float(o.get("t_in", 0))
        if not (a - 1e-6 <= t_in < b) or o.get("escena") or o.get("guion"):
            continue
        gi = next((j for j, i in enumerate(sel) if ini[i][0] - 1e-6 <= t_in < ini[i][1]), None)
        if gi is None:
            continue
        o = copy.deepcopy(o)
        g0 = ini[sel[gi]][0]
        o["grupo"] = f"g{gi + 1}"
        o["t_in"] = round(t_in - g0, 3)
        o["t_out"] = round(float(o.get("t_out", t_in + 2)) - g0, 3)
        if o.get("imagen") and o["imagen"] not in alias_hueco:
            if o["imagen"] == "logo":
                continue   # el logo lo pone el kit de marca
            continue
        if o.get("imagen"):
            o["imagen"] = alias_hueco[o["imagen"]]
        if isinstance(o.get("texto"), str) and o["texto"].strip():
            n_txt += 1
            textos[f"texto{n_txt}"] = o["texto"]
            o["texto"] = "{{texto" + str(n_txt) + "}}"
        overlays.append(o)
    pr = {k: v for k, v in (plan.get("proyecto") or {}).items() if k in ("ancho", "alto", "fps", "look", "letterbox", "fundido_entrada", "fundido_salida", "posiciones")}
    esqueleto = {"formato": plan.get("formato", "deveyes/plan@1"), "proyecto": pr, "fuentes": nuevas,
                 "timeline": grupos}
    for k in ("colores", "tipografias", "estilos"):
        if plan.get(k):
            esqueleto[k] = copy.deepcopy(plan[k])
    if plan.get("musica") and fuentes_plan.get(plan["musica"].get("fuente", "musica")):
        huecos.append({"id": "MUSICA", "tipo": "audio", "rol": "musica", "titulo": "Música", "opcional": True})
        esqueleto["fuentes"]["musica"] = "{{hueco:MUSICA}}"
        esqueleto["musica"] = {"fuente": "musica", "volumen": float(plan["musica"].get("volumen", 1.0))}
    dur = round(sum(ini[i][1] - ini[i][0] for i in sel), 2)
    pl = {"formato": FORMATO, "nombre": nombre, "descripcion": descripcion or f"Guardada desde un proyecto ({dur} s)",
          "icono": "bookmark", "formato_video": {"ancho": pr.get("ancho", 1920), "alto": pr.get("alto", 1080)},
          "duracion": dur, "huecos": huecos, "textos": textos,
          "etiquetas_textos": {k: f"Texto {i + 1}" for i, k in enumerate(textos)},
          "cuestionario": {"duracion_s": round(dur)}, "plan": esqueleto, "overlays": overlays}
    base, n = _slug(nombre), 2
    nombre_arch = base
    while os.path.exists(os.path.join(_dir(ambito), nombre_arch + ".json")):
        nombre_arch, n = f"{base}_{n}", n + 1
    with open(os.path.join(_dir(ambito), nombre_arch + ".json"), "w", encoding="utf-8") as fh:
        json.dump(pl, fh, ensure_ascii=False, indent=2)
    return {"id": PREFIJOS[ambito] + nombre_arch, "nombre": nombre, "huecos": len(huecos), "textos": len(textos),
            "duracion": dur}
