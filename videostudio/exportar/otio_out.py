# -*- coding: utf-8 -*-
"""Línea neutra -> OpenTimelineIO (.otio nativo, con rutas RELATIVAS a la carpeta de exportación cuando el medio
está dentro de ella; la ruta absoluta queda en metadata['deveyes']['ruta_absoluta'])."""
from __future__ import annotations

import os
import urllib.parse

import opentimelineio as otio

from .modelo import Linea, bordes

RT = otio.opentime.RationalTime
TR = otio.opentime.TimeRange


def _url(ruta: str, base: str | None):
    ruta = os.path.abspath(ruta)
    if base:
        try:
            rel = os.path.relpath(ruta, base)
            if not rel.startswith(".."):
                return rel.replace("\\", "/")
        except ValueError:
            pass
    return "file:///" + urllib.parse.quote(ruta.replace("\\", "/"), safe="/:")


def a_otio(L: Linea, base: str | None = None) -> otio.schema.Timeline:
    fps = L.fps
    tl = otio.schema.Timeline(name=L.nombre, global_start_time=RT(0, fps))
    tl.metadata["deveyes"] = dict(ancho=L.W, alto=L.H, fps=fps, info=_json_safe(L.info))
    refs = {}

    def ref(medio):
        if medio.ruta not in refs:
            if medio.tipo == "imagen":
                ar = None
            else:
                ar = TR(RT(0, fps), RT(int(medio.dur_s * fps + 0.01), fps))
            r = otio.schema.ExternalReference(target_url=_url(medio.ruta, base), available_range=ar)
            r.metadata["deveyes"] = dict(ruta_absoluta=medio.ruta, tipo=medio.tipo, ancho=medio.ancho, alto=medio.alto,
                                    alfa=medio.alfa)
            refs[medio.ruta] = r
        return refs[medio.ruta]

    def pista(p, kind):
        tr = otio.schema.Track(name=p.nombre, kind=kind)
        tr.metadata["deveyes"] = dict(nota=p.nota)
        b = bordes(p)
        cursor = 0
        trans = {t.corte: t for t in p.transiciones}
        clips = sorted(p.clips, key=lambda c: c.inicio)
        for c in clips:
            if c.inicio > cursor:
                tr.append(otio.schema.Gap(source_range=TR(RT(0, fps), RT(c.inicio - cursor, fps))))
            t = trans.get(c.inicio)
            if t is not None and t.alineacion != "end-black":
                tr.append(otio.schema.Transition(
                    name=t.nombre or t.tipo,
                    transition_type=otio.schema.TransitionTypes.SMPTE_Dissolve,
                    in_offset=RT(t.corte - t.inicio, fps), out_offset=RT(t.fin - t.corte, fps),
                    metadata={"deveyes": dict(tipo=t.tipo, alineacion=t.alineacion)}))
            cl = otio.schema.Clip(name=c.nombre, media_reference=ref(c.medio),
                                  source_range=TR(RT(c.fuente_s * fps, fps), RT(c.dur, fps)))
            cl.enabled = bool(c.activo)
            cl.metadata["deveyes"] = dict(rol=c.rol, notas=c.notas, escala=c.escala, escala_fit=c.escala_fit,
                                     nivel_db=c.nivel_db, velocidad=c.vel)
            if abs(c.vel - 1) > 1e-9:
                cl.effects.append(otio.schema.LinearTimeWarp(name="velocidad", time_scalar=c.vel))
            if kind == otio.schema.TrackKind.Audio and abs(c.nivel_db) > 1e-9:
                cl.effects.append(otio.schema.Effect(name="nivel", effect_name="AudioLevel",
                                                     metadata={"deveyes": {"db": c.nivel_db}}))
            tr.append(cl)
            cursor = c.fin
            t2 = trans.get(c.fin)
            if t2 is not None and t2.alineacion == "end-black":
                tr.append(otio.schema.Transition(
                    name=t2.nombre or t2.tipo, transition_type=otio.schema.TransitionTypes.SMPTE_Dissolve,
                    in_offset=RT(t2.corte - t2.inicio, fps), out_offset=RT(0, fps),
                    metadata={"deveyes": dict(tipo=t2.tipo, alineacion=t2.alineacion)}))
        if cursor < L.total:
            tr.append(otio.schema.Gap(source_range=TR(RT(0, fps), RT(L.total - cursor, fps))))
        return tr

    for p in L.video:
        tl.tracks.append(pista(p, otio.schema.TrackKind.Video))
    for p in L.audio:
        tl.tracks.append(pista(p, otio.schema.TrackKind.Audio))
    for m in L.marcadores:
        mk = otio.schema.Marker(name=m.nombre, marked_range=TR(RT(m.cuadro, fps), RT(0, fps)),
                                color=otio.schema.MarkerColor.GREEN if m.tipo == "compas" else
                                (otio.schema.MarkerColor.RED if m.tipo == "transicion" else otio.schema.MarkerColor.BLUE),
                                metadata={"deveyes": dict(tipo=m.tipo, comentario=m.comentario)})
        tl.tracks.markers.append(mk)
    return tl


def _json_safe(o):
    if isinstance(o, dict):
        return {str(k): _json_safe(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_json_safe(v) for v in o]
    if isinstance(o, (int, float, str, bool)) or o is None:
        return o
    return str(o)


def escribir_otio(L: Linea, ruta: str) -> str:
    tl = a_otio(L, base=os.path.dirname(os.path.abspath(ruta)))
    otio.adapters.write_to_file(tl, ruta)
    return ruta
