"""Utilidades de ffmpeg/ffprobe: metadatos, decodificación de video y audio a numpy por tubería."""
from __future__ import annotations

import json
import shutil
import subprocess
from fractions import Fraction
from typing import Iterator

import numpy as np

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class ErrorFFmpeg(RuntimeError):
    pass


def _exe(nombre: str) -> str:
    ruta = shutil.which(nombre)
    if not ruta:
        raise ErrorFFmpeg(f"No encontré '{nombre}' en el PATH. Instala ffmpeg (winget install Gyan.FFmpeg).")
    return ruta


def ffprobe(ruta: str) -> dict:
    """Metadatos básicos del archivo (duración, streams de video y audio)."""
    cmd = [_exe("ffprobe"), "-v", "error", "-show_entries",
           "format=duration,size,bit_rate:stream=index,codec_type,codec_name,width,height,"
           "avg_frame_rate,r_frame_rate,nb_frames,sample_rate,channels:stream_tags=rotate",
           "-of", "json", ruta]
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", creationflags=_NO_WINDOW)
    if p.returncode != 0:
        raise ErrorFFmpeg(f"ffprobe falló con '{ruta}': {p.stderr.strip()[:300]}")
    d = json.loads(p.stdout or "{}")
    fmt = d.get("format", {})
    out: dict = {"dur": round(float(fmt.get("duration") or 0.0), 3),
                 "bytes": int(fmt.get("size") or 0), "video": None, "audio": None}
    for s in d.get("streams", []):
        if s.get("codec_type") == "video" and out["video"] is None and s.get("width"):
            fps_txt = s.get("avg_frame_rate") or s.get("r_frame_rate") or "0/1"
            try:
                fps = float(Fraction(fps_txt)) if fps_txt != "0/0" else 0.0
            except (ValueError, ZeroDivisionError):
                fps = 0.0
            out["video"] = {"codec": s.get("codec_name"), "w": s.get("width"), "h": s.get("height"),
                            "fps": round(fps, 3)}
        elif s.get("codec_type") == "audio" and out["audio"] is None:
            out["audio"] = {"codec": s.get("codec_name"), "sr": int(s.get("sample_rate") or 0),
                            "canales": s.get("channels")}
    return out


_HW_FALLO: set = set()   # métodos de -hwaccel que ya fallaron en esta sesión (no se reintentan)


def hwaccel() -> str | None:
    """Decodificación acelerada por hardware para el análisis: $DEVEYES_HWACCEL = no (defecto) | auto | cuda | d3d11va |
    qsv. Si falla, se cae solo a software (y no se reintenta en la sesión).
    Medido el 5-oct-2026 (RTX 3050, h264 1502x604, 310 s a 1 cuadro/s, máquina cargada; pares alternados):
    software 23.4 / 7.7 s, cuda 46.9 / 16.8 s, auto 90.7 s, d3d11va 74.6 s. Con muestreo a 1 cuadro/s el
    decodificador por hardware tiene que bajar TODOS los cuadros a memoria y sale más lento; conviene probarlo solo
    con material 4K o HEVC pesado."""
    import os
    v = (os.environ.get("DEVEYES_HWACCEL") or "no").strip().lower()
    if v in ("", "no", "0", "none", "cpu", "off") or v in _HW_FALLO:
        return None
    return v


def frames_bajos(ruta: str, ancho: int, fps: float, alto: int,
                 crop: dict | None = None, hw: str | None = "env") -> Iterator[np.ndarray]:
    """Decodifica el video a baja resolución (BGR uint8, alto x ancho x 3) a `fps` cuadros/s.

    Una sola pasada de ffmpeg; se consume como generador para no cargar todo en memoria.
    Si `crop` viene ({"w","h","x","y"}), recorta los bordes negros antes de escalar.
    `hw`: "env" = hwaccel() (ver arriba); None = software. Con -hwaccel los cuadros bajan solos a la memoria
    del sistema (sin -hwaccel_output_format) y los filtros siguen iguales; si ffmpeg falla ANTES del primer
    cuadro, se reintenta en software.
    """
    metodo = hwaccel() if hw == "env" else hw
    vf = f"fps={fps},scale={ancho}:{alto}:flags=area"
    if crop:
        vf = f"crop={crop['w']}:{crop['h']}:{crop['x']}:{crop['y']}," + vf
    cmd = [_exe("ffmpeg"), "-v", "error", "-nostdin"] + (["-hwaccel", metodo] if metodo else []) + [
           "-i", ruta, "-an", "-sn", "-vf", vf, "-pix_fmt", "bgr24", "-f", "rawvideo", "-"]
    tam = ancho * alto * 3
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         bufsize=tam * 8, creationflags=_NO_WINDOW)
    n = 0
    reintentar = False
    try:
        assert p.stdout is not None
        while True:
            buf = p.stdout.read(tam)
            if len(buf) < tam:
                break
            n += 1
            yield np.frombuffer(buf, np.uint8).reshape(alto, ancho, 3)
    finally:
        if p.stdout:
            p.stdout.close()
        p.wait()
        err = p.stderr.read().decode("utf-8", "replace") if p.stderr else ""
        if p.stderr:
            p.stderr.close()
        if p.returncode not in (0, None) and err:
            if metodo and n == 0:
                _HW_FALLO.add(metodo)
                reintentar = True
            else:
                raise ErrorFFmpeg(f"ffmpeg falló decodificando '{ruta}': {err.strip()[:300]}")
    if reintentar:
        yield from frames_bajos(ruta, ancho, fps, alto, crop, hw=None)


def audio_mono(ruta: str, sr: int = 22050) -> np.ndarray:
    """Decodifica cualquier audio (o la pista de un video) a mono float32 a `sr` Hz."""
    cmd = [_exe("ffmpeg"), "-v", "error", "-nostdin", "-i", ruta, "-vn", "-sn", "-ac", "1",
           "-ar", str(sr), "-f", "f32le", "-"]
    p = subprocess.run(cmd, capture_output=True, creationflags=_NO_WINDOW)
    if p.returncode != 0:
        raise ErrorFFmpeg(f"ffmpeg no pudo leer el audio de '{ruta}': "
                          f"{p.stderr.decode('utf-8', 'replace').strip()[:300]}")
    return np.frombuffer(p.stdout, np.float32).copy()


def cropdetect(ruta: str, dur: float, muestras: int = 8) -> dict | None:
    """Detecta bordes negros muestreando `muestras` puntos con búsqueda rápida (-ss antes de -i).

    Devuelve {"w","h","x","y"} de la unión de las cajas detectadas, o None si no hay bordes.
    """
    import re
    patron = re.compile(r"crop=(\d+):(\d+):(\d+):(\d+)")
    cajas = []
    for i in range(muestras):
        t = dur * (i + 0.5) / muestras
        cmd = [_exe("ffmpeg"), "-v", "info", "-nostdin", "-skip_frame", "nokey", "-ss", f"{t:.2f}",
               "-i", ruta, "-frames:v", "2", "-an", "-vf", "cropdetect=limit=24:round=2:reset=0:skip=0", "-f", "null", "-"]
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", creationflags=_NO_WINDOW)
        m = patron.findall(p.stderr)
        if m:
            w, h, x, y = map(int, m[-1])
            if w > 0 and h > 0:
                cajas.append((x, y, x + w, y + h))
    if not cajas:
        return None
    x0 = min(c[0] for c in cajas); y0 = min(c[1] for c in cajas)
    x1 = max(c[2] for c in cajas); y1 = max(c[3] for c in cajas)
    return {"w": x1 - x0, "h": y1 - y0, "x": x0, "y": y0}
