# -*- coding: utf-8 -*-
"""Escritor de FCPXML 1.9 (Final Cut Pro X), pensado para DaVinci Resolve (Archivo > Importar > Timeline).

Estructura:
  * La historia principal (spine) es V1: huecos (<gap>), tomas (<asset-clip srcEnable="video">) y transiciones
    (<transition> centradas en el corte; en FCPXML deben ser simétricas, así que una transición de un número impar
    de cuadros se alarga 1 cuadro hacia atrás).
  * Todo lo demás son clips conectados (lane 1.. para video, -1.. para audio) colgados del elemento de V1 que
    cubre su inicio; el offset de un clip conectado está en el tiempo local de su padre.
  * Velocidad: <timeMap> lineal; `start` en el tiempo local ya re-temporizado (segundo * 1/velocidad).
  * Imágenes fijas: asset de duración 0s usado con <video>.
  * Marcadores: dentro del elemento de V1 que cubre su instante.
"""
from __future__ import annotations

import os
import urllib.parse
import xml.etree.ElementTree as ET
from fractions import Fraction

from .modelo import Linea, bordes

UID_CROSS_DISSOLVE = "FxPlug:4731E73A-8DAC-4113-9A30-AE85B1761265"


def src_url(ruta: str) -> str:
    p = os.path.abspath(ruta).replace("\\", "/")
    return "file:///" + urllib.parse.quote(p, safe="/:")


def _t(fr: Fraction) -> str:
    fr = Fraction(fr)
    if fr.denominator == 1:
        return f"{fr.numerator}s"
    return f"{fr.numerator}/{fr.denominator}s"


def _sub(parent, tag, **attrib):
    return ET.SubElement(parent, tag, {k: str(v) for k, v in attrib.items() if v is not None})


class _Escritor:
    def __init__(self, L: Linea):
        self.L = L
        self.fps = L.fps
        self.res = None
        self.n = 0
        self.assets = {}
        self.formats = {}

    def f(self, cuadros) -> Fraction:
        return Fraction(int(cuadros), self.fps)

    def rid(self):
        self.n += 1
        return f"r{self.n}"

    def formato(self, w, h, con_rate=True, nombre=None):
        k = (w, h, con_rate)
        if k not in self.formats:
            rid = self.rid()
            at = dict(id=rid, width=w, height=h)
            if con_rate:
                at["frameDuration"] = _t(Fraction(1, self.fps))
            if nombre:
                at["name"] = nombre
            _sub(self.res, "format", **at)
            self.formats[k] = rid
        return self.formats[k]

    def asset(self, medio):
        if medio.ruta in self.assets:
            return self.assets[medio.ruta]
        rid = self.rid()
        at = dict(id=rid, name=medio.nombre, start="0s", hasVideo="1" if medio.tiene_video else None)
        if medio.tipo == "imagen":
            at["duration"] = "0s"
            at["format"] = self.formato(medio.ancho, medio.alto, con_rate=False)
            at["videoSources"] = "1"
        else:
            at["duration"] = _t(Fraction(round(medio.dur_s * 48000), 48000)) if not medio.tiene_video else \
                _t(Fraction(int(medio.dur_s * self.fps + 0.01), self.fps))
            if medio.tiene_video:
                at["format"] = self.formato(medio.ancho, medio.alto)
                at["videoSources"] = "1"
            if medio.tiene_audio:
                at.update(hasAudio="1", audioSources="1", audioChannels=medio.canales or 2,
                          audioRate=medio.sr or 48000)
        a = _sub(self.res, "asset", **at)
        _sub(a, "media-rep", kind="original-media", src=src_url(medio.ruta))
        self.assets[medio.ruta] = rid
        return rid

    def efecto_disolver(self):
        if not hasattr(self, "_fx_cd"):
            self._fx_cd = self.rid()
            _sub(self.res, "effect", id=self._fx_cd, name="Cross Dissolve", uid=UID_CROSS_DISSOLVE)
        return self._fx_cd

    # ------------------------------------------------------------------ elementos
    def elemento_clip(self, parent, c, offset: Fraction, start_media: Fraction, dur: Fraction, lane=None,
                      audio=False):
        """Crea un asset-clip / video. offset en tiempo local del padre; start_media en segundos de la media."""
        rid = self.asset(c.medio)
        v = c.vel
        if c.medio.tipo == "imagen":
            e = _sub(parent, "video", ref=rid, lane=lane, offset=_t(offset), name=c.nombre, start="0s",
                     duration=_t(dur), enabled=None if c.activo else "0")
            return e
        start_local = start_media / Fraction(v).limit_denominator(100000) if abs(v - 1) > 1e-9 else start_media
        if not audio:
            start_local = Fraction(round(start_local * self.fps), self.fps)
        else:
            start_local = Fraction(round(start_local * 48000), 48000)
        at = dict(ref=rid, lane=lane, offset=_t(offset), name=c.nombre, start=_t(start_local), duration=_t(dur),
                  tcFormat="NDF", enabled=None if c.activo else "0")
        if c.medio.tiene_video and c.medio.tiene_audio:
            at["srcEnable"] = "audio" if audio else "video"
        if c.medio.tiene_video and not audio:
            at["format"] = self.formato(c.medio.ancho, c.medio.alto)
        e = _sub(parent, "asset-clip", **at)
        if abs(v - 1) > 1e-9:
            tm = _sub(e, "timeMap")
            md = Fraction(round(c.medio.dur_s * 48000), 48000)
            _sub(tm, "timept", time="0s", value="0s", interp="linear")
            _sub(tm, "timept", time=_t(Fraction(round(md / Fraction(v).limit_denominator(100000) * 48000), 48000)),
                 value=_t(md), interp="linear")
        if not audio and abs(c.escala_fit - 1) > 1e-6:
            s = f"{c.escala_fit:.5f}".rstrip("0").rstrip(".")
            _sub(e, "adjust-transform", position="0 0", scale=f"{s} {s}")
        if audio and abs(c.nivel_db) > 1e-6:
            _sub(e, "adjust-volume", amount=f"{c.nivel_db:.2f}dB")
        return e

    def documento(self):
        L = self.L
        root = ET.Element("fcpxml", version="1.9")
        self.res = _sub(root, "resources")
        seq_fmt = self.formato(L.W, L.H, nombre=f"FFVideoFormat{L.H}p{L.fps}" if (L.W, L.H) in
                               ((1920, 1080), (1280, 720), (3840, 2160)) else None)
        lib = _sub(root, "library")
        ev = _sub(lib, "event", name="Dev-eyes Studio")
        pr = _sub(ev, "project", name=L.nombre)
        seq = _sub(pr, "sequence", format=seq_fmt, duration=_t(self.f(L.total)), tcStart="0s", tcFormat="NDF",
                   audioLayout="stereo", audioRate="48k")
        spine = _sub(seq, "spine")
        # --------------------------------------------------- V1 en la historia principal
        # En FCPXML las transiciones van centradas en el corte y deben ser de un número par de cuadros: se usa
        # n' = n - (n % 2) y, si un lado es un hueco (fundido desde/hacia negro), el corte se mueve al centro.
        import copy
        v1 = L.video[0]
        clips = [copy.copy(c) for c in sorted(v1.clips, key=lambda c: c.inicio)]
        por_ini = {c.inicio: c for c in clips}
        por_fin = {c.fin: c for c in clips}
        trans = []                 # (corte, n_par, tipo)
        for t in v1.transiciones:
            if t.tipo == "audio":
                continue
            n = max(2, t.dur - (t.dur % 2))
            if t.alineacion == "start-black":
                c = por_ini.get(t.corte)
                if c is None:
                    continue
                nuevo_ini = t.inicio + n // 2
                c.fuente_s = c.fuente_en(nuevo_ini, self.fps)
                c.inicio = nuevo_ini
                trans.append((nuevo_ini, n, t.tipo))
            elif t.alineacion == "end-black":
                c = por_fin.get(t.corte)
                if c is None:
                    continue
                c.fin = t.inicio + n // 2
                trans.append((c.fin, n, t.tipo))
            else:
                trans.append((t.corte, n, t.tipo))
        trans_por_corte = {c: (n, tp) for c, n, tp in trans}
        padres = []          # (offset_cuadros, dur_cuadros, elemento, start_local)
        cursor = 0

        def hueco(a, bb):
            g = _sub(spine, "gap", name="Hueco", offset=_t(self.f(a)), start=_t(self.f(a)), duration=_t(self.f(bb - a)))
            padres.append((a, bb - a, g, self.f(a)))

        def transicion(corte):
            n, tp = trans_por_corte.pop(corte)
            tr = _sub(spine, "transition", name={"disolver": "Cross Dissolve", "negro": "Dip to Black"}.get(tp, "Dip to White"),
                      offset=_t(self.f(corte) - self.f(n) / 2), duration=_t(self.f(n)))
            _sub(tr, "filter-video", ref=self.efecto_disolver(), name="Cross Dissolve")

        for c in clips:
            if c.inicio > cursor:
                hueco(cursor, c.inicio)
                cursor = c.inicio
            if c.inicio in trans_por_corte:
                transicion(c.inicio)
            start_media = Fraction(c.fuente_s).limit_denominator(48000)
            e = self.elemento_clip(spine, c, self.f(c.inicio), start_media, self.f(c.dur))
            padres.append((c.inicio, c.dur, e, Fraction(e.get("start")[:-1])))
            cursor = c.fin
            if cursor in trans_por_corte and cursor not in por_ini:
                transicion(cursor)          # fundido hacia un hueco
        if cursor < L.total:
            hueco(cursor, L.total)

        def padre_de(cuadro):
            for a, d, el, st in padres:
                if a <= cuadro < a + d:
                    return a, el, st
            a, d, el, st = padres[-1]
            return a, el, st

        def local(cuadro, exacto=None):
            a, el, st = padre_de(cuadro)
            t = exacto if exacto is not None else self.f(cuadro)
            return el, st + (t - self.f(a))

        # --------------------------------------------------- clips conectados
        pendientes = []            # (elemento_padre, hijo) para ordenar: primero conectados, luego marcadores
        lane = 0
        for p in L.video[1:]:
            lane += 1
            for c in p.clips:
                el, off = local(c.inicio)
                pendientes.append((el, "clip", (c, off, lane, False)))
        lane = 0
        for p in L.audio:
            lane -= 1
            for c in p.clips:
                el, off = local(c.inicio)
                pendientes.append((el, "clip", (c, off, lane, True)))
        for el, _, (c, off, ln, es_audio) in pendientes:
            start_media = Fraction(c.fuente_s).limit_denominator(48000)
            self.elemento_clip(el, c, off, start_media, self.f(c.dur), lane=ln, audio=es_audio)
        for m in L.marcadores:
            el, st = local(min(m.cuadro, L.total - 1))
            _sub(el, "marker", start=_t(st), duration=_t(Fraction(1, self.fps)), value=m.nombre,
                 note=m.comentario or None)
        # orden requerido por el DTD: timeMap/adjust-* antes que clips conectados, y marcadores después
        for el in spine:
            hijos = list(el)
            if not hijos:
                continue
            orden = {"timeMap": 0, "adjust-transform": 1, "adjust-volume": 2}
            hijos.sort(key=lambda h: (orden.get(h.tag, 5 if h.tag == "marker" else 3)))
            for h in list(el):
                el.remove(h)
            for h in hijos:
                el.append(h)
        return root


def escribir_fcpxml(linea: Linea, ruta: str) -> str:
    w = _Escritor(linea)
    root = w.documento()
    ET.indent(root, space="  ")
    xml = ET.tostring(root, encoding="unicode")
    with open(ruta, "w", encoding="utf-8", newline="\n") as fh:
        fh.write('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE fcpxml>\n')
        fh.write(xml)
        fh.write("\n")
    return ruta
