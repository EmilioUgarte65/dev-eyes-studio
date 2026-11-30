# -*- coding: utf-8 -*-
"""Rúbrica de los elementos del Taller (contrato §4.3 paso 4): puntúa con `critico/rubricas/taller.json`.

Los criterios con `medida` salen solos de las medidas de `taller.probar` (costo por cuadro, parpadeo, saturación, alfa
sucio, caras y zona segura); los `visual` los califica Claude mirando la tira de prueba (`brain/prompts/
critico_taller.md`). El pedido del cerebro viaja como DATO (≤ 800 caracteres, sin URLs ni bloques de código).

    from videostudio.critico import revisar_elemento
    c = revisar_elemento("proyectos/X/ia/taller/barras", prueba, llamar=None)
    c["puntaje"], c["criterios"], c["problemas"], c["decision"]      # 8.1 {...} [...] "promover"
"""
from __future__ import annotations

import json
import os
import re

FORMATO = "deveyes-critica-taller/1"
SCHEMA = {
    "type": "object", "required": ["criterios"],
    "properties": {
        "criterios": {"type": "object", "additionalProperties": {"type": "number", "minimum": 0, "maximum": 10}},
        "problemas": {"type": "array", "maxItems": 6, "items": {
            "type": "object", "required": ["gravedad", "detalle"],
            "properties": {"criterio": {"type": "string"}, "gravedad": {"enum": ["grave", "media", "leve"]},
                           "detalle": {"type": "string"}, "sugerencia": {"type": "string"}}}},
        "resumen": {"type": "string"}}}


def _num(v):
    if isinstance(v, bool):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x == x else None


def _puntaje_medida(valor: float, bien: float, mal: float) -> float:
    if valor <= bien:
        return 10.0
    if valor >= mal:
        return 0.0
    return round(10.0 * (mal - valor) / (mal - bien), 2)


def _limpiar_pedido(texto: str) -> str:
    """El pedido es dato del cerebro: sin URLs, sin bloques de código ni etiquetas, ≤ 800 caracteres."""
    t = re.sub(r"```.*?```", " ", str(texto or ""), flags=re.S)
    t = re.sub(r"https?://\S+|<[^>]{0,200}>", " ", t)
    return re.sub(r"\s+", " ", t).strip()[:800]


def _leer(ruta: str) -> dict:
    try:
        with open(ruta, encoding="utf-8-sig") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def medibles(rub: dict, medidas: dict) -> tuple[dict, list]:
    """Criterios con `medida`. → ({id: {puntaje, peso, fuente, valor}}, problemas)."""
    out, problemas = {}, []
    for c in rub["criterios"]:
        m = c.get("medida")
        if not m:
            continue
        valores = [_num(medidas.get(k)) for k in m["campos"]]
        valores = [v for v in valores if v is not None]
        if m.get("nan") and (medidas.get("nan") or medidas.get("hay_nan") or (_num(medidas.get("nan_pct")) or 0) > 0):
            problemas.append({"criterio": c["id"], "gravedad": "grave", "detalle": "el render produce NaN",
                              "sugerencia": "evita divisiones entre cero y raíces de negativos"})
        if not valores:
            continue
        v = max(valores)
        p = _puntaje_medida(v, m["bien"], m["mal"])
        out[c["id"]] = {"puntaje": p, "peso": c["peso"], "fuente": "medida", "valor": round(v, 3)}
        if p < 4:
            problemas.append({"criterio": c["id"], "gravedad": "media" if p > 0 else "grave",
                              "detalle": f"{c['nombre']}: {v:g} (bien ≤ {m['bien']:g}, mal ≥ {m['mal']:g})",
                              "sugerencia": ""})
    return out, problemas


def revisar_elemento(carpeta: str, prueba: dict | None = None, *, llamar=None) -> dict:
    """Puntúa un elemento del Taller. `prueba` = resultado de `taller.probar` ({medidas, tira, valido, errores...}).
    → deveyes-critica-taller/1 {puntaje, criterios, problemas, decision, visual}."""
    from . import visual as V
    rub = V.leer_rubrica("taller")
    prueba = prueba or {}
    medidas = prueba.get("medidas") if isinstance(prueba.get("medidas"), dict) else prueba
    criterios, problemas = medibles(rub, medidas or {})
    if prueba.get("valido") is False or prueba.get("ok") is False or prueba.get("errores"):
        problemas.append({"criterio": "validez", "gravedad": "grave", "detalle": "no pasó la validación: "
                          + "; ".join(str(e) for e in (prueba.get("errores") or []))[:200], "sugerencia": ""})
    vis = {"omitido": "sin tira de prueba"}
    tira = prueba.get("tira")
    if tira and not os.path.isabs(tira):
        tira = os.path.join(carpeta, tira)
    if llamar is None and not V.ia_permitida():
        vis = {"omitido": "sin IA (pruebas o DEVEYES_CRITICO_IA=0)"}
    elif tira and os.path.isfile(tira):
        man = _leer(os.path.join(carpeta, "manifest.json"))
        ped = _leer(os.path.join(carpeta, "pedido.json"))
        elemento = (f"{man.get('id', os.path.basename(carpeta))} · tipo {man.get('tipo', ped.get('tipo', '?'))} · "
                    f"motor {man.get('motor', '?')} · parámetros "
                    + ", ".join(str(p.get("id")) for p in man.get("parametros") or [] if isinstance(p, dict))[:200])
        med_txt = ", ".join(f"{k}={v}" for k, v in (medidas or {}).items() if isinstance(v, (int, float)))[:400]
        prompt = (V.leer_prompt("critico_taller").replace("{{PEDIDO}}", _limpiar_pedido(ped.get("pedido", "")) or "-")
                  .replace("{{ELEMENTO}}", elemento).replace("{{MEDIDAS}}", med_txt or "-")
                  .replace("{{RUBRICA}}", V.texto_rubrica(rub, solo_visual=True)))
        try:
            res = (llamar or (lambda p, a, s: V.llamar_claude(p, a, s, etiqueta="critico_taller")))(prompt, [tira], SCHEMA)
            dato = res.get("json") if isinstance(res, dict) and "json" in res else res
            for k, v in ((dato or {}).get("criterios") or {}).items():
                c = next((c for c in rub["criterios"] if c["id"] == k and c.get("visual")), None)
                if c and isinstance(v, (int, float)):
                    criterios[k] = {"puntaje": round(max(0.0, min(10.0, float(v))), 2), "peso": c["peso"],
                                    "fuente": "visual"}
            for p in (dato or {}).get("problemas") or []:
                if isinstance(p, dict):
                    problemas.append({"criterio": p.get("criterio"), "gravedad": p.get("gravedad", "media")
                                      if p.get("gravedad") in ("grave", "media", "leve") else "media",
                                      "detalle": str(p.get("detalle", ""))[:200],
                                      "sugerencia": str(p.get("sugerencia", ""))[:200]})
            vis = {"modelo": res.get("modelo") if isinstance(res, dict) else None, "tokens": V.tokens_de(res),
                   "resumen": str((dato or {}).get("resumen", ""))[:300]}
        except Exception as e:  # noqa: BLE001  (sin sesión o límite: se puntúa con lo medible)
            vis = {"omitido": f"la crítica visual falló: {str(e)[:200]}", "error": True}
    peso = sum(c["peso"] for c in criterios.values())
    puntaje = round(sum(c["puntaje"] * c["peso"] for c in criterios.values()) / peso, 2) if peso else None
    graves = [p for p in problemas if p["gravedad"] == "grave"]
    if puntaje is None:
        decision = "iterar"
    elif graves and puntaje < rub["umbral_rechazar"]:
        decision = "rechazar"
    elif puntaje >= rub["umbral_promover"] and not graves:
        decision = "promover"
    elif puntaje < rub["umbral_rechazar"]:
        decision = "rechazar"
    else:
        decision = "iterar"
    out = {"formato": FORMATO, "puntaje": puntaje, "criterios": criterios, "problemas": problemas,
           "decision": decision, "visual": vis, "umbral": rub["umbral_promover"], "fuente": "critico"}
    for k in ("modelo", "tokens"):        # arriba también, como los lee taller.autor
        if vis.get(k) is not None:
            out[k] = vis[k]
    return out
