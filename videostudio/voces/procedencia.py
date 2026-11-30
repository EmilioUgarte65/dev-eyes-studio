# -*- coding: utf-8 -*-
"""Procedencia de las voces generadas: marca inaudible, metadatos, ficha .json y auditoría.

- Marca de agua de espectro ensanchado: ruido pseudoaleatorio (semilla = clave de Dev-eyes Studio) en 2.5-7 kHz,
  ~22 dB por debajo de la energía de la propia voz en esa banda (enmascarada). `detectar_marca` da un
  puntaje z (>= 5 significa "marcado"; sin marca ~ N(0,1)). Sobrevive a recortes de volumen y a WAV/FLAC; no está pensada contra un
  atacante (para eso Chatterbox añade PerTh y ElevenLabs su propio clasificador).
- Metadatos LIST/INFO en el WAV: comment = "Voz sintética (IA) · Dev-eyes Studio · ...".
- Ficha `<wav>.procedencia.json`: motor, voz, origen (predefinida/diseñada/clonada), consentimiento, fecha, hash.
- Auditoría (solo voces clonadas y diseños de pago): `<perfil>/voces/auditoria.jsonl`, quién, cuándo y con qué.
"""
from __future__ import annotations

import datetime as _dt
import getpass
import json
import os

import numpy as np

from .util import dir_perfil_voces, etiquetar_wav, leer_wav, sha256_archivo

SEMILLA = 0x4D4E5653   # "DEVEYES"
_NIVEL_DB = -22.0      # respecto a la energía de la PROPIA voz en la banda 2.5-7 kHz (queda enmascarada por ella)
_UMBRAL_Z = 5.0


def _banda(x: np.ndarray, sr: int) -> np.ndarray:
    from scipy.signal import butter, sosfiltfilt
    sos = butter(4, [2500 / (sr / 2), min(7000, sr / 2 - 100) / (sr / 2)], btype="band", output="sos")
    return sosfiltfilt(sos, x).astype(np.float32)   # fase cero: el patrón no se desfasa al refiltrar


def _patron(n: int, sr: int, semilla: int = SEMILLA) -> np.ndarray:
    w = _banda(np.random.default_rng(semilla).standard_normal(n).astype(np.float32), sr)
    return w / (np.std(w) + 1e-9)


def _rms_local(xb: np.ndarray, sr: int) -> np.ndarray:
    hop = max(1, sr // 50)                      # cuadros de 20 ms, suavizados
    n = int(np.ceil(len(xb) / hop))
    xp = np.pad(xb.astype(np.float64) ** 2, (0, n * hop - len(xb)))
    e = np.sqrt(xp.reshape(n, hop).mean(axis=1))
    e = np.convolve(e, np.ones(3) / 3, mode="same")
    return np.repeat(e, hop)[: len(xb)].astype(np.float32)


def _escala(x: np.ndarray, xb: np.ndarray, sr: int) -> np.ndarray:
    """Energía local de la banda, con un piso de -30 dB de la energía total (voces sin agudos, p. ej. tras filtros)."""
    return np.maximum(_rms_local(xb, sr), 0.03 * _rms_local(x, sr))


def marcar(x: np.ndarray, sr: int, semilla: int = SEMILLA) -> np.ndarray:
    x = np.asarray(x, dtype=np.float32)
    s = _escala(x, _banda(x, sr), sr)
    return (x + _patron(len(x), sr, semilla) * s * (10 ** (_NIVEL_DB / 20))).astype(np.float32)


def detectar_marca(ruta_o_x, sr: int | None = None, semilla: int = SEMILLA) -> dict:
    """Puntaje z de la correlación con el patrón (~N(0,1) sin marca; >= 5 = marcado)."""
    if isinstance(ruta_o_x, str):
        x, sr = leer_wav(ruta_o_x)
    else:
        x = np.asarray(ruta_o_x, dtype=np.float32)
    xb = _banda(x, sr)
    s = _escala(x, xb, sr)
    ok = s > 1e-5
    if ok.sum() < sr // 4:
        return {"marcado": False, "z": 0.0}
    a = (xb[ok] / s[ok]).astype(np.float64)
    w = _patron(len(x), sr, semilla)[ok].astype(np.float64)
    c = float(np.dot(a, w) / (np.linalg.norm(a) * np.linalg.norm(w) + 1e-12))
    z = c * np.sqrt(ok.sum() / 5.0)            # ~5 muestras correlacionadas por el ancho de banda
    return {"marcado": bool(z >= _UMBRAL_Z), "z": round(float(z), 2)}


def ficha(ruta_wav: str) -> dict | None:
    try:
        with open(ruta_wav + ".procedencia.json", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def registrar(ruta_wav: str, datos: dict) -> dict:
    """Escribe metadatos en el WAV y la ficha al lado. `datos` trae motor, voz, origen, consentimiento..."""
    origen = datos.get("origen", "predefinida")
    comentario = f"Voz sintética (IA) · Dev-eyes Studio · motor {datos.get('motor')} · origen {origen}"
    if datos.get("consentimiento"):
        comentario += f" · consentimiento {datos['consentimiento']}"
    etiquetar_wav(ruta_wav, {"comment": comentario, "artist": f"IA ({datos.get('motor')})", "encoded_by": "Dev-eyes Studio voces",
                             "title": (datos.get("texto") or "")[:120]})
    f = {**datos, "sintetica": True, "generado": _dt.datetime.now().isoformat(timespec="seconds"),
         "sha256": sha256_archivo(ruta_wav), "marca_agua": datos.get("marca_agua", True)}
    with open(ruta_wav + ".procedencia.json", "w", encoding="utf-8") as fh:
        json.dump(f, fh, ensure_ascii=False, indent=1)
    return f


def auditar(accion: str, **datos) -> dict:
    try:
        quien = getpass.getuser()
    except Exception:
        quien = "?"
    ev = {"ts": _dt.datetime.now().isoformat(timespec="seconds"), "usuario": quien, "accion": accion, **datos}
    with open(os.path.join(dir_perfil_voces(), "auditoria.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(ev, ensure_ascii=False) + "\n")
    return ev


def auditoria(limite: int = 200) -> list[dict]:
    p = os.path.join(dir_perfil_voces(), "auditoria.jsonl")
    if not os.path.isfile(p):
        return []
    with open(p, encoding="utf-8") as f:
        lineas = f.readlines()[-limite:]
    out = []
    for ln in lineas:
        try:
            out.append(json.loads(ln))
        except ValueError:
            pass
    return out[::-1]
