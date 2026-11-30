# -*- coding: utf-8 -*-
"""Animación por texto con la sesión de Claude: "salta, gira y celebra con los brazos arriba" → clip de-anim.

Una sola llamada corta a `videostudio.brain.cli_claude.ejecutar_claude` con la lista de huesos, sus límites y el
significado del signo. Claude devuelve POSES CLAVE compactas; aquí se convierten en pistas, los pies se apoyan en el
piso cuando la pose no trae `dy` (cinemática directa), se validan los límites articulares (se recortan y se avisa)
y se devuelve el clip SIN guardar, para previsualizarlo y aceptarlo o ajustarlo en el editor.
"""
from __future__ import annotations

from . import clips as C
from .predeterminadas import por_poses

SISTEMA = "Eres animador 2D. Respondes SOLO con JSON válido, sin texto extra."

SCHEMA = {
    "type": "object", "required": ["nombre", "duracion", "poses"],
    "properties": {
        "nombre": {"type": "string"}, "duracion": {"type": "number"}, "bucle": {"type": "boolean"},
        "poses": {"type": "array", "minItems": 2, "items": {"type": "object", "required": ["t"], "properties": {
            "t": {"type": "number"}, "h": {"type": "object"}, "dy": {"type": "number"}, "dx": {"type": "number"},
            "giro": {"type": "number"}, "ease": {"type": "string"}}}},
        "eventos": {"type": "array"}, "etiquetas": {"type": "array"}},
}


def prompt(texto: str, duracion: float | None = None) -> str:
    lim = "; ".join(f"{b} [{a},{z}] {C.SIGNIFICADO.get(b, '')}" for b, (a, z) in C.LIMITES.items())
    dur = f" Dura unos {duracion:g} s." if duracion else ""
    return (
        "Clip para un personaje 2D de perfil que MIRA A LA DERECHA. Grados relativos al reposo (de pie, brazos "
        f"colgando). Huesos (sufijo _i brazo/pierna del frente, _d el de atrás): {lim}. "
        "Sin sufijo (brazo, muslo…) = ambos lados. Raíz: dy fracción de la estatura (-0.15 = sube), dx (+ avanza), "
        "giro grados (-90 = acostado de espaldas). Sin dy los pies quedan en el piso. "
        'JSON: {"nombre","duracion","bucle",'
        '"poses":[{"t":0,"h":{"brazo_i":-120},"dy":0,"ease":"suave"}],"eventos":[{"t":0.5,"nombre":"x"}],'
        '"etiquetas":[]}. 3-10 poses, la primera en t=0 y la última en t=duracion (igual a la primera si bucle); '
        f"ease: suave|lineal|entrada|salida|rebote|atras. Huesos omitidos = 0.{dur}\nPedido: {texto.strip()[:400]}")


def _expandir(h: dict) -> dict:
    out = {}
    for k, v in (h or {}).items():
        try:
            v = float(v)
        except (TypeError, ValueError):
            continue
        if k in C.PADRES:
            out[k] = v
        elif k in C.LIMITES:  # sin sufijo: ambos lados
            if k in ("pelvis", "torso", "cabeza"):
                out[k] = v
            else:
                out[k + "_i"] = out.get(k + "_i", v)
                out[k + "_d"] = out.get(k + "_d", v)
        else:
            std = C.normalizar_nombre(k)
            if std:
                out[std] = v
    return out


def desde_respuesta(r: dict, cid: str = "ia") -> tuple[dict, list[str]]:
    """Respuesta JSON de Claude → (clip validado, avisos)."""
    avisos = []
    poses = sorted(r.get("poses") or [], key=lambda p: float(p.get("t", 0)))
    if len(poses) < 2:
        raise ValueError("La IA devolvió menos de 2 poses")
    dur = float(r.get("duracion") or poses[-1]["t"] or 1)
    dur = max(0.3, min(20.0, dur))
    lista = []
    for p in poses:
        t = min(dur, max(0.0, float(p.get("t", 0))))
        d = _expandir(p.get("h") or {})
        for k in ("dx", "dy", "giro"):
            if isinstance(p.get(k), (int, float)):
                d[k] = float(p[k])
        op = {"suelo": "dy" not in d and abs(d.get("giro", 0)) < 20}
        if p.get("ease") in C.EASE_NOMBRES:
            op["ease"] = p["ease"]
        lista.append((round(t, 3), d, op))
    if lista[-1][0] < dur:
        avisos.append("la última pose no llega al final: se mantiene")
    clip = por_poses(cid, str(r.get("nombre") or "Animación IA")[:60], dur, lista, bucle=bool(r.get("bucle")),
                     etiquetas=[str(e)[:20] for e in (r.get("etiquetas") or [])][:5] + ["ia"],
                     eventos=[(float(e.get("t", 0)), str(e.get("nombre", "evento"))) for e in (r.get("eventos") or [])
                              if isinstance(e, dict)])
    clip["origen"] = "ia"
    clip, errores, av2 = C.validar(clip)
    if errores:
        raise ValueError("; ".join(errores))
    return clip, avisos + av2


def generar(texto: str, duracion: float | None = None, cid: str | None = None, modelo: str | None = None,
            _ejecutar=None) -> dict:
    """{clip, avisos, uso, costo_usd, modelo, duracion_s, prompt_chars}. No guarda."""
    if not texto or not texto.strip():
        raise ValueError("Escribe qué debe hacer el personaje")
    if _ejecutar is None:
        from videostudio.brain.cli_claude import ejecutar_claude as _ejecutar
    pr = prompt(texto, duracion)
    res = _ejecutar(pr, None, SCHEMA, modelo, sistema=SISTEMA, timeout=180, reintentos_json=1,
                    etiqueta="anim_ia", esfuerzo="low")
    if not res.get("json"):
        raise ValueError("La IA no devolvió un JSON utilizable")
    clip, avisos = desde_respuesta(res["json"], cid or C.slug(res["json"].get("nombre") or texto)[:40])
    clip["prompt"] = texto.strip()[:400]
    return {"clip": clip, "avisos": avisos, "uso": res.get("uso"), "costo_usd": res.get("costo_usd"),
            "modelo": res.get("modelo"), "duracion_s": res.get("duracion_s"), "prompt_chars": len(pr),
            "respuesta": res["json"]}
