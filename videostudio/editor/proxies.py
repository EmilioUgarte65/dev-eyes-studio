# -*- coding: utf-8 -*-
"""Proxies de baja resolución para la reproducción en vivo del editor.

Por cada video fuente (con su recorte) se genera una vez un MP4 de 480 px de alto, con un cuadro clave cada
8 cuadros (saltos y scrubbing rápidos en el <video> del navegador) y audio AAC mono (voz sincronizada). Se
usa NVENC si existe; si no, libx264 ultrafast. Caché en <.cache/editor>/proxies (se puede borrar sin riesgo).

También sintetiza los SFX del motor (mismas expresiones aevalsrc de engine/audio.py) como WAV cortos para
que el navegador los mezcle con WebAudio.
"""
from __future__ import annotations

import os
import subprocess
import threading
import time
import zlib

from .medios import _NO_VENTANA, _filtro_recorte, _id, _norm_recorte, _ruta_cache, resolver_fuente, tipo_archivo

ALTO = 480
_estado: dict[str, dict] = {}          # clave -> {estado, pct, error, ruta}
_lock = threading.Lock()
_sem = threading.Semaphore(2)          # NVENC de consumo: pocas sesiones simultáneas
_nvenc: list = []


def _hay_nvenc() -> bool:
    if not _nvenc:
        try:
            p = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=black:s=256x144:d=0.2",
                                "-c:v", "h264_nvenc", "-f", "null", "-"], capture_output=True,
                               creationflags=_NO_VENTANA, timeout=30)
            _nvenc.append(p.returncode == 0)
        except Exception:
            _nvenc.append(False)
    return _nvenc[0]


def clave(ruta: str, rec) -> str:
    rec = _norm_recorte(rec)
    r = "" if not rec else str(rec).replace(" ", "").replace(",", "_").replace(":", "x").strip("()[]")
    return f"{_id(ruta)}_{ALTO}{('_r' + r) if r else ''}"


def ruta_proxy(ruta: str, rec) -> str:
    return _ruta_cache("proxies", clave(ruta, rec) + ".mp4")


def _duracion(ruta: str) -> float:
    from .medios import duracion
    return duracion(ruta) or 0.0


def _generar(ruta: str, rec, k: str):
    out = ruta_proxy(ruta, rec)
    tmp = out[:-4] + ".tmp.mp4"
    dur = _duracion(ruta)
    vf = []
    fr = _filtro_recorte(_norm_recorte(rec))
    if fr:
        vf.append(fr)
    vf += [f"scale=-2:{ALTO}:flags=bilinear", "format=yuv420p"]
    venc = (["-c:v", "h264_nvenc", "-preset", "p1", "-rc", "vbr", "-cq", "30", "-b:v", "0", "-bf", "0"]
            if _hay_nvenc() and os.environ.get("DEVEYES_ENCODER", "auto").strip().lower() != "cpu" else ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "28", "-tune", "fastdecode"])
    cmd = ["ffmpeg", "-y", "-v", "error", "-progress", "pipe:1", "-nostats", "-i", ruta, "-vf", ",".join(vf),
           *venc, "-g", "8", "-keyint_min", "8", "-c:a", "aac", "-ac", "1", "-b:a", "64k",
           "-movflags", "+faststart", tmp]
    with _sem:
        with _lock:
            _estado[k].update(estado="generando", pct=0.0)
        t0 = time.perf_counter()
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                             creationflags=_NO_VENTANA)
        for linea in p.stdout:
            if linea.startswith("out_time_us=") and dur:
                try:
                    pct = min(0.99, int(linea.split("=")[1]) / 1e6 / dur)
                    with _lock:
                        _estado[k]["pct"] = round(pct, 3)
                except ValueError:
                    pass
        err = p.stderr.read()
        p.wait()
        p.stdout.close()
        p.stderr.close()
    if p.returncode != 0 or not os.path.isfile(tmp):
        with _lock:
            _estado[k].update(estado="error", error=(err or "ffmpeg falló")[-400:])
        return
    os.replace(tmp, out)
    with _lock:
        _estado[k].update(estado="listo", pct=1.0, ruta=out, t_s=round(time.perf_counter() - t0, 1))


def estado(ruta: str, rec) -> dict:
    k = clave(ruta, rec)
    out = ruta_proxy(ruta, rec)
    with _lock:
        e = _estado.get(k)
        if e and e["estado"] in ("generando", "pendiente", "error"):
            return dict(e)
    if os.path.isfile(out):
        return {"estado": "listo", "pct": 1.0, "ruta": out}
    return {"estado": "falta", "pct": 0.0}


def asegurar(ruta: str, rec) -> dict:
    """Lanza la generación (en segundo plano) si falta. Devuelve el estado."""
    e = estado(ruta, rec)
    if e["estado"] in ("listo", "generando", "pendiente"):
        return e
    k = clave(ruta, rec)
    with _lock:
        _estado[k] = {"estado": "pendiente", "pct": 0.0}
    threading.Thread(target=_generar, args=(ruta, rec, k), name=f"proxy-{k}", daemon=True).start()
    return dict(_estado[k])


def proxies_plan(plan: dict, base_dir: str, generar: bool = False) -> dict:
    """Estado de los proxies de todas las fuentes de video del plan: {alias: {estado, pct}}."""
    out = {}
    for alias in (plan.get("fuentes") or {}):
        ruta, rec = resolver_fuente(plan, alias, base_dir)
        if not ruta or tipo_archivo(ruta) != "video":
            continue
        e = asegurar(ruta, rec) if generar else estado(ruta, rec)
        out[alias] = {k: v for k, v in e.items() if k != "ruta"}
    return out


def archivo_proxy(plan: dict, alias: str, base_dir: str) -> str | None:
    ruta, rec = resolver_fuente(plan, alias, base_dir)
    if not ruta:
        return None
    p = ruta_proxy(ruta, rec)
    return p if os.path.isfile(p) else None


# ====================================================================== SFX
def sfx_wav(tipo: str) -> str:
    """WAV del SFX sintetizado con la misma expresión que el motor (engine/audio.py)."""
    from videostudio.engine.audio import SFX_EXPR
    tipo = "hit" if tipo == "golpe" else tipo
    if tipo not in SFX_EXPR:
        raise KeyError(tipo)
    expr, d, filt = SFX_EXPR[tipo]
    out = _ruta_cache("sfx", f"{tipo}_{zlib.crc32(expr.encode()):08x}.wav")
    if not os.path.isfile(out):
        tmp = out[:-4] + ".tmp.wav"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"aevalsrc='{expr}':s=48000:d={d}",
                        "-af", f"{filt},aformat=sample_rates=48000:channel_layouts=stereo", tmp],
                       capture_output=True, creationflags=_NO_VENTANA, timeout=60, check=True)
        os.replace(tmp, out)
    return out
