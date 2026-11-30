# -*- coding: utf-8 -*-
"""Trozos de karaoke (2–4 palabras) desde la línea de salida, con palabra clave.

    from videostudio.edicion import trozos_karaoke
    trozos = trozos_karaoke(linea, min_p=2, max_p=4)
    trozos[0] -> {"t0": 0.06, "t1": 1.2, "texto": "Hoy les cuento",
                  "palabras": [{"k": 0, "p": "Ya", "t0": 0.06, "t1": 0.355, "clave": false}, ...]}

Reglas (escena.py de la entrevista): <= `max_p` palabras y <= `max_car` caracteres; se corta en punto, coma larga,
silencio > 0.30 s, cambio de hablante o corte con hueco; un trozo no termina en palabra de enlace («de», «la», «y»…);
los trozos de 1 palabra se juntan con el vecino si caben. Cada trozo sale `cola` s (0.55) después de su última palabra
o cuando entra el siguiente. Palabra clave: las marcadas en la línea (`clave`), o `claves` (k de la línea,
(medio, i) o palabras); con `claves=None`, un trozo sin ninguna marcada se lleva la más larga con contenido
(>= 5 letras; `auto_claves=False` lo apaga).
"""
from __future__ import annotations

from ._util import norm, r3, termina_frase

ENLACE = {"de", "la", "el", "los", "las", "y", "o", "a", "que", "en", "con", "por", "para", "un", "una", "unos",
          "unas", "mi", "tu", "su", "sus", "mis", "al", "del", "se", "lo", "le", "les", "me", "te", "nos", "es",
          "como", "pero", "sin", "sobre", "the", "of", "and", "to", "an", "in", "on", "for", "si", "ya", "muy", "mas"}
VACIAS = ENLACE | {"este", "esta", "esto", "eso", "esa", "ese", "aqui", "ahi", "alla", "pues", "bueno", "entonces",
                   "tambien", "porque", "cuando", "donde", "todo", "todos", "toda", "todas", "hay", "son", "fue",
                   "estoy", "esta", "estan", "tiene", "tienen", "hace", "puede", "pueden", "vamos", "van", "voy"}


def _palabras(linea) -> list:
    if linea is None:
        return []
    if isinstance(linea, dict):
        return list(linea.get("palabras") or [])
    return list(getattr(linea, "palabras", None) or [])


def _cortes(linea) -> list:
    if isinstance(linea, dict):
        return list(linea.get("cortes") or [])
    return list(getattr(linea, "cortes", None) or [])


def _es_clave(w: dict, claves) -> bool:
    if claves is None:
        return bool(w.get("clave"))
    for c in claves:
        if isinstance(c, int) and not isinstance(c, bool) and c == w.get("k"):
            return True
        if isinstance(c, (tuple, list)) and len(c) == 2 and str(c[0]) == str(w.get("medio")) and c[1] == w.get("i"):
            return True
        if isinstance(c, str) and norm(c) and norm(c) == norm(w.get("p")):
            return True
    return False


def trozos_karaoke(linea, *, min_p: int = 2, max_p: int = 4, claves=None, max_car: int = 22, silencio: float = 0.30,
                   cola: float = 0.55, auto_claves: bool = True) -> list[dict]:
    """Trozos [{t0, t1, texto, palabras: [{k, p, t0, t1, clave}]}] en tiempo de salida."""
    pal = sorted(_palabras(linea), key=lambda w: (w["t0"], w.get("k", 0)))
    if not pal:
        return []
    cortes = _cortes(linea)
    max_p, min_p = max(1, int(max_p)), max(1, int(min_p))

    def fuerte(u, v) -> bool:            # pausa obligada entre u y v
        if termina_frase(u["p"]) or v["t0"] - u["t1"] > silencio:
            return True
        if u.get("hablante") and v.get("hablante") and u["hablante"] != v["hablante"]:
            return True
        if u.get("toma") != v.get("toma") and v["t0"] - u["t1"] > 0.15:
            return True
        if any(u["t1"] - 1e-6 <= c <= v["t0"] + 1e-6 for c in cortes) and v["t0"] - u["t1"] > 0.15:
            return True
        return str(u["p"]).endswith((",", ";", ":")) and v["t0"] - u["t1"] > 0.12

    def coma(u) -> bool:
        return str(u["p"]).endswith((",", ";", ":"))

    def largo(ws) -> int:
        return len(" ".join(str(w["p"]).strip(",.;:") for w in ws))

    trozos, cur = [], []
    for j, w in enumerate(pal):
        if cur:
            if fuerte(cur[-1], w):
                trozos.append(cur)
                cur = []
            elif len(cur) >= max_p or largo(cur + [w]) > max_car or (coma(cur[-1]) and len(cur) >= min_p):
                corte = len(cur)                     # las palabras de enlace del final se van con la siguiente
                while corte >= 2 and norm(cur[corte - 1]["p"]) in ENLACE and not coma(cur[corte - 1]):
                    corte -= 1
                trozos.append(cur[:corte])
                cur = cur[corte:]
        cur.append(w)
    if cur:
        trozos.append(cur)
    # trozos de menos de min_p palabras: se juntan con el vecino (sin cruzar pausas obligadas) si caben
    j = 0
    while j < len(trozos):
        t = trozos[j]
        if len(t) < min_p:
            sig = trozos[j + 1] if j + 1 < len(trozos) else None
            ant = trozos[j - 1] if j > 0 else None
            if sig and not fuerte(t[-1], sig[0]) and len(t) + len(sig) <= max_p + 1 and \
                    largo(t + sig) <= max_car + 6:
                trozos[j] = t + sig
                del trozos[j + 1]
                continue
            if ant and not fuerte(ant[-1], t[0]) and len(ant) + len(t) <= max_p + 1 and \
                    largo(ant + t) <= max_car + 6:
                trozos[j - 1] = ant + t
                del trozos[j]
                continue
        j += 1
    out = []
    for j, t in enumerate(trozos):
        ps = [{"k": w.get("k"), "p": w["p"], "t0": w["t0"], "t1": w["t1"], "clave": _es_clave(w, claves)}
              for w in t]
        if claves is None and auto_claves and len(ps) >= 2 and not any(x["clave"] for x in ps):
            cands = [x for x in ps if len(norm(x["p"])) >= 5 and norm(x["p"]) not in VACIAS]
            if cands:
                max(cands, key=lambda x: (len(norm(x["p"])), x["t0"]))["clave"] = True
        sig = trozos[j + 1][0]["t0"] if j + 1 < len(trozos) else None
        t1 = t[-1]["t1"] + cola
        if sig is not None:
            t1 = min(t1, sig)
        out.append({"t0": r3(t[0]["t0"]), "t1": r3(max(t1, t[-1]["t1"])),
                    "texto": " ".join(w["p"] for w in t), "palabras": ps})
    return out
