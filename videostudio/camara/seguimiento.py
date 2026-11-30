# -*- coding: utf-8 -*-
"""Pista del sujeto (`deveyes-pista/1`): dónde está la cara (o el cursor, o la acción, o «lo que se mueve») en cada
cuadro de la FUENTE, en coordenadas normalizadas 0..1. Se calcula una vez por (archivo, inicio, duración, fps,
sujeto) y se cachea por hash en `<cache_dir>/camara/pista_<hash>.json`.

Método por sujeto:
- `cara`: YuNet (el modelo de `analysis.etapas.caras`) cada `k` cuadros + flujo óptico Lucas-Kanade entre
  detecciones, cortes de plano detectados por diferencia de miniaturas (el seguimiento se reinicia en cada uno),
  huecos cortos rellenados y suavizado one-euro bidireccional (sin retraso). La mirada sale de los 5 puntos de
  YuNet (nariz contra ojos).
- `cursor`: `analysis.etapas.cursor.detectar` (manchas chicas que se mueven); sus clics salen como acciones.
- `acciones`: las cajas de A2 de `<video>.eventos.json` (sin seguimiento por cuadro).
- `movimiento`: centro de actividad (diferencia entre cuadros acumulada) para metraje sin caras (producto, pantalla).
- `auto`: `cara` si hay caras en >= 25 % de los cuadros; si no, `movimiento`.

    from videostudio.camara.seguimiento import pista
    p = pista("media/entrevista.mp4", ss=0.37, dur_src=8.0, fps=30, cache_dir=cache, sujeto="cara")
    p["cuadros"][12]   # {"n": 12, "caja": [x, y, w, h], "conf": 0.93, "mira": 0.1}
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import subprocess
import time

import numpy as np

FORMATO = "deveyes-pista/1"
VERSION = "p1.2"
LADO_ANALISIS = 480          # lado largo de los cuadros que se analizan (flujo óptico y cortes)
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


# ---------------------------------------------------------------------------------------------- utilidades
def _escribir_json(ruta: str, d) -> None:
    os.makedirs(os.path.dirname(ruta) or ".", exist_ok=True)
    tmp = f"{ruta}.tmp{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, ruta)


def _ffbin(nombre: str) -> str:
    import shutil
    r = shutil.which(nombre)
    if not r:
        raise RuntimeError(f"No encontré '{nombre}' en el PATH (instala ffmpeg).")
    return r


def medidas(ruta: str) -> tuple[int, int]:
    """(ancho, alto) de los cuadros DECODIFICADOS (con la rotación de los metadatos ya aplicada)."""
    cmd = [_ffbin("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries",
           "stream=width,height:stream_tags=rotate:stream_side_data=rotation", "-of", "json", ruta]
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       creationflags=_NO_WINDOW)
    if p.returncode != 0:
        raise RuntimeError(f"ffprobe falló con '{ruta}': {p.stderr.strip()[:200]}")
    st = (json.loads(p.stdout or "{}").get("streams") or [{}])[0]
    w, h = int(st.get("width") or 0), int(st.get("height") or 0)
    rot = 0.0
    try:
        rot = float((st.get("tags") or {}).get("rotate") or 0)
    except (TypeError, ValueError):
        rot = 0.0
    for sd in st.get("side_data_list") or []:
        if "rotation" in sd:
            try:
                rot = float(sd["rotation"])
            except (TypeError, ValueError):
                pass
    if int(round(abs(rot))) % 180 == 90:
        w, h = h, w
    return w, h


def _tam_analisis(w: int, h: int, lado: int = LADO_ANALISIS) -> tuple[int, int]:
    f = min(1.0, lado / float(max(w, h)))
    return max(16, int(round(w * f / 2)) * 2), max(16, int(round(h * f / 2)) * 2)


def cuadros(ruta: str, ss: float, dur: float, fps: float, ancho: int, alto: int, gris: bool = False):
    """Generador de cuadros BGR (o gris) de `ruta` desde `ss` durante `dur` s a `fps`, escalados a ancho×alto.
    El proceso de ffmpeg queda registrado en la tarea (Cancelar lo mata)."""
    from videostudio.engine import procesos
    vf = f"fps={fps:.6f},scale={ancho}:{alto}:flags=area"
    cmd = [_ffbin("ffmpeg"), "-v", "error", "-nostdin", "-skip_loop_filter", "all", "-ss", f"{max(0.0, ss):.6f}",
           "-t", f"{max(0.01, dur):.6f}", "-i", ruta, "-an", "-sn", "-vf", vf,
           "-pix_fmt", "gray" if gris else "bgr24", "-f", "rawvideo", "-"]
    tam = ancho * alto * (1 if gris else 3)
    p = procesos.popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=tam * 4,
                       creationflags=_NO_WINDOW)
    forma = (alto, ancho) if gris else (alto, ancho, 3)
    try:
        assert p.stdout is not None
        while True:
            buf = p.stdout.read(tam)
            if len(buf) < tam:
                break
            yield np.frombuffer(buf, np.uint8).reshape(forma)
    finally:
        try:
            if p.stdout:
                p.stdout.close()
            p.wait(timeout=10)
        except Exception:  # noqa: BLE001  (cerrar antes del EOF da «broken pipe»: inofensivo)
            pass
        if p.stderr:
            p.stderr.close()
        procesos.quitar(p)


# ---------------------------------------------------------------------------------------------- detector
class DetectorCaras:
    """YuNet propio (no comparte `setInputSize` con el análisis). Devuelve [[cx, cy, w, h, score, mira]] normalizados
    (mira: nariz contra el punto medio de los ojos / distancia entre ojos; + = mira a la derecha de la imagen)."""

    LADO = 320      # YuNet a 320 px de lado largo: ~10 ms en CPU (a 640, 25–90 ms con la máquina cargada)

    def __init__(self, umbral: float = 0.6):
        import cv2
        from videostudio.analysis.etapas import caras as _caras
        self._dets: dict = {}
        self._ruta = None
        self._umbral = umbral
        if hasattr(cv2, "FaceDetectorYN"):
            f = os.path.join(_caras._dir_modelos(), "face_detection_yunet_2023mar.onnx")
            self._ruta = f if os.path.isfile(f) and os.path.getsize(f) > 100_000 else _caras._yunet_path()
        self.metodo = "yunet" if self._ruta else "haar"

    def __call__(self, bgr: np.ndarray) -> list[list[float]]:
        import cv2
        h, w = bgr.shape[:2]
        f = self.LADO / float(max(h, w))
        if f < 1.0:
            bgr = cv2.resize(bgr, (max(16, int(round(w * f))), max(16, int(round(h * f)))),
                             interpolation=cv2.INTER_AREA)
        return self._detectar(bgr)

    def completo(self, bgr: np.ndarray) -> list[list[float]]:
        """Detección a la resolución recibida (para caras chicas)."""
        return self._detectar(bgr)

    def _detectar(self, bgr: np.ndarray) -> list[list[float]]:
        import cv2
        h, w = bgr.shape[:2]
        if not self._ruta:
            from videostudio.analysis.etapas import caras as _caras
            return [c[:5] + [0.0] for c in _caras.detectar(bgr)]
        det = self._dets.get((w, h))
        if det is None:   # un detector por tamaño de entrada (el motor nuevo de OpenCV 5 no deja redefinirlo)
            det = cv2.FaceDetectorYN.create(self._ruta, "", (w, h), self._umbral, 0.3, 50)
            self._dets[(w, h)] = det
        _, cs = det.detect(bgr)
        out = []
        for c in (cs if cs is not None else []):
            x, y, cw, ch = (float(v) for v in c[:4])
            rex, lex, nx = float(c[4]), float(c[6]), float(c[8])
            de = abs(lex - rex)
            mira = (nx - (rex + lex) / 2) / de if de > 1 else 0.0
            out.append([(x + cw / 2) / w, (y + ch / 2) / h, cw / w, ch / h, float(c[-1]), max(-1.0, min(1.0, mira))])
        out.sort(key=lambda c: -c[2] * c[3])
        return out[:6]


# ---------------------------------------------------------------------------------------------- suavizado
def _alpha(cutoff: float, fps: float) -> float:
    tau = 1.0 / (2 * math.pi * cutoff)
    return 1.0 / (1.0 + tau * fps)


def one_euro(x: np.ndarray, fps: float, mincutoff: float = 1.2, beta: float = 2.0, dcutoff: float = 1.0):
    """Filtro one-euro (Casiez et al.) hacia adelante."""
    out = np.empty_like(x, dtype=np.float64)
    if len(x) == 0:
        return out
    xh, dxh = float(x[0]), 0.0
    out[0] = xh
    ad = _alpha(dcutoff, fps)
    for i in range(1, len(x)):
        dx = (float(x[i]) - xh) * fps
        dxh = dxh + ad * (dx - dxh)
        a = _alpha(mincutoff + beta * abs(dxh), fps)
        xh = xh + a * (float(x[i]) - xh)
        out[i] = xh
    return out


def one_euro_bidireccional(x: np.ndarray, fps: float, **kw) -> np.ndarray:
    """Promedio de one-euro hacia adelante y hacia atrás: suaviza sin retraso (fase cero aproximada)."""
    x = np.asarray(x, dtype=np.float64)
    if len(x) < 3:
        return x.copy()
    return 0.5 * (one_euro(x, fps, **kw) + one_euro(x[::-1], fps, **kw)[::-1])


def _tramos_validos(valido: np.ndarray):
    i, n = 0, len(valido)
    while i < n:
        if not valido[i]:
            i += 1
            continue
        j = i
        while j < n and valido[j]:
            j += 1
        yield i, j
        i = j


def _rellenar(arr: np.ndarray, valido: np.ndarray, max_hueco: int) -> np.ndarray:
    """Interpola linealmente huecos internos de <= max_hueco cuadros. Devuelve la máscara nueva de válidos."""
    v = valido.copy()
    idx = np.flatnonzero(valido)
    for a, b in zip(idx, idx[1:]):
        if 1 < b - a <= max_hueco + 1:
            for k in range(1, b - a):
                u = k / (b - a)
                arr[a + k] = arr[a] * (1 - u) + arr[b] * u
                v[a + k] = True
    return v


def postprocesar(cajas: np.ndarray, valido: np.ndarray, cortes: list[int], fps: float) -> tuple[np.ndarray, np.ndarray]:
    """Rellena huecos cortos y suaviza por plano (entre cortes): centro con one-euro bidireccional, tamaño con un
    gaussiano más fuerte. `cajas` N×4 (cx, cy, w, h) normalizado."""
    from .curvas import gauss_1d
    cajas = cajas.astype(np.float64).copy()
    valido = valido.copy()
    lim = [0] + sorted(c for c in cortes if 0 < c < len(cajas)) + [len(cajas)]
    for a, b in zip(lim, lim[1:]):
        seg = cajas[a:b]
        vs = _rellenar(seg, valido[a:b], max(1, int(round(0.5 * fps))))
        valido[a:b] = vs
        for i0, i1 in _tramos_validos(vs):
            for c in (0, 1):
                seg[i0:i1, c] = one_euro_bidireccional(seg[i0:i1, c], fps)
            for c in (2, 3):
                seg[i0:i1, c] = gauss_1d(seg[i0:i1, c], 0.25 * fps)
        cajas[a:b] = seg
    return cajas, valido


# ---------------------------------------------------------------------------------------------- cortes de plano
class _Cortes:
    """Detector de cortes de plano: diferencia de miniaturas 48×27 en gris + histograma de color por cuadro.

    - Corte seco: un pico AISLADO (>= 2.5× sus vecinos y muy sobre la mediana local). Atrapa también los cortes
      entre planos casi iguales (jump cuts) y no confunde un paneo (diferencia sostenida).
    - Transición rápida (whip, barrido, fundido corto <= 0.6 s): ráfaga de cuadros con diferencia alta cuyo antes y
      después tienen histogramas de color distintos (otro plano); el corte va al cuadro más movido de la ráfaga."""

    def __init__(self):
        self.prev = None
        self.d: list[float] = []
        self.hist: list[np.ndarray] = []

    def paso(self, bgr: np.ndarray) -> float:
        """Un cuadro BGR (de cualquier tamaño; conviene uno chico). Devuelve la diferencia con el anterior (0..1)."""
        import cv2
        p = cv2.resize(bgr, (64, 36), interpolation=cv2.INTER_AREA)
        m = cv2.resize(cv2.cvtColor(p, cv2.COLOR_BGR2GRAY), (48, 27), interpolation=cv2.INTER_AREA)
        m = m.astype(np.float32) / 255.0
        d = 0.0 if self.prev is None else float(np.abs(m - self.prev).mean())
        self.prev = m
        self.d.append(d)
        hsv = cv2.cvtColor(p, cv2.COLOR_BGR2HSV)
        h = cv2.calcHist([hsv], [0, 1], None, [16, 8], [0, 180, 0, 256]).astype(np.float32)
        self.hist.append(h / max(1.0, float(h.sum())))
        return d

    @staticmethod
    def decidir(d: list[float], fps: float, hist: list | None = None) -> list[int]:
        """Cuadros donde empieza un plano nuevo."""
        import cv2
        d = np.asarray(d, dtype=np.float64)
        n = len(d)
        out: set[int] = set()
        w = max(3, int(round(0.4 * fps)))
        for i in range(1, n):
            vec = max(d[i - 1] if i > 1 else 0.0, d[i + 1] if i + 1 < n else 0.0)
            loc = np.concatenate([d[max(1, i - w):i], d[i + 1:i + 1 + w]])
            base = float(np.median(loc)) if len(loc) else 0.0
            if d[i] > 0.04 and d[i] > 2.5 * vec and d[i] > 5.0 * base + 0.015:
                out.add(i)
        if hist is not None and len(hist) == n:
            i = 1
            lmax = int(round(0.6 * fps))
            while i < n:
                if d[i] <= 0.07:
                    i += 1
                    continue
                j = i
                while j + 1 < n and (d[j + 1] > 0.07 or (j + 2 < n and d[j + 2] > 0.07)):
                    j += 1
                if 2 <= j - i + 1 <= lmax and j + 1 < n:
                    a, b = hist[max(0, i - 2)], hist[min(n - 1, j + 2)]
                    corr = float(cv2.compareHist(a, b, cv2.HISTCMP_CORREL))
                    if corr < 0.6:
                        out.add(int(i + int(np.argmax(d[i:j + 1]))))
                i = j + 1
        res: list[int] = []
        for c in sorted(out):
            if not res or c - res[-1] > 0.3 * fps:
                res.append(c)
        return res


# ---------------------------------------------------------------------------------------------- sujeto: cara
def _iou(a, b) -> float:
    ax0, ay0, ax1, ay1 = a[0] - a[2] / 2, a[1] - a[3] / 2, a[0] + a[2] / 2, a[1] + a[3] / 2
    bx0, by0, bx1, by1 = b[0] - b[2] / 2, b[1] - b[3] / 2, b[0] + b[2] / 2, b[1] + b[3] / 2
    iw, ih = max(0.0, min(ax1, bx1) - max(ax0, bx0)), max(0.0, min(ay1, by1) - max(ay0, by0))
    inter = iw * ih
    u = a[2] * a[3] + b[2] * b[3] - inter
    return inter / u if u > 0 else 0.0


def seguir_caras(frames, fps: float, detectar, k_det: int = 3) -> dict:
    """Bucle de seguimiento sobre un iterable de cuadros BGR (mismo tamaño). `detectar(bgr)` → [[cx,cy,w,h,score,
    mira]]. Devuelve arreglos crudos: cajas N×4 (cx,cy,w,h), conf, mira, otras (lista por cuadro) y cortes."""
    import cv2
    cajas, conf, mira, otras = [], [], [], []
    det_cortes = _Cortes()
    caja = None           # [cx, cy, w, h] actual
    c_conf, c_mira = 0.0, 0.0
    pts, prev_g = None, None
    ult_otras: list = []
    ult_completo = -10 ** 9
    lk = dict(winSize=(15, 15), maxLevel=2, criteria=(cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 20, 0.03))
    for i, bgr in enumerate(frames):
        h0, w0 = bgr.shape[:2]
        mitad = cv2.resize(bgr, (max(16, w0 // 2), max(16, h0 // 2)), interpolation=cv2.INTER_AREA)
        g = cv2.cvtColor(mitad, cv2.COLOR_BGR2GRAY)            # flujo óptico a media resolución (4× más barato)
        h, w = g.shape
        d = det_cortes.paso(cv2.resize(mitad, (max(16, w // 2), max(16, h // 2)), interpolation=cv2.INTER_AREA))
        corte = d > 0.09
        perdido = False
        if caja is not None and not corte and prev_g is not None and pts is not None and len(pts) >= 4:
            nuevos, st, _err = cv2.calcOpticalFlowPyrLK(prev_g, g, pts, None, **lk)
            ok = st.reshape(-1) == 1
            if ok.sum() >= 4:
                desp = np.median((nuevos[ok] - pts[ok]).reshape(-1, 2), axis=0)
                caja = [caja[0] + float(desp[0]) / w, caja[1] + float(desp[1]) / h, caja[2], caja[3]]
                pts = nuevos[ok].reshape(-1, 1, 2)
                c_conf *= 0.97
            else:
                perdido = True
        elif caja is not None and (corte or pts is None or len(pts) < 4):
            perdido = True
        if i % k_det == 0 or corte or perdido:     # sin cara no se detecta en cada cuadro: cada k (o tras un corte)
            dets = detectar(bgr)
            if not dets and caja is None and hasattr(detectar, "completo") and i - ult_completo >= fps:
                dets = detectar.completo(bgr)        # caras chicas: una vez por segundo a la resolución de análisis
                ult_completo = i
            elegido = None
            if dets:
                if caja is not None and not corte:
                    mejor = max(dets, key=lambda c: _iou(c, caja))
                    elegido = mejor if _iou(mejor, caja) > 0.15 else None
                if elegido is None and (caja is None or corte or perdido):
                    elegido = dets[0]                # la más grande
            if elegido is not None:
                caja = [elegido[0], elegido[1], elegido[2], elegido[3]]
                c_conf, c_mira = float(elegido[4]), float(elegido[5])
                ult_otras = [[round(c[0] - c[2] / 2, 4), round(c[1] - c[3] / 2, 4), round(c[2], 4), round(c[3], 4)]
                             for c in dets if c is not elegido and c[4] >= 0.7]
                x0 = int(max(0, (caja[0] - caja[2] / 2) * w))
                y0 = int(max(0, (caja[1] - caja[3] / 2) * h))
                x1 = int(min(w, (caja[0] + caja[2] / 2) * w))
                y1 = int(min(h, (caja[1] + caja[3] / 2) * h))
                pts = None
                if x1 - x0 > 6 and y1 - y0 > 6:
                    p = cv2.goodFeaturesToTrack(g[y0:y1, x0:x1], 40, 0.01, 3)
                    if p is not None:
                        pts = (p.reshape(-1, 2) + np.array([x0, y0], np.float32)).reshape(-1, 1, 2)
            elif corte or perdido:
                caja, pts, ult_otras = None, None, []
        if caja is not None and c_conf < 0.15:      # ~2 s siguiendo solo con flujo y sin confirmar: se suelta
            caja, pts, ult_otras = None, None, []
        prev_g = g
        if caja is not None and not (0 <= caja[0] <= 1 and 0 <= caja[1] <= 1):
            caja, pts = None, None
        cajas.append(caja if caja is not None else [np.nan] * 4)
        conf.append(c_conf if caja is not None else 0.0)
        mira.append(c_mira if caja is not None else 0.0)
        otras.append(list(ult_otras) if caja is not None else [])
    return {"cajas": np.array(cajas, np.float64).reshape(-1, 4), "conf": np.array(conf), "mira": np.array(mira),
            "otras": otras, "cortes": _Cortes.decidir(det_cortes.d, fps, det_cortes.hist)}


# ---------------------------------------------------------------------------------------------- sujeto: movimiento
def saliencia(gris: np.ndarray) -> np.ndarray:
    """Saliencia por residuo espectral (Hou y Zhang, 2007) sobre una miniatura en gris: mapa 0..1 del mismo tamaño."""
    import cv2
    f = np.fft.fft2(gris.astype(np.float32) / 255.0)
    amp = np.log(np.abs(f) + 1e-6)
    res = amp - cv2.blur(amp.astype(np.float32), (3, 3))
    s = np.abs(np.fft.ifft2(np.exp(res + 1j * np.angle(f)))) ** 2
    s = cv2.GaussianBlur(s.astype(np.float32), (0, 0), 2.5)
    m = float(s.max())
    return s / m if m > 0 else s


def _caja_principal(mapa: np.ndarray, prev_caja) -> tuple[list[float] | None, float]:
    """Componente con más masa del mapa umbralizado a la mitad del máximo (con preferencia por la anterior, para no
    saltar entre dos cosas). Devuelve ([cx, cy, w, h] normalizado, masa)."""
    import cv2
    mx = float(mapa.max())
    if mx <= 0:
        return None, 0.0
    hh, ww = mapa.shape
    b = (mapa >= 0.5 * mx).astype(np.uint8)
    n, lab, st, _c = cv2.connectedComponentsWithStats(b, 8)
    mejor, mejor_v = None, -1.0
    for k in range(1, n):
        m = lab == k
        masa = float(mapa[m].sum())
        x, y, w, h = (int(v) for v in st[k, :4])
        caja = [(x + w / 2) / ww, (y + h / 2) / hh, w / ww, h / hh]
        cerca = prev_caja is not None and (
            abs(caja[0] - prev_caja[0]) < 0.5 * max(caja[2], prev_caja[2]) + 0.05
            and abs(caja[1] - prev_caja[1]) < 0.5 * max(caja[3], prev_caja[3]) + 0.05)
        if cerca:
            masa *= 1.5                                       # histéresis: seguir con lo mismo
        if masa > mejor_v:
            ys, xs = np.nonzero(m)
            pesos = mapa[m]
            cx = float((xs * pesos).sum() / pesos.sum() + 0.5) / ww
            cy = float((ys * pesos).sum() / pesos.sum() + 0.5) / hh
            mejor, mejor_v = [cx, cy, max(caja[2], 0.04), max(caja[3], 0.04)], masa
    return mejor, mejor_v


def seguir_movimiento(frames, fps: float) -> dict:
    """«Lo que pasa» en metraje sin caras (producto, pantalla, gráficos): actividad entre cuadros acumulada con
    memoria de ~0.6 s, más saliencia espectral como respaldo cuando nada se mueve. Se toma la región más fuerte (no el
    promedio entre dos cosas) con histéresis."""
    import cv2
    cajas, conf, perfiles = [], [], []
    det_cortes = _Cortes()
    acc, prev, sal = None, None, None
    prev_caja = None
    dec = math.exp(-1.0 / (0.6 * fps))
    cada_sal = max(1, int(round(fps / 2)))
    for i, bgr in enumerate(frames):
        h, w = bgr.shape[:2]
        peq = cv2.resize(bgr, (160, max(8, int(round(160 * h / w)))), interpolation=cv2.INTER_AREA)
        det_cortes.paso(peq)
        s = cv2.cvtColor(peq, cv2.COLOR_BGR2GRAY).astype(np.float32)
        if prev is None or s.shape != prev.shape:
            act = np.zeros_like(s)
        else:
            act = cv2.GaussianBlur(np.abs(s - prev), (0, 0), 2.0)
            act[act < 4.0] = 0.0
        prev = s
        acc = act if acc is None else acc * dec + act
        if sal is None or i % cada_sal == 0:
            sal = saliencia(s)
        tot = float(acc.sum())
        peso_act = min(1.0, tot / 3000.0)
        mapa = acc / max(1e-6, float(acc.max())) * peso_act + 0.25 * sal * (1 - 0.6 * peso_act)
        caja, _masa = _caja_principal(mapa, prev_caja)
        prev_caja = caja
        perfiles.append(_perfiles(mapa))
        cajas.append(caja if caja is not None else [np.nan] * 4)
        conf.append(round(0.3 + 0.7 * peso_act, 3) if caja is not None else 0.0)
    return {"cajas": np.array(cajas, np.float64).reshape(-1, 4), "conf": np.array(conf),
            "mira": np.zeros(len(conf)), "otras": [[] for _ in conf], "perfiles": perfiles,
            "cortes": _Cortes.decidir(det_cortes.d, fps, det_cortes.hist)}


BINS_X, BINS_Y = 40, 24


def _perfiles(mapa: np.ndarray) -> list:
    """Perfiles de interés del cuadro (suma del mapa por columnas y por filas) en 40 y 24 casillas, enteros 0..255.
    Con ellos la cámara elige la ventana (del ancho que pida la salida) que contiene más interés."""
    import cv2
    px = mapa.sum(axis=0).astype(np.float32)[None, :]
    py = mapa.sum(axis=1).astype(np.float32)[:, None]
    px = cv2.resize(px, (BINS_X, 1), interpolation=cv2.INTER_AREA).reshape(-1)
    py = cv2.resize(py, (1, BINS_Y), interpolation=cv2.INTER_AREA).reshape(-1)
    out = []
    for v in (px, py):
        m = float(v.max())
        out.append([int(round(255 * float(x) / m)) if m > 0 else 0 for x in v])
    return out


# ---------------------------------------------------------------------------------------------- sujeto: cursor
def seguir_cursor(frames_gris, fps: float, n_total: int) -> dict:
    """Posición del cursor por cuadro (interpolada; se queda donde se detuvo) y clics como acciones."""
    from videostudio.analysis.etapas import cursor as _cursor
    cuenta = [0]

    def _contar():
        for f in frames_gris:
            cuenta[0] += 1
            yield f

    r = _cursor.detectar(_contar(), fps)
    pts = sorted((p[0], p[1], p[2]) for m in r.get("movimientos", []) for p in m[2])
    n = max(n_total, cuenta[0])
    cajas = np.full((n, 4), np.nan)
    conf = np.zeros(n)
    if pts:
        ts = np.array([p[0] for p in pts])
        xs = np.array([p[1] for p in pts])
        ys = np.array([p[2] for p in pts])
        tt = np.arange(n) / fps
        x = np.interp(tt, ts, xs)
        y = np.interp(tt, ts, ys)
        ok = tt >= ts[0] - 1e-6
        cajas[ok] = np.stack([x[ok], y[ok], np.full(ok.sum(), 0.03), np.full(ok.sum(), 0.05)], 1)
        conf[ok] = 0.8
    clics = [{"t": float(c["t"]), "tipo": "click",
              "caja": [max(0.0, c["x"] - 0.04), max(0.0, c["y"] - 0.05), 0.08, 0.10]} for c in r.get("clics", [])]
    return {"cajas": cajas, "conf": conf, "mira": np.zeros(n), "otras": [[] for _ in range(n)], "cortes": [],
            "acciones": clics}


# ---------------------------------------------------------------------------------------------- acciones (A2)
def leer_eventos(ruta_video: str) -> list[dict]:
    """Eventos de A2 junto al video (`X.mp4` → `X.eventos.json`); [] si no hay. El campo `texto` se descarta (dato
    no confiable que la cámara no necesita)."""
    r = ruta_video if ruta_video.endswith(".eventos.json") else os.path.splitext(ruta_video)[0] + ".eventos.json"
    try:
        with open(r, encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        return []
    out = []
    for e in d if isinstance(d, list) else []:
        try:
            caja = [float(v) for v in e["caja"]][:4]
            if len(caja) == 4:
                out.append({"t": float(e["t"]), "tipo": str(e.get("tipo", ""))[:20], "caja": caja})
        except (KeyError, TypeError, ValueError):
            continue
    return sorted(out, key=lambda e: e["t"])


def normalizar_eventos(eventos: list[dict], ancho: int, alto: int) -> list[dict]:
    """Eventos de A2 (caja en px del video) → caja normalizada 0..1 (recortada al cuadro)."""
    out = []
    for e in eventos or []:
        try:
            x, y, w, h = (float(v) for v in e["caja"][:4])
        except (KeyError, TypeError, ValueError):
            continue
        if max(x + w, y + h) > 1.5:          # px → normalizado
            x, w = x / ancho, w / ancho
            y, h = y / alto, h / alto
        x0, y0 = max(0.0, x), max(0.0, y)
        x1, y1 = min(1.0, x + w), min(1.0, y + h)
        if x1 - x0 <= 0 or y1 - y0 <= 0:
            continue
        out.append({"t": float(e["t"]), "tipo": str(e.get("tipo", ""))[:20],
                    "caja": [round(x0, 5), round(y0, 5), round(x1 - x0, 5), round(y1 - y0, 5)]})
    return sorted(out, key=lambda e: e["t"])


def _hay_caras(ruta: str, ss: float, dur: float, aw: int, ah: int, det) -> bool:
    """Muestreo de 2 cuadros por segundo (máx. 24): True si hay cara en >= 25 % de ellos."""
    fps_m = min(2.0, 24.0 / max(0.5, dur))
    n = hits = 0
    for bgr in cuadros(ruta, ss, dur, fps_m, aw, ah):
        n += 1
        hits += bool(det(bgr) or (hasattr(det, "completo") and det.completo(bgr)))
    return n > 0 and hits / n >= 0.25


# ---------------------------------------------------------------------------------------------- API
def _id_archivo(ruta: str) -> list:
    try:
        st = os.stat(ruta)
        return [os.path.normcase(os.path.abspath(ruta)), st.st_size, st.st_mtime_ns]
    except OSError:
        return [ruta, None, None]


def huella_pista(p: dict) -> str:
    """sha256 corto del contenido de una pista (para claves de caché)."""
    s = json.dumps(p, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:16]


def _ruta_efectiva(ruta: str) -> str:
    try:  # el proxy de ingesta (N) si ya existe: la pista ve lo mismo que el compositor
        from videostudio.cuadro import ingesta
        r = ingesta.ruta_efectiva(ruta)
        return r if isinstance(r, str) and os.path.isfile(r) else ruta
    except Exception:  # noqa: BLE001
        return ruta


def pista(ruta: str, ss: float, dur_src: float, fps: float, cache_dir: str, *, sujeto: str = "cara",
          detector=None, k_det: int | None = None, progreso=None) -> dict:
    """Pista del sujeto en la fuente (ver docstring del módulo). `detector` permite inyectar un detector de caras
    (pruebas). Nunca lanza por falta de caras: devuelve cuadros con `caja: null`."""
    ruta = _ruta_efectiva(ruta)
    fps = float(fps)
    ss, dur_src = float(ss), float(dur_src)
    k_det = int(k_det or max(1, int(round(fps / 6.0))))      # ~6 detecciones/s; el flujo óptico cubre el resto
    clave = hashlib.sha256(json.dumps([VERSION, _id_archivo(ruta), round(ss, 6), round(dur_src, 6), fps, sujeto,
                                       k_det, detector is None], ensure_ascii=False).encode("utf-8")).hexdigest()[:20]
    ruta_cache = os.path.join(cache_dir, "camara", f"pista_{clave}.json") if cache_dir else ""
    if ruta_cache and os.path.isfile(ruta_cache):
        try:
            with open(ruta_cache, encoding="utf-8") as fh:
                return json.load(fh)
        except (OSError, ValueError):
            pass
    t0 = time.perf_counter()
    W0, H0 = medidas(ruta)
    n_total = int(math.floor(dur_src * fps + 1e-6))
    base = {"formato": FORMATO, "version": VERSION, "ruta": ruta, "ss": round(ss, 6), "dur": round(dur_src, 6),
            "fps": fps, "sujeto": sujeto, "ancho": W0, "alto": H0}
    if sujeto == "acciones":
        ev = normalizar_eventos(leer_eventos(ruta), W0, H0)
        ev = [dict(e, t=round(e["t"] - ss, 4)) for e in ev if ss - 1.0 <= e["t"] <= ss + dur_src + 1.0]
        res = dict(base, cuadros=[], cortes=[], acciones=ev, metodo="eventos_a2")
    else:
        aw, ah = _tam_analisis(W0, H0)
        if sujeto == "cursor":
            cw = min(640, aw)
            chh = max(16, int(round(cw * H0 / W0 / 2)) * 2)
            fps_c = min(fps, 10.0)
            r = seguir_cursor(cuadros(ruta, ss, dur_src, fps_c, cw, chh, gris=True), fps_c, 0)
            # de fps_c a fps
            tt = np.arange(n_total) / fps
            idx = np.clip(np.round(tt * fps_c).astype(int), 0, max(0, len(r["cajas"]) - 1))
            r = {"cajas": r["cajas"][idx] if len(r["cajas"]) else np.full((n_total, 4), np.nan),
                 "conf": r["conf"][idx] if len(r["conf"]) else np.zeros(n_total),
                 "mira": np.zeros(n_total), "otras": [[] for _ in range(n_total)], "cortes": [],
                 "acciones": r["acciones"]}
            metodo = "cursor"
        else:
            det = detector
            usar_cara = sujeto in ("cara", "auto")
            if usar_cara and det is None:
                det = DetectorCaras()
            if usar_cara and sujeto == "auto" and not _hay_caras(ruta, ss, dur_src, aw, ah, det):
                usar_cara = False                    # muestreo rápido: sin caras en >= 25 % → «lo que se mueve»
            if usar_cara:
                r = seguir_caras(cuadros(ruta, ss, dur_src, fps, aw, ah), fps, det, k_det)
                metodo = f"{getattr(det, 'metodo', 'inyectado')}+flujo"
            else:
                r = seguir_movimiento(cuadros(ruta, ss, dur_src, fps, aw, ah), fps)
                metodo = "movimiento"
        cajas = r["cajas"]
        valido = np.isfinite(cajas[:, 0])
        cajas = np.where(np.isfinite(cajas), cajas, 0.0)
        cajas, valido = postprocesar(cajas, valido, r["cortes"], fps)
        lista = []
        for i in range(len(cajas)):
            if valido[i]:
                cx, cy, w, h = cajas[i]
                c = {"n": i, "caja": [round(cx - w / 2, 5), round(cy - h / 2, 5), round(w, 5), round(h, 5)],
                     "conf": round(float(r["conf"][i]), 3)}
                if abs(float(r["mira"][i])) > 1e-6:
                    c["mira"] = round(float(r["mira"][i]), 3)
                if r["otras"][i]:
                    c["otras"] = r["otras"][i]
                if r.get("perfiles"):
                    c["perfil"] = r["perfiles"][i]
            else:
                c = {"n": i, "caja": None, "conf": 0.0}
            lista.append(c)
        res = dict(base, cuadros=lista, cortes=list(r["cortes"]), metodo=metodo)
        if r.get("acciones"):
            res["acciones"] = r["acciones"]
    res["tiempo_s"] = round(time.perf_counter() - t0, 3)
    if ruta_cache:
        _escribir_json(ruta_cache, res)
    if progreso:
        try:
            progreso(1.0)
        except Exception:  # noqa: BLE001
            pass
    return res
