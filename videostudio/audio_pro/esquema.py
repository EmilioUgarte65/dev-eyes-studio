# -*- coding: utf-8 -*-
"""Forma de la sección `audio_pro` del plan: valores por defecto, validación y normalización.

    from videostudio.audio_pro.esquema import validar, normalizar
    errores = validar(plan_raw.get("audio_pro"), "plan.audio_pro")
    spec = normalizar(plan_raw["audio_pro"])          # dict completo con todos los defectos

Ejemplo (entrevista 9:16):
    {"voz": {"cadena": "entrevista", "nivelar_por": "hablante", "lufs_voz": -16, "microfundido_ms": 12},
     "musica": {"fuente": "M1", "al_beat": true, "entra": {"cue": "c_gancho", "en": "tiempo_fuerte"},
                "termina": {"golpe_final": "fin"}, "ducking": {"modo": "envolvente", "profundidad_db": 12,
                "hueco_1_4k_db": 4}},
     "sfx": {"bus": "auto", "desamontonar": {"ventana_s": 0.12, "max_simultaneos": 2},
             "prohibidos_al_final": ["ding", "victoria", "campanita"]},
     "swells": [{"cue": "c_no", "tipo": "subida", "dur": 1.2}], "silencios_dramaticos": [{"cue": "c_no", "dur": 0.35}],
     "voz_sobre_resto_db": 10}
"""
from __future__ import annotations

import copy

CADENAS = ("entrevista", "locucion", "celular", "limpia", "ninguna")
NIVELAR = ("hablante", "fuente", "toma", "ninguno")
MODOS_DUCK = ("envolvente", "tramos", "ninguno")
BUS_SFX = ("auto", "solo_lista", "ninguno")

# sonidos que el usuario rechazó al final (campanitas, fanfarrias, latidos): SIEMPRE prohibidos en los últimos 3 s
PROHIBIDOS_SIEMPRE = ("ding", "campanita", "campana", "chime", "bell", "fanfarria", "victoria", "latido",
                      "heartbeat", "jingle")
# prohibidos por defecto (se pueden permitir con `sfx.permitir_al_final`): suenan a timbre o a fanfarria
PROHIBIDOS_DEFECTO = PROHIBIDOS_SIEMPRE + ("exito", "notificacion", "logro")

DEFECTOS = {
    "activo": True,
    "voz": {"cadena": "entrevista", "nivelar_por": "hablante", "lufs_voz": -16.0, "microfundido_ms": 12.0,
            "fuentes": "auto", "pistas": [], "velocidad": "silenciar", "denoise": None},
    "musica": {"fuente": None, "original": None, "al_beat": True,
               "entra": {"t": None, "cue": None, "en": "tiempo_fuerte", "pre": "pista", "pre_db": -8.0},
               "termina": {"golpe_final": "auto", "cola_s": 1.0},
               "seccion": "auto", "desde": None, "nivel_db": -7.0, "sin_voz_lufs": -16.0,
               "ducking": {"modo": "envolvente", "profundidad_db": 12.0, "hueco_1_4k_db": 4.0, "ataque_ms": 40.0,
                           "liberacion_ms": 320.0, "anticipacion_ms": 30.0},
               "freeze_pasabajos": True, "estirar_max": 0.04},
    "sfx": {"bus": "auto", "db": 0.0, "cortes": False,
            "desamontonar": {"ventana_s": 0.12, "max_simultaneos": 2, "misma_familia_s": 0.08},
            "prohibidos_al_final": list(PROHIBIDOS_DEFECTO), "permitir_al_final": [], "final_s": 3.0,
            "eventos": [], "ducking_db": 3.0, "hueco_1_4k_db": 10.0},
    "ambiente": {"fuentes": "auto", "db": -14.0},
    "swells": "auto",
    "silencios_dramaticos": [],
    "voz_sobre_resto_db": 10.0,
    "lufs": None,
    "stems": True,
}


def _mezclar(base: dict, extra: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (extra or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _mezclar(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def normalizar(spec: dict | None) -> dict:
    """Spec completo (defectos + lo del plan). La lista de prohibidos siempre incluye PROHIBIDOS_SIEMPRE."""
    s = _mezclar(DEFECTOS, spec if isinstance(spec, dict) else {})
    pf = s["sfx"]
    lista = [str(x).lower() for x in (pf.get("prohibidos_al_final") or [])]
    permitir = {str(x).lower() for x in (pf.get("permitir_al_final") or [])}
    for x in PROHIBIDOS_SIEMPRE:
        if x not in lista:
            lista.append(x)
    pf["prohibidos_al_final"] = [x for x in lista if x not in permitir or x in PROHIBIDOS_SIEMPRE]
    return s


def _num(v, donde: str, errs: list, lo=None, hi=None, nulo: bool = False):
    if v is None and nulo:
        return
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        errs.append(f"{donde}: debe ser un número")
        return
    if lo is not None and v < lo or hi is not None and v > hi:
        errs.append(f"{donde}: {v} fuera de rango [{lo}, {hi}]")


def _ancla(a, donde: str, errs: list):
    """Ancla de tiempo: {t} | {cue} (con `desfase` opcional)."""
    if not isinstance(a, dict):
        errs.append(f"{donde}: debe ser un objeto con 't' o 'cue'")
        return
    if a.get("t") is None and not a.get("cue"):
        errs.append(f"{donde}: falta 't' (segundos de salida) o 'cue' (id de un cue)")
    if a.get("t") is not None:
        _num(a["t"], donde + ".t", errs, 0)
    if a.get("cue") is not None and not isinstance(a["cue"], str):
        errs.append(f"{donde}.cue: debe ser el id (texto) de un cue")
    if "desfase" in a:
        _num(a["desfase"], donde + ".desfase", errs, -5, 5)


def validar(spec, donde: str = "plan.audio_pro") -> list[str]:
    """Errores de forma de `audio_pro` (lista vacía = válido). Lo que se resuelve en render (cues que no existen,
    archivos que faltan) llega como aviso en el log, no como error."""
    if spec is None:
        return []
    if not isinstance(spec, dict):
        return [f"{donde}: debe ser un objeto"]
    errs: list[str] = []
    conocidas = set(DEFECTOS)
    for k in spec:
        if k not in conocidas:
            errs.append(f"{donde}: clave desconocida '{k}' (hay: {', '.join(sorted(conocidas))})")
    if "activo" in spec and not isinstance(spec["activo"], bool):
        errs.append(f"{donde}.activo: debe ser true o false")
    v = spec.get("voz")
    if v is not None:
        if not isinstance(v, dict):
            errs.append(f"{donde}.voz: debe ser un objeto")
        else:
            c = v.get("cadena")
            if c is not None and not (c in CADENAS or isinstance(c, dict)):
                errs.append(f"{donde}.voz.cadena: '{c}' no existe (hay: {', '.join(CADENAS)} o un objeto propio)")
            if isinstance(c, dict):
                for k in c:
                    if k not in ("base", "hpf", "denoise", "eq", "agudos", "deesser", "comp"):
                        errs.append(f"{donde}.voz.cadena: clave desconocida '{k}'")
            if v.get("nivelar_por") is not None and v["nivelar_por"] not in NIVELAR:
                errs.append(f"{donde}.voz.nivelar_por: usa {', '.join(NIVELAR)}")
            if "lufs_voz" in v:
                _num(v["lufs_voz"], f"{donde}.voz.lufs_voz", errs, -30, -8)
            if "microfundido_ms" in v:
                _num(v["microfundido_ms"], f"{donde}.voz.microfundido_ms", errs, 8, 15)
            if v.get("velocidad") not in (None, "silenciar", "atempo"):
                errs.append(f"{donde}.voz.velocidad: usa 'silenciar' o 'atempo'")
            fu = v.get("fuentes")
            if fu is not None and fu != "auto" and not (isinstance(fu, list) and all(isinstance(x, str) for x in fu)):
                errs.append(f"{donde}.voz.fuentes: 'auto' o una lista de alias de fuentes")
            for i, p in enumerate(v.get("pistas") or []):
                d = f"{donde}.voz.pistas[{i}]"
                if not isinstance(p, dict) or not p.get("fuente"):
                    errs.append(f"{d}: falta 'fuente' (alias del audio de voz)")
                    continue
                _num(p.get("en", 0.0), d + ".en", errs, 0)
                for k in ("desde", "hasta"):
                    if p.get(k) is not None:
                        _num(p[k], f"{d}.{k}", errs, 0)
                if "volumen_db" in p:
                    _num(p["volumen_db"], d + ".volumen_db", errs, -30, 12)
    m = spec.get("musica")
    if m is not None:
        if not isinstance(m, dict):
            errs.append(f"{donde}.musica: debe ser un objeto")
        else:
            if m.get("fuente") is not None and not isinstance(m["fuente"], str):
                errs.append(f"{donde}.musica.fuente: alias (texto) de la pista")
            o = m.get("original")
            if o is not None and not isinstance(o, (dict, bool)):
                errs.append(f"{donde}.musica.original: objeto {{estilo, semilla, bpm}} o true")
            e = m.get("entra")
            if e is not None:
                if not isinstance(e, dict):
                    errs.append(f"{donde}.musica.entra: debe ser un objeto")
                else:
                    if e.get("t") is not None:
                        _num(e["t"], f"{donde}.musica.entra.t", errs, 0)
                    if e.get("en") not in (None, "tiempo_fuerte", "beat"):
                        errs.append(f"{donde}.musica.entra.en: usa 'tiempo_fuerte' o 'beat'")
                    if e.get("pre") not in (None, "pista", "silencio"):
                        errs.append(f"{donde}.musica.entra.pre: usa 'pista' o 'silencio'")
            te = m.get("termina")
            if te is not None:
                if not isinstance(te, dict):
                    errs.append(f"{donde}.musica.termina: debe ser un objeto")
                else:
                    g = te.get("golpe_final")
                    if not (g is None or g in ("fin", "auto", "logo") or isinstance(g, (int, float))
                            and not isinstance(g, bool) or isinstance(g, dict) and g.get("cue")):
                        errs.append(f"{donde}.musica.termina.golpe_final: 'fin', 'auto', 'logo', un segundo o "
                                    f"{{\"cue\": id}}")
                    if "cola_s" in te:
                        _num(te["cola_s"], f"{donde}.musica.termina.cola_s", errs, 0.2, 4)
            du = m.get("ducking")
            if du is not None:
                if not isinstance(du, dict):
                    errs.append(f"{donde}.musica.ducking: debe ser un objeto")
                else:
                    if du.get("modo") not in (None,) + MODOS_DUCK:
                        errs.append(f"{donde}.musica.ducking.modo: usa {', '.join(MODOS_DUCK)}")
                    for k, lo, hi in (("profundidad_db", 0, 40), ("hueco_1_4k_db", 0, 20), ("ataque_ms", 1, 500),
                                      ("liberacion_ms", 20, 3000), ("anticipacion_ms", 0, 200)):
                        if k in du:
                            _num(du[k], f"{donde}.musica.ducking.{k}", errs, lo, hi)
            for k, lo, hi in (("nivel_db", -40, 6), ("sin_voz_lufs", -30, -8), ("estirar_max", 0, 0.1)):
                if k in m:
                    _num(m[k], f"{donde}.musica.{k}", errs, lo, hi)
            if m.get("desde") is not None:
                _num(m["desde"], f"{donde}.musica.desde", errs, 0)
    s = spec.get("sfx")
    if s is not None:
        if not isinstance(s, dict):
            errs.append(f"{donde}.sfx: debe ser un objeto")
        else:
            if s.get("bus") not in (None,) + BUS_SFX:
                errs.append(f"{donde}.sfx.bus: usa {', '.join(BUS_SFX)}")
            dm = s.get("desamontonar")
            if dm is not None:
                if not isinstance(dm, dict):
                    errs.append(f"{donde}.sfx.desamontonar: debe ser un objeto")
                else:
                    if "ventana_s" in dm:
                        _num(dm["ventana_s"], f"{donde}.sfx.desamontonar.ventana_s", errs, 0.02, 1.0)
                    if "max_simultaneos" in dm:
                        _num(dm["max_simultaneos"], f"{donde}.sfx.desamontonar.max_simultaneos", errs, 1, 8)
            for k in ("prohibidos_al_final", "permitir_al_final"):
                if s.get(k) is not None and not (isinstance(s[k], list) and all(isinstance(x, str) for x in s[k])):
                    errs.append(f"{donde}.sfx.{k}: lista de nombres")
            for i, e in enumerate(s.get("eventos") or []):
                if not isinstance(e, dict) or not isinstance(e.get("t"), (int, float)) or not (e.get("sonido") or
                                                                                              e.get("tipo")):
                    errs.append(f"{donde}.sfx.eventos[{i}]: necesita 't' y 'sonido' (o 'tipo')")
    sw = spec.get("swells")
    if sw is not None and sw not in ("auto", "ninguno"):
        if not isinstance(sw, list):
            errs.append(f"{donde}.swells: 'auto', 'ninguno' o una lista")
        else:
            for i, x in enumerate(sw):
                _ancla(x, f"{donde}.swells[{i}]", errs)
                if isinstance(x, dict):
                    if x.get("tipo") not in (None, "subida", "remate"):
                        errs.append(f"{donde}.swells[{i}].tipo: usa 'subida' o 'remate'")
                    if "dur" in x:
                        _num(x["dur"], f"{donde}.swells[{i}].dur", errs, 0.1, 8)
                    if "db" in x:
                        _num(x["db"], f"{donde}.swells[{i}].db", errs, 0, 12)
    sd = spec.get("silencios_dramaticos")
    if sd is not None:
        if not isinstance(sd, list):
            errs.append(f"{donde}.silencios_dramaticos: debe ser una lista")
        else:
            for i, x in enumerate(sd):
                _ancla(x, f"{donde}.silencios_dramaticos[{i}]", errs)
                if isinstance(x, dict) and "dur" in x:
                    _num(x["dur"], f"{donde}.silencios_dramaticos[{i}].dur", errs, 0.08, 3)
    if "voz_sobre_resto_db" in spec:
        _num(spec["voz_sobre_resto_db"], f"{donde}.voz_sobre_resto_db", errs, 0, 30)
    if spec.get("lufs") is not None:
        _num(spec["lufs"], f"{donde}.lufs", errs, -30, -8)
    return errs
