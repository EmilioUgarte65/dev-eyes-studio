# -*- coding: utf-8 -*-
"""Medios para el editor: duración de fuentes, cuadros (JPEG a baja resolución, con caché), cuadro compuesto
del playhead (toma + zoom/paneo aproximados) y forma de onda de la música.

Caché en <Dev-eyes Studio>/.cache/editor (se puede borrar sin riesgo).
"""
from __future__ import annotations

import functools
import hashlib
import json
import os
import subprocess
import threading

from PIL import Image, ImageFilter

from . import modelo as M

RAIZ_APP = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CACHE = os.environ.get("DEVEYES_EDITOR_CACHE") or os.path.join(RAIZ_APP, ".cache", "editor")
_sem = threading.Semaphore(3)          # ffmpeg simultáneos para miniaturas y formas de onda (ráfagas)
_sem_visor = threading.Semaphore(2)    # el visor no espera detrás de las miniaturas
_NO_VENTANA = 0x08000000 if os.name == "nt" else 0
EXT_VIDEO = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v"}
EXT_AUDIO = {".wav", ".mp3", ".m4a", ".flac", ".ogg", ".aac"}
EXT_IMAGEN = {".png", ".webp", ".jpg", ".jpeg"}


def tipo_archivo(ruta: str) -> str:
    e = os.path.splitext(ruta)[1].lower()
    return "video" if e in EXT_VIDEO else "musica" if e in EXT_AUDIO else "imagen" if e in EXT_IMAGEN else "otro"


def _id(ruta: str) -> str:
    try:
        st = os.stat(ruta)
        base = f"{os.path.normcase(os.path.abspath(ruta))}|{st.st_size}|{st.st_mtime_ns}"
    except OSError:
        base = ruta
    return hashlib.sha1(base.encode("utf-8")).hexdigest()[:16]


def _ruta_cache(sub: str, nombre: str) -> str:
    d = os.path.join(CACHE, sub)
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, nombre)


def _norm_recorte(rec):
    """Forma normalizada del recorte (int | tuple de 4 | "w:h:x:y"), con engine/recorte.py si existe."""
    try:
        from videostudio.engine.recorte import normalizar
        return normalizar(rec)
    except ImportError:
        return int(max(rec) if isinstance(rec, list) else rec or 0)
    except ValueError:
        return 0


def _filtro_recorte(rec) -> str:
    if not rec:
        return ""
    try:
        from videostudio.engine.recorte import filtro
        return filtro(rec)
    except ImportError:
        return f"crop=iw-{2 * rec}:ih-{2 * rec}"


def resolver_fuente(plan: dict, alias: str, base_dir: str):
    """(ruta_abs, recorte normalizado) de un alias de `fuentes` o una ruta."""
    fu = plan.get("fuentes") or {}
    if alias in fu:
        v = fu[alias]
        ruta, rec = (v, 0) if isinstance(v, str) else (v.get("ruta"), v.get("recorte", 0))
    else:
        ruta, rec = alias, 0
    if not ruta:
        return None, 0
    ruta = os.path.expandvars(os.path.expanduser(ruta))
    if not os.path.isabs(ruta):
        ruta = os.path.join(base_dir, ruta)
    ruta = os.path.normpath(ruta)
    return (ruta if os.path.exists(ruta) else None), _norm_recorte(rec)


@functools.lru_cache(maxsize=256)
def _duracion(ruta: str, _id_: str) -> float | None:
    try:
        p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", ruta],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           creationflags=_NO_VENTANA, timeout=30)
        return round(float(json.loads(p.stdout)["format"]["duration"]), 3)
    except Exception:
        return None


def duracion(ruta: str) -> float | None:
    return _duracion(ruta, _id(ruta)) if ruta and os.path.isfile(ruta) else None


def duraciones_fuentes(plan: dict, base_dir: str) -> dict:
    out = {}
    for a in (plan.get("fuentes") or {}):
        r, _ = resolver_fuente(plan, a, base_dir)
        if r and tipo_archivo(r) in ("video", "musica"):
            out[a] = duracion(r)
    return out


def cuadro(ruta: str, t: float, ancho: int = 640, recorte=0, visor: bool = False) -> str:
    """JPEG del cuadro de `ruta` en el segundo `t` (redondeado a 1/25 s), `ancho` px. Con caché."""
    t = max(0.0, round(t * 25) / 25)
    ancho = int(max(32, min(1920, ancho)))
    rid = hashlib.sha1(repr(recorte).encode()).hexdigest()[:6] if recorte else "0"
    out = _ruta_cache("cuadros", f"{_id(ruta)}_{t:.2f}_{ancho}_{rid}.jpg")
    if os.path.isfile(out):
        return out
    fr = _filtro_recorte(recorte)
    vf = (fr + "," if fr else "") + f"scale={ancho}:-2"
    tmp = out + f".{threading.get_ident()}.tmp.jpg"
    with (_sem_visor if visor else _sem):
        for ss in (t, max(0.0, t - 0.5), 0.0):   # cerca del final a veces no hay cuadro: retrocede
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{ss:.3f}", "-i", ruta, "-frames:v", "1",
                            "-vf", vf, "-q:v", "5", tmp], capture_output=True, creationflags=_NO_VENTANA, timeout=60)
            if os.path.isfile(tmp) and os.path.getsize(tmp) > 0:
                break
    if not os.path.isfile(tmp):
        raise FileNotFoundError(f"ffmpeg no pudo extraer el cuadro {t:.2f} s de {ruta}")
    os.replace(tmp, out)
    return out


def _ease_out(p: float) -> float:
    p = min(max(p, 0.0), 1.0)
    return 1 - (1 - p) ** 2


def cuadro_timeline(plan: dict, t: float, base_dir: str, ancho: int = 640) -> tuple[bytes, dict]:
    """JPEG del área de imagen (VW x VH) en el segundo de salida `t`: toma + zoom/paneo/desenfoque aproximados.
    Sin letterbox, textos, look ni efectos (el visor dibuja letterbox y textos; el look va con CSS)."""
    import io
    dims = M.dimensiones(plan)
    VW, VH = dims["VW"], dims["VH"]
    w = int(ancho)
    h = max(2, int(round(w * VH / VW)))
    x = M.toma_en(plan, t)
    info = {"t": t}
    if not x or x["toma"].get("negro") or "fuente" not in x["toma"]:
        im = Image.new("RGB", (w, h), (0, 0, 0))
        info["negro"] = True
    else:
        tt = x["toma"]
        dt = t - x["t0"]
        d = max(1e-6, x["t1"] - x["t0"])
        ts = M.tiempo_fuente(tt, dt)
        ruta, rec = resolver_fuente(plan, tt["fuente"], base_dir)
        info.update(g=x["g"], k=x["k"], fuente=tt["fuente"], t_fuente=round(ts, 3))
        if not ruta:
            im = Image.new("RGB", (w, h), (60, 0, 0))
            info["error"] = f"no existe la fuente {tt['fuente']}"
        else:
            src = Image.open(cuadro(ruta, ts, min(1920, int(w * 1.6)), rec, visor=True)).convert("RGB")
            src = src.resize((int(w * 1.6), int(h * 1.6)))           # el motor estira al recuadro (sin proporción)
            z0, z1, px, py = _camara(tt)
            p = _ease_out(dt / d)
            z = z0 + (z1 - z0) * p
            pxv = px[0] + (px[1] - px[0]) * p
            pyv = py[0] + (py[1] - py[0]) * p
            W2, H2 = src.size
            cw, ch = W2 / z, H2 / z
            cx = (W2 - cw) / 2 * (1 + pxv)
            cy = (H2 - ch) / 2 * (1 + pyv)
            im = src.crop((int(cx), int(cy), int(cx + cw), int(cy + ch))).resize((w, h), Image.BILINEAR)
            blur = tt.get("desenfoque")
            if blur:
                r = 18 if blur is True else float(blur)
                im = im.filter(ImageFilter.BoxBlur(max(1, r * w / 1920)))
                im = Image.eval(im, lambda v: int(v * 0.6))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=82)
    return buf.getvalue(), info


def _camara(tt: dict):
    k = float(tt.get("intensidad", 1.0))
    z, px, py = (1.0, 1.0), (0.0, 0.0), (0.0, 0.0)
    mov = tt.get("movimiento", "fijo")
    if mov == "push":
        z = (1.02, 1.02 + 0.13 * k)
    elif mov == "pull":
        z = (1.02 + 0.13 * k, 1.02)
    elif mov in ("pan_izq", "pan_der", "pan_arriba", "pan_abajo"):
        zz = 1.0 + 0.12 * k
        z = (zz, zz)
        a = 0.7
        px = {"pan_der": (-a, a), "pan_izq": (a, -a)}.get(mov, px)
        py = {"pan_abajo": (-a, a), "pan_arriba": (a, -a)}.get(mov, py)
    if isinstance(tt.get("zoom"), list):
        z = tuple(tt["zoom"])
    if isinstance(tt.get("pan_x"), list):
        px = tuple(tt["pan_x"])
    if isinstance(tt.get("pan_y"), list):
        py = tuple(tt["pan_y"])
    return float(z[0]), float(z[1]), px, py


def forma_onda(ruta: str, por_s: int = 40) -> dict:
    """Picos normalizados (0..1) de la pista, `por_s` valores por segundo. Con caché."""
    out = _ruta_cache("ondas", f"{_id(ruta)}_{por_s}.json")
    if os.path.isfile(out):
        with open(out, encoding="utf-8") as fh:
            return json.load(fh)
    import numpy as np
    sr = por_s * 100
    with _sem:
        p = subprocess.run(["ffmpeg", "-v", "error", "-i", ruta, "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"],
                           capture_output=True, creationflags=_NO_VENTANA, timeout=300)
    a = np.frombuffer(p.stdout, dtype=np.int16).astype(np.float32) / 32768.0
    n = len(a) // 100
    picos = np.abs(a[: n * 100]).reshape(n, 100).max(axis=1) if n else np.zeros(0)
    mx = float(picos.max()) if len(picos) else 1.0
    picos = (picos / (mx or 1.0)).round(3).tolist()
    d = {"por_s": por_s, "dur": round(len(a) / sr, 3), "picos": picos}
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(d, fh)
    return d
