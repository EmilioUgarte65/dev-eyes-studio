# -*- coding: utf-8 -*-
"""Lectura de cuadros de la fuente para los recortes: sondeo con ffprobe y lectura SECUENCIAL con ffmpeg.

Trampa conocida (recortes de la entrevista v2): buscar con `-ss k/fps + 0.001` devuelve el cuadro k+1, porque ffmpeg
descarta los cuadros con pts < ss. Aquí se busca MEDIO cuadro antes del pts del primer cuadro pedido: el primer cuadro
con pts >= ss es exactamente ese, sin depender del redondeo; luego se lee en secuencia con `-fps_mode passthrough`
(sin duplicar ni tirar cuadros). El número de cuadro `j` es el de la fuente decodificada (base 0, pts = j / fps).

    from videostudio.recortes import lector
    info = lector.sondear("media/a.mp4")          # {"ancho","alto","fps","n_cuadros","dur","rot"} ya rotado
    for j, rgb in lector.leer("media/a.mp4", 12, 40, info["fps"], (360, 640)):
        ...
"""
from __future__ import annotations

import json
import math
import subprocess

import numpy as np

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _ff():
    from videostudio.engine import ffmpeg as ff
    return ff.FFMPEG, ff.FFPROBE


def _correr(cmd, timeout=60):
    try:
        from videostudio.engine import procesos
        return procesos.correr(cmd, timeout=timeout)
    except ImportError:  # pragma: no cover - fuera del paquete
        return subprocess.run(cmd, capture_output=True, timeout=timeout, creationflags=_NO_WINDOW)


def _popen(cmd, **kw):
    kw.setdefault("creationflags", _NO_WINDOW)
    try:
        from videostudio.engine import procesos
        return procesos.popen(cmd, **kw)
    except ImportError:  # pragma: no cover
        return subprocess.Popen(cmd, **kw)


def _fraccion(s) -> float:
    try:
        if isinstance(s, str) and "/" in s:
            a, b = s.split("/", 1)
            return float(a) / float(b) if float(b) else 0.0
        return float(s or 0)
    except (TypeError, ValueError):
        return 0.0


def sondear(ruta: str) -> dict:
    """Medidas del video TAL COMO LO ENTREGA ffmpeg (con la rotación de metadatos ya aplicada)."""
    _, ffprobe = _ff()
    r = _correr([ffprobe, "-v", "error", "-select_streams", "v:0", "-show_streams", "-show_format", "-of", "json",
                 ruta])
    if r.returncode != 0:
        raise RuntimeError(f"recortes: ffprobe no pudo leer {ruta}: {r.stderr.decode('utf-8', 'replace')[-300:]}")
    d = json.loads(r.stdout.decode("utf-8", "replace") or "{}")
    st = (d.get("streams") or [{}])[0]
    w, h = int(st.get("width") or 0), int(st.get("height") or 0)
    rot = 0
    for sd in st.get("side_data_list") or []:
        if "rotation" in sd:
            rot = int(round(float(sd["rotation"])))
    if not rot and (st.get("tags") or {}).get("rotate"):
        rot = int(round(float(st["tags"]["rotate"])))
    if abs(rot) % 180 == 90:
        w, h = h, w
    fps = _fraccion(st.get("r_frame_rate")) or _fraccion(st.get("avg_frame_rate")) or 30.0
    avg = _fraccion(st.get("avg_frame_rate")) or fps
    if fps > 120 or abs(fps - avg) / max(avg, 1e-6) > 0.02:   # r_frame_rate engañoso (VFR): manda el promedio
        fps = avg
    dur = _fraccion(st.get("duration")) or _fraccion((d.get("format") or {}).get("duration"))
    n = int(st.get("nb_frames") or 0) or int(math.floor(dur * fps + 0.5))
    return {"ancho": w, "alto": h, "fps": float(fps), "n_cuadros": n, "dur": float(dur), "rot": rot}


def leer(ruta: str, j0: int, j1: int, fps: float, tam: tuple[int, int] | None = None, *, hilos: int = 2):
    """Genera `(j, rgb uint8 H×W×3)` para j0..j1 inclusive, en orden. `tam` = (ancho, alto) de salida (escala con
    `area`); None = tamaño original. Si el video se acaba antes, se detiene sin error."""
    ffmpeg, _ = _ff()
    if tam is None:
        info = sondear(ruta)
        tam = (info["ancho"], info["alto"])
    w, h = int(tam[0]), int(tam[1])
    j0 = max(0, int(j0))
    ss = ["-ss", f"{(j0 - 0.5) / fps:.6f}"] if j0 > 0 else []
    vf = f"scale={w}:{h}:flags=area,format=rgb24"
    cmd = [ffmpeg, "-nostdin", "-v", "error", "-threads", str(hilos)] + ss + ["-i", ruta, "-an", "-sn", "-vf", vf,
                                                                             "-fps_mode", "passthrough",
                                                                             "-frames:v", str(int(j1) - j0 + 1),
                                                                             "-f", "rawvideo", "-"]
    p = _popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=w * h * 3 * 2)
    n = w * h * 3
    j = j0
    try:
        while j <= j1:
            b = p.stdout.read(n)
            if len(b) < n:
                break
            yield j, np.frombuffer(b, np.uint8).reshape(h, w, 3)
            j += 1
    finally:
        try:
            p.kill()
        except OSError:
            pass
        try:
            p.wait(timeout=5)
        except Exception:  # noqa: BLE001 - el proceso ya murió o no responde; no hay nada más que hacer
            pass
        try:
            from videostudio.engine import procesos
            procesos.quitar(p)
        except ImportError:  # pragma: no cover
            pass


def leer_uno(ruta: str, j: int, fps: float, tam: tuple[int, int] | None = None) -> np.ndarray | None:
    """Un solo cuadro j (para el freeze)."""
    for _, rgb in leer(ruta, j, j, fps, tam):
        return rgb.copy()
    return None
