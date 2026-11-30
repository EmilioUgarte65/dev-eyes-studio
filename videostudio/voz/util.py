# -*- coding: utf-8 -*-
"""Utilidades de audio para la voz: ffprobe, decodificación a numpy, WAV, caché por hash."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess

import numpy as np

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"
VERSION_VOZ = "v1"

RAIZ_PROYECTO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CACHE_VOZ = os.environ.get("DEVEYES_CACHE_VOZ") or os.path.join(RAIZ_PROYECTO, ".cache", "voz")


class VozError(RuntimeError):
    pass


def id_archivo(path: str) -> list:
    try:
        st = os.stat(path)
        return [os.path.normcase(os.path.abspath(path)), st.st_size, st.st_mtime_ns]
    except OSError:
        return [path, None, None]


def clave(*partes) -> str:
    s = json.dumps([VERSION_VOZ, *partes], sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:20]


def dir_cache(sub: str = "", raiz: str | None = None) -> str:
    d = os.path.join(raiz or CACHE_VOZ, sub)
    os.makedirs(d, exist_ok=True)
    return d


def tmp_de(final: str) -> str:
    base, ext = os.path.splitext(final)
    return f"{base}.tmp{os.getpid()}{ext}"


_DLL_CUDA: list | None = None


_CUDNN_TORCH = False


def iniciar_cudnn_torch() -> None:
    """Inicializa el cuDNN de torch (una convolución mínima en CUDA) ANTES de importar ctranslate2.

    torch cu130 y ctranslate2 (faster-whisper) traen cada uno un cudnn64_9.dll de builds distintos. Si
    ctranslate2 se carga primero, Demucs (torch) falla después en el mismo proceso con
    CUDNN_STATUS_SUBLIBRARY_VERSION_MISMATCH. Con cuDNN de torch ya inicializado, ambos funcionan en
    cualquier orden (probado 29-sep-2026). Sin torch o sin CUDA no hace nada."""
    global _CUDNN_TORCH
    if _CUDNN_TORCH:
        return
    _CUDNN_TORCH = True
    try:
        import torch
        if torch.cuda.is_available():
            torch.nn.functional.conv1d(torch.zeros(1, 1, 16, device="cuda"), torch.zeros(1, 1, 3, device="cuda"))
            torch.cuda.synchronize()
    except Exception:
        pass


def habilitar_dll_cuda() -> list:
    """Windows: agrega al buscador de DLL las carpetas bin de los wheels nvidia-*-cu12 (cuBLAS, cuDNN, NVRTC).

    ctranslate2 (faster-whisper) busca cublas64_12.dll y cudnn*64_9.dll; pip las instala en
    site-packages/nvidia/<lib>/bin, que no está en el PATH. Idempotente; devuelve las carpetas agregadas.
    No afecta a torch (trae sus propias DLL de CUDA 13 en torch/lib)."""
    global _DLL_CUDA
    if _DLL_CUDA is not None:
        return _DLL_CUDA
    _DLL_CUDA = []
    if os.name != "nt":
        return _DLL_CUDA
    import site
    import sysconfig
    bases = [sysconfig.get_paths().get("purelib", "")]
    try:
        bases += site.getsitepackages() + [site.getusersitepackages()]
    except Exception:
        pass
    for base in dict.fromkeys(b for b in bases if b):
        for sub in ("cublas", "cudnn", "cuda_nvrtc", "cuda_runtime"):
            d = os.path.join(base, "nvidia", sub, "bin")
            if os.path.isdir(d) and d not in _DLL_CUDA:
                try:
                    os.add_dll_directory(d)
                except OSError:
                    continue
                os.environ["PATH"] = d + os.pathsep + os.environ.get("PATH", "")
                _DLL_CUDA.append(d)
    return _DLL_CUDA


def ff(args, desc=""):
    cmd = [FFMPEG, "-hide_banner", "-nostdin", "-v", "error", "-y"] + [str(a) for a in args]
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode != 0:
        cola = "\n".join(p.stderr.strip().splitlines()[-10:])
        raise VozError(f"ffmpeg falló{(' en ' + desc) if desc else ''}: {cola}")
    return p


def probe(path: str) -> dict:
    p = subprocess.run([FFPROBE, "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode != 0:
        raise VozError(f"ffprobe no pudo leer {path}: {p.stderr.strip()[-300:]}")
    return json.loads(p.stdout)


def _f(x, defecto=0.0) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return defecto


def filtro_alineacion(path: str, pista: int = 0) -> str:
    """Filtro que alinea la pista de audio con el reloj del archivo (t=0 = inicio del contenedor, igual que
    `-ss` del motor de video). Si el audio arranca después, se rellena con silencio; si arranca antes, se recorta."""
    info = probe(path)
    fmt0 = _f(info.get("format", {}).get("start_time"))
    auds = [s for s in info.get("streams", []) if s.get("codec_type") == "audio"]
    if pista >= len(auds):
        raise VozError(f"{os.path.basename(path)} no tiene la pista de audio {pista} (tiene {len(auds)})")
    d = _f(auds[pista].get("start_time"), fmt0) - fmt0
    if d > 0.0005:
        return f"adelay={d * 1000:.3f}:all=1"
    if d < -0.0005:
        return f"atrim=start={-d:.6f},asetpts=PTS-STARTPTS"
    return "anull"


def decodificar(path: str, sr: int = 16000, mono: bool = True, pista: int = 0, inicio: float | None = None,
                dur: float | None = None, alinear: bool = True) -> np.ndarray:
    """Decodifica una pista de audio (de un video o un audio) a float32. Mono -> (n,), estéreo -> (n, 2)."""
    ch = 1 if mono else 2
    cmd = [FFMPEG, "-hide_banner", "-nostdin", "-v", "error"]
    if inicio:
        cmd += ["-ss", f"{inicio:.6f}"]
    if dur:
        cmd += ["-t", f"{dur:.6f}"]
    cmd += ["-i", str(path), "-map", f"0:a:{pista}", "-vn"]
    if alinear and not inicio:
        cmd += ["-af", filtro_alineacion(path, pista)]
    cmd += ["-ac", str(ch), "-ar", str(sr), "-f", "f32le", "-"]
    p = subprocess.run(cmd, capture_output=True)
    if p.returncode != 0:
        raise VozError(f"no pude decodificar {path} (pista {pista}): "
                       f"{p.stderr.decode('utf-8', 'replace').strip()[-300:]}")
    x = np.frombuffer(p.stdout, dtype=np.float32).copy()
    return x if mono else x.reshape(-1, 2)


def escribir_wav(path: str, x: np.ndarray, sr: int, subtipo: str = "PCM_16"):
    import soundfile as sf
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    tmp = tmp_de(path)
    sf.write(tmp, np.clip(x, -1, 1) if subtipo.startswith("PCM") else x, sr, subtype=subtipo)
    os.replace(tmp, path)


def leer_wav(path: str, sr: int | None = None, mono: bool = True) -> tuple[np.ndarray, int]:
    """Lee un WAV (o cualquier audio vía ffmpeg si hace falta remuestrear)."""
    if sr is None and path.lower().endswith(".wav"):
        import soundfile as sf
        x, r = sf.read(path, dtype="float32", always_2d=True)
        return (x.mean(axis=1) if mono else x), r
    sr = sr or 16000
    return decodificar(path, sr=sr, mono=mono, alinear=False), sr


def rms_db(x: np.ndarray) -> float:
    if x.size == 0:
        return -120.0
    return float(20 * np.log10(np.sqrt(np.mean(np.square(x, dtype=np.float64))) + 1e-9))


def fusionar(tramos: list, hueco: float = 0.0) -> list:
    """Une tramos [a, b] que se tocan o están separados por menos de `hueco` segundos."""
    out = []
    for a, b in sorted(tramos):
        if out and a - out[-1][1] <= hueco:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def interseccion(tramos: list, a: float, b: float) -> list:
    return [[max(x, a), min(y, b)] for x, y in tramos if min(y, b) > max(x, a)]


def restar(tramos: list, quitar: list) -> list:
    """tramos - quitar (listas de [a, b])."""
    out = []
    for a, b in tramos:
        cur = [[a, b]]
        for qa, qb in quitar:
            nuevo = []
            for x, y in cur:
                if qb <= x or qa >= y:
                    nuevo.append([x, y])
                    continue
                if qa > x:
                    nuevo.append([x, qa])
                if qb < y:
                    nuevo.append([qb, y])
            cur = nuevo
        out += cur
    return [t for t in out if t[1] - t[0] > 1e-6]
