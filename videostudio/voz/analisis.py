# -*- coding: utf-8 -*-
"""Análisis de voz por fuente (pistas + tramos de VAD) y su versión compacta para el LLM."""
from __future__ import annotations

import json
import os
import time

from .util import VozError, clave, decodificar, dir_cache, fusionar, id_archivo

LEYENDA_VOZ = ("voz=[[t0,t1],...]: tramos con voz (s de la fuente; usa sus límites para cortar, nunca a media "
               "frase); voz_s=total con voz; voz_dudosa=probables efectos del juego, no narración")


def analizar_voz_fuente(ruta: str, separar: str | bool = "auto", metodo_vad: str = "auto",
                        cache_dir: str | None = None, log=None) -> dict:
    """{pistas:[...], eleccion, origen, tramos, voz_s, dur, tiempos_s}. separar: auto | True | False."""
    from .pistas import elegir_pista_voz, perfil_pistas
    from .vad import detectar_voz
    k = clave("analisis_voz", id_archivo(ruta), separar, metodo_vad)
    f = os.path.join(dir_cache("analisis", cache_dir), f"{k}.json")
    if os.path.exists(f):
        with open(f, encoding="utf-8") as fh:
            return json.load(fh)
    t0 = time.perf_counter()
    pistas = perfil_pistas(ruta, metodo_vad=metodo_vad, max_s=None)
    res = dict(fuente=ruta, pistas=pistas, dur=max([p.get("dur", 0) for p in pistas] or [0]))
    if not pistas:
        res.update(origen=None, tramos=[], voz_s=0.0)
    else:
        el = elegir_pista_voz(pistas)
        res["eleccion"] = el
        if el["pista"] is None:
            res.update(origen=None, tramos=[], voz_s=0.0)
        else:
            p = pistas[el["pista"]]
            hacer_sep = el["separar"] and (separar is True or (separar == "auto" and p.get("voz_frac", 0) >= 0.01))
            if hacer_sep:
                from .separar import separar as sep_fn
                try:
                    s = sep_fn(ruta, el["pista"], cache_dir=cache_dir, log=log)
                    x = decodificar(s["voz"], sr=16000, alinear=False)
                    res["separacion"] = {c: s[c] for c in ("tiempo_s", "dur_s", "s_por_min", "dispositivo")}
                    res["origen"] = f"separada p{el['pista']}"
                except (VozError, ImportError) as e:
                    if log:
                        log(f"   aviso: sin separación ({e}); VAD sobre la pista mezclada")
                    x = decodificar(ruta, sr=16000, pista=el["pista"])
                    res["origen"] = f"mezcla p{el['pista']}"
            else:
                x = decodificar(ruta, sr=16000, pista=el["pista"])
                res["origen"] = f"pista {el['pista']}" if not el["separar"] else f"mezcla p{el['pista']}"
            if res.get("separacion"):
                from .vad import detectar_voz_separada, metodos_disponibles
                tr = detectar_voz_separada(x, decodificar(ruta, sr=16000, pista=el["pista"]), metodo=metodo_vad)
                met = (metodos_disponibles()[0] if metodo_vad == "auto" else metodo_vad) + "+confirmado"
            else:
                tr, met = detectar_voz(x, 16000, metodo=metodo_vad, devolver_metodo=True)
            res.update(tramos=tr, voz_s=round(sum(b - a for a, b in tr), 2), vad=met)
    res["tiempo_s"] = round(time.perf_counter() - t0, 2)
    with open(f, "w", encoding="utf-8") as fh:
        json.dump(res, fh, ensure_ascii=False)
    return res


def compactar_voz(res: dict, max_tramos: int = 60) -> dict | None:
    """Resumen en pocos tokens: {"pistas":n,"origen":"...","voz_s":x,"voz":[[t0,t1],...]} (None si no hay voz)."""
    tr = res.get("tramos") or []
    if not tr:
        return None
    hueco = 0.5
    while len(tr) > max_tramos and hueco < 10:
        tr = fusionar([list(t) for t in tr], hueco)
        hueco *= 1.6
    out = {"pistas": len(res.get("pistas", [])), "origen": res.get("origen"), "voz_s": res.get("voz_s"),
           "voz": [[round(a, 1), round(b, 1)] for a, b in tr]}
    # Pocos tramos cortos en un video largo: suelen ser efectos o jingles del juego, no narración
    dur = res.get("dur") or 0
    if dur > 60 and (res.get("voz_s") or 0) / dur < 0.05 and max(b - a for a, b in tr) < 2.5:
        out["dudosa"] = True
    return out


def integrar_en_analisis(ruta_analisis: str, separar: str | bool = "auto", log=print) -> dict:
    """Agrega la voz a `analisis.json` (medios[i].voz) y a `analisis.llm.json` (videos[i].voz).

    Sobrevive a un re-análisis: `analysis.analizar()` conserva `medios[i].voz` si el archivo no cambió y
    `analysis/compacto.py` la vuelve a compactar con `compactar_voz` (integrado el 29-sep-2026)."""
    with open(ruta_analisis, encoding="utf-8") as fh:
        an = json.load(fh)
    resumen = {}
    for m in an.get("medios", []):
        if m.get("tipo") != "video":
            continue
        if log:
            log(f"[{m['id']}] voz: {m['nombre']}")
        r = analizar_voz_fuente(m["ruta"], separar=separar, log=log)
        m["voz"] = {k: r.get(k) for k in ("pistas", "eleccion", "origen", "tramos", "voz_s", "vad", "separacion")}
        resumen[m["id"]] = compactar_voz(r)
    with open(ruta_analisis, "w", encoding="utf-8") as fh:
        json.dump(an, fh, ensure_ascii=False, indent=1)
    ruta_llm = os.path.splitext(ruta_analisis)[0] + ".llm.json"
    if os.path.exists(ruta_llm):
        with open(ruta_llm, encoding="utf-8") as fh:
            llm = json.load(fh)
        for v in llm.get("videos", []):
            c = resumen.get(v.get("id"))
            if c:
                v["voz"] = c["voz"]
                v["voz_s"] = c["voz_s"]
                if c.get("dudosa"):
                    v["voz_dudosa"] = True
            else:
                v.pop("voz", None)
        if any(resumen.values()) and LEYENDA_VOZ not in llm.get("leyenda", ""):
            llm["leyenda"] = llm.get("leyenda", "") + " " + LEYENDA_VOZ
        with open(ruta_llm, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(llm, ensure_ascii=False, separators=(",", ":")))
    return resumen
