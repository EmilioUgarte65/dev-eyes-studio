# -*- coding: utf-8 -*-
"""Medidas de imagen del crítico: movimiento de cámara, eventos visuales, parpadeo, negro inicial y quietud.

Todo sale de cuadros chicos en gris decodificados UNA vez con ffmpeg (10 c/s a 128 px de ancho para el movimiento;
luma media a los fps del video, 48 px de ancho, para parpadeo y negro). Sin red ni tokens.

    from videostudio.critico import medir
    m = medir.analizar("salidas/preview.mp4")
    m["energia"]       # {"eventos_s", "camara_frac", "camara_media", "local_media", "variedad", "indice", "plano"}
    m["parpadeo"]      # [{"t0", "t1", "alternancias"}]
    m["negro_inicial"] # segundos de negro al principio (0.0 si el cuadro 0 ya tiene imagen)

La métrica «plano» (docs/critico.md §4) junta cuatro cosas medidas, no lo que el plan dice que hay:
  * cámara: fracción del tiempo con movimiento de cámara visible (traslación/zoom/giro ajustados al flujo óptico);
  * movimiento local: flujo que NO explica la cámara (personas, objetos y gráficos que se mueven);
  * eventos por segundo: picos de cambio entre cuadros (cortes, golpes, títulos que entran, flashes);
  * variedad: cuánto cambia la imagen en 1 s.
"""
from __future__ import annotations

import math
import os

# ====================================================================== umbrales (calibrados el 9-nov-2026, docs/critico.md §4)
FPS_MOV = 10                 # cuadros por segundo para el movimiento
ANCHO_MOV = 128              # px de ancho para el movimiento
ANCHO_LUMA = 48              # px de ancho para la luma por cuadro (parpadeo, negro)
CAMARA_MIN_PX = 0.35         # px por cuadro (a 128 px, 10 c/s) para contar «la cámara se mueve»
EVENTO_MIN = 6.0             # cambio medio entre cuadros (0-255) mínimo de un pico
EVENTO_FACTOR = 2.5          # ... y al menos 2.5 veces la mediana de alrededor (±1 s)
NEGRO_LUMA = 20.0            # luma media (0-255) por debajo: cuadro negro
PARPADEO_SALTO = 10.0        # salto de luma media entre cuadros que cuenta para el parpadeo
PARPADEO_ALTERNANCIAS = 4    # subidas y bajadas alternadas dentro de PARPADEO_VENTANA_S para llamarlo parpadeo
PARPADEO_VENTANA_S = 0.5
QUIETO_MAD = 1.2             # cambio medio entre cuadros por debajo: imagen quieta


def _ff():
    from videostudio.engine import ffmpeg as ff
    return ff


def _correr(cmd: list, timeout: float = 900):
    from videostudio.engine import procesos
    return procesos.correr([str(c) for c in cmd], timeout=timeout)


_INFO: dict = {}


def info_video(ruta: str) -> dict:
    """{W, H, fps, dur, n} del primer video de `ruta` (memorizado por ruta + tamaño + fecha: un solo ffprobe)."""
    from videostudio.engine import qa
    try:
        st = os.stat(ruta)
        clave = (os.path.abspath(ruta), st.st_size, st.st_mtime_ns)
    except OSError:
        clave = None
    if clave in _INFO:
        return dict(_INFO[clave])
    info = qa._probe(ruta)
    v = qa._stream(info, "video") or {}
    fps = qa._fps(v) or 30.0
    dur = qa._duracion(info) or 0.0
    n = int(v.get("nb_frames") or 0) or int(round(dur * fps))
    out = {"W": int(v.get("width") or 0), "H": int(v.get("height") or 0), "fps": fps, "dur": dur, "n": n}
    if clave and len(_INFO) < 64:
        _INFO[clave] = out
    return dict(out)


def leer_gris(ruta: str, *, fps: float | None = FPS_MOV, ancho: int = ANCHO_MOV, desde: float = 0.0,
              dur: float | None = None):
    """Cuadros en gris (uint8 T×h×w) a `fps` (None = todos) y `ancho` px. → (cuadros, fps_real)."""
    import numpy as np
    inf = info_video(ruta)
    W, H = max(1, inf["W"]), max(1, inf["H"])
    h = max(2, int(round(ancho * H / W / 2)) * 2)
    vf = (f"fps={fps}," if fps else "") + f"scale={ancho}:{h}:flags=area,format=gray"
    cmd = [_ff().FFMPEG, "-hide_banner", "-nostdin", "-v", "error"]
    if desde > 0:
        cmd += ["-ss", f"{desde:.3f}"]
    cmd += ["-i", ruta]
    if dur:
        cmd += ["-t", f"{dur:.3f}"]
    cmd += ["-an", "-sn", "-vf", vf, "-f", "rawvideo", "-pix_fmt", "gray", "-"]
    p = _correr(cmd)
    datos = p.stdout or b""
    tam = ancho * h
    k = len(datos) // tam
    cuadros = np.frombuffer(datos[:k * tam], dtype=np.uint8).reshape(k, h, ancho) if k else np.zeros((0, h, ancho), np.uint8)
    return cuadros, float(fps or inf["fps"])


# ====================================================================== movimiento
def _ajuste_camara(flujo, xs, ys):
    """Ajusta flujo ≈ [s·x − r·y + tx, r·x + s·y + ty] (similaridad pequeña) por mínimos cuadrados.
    → (tx, ty, s, r, residuo_medio)."""
    import numpy as np
    fx = flujo[..., 0].ravel()
    fy = flujo[..., 1].ravel()
    x, y = xs.ravel(), ys.ravel()
    n = len(fx)
    A = np.zeros((2 * n, 4), np.float64)
    A[:n, 0], A[:n, 1], A[:n, 2] = x, -y, 1.0
    A[n:, 0], A[n:, 1], A[n:, 3] = y, x, 1.0
    b = np.concatenate([fx, fy]).astype(np.float64)
    sol, *_ = np.linalg.lstsq(A, b, rcond=None)
    s, r, tx, ty = (float(v) for v in sol)
    res = b - A @ sol
    resid = float(np.mean(np.hypot(res[:n], res[n:])))
    return tx, ty, s, r, resid


def movimiento(cuadros) -> dict:
    """Por cada par de cuadros consecutivos: cambio medio (mad), movimiento de cámara en px por cuadro (cam) y
    movimiento local que la cámara no explica (local). → {mad, cam, local, tx, ty, zoom} (arreglos numpy)."""
    import numpy as np
    import cv2
    T = len(cuadros)
    out = {k: np.zeros(max(0, T - 1)) for k in ("mad", "cam", "local", "tx", "ty", "zoom")}
    if T < 2:
        return out
    h, w = cuadros.shape[1:]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    xs, ys = xx - (w - 1) / 2, yy - (h - 1) / 2
    radio = math.hypot(w / 2, h / 2)
    paso = 2   # el ajuste usa 1 de cada 2 px (4× menos cuentas, mismo resultado a esta escala)
    xs2, ys2 = xs[::paso, ::paso], ys[::paso, ::paso]
    hilos = cv2.getNumThreads()
    cv2.setNumThreads(1)       # a 128 px un hilo rinde igual (medido) y no estorba en la máquina compartida
    try:
        _flujos(cuadros, out, xs2, ys2, radio, paso)
    finally:
        cv2.setNumThreads(hilos)
    return out


def _flujos(cuadros, out, xs2, ys2, radio, paso):
    import numpy as np
    import cv2
    T = len(cuadros)
    for i in range(1, T):
        a, b = cuadros[i - 1], cuadros[i]
        out["mad"][i - 1] = float(np.mean(cv2.absdiff(a, b)))
        if out["mad"][i - 1] < 0.15:
            continue   # idénticos: ni cámara ni movimiento local
        f = cv2.calcOpticalFlowFarneback(a, b, None, 0.5, 3, 13, 3, 5, 1.1, 0)
        tx, ty, s, r, resid = _ajuste_camara(f[::paso, ::paso], xs2, ys2)
        out["tx"][i - 1], out["ty"][i - 1], out["zoom"][i - 1] = tx, ty, s
        out["cam"][i - 1] = math.hypot(tx, ty) + (abs(s) + abs(r)) * radio * 0.5
        out["local"][i - 1] = resid


def eventos(mad, fps: float) -> list[float]:
    """Tiempos (s) de los picos de cambio: cortes, golpes, títulos que entran, flashes."""
    import numpy as np
    m = np.asarray(mad, float)
    n = len(m)
    if n == 0:
        return []
    w = max(1, int(round(fps)))
    out, ultimo = [], -1e9
    for i in range(n):
        ref = float(np.median(m[max(0, i - w):min(n, i + w + 1)]))
        if m[i] >= EVENTO_MIN and m[i] >= EVENTO_FACTOR * max(ref, 0.8):
            t = (i + 1) / fps
            if t - ultimo >= 0.25:       # un mismo golpe que dura 2 cuadros cuenta una vez
                out.append(round(t, 2))
                ultimo = t
    return out


def energia(mov: dict, fps: float, dur: float) -> dict:
    """Resumen de «qué tan movido» es el video (métrica «plano»). → {eventos_s, camara_frac, camara_media,
    local_media, variedad, indice (0-10), plano (bool), eventos}."""
    import numpy as np
    mad, cam, loc = mov["mad"], mov["cam"], mov["local"]
    dur = max(dur, len(mad) / fps, 1e-6)
    ev = eventos(mad, fps)
    cortes = set()
    for t in ev:   # en un corte el ajuste de cámara da basura: no cuenta como movimiento de cámara
        cortes.add(int(round(t * fps)) - 1)
    mask = np.ones(len(cam), bool)
    for c in cortes:
        if 0 <= c < len(mask):
            mask[c] = False
    camv = cam[mask] if mask.any() else cam
    locv = loc[mask] if mask.any() else loc
    cam_frac = float(np.mean(camv > CAMARA_MIN_PX)) if len(camv) else 0.0
    cam_media = float(np.mean(np.minimum(camv, 8.0))) if len(camv) else 0.0
    loc_media = float(np.mean(np.minimum(locv, 4.0))) if len(locv) else 0.0
    # variedad: cambio medio en 1 s (cuánto se transforma la imagen), con tope para que un flash no domine
    var = float(np.mean(np.minimum(mad, 25.0))) * fps / 10.0 if len(mad) else 0.0
    ev_s = len(ev) / dur
    # índice 0-10: cada componente aporta hasta su tope. Calibrado el 9-nov-2026 (docs/critico.md §4): tráiler v6 9.8,
    # persecución v3 9.7, entrevista v2.1 7.1, entrevista v1 («prodúcelo mucho más») 5.6, teaser Excalidraw 3.9
    indice = (3.0 * min(1.0, cam_frac / 0.8) + 2.5 * min(1.0, loc_media / 1.5) + 2.0 * min(1.0, ev_s / 0.8)
              + 2.5 * min(1.0, var / 12.0))
    return {"eventos_s": round(ev_s, 3), "camara_frac": round(cam_frac, 3), "camara_media": round(cam_media, 3),
            "local_media": round(loc_media, 3), "variedad": round(var, 3), "indice": round(indice, 2),
            "plano": None, "eventos": ev}


# ====================================================================== luma por cuadro (todos los cuadros)
def luma_por_cuadro(ruta: str):
    """Luma media (0-255) de CADA cuadro, decodificado a 48 px de ancho. → (arreglo, fps)."""
    import numpy as np
    cuadros, fps = leer_gris(ruta, fps=None, ancho=ANCHO_LUMA)
    if not len(cuadros):
        return np.zeros(0), fps
    return cuadros.reshape(len(cuadros), -1).mean(axis=1), fps


def negro_inicial(luma, fps: float) -> float:
    """Segundos de negro al inicio (0.0 si el cuadro 0 ya tiene imagen)."""
    k = 0
    while k < len(luma) and luma[k] < NEGRO_LUMA:
        k += 1
    return round(k / fps, 3)


def parpadeo(luma, fps: float, excluir: list | None = None) -> list[dict]:
    """Tramos con la luma subiendo y bajando de golpe varias veces seguidas (estrobo/parpadeo). `excluir`: lista de
    (t0, t1) donde hay un flash o pulso a propósito. → [{t0, t1, alternancias}]."""
    import numpy as np
    L = np.asarray(luma, float)
    if len(L) < 4:
        return []
    d = np.diff(L)
    saltos = [(i + 1, 1 if d[i] > 0 else -1) for i in range(len(d)) if abs(d[i]) >= PARPADEO_SALTO]
    ventana = max(2, int(round(PARPADEO_VENTANA_S * fps)))
    out = []
    i = 0
    while i < len(saltos):
        j = i
        alt = 1
        while j + 1 < len(saltos) and saltos[j + 1][0] - saltos[j][0] <= ventana // 2 + 1:
            if saltos[j + 1][1] != saltos[j][1]:
                alt += 1
            j += 1
        if alt >= PARPADEO_ALTERNANCIAS:
            t0, t1 = saltos[i][0] / fps, saltos[j][0] / fps
            if not any(a - 0.1 <= t0 and t1 <= b + 0.1 for a, b in (excluir or [])):
                out.append({"t0": round(t0, 2), "t1": round(t1, 2), "alternancias": alt})
        i = j + 1
    return out


def quietos(mad, fps: float, min_s: float = 0.7) -> list[tuple[float, float]]:
    """Tramos de al menos `min_s` sin cambio visual (mad < QUIETO_MAD). → [(t0, t1)]."""
    out, i, n = [], 0, len(mad)
    while i < n:
        if mad[i] >= QUIETO_MAD:
            i += 1
            continue
        j = i
        while j < n and mad[j] < QUIETO_MAD:
            j += 1
        if (j - i) / fps >= min_s:
            out.append((round(i / fps, 2), round(j / fps, 2)))
        i = j
    return out


def analizar(ruta: str, *, excluir_parpadeo: list | None = None, sin_final_s: float = 2.0) -> dict:
    """Todas las medidas de imagen de un MP4. La energía («plano») no cuenta los últimos `sin_final_s` s (la firma
    del logo se queda quieta a propósito). → {info, energia, negro_inicial, parpadeo_lista, quietos, fps_mov,
    fps_luma, _mov, _luma}."""
    inf = info_video(ruta)
    paso = inf["fps"] / FPS_MOV
    h = max(2, int(round(ANCHO_MOV * max(1, inf["H"]) / max(1, inf["W"]) / 2)) * 2)
    if abs(paso - round(paso)) < 1e-3 and round(paso) >= 1 and inf["n"] * ANCHO_MOV * h < 160e6:
        # una sola decodificación (30 fps → 1 de cada 3 para el movimiento; todos para la luma)
        todos, fps_l = leer_gris(ruta, fps=None, ancho=ANCHO_MOV)
        cuadros, fps = todos[::int(round(paso))], float(FPS_MOV)
        luma = todos.reshape(len(todos), -1).mean(axis=1) if len(todos) else todos.reshape(0)
        del todos
    else:
        cuadros, fps = leer_gris(ruta)
        luma, fps_l = None, None
    mov = movimiento(cuadros)
    n = len(mov["mad"])
    corte = n
    if inf["dur"] > sin_final_s + 3:
        corte = max(2, min(n, int((inf["dur"] - sin_final_s) * fps)))
    en = energia({k: v[:corte] for k, v in mov.items()}, fps, corte / fps)
    if luma is None:
        luma, fps_l = luma_por_cuadro(ruta)
    return {"info": inf, "energia": en, "negro_inicial": negro_inicial(luma, fps_l),
            "parpadeo_lista": parpadeo(luma, fps_l, excluir_parpadeo), "quietos": quietos(mov["mad"], fps),
            "fps_mov": fps, "fps_luma": fps_l, "_mov": mov, "_luma": luma}
