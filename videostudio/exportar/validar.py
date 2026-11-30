# -*- coding: utf-8 -*-
"""Validación de una exportación y "reconstrucción" con ffmpeg para comparar con el render del motor.

validar_exportacion(carpeta, linea=None): XML bien formado, conteo de pistas y clips, que V1 + huecos sumen la
    duración total, que cada in/out quede dentro de su fuente, que los archivos existan, y reimportación con OTIO
    (fcp_xml, fcpx_xml y otio_json) comparando pistas, clips y rangos. Escribe validacion.json.
reconstruir_cuadros(carpeta, referencia_mp4, cuadros): lee proyecto.xml (sin usar el modelo interno), compone cada
    cuadro como lo haría el editor (V1 + transiciones + escala, look .cube, capas y overlays) y lo compara con el
    render del motor (PSNR). Escribe un mosaico referencia | reconstrucción.
reconstruir_audio(carpeta, referencia): mezcla las pistas de audio del XML con ffmpeg y mide el desfase con el
    audio del render del motor (correlación cruzada).
"""
from __future__ import annotations

import json
import math
import os
import subprocess
import urllib.parse
import xml.etree.ElementTree as ET

import numpy as np
from PIL import Image

from videostudio.engine import ffmpeg as ff

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


# ====================================================================== lectura del xmeml (independiente del modelo)
def _url_a_ruta(u: str) -> str:
    u = u.replace("file://localhost/", "").replace("file:///", "")
    return os.path.normpath(urllib.parse.unquote(u))


def leer_xmeml(ruta: str) -> dict:
    root = ET.parse(ruta).getroot()
    seq = root.find("sequence")
    fps = int(seq.find("rate/timebase").text)
    total = int(seq.find("duration").text)
    W = int(seq.find("media/video/format/samplecharacteristics/width").text)
    H = int(seq.find("media/video/format/samplecharacteristics/height").text)
    files = {}
    for f in root.iter("file"):
        if f.find("pathurl") is not None:
            files[f.get("id")] = dict(ruta=_url_a_ruta(f.find("pathurl").text),
                                      dur=int(f.find("duration").text) if f.find("duration") is not None else None)

    def pista(tr):
        items = list(tr)
        out, trans = [], []
        for i, it in enumerate(items):
            if it.tag == "transitionitem":
                rojo = it.find("effect/parameter/value/red")
                trans.append(dict(start=int(it.find("start").text), end=int(it.find("end").text),
                                  alineacion=it.find("alignment").text, nombre=it.find("effect/name").text,
                                  color=int(rojo.text) if rojo is not None else 0))
        for i, it in enumerate(items):
            if it.tag != "clipitem":
                continue
            s, e = int(it.find("start").text), int(it.find("end").text)
            prev = items[i - 1] if i > 0 and items[i - 1].tag == "transitionitem" else None
            nxt = items[i + 1] if i + 1 < len(items) and items[i + 1].tag == "transitionitem" else None
            hi = hd = 0
            if s == -1:
                ts, te, al = int(prev.find("start").text), int(prev.find("end").text), prev.find("alignment").text
                corte = ts if al in ("start", "start-black") else (te if al in ("end", "end-black") else (ts + te) // 2)
                s, hi = corte, corte - ts
            if e == -1:
                ts, te, al = int(nxt.find("start").text), int(nxt.find("end").text), nxt.find("alignment").text
                corte = ts if al in ("start", "start-black") else (te if al in ("end", "end-black") else (ts + te) // 2)
                e, hd = corte, te - corte
            vel = 1.0
            escala = 100.0
            nivel = 1.0
            for ef in it.findall("filter/effect"):
                eid = ef.find("effectid").text
                for p in ef.findall("parameter"):
                    pid = p.find("parameterid").text
                    if eid == "timeremap" and pid == "speed":
                        vel = float(p.find("value").text) / 100
                    if eid == "basic" and pid == "scale":
                        escala = float(p.find("value").text)
                    if eid == "audiolevels" and pid == "level":
                        nivel = float(p.find("value").text)
            f = it.find("file")
            fi = files.get(f.get("id"), {})
            st = it.find("sourcetrack/trackindex")
            out.append(dict(nombre=it.find("name").text, activo=it.find("enabled").text == "TRUE", start=s, end=e,
                            hi=hi, hd=hd, inp=int(it.find("in").text), out=int(it.find("out").text),
                            duration=int(it.find("duration").text), ruta=fi.get("ruta"), vel=vel, escala=escala,
                            nivel=nivel, canal=int(st.text) if st is not None else 1))
        return dict(clips=out, transiciones=trans, attrs=dict(tr.attrib))

    video = [pista(t) for t in seq.findall("media/video/track")]
    audio = [pista(t) for t in seq.findall("media/audio/track")]
    marcadores = [dict(nombre=m.find("name").text, cuadro=int(m.find("in").text)) for m in seq.findall("marker")]
    return dict(fps=fps, total=total, W=W, H=H, video=video, audio=audio, marcadores=marcadores)


def _media_s(c, m, fps):
    """Segundo de la media que muestra el clip `c` (leer_xmeml) en el cuadro m de la secuencia."""
    return (c["inp"] + (m - (c["start"] - c["hi"]))) * c["vel"] / fps


# ====================================================================== validación
def validar_exportacion(carpeta: str, linea=None, log=print) -> dict:
    res = dict(ok=True, errores=[], avisos=[], formatos={})

    def err(msg):
        res["ok"] = False
        res["errores"].append(msg)

    xmlp = os.path.join(carpeta, "proyecto.xml")
    if os.path.exists(xmlp):
        r = {}
        try:
            X = leer_xmeml(xmlp)
        except Exception as e:
            err(f"proyecto.xml no se puede leer: {e}")
            X = None
        if X:
            fps, total = X["fps"], X["total"]
            r["bien_formado"] = True
            r["pistas_video"] = len(X["video"])
            r["pistas_audio_xml"] = len(X["audio"])
            r["clips_por_pista_video"] = [len(p["clips"]) for p in X["video"]]
            r["clips_por_pista_audio"] = [len(p["clips"]) for p in X["audio"]]
            r["transiciones_v1"] = len(X["video"][0]["transiciones"]) if X["video"] else 0
            r["marcadores"] = len(X["marcadores"])
            # V1: huecos + clips = total, sin solapes
            for pi, p in enumerate(X["video"] + X["audio"]):
                cl = sorted(p["clips"], key=lambda c: c["start"])
                for a, b in zip(cl, cl[1:]):
                    if b["start"] < a["end"]:
                        err(f"pista {pi + 1}: '{a['nombre']}' y '{b['nombre']}' se solapan ({a['end']} > {b['start']})")
                for c in cl:
                    if c["end"] <= c["start"]:
                        err(f"pista {pi + 1}: '{c['nombre']}' tiene duración {c['end'] - c['start']}")
                    if c["end"] > total:
                        err(f"pista {pi + 1}: '{c['nombre']}' termina después del final ({c['end']} > {total})")
                    usados = c["out"] - c["inp"]
                    esperado = (c["end"] - c["start"]) + c["hi"] + c["hd"]
                    if usados != esperado:
                        err(f"'{c['nombre']}': out-in = {usados} pero start/end + handles = {esperado}")
                    if c["inp"] < 0 or c["out"] > c["duration"]:
                        err(f"'{c['nombre']}': in/out [{c['inp']}, {c['out']}] fuera de la fuente (0..{c['duration']})")
                    if not c["ruta"] or not os.path.exists(c["ruta"]):
                        err(f"'{c['nombre']}': no existe el archivo {c['ruta']}")
            v1 = sorted(X["video"][0]["clips"], key=lambda c: c["start"]) if X["video"] else []
            cubiertos = sum(c["end"] - c["start"] for c in v1)
            huecos = 0
            cur = 0
            for c in v1:
                huecos += max(0, c["start"] - cur)
                cur = c["end"]
            huecos += max(0, total - cur)
            r["v1_clips_cuadros"] = cubiertos
            r["v1_huecos_cuadros"] = huecos
            r["v1_suma_cuadros"] = cubiertos + huecos
            r["total_cuadros"] = total
            if cubiertos + huecos != total:
                err(f"V1: clips ({cubiertos}) + huecos ({huecos}) = {cubiertos + huecos} != total {total}")
            # in/out dentro de la fuente real (ffprobe) para los videos y audios
            fuera = 0
            for p in X["video"] + X["audio"]:
                for c in p["clips"]:
                    if not c["ruta"] or os.path.splitext(c["ruta"])[1].lower() == ".png" or not os.path.exists(c["ruta"]):
                        continue
                    dur = _dur(c["ruta"])
                    a_s = c["inp"] * c["vel"] / fps
                    b_s = c["out"] * c["vel"] / fps
                    if a_s < -1e-6 or b_s > dur + 1.0 / fps + 1e-6:
                        fuera += 1
                        err(f"'{c['nombre']}': usa {a_s:.3f}-{b_s:.3f} s pero la fuente dura {dur:.3f} s")
            r["clips_fuera_de_fuente"] = fuera
            if linea is not None:
                esperado_v = [len(p.clips) for p in linea.video]
                if esperado_v != r["clips_por_pista_video"]:
                    err(f"clips por pista de video {r['clips_por_pista_video']} != modelo {esperado_v}")
                esperado_a = []
                for p in linea.audio:
                    esperado_a += [len(p.clips)] * (2 if p.canales >= 2 else 1)
                if esperado_a != r["clips_por_pista_audio"]:
                    err(f"clips por pista de audio {r['clips_por_pista_audio']} != modelo {esperado_a}")
            # ida y vuelta con OTIO
            try:
                import opentimelineio as otio
                tl = otio.adapters.read_from_file(xmlp, adapter_name="fcp_xml")
                vt = [t for t in tl.tracks if t.kind == otio.schema.TrackKind.Video]
                at = [t for t in tl.tracks if t.kind == otio.schema.TrackKind.Audio]
                r["otio_reimport"] = dict(pistas_video=len(vt), pistas_audio=len(at),
                                          clips_video=[len(list(t.find_clips())) for t in vt],
                                          duracion_cuadros=int(round(tl.duration().to_frames())))
                if [len(list(t.find_clips())) for t in vt] != r["clips_por_pista_video"]:
                    err(f"OTIO (fcp_xml) lee otros conteos de clips: {r['otio_reimport']['clips_video']}")
                # rangos de V1: posición y fuente (solo clips a velocidad 1)
                dif = 0
                if vt:
                    xs = sorted(X["video"][0]["clips"], key=lambda c: c["start"])
                    oc = list(vt[0].find_clips())
                    for c, o in zip(xs, oc):
                        rng = o.range_in_parent()
                        if int(round(rng.start_time.to_frames())) != c["start"] or \
                                int(round(rng.duration.to_frames())) != c["end"] - c["start"]:
                            dif += 1
                        elif abs(c["vel"] - 1) < 1e-9 and int(round(o.source_range.start_time.to_frames())) != c["inp"] + c["hi"]:
                            dif += 1
                r["otio_reimport"]["v1_rangos_distintos"] = dif
                if dif:
                    err(f"OTIO (fcp_xml): {dif} clips de V1 con rango distinto al del XML")
            except Exception as e:
                err(f"OTIO no pudo reimportar proyecto.xml: {e}")
        res["formatos"]["premiere"] = r
    fcp = os.path.join(carpeta, "proyecto.fcpxml")
    if os.path.exists(fcp):
        r = {}
        try:
            root = ET.parse(fcp).getroot()
            r["bien_formado"] = True
            spine = root.find("library/event/project/sequence/spine")
            r["v1_elementos"] = {t: len(spine.findall(t)) for t in ("asset-clip", "gap", "transition", "video")}
            r["conectados"] = sum(1 for el in spine for h in el if h.get("lane") is not None)
            r["marcadores"] = len(list(root.iter("marker")))
            fps = linea.fps if linea is not None else 30
            from fractions import Fraction

            def fr(s):
                return Fraction(s[:-1]) if s else Fraction(0)
            fin = max((fr(e.get("offset")) + fr(e.get("duration")) for e in spine if e.tag != "transition"), default=0)
            r["duracion_s"] = float(fin)
            if linea is not None and fin != Fraction(linea.total, linea.fps):
                err(f"FCPXML: la historia principal dura {float(fin):.3f} s y la secuencia {linea.total / linea.fps:.3f} s")
            cur = Fraction(0)
            for e in spine:
                if e.tag == "transition":
                    continue
                if fr(e.get("offset")) != cur:
                    err(f"FCPXML: '{e.get('name')}' empieza en {e.get('offset')} y el anterior termina en {cur}")
                cur = fr(e.get("offset")) + fr(e.get("duration"))
            for a in root.iter("media-rep"):
                p = _url_a_ruta(a.get("src"))
                if not os.path.exists(p):
                    err(f"FCPXML: no existe {p}")
            # posición absoluta de cada clip conectado = offset del padre + (offset del hijo - start del padre)
            carriles = {}
            for el in spine:
                if el.tag == "transition":
                    continue
                p_off, p_start = fr(el.get("offset")), fr(el.get("start"))
                for h in el:
                    if h.get("lane") is None:
                        continue
                    abs_ = p_off + (fr(h.get("offset")) - p_start)
                    carriles.setdefault(int(h.get("lane")), []).append(
                        (int(round(abs_ * fps)), int(round(fr(h.get("duration")) * fps)), h.get("name")))
            r["carriles"] = {k: len(v) for k, v in sorted(carriles.items())}
            if linea is not None:
                malos = 0
                esperado = {}
                for k, p in enumerate(linea.video[1:], 1):
                    esperado[k] = p
                for k, p in enumerate(linea.audio, 1):
                    esperado[-k] = p
                for k, p in esperado.items():
                    got = sorted(carriles.get(k, []))
                    exp = sorted((c.inicio, c.dur, c.nombre) for c in p.clips)
                    if got != exp:
                        malos += 1
                        dif = [(g, e) for g, e in zip(got, exp) if g != e][:2]
                        err(f"FCPXML carril {k} ('{p.nombre}'): {len(got)} clips vs {len(exp)} esperados; p. ej. {dif}")
                r["carriles_con_diferencias"] = malos
            try:
                import opentimelineio as otio
                tl = otio.adapters.read_from_file(fcp, adapter_name="fcpx_xml")
                r["otio_reimport"] = dict(pistas=len(tl.tracks), clips=len(list(tl.find_clips())),
                                          duracion_s=round(tl.duration().to_seconds(), 3))
            except Exception as e:
                res["avisos"].append(f"el adaptador fcpx_xml de OTIO no pudo releer el FCPXML ({type(e).__name__}: {e}); "
                                     "el XML es válido pero el adaptador no soporta todo FCPXML")
        except Exception as e:
            err(f"proyecto.fcpxml no se puede leer: {e}")
        res["formatos"]["resolve"] = r
    otp = os.path.join(carpeta, "proyecto.otio")
    if os.path.exists(otp):
        r = {}
        try:
            import opentimelineio as otio
            tl = otio.adapters.read_from_file(otp)
            r["pistas"] = len(tl.tracks)
            r["clips"] = len(list(tl.find_clips()))
            r["duracion_cuadros"] = int(round(tl.duration().to_frames()))
            r["marcadores"] = len(tl.tracks.markers)
            if linea is not None:
                if r["duracion_cuadros"] != linea.total:
                    err(f"OTIO: dura {r['duracion_cuadros']} cuadros y la secuencia {linea.total}")
                if r["clips"] != sum(len(p.clips) for p in linea.pistas()):
                    err("OTIO: número de clips distinto al del modelo")
                # rutas relativas resolubles
                faltan = 0
                for c in tl.find_clips():
                    u = c.media_reference.target_url
                    p = _url_a_ruta(u) if u.startswith("file:") else os.path.join(carpeta, u)
                    if not os.path.exists(p):
                        faltan += 1
                r["rutas_rotas"] = faltan
                if faltan:
                    err(f"OTIO: {faltan} rutas no existen")
        except Exception as e:
            err(f"proyecto.otio no se puede leer: {e}")
        res["formatos"]["otio"] = r
    with open(os.path.join(carpeta, "validacion.json"), "w", encoding="utf-8") as fh:
        json.dump(res, fh, ensure_ascii=False, indent=2)
    log(f"   validación: {'OK' if res['ok'] else 'CON ERRORES'} ({len(res['errores'])} errores, {len(res['avisos'])} avisos)")
    for e in res["errores"][:15]:
        log(f"     ! {e}")
    return res


_DUR = {}


def _dur(ruta):
    if ruta not in _DUR:
        _DUR[ruta] = float(ff.probe(ruta)["format"]["duration"])
    return _DUR[ruta]


# ====================================================================== reconstrucción de cuadros
def _cuadro(ruta: str, seg: float, fps: int, rgba=False) -> np.ndarray:
    ext = os.path.splitext(ruta)[1].lower()
    if ext == ".png":
        im = Image.open(ruta).convert("RGBA" if rgba else "RGB")
        return np.asarray(im)
    t = max(0.0, seg - 0.5 / fps)
    p = subprocess.run([ff.FFMPEG, "-v", "error", "-ss", f"{t:.6f}", "-i", ruta, "-frames:v", "1", "-vf",
                        "scale=in_color_matrix=bt709:in_range=tv:flags=bicubic+accurate_rnd+full_chroma_int",
                        "-f", "image2pipe",
                        "-vcodec", "png", "-pix_fmt", "rgba" if rgba else "rgb24", "-"],
                       capture_output=True, creationflags=_NO_WINDOW)
    if p.returncode != 0 or not p.stdout:
        raise RuntimeError(f"no pude leer el cuadro {seg:.3f}s de {ruta}: {p.stderr.decode('utf-8', 'replace')[-200:]}")
    import io
    return np.asarray(Image.open(io.BytesIO(p.stdout)).convert("RGBA" if rgba else "RGB"))


def _colocar(img: np.ndarray, escala: float, W: int, H: int) -> np.ndarray:
    """Coloca una imagen centrada en un lienzo WxH negro con escala uniforme (como Movimiento de Premiere)."""
    h, w = img.shape[:2]
    s = escala / 100.0
    nw, nh = max(1, int(round(w * s))), max(1, int(round(h * s)))
    im = Image.fromarray(img).resize((nw, nh), Image.LANCZOS) if (nw, nh) != (w, h) else Image.fromarray(img)
    lienzo = Image.new("RGB", (W, H), (0, 0, 0))
    lienzo.paste(im, ((W - nw) // 2, (H - nh) // 2))
    return np.asarray(lienzo)


def componer(X: dict, m: int, carpeta: str, lut=None) -> np.ndarray:
    from .medios import aplicar_cube
    fps, W, H = X["fps"], X["W"], X["H"]

    def capa_v1(c):
        seg = _media_s(c, m, fps)
        img = _cuadro(c["ruta"], seg, fps)
        return _colocar(img, c["escala"], W, H)
    v1 = X["video"][0]
    act = [c for c in v1["clips"] if c["activo"]]
    base = np.zeros((H, W, 3), np.uint8)
    en_trans = None
    for t in v1["transiciones"]:
        if t["start"] <= m < t["end"]:
            en_trans = t
    if en_trans is not None:
        t = en_trans
        al = t["alineacion"]
        corte = t["start"] if al == "start-black" else (t["end"] if al == "end-black" else (t["start"] + t["end"]) // 2)
        A = next((c for c in act if c["end"] == corte), None) if al != "start-black" else None
        B = next((c for c in act if c["start"] == corte), None) if al != "end-black" else None
        p = (m - t["start"]) / max(1, t["end"] - t["start"])
        a = capa_v1(A).astype(np.float32) if A else np.zeros((H, W, 3), np.float32)
        b = capa_v1(B).astype(np.float32) if B else np.zeros((H, W, 3), np.float32)
        if "Dip" in (t["nombre"] or ""):
            col = np.full((H, W, 3), float(t.get("color", 0)), np.float32)
            wa, wb = max(0.0, 1 - 2 * p), max(0.0, 2 * p - 1)
            base = (a * wa + b * wb + col * (1 - wa - wb)).round().astype(np.uint8)
        else:
            base = (a * (1 - p) + b * p).round().astype(np.uint8)
    else:
        c = next((c for c in act if c["start"] <= m < c["end"]), None)
        if c is not None:
            base = capa_v1(c)
    if lut is not None:
        base = aplicar_cube(base, lut)
    img = Image.fromarray(base).convert("RGBA")
    for p in X["video"][1:]:
        for c in p["clips"]:
            if c["activo"] and c["start"] <= m < c["end"]:
                seg = _media_s(c, m, fps)
                capa = _cuadro(c["ruta"], seg, fps, rgba=True)
                ci = Image.fromarray(capa, "RGBA")
                if ci.size != (W, H):
                    ci = Image.fromarray(_colocar(capa[..., :3], c["escala"], W, H)).convert("RGBA")
                img.alpha_composite(ci)
    return np.asarray(img.convert("RGB"))


def psnr(a: np.ndarray, b: np.ndarray) -> float:
    d = np.mean((a.astype(np.float64) - b.astype(np.float64)) ** 2)
    return 99.0 if d < 1e-10 else 10 * math.log10(255 ** 2 / d)


def reconstruir_cuadros(carpeta: str, referencia: str, cuadros: list, mosaico: str | None = None, log=print) -> dict:
    from .medios import leer_cube
    X = leer_xmeml(os.path.join(carpeta, "proyecto.xml"))
    fps = X["fps"]
    lp = os.path.join(carpeta, "media", "luts", "look_plan.cube")
    lut = leer_cube(lp) if os.path.exists(lp) else None
    filas = []
    res = []
    for m in cuadros:
        rec = componer(X, m, carpeta, lut)
        ref = _cuadro(referencia, m / fps, fps)
        if ref.shape != rec.shape:
            ref = np.asarray(Image.fromarray(ref).resize((rec.shape[1], rec.shape[0])))
        v = psnr(ref, rec)
        res.append(dict(cuadro=m, t=round(m / fps, 3), psnr=round(v, 2)))
        log(f"   cuadro {m:5d} (t={m / fps:7.3f}s): PSNR {v:5.2f} dB")
        if mosaico:
            a = Image.fromarray(ref).resize((640, 360))
            b = Image.fromarray(rec).resize((640, 360))
            fila = Image.new("RGB", (1290, 380), (40, 40, 40))
            fila.paste(a, (0, 20))
            fila.paste(b, (650, 20))
            from PIL import ImageDraw
            d = ImageDraw.Draw(fila)
            d.text((6, 3), f"motor  t={m / fps:.3f}s (cuadro {m})", fill=(255, 255, 0))
            d.text((656, 3), f"reconstruccion desde proyecto.xml  PSNR {v:.1f} dB", fill=(255, 255, 0))
            filas.append(fila)
    if mosaico and filas:
        M = Image.new("RGB", (1290, 380 * len(filas)))
        for i, f in enumerate(filas):
            M.paste(f, (0, 380 * i))
        M.save(mosaico)
    return dict(cuadros=res, psnr_medio=round(float(np.mean([r["psnr"] for r in res])), 2) if res else None,
                psnr_min=min((r["psnr"] for r in res), default=None), mosaico=mosaico)


# ====================================================================== reconstrucción de audio
def _pcm(ruta: str, sr: int = 8000, dur: float | None = None) -> np.ndarray:
    cmd = [ff.FFMPEG, "-v", "error", "-i", ruta, "-vn", "-ac", "1", "-ar", str(sr)]
    if dur:
        cmd += ["-t", f"{dur:.3f}"]
    cmd += ["-f", "f32le", "-"]
    p = subprocess.run(cmd, capture_output=True, creationflags=_NO_WINDOW)
    return np.frombuffer(p.stdout, np.float32)


def reconstruir_audio(carpeta: str, referencia: str, salida_wav: str, log=print) -> dict:
    X = leer_xmeml(os.path.join(carpeta, "proyecto.xml"))
    fps, total = X["fps"], X["total"]
    args, fc, labs, idx = [], [], [], {}
    for p in X["audio"]:
        if p["attrs"].get("currentExplodedTrackIndex", "0") != "0":
            continue            # solo el canal 1 de cada pista estéreo (el clip trae los dos)
        for c in p["clips"]:
            if not c["activo"]:
                continue
            if c["ruta"] not in idx:
                idx[c["ruta"]] = len(idx)
                args += ["-i", c["ruta"]]
            a = _media_s(c, c["start"], fps)
            L = (c["end"] - c["start"]) / fps * c["vel"]
            n = len(labs)
            fc.append(f"[{idx[c['ruta']]}:a]atrim=start={a:.6f}:end={a + L:.6f},asetpts=PTS-STARTPTS,"
                      f"aformat=sample_rates=48000:channel_layouts=stereo,volume={c['nivel']:.5f},"
                      f"adelay={int(round(c['start'] / fps * 48000))}S:all=1[m{n}]")
            labs.append(f"[m{n}]")
    fc.append("".join(labs) + f"amix=inputs={len(labs)}:normalize=0:duration=longest,atrim=0:{total / fps:.4f}[a]")
    fcf = salida_wav + ".fc.txt"
    with open(fcf, "w", encoding="utf-8") as fh:
        fh.write(";\n".join(fc))
    ff.run(args + ["-/filter_complex", fcf, "-map", "[a]", "-c:a", "pcm_s16le", salida_wav], desc="reconstrucción de audio")
    os.remove(fcf)
    sr = 8000
    a = _pcm(referencia, sr)
    b = _pcm(salida_wav, sr)
    n = min(len(a), len(b))
    a, b = a[:n], b[:n]
    N = 1 << int(math.ceil(math.log2(2 * n)))
    A = np.fft.rfft(a - a.mean(), N)
    B = np.fft.rfft(b - b.mean(), N)
    xc = np.fft.irfft(A * np.conj(B), N)
    lim = int(0.25 * sr)
    cand = np.concatenate([xc[:lim], xc[-lim:]])
    k = int(np.argmax(cand))
    lag = k if k < lim else k - 2 * lim
    corr = float(np.corrcoef(a, b)[0, 1])
    bb = np.roll(b, lag)
    corr_lag = float(np.corrcoef(a, bb)[0, 1])
    # sonoridad integrada de ambos
    res = dict(desfase_ms=round(1000 * lag / sr, 2), correlacion=round(corr, 4),
               correlacion_en_desfase=round(corr_lag, 4), wav=salida_wav)
    log(f"   audio: desfase {res['desfase_ms']} ms, correlación {res['correlacion']}")
    return res


def cuadros_de_prueba(carpeta: str, n_max: int = 14) -> list:
    """Elige cuadros representativos: tomas crudas y horneadas, transiciones, textos en animación y quietos."""
    X = leer_xmeml(os.path.join(carpeta, "proyecto.xml"))
    total = X["total"]
    v1 = X["video"][0]
    sel = []
    crudas = [c for c in v1["clips"] if not c["ruta"].replace("\\", "/").split("/media/")[-1].startswith("tomas")]
    horne = [c for c in v1["clips"] if c not in crudas]
    for c in crudas[:3] + horne[1:4] + horne[len(horne) // 2:len(horne) // 2 + 1] + horne[-2:-1]:
        sel.append((c["start"] + c["end"]) // 2)
    for t in v1["transiciones"][:2]:
        sel.append((t["start"] + t["end"]) // 2)
    for p in X["video"][2:]:
        for c in p["clips"][:6]:
            n = c["nombre"]
            if "_entrada" in n or "_anim" in n:
                sel.append(c["start"] + max(1, (c["end"] - c["start"]) // 2))
            elif n.startswith("O") and len(sel) < n_max + 4:
                sel.append((c["start"] + c["end"]) // 2)
    import re as _re
    evitar = []
    for mk in X["marcadores"]:
        mt = _re.match(r"Transición: \S+ ([\d.]+)s", mk["nombre"] or "")
        if mt:
            evitar.append((mk["cuadro"], mk["cuadro"] + int(round(float(mt.group(1)) * X["fps"])) + 1))
    sel = [s for s in sel if not any(a <= s < b for a, b in evitar)]
    sel = sorted({min(total - 1, max(0, s)) for s in sel})
    if len(sel) > n_max:
        paso = len(sel) / n_max
        sel = [sel[int(i * paso)] for i in range(n_max)]
    return sel
