# -*- coding: utf-8 -*-
"""Cola de render del motor: varios formatos o plataformas de un mismo plan, uno tras otro, de un jalón.

    from videostudio.engine.lote import renderizar_lote
    res = renderizar_lote("plan.json", [{"plataforma": "youtube"}, {"plataforma": "tiktok"},
                                        {"formato": "1:1", "calidad": "rapida"}], "salidas/")

Cada trabajo: {plataforma?, formato? ("16:9" | "9:16" | "1:1" | "4:5"), calidad? ("rapida" | "normal" |
"maxima"), nombre?}. La plataforma (engine.calidad.PLATAFORMAS) define formato, volumen, audio y tope de peso; un
`formato` explícito manda sobre el de la plataforma. Cada versión se escribe como plan aparte (`.lote_<nombre>.plan.json`
junto al plan original) y se renderiza con la MISMA caché: las tomas que no cambian entre trabajos se reutilizan.
La pasada final de cada versión va por segmentos con caché, así que repetir la cola tras un cambio pequeño es rápido.
"""
from __future__ import annotations

import json
import os
import re
import time

from . import calidad as Q


def _slug(s: str) -> str:
    return re.sub(r"[^0-9A-Za-z_-]+", "_", s).strip("_")[:40] or "video"


def plan_de_trabajo(plan: dict, trabajo: dict) -> tuple[dict, list]:
    """Plan (dict) para un trabajo de la cola: plataforma (formato, LUFS, audio) y/o formato explícito."""
    pl = trabajo.get("plataforma") or "original"
    if pl not in Q.PLATAFORMAS:
        raise ValueError(f"plataforma desconocida: {pl} (opciones: {', '.join(Q.PLATAFORMAS)})")
    fmt = trabajo.get("formato")
    p, cambios = Q.aplicar_plataforma(plan, pl)
    if fmt:
        pr = p.get("proyecto") or {}
        w, h = int(pr.get("ancho", 1920)), int(pr.get("alto", 1080))
        actual = "16:9" if w * 9 == h * 16 else "9:16" if w * 16 == h * 9 else "1:1" if w == h else "4:5" \
            if w * 5 == h * 4 else None
        if actual != fmt:
            from videostudio.pipeline.formatos import crear_version

            from .formatos import PLATAFORMAS_VERTICALES
            p, c2 = crear_version(p, fmt, pl if pl in PLATAFORMAS_VERTICALES else None)
            cambios += c2
    return p, cambios


def renderizar_lote(ruta_plan: str, trabajos: list, carpeta: str, calidad: str | None = None, log=print,
                    progreso=None, cache_dir: str | None = None) -> list[dict]:
    """Renderiza cada trabajo en orden. progreso(i, n, etapa, fraccion). Devuelve [{trabajo, salida, ok, error,
    info}] (un trabajo que falla no detiene a los demás, salvo una cancelación)."""
    from .procesos import Cancelado, comprobar
    from .render import render
    try:
        with open(ruta_plan, encoding="utf-8-sig") as fh:
            plan = json.load(fh)
    except UnicodeDecodeError:
        with open(ruta_plan, encoding="cp1252") as fh:
            plan = json.load(fh)
    os.makedirs(carpeta, exist_ok=True)
    base = _slug(os.path.splitext(os.path.basename(ruta_plan))[0].replace(".plan", ""))
    res = []
    for i, t in enumerate(trabajos):
        comprobar()
        t = dict(t or {})
        cal = Q.modo(t.get("calidad") or calidad)
        pl = t.get("plataforma") or "original"
        vmin = Q.PLATAFORMAS.get(pl, {}).get("calidad_min")
        if vmin == "maxima":
            cal = "maxima"
        nombre = _slug(t.get("nombre") or f"{base}_{pl}{'_' + t['formato'].replace(':', 'x') if t.get('formato') else ''}_{cal}")
        salida = os.path.join(carpeta, nombre + ".mp4")
        fila = {"trabajo": t, "salida": salida, "calidad": cal, "ok": False, "error": None, "info": None}
        t0 = time.perf_counter()
        try:
            p, cambios = plan_de_trabajo(plan, t)
            fila["cambios"] = cambios[:10]
            # junto al plan original: sus rutas relativas (escenas, sfx, medios) siguen valiendo
            rp = os.path.join(os.path.dirname(os.path.abspath(ruta_plan)), f".lote_{nombre}.plan.json")
            with open(rp, "w", encoding="utf-8") as fh:
                json.dump(p, fh, ensure_ascii=False)
            log(f"[{i + 1}/{len(trabajos)}] {nombre} ({pl}, {cal})")
            fila["info"] = render(rp, salida, cache_dir=cache_dir, calidad=cal, plataforma=pl, log=lambda m: log("   " + m),
                                  progreso=(lambda e, f, i=i: progreso(i, len(trabajos), e, f)) if progreso else None)
            fila["ok"] = True
        except Cancelado:
            raise
        except Exception as e:  # noqa: BLE001
            fila["error"] = f"{type(e).__name__}: {e}"[:1500]
            log(f"   ERROR en {nombre}: {e}")
        fila["segundos"] = round(time.perf_counter() - t0, 1)
        res.append(fila)
    return res

