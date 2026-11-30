# -*- coding: utf-8 -*-
"""Calidad de salida (QA): medir y corregir el audio, hoja de contacto y revisión automática del MP4 terminado.

Nace de lo que falló al entregar nuestros videos de referencia (9-nov-2026, docs/calidad.md):
  * un final salió en **yuvj420p** (rango completo) y el reproductor de Windows no lo abrió;
  * se pidió -14 LUFS y se midió -15.3 / -15.5 (nadie medía después del render);
  * un hueco de -28 dB a media frase solo se encontró midiendo el RMS cada 50 ms;
  * piezas de 60 fps a 37 Mb/s, demasiado pesadas para mandar por WhatsApp.

    from videostudio.engine import qa
    r = qa.revisar("proyectos/X/salidas/final.mp4", "proyectos/X", tipo="teaser")
    print(qa.resumen_texto(r))                     # 3-8 líneas en español para el chat
    qa.corregir_audio("proyectos/X/salidas/final.mp4")   # -14 LUFS y pico <= -1 dBTP, el video NO se recodifica
    qa.copia_whatsapp("proyectos/X/salidas/final.mp4")   # final.whatsapp.mp4: <= 16 MB, 30 fps, AAC 128k
    qa.hoja_contacto("final.mp4", "final_hoja.jpg", n=12)

`revisar` escribe `<proyecto>/salidas/<nombre>.qa.json` y `<proyecto>/ia/revision/<nombre>_hoja.jpg` y devuelve
{ok, archivo, problemas: [{codigo, gravedad, mensaje, sugerencia}], medidas, hoja, qa_json}. `ok` es False solo si
hay problemas de gravedad «error» (lo que impide entregar); «aviso» = conviene revisarlo; «info» = dato útil.
Sin red y sin tokens: solo ffmpeg/ffprobe, numpy y Pillow.
"""
from __future__ import annotations

import json
import math
import os
import re
import subprocess

# ====================================================================== umbrales (docs/calidad.md §2)
OBJETIVO_LUFS = -14.0       # redes (YouTube, Instagram, TikTok, WhatsApp)
TOLERANCIA_LU = 1.0         # ±1 LU del objetivo
LU_GRAVE = 2.0              # a más de 2 LU del objetivo: error (se nota entre piezas)
PICO_DBTP = -1.0            # pico verdadero máximo (las plataformas recomprimen y saturan arriba de esto)
MARGEN_AAC_DB = 0.5         # el AAC sube el pico verdadero hasta ~0.7 dB: se limita por debajo con este margen
RECORTE_DBFS = -0.1         # pico de muestra a partir del cual el audio ya está recortado
SILENCIO_LUFS = -50.0       # integrado por debajo: "sin audio audible"
VENTANA_RMS_S = 0.05        # huecos: RMS cada 50 ms
HUECO_CAIDA_DB = 20.0       # ... que cae más de 20 dB bajo la mediana del audio de alrededor
HUECO_MIN_S = 0.15          # ... durante 150 ms o más
HUECO_ACTIVO_DB = -45.0     # ... y el audio de alrededor está activo (mediana arriba de -45 dBFS)
HUECO_ALREDEDOR_S = 1.5     # ventana antes y después del hueco para la mediana
PORTADA_NEGRA_LUMA = 28     # luma media (rango tv: negro = 16) por debajo: cuadro 0 negro
PORTADA_BORDES_MIN = 0.6    # energía de bordes media por debajo: cuadro 0 vacío (un solo color)
FIRMA_FINAL_S = 0.9         # el final debe quedarse quieto ~1-1.5 s (firma del logo); se acepta desde 0.9 s
WHATSAPP_MB = 16.0          # arriba de esto conviene la copia ligera
WHATSAPP_MBPS = 12.0        # o si la tasa total pasa de 12 Mb/s
# tipos de video con reglas propias: duración máxima por defecto, si el gancho del cuadro 0 es obligatorio (error en vez
# de aviso) y si se pide la firma final. Incluye los `tipo_video` del cuestionario (brain/cuestionario.json).
_CORTO = {"gancho": True, "firma": True}
TIPOS = {
    "teaser": {"duracion_max": 15.0, "gancho": True, "firma": True},
    "estado": {"duracion_max": 60.0, "gancho": True, "firma": True},
    "promo": _CORTO, "app": _CORTO, "anuncio": _CORTO, "reel": _CORTO, "marketing": _CORTO, "producto": _CORTO,
    "videojuego": _CORTO, "memes": _CORTO, "entretenimiento": _CORTO,
    "entrevista": {"gancho": False, "firma": False}, "tutorial": {"gancho": False, "firma": False},
    "educativo": {"gancho": False, "firma": False},
    "evento": {"gancho": False, "firma": True}, "ejecutiva": {"gancho": False, "firma": True},
}

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_NUM = r"(-?inf|-?\d+(?:\.\d+)?)"


# ====================================================================== utilidades
def _ff():
    from . import ffmpeg as ff
    return ff


def _correr(cmd: list, timeout: float = 600) -> subprocess.CompletedProcess:
    """ffmpeg/ffprobe registrado en la tarea actual (cancelable), sin ventana. stdout en bytes, stderr en texto."""
    from . import procesos
    p = procesos.correr([str(c) for c in cmd], timeout=timeout)
    err = p.stderr.decode("utf-8", "replace") if isinstance(p.stderr, bytes) else (p.stderr or "")
    return subprocess.CompletedProcess(p.args, p.returncode, p.stdout, err)


def _num(x) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isinf(v) or math.isnan(v) else v


def _r(x, n=2):
    return None if x is None else round(float(x), n)


def _escribir_json(ruta: str, datos: dict):
    os.makedirs(os.path.dirname(os.path.abspath(ruta)), exist_ok=True)
    tmp = ruta + f".tmp{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(datos, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, ruta)


def _probe(ruta: str) -> dict:
    return _ff().probe(ruta)


def _stream(info: dict, tipo: str) -> dict | None:
    return next((s for s in info.get("streams", []) if s.get("codec_type") == tipo
                 and not (s.get("disposition") or {}).get("attached_pic")), None)


def _fps(s: dict | None) -> float | None:
    if not s:
        return None
    for k in ("avg_frame_rate", "r_frame_rate"):
        v = s.get(k) or ""
        if "/" in v:
            a, b = v.split("/", 1)
            try:
                if float(b):
                    return float(a) / float(b)
            except ValueError:
                pass
    return None


def _duracion(info: dict) -> float | None:
    v = _stream(info, "video")
    for x in ((v or {}).get("duration"), (info.get("format") or {}).get("duration")):
        d = _num(x)
        if d:
            return d
    return None


# ====================================================================== audio: medición
def sonoridad(ruta: str) -> dict:
    """Sonoridad EBU R128 del primer audio de `ruta` (WAV, MP4, M4A...): una sola decodificación con
    `ebur128=peak=true` (pico verdadero x4) + `volumedetect`.
    → {lufs_i, lra, tp, umbral, max_db, mean_db}; valores None si no hay audio o es silencio (-inf)."""
    p = _correr([_ff().FFMPEG, "-hide_banner", "-nostats", "-v", "info", "-i", ruta, "-vn", "-sn", "-dn",
                 "-map", "0:a:0", "-af", "ebur128=peak=true:framelog=quiet,volumedetect", "-f", "null", "-"])
    out = dict(lufs_i=None, lra=None, tp=None, umbral=None, max_db=None, mean_db=None, hay_audio=p.returncode == 0)
    if p.returncode != 0:
        return out
    txt = p.stderr
    resumen = txt[txt.rfind("Summary:"):] if "Summary:" in txt else txt
    for clave, patron in (("lufs_i", r"I:\s*" + _NUM + r"\s*LUFS"), ("umbral", r"Threshold:\s*" + _NUM + r"\s*LUFS"),
                          ("lra", r"LRA:\s*" + _NUM + r"\s*LU\b"), ("tp", r"Peak:\s*" + _NUM + r"\s*dBFS")):
        m = re.search(patron, resumen)
        if m:
            out[clave] = _num(m.group(1))
    for clave, patron in (("max_db", r"max_volume:\s*" + _NUM + r"\s*dB"), ("mean_db", r"mean_volume:\s*" + _NUM + r"\s*dB")):
        m = re.search(patron, txt)
        if m:
            out[clave] = _num(m.group(1))
    if out["lufs_i"] is not None and out["lufs_i"] <= -69.9:   # ebur128 reporta -70.0 cuando todo es silencio
        out["lufs_i"] = None
    if out["max_db"] is not None and out["max_db"] <= -90:
        out["max_db"] = None
    return out


def rms_ventanas(ruta: str, ventana_s: float = VENTANA_RMS_S, sr: int = 16000):
    """RMS en dBFS de ventanas de `ventana_s` (mono, 16 kHz). → numpy array (vacío si no hay audio)."""
    import numpy as np
    p = _correr([_ff().FFMPEG, "-hide_banner", "-nostdin", "-v", "error", "-i", ruta, "-vn", "-map", "0:a:0",
                 "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"])
    if p.returncode != 0 or not p.stdout:
        return np.zeros(0)
    x = np.frombuffer(p.stdout, dtype="<f4").astype(np.float64)
    n = max(1, int(round(ventana_s * sr)))
    k = len(x) // n
    if k == 0:
        return np.zeros(0)
    bloques = x[:k * n].reshape(k, n)
    rms = np.sqrt(np.mean(bloques * bloques, axis=1))
    return 20 * np.log10(np.maximum(rms, 1e-7))


def huecos_audio(rms_db, paso: float = VENTANA_RMS_S, caida_db: float = HUECO_CAIDA_DB,
                 min_s: float = HUECO_MIN_S, activo_db: float = HUECO_ACTIVO_DB,
                 alrededor_s: float = HUECO_ALREDEDOR_S) -> list[dict]:
    """Huecos: tramos de ventanas cuyo RMS cae más de `caida_db` bajo la mediana del audio de alrededor durante
    `min_s` o más, con audio activo ANTES y DESPUÉS (así no cuentan la entrada ni la caída final a silencio).
    → [{t0, t1, nivel_db, alrededor_db, caida_db}]."""
    import numpy as np
    r = np.asarray(rms_db, dtype=float)
    n = len(r)
    if n < 5:
        return []
    w = max(1, int(round(alrededor_s / paso)))
    # mediana móvil centrada (ventana 2w+1, con bordes reflejados)
    pad = np.pad(r, (w, w), mode="edge")
    from numpy.lib.stride_tricks import sliding_window_view
    med = np.median(sliding_window_view(pad, 2 * w + 1), axis=1)
    cand = (r < med - caida_db) & (med > activo_db)
    min_v = max(1, int(math.ceil(min_s / paso - 1e-9)))
    out, i = [], 0
    while i < n:
        if not cand[i]:
            i += 1
            continue
        j = i
        while j < n and cand[j]:
            j += 1
        if j - i >= min_v:
            antes = r[max(0, i - w):i]
            despues = r[j:min(n, j + w)]
            if len(antes) >= 3 and len(despues) >= 3:
                ma, md = float(np.median(antes)), float(np.median(despues))
                ref = min(ma, md)
                nivel = float(np.mean(r[i:j]))
                if ma > activo_db and md > activo_db and ref - nivel > caida_db:
                    out.append(dict(t0=round(i * paso, 3), t1=round(j * paso, 3), nivel_db=round(nivel, 1),
                                    alrededor_db=round(ref, 1), caida_db=round(ref - nivel, 1)))
        i = j
    return out


def medir_audio(ruta: str) -> dict:
    """Mide el audio de `ruta`: sonoridad integrada (LUFS), LRA, pico verdadero (dBTP), volumen máximo y medio
    (volumedetect) y huecos (RMS cada 50 ms que cae > 20 dB bajo la mediana de alrededor durante >= 150 ms con audio
    activo antes y después).
    → {lufs_i, lra, tp, max_db, mean_db, huecos: [[t0, t1, nivel_db], ...], huecos_detalle, duracion, hay_audio}."""
    s = sonoridad(ruta)
    out = {k: _r(v, 2) for k, v in s.items() if k != "hay_audio"}
    out["hay_audio"] = s["hay_audio"]
    det = []
    dur = None
    if s["hay_audio"]:
        rms = rms_ventanas(ruta)
        dur = round(len(rms) * VENTANA_RMS_S, 3)
        det = huecos_audio(rms)
    out["duracion"] = dur
    out["huecos"] = [[h["t0"], h["t1"], h["nivel_db"]] for h in det]
    out["huecos_detalle"] = det
    return out


# ====================================================================== audio: corrección
def filtro_nivel(ganancia_db: float, techo_dbtp: float) -> str:
    """Ganancia lineal + limitador de pico verdadero aproximado (x4: 192 kHz) con techo `techo_dbtp`.
    No usa loudnorm: en dos pasadas cae a modo dinámico cuando el pico no cabe (por eso el motor medía -15.5)."""
    lim = min(1.0, max(0.0625, 10 ** (techo_dbtp / 20)))
    return (f"volume={ganancia_db:.3f}dB,aresample=192000,"
            f"alimiter=limit={lim:.5f}:attack=1:release=80:level=disabled:latency=1,aresample=48000")


def corregir_audio(ruta_mp4: str, objetivo_lufs: float = OBJETIVO_LUFS, pico_dbtp: float = PICO_DBTP, *,
                   salida: str | None = None, tolerancia_lu: float = TOLERANCIA_LU, kbps: int | None = None,
                   forzar: bool = False, log=None) -> dict:
    """Lleva el audio de un MP4 a `objetivo_lufs` (±tolerancia) con pico verdadero <= `pico_dbtp`, SIN recodificar el
    video (remux con -c:v copy). Dos pasadas: mide (ebur128) → ganancia lineal + limitador x4 → AAC → vuelve a medir;
    si el AAC subió el pico o el limitador se comió volumen, repite con el techo o la ganancia ajustados (máx. 4).
    `salida=None`: reemplaza el archivo (escribe a un temporal y lo valida antes). Si ya cumple, no toca nada.
    → {ok, cambio, antes, despues, ganancia_db, techo_dbtp, intentos, salida, error?}."""
    ff = _ff()
    destino = os.path.abspath(salida or ruta_mp4)
    antes = sonoridad(ruta_mp4)
    res = dict(ok=False, cambio=False, antes={k: _r(v) for k, v in antes.items()}, despues=None, ganancia_db=0.0,
               techo_dbtp=None, intentos=0, salida=destino, objetivo_lufs=objetivo_lufs, pico_dbtp=pico_dbtp)
    if not antes["hay_audio"]:
        res["error"] = "el archivo no tiene pista de audio"
        return res
    if antes["lufs_i"] is None or antes["lufs_i"] < -70:
        res["error"] = "el audio es silencio: no hay nada que nivelar"
        return res

    def cumple(m):
        return (m["lufs_i"] is not None and abs(m["lufs_i"] - objetivo_lufs) <= tolerancia_lu
                and m["tp"] is not None and m["tp"] <= pico_dbtp + 1e-6)
    if cumple(antes) and not forzar:
        res.update(ok=True, despues=res["antes"])
        if salida and os.path.abspath(salida) != os.path.abspath(ruta_mp4):
            import shutil
            shutil.copyfile(ruta_mp4, destino)
        return res
    info = _probe(ruta_mp4)
    a = _stream(info, "audio") or {}
    if kbps is None:
        br = _num(a.get("bit_rate"))
        kbps = int(min(320, max(128, round((br or 192000) / 1000 / 32) * 32)))
    canales = int(a.get("channels") or 2)
    ganancia = objetivo_lufs - antes["lufs_i"]
    techo = min(pico_dbtp, -1.0) - MARGEN_AAC_DB
    base, ext = os.path.splitext(destino)
    tmp = f"{base}.qa_tmp{os.getpid()}{ext or '.mp4'}"
    tiene_video = _stream(info, "video") is not None
    despues = None
    try:
        for intento in range(1, 5):
            res["intentos"] = intento
            cmd = [ff.FFMPEG, "-hide_banner", "-nostdin", "-v", "error", "-y", "-i", ruta_mp4]
            if tiene_video:
                cmd += ["-map", "0:v:0", "-c:v", "copy"]
            cmd += ["-map", "0:a:0", "-af", filtro_nivel(ganancia, techo), "-c:a", "aac", "-b:a", f"{kbps}k",
                    "-ar", "48000", "-ac", str(min(2, canales)), "-movflags", "+faststart", tmp]
            p = _correr(cmd)
            if p.returncode != 0:
                res["error"] = "ffmpeg no pudo rehacer el audio: " + p.stderr.strip()[-300:]
                return res
            despues = sonoridad(tmp)
            if log:
                log(f"   audio: intento {intento}: {despues['lufs_i']} LUFS, pico {despues['tp']} dBTP "
                    f"(ganancia {ganancia:+.2f} dB, techo {techo:.2f} dBTP)")
            if cumple(despues):
                break
            if despues["tp"] is not None and despues["tp"] > pico_dbtp:
                techo -= (despues["tp"] - pico_dbtp) + 0.2
            if despues["lufs_i"] is not None and abs(despues["lufs_i"] - objetivo_lufs) > tolerancia_lu / 2:
                ganancia += max(-6.0, min(6.0, objetivo_lufs - despues["lufs_i"]))
        if despues is None or not cumple(despues):
            res.update(despues={k: _r(v) for k, v in (despues or {}).items()}, ganancia_db=round(ganancia, 2),
                       techo_dbtp=round(techo, 2), error="no se llegó al objetivo (audio muy comprimido o muy corto)")
            # aun así es mejor que el original si se acercó: se conserva solo si mejoró la distancia y el pico
            if despues and despues["lufs_i"] is not None and abs(despues["lufs_i"] - objetivo_lufs) < \
                    abs(antes["lufs_i"] - objetivo_lufs) and (despues["tp"] or 0) <= max(pico_dbtp, antes["tp"] or 0):
                _validar_mp4(tmp)
                os.replace(tmp, destino)
                res["cambio"] = True
            return res
        _validar_mp4(tmp)
        os.replace(tmp, destino)
        res.update(ok=True, cambio=True, despues={k: _r(v) for k, v in despues.items()}, ganancia_db=round(ganancia, 2),
                   techo_dbtp=round(techo, 2))
        return res
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def _validar_mp4(ruta: str):
    """ffprobe debe leerlo y tener duración (un MP4 cortado queda en 48 bytes: «moov atom not found»)."""
    info = _probe(ruta)
    if not _duracion(info):
        raise RuntimeError(f"el archivo nuevo no es un MP4 válido: {ruta}")


# ====================================================================== video: cuadros
CUADROS_SELECT_MAX = 2400   # hasta ~80 s a 30 fps se decodifica de corrido; más largo, un salto por cuadro


def _cuadros(ruta: str, indices: list[int], ancho: int, alto: int, gris: bool = False, fps: float = 30.0):
    """Decodifica solo los cuadros `indices` a `ancho`x`alto`. → [(índice, array numpy)] en orden (los que no
    existen, p. ej. un último índice estimado de más, simplemente no vienen).
    Una pasada con select (se detiene en el último cuadro pedido); si el último está muy lejos (videos largos), un
    salto (-ss) por cuadro, que solo decodifica desde el keyframe anterior."""
    import numpy as np
    if not indices:
        return []
    idx = sorted(set(int(i) for i in indices))
    fmt = "gray" if gris else "rgb24"
    canales = 1 if gris else 3
    tam = ancho * alto * canales
    vf = f"scale={ancho}:{alto}:flags=area,format={fmt}"

    def leer(datos):
        return [np.frombuffer(datos[k * tam:(k + 1) * tam], dtype=np.uint8).reshape(
            (alto, ancho) if gris else (alto, ancho, 3)) for k in range(len(datos) // tam)]
    base = [_ff().FFMPEG, "-hide_banner", "-nostdin", "-v", "error"]
    if idx[-1] <= CUADROS_SELECT_MAX or len(idx) == 1 and idx[0] == 0:
        expr = "+".join(f"eq(n\\,{i})" for i in idx)
        p = _correr(base + ["-i", ruta, "-an", "-sn", "-vf", f"select='{expr}',{vf}", "-fps_mode", "passthrough",
                            "-frames:v", str(len(idx)), "-f", "rawvideo", "-pix_fmt", fmt, "-"])
        return list(zip(idx, leer(p.stdout))) if p.returncode == 0 and p.stdout else []
    out = []
    for i in idx:
        p = _correr(base + ["-ss", f"{i / fps:.4f}", "-i", ruta, "-an", "-sn", "-vf", vf, "-frames:v", "1",
                            "-f", "rawvideo", "-pix_fmt", fmt, "-"])
        cuadro = leer(p.stdout) if p.returncode == 0 and p.stdout else []
        if cuadro:
            out.append((i, cuadro[0]))
    return out


def _tam_mini(W: int, H: int, ancho: int) -> tuple[int, int]:
    return ancho, max(2, int(round(ancho * H / max(1, W) / 2)) * 2)


def _cola_gris(ruta: str, dur: float, W: int, H: int, seg: float = 2.0, fps: int = 10):
    """Cuadros grises chicos de los últimos `seg` segundos, `fps` por segundo. → [(t, array)]."""
    import numpy as np
    seg = max(0.2, min(seg, dur))
    w, h = _tam_mini(W, H, 96)
    p = _correr([_ff().FFMPEG, "-hide_banner", "-nostdin", "-v", "error", "-sseof", f"-{seg:.3f}", "-i", ruta,
                 "-an", "-sn", "-vf", f"fps={fps},scale={w}:{h}:flags=area,format=gray", "-f", "rawvideo",
                 "-pix_fmt", "gray", "-"])
    if p.returncode != 0 or not p.stdout:
        return []
    tam = w * h
    n = len(p.stdout) // tam
    t0 = dur - n / fps
    return [(round(t0 + (k + 1) / fps, 3), np.frombuffer(p.stdout[k * tam:(k + 1) * tam], dtype=np.uint8)
             .reshape(h, w).astype(float)) for k in range(n)]


def analizar_portada(cuadro_rgb) -> dict:
    """Cuadro 0 (gancho), ya en RGB 0-255: luma media (negro = 0), percentil 95 y energía de bordes (|dx| + |dy|
    medio). Negro = luma media < 28 y p95 < 44 (un texto claro sobre fondo oscuro NO cuenta como negro);
    vacío = bordes < 0.6 (un solo color). → {luma, luma_p95, bordes, negra, vacia}."""
    import numpy as np
    a = np.asarray(cuadro_rgb, dtype=float)
    y = 0.2126 * a[..., 0] + 0.7152 * a[..., 1] + 0.0722 * a[..., 2] if a.ndim == 3 else a
    bordes = float(np.mean(np.abs(np.diff(y, axis=1)))) + float(np.mean(np.abs(np.diff(y, axis=0))))
    luma, p95 = float(np.mean(y)), float(np.percentile(y, 95))
    negra = luma < PORTADA_NEGRA_LUMA and p95 < PORTADA_NEGRA_LUMA + 16
    return dict(luma=round(luma, 1), luma_p95=round(p95, 1), bordes=round(bordes, 2), negra=bool(negra),
                vacia=bool(not negra and bordes < PORTADA_BORDES_MIN))


def analizar_final(cola: list) -> dict:
    """Cuánto se queda quieto el final (firma del logo). Ignora los cuadros planos (negro del fundido): compara la
    ESTRUCTURA normalizada de cada cuadro con el último cuadro con contenido, así un fundido a negro cuenta como
    quieto. → {quieto_s, negro_s, cuadros}."""
    import numpy as np
    if not cola:
        return dict(quieto_s=None, negro_s=None, cuadros=0)
    paso = (cola[-1][0] - cola[0][0]) / max(1, len(cola) - 1) if len(cola) > 1 else 0.1
    planos = [float(np.std(f)) < 2.5 for _, f in cola]
    k = len(cola) - 1
    while k >= 0 and planos[k]:
        k -= 1
    negro_s = round((len(cola) - 1 - k) * paso, 2)
    if k < 0:
        return dict(quieto_s=0.0, negro_s=negro_s, cuadros=len(cola))

    def norm(f):
        return (f - f.mean()) / max(1e-6, f.std())
    ref = norm(cola[k][1])
    j = k
    while j - 1 >= 0 and not planos[j - 1] and float(np.mean(np.abs(norm(cola[j - 1][1]) - ref))) < 0.25:
        j -= 1
    return dict(quieto_s=round((k - j) * paso + paso, 2), negro_s=negro_s, cuadros=len(cola))


# ====================================================================== hoja de contacto
def _fuente(tam: int):
    from PIL import ImageFont
    for nombre in ("seguisb.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(nombre, tam)
        except OSError:
            continue
    return ImageFont.load_default()


def hoja_contacto(ruta: str, salida_jpg: str, n: int = 12, *, ancho_celda: int | None = None,
                  columnas: int | None = None, calidad: int = 80) -> str:
    """Hoja de contacto JPG chica: `n` cuadros repartidos por igual de principio a fin (el primero es el cuadro 0 y
    el último es el último cuadro), cada uno con su tiempo quemado. Horizontal: 4 columnas de 240 px; vertical:
    6 columnas de 160 px (~960 px de ancho, 60-150 KB). Devuelve la ruta del JPG."""
    from PIL import Image, ImageDraw
    info = _probe(ruta)
    v = _stream(info, "video")
    if not v:
        raise ValueError(f"{os.path.basename(ruta)} no tiene video")
    W, H = int(v["width"]), int(v["height"])
    fps = _fps(v) or 30.0
    dur = _duracion(info) or 0.0
    total = int(v.get("nb_frames") or 0) or max(1, int(round(dur * fps)))
    n = max(2, int(n))
    vertical = H > W
    ancho_celda = ancho_celda or (160 if vertical else 240)
    columnas = columnas or (6 if vertical else 4)
    columnas = min(columnas, n)
    idx = sorted({int(round(i * (total - 1) / (n - 1))) for i in range(n)})
    w, h = _tam_mini(W, H, ancho_celda)
    pares = _cuadros(ruta, idx, w, h, fps=fps)
    if not pares:
        raise ValueError(f"no se pudieron leer cuadros de {os.path.basename(ruta)}")
    idx, cuadros = [i for i, _ in pares], [c for _, c in pares]
    filas = max(1, -(-len(cuadros) // columnas))
    hoja = Image.new("RGB", (columnas * w + (columnas + 1) * 4, filas * h + (filas + 1) * 4), (24, 24, 28))
    dib = ImageDraw.Draw(hoja)
    f = _fuente(max(11, ancho_celda // 13))
    for k, (i, c) in enumerate(zip(idx, cuadros)):
        x, y = 4 + (k % columnas) * (w + 4), 4 + (k // columnas) * (h + 4)
        hoja.paste(Image.fromarray(c), (x, y))
        etiqueta = f"{i / fps:.2f} s"
        if k == 0:
            etiqueta = "INICIO " + etiqueta
        elif k == len(cuadros) - 1:
            etiqueta = "FIN " + etiqueta
        caja = dib.textbbox((x + 4, y + 3), etiqueta, font=f)
        dib.rectangle((caja[0] - 3, caja[1] - 2, caja[2] + 3, caja[3] + 2), fill=(0, 0, 0))
        dib.text((x + 4, y + 3), etiqueta, font=f, fill=(255, 214, 0))
    os.makedirs(os.path.dirname(os.path.abspath(salida_jpg)), exist_ok=True)
    tmp = salida_jpg + f".tmp{os.getpid()}.jpg"
    hoja.save(tmp, "JPEG", quality=calidad, optimize=True)
    os.replace(tmp, salida_jpg)
    return salida_jpg


# ====================================================================== contenedor
def es_faststart(ruta: str) -> bool | None:
    """¿El átomo moov va antes que mdat (el video empieza a verse antes de bajar completo)? None si no es MP4."""
    try:
        total = os.path.getsize(ruta)
        with open(ruta, "rb") as fh:
            pos = 0
            while pos + 8 <= total:
                fh.seek(pos)
                h = fh.read(8)
                tam, tipo = int.from_bytes(h[:4], "big"), h[4:8]
                if tam == 1:
                    tam = int.from_bytes(fh.read(8), "big")
                elif tam == 0:
                    tam = total - pos
                if tipo == b"moov":
                    return True
                if tipo == b"mdat":
                    return False
                if tam < 8:
                    return None
                pos += tam
    except OSError:
        return None
    return None


# ====================================================================== revisión completa
def _problema(lst: list, codigo: str, gravedad: str, mensaje: str, sugerencia: str = ""):
    lst.append(dict(codigo=codigo, gravedad=gravedad, mensaje=mensaje, sugerencia=sugerencia))


def _objetivo_del_plan(carpeta: str | None) -> float | None:
    if not carpeta:
        return None
    try:
        with open(os.path.join(carpeta, "plan.json"), encoding="utf-8-sig") as fh:
            v = ((json.load(fh) or {}).get("mezcla") or {}).get("lufs")
        return float(v) if v is not None else None
    except (OSError, ValueError, TypeError, AttributeError):
        return None


def revisar(ruta_mp4: str, carpeta_proyecto: str | None, *, tipo: str | None = None,
            duracion_max: float | None = None, objetivo_lufs: float | None = None, hoja: bool = True,
            guardar: bool = True) -> dict:
    """Revisión automática de un MP4 terminado (docs/calidad.md). No cambia el video.

    Comprueba: H.264 High, pix_fmt yuv420p (NUNCA yuvj420p), medidas pares, etiquetas bt709, faststart, AAC a
    48 kHz; duración contra `duracion_max` (teaser <= 15 s); cuadro 0 que no sea negro ni vacío (gancho/miniatura de
    WhatsApp); último 1-1.5 s quieto (firma del logo); sonoridad, pico verdadero, recorte y huecos de audio; peso y
    tasa (si conviene la copia ligera para WhatsApp).
    `tipo`: "teaser", "promo", "app", "anuncio", "reel", "estado", "entrevista" o None (ver TIPOS).
    `objetivo_lufs`: por defecto `mezcla.lufs` del plan.json del proyecto, o -14.
    Escribe `<proyecto>/salidas/<nombre>.qa.json` y `<proyecto>/ia/revision/<nombre>_hoja.jpg` (si hay proyecto).
    → {ok, archivo, tipo, problemas: [{codigo, gravedad, mensaje, sugerencia}], medidas, hoja, qa_json}."""
    ruta_mp4 = os.path.abspath(ruta_mp4)
    nombre = os.path.splitext(os.path.basename(ruta_mp4))[0]
    reglas = TIPOS.get((tipo or "").lower(), {})
    if duracion_max is None:
        duracion_max = reglas.get("duracion_max")
    objetivo = objetivo_lufs if objetivo_lufs is not None else (_objetivo_del_plan(carpeta_proyecto) or OBJETIVO_LUFS)
    problemas: list = []
    med: dict = dict(archivo=os.path.basename(ruta_mp4), objetivo_lufs=objetivo, duracion_max=duracion_max)
    res = dict(ok=False, archivo=ruta_mp4, tipo=tipo, problemas=problemas, medidas=med, hoja=None, qa_json=None)
    if not os.path.isfile(ruta_mp4):
        _problema(problemas, "archivo_no_existe", "error", f"No encuentro el archivo {os.path.basename(ruta_mp4)}.",
                  "Vuelve a renderizar.")
        return res
    med["bytes"] = os.path.getsize(ruta_mp4)
    med["mb"] = round(med["bytes"] / 1e6, 2)
    try:
        info = _probe(ruta_mp4)
    except Exception as e:  # noqa: BLE001  (archivo cortado: se reporta como problema, no como excepción)
        _problema(problemas, "archivo_ilegible", "error", "El archivo está dañado o incompleto y no se puede abrir.",
                  "Vuelve a renderizar; si se interrumpió, el motor escribe a un temporal y lo valida antes.")
        med["error"] = str(e)[-300:]
        return _cerrar(res, carpeta_proyecto, nombre, guardar)
    v, a = _stream(info, "video"), _stream(info, "audio")
    dur = _duracion(info)
    med["duracion"] = _r(dur, 3)
    if not v:
        _problema(problemas, "sin_video", "error", "El archivo no tiene imagen.", "Revisa el render.")
        return _cerrar(res, carpeta_proyecto, nombre, guardar)

    # ------------------------------------------------------------------ contenedor y códec de video
    W, H = int(v.get("width") or 0), int(v.get("height") or 0)
    fps = _fps(v)
    pix = v.get("pix_fmt") or ""
    rango = v.get("color_range") or "unknown"
    med.update(ancho=W, alto=H, fps=_r(fps, 3), codec_video=v.get("codec_name"), perfil=v.get("profile"), pix_fmt=pix,
               color_range=rango, color_space=v.get("color_space") or "unknown",
               color_primaries=v.get("color_primaries") or "unknown",
               color_transfer=v.get("color_transfer") or "unknown", faststart=es_faststart(ruta_mp4))
    if dur:
        med["mbps"] = round(med["bytes"] * 8 / dur / 1e6, 2)
    if v.get("codec_name") != "h264":
        _problema(problemas, "codec_video", "error", f"El video está en {v.get('codec_name')}, no en H.264: muchos "
                  "teléfonos y WhatsApp no lo reproducen bien.", "Exporta en H.264 (el motor lo hace por defecto).")
    elif (v.get("profile") or "").lower() not in ("high", "main", "constrained baseline", "baseline"):
        _problema(problemas, "perfil_h264", "aviso", f"Perfil H.264 «{v.get('profile')}»: lo más compatible es High.",
                  "Exporta con -profile:v high.")
    if pix == "yuvj420p" or (pix.startswith("yuv") and rango == "pc"):
        _problema(problemas, "pix_fmt_yuvj", "error", "El video salió en rango completo (yuvj420p): el reproductor "
                  "de Windows y algunos teléfonos no lo abren o lo ven lavado.",
                  "Vuelve a exportar en yuv420p rango tv (el motor ya lo hace) o usa qa.copia_whatsapp().")
    elif pix != "yuv420p":
        _problema(problemas, "pix_fmt", "error", f"El video está en {pix}; para que abra en todos lados debe ser "
                  "yuv420p.", "Vuelve a exportar con -pix_fmt yuv420p.")
    if W % 2 or H % 2:
        _problema(problemas, "dimensiones_impares", "error", f"Las medidas {W}x{H} no son pares: H.264 4:2:0 las "
                  "necesita pares y varios reproductores fallan.", "Usa medidas pares (p. ej. 1080x1920).")
    tags = (med["color_space"], med["color_primaries"], med["color_transfer"])
    if all(t == "unknown" for t in tags):
        _problema(problemas, "color_sin_etiquetas", "aviso", "El video no dice su espacio de color (bt709): cada "
                  "reproductor puede mostrar los colores un poco distintos.", "Exporta con etiquetas bt709.")
    elif any(t not in ("bt709", "unknown") for t in tags):
        _problema(problemas, "color_no_bt709", "aviso", f"Etiquetas de color {'/'.join(tags)}: lo normal en HD es "
                  "bt709.", "Exporta con -colorspace/-color_primaries/-color_trc bt709.")
    if med["faststart"] is False:
        _problema(problemas, "sin_faststart", "aviso", "El índice del MP4 está al final: en web y WhatsApp tarda en "
                  "empezar a verse.", "Re-empaqueta con -movflags +faststart (sin recodificar).")
    if duracion_max and dur and dur > duracion_max + 0.02:
        _problema(problemas, "duracion_larga", "error", f"Dura {dur:.2f} s y el máximo para este video es "
                  f"{duracion_max:g} s.", f"Recorta {dur - duracion_max:.2f} s (quita lo menos importante del medio).")

    # ------------------------------------------------------------------ audio
    if not a:
        med["audio"] = None
        _problema(problemas, "sin_audio", "aviso", "El video no tiene audio.",
                  "Si no es a propósito, revisa la mezcla.")
    else:
        med["audio"] = dict(codec=a.get("codec_name"), sample_rate=int(a.get("sample_rate") or 0),
                            canales=int(a.get("channels") or 0), kbps=_r((_num(a.get("bit_rate")) or 0) / 1000, 0))
        if a.get("codec_name") != "aac":
            _problema(problemas, "codec_audio", "error", f"El audio está en {a.get('codec_name')}, no en AAC: en MP4 "
                      "algunos teléfonos no lo reproducen.", "Exporta el audio en AAC.")
        if med["audio"]["sample_rate"] and med["audio"]["sample_rate"] != 48000:
            _problema(problemas, "audio_48k", "aviso", f"El audio va a {med['audio']['sample_rate']} Hz; lo estándar "
                      "en video es 48 kHz.", "Exporta con -ar 48000.")
        ma = medir_audio(ruta_mp4)
        med.update(lufs_i=ma["lufs_i"], lra=ma["lra"], tp=ma["tp"], max_db=ma["max_db"], mean_db=ma["mean_db"],
                   huecos=ma["huecos"], huecos_detalle=ma["huecos_detalle"])
        L, tp = ma["lufs_i"], ma["tp"]
        if L is None or L < SILENCIO_LUFS:
            _problema(problemas, "audio_silencio", "aviso", "El audio casi no se oye (está en silencio o muy bajo).",
                      "Revisa la mezcla: música, voz y efectos.")
        else:
            d = L - objetivo
            if abs(d) > TOLERANCIA_LU:
                _problema(problemas, "audio_volumen", "error" if abs(d) > LU_GRAVE else "aviso",
                          f"El volumen está en {L:.1f} LUFS y el objetivo es {objetivo:g} "
                          f"({'más fuerte' if d > 0 else 'más bajo'} por {abs(d):.1f} LU).",
                          "Se arregla sin re-renderizar: qa.corregir_audio(video).")
        if ma["max_db"] is not None and ma["max_db"] >= RECORTE_DBFS:
            _problema(problemas, "audio_recortado", "error", f"El audio llega a {ma['max_db']:.1f} dB: está recortado "
                      "(se oye distorsionado).", "Baja la mezcla o corrige con qa.corregir_audio(video).")
        elif tp is not None and tp > PICO_DBTP:
            _problema(problemas, "audio_pico", "error", f"El pico verdadero es {tp:.1f} dBTP (máximo {PICO_DBTP:g}): "
                      "al subirlo a redes puede saturar.", "qa.corregir_audio(video) lo limita sin tocar la imagen.")
        if ma["huecos"]:
            lista = ", ".join(f"{h[0]:.2f}-{h[1]:.2f} s ({h[2]:.0f} dB)" for h in ma["huecos"][:3])
            _problema(problemas, "audio_hueco", "aviso", f"Hay {len(ma['huecos'])} hueco(s) donde el audio se cae de "
                      f"golpe: {lista}{'…' if len(ma['huecos']) > 3 else ''}.",
                      "Escúchalo: si no es una pausa a propósito, junta la música en ese punto o rellena con un "
                      "efecto suave.")

    # ------------------------------------------------------------------ imagen: gancho (cuadro 0) y firma final
    gancho_obligado = reglas.get("gancho", False)
    try:
        w, h = _tam_mini(W, H, 160)
        c0 = _cuadros(ruta_mp4, [0], w, h)
        if c0:
            med["portada"] = analizar_portada(c0[0][1])
            if med["portada"]["negra"] or med["portada"]["vacia"]:
                que = "negro" if med["portada"]["negra"] else "vacío (un solo color, sin nada que llame la atención)"
                _problema(problemas, "portada_negra" if med["portada"]["negra"] else "portada_vacia",
                          "error" if gancho_obligado else "aviso",
                          f"El primer cuadro está {que}: WhatsApp y las redes lo usan de miniatura y no engancha.",
                          "Empieza con la imagen del gancho ya armada (quita el fundido de entrada: "
                          "proyecto.fundido_entrada = 0).")
        if dur:
            fin = analizar_final(_cola_gris(ruta_mp4, dur, W, H))
            med["final"] = fin
            if reglas.get("firma", True) and fin["quieto_s"] is not None and fin["cuadros"] >= 4:
                if fin["quieto_s"] < FIRMA_FINAL_S:
                    txt = ("termina en negro y el logo no se alcanza a ver" if fin["quieto_s"] == 0
                           else f"solo se queda quieto {fin['quieto_s']:.1f} s")
                    _problema(problemas, "final_sin_firma", "aviso", f"El final {txt}; la firma del logo pide "
                              "1-1.5 s quieto.", "Deja el logo fijo al menos 1 s antes de terminar.")
    except Exception as e:  # noqa: BLE001  (la revisión visual es complementaria: nunca tumba el QA)
        med["error_imagen"] = str(e)[-200:]

    # ------------------------------------------------------------------ peso para WhatsApp
    pesado = med["mb"] > WHATSAPP_MB or (med.get("mbps") or 0) > WHATSAPP_MBPS
    med["whatsapp_ligera_conviene"] = bool(pesado or (fps or 0) > 31)
    if pesado:
        _problema(problemas, "peso_whatsapp", "aviso", f"Pesa {med['mb']:.1f} MB ({med.get('mbps', 0):.1f} Mb/s): es "
                  "pesado para mandarlo por WhatsApp.", "Haz la copia ligera: qa.copia_whatsapp(video) "
                  f"(≤ {WHATSAPP_MB:g} MB, 30 fps, AAC 128k).")
    elif (fps or 0) > 31:
        _problema(problemas, "fps_alto", "info", f"Va a {fps:.0f} fps: para WhatsApp basta 30 fps y pesa la mitad.",
                  "qa.copia_whatsapp(video) la baja a 30 fps.")

    # ------------------------------------------------------------------ hoja de contacto
    if hoja and carpeta_proyecto:
        try:
            res["hoja"] = hoja_contacto(ruta_mp4, os.path.join(os.path.abspath(carpeta_proyecto), "ia", "revision",
                                                                 f"{nombre}_hoja.jpg"))
            res["hoja_rel"] = f"ia/revision/{nombre}_hoja.jpg"
        except Exception as e:  # noqa: BLE001  (sin hoja el resto del QA sigue valiendo)
            med["error_hoja"] = str(e)[-200:]
    return _cerrar(res, carpeta_proyecto, nombre, guardar)


def _cerrar(res: dict, carpeta: str | None, nombre: str, guardar: bool) -> dict:
    orden = {"error": 0, "aviso": 1, "info": 2}
    res["problemas"].sort(key=lambda p: orden.get(p["gravedad"], 3))
    res["ok"] = not any(p["gravedad"] == "error" for p in res["problemas"])
    if guardar and carpeta:
        ruta = os.path.join(os.path.abspath(carpeta), "salidas", f"{nombre}.qa.json")
        res["qa_json"] = ruta
        try:
            _escribir_json(ruta, res)
        except OSError as e:
            res["medidas"]["error_guardar"] = str(e)[-200:]
    return res


def resumen_texto(resultado: dict) -> str:
    """3-8 líneas en español sencillo para el cerebro y el usuario (estado, video, audio, problemas, hoja)."""
    m = resultado.get("medidas") or {}
    probs = resultado.get("problemas") or []
    errores = [p for p in probs if p["gravedad"] == "error"]
    avisos = [p for p in probs if p["gravedad"] == "aviso"]
    nombre = m.get("archivo") or os.path.basename(resultado.get("archivo") or "video")
    if resultado.get("ok"):
        estado = "lista para entregar" + (f" ({len(avisos)} cosa(s) por revisar)" if avisos else "")
    else:
        estado = f"NO está lista: {len(errores)} problema(s) por arreglar"
    lineas = [f"Revisión de {nombre}: {estado}."]
    if m.get("ancho"):
        partes = [f"{m['ancho']}x{m['alto']}"]
        if m.get("fps"):
            partes.append(f"{m['fps']:g} fps")
        if m.get("duracion"):
            partes.append(f"{m['duracion']:.1f} s")
        partes.append(f"{'H.264' if m.get('codec_video') == 'h264' else m.get('codec_video')} {m.get('pix_fmt', '')}".strip())
        partes.append(f"{m.get('mb', 0):.1f} MB" + (f" ({m['mbps']:.1f} Mb/s)" if m.get("mbps") else ""))
        lineas.append("Video: " + " · ".join(partes) + ".")
    if m.get("audio"):
        if m.get("lufs_i") is not None:
            tp = f", pico {m['tp']:.1f} dBTP" if m.get("tp") is not None else ""
            hu = f", {len(m['huecos'])} hueco(s)" if m.get("huecos") else ", sin huecos"
            lineas.append(f"Audio: {m['lufs_i']:.1f} LUFS (objetivo {m.get('objetivo_lufs', OBJETIVO_LUFS):g}){tp}{hu}.")
        else:
            lineas.append("Audio: en silencio.")
    elif "audio" in m:
        lineas.append("Audio: no tiene.")
    for p in (errores + avisos)[:4]:
        pref = "Arreglar" if p["gravedad"] == "error" else "Revisar"
        sug = f" {p['sugerencia']}" if p.get("sugerencia") else ""
        lineas.append(f"{pref}: {p['mensaje']}{sug}")
    if resultado.get("hoja"):
        lineas = lineas[:7]   # la hoja siempre cabe (máximo 8 líneas)
        lineas.append(f"Hoja de contacto: {resultado.get('hoja_rel') or resultado['hoja']}")
    return "\n".join(lineas[:8])


# ====================================================================== copia ligera para WhatsApp
WHATSAPP_LIGERO = dict(mb_max=16.0, mbps_max=7.0, fps_max=30, audio_kbps=128, lado_720_si_mbps=3.0)


def copia_whatsapp(ruta_mp4: str, salida: str | None = None, *, mb_max: float = 16.0, mbps_max: float = 7.0,
                   fps_max: int = 30, audio_kbps: int = 128, log=None) -> dict:
    """Copia ligera para mandar por WhatsApp: H.264 High yuv420p tv bt709 (~6-8 Mb/s a 1080x1920@30), AAC 128k
    48 kHz, faststart, <= `mb_max` MB. Fuentes de 60 fps → 30 fps. Si para caber hace falta bajar de 3 Mb/s, el lado
    corto baja a 720 px. Siempre libx264 (mejor que NVENC a tasa baja). Después mide el audio y, si el AAC subió el
    pico arriba de -1 dBTP, lo corrige (remux). `salida=None` → `<nombre>.whatsapp.mp4` junto al original.
    → {ok, salida, mb, mbps_video, ancho, alto, fps, audio, avisos, error?}."""
    ff = _ff()
    info = _probe(ruta_mp4)
    v = _stream(info, "video")
    if not v:
        return dict(ok=False, error="el archivo no tiene video", salida=None)
    dur = _duracion(info) or 1.0
    W, H = int(v["width"]), int(v["height"])
    fps = _fps(v) or 30.0
    salida = os.path.abspath(salida or os.path.splitext(ruta_mp4)[0] + ".whatsapp.mp4")
    avisos = []
    presupuesto = mb_max * 8 * 0.94 / dur - audio_kbps / 1000      # Mb/s de video que caben
    mbps = min(mbps_max, presupuesto)
    w2, h2 = W - W % 2, H - H % 2
    if mbps < WHATSAPP_LIGERO["lado_720_si_mbps"] and min(W, H) > 720:
        s = 720 / min(W, H)
        w2, h2 = max(2, int(round(W * s / 2)) * 2), max(2, int(round(H * s / 2)) * 2)
        avisos.append(f"para caber en {mb_max:g} MB se bajó a {w2}x{h2}")
    if mbps < 0.6:
        avisos.append(f"dura {dur:.0f} s: no cabe bien en {mb_max:g} MB; mándalo como documento o recórtalo")
        mbps = 0.6
    vf = []
    fps_sal = fps
    if fps > fps_max + 0.5:
        vf.append(f"fps={fps_max}")
        fps_sal = float(fps_max)
    if (w2, h2) != (W, H):
        vf.append(f"scale={w2}:{h2}:flags=lanczos")
    vf.append(ff.COLA_COLOR)
    tmp = f"{os.path.splitext(salida)[0]}.tmp{os.getpid()}.mp4"
    res = dict(ok=False, salida=salida, avisos=avisos, ancho=w2, alto=h2, fps=_r(fps_sal, 3))
    try:
        for intento in range(3):
            cmd = [ff.FFMPEG, "-hide_banner", "-nostdin", "-v", "error", "-y", "-i", ruta_mp4, "-map", "0:v:0",
                   "-map", "0:a:0?", "-vf", ",".join(vf), "-c:v", "libx264", "-preset", "medium", "-profile:v", "high",
                   "-crf", "20", "-maxrate", f"{mbps:.2f}M", "-bufsize", f"{mbps:.2f}M", "-pix_fmt", "yuv420p"] + \
                ff.COLOR_SALIDA + ["-c:a", "aac", "-b:a", f"{audio_kbps}k", "-ar", "48000", "-ac", "2",
                                   "-movflags", "+faststart", tmp]
            p = _correr(cmd, timeout=3600)
            if p.returncode != 0:
                res["error"] = "ffmpeg falló: " + p.stderr.strip()[-300:]
                return res
            mb = os.path.getsize(tmp) / 1e6
            if log:
                log(f"   copia WhatsApp: intento {intento + 1}: {mb:.1f} MB a {mbps:.2f} Mb/s")
            if mb <= mb_max:
                break
            mbps *= 0.85 * mb_max / mb
        _validar_mp4(tmp)
        os.replace(tmp, salida)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
    res.update(mb=round(os.path.getsize(salida) / 1e6, 2), mbps_video=round(mbps, 2))
    if res["mb"] > mb_max:
        avisos.append(f"quedó en {res['mb']:.1f} MB (más de {mb_max:g})")
    if _stream(_probe(salida), "audio"):
        m = sonoridad(salida)
        res["audio"] = {k: _r(val) for k, val in m.items()}
        if m["tp"] is not None and m["tp"] > PICO_DBTP:
            c = corregir_audio(salida, objetivo_lufs=m["lufs_i"] if m["lufs_i"] is not None else OBJETIVO_LUFS,
                               kbps=audio_kbps, log=log)
            res["audio"] = c.get("despues") or res["audio"]
            res["mb"] = round(os.path.getsize(salida) / 1e6, 2)
    res["ok"] = res["mb"] <= mb_max * 1.02
    return res
