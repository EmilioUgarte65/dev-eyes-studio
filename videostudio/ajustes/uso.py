# -*- coding: utf-8 -*-
"""Uso de Claude: totales por día (log del cerebro claude_uso.jsonl) y por día y proyecto (historial de
cada proyecto + llamadas del chat, que se registran con etiqueta "chat|<proyecto>")."""
from __future__ import annotations

import json
import os
from collections import defaultdict

CAMPOS = ("entrada", "salida", "cache_lectura", "cache_escritura")


def leer_log(ruta: str, limite: int = 20000) -> list[dict]:
    if not os.path.isfile(ruta):
        return []
    out = []
    with open(ruta, encoding="utf-8", errors="replace") as fh:
        for ln in fh.readlines()[-limite:]:
            try:
                out.append(json.loads(ln))
            except ValueError:
                pass
    return out


def _sumar(dest: dict, uso: dict | None):
    dest["llamadas"] += 1
    for c in CAMPOS:
        dest[c] += int((uso or {}).get(c) or 0)


def _nuevo():
    return {"llamadas": 0, **{c: 0 for c in CAMPOS}}


def _llamadas_version(v: dict) -> list[dict]:
    c = v.get("cerebro") or {}
    out = [c] if c.get("uso") else []
    out += list(c.get("llamadas") or [])
    cc = (v.get("validacion") or {}).get("cerebro_correccion") or {}
    out += list(cc.get("llamadas") or [])
    return out


def resumen(log: list[dict], proyectos: list[tuple[str, str, list[dict]]], dias: int = 30) -> dict:
    """proyectos: [(id, nombre, historial)]"""
    por_dia = defaultdict(_nuevo)
    for e in log:
        if e.get("uso") is not None:
            _sumar(por_dia[(e.get("ts") or "")[:10]], e.get("uso"))
    cruz = defaultdict(_nuevo)
    nombres = {pid: nom for pid, nom, _ in proyectos}
    for pid, _nom, hist in proyectos:
        for v in hist or []:
            for l in _llamadas_version(v):
                _sumar(cruz[((v.get("ts") or "")[:10], pid)], l.get("uso"))
    for e in log:
        et = e.get("etiqueta") or ""
        if et.startswith("chat|") and e.get("uso") is not None:
            _sumar(cruz[((e.get("ts") or "")[:10], et.split("|", 1)[1])], e.get("uso"))
    dias_ord = sorted(por_dia, reverse=True)[:dias]
    filas = sorted(({"dia": d, "proyecto": p, "nombre": nombres.get(p, p), **v} for (d, p), v in cruz.items()),
                   key=lambda x: (x["dia"], x["proyecto"]), reverse=True)
    return {"por_dia": [{"dia": d, **por_dia[d]} for d in dias_ord], "por_proyecto": filas[:300],
            "ultimas": [e for e in log[-40:]][::-1]}
