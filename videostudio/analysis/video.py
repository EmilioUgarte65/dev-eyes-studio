"""Análisis de video sin LLM: escenas, tramos muertos/estáticos, movimiento y puntuación de tomas.

Todo sale de UNA sola decodificación de ffmpeg a baja resolución (por defecto 320 px de ancho a
10 cuadros/s). Sobre esos cuadros se calcula:
  * cortes de escena con PySceneDetect (ContentDetector alimentado con nuestros cuadros);
    si PySceneDetect no está instalado, un detector numpy equivalente (diferencia HSV adaptativa);
  * energía de movimiento (fracción de píxeles que cambian entre cuadros, a 80 px de ancho);
  * brillo, nitidez (varianza del laplaciano) y colorido (métrica de Hasler-Süsstrunk);
  * miniaturas cada ~1 s para los mosaicos.
"""
from __future__ import annotations

import math
import time

import numpy as np

from . import ffutil

try:  # PySceneDetect es opcional
    from scenedetect.common import FrameTimecode as _FT
    from scenedetect.detectors import ContentDetector as _ContentDetector
    _HAY_PYSCENEDETECT = True
except Exception:  # pragma: no cover - depende del entorno
    _HAY_PYSCENEDETECT = False

PARAMS_VIDEO = {
    "ancho": 320,          # ancho de análisis (px)
    "fps": 10.0,           # cuadros/s de análisis
    "umbral_escena": 27.0, # ContentDetector (0-255); más bajo = más cortes
    "min_escena": 1.0,     # s mínimos entre cortes
    "seg_max": 6.0,        # los tramos activos más largos se parten en trozos <= seg_max
    "min_muerto": 1.5,     # s mínimos para marcar un tramo estático/negro
    "umbral_estatico": 0.004,  # fracción de píxeles cambiando por debajo de la cual es "estático"
    "umbral_negro": 0.06,  # brillo medio (0-1) por debajo del cual es "negro"
    "miniatura_cada": 1.0, # s entre miniaturas guardadas para mosaicos
}


def _gris(bgr: np.ndarray) -> np.ndarray:
    b, g, r = bgr[..., 0].astype(np.float32), bgr[..., 1].astype(np.float32), bgr[..., 2].astype(np.float32)
    return 0.114 * b + 0.587 * g + 0.299 * r


def _reducir(img: np.ndarray, f: int) -> np.ndarray:
    h, w = img.shape[0] // f * f, img.shape[1] // f * f
    return img[:h, :w].reshape(h // f, f, w // f, f).mean(axis=(1, 3))


def _nitidez(g: np.ndarray) -> float:
    lap = (-4 * g[1:-1, 1:-1] + g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:])
    return float(lap.var())


def _colorido(bgr: np.ndarray) -> float:
    b, g, r = (bgr[::2, ::2, i].astype(np.float32) for i in range(3))
    rg, yb = r - g, 0.5 * (r + g) - b
    return float(math.sqrt(rg.std() ** 2 + yb.std() ** 2) + 0.3 * math.sqrt(rg.mean() ** 2 + yb.mean() ** 2))


class _DetectorNumpy:
    """Respaldo sin PySceneDetect: diferencia media HSV-aprox con umbral adaptativo."""

    def __init__(self, fps: float, min_escena: float):
        self.prev = None
        self.min_frames = max(1, int(round(min_escena * fps)))
        self.ultimo = -10 ** 9
        self.hist: list[float] = []

    def procesar(self, i: int, bgr: np.ndarray) -> bool:
        x = _reducir(bgr.astype(np.float32), 2)
        if self.prev is None:
            self.prev = x
            return False
        d = float(np.abs(x - self.prev).mean())
        self.prev = x
        ventana = self.hist[-30:]
        self.hist.append(d)
        base = float(np.median(ventana)) if ventana else 0.0
        if d > max(18.0, 3.0 * base + 6.0) and i - self.ultimo >= self.min_frames:
            self.ultimo = i
            return True
        return False


def _tramos_bool(mask: np.ndarray, min_len: int) -> list[tuple[int, int]]:
    """Rachas de True de al menos `min_len` cuadros -> [(ini, fin_excl)]."""
    out, i, n = [], 0, len(mask)
    while i < n:
        if mask[i]:
            j = i
            while j < n and mask[j]:
                j += 1
            if j - i >= min_len:
                out.append((i, j))
            i = j
        else:
            i += 1
    return out


def analizar_video(ruta: str, meta: dict, params: dict | None = None,
                   id_medio: str = "A", log=print) -> tuple[dict, list]:
    """Analiza un video. Devuelve (resultado, miniaturas) donde miniaturas = [(t, ndarray BGR)]."""
    p = dict(PARAMS_VIDEO, **(params or {}))
    v = meta["video"]
    dur = meta["dur"]
    t_ini = time.perf_counter()

    crop = ffutil.cropdetect(ruta, dur) if dur > 0 else None
    if crop and crop["w"] >= v["w"] - 4 and crop["h"] >= v["h"] - 4:
        crop = None  # sin bordes negros relevantes
    t_crop = time.perf_counter() - t_ini

    w_src, h_src = (crop["w"], crop["h"]) if crop else (v["w"], v["h"])
    ancho = int(p["ancho"])
    alto = max(16, int(round(ancho * h_src / w_src / 2)) * 2)
    fps = float(p["fps"])

    if _HAY_PYSCENEDETECT:
        det = _ContentDetector(threshold=p["umbral_escena"], min_scene_len=float(p["min_escena"]))
        detector_nombre = "pyscenedetect.ContentDetector"
    else:
        det_np = _DetectorNumpy(fps, p["min_escena"])
        detector_nombre = "numpy"

    cortes: list[float] = []
    mov, luz, nit, col = [], [], [], []
    minis: list[tuple[float, np.ndarray]] = []
    paso_mini = max(1, int(round(p["miniatura_cada"] * fps * max(1.0, dur / 900.0))))
    prev_small = None
    n = 0
    for i, bgr in enumerate(ffutil.frames_bajos(ruta, ancho, fps, alto, crop)):
        n = i + 1
        g = _gris(bgr)
        small = _reducir(g, 4)
        if prev_small is None:
            mov.append(0.0)
        else:
            mov.append(float((np.abs(small - prev_small) > 10.0).mean()))
        prev_small = small
        luz.append(float(g.mean() / 255.0))
        nit.append(_nitidez(g) if i % 2 == 0 else (nit[-1] if nit else 0.0))
        col.append(_colorido(bgr) if i % 2 == 0 else (col[-1] if col else 0.0))
        if i % paso_mini == 0:
            minis.append((i / fps, bgr.copy()))
        if _HAY_PYSCENEDETECT:
            for tc in det.process_frame(_FT(i, fps), bgr):
                cortes.append(tc.frame_num / fps)
        elif det_np.procesar(i, bgr):
            cortes.append(i / fps)
    if _HAY_PYSCENEDETECT and hasattr(det, "post_process"):
        try:
            for tc in det.post_process(_FT(n, fps)) or []:
                cortes.append(tc.frame_num / fps)
        except TypeError:
            pass
    t_dec = time.perf_counter() - t_ini - t_crop

    mov_a, luz_a, nit_a, col_a = map(np.asarray, (mov, luz, nit, col))
    dur_an = n / fps if n else dur
    dur = dur or dur_an

    # --- escenas por cortes ---
    limites = [0.0] + sorted(c for c in set(round(c, 2) for c in cortes) if 0.2 < c < dur - 0.2) + [dur]
    escenas = [(limites[k], limites[k + 1]) for k in range(len(limites) - 1)]

    # --- tramos muertos (estáticos o negros) en cuadros ---
    min_muerto = max(1, int(round(p["min_muerto"] * fps)))
    mov_suave = np.convolve(mov_a, np.ones(5) / 5, mode="same") if n >= 5 else mov_a
    negro = luz_a < p["umbral_negro"]
    estatico = mov_suave < p["umbral_estatico"]
    muertos = [(a / fps, b / fps, "negro" if negro[a:b].mean() > 0.5 else "estatico")
               for a, b in _tramos_bool(negro | estatico, min_muerto)]

    # --- normalizadores robustos del video ---
    activo = ~(negro | estatico)
    ref_mov = float(np.percentile(mov_a[activo], 90)) if activo.any() else float(mov_a.max() or 1.0)
    ref_mov = ref_mov or 1e-6
    ref_nit = float(np.percentile(nit_a, 90)) or 1e-6
    ref_col = float(np.percentile(col_a, 90)) or 1e-6

    # --- segmentos: escenas partidas por tramos muertos y por seg_max ---
    segmentos = []
    for idx_esc, (e0, e1) in enumerate(escenas):
        cortes_int = [e0]
        for (m0, m1, _) in muertos:
            if m1 > e0 and m0 < e1:
                cortes_int += [max(e0, m0), min(e1, m1)]
        cortes_int.append(e1)
        cortes_int = sorted(set(round(c, 2) for c in cortes_int))
        for a, b in zip(cortes_int, cortes_int[1:]):
            if b - a < 0.3:
                continue
            tipo = next((t for (m0, m1, t) in muertos if a >= m0 - 0.05 and b <= m1 + 0.05), None)
            partes = 1 if tipo else max(1, math.ceil((b - a) / p["seg_max"] - 1e-6))
            for k in range(partes):
                s0 = a + (b - a) * k / partes
                s1 = a + (b - a) * (k + 1) / partes
                segmentos.append((s0, s1, tipo, idx_esc))

    # fusiona segmentos diminutos (<0.8 s) con el anterior del mismo tipo
    fusion = []
    for s in segmentos:
        if fusion and (s[1] - s[0]) < 0.8 and fusion[-1][2] == s[2] and fusion[-1][3] == s[3]:
            fusion[-1] = (fusion[-1][0], s[1], s[2], s[3])
        else:
            fusion.append(s)

    salida_seg = []
    for k, (s0, s1, tipo, esc) in enumerate(fusion, 1):
        a, b = int(s0 * fps), max(int(s0 * fps) + 1, int(s1 * fps))
        a, b = min(a, n - 1) if n else 0, min(b, n) if n else 1
        sl = slice(a, b)
        m = float(np.clip(mov_a[sl].mean() / ref_mov, 0, 1.5)) if n else 0.0
        lz = float(luz_a[sl].mean()) if n else 0.0
        nt = float(np.clip(nit_a[sl].mean() / ref_nit, 0, 1)) if n else 0.0
        cl = float(np.clip(col_a[sl].mean() / ref_col, 0, 1)) if n else 0.0
        luz_ok = 1.0 - min(1.0, abs(lz - 0.45) / 0.45)
        punt = 0.55 * min(m, 1.0) + 0.15 * nt + 0.15 * luz_ok + 0.15 * cl
        if tipo == "estatico":
            punt *= 0.2
        elif tipo == "negro":
            punt = 0.0
        if s1 - s0 < 1.0:
            punt *= 0.8
        # momento de más acción dentro del segmento (útil para elegir src_in)
        if n and b - a > 2:
            ms = np.convolve(mov_a[sl], np.ones(5) / 5, mode="same")
            pico = s0 + float(np.argmax(ms)) / fps
        else:
            pico = (s0 + s1) / 2
        salida_seg.append({
            "id": f"{id_medio}#{k:03d}", "t0": round(s0, 2), "t1": round(s1, 2),
            "escena": esc + 1, "punt": round(punt, 2), "mov": round(min(m, 1.0), 2),
            "luz": round(lz, 2), "nit": round(nt, 2), "color": round(cl, 2),
            "pico": round(pico, 2), "muerto": tipo,
        })

    res = {
        "tipo": "video",
        "w": v["w"], "h": v["h"], "fps": v["fps"], "dur": round(dur, 2),
        "crop": crop,
        "n_escenas": len(escenas),
        "cortes": [round(c, 2) for c in limites[1:-1]],
        "muertos": [{"t0": round(a, 2), "t1": round(b, 2), "tipo": t} for a, b, t in muertos],
        "segmentos": salida_seg,
        "detector": detector_nombre,
        "params": p,
        "tiempos_s": {"crop": round(t_crop, 2), "decodificar_y_medir": round(t_dec, 2)},
    }
    log(f"  video: {n} cuadros analizados, {len(escenas)} escenas, {len(salida_seg)} segmentos "
        f"({t_dec:.1f} s)")
    return res, minis


def nivel_audio_por_segmento(ruta: str, segmentos: list[dict], sr: int = 8000) -> None:
    """Añade 'db' (RMS en dBFS) a cada segmento usando la pista de audio del video."""
    y = ffutil.audio_mono(ruta, sr)
    if y.size == 0:
        return
    for s in segmentos:
        a, b = int(s["t0"] * sr), int(s["t1"] * sr)
        tramo = y[a:b]
        rms = float(np.sqrt(np.mean(tramo ** 2))) if tramo.size else 0.0
        s["db"] = round(20 * math.log10(rms + 1e-9), 1)
