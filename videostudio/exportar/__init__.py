# -*- coding: utf-8 -*-
"""Exportación de un plan de Dev-eyes Studio para seguir editando en Premiere Pro, DaVinci Resolve u OTIO.

    from videostudio.exportar import exportar_proyecto
    info = exportar_proyecto("proyectos/X/plan.json", "salidas/X_premiere", "premiere")

Formatos: "premiere" (FCP7 XML: proyecto.xml), "resolve" (FCPXML 1.9: proyecto.fcpxml), "otio" (proyecto.otio)
o "todos". Los medios (tomas horneadas, overlays, capas, SFX, LUTs) son los mismos para todos los formatos.
Ver docs/exportar.md.
"""
from __future__ import annotations

import json
import os
import time

FORMATOS = ("premiere", "resolve", "otio", "todos")


def exportar_proyecto(plan_path: str, destino: str, formato: str = "todos", *, cache_dir: str | None = None,
                      jobs: int | None = None, horneado: str = "h264", copiar_fuentes: str = "audio",
                      marcadores: str = "compases", validar: bool = True, log=print, progreso=None) -> dict:
    """Exporta `plan_path` a la carpeta `destino`.

    formato: premiere | resolve | otio | todos (se aceptan varios separados por coma).
    horneado: "h264" (copia del render intermedio del motor, CRF 12) o "prores" (ProRes 422 HQ-ish, más pesado).
    copiar_fuentes: "nada" | "audio" (copia la música a media/fuentes) | "todo" (también los videos originales).
    marcadores: "compases" | "beats" | "secciones" (solo secciones y grupos).
    progreso(etapa, fraccion): callback opcional para la app.
    Devuelve un dict con las rutas generadas, estadísticas y el resultado de la validación.
    """
    from .construir import Exportador
    from .fcpxml import escribir_fcpxml
    from .otio_out import escribir_otio
    from .textos import escribir_leeme, escribir_textos
    from .xmeml import escribir_xmeml

    pedidos = {f.strip().lower() for f in str(formato).split(",") if f.strip()}
    if "todos" in pedidos or not pedidos:
        pedidos = {"premiere", "resolve", "otio"}
    malos = pedidos - set(FORMATOS)
    if malos:
        raise ValueError(f"formato desconocido: {', '.join(sorted(malos))} (usa {', '.join(FORMATOS)})")
    t0 = time.perf_counter()
    destino = os.path.abspath(destino)
    os.makedirs(destino, exist_ok=True)
    log = log or (lambda *a, **k: None)
    log(f"Exportando {plan_path} -> {destino} ({', '.join(sorted(pedidos))})")
    ex = Exportador(plan_path, destino, cache_dir=cache_dir, jobs=jobs, horneado=horneado,
                    copiar_fuentes=copiar_fuentes, marcadores=marcadores, log=log, progreso=progreso)
    L = ex.construir()
    archivos = {}
    if "premiere" in pedidos:
        archivos["premiere"] = escribir_xmeml(L, os.path.join(destino, "proyecto.xml"))
    if "resolve" in pedidos:
        archivos["resolve"] = escribir_fcpxml(L, os.path.join(destino, "proyecto.fcpxml"))
    if "otio" in pedidos:
        archivos["otio"] = escribir_otio(L, os.path.join(destino, "proyecto.otio"))
    archivos["textos"] = escribir_textos(L, destino)
    archivos["leeme"] = escribir_leeme(L, destino, archivos, horneado)
    info = dict(plan=os.path.abspath(plan_path), destino=destino, formatos=sorted(pedidos), archivos=archivos,
                secuencia=dict(ancho=L.W, alto=L.H, fps=L.fps, cuadros=L.total),
                pistas_video=[(p.nombre, len(p.clips)) for p in L.video],
                pistas_audio=[(p.nombre, len(p.clips)) for p in L.audio],
                marcadores=len(L.marcadores), notas=L.notas, estadisticas=L.info)
    if validar:
        from .validar import validar_exportacion
        info["validacion"] = validar_exportacion(destino, L, log=log)
    info["tiempo_s"] = round(time.perf_counter() - t0, 1)
    with open(os.path.join(destino, "exportacion.json"), "w", encoding="utf-8") as fh:
        json.dump(info, fh, ensure_ascii=False, indent=2, default=str)
    log(f"OK -> {destino} ({info['tiempo_s']} s)")
    return info
