# -*- coding: utf-8 -*-
"""Estabilizar un clip (como el Warp Stabilizer de Premiere) con vid.stab de ffmpeg, en dos pasadas:

    1. vidstabdetect: analiza el movimiento de la cámara del tramo usado (inicio, inicio + consumo) → .trf
    2. vidstabtransform: suaviza la trayectoria (suavizado = cuadros) y recorta/escala el borde (zoom automático)

El resultado es un MP4 nuevo (sin recompresión visible: CRF 14) en la caché del editor, con el tramo desde 0 s.
Caché por contenido (archivo + tramo + parámetros): estabilizar dos veces lo mismo es instantáneo. El avance se lee
de `-progress` y se expone con `estado(clave)` para el centro de tareas de la app.
"""
from __future__ import annotations

import os
import subprocess
import threading
import time

from .medios import _NO_VENTANA, _filtro_recorte, _id, _norm_recorte, _ruta_cache

_estado: dict[str, dict] = {}
_lock = threading.Lock()


def disponible() -> bool:
    try:
        p = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True,
                           creationflags=_NO_VENTANA, timeout=20)
        return "vidstabdetect" in p.stdout and "vidstabtransform" in p.stdout
    except Exception:
        return False


def clave(ruta: str, rec, inicio: float, dur: float, suavizado: int, zoom: int) -> str:
    r = str(_norm_recorte(rec)).replace(" ", "").replace(",", "_").replace(":", "x").strip("()[]")
    return f"{_id(ruta)}_{inicio:.3f}_{dur:.3f}_s{suavizado}_z{zoom}_{r}".replace(".", "p")


def ruta_salida(k: str) -> str:
    return _ruta_cache("estabilizados", k + ".mp4")


def estado(k: str) -> dict:
    with _lock:
        e = dict(_estado.get(k) or {})
    if not e and os.path.exists(ruta_salida(k)):
        e = {"estado": "listo", "pct": 1.0, "ruta": ruta_salida(k)}
    return e or {"estado": "desconocido"}


def _correr(cmd: list, dur: float, k: str, base: float, peso: float):
    cmd = cmd[:1] + ["-hide_banner", "-nostdin", "-v", "error", "-y", "-progress", "pipe:1", "-nostats"] + cmd[1:]
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                          errors="replace", creationflags=_NO_VENTANA) as pr:
        err = []
        th = threading.Thread(target=lambda: err.extend(pr.stderr.read().splitlines()), daemon=True)
        th.start()
        for linea in pr.stdout:
            if linea.startswith("out_time_us="):
                try:
                    f = min(1.0, int(linea.split("=", 1)[1]) / 1e6 / max(0.1, dur))
                    with _lock:
                        _estado[k]["pct"] = round(base + peso * f, 3)
                except ValueError:
                    pass
        pr.wait()
        th.join(timeout=5)
    if pr.returncode != 0:
        raise RuntimeError("\n".join(err[-8:]) or f"ffmpeg terminó con código {pr.returncode}")


def estabilizar(ruta: str, rec, inicio: float, dur: float, suavizado: int = 15, zoom: int = 0) -> str:
    """Lanza (en segundo plano) la estabilización del tramo y devuelve su clave. Si ya existe, queda 'listo'."""
    k = clave(ruta, rec, inicio, dur, suavizado, zoom)
    out = ruta_salida(k)
    with _lock:
        if os.path.exists(out):
            _estado[k] = {"estado": "listo", "pct": 1.0, "ruta": out}
            return k
        if (_estado.get(k) or {}).get("estado") == "trabajando":
            return k
        _estado[k] = {"estado": "trabajando", "pct": 0.0, "inicio": time.time()}

    def trabajo():
        trf = out[:-4] + ".trf"
        tmp = out[:-4] + ".tmp.mp4"
        pre = _filtro_recorte(_norm_recorte(rec))
        pre = (pre + ",") if pre else ""
        try:
            # vidstab necesita la ruta del .trf sin ':' de unidad (se escapa como en los filtros de ffmpeg)
            trf_f = trf.replace("\\", "/").replace(":", "\\:")
            _correr(["ffmpeg", "-ss", f"{inicio:.4f}", "-t", f"{dur:.4f}", "-i", ruta, "-vf",
                     f"{pre}vidstabdetect=shakiness=6:accuracy=12:result='{trf_f}'", "-an", "-f", "null", "-"],
                    dur, k, 0.0, 0.45)
            _correr(["ffmpeg", "-ss", f"{inicio:.4f}", "-t", f"{dur:.4f}", "-i", ruta, "-vf",
                     f"{pre}vidstabtransform=input='{trf_f}':smoothing={int(suavizado)}:optzoom={1 if zoom == 0 else 0}"
                     f":zoom={int(zoom)}:interpol=bicubic,unsharp=5:5:0.6:3:3:0.3",
                     "-c:v", "libx264", "-preset", "fast", "-crf", "14", "-pix_fmt", "yuv420p",
                     "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", tmp],
                    dur, k, 0.45, 0.55)
            os.replace(tmp, out)
            with _lock:
                _estado[k] = {"estado": "listo", "pct": 1.0, "ruta": out}
        except Exception as e:   # noqa: BLE001 — el error se muestra en el centro de tareas
            with _lock:
                _estado[k] = {"estado": "error", "pct": 0.0, "error": str(e)[-600:]}
            for p in (tmp,):
                try:
                    os.remove(p)
                except OSError:
                    pass
    threading.Thread(target=trabajo, daemon=True).start()
    return k
