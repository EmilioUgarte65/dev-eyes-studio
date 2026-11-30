# -*- coding: utf-8 -*-
"""Pistas de audio de una fuente: listado, extracción y elección de la pista con voz.

OBS y la grabadora de Windows (Xbox Game Bar) pueden guardar varias pistas: p. ej. pista 0 = mezcla,
pista 1 = juego, pista 2 = micrófono. Aquí se listan y se mide cuánta voz trae cada una.
"""
from __future__ import annotations

import os
import threading

import numpy as np

from .util import VozError, _f, clave, decodificar, dir_cache, escribir_wav, ff, filtro_alineacion, probe, rms_db


def listar_pistas(ruta: str) -> list[dict]:
    """[{pista, stream, codec, canales, sr, dur, titulo, idioma}] (pista = índice entre las de audio, desde 0)."""
    info = probe(ruta)
    dur_fmt = _f(info.get("format", {}).get("duration"))
    out = []
    for s in info.get("streams", []):
        if s.get("codec_type") != "audio":
            continue
        tags = {k.lower(): v for k, v in (s.get("tags") or {}).items()}
        out.append(dict(pista=len(out), stream=s.get("index"), codec=s.get("codec_name"),
                        canales=s.get("channels"), sr=int(_f(s.get("sample_rate"))),
                        dur=round(_f(s.get("duration"), dur_fmt), 3),
                        titulo=tags.get("title") or tags.get("handler_name") or "",
                        idioma=tags.get("language", "")))
    return out


def extraer_pista(ruta: str, pista: int = 0, sr: int = 48000, canales: int = 2, cache_dir: str | None = None) -> str:
    """Extrae una pista a WAV PCM alineada con el reloj del video. Con caché."""
    k = clave("pista", _id(ruta), pista, sr, canales)
    out = os.path.join(dir_cache("pistas", cache_dir), f"{k}.wav")
    if os.path.exists(out):
        return out
    tmp = out[:-4] + f".tmp{os.getpid()}_{threading.get_ident()}.wav"
    ff(["-i", ruta, "-map", f"0:a:{pista}", "-vn", "-af", filtro_alineacion(ruta, pista),
        "-ac", canales, "-ar", sr, "-c:a", "pcm_s16le", tmp], desc=f"extraer pista {pista}")
    os.replace(tmp, out)
    return out


def _id(ruta):
    from .util import id_archivo
    return id_archivo(ruta)


def correlacion_pistas(a: np.ndarray, b: np.ndarray) -> float:
    """Correlación de envolventes (50 ms) entre dos pistas: ~1 si una es copia/mezcla dominante de la otra."""
    n = min(len(a), len(b))
    if n < 1600:
        return 0.0
    h = 800  # 50 ms a 16 kHz
    m = n // h
    ea = np.sqrt(np.mean(a[:m * h].reshape(m, h) ** 2, axis=1))
    eb = np.sqrt(np.mean(b[:m * h].reshape(m, h) ** 2, axis=1))
    if ea.std() < 1e-9 or eb.std() < 1e-9:
        return 0.0
    return float(np.corrcoef(ea, eb)[0, 1])


def perfil_pistas(ruta: str, metodo_vad: str = "auto", max_s: float | None = 600) -> list[dict]:
    """Lista las pistas y, para cada una, nivel y fracción con voz (VAD sobre la pista cruda)."""
    from .vad import detectar_voz
    pistas = listar_pistas(ruta)
    senales = []
    for p in pistas:
        try:
            x = decodificar(ruta, sr=16000, pista=p["pista"], dur=max_s)
        except VozError as e:
            p["error"] = str(e)
            senales.append(None)
            continue
        senales.append(x)
        dur = max(len(x) / 16000, 1e-6)
        tr, met = detectar_voz(x, 16000, metodo=metodo_vad, devolver_metodo=True)
        p.update(rms_db=round(rms_db(x), 1), silenciosa=rms_db(x) < -60,
                 voz_frac=round(sum(b - a for a, b in tr) / dur, 3), vad=met)
    # ¿alguna pista es la mezcla de las demás? (típico: pista 0 = mezcla de OBS)
    for i, p in enumerate(pistas):
        if senales[i] is None:
            continue
        p["corr"] = {str(j): round(correlacion_pistas(senales[i], senales[j]), 3)
                     for j in range(len(pistas)) if j != i and senales[j] is not None}
    return pistas


def elegir_pista_voz(pistas: list[dict]) -> dict:
    """Decide de dónde sale la voz. Devuelve {pista, separar, motivo}.

    - Una sola pista con sonido: la voz (si hay) viene mezclada -> separar con Demucs.
    - Varias pistas: la de mayor fracción de voz. Si otra pista es claramente "juego" (poca voz) y la
      elegida no correlaciona fuerte con ella, se toma tal cual (micro aislado); si no, se separa igual.
    """
    utiles = [p for p in pistas if not p.get("error") and not p.get("silenciosa")]
    if not utiles:
        return dict(pista=None, separar=False, motivo="sin audio")
    if len(utiles) == 1:
        p = utiles[0]
        return dict(pista=p["pista"], separar=True, motivo="una sola pista: voz mezclada con el juego o la música")
    mejor = max(utiles, key=lambda p: p.get("voz_frac", 0))
    juego = min((p for p in utiles if p is not mejor), key=lambda p: p.get("voz_frac", 0))
    corr = (mejor.get("corr") or {}).get(str(juego["pista"]), 0.0)
    aislada = mejor.get("voz_frac", 0) >= 0.05 and juego.get("voz_frac", 0) < mejor.get("voz_frac", 0) * 0.8 \
        and corr < 0.6
    if aislada:
        return dict(pista=mejor["pista"], separar=False, motivo=f"pista {mejor['pista']} = micrófono aislado")
    return dict(pista=mejor["pista"], separar=True,
                motivo=f"varias pistas pero la voz no está aislada; se separa la pista {mejor['pista']}")
