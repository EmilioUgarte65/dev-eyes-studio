# -*- coding: utf-8 -*-
"""Utilidades de prueba: un plan mínimo por efecto y render SOLO de la etapa de tomas (sin audio ni pasada
final), con el schema fusionado en un archivo temporal."""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
import time

from videostudio.efectos.esquema import usar_schema_temporal

TMP = os.environ.get("DEVEYES_FX_TMP") or os.path.join(tempfile.gettempdir(), "deveyes_fx_pruebas")


def clip_sintetico(ruta: str, dur: float = 12.0, w: int = 480, h: int = 196):
    """Video de prueba 'pixel art': testsrc2 a baja resolución escalado con vecino más cercano."""
    if os.path.exists(ruta):
        return ruta
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=s={w // 4}x{h // 4}:r=30:d={dur}",
                    "-vf", f"scale={w}:{h}:flags=neighbor", "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p",
                    ruta], check=True)
    return ruta


def plan_efecto(fuente: str, efectos_toma=None, efectos_globales=None, transicion=None, W=480, H=196,
                dur=2.0, bpm=120, inicio=1.0, dos_tomas=False, ruta_plan=None) -> str:
    tomas = [{"fuente": "V", "inicio": inicio, "dur": dur}]
    if efectos_toma:
        tomas[0]["efectos"] = efectos_toma
    timeline = [{"id": "g0", "tomas": tomas}]
    if dos_tomas or transicion:
        timeline.append({"id": "g1", "transicion": transicion, "tomas": [{"fuente": "V", "inicio": inicio + 4, "dur": dur}]})
    plan = {"formato": "deveyes/plan@1", "proyecto": {"ancho": W, "alto": H, "fps": 30},
            "fuentes": {"V": fuente}, "musica": {"bpm": bpm, "primer_beat": 0.0, "tramos": []},
            "timeline": timeline}
    if efectos_globales:
        plan["efectos"] = efectos_globales
    ruta_plan = ruta_plan or os.path.join(TMP, "planes", f"p_{abs(hash(json.dumps(plan, sort_keys=True)))}.json")
    os.makedirs(os.path.dirname(ruta_plan), exist_ok=True)
    with open(ruta_plan, "w", encoding="utf-8") as fh:
        json.dump(plan, fh, ensure_ascii=False)
    return ruta_plan


def render_tomas_de(ruta_plan: str, cache_dir: str | None = None, jobs: int = 2) -> tuple[list, float]:
    """Carga el plan (con schema fusionado) y renderiza solo las tomas. Devuelve (rutas, segundos)."""
    from videostudio.engine.cache import Cache
    from videostudio.engine.plan import cargar_plan
    from videostudio.engine.video import preparar_tomas, render_tomas
    usar_schema_temporal(os.path.join(TMP, "plan.schema.fusionado.json"))
    plan, _ = cargar_plan(ruta_plan)
    cache = Cache(cache_dir or os.path.join(TMP, "cache"))
    venc = ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "20", "-pix_fmt", "yuv420p"]
    grupos = preparar_tomas(plan, cache, venc)
    t = time.perf_counter()
    render_tomas(grupos, jobs)
    return [tt for g in grupos for tt in g], time.perf_counter() - t
