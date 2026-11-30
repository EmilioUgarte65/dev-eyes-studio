# -*- coding: utf-8 -*-
"""Separación de voz con Demucs (htdemucs, stem "vocals") por trozos y con caché por hash.

- Lee el audio en streaming desde ffmpeg (no carga el archivo entero): memoria acotada a ~2 trozos.
- Cada trozo (30 s por defecto) se separa con 2 s de contexto; los trozos se unen con un fundido
  cruzado lineal en la zona solapada, así no hay costuras.
- `resto` = mezcla - voz (juego + música sin la voz), exacto a nivel de muestra.
- GPU: si torch ve CUDA (RTX 3050 4 GB) se usa; si se queda sin memoria, reintenta el trozo en CPU.
"""
from __future__ import annotations

import functools
import json
import os
import threading
import subprocess
import time

import numpy as np

from .util import FFMPEG, VozError, clave, dir_cache, filtro_alineacion, id_archivo

SR_DEMUCS = 44100


@functools.lru_cache(maxsize=2)
def _modelo(nombre: str):
    import warnings
    warnings.filterwarnings("ignore", category=UserWarning, module="huggingface_hub")
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    from demucs.pretrained import get_model
    m = get_model(nombre)
    m.eval()
    return m


def demucs_disponible() -> bool:
    try:
        import demucs  # noqa: F401
        import torch  # noqa: F401
        return True
    except Exception:
        return False


def _dispositivo(pedido: str) -> str:
    import torch
    if pedido in ("auto", None, ""):
        return "cuda" if torch.cuda.is_available() else "cpu"
    return pedido


def _separar_trozo(modelo, x: np.ndarray, disp: str) -> np.ndarray:
    """x: (n, 2) float32 -> voz (n, 2)."""
    import torch
    from demucs.apply import apply_model
    wav = torch.from_numpy(np.ascontiguousarray(x.T))
    ref = wav.mean(0)
    mu, sd = ref.mean(), ref.std() + 1e-8
    wav = (wav - mu) / sd
    with torch.no_grad():
        try:
            out = apply_model(modelo, wav[None], shifts=0, split=True, overlap=0.25, device=disp, progress=False)
        except RuntimeError as e:  # memoria de GPU insuficiente -> CPU
            if disp != "cpu" and "out of memory" in str(e).lower():
                torch.cuda.empty_cache()
                out = apply_model(modelo, wav[None], shifts=0, split=True, overlap=0.25, device="cpu")
            else:
                raise
    iv = modelo.sources.index("vocals")
    voz = out[0, iv] * sd + mu
    return voz.cpu().numpy().T.astype(np.float32)


def _lector(ruta: str, pista: int):
    cmd = [FFMPEG, "-hide_banner", "-nostdin", "-v", "error", "-i", ruta, "-map", f"0:a:{pista}", "-vn",
           "-af", filtro_alineacion(ruta, pista), "-ac", "2", "-ar", str(SR_DEMUCS), "-f", "f32le", "-"]
    return subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def separar(ruta: str, pista: int = 0, modelo: str = "htdemucs", dispositivo: str = "auto",
            trozo_s: float = 30.0, solape_s: float = 2.0, cache_dir: str | None = None, log=None) -> dict:
    """Separa la voz de una pista. Devuelve {voz, resto, sr, dur_s, tiempo_s, dispositivo, desde_cache}.

    voz: WAV mono 44.1 kHz; resto: WAV estéreo 44.1 kHz. Ambos alineados con el reloj del video."""
    k = clave("separar", id_archivo(ruta), pista, modelo, trozo_s, solape_s)
    d = dir_cache("separacion", cache_dir)
    f_voz, f_resto, f_info = (os.path.join(d, f"{k}_voz.wav"), os.path.join(d, f"{k}_resto.wav"),
                              os.path.join(d, f"{k}.json"))
    if all(os.path.exists(f) for f in (f_voz, f_resto, f_info)):
        with open(f_info, encoding="utf-8") as fh:
            info = json.load(fh)
        info.update(voz=f_voz, resto=f_resto, desde_cache=True)
        return info
    if not demucs_disponible():
        raise VozError("Demucs no está instalado (pip install -r requirements-voz.txt)")
    import soundfile as sf
    import torch
    t0 = time.perf_counter()
    m = _modelo(modelo)
    disp = _dispositivo(dispositivo)
    if disp == "cpu":
        # En CPUs híbridas (i5-12450H: 4 P + 4 E) 4 hilos es ~1.5x más rápido que 8.
        torch.set_num_threads(int(os.environ.get("DEVEYES_HILOS_DEMUCS", "4")))
    sr = SR_DEMUCS
    paso, sol = int(trozo_s * sr), int(solape_s * sr)
    rampa = np.linspace(0, 1, sol, dtype=np.float32)[:, None] if sol else None
    proc = _lector(ruta, pista)
    tmp_v, tmp_r = f_voz[:-4] + f".tmp{os.getpid()}_{threading.get_ident()}.wav", f_resto[:-4] + f".tmp{os.getpid()}_{threading.get_ident()}.wav"
    buf = np.zeros((0, 2), np.float32)
    cola = None       # voz separada de la zona de solape del trozo anterior
    eof = False
    n_total = 0
    try:
        with sf.SoundFile(tmp_v, "w", sr, 1, "PCM_16") as wv, sf.SoundFile(tmp_r, "w", sr, 2, "PCM_16") as wr:
            while True:
                # llenar el búfer hasta paso + solape (o fin de archivo)
                while not eof and len(buf) < paso + sol:
                    raw = proc.stdout.read((paso + sol - len(buf)) * 8)
                    if not raw:
                        eof = True
                        break
                    raw = raw[: len(raw) // 8 * 8]
                    buf = np.concatenate([buf, np.frombuffer(raw, np.float32).reshape(-1, 2)])
                if len(buf) == 0:
                    break
                ultimo = eof and len(buf) <= paso + sol
                voz = _separar_trozo(m, buf, disp)
                if cola is not None:
                    s = min(sol, len(voz), len(cola))
                    voz[:s] = cola[:s] * (1 - rampa[:s]) + voz[:s] * rampa[:s]
                n_escr = len(buf) if ultimo else paso
                v = voz[:n_escr]
                wv.write(np.clip(v.mean(axis=1), -1, 1))
                wr.write(np.clip(buf[:n_escr] - v, -1, 1))
                n_total += n_escr
                if log:
                    log(f"   separación: {n_total / sr:.0f} s")
                if ultimo:
                    break
                cola = voz[paso:paso + sol]
                buf = buf[paso:]
                if disp == "cuda":
                    torch.cuda.empty_cache()
        proc.wait()
        if proc.returncode not in (0, None) and n_total == 0:
            raise VozError(f"ffmpeg no pudo leer la pista {pista} de {ruta}: "
                           f"{proc.stderr.read().decode('utf-8', 'replace')[-300:]}")
    except BaseException:
        proc.kill()
        for f in (tmp_v, tmp_r):
            if os.path.exists(f):
                os.remove(f)
        raise
    os.replace(tmp_v, f_voz)
    os.replace(tmp_r, f_resto)
    t = time.perf_counter() - t0
    dur = n_total / sr
    info = dict(sr=sr, dur_s=round(dur, 3), tiempo_s=round(t, 2), s_por_min=round(t / max(dur / 60, 1e-9), 1),
                dispositivo=disp, modelo=modelo, trozo_s=trozo_s)
    with open(f_info, "w", encoding="utf-8") as fh:
        json.dump(info, fh)
    info.update(voz=f_voz, resto=f_resto, desde_cache=False)
    return info
