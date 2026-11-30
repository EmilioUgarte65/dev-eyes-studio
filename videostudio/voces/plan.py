# -*- coding: utf-8 -*-
"""Locuciones generadas -> pista de voz del plan (`voz.continua`) y subtítulos (overlays sub_*).

Usa el mecanismo que ya existe en engine/audio.py: cada locución es una "fuente" de audio (ruta del WAV) con
`separar: false` y `limpiar: false`, colocada con `voz.continua` en el segundo `en` de la salida. Así hereda el
ducking de la música y la mezcla final. Si el plan no tenía sección `voz`, se crea con `sincronizada: false` y
`original.modo: ninguno` para no cambiar el resto del audio del plan.

    agregar_a_plan(plan, r, en=3.0)                 # r = resultado de voces.voz(...)
    agregar_a_plan(plan, r, en=3.0, subtitulos=True)
    quitar_de_plan(plan, r["id"])
    locuciones(plan)                                # [{id, en, dur, texto, voz}]
"""
from __future__ import annotations

import os
import shutil


def _cfg_fuente() -> dict:
    return {"separar": False, "limpiar": False, "normalizar": True}


def copiar_a_proyecto(r: dict, carpeta_proyecto: str) -> str:
    """Copia el WAV (y su ficha de procedencia) a <proyecto>/media/voces/ para que no dependa de la caché."""
    d = os.path.join(carpeta_proyecto, "media", "voces")
    os.makedirs(d, exist_ok=True)
    dest = os.path.join(d, f"voz_{r['id']}.wav")
    if not os.path.isfile(dest):
        shutil.copy2(r["ruta"], dest)
        if os.path.isfile(r["ruta"] + ".procedencia.json"):
            shutil.copy2(r["ruta"] + ".procedencia.json", dest + ".procedencia.json")
    return dest


def agregar_a_plan(plan: dict, r: dict, en: float, volumen: float = 1.0, subtitulos: bool = False,
                   ruta: str | None = None, estilo_sub: dict | None = None) -> dict:
    ruta = os.path.abspath(ruta or r["ruta"])
    v = plan.get("voz")
    if v is None:
        v = plan["voz"] = {"sincronizada": False, "original": {"modo": "ninguno"}}
    v.setdefault("fuentes", {})[ruta] = _cfg_fuente()
    cont = v.setdefault("continua", [])
    cont[:] = [c for c in cont if (c.get("_tts") or {}).get("id") != r["id"] or abs(float(c.get("en", 0)) - en) > 1e-3]
    item = {"fuente": ruta, "desde": 0.0, "hasta": float(r["dur"]), "en": round(float(en), 3), "volumen": float(volumen),
            "fundido": 0.02, "etiqueta": "Voz IA: " + str((r.get("voz") or {}).get("nombre") or "locución"),
            "_tts": {"id": r["id"], "texto": r["texto"], "voz": (r.get("voz") or {}).get("id"),
                                       "personaje": (r.get("voz") or {}).get("personaje"), "sintetica": True,
                                       "clonada": bool(r.get("clonada")), "consentimiento": r.get("consentimiento")}}
    cont.append(item)
    cont.sort(key=lambda c: float(c.get("en", 0)))
    ovs = []
    if subtitulos:
        ovs = overlays_subtitulos(r, en, estilo_sub)
        pref = f"sub_tts_{r['id'][:8]}_"
        plan["overlays"] = [o for o in plan.get("overlays", []) if not str(o.get("id", "")).startswith(pref)] + ovs
    return {"item": item, "overlays": ovs}


def overlays_subtitulos(r: dict, en: float, estilo: dict | None = None) -> list[dict]:
    from .tiempos import a_srt
    cues, _ = a_srt(r["palabras"], desplazamiento=float(en))
    est = estilo or {"pos": "abajo", "anim": "ninguna"}
    return [{"id": f"sub_tts_{r['id'][:8]}_{i:02d}", "texto": t, "t_in": round(a, 3), "t_out": round(b, 3), **est}
            for i, (a, b, t) in enumerate(cues)]


def quitar_de_plan(plan: dict, rid: str) -> int:
    v = plan.get("voz") or {}
    cont = v.get("continua", [])
    quitar = [c for c in cont if (c.get("_tts") or {}).get("id") == rid]
    v["continua"] = [c for c in cont if c not in quitar]
    for c in quitar:
        if not any(x.get("fuente") == c["fuente"] for x in v["continua"]):
            (v.get("fuentes") or {}).pop(c["fuente"], None)
    pref = f"sub_tts_{rid[:8]}_"
    plan["overlays"] = [o for o in plan.get("overlays", []) if not str(o.get("id", "")).startswith(pref)]
    return len(quitar)


def locuciones(plan: dict) -> list[dict]:
    return [{"id": c["_tts"]["id"], "en": c["en"], "dur": round(c["hasta"] - c["desde"], 3), "texto": c["_tts"].get("texto"),
             "voz": c["_tts"].get("voz"), "fuente": c["fuente"]}
            for c in (plan.get("voz") or {}).get("continua", []) if c.get("_tts")]
