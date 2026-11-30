# -*- coding: utf-8 -*-
"""Escritor de Final Cut Pro 7 XML (xmeml v4), el formato que Premiere Pro importa con Archivo > Importar.

Convenciones (las de FCP7 / Premiere):
  * Tiempos en cuadros de la secuencia (<rate> de la secuencia; también se usa como <rate> del clipitem).
  * Clip con transición en la cabeza: <start>-1</start>; en la cola: <end>-1</end>. <in>/<out> cubren toda la
    media usada, incluidos los "handles" que consume la transición.
  * Velocidad constante: filtro "Time Remap" (speed en %) y, como hace FCP7, <in>/<out>/<duration> en el tiempo
    de la media ya estirada (segundo_de_fuente * fps / velocidad).
  * Audio estéreo: cada pista estéreo se escribe "explotada" en dos pistas xmeml (canal 1 y 2) con los atributos
    premiereTrackType="Stereo", como las exporta Premiere, y los dos clipitems enlazados.
"""
from __future__ import annotations

import math
import os
import urllib.parse
import xml.etree.ElementTree as ET

from .modelo import Linea, bordes, elementos_ordenados


def pathurl(ruta: str) -> str:
    p = os.path.abspath(ruta).replace("\\", "/")
    return "file://localhost/" + urllib.parse.quote(p, safe="/")


def _sub(parent, tag, text=None, **attrib):
    e = ET.SubElement(parent, tag, {k: str(v) for k, v in attrib.items()})
    if text is not None:
        e.text = str(text)
    return e


def _rate(parent, fps):
    r = _sub(parent, "rate")
    _sub(r, "timebase", int(round(fps)))
    _sub(r, "ntsc", "FALSE")
    return r


def _bool(b):
    return "TRUE" if b else "FALSE"


class _Escritor:
    def __init__(self, linea: Linea):
        self.L = linea
        self.fps = linea.fps
        self.n_clip = 0
        self.files = {}          # ruta -> id
        self.master = {}

    def cid(self):
        self.n_clip += 1
        return f"clipitem-{self.n_clip}"

    # ------------------------------------------------------------------ file
    def file_el(self, parent, medio, dur_frames):
        ruta = medio.ruta
        if ruta in self.files:
            _sub(parent, "file", id=self.files[ruta])
            return
        fid = f"file-{len(self.files) + 1}"
        self.files[ruta] = fid
        f = _sub(parent, "file", id=fid)
        _sub(f, "name", medio.nombre)
        _sub(f, "pathurl", pathurl(ruta))
        _rate(f, self.fps)
        _sub(f, "duration", dur_frames)
        tc = _sub(f, "timecode")
        _rate(tc, self.fps)
        _sub(tc, "string", "00:00:00:00")
        _sub(tc, "frame", 0)
        _sub(tc, "displayformat", "NDF")
        md = _sub(f, "media")
        if medio.tiene_video or medio.tipo == "imagen":
            v = _sub(md, "video")
            sc = _sub(v, "samplecharacteristics")
            _rate(sc, self.fps)
            _sub(sc, "width", medio.ancho)
            _sub(sc, "height", medio.alto)
            _sub(sc, "anamorphic", "FALSE")
            _sub(sc, "pixelaspectratio", "square")
            _sub(sc, "fielddominance", "none")
        if medio.tiene_audio:
            a = _sub(md, "audio")
            sc = _sub(a, "samplecharacteristics")
            _sub(sc, "depth", 16)
            _sub(sc, "samplerate", medio.sr or 48000)
            _sub(a, "channelcount", medio.canales or 2)

    def masterclip(self, medio):
        if medio.ruta not in self.master:
            self.master[medio.ruta] = f"masterclip-{len(self.master) + 1}"
        return self.master[medio.ruta]

    # ------------------------------------------------------------------ tiempos de un clip
    def tiempos(self, clip, hi, hd, tcab, tcol):
        """(start, end, in, out, duration) en cuadros, con la convención del estiramiento por velocidad."""
        fps, v = self.fps, clip.vel
        start = -1 if tcab is not None else clip.inicio
        end = -1 if tcol is not None else clip.fin
        media_ini_s = clip.fuente_en(clip.inicio - hi, fps)          # segundo de la media en el primer cuadro usado
        n = clip.dur + hi + hd
        if clip.medio.tipo == "imagen":
            i0 = 0
            dur_media = max(self.L.total, n) + 1
        else:
            i0 = int(round(media_ini_s * fps / v))
            if clip.medio.tiene_video:
                dur_media = int(math.floor(clip.medio.dur_s * fps / v + 0.01))
            else:   # audio: el último cuadro parcial también existe
                dur_media = int(math.ceil(clip.medio.dur_s * fps / v - 0.01))
        return start, end, i0, i0 + n, dur_media

    # ------------------------------------------------------------------ filtros
    def filtro_movimiento(self, ci, escala):
        f = _sub(ci, "filter")
        e = _sub(f, "effect")
        _sub(e, "name", "Basic Motion")
        _sub(e, "effectid", "basic")
        _sub(e, "effectcategory", "motion")
        _sub(e, "effecttype", "motion")
        _sub(e, "mediatype", "video")
        p = _sub(e, "parameter", authoringApp="PremierePro")
        _sub(p, "parameterid", "scale")
        _sub(p, "name", "Scale")
        _sub(p, "valuemin", 0)
        _sub(p, "valuemax", 1000)
        _sub(p, "value", f"{escala:.4f}".rstrip("0").rstrip("."))
        p = _sub(e, "parameter", authoringApp="PremierePro")
        _sub(p, "parameterid", "center")
        _sub(p, "name", "Center")
        val = _sub(p, "value")
        _sub(val, "horiz", 0)
        _sub(val, "vert", 0)

    def filtro_velocidad(self, ci, vel):
        f = _sub(ci, "filter")
        e = _sub(f, "effect")
        _sub(e, "name", "Time Remap")
        _sub(e, "effectid", "timeremap")
        _sub(e, "effectcategory", "motion")
        _sub(e, "effecttype", "motion")
        _sub(e, "mediatype", "video")
        for pid, val in (("variablespeed", 0), ("speed", f"{vel * 100:.4f}".rstrip("0").rstrip(".")),
                         ("reverse", "FALSE"), ("frameblending", "FALSE")):
            p = _sub(e, "parameter", authoringApp="PremierePro")
            _sub(p, "parameterid", pid)
            _sub(p, "name", pid)
            if pid == "variablespeed":
                _sub(p, "valuemin", 0)
                _sub(p, "valuemax", 1)
            elif pid == "speed":
                _sub(p, "valuemin", -100000)
                _sub(p, "valuemax", 100000)
            _sub(p, "value", val)

    def filtro_nivel(self, ci, db):
        f = _sub(ci, "filter")
        e = _sub(f, "effect")
        _sub(e, "name", "Audio Levels")
        _sub(e, "effectid", "audiolevels")
        _sub(e, "effectcategory", "audiolevels")
        _sub(e, "effecttype", "audiolevels")
        _sub(e, "mediatype", "audio")
        p = _sub(e, "parameter", authoringApp="PremierePro")
        _sub(p, "parameterid", "level")
        _sub(p, "name", "Level")
        _sub(p, "valuemin", 0)
        _sub(p, "valuemax", 3.98109)
        _sub(p, "value", f"{min(3.98109, 10 ** (db / 20)):.5f}")

    # ------------------------------------------------------------------ transición
    def transicion(self, track, t, video=True):
        ti = _sub(track, "transitionitem")
        _sub(ti, "start", t.inicio)
        _sub(ti, "end", t.fin)
        _sub(ti, "alignment", t.alineacion)
        _rate(ti, self.fps)
        e = _sub(ti, "effect")
        if not video:
            _sub(e, "name", "Cross Fade (0dB)")
            _sub(e, "effectid", "KGAudioTransCrossFade0dB")
            _sub(e, "effecttype", "transition")
            _sub(e, "mediatype", "audio")
            return
        if t.tipo in ("negro", "blanco"):
            _sub(e, "name", "Dip to Color Dissolve")
            _sub(e, "effectid", "dipcolor")
            _sub(e, "effectcategory", "Dissolve")
            _sub(e, "effecttype", "transition")
            _sub(e, "mediatype", "video")
            _sub(e, "wipecode", 0)
            _sub(e, "wipeaccuracy", 100)
            _sub(e, "startratio", 0)
            _sub(e, "endratio", 1)
            _sub(e, "reverse", "FALSE")
            p = _sub(e, "parameter")
            _sub(p, "parameterid", "dipcolor")
            _sub(p, "name", "Color")
            val = _sub(p, "value")
            c = 0 if t.tipo == "negro" else 255
            _sub(val, "alpha", 255)
            _sub(val, "red", c)
            _sub(val, "green", c)
            _sub(val, "blue", c)
        else:
            _sub(e, "name", "Cross Dissolve")
            _sub(e, "effectid", "Cross Dissolve")
            _sub(e, "effectcategory", "Dissolve")
            _sub(e, "effecttype", "transition")
            _sub(e, "mediatype", "video")
            _sub(e, "wipecode", 0)
            _sub(e, "wipeaccuracy", 100)
            _sub(e, "startratio", 0)
            _sub(e, "endratio", 1)
            _sub(e, "reverse", "FALSE")

    # ------------------------------------------------------------------ pistas
    def pista_video(self, video_el, pista):
        track = _sub(video_el, "track")
        b = bordes(pista)
        for it in elementos_ordenados(pista):
            if not hasattr(it, "medio"):
                self.transicion(track, it, video=True)
                continue
            c = it
            hi, hd, tcab, tcol = b[id(c)]
            start, end, i0, i1, dm = self.tiempos(c, hi, hd, tcab, tcol)
            ci = _sub(track, "clipitem", id=self.cid())
            _sub(ci, "masterclipid", self.masterclip(c.medio))
            _sub(ci, "name", c.nombre)
            _sub(ci, "enabled", _bool(c.activo))
            _sub(ci, "duration", dm)
            _rate(ci, self.fps)
            _sub(ci, "start", start)
            _sub(ci, "end", end)
            _sub(ci, "in", i0)
            _sub(ci, "out", i1)
            if c.medio.alfa or c.medio.tipo == "imagen" or c.rol in ("overlay", "capa"):
                _sub(ci, "alphatype", "straight")
            _sub(ci, "pixelaspectratio", "square")
            _sub(ci, "anamorphic", "FALSE")
            self.file_el(ci, c.medio, dm)
            if c.medio.tiene_audio and c.medio.tipo == "video":
                st = _sub(ci, "sourcetrack")
                _sub(st, "mediatype", "video")
                _sub(st, "trackindex", 1)
            if abs(c.escala - 100) > 1e-6:
                self.filtro_movimiento(ci, c.escala)
            if abs(c.vel - 1) > 1e-6:
                self.filtro_velocidad(ci, c.vel)
            if c.notas:
                _sub(ci, "comments").append(_mk("mastercomment1", c.notas))
        _sub(track, "enabled", "TRUE")
        _sub(track, "locked", "FALSE")
        return track

    def pistas_audio(self, audio_el, pistas):
        """Cada pista estéreo -> 2 pistas xmeml (canal 1 y 2) enlazadas."""
        idx_track = 0
        for pista in pistas:
            canales = 2 if pista.canales >= 2 else 1
            b = bordes(pista)
            items = elementos_ordenados(pista)
            ids = {}           # id(clip) -> [clipitem ids por canal]
            pos = {}           # id(clip) -> índice (1-based) del clipitem en su pista
            hechos = []        # (elemento clipitem, id(clip))
            for ch in range(canales):
                attrs = {}
                if canales == 2:
                    attrs = dict(currentExplodedTrackIndex=ch, totalExplodedTrackCount=2, premiereTrackType="Stereo")
                track = _sub(audio_el, "track", **attrs)
                idx_track += 1
                k = 0
                for it in items:
                    if not hasattr(it, "medio"):
                        self.transicion(track, it, video=False)
                        continue
                    c = it
                    hi, hd, tcab, tcol = b[id(c)]
                    start, end, i0, i1, dm = self.tiempos(c, hi, hd, tcab, tcol)
                    cid = self.cid()
                    ids.setdefault(id(c), []).append((cid, idx_track))
                    k += 1
                    pos[id(c)] = k
                    ci = _sub(track, "clipitem", id=cid, premiereChannelType="stereo" if canales == 2 else "mono")
                    _sub(ci, "masterclipid", self.masterclip(c.medio))
                    _sub(ci, "name", c.nombre)
                    _sub(ci, "enabled", _bool(c.activo))
                    _sub(ci, "duration", dm)
                    _rate(ci, self.fps)
                    _sub(ci, "start", start)
                    _sub(ci, "end", end)
                    _sub(ci, "in", i0)
                    _sub(ci, "out", i1)
                    self.file_el(ci, c.medio, dm)
                    st = _sub(ci, "sourcetrack")
                    _sub(st, "mediatype", "audio")
                    _sub(st, "trackindex", ch + 1 if (c.medio.canales or 2) >= 2 else 1)
                    if abs(c.vel - 1) > 1e-6:
                        self.filtro_velocidad(ci, c.vel)
                    self.filtro_nivel(ci, c.nivel_db)
                    hechos.append((ci, id(c)))
                _sub(track, "enabled", "TRUE")
                _sub(track, "locked", "FALSE")
                _sub(track, "outputchannelindex", ch + 1 if canales == 2 else 1)
            if canales == 2:
                # enlaces entre los dos canales de cada clip
                for ci, ref in hechos:
                        for (cid, tidx) in ids[ref]:
                            ln = _sub(ci, "link")
                            _sub(ln, "linkclipref", cid)
                            _sub(ln, "mediatype", "audio")
                            _sub(ln, "trackindex", tidx)
                            _sub(ln, "clipindex", pos[ref])
                            _sub(ln, "groupindex", 1)

    # ------------------------------------------------------------------ secuencia
    def documento(self) -> ET.Element:
        L = self.L
        root = ET.Element("xmeml", version="4")
        seq = _sub(root, "sequence", id="sequence-1")
        _sub(seq, "name", L.nombre)
        _sub(seq, "duration", L.total)
        _rate(seq, self.fps)
        tc = _sub(seq, "timecode")
        _rate(tc, self.fps)
        _sub(tc, "string", "00:00:00:00")
        _sub(tc, "frame", 0)
        _sub(tc, "displayformat", "NDF")
        media = _sub(seq, "media")
        video = _sub(media, "video")
        fmt = _sub(video, "format")
        sc = _sub(fmt, "samplecharacteristics")
        _rate(sc, self.fps)
        _sub(sc, "width", L.W)
        _sub(sc, "height", L.H)
        _sub(sc, "anamorphic", "FALSE")
        _sub(sc, "pixelaspectratio", "square")
        _sub(sc, "fielddominance", "none")
        _sub(sc, "colordepth", 24)
        for p in L.video:
            self.pista_video(video, p)
        audio = _sub(media, "audio")
        _sub(audio, "numOutputChannels", 2)
        fmt = _sub(audio, "format")
        sc = _sub(fmt, "samplecharacteristics")
        _sub(sc, "depth", 16)
        _sub(sc, "samplerate", 48000)
        outs = _sub(audio, "outputs")
        for i in (1, 2):
            g = _sub(outs, "group")
            _sub(g, "index", i)
            _sub(g, "numchannels", 1)
            _sub(g, "downmix", 0)
            ch = _sub(g, "channel")
            _sub(ch, "index", i)
        self.pistas_audio(audio, L.audio)
        for m in L.marcadores:
            mk = _sub(seq, "marker")
            _sub(mk, "comment", m.comentario or "")
            _sub(mk, "name", m.nombre)
            _sub(mk, "in", m.cuadro)
            _sub(mk, "out", -1)
        return root


def _mk(tag, text):
    e = ET.Element(tag)
    e.text = text
    return e


def escribir_xmeml(linea: Linea, ruta: str) -> str:
    w = _Escritor(linea)
    root = w.documento()
    ET.indent(root, space="  ")
    xml = ET.tostring(root, encoding="unicode")
    with open(ruta, "w", encoding="utf-8", newline="\n") as fh:
        fh.write('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE xmeml>\n')
        fh.write(xml)
        fh.write("\n")
    return ruta
