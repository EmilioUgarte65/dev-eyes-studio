# -*- coding: utf-8 -*-
"""Utilidades del paquete de voces: rutas, caché por hash, WAV, remuestreo y ffmpeg."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile

import numpy as np

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
VERSION = "voces1"
SR = 48000            # frecuencia de salida (la del motor de audio del plan)
RAIZ_PROYECTO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class VocesError(RuntimeError):
    pass


def dir_cache(sub: str = "") -> str:
    """Caché de audios generados (DEVEYES_CACHE_VOCES para pruebas)."""
    base = os.environ.get("DEVEYES_CACHE_VOCES") or os.path.join(RAIZ_PROYECTO, ".cache", "voces")
    d = os.path.join(base, sub) if sub else base
    os.makedirs(d, exist_ok=True)
    return d


def dir_modelos(sub: str = "") -> str:
    """Modelos descargados (DEVEYES_MODELOS_VOCES). Se comparten entre perfiles y copias de prueba."""
    base = os.environ.get("DEVEYES_MODELOS_VOCES") or os.path.join(RAIZ_PROYECTO, ".cache", "voces", "modelos")
    d = os.path.join(base, sub) if sub else base
    os.makedirs(d, exist_ok=True)
    return d


def dir_perfil_voces() -> str:
    from videostudio.perfiles import carpeta_perfil
    d = os.path.join(carpeta_perfil(), "voces")
    os.makedirs(d, exist_ok=True)
    return d


def clave(*partes) -> str:
    s = json.dumps([VERSION, *partes], sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:20]


def sha256_archivo(ruta: str) -> str:
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def leer_json(ruta: str, defecto=None):
    try:
        with open(ruta, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return defecto


def escribir_json(ruta: str, datos) -> None:
    os.makedirs(os.path.dirname(ruta) or ".", exist_ok=True)
    tmp = ruta + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=1)
    os.replace(tmp, ruta)


def remuestrear(x: np.ndarray, sr_in: int, sr_out: int = SR) -> np.ndarray:
    x = np.asarray(x, dtype=np.float32).reshape(-1)
    if sr_in == sr_out or not len(x):
        return x
    try:
        import soxr
        return soxr.resample(x, sr_in, sr_out).astype(np.float32)
    except ImportError:
        from scipy.signal import resample_poly
        from math import gcd
        g = gcd(sr_in, sr_out)
        return resample_poly(x, sr_out // g, sr_in // g).astype(np.float32)


def leer_wav(ruta: str) -> tuple[np.ndarray, int]:
    import soundfile as sf
    x, sr = sf.read(ruta, dtype="float32", always_2d=True)
    return x.mean(axis=1), sr


def escribir_wav(ruta: str, x: np.ndarray, sr: int = SR) -> str:
    import soundfile as sf
    os.makedirs(os.path.dirname(ruta) or ".", exist_ok=True)
    tmp = ruta + ".tmp.wav"
    sf.write(tmp, np.clip(np.asarray(x, dtype=np.float32), -1, 1), sr, subtype="PCM_16")
    os.replace(tmp, ruta)
    return ruta


def normalizar_pico(x: np.ndarray, pico_db: float = -1.0) -> np.ndarray:
    m = float(np.max(np.abs(x))) if len(x) else 0.0
    return x if m < 1e-6 else (x * (10 ** (pico_db / 20) / m)).astype(np.float32)


def ffmpeg_filtro(x: np.ndarray, sr: int, filtro: str) -> np.ndarray:
    """Aplica una cadena de filtros de ffmpeg a un arreglo mono y devuelve mono a la misma frecuencia."""
    with tempfile.TemporaryDirectory(prefix="deveyes_voces_") as d:
        a, b = os.path.join(d, "a.wav"), os.path.join(d, "b.wav")
        import soundfile as sf
        sf.write(a, np.asarray(x, dtype=np.float32), sr, subtype="FLOAT")
        cmd = [FFMPEG, "-hide_banner", "-nostdin", "-v", "error", "-y", "-i", a, "-af",
               f"{filtro},aresample={sr},aformat=channel_layouts=mono", "-c:a", "pcm_f32le", b]
        r = subprocess.run(cmd, capture_output=True, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode != 0:
            raise VocesError(f"ffmpeg ({filtro}): {r.stderr.strip()[-400:]}")
        y, _ = sf.read(b, dtype="float32", always_2d=True)
        return y.mean(axis=1)


def etiquetar_wav(ruta: str, metadatos: dict) -> None:
    """Escribe metadatos de procedencia en el WAV (chunk LIST/INFO) sin recodificar el audio."""
    with tempfile.TemporaryDirectory(prefix="deveyes_meta_") as d:
        tmp = os.path.join(d, "m.wav")
        cmd = [FFMPEG, "-hide_banner", "-nostdin", "-v", "error", "-y", "-i", ruta, "-c", "copy", "-map_metadata", "-1"]
        for k, v in metadatos.items():
            cmd += ["-metadata", f"{k}={v}"]
        cmd += [tmp]
        r = subprocess.run(cmd, capture_output=True, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode == 0:
            shutil.move(tmp, ruta)


def leer_metadatos(ruta: str) -> dict:
    cmd = [shutil.which("ffprobe") or "ffprobe", "-v", "error", "-show_entries", "format_tags", "-of", "json", ruta]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        return {k.lower(): v for k, v in json.loads(r.stdout).get("format", {}).get("tags", {}).items()}
    except ValueError:
        return {}
