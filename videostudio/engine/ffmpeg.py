# -*- coding: utf-8 -*-
"""Llamadas a ffmpeg/ffprobe, selección de codificador (NVENC con respaldo a libx264)."""
from __future__ import annotations

import functools
import json
import os
import re
import shutil
import subprocess
import threading
import time

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"
VERBOSE = False
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class FFmpegError(RuntimeError):
    pass


# ---------------------------------------------------------------------- NVENC: sesiones y respaldo
# GPUs GeForce (RTX 3050): el driver limita las sesiones NVENC simultáneas POR SISTEMA (8 en drivers recientes, 3-5 en
# viejos). Si se pasan (otra app, otro render de la app, una vista previa a la vez), ffmpeg falla con
# "OpenEncodeSessionEx failed" / "out of memory" / "incompatible client key". Antes, la prueba nvenc_disponible() se
# hacía UNA vez con lru_cache: si justo en ese momento no había sesión libre, el proceso entero quedaba en libx264
# para siempre ("h264_nvenc no está disponible; uso libx264"). Ahora: un semáforo por proceso (DEVEYES_NVENC_SESIONES,
# defecto 6: deja 2 de las 8 del driver a otras apps), la prueba solo recuerda el "sí" (el "no" caduca en 60 s) y, si una codificación falla por sesiones, se
# espera y se reintenta; si sigue fallando, ESA codificación se hace con libx264 (las demás siguen en NVENC).
def _sesiones_nvenc() -> int:
    try:
        return max(1, int(os.environ.get("DEVEYES_NVENC_SESIONES") or 6))
    except ValueError:
        return 6


SESIONES_NVENC = _sesiones_nvenc()
_sem_nvenc = threading.BoundedSemaphore(SESIONES_NVENC)
_RE_SESION = re.compile(r"OpenEncodeSessionEx|incompatible client key|No capable devices|out of memory|"
                        r"InitializeEncoder failed|no NVENC capable|Cannot load nvcuda|CUDA_ERROR", re.I)
_OPC_NVENC = {"-preset", "-tune", "-rc", "-cq", "-b:v", "-maxrate", "-bufsize", "-spatial-aq", "-temporal-aq",
              "-rc-lookahead", "-bf", "-b_ref_mode", "-profile:v", "-multipass", "-gpu"}
# libplacebo (plugins GLSL): un dispositivo Vulkan por proceso (plugins.args_vulkan lo comparte entre todos los
# filtros del grafo) y como mucho DEVEYES_VULKAN_PROCESOS procesos con Vulkan a la vez (VRAM de 4 GB compartida con NVENC).
_sem_vulkan = threading.BoundedSemaphore(max(1, int(os.environ.get("DEVEYES_VULKAN_PROCESOS") or 3)))
avisos_encoder: list = []   # para el log del render (p. ej. "1 codificación pasó a libx264")


def _usa_nvenc(cmd: list) -> bool:
    return any(a in ("h264_nvenc", "hevc_nvenc", "av1_nvenc") for a in cmd)


def a_cpu(args: list) -> list:
    """Cambia los argumentos de NVENC de un comando por libx264 equivalente (CRF = CQ - 7, preset fast). Conserva el
    perfil H.264 (High) si el comando lo pedía."""
    out, i, cq, perfil = [], 0, None, None
    nv = _usa_nvenc(args)
    while i < len(args):
        a = args[i]
        if a in ("-c:v", "-vcodec") and i + 1 < len(args) and str(args[i + 1]).endswith("_nvenc"):
            out.append("@CRF@")
            i += 2
            continue
        if nv and a in _OPC_NVENC and i + 1 < len(args):
            if a == "-cq":
                try:
                    cq = float(args[i + 1])
                except ValueError:
                    pass
            elif a == "-profile:v":
                perfil = args[i + 1]
            i += 2
            continue
        if a in ("-hwaccel", "-hwaccel_output_format") and i + 1 < len(args):
            i += 2
            continue
        out.append(a)
        i += 1
    crf = f"{max(0.0, (cq if cq is not None else 25) - NVENC_DELTA_CQ):g}"
    res = []
    for a in out:
        res += (["-c:v", "libx264", "-crf", crf, "-preset", "fast"] + (["-profile:v", perfil] if perfil else [])
                if a == "@CRF@" else [a])
    return res


def _ejecutar(cmd, cwd, total_s, progreso):
    """Lanza ffmpeg (registrado en la tarea: cancelable). Devuelve (returncode, stderr_lineas)."""
    from . import procesos
    if not (total_s and progreso):
        p = procesos.popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                           encoding="utf-8", errors="replace", creationflags=_NO_WINDOW)
        try:
            _, err = p.communicate()
        finally:
            procesos.quitar(p)
        procesos.comprobar()
        return p.returncode, (err or "").strip().splitlines()
    cmd = cmd[:6] + ["-progress", "pipe:1", "-nostats"] + cmd[6:]
    err_lines = []
    pr = procesos.popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                        encoding="utf-8", errors="replace", creationflags=_NO_WINDOW)
    try:
        th = threading.Thread(target=lambda: err_lines.extend(pr.stderr.read().splitlines()), daemon=True)
        th.start()
        for linea in pr.stdout:
            if linea.startswith("out_time_us=") or linea.startswith("out_time_ms="):
                try:
                    us = int(linea.split("=", 1)[1])
                    progreso(min(1.0, us / 1e6 / total_s))
                except ValueError:
                    pass
        pr.wait()
        th.join(timeout=5)
    finally:
        procesos.quitar(pr)
        for f in (pr.stdout, pr.stderr):
            try:
                f.close()
            except Exception:
                pass
    procesos.comprobar()
    return pr.returncode, err_lines


def run(args, cwd=None, desc="", total_s: float | None = None, progreso=None):
    """Ejecuta ffmpeg. Con `total_s` y `progreso(fraccion)` informa el avance leyendo `-progress`.
    Registra el proceso en la tarea actual (engine/procesos.py: cancelable) y, si usa NVENC, respeta el límite de
    sesiones y cae a libx264 solo para este comando si la GPU no da sesión."""
    args = [str(a) for a in args]
    base = [FFMPEG, "-hide_banner", "-nostdin", "-v", "error", "-y"]
    if VERBOSE:
        print("   >> ffmpeg", " ".join(args)[:200])
    if any(a.startswith("vulkan") for a in args):
        with _sem_vulkan:
            return _run(base, args, cwd, desc, total_s, progreso)
    return _run(base, args, cwd, desc, total_s, progreso)


def _run(base, args, cwd, desc, total_s, progreso):
    if _usa_nvenc(args):
        rc, err = 1, []
        for intento in range(3):
            with _sem_nvenc:
                rc, err = _ejecutar(base + args, cwd, total_s, progreso)
            if rc == 0 or not _RE_SESION.search("\n".join(err[-20:])):
                break
            time.sleep(1.0 + intento)
        if rc != 0 and _RE_SESION.search("\n".join(err[-20:])):
            avisos_encoder.append(f"{desc or 'ffmpeg'}: NVENC sin sesión libre; esta parte se codificó con libx264")
            print(f"   ! NVENC sin sesión libre en {desc or 'ffmpeg'}; esta parte va con libx264")
            rc, err = _ejecutar(base + a_cpu(args), cwd, total_s, progreso)
    else:
        rc, err = _ejecutar(base + args, cwd, total_s, progreso)
    if rc != 0:
        cola = "\n".join(err[-12:])
        raise FFmpegError(f"ffmpeg falló{(' en ' + desc) if desc else ''} (código {rc}):\n{cola}")
    return rc


def probe(path) -> dict:
    p = subprocess.run([FFPROBE, "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=_NO_WINDOW)
    if p.returncode != 0:
        raise FFmpegError(f"ffprobe no pudo leer {path}: {p.stderr.strip()[-300:]}")
    return json.loads(p.stdout)


@functools.lru_cache(maxsize=512)
def _duracion(path: str, tam, mtime) -> float | None:
    try:
        d = probe(path)
    except Exception:
        return None
    durs = [float(s["duration"]) for s in d.get("streams", []) if s.get("codec_type") == "video" and s.get("duration")]
    if durs:
        return max(durs)
    try:
        return float(d.get("format", {}).get("duration"))
    except (TypeError, ValueError):
        return None


def duracion(path) -> float | None:
    """Duración (s) del video de un archivo, con caché por (ruta, tamaño, fecha). None si no se puede leer."""
    try:
        st = os.stat(path)
    except (OSError, TypeError, ValueError):
        return None
    return _duracion(os.path.abspath(str(path)), st.st_size, st.st_mtime_ns)


@functools.lru_cache(maxsize=512)
def _probe_c(path: str, tam, mtime) -> dict:
    return probe(path)


def probe_cache(path) -> dict:
    """ffprobe con caché por (ruta, tamaño, fecha)."""
    st = os.stat(path)
    return _probe_c(os.path.abspath(str(path)), st.st_size, st.st_mtime_ns)


_nvenc_si = False
_nvenc_no_hasta = 0.0
_nvenc_lock = threading.Lock()


def nvenc_disponible() -> bool:
    """¿Hay h264_nvenc? El "sí" se recuerda para siempre; el "no" solo 60 s (puede ser falta de sesiones)."""
    global _nvenc_si, _nvenc_no_hasta
    if _nvenc_si:
        return True
    with _nvenc_lock:
        if _nvenc_si:
            return True
        if time.monotonic() < _nvenc_no_hasta:
            return False
        for intento in range(3):
            try:
                with _sem_nvenc:
                    p = subprocess.run([FFMPEG, "-hide_banner", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                                        "color=black:s=256x256:d=0.2", "-c:v", "h264_nvenc", "-f", "null", "-"],
                                       capture_output=True, text=True, errors="replace", timeout=30,
                                       creationflags=_NO_WINDOW)
                if p.returncode == 0:
                    _nvenc_si = True
                    return True
                if "Unknown encoder" in (p.stderr or "") or not _RE_SESION.search(p.stderr or ""):
                    break
            except (OSError, subprocess.SubprocessError):
                break
            time.sleep(1.0 + intento)
        _nvenc_no_hasta = time.monotonic() + 60
        return False


def _olvidar_nvenc():
    global _nvenc_si, _nvenc_no_hasta
    _nvenc_si, _nvenc_no_hasta = False, 0.0


nvenc_disponible.cache_clear = _olvidar_nvenc   # compatibilidad con el lru_cache de antes


def preferencia_encoder() -> str:
    """Codificador elegido en Ajustes (DEVEYES_ENCODER): 'auto' (defecto), 'nvenc' o 'cpu'."""
    v = (os.environ.get("DEVEYES_ENCODER") or "auto").strip().lower()
    return {"gpu": "nvenc", "h264_nvenc": "nvenc", "x264": "cpu", "libx264": "cpu"}.get(v, v)


def resolver_codec(codec: str) -> str:
    """Codec real para `codec` del plan. DEVEYES_ENCODER (Ajustes) manda sobre los H.264 del plan: 'cpu' fuerza
    libx264 y 'nvenc' pide h264_nvenc (si la GPU no lo tiene, se queda en libx264)."""
    pref = preferencia_encoder()
    if codec in ("auto", "h264_nvenc", "libx264"):
        if pref == "cpu":
            return "libx264"
        if pref == "nvenc":
            codec = "h264_nvenc"
    if codec == "auto":
        return "h264_nvenc" if nvenc_disponible() else "libx264"
    if codec == "h264_nvenc" and not nvenc_disponible():
        print("   ! h264_nvenc no está disponible; uso libx264")
        return "libx264"
    return codec


# ---------------------------------------------------------------------- salida compatible (9-nov-2026)
# Un final de los videos de referencia salió en yuvj420p (rango completo) y el reproductor de Windows no lo abrió: con ffmpeg 8 una
# fuente de rango completo (JPEG, capturas de pantalla, algunos teléfonos) pasa por `format=yuv420p` + `-pix_fmt
# yuv420p` y sale marcada `pc`, que los decodificadores reportan como yuvj420p. La SALIDA (final y vista previa)
# termina siempre con COLA_COLOR: rango tv (16-235), matriz bt709 y etiquetas bt709. Lo que VideoStudio pasa de RGB
# a YUV (imágenes, PNG de textos, escenas del navegador, lavfi) queda en BT.601 sin etiqueta; `in_color_matrix=auto`
# lo toma como BT.601 (igual que swscale) y una fuente ya etiquetada bt709 (teléfono, OBS) no se vuelve a convertir.
# Medido (9-nov-2026): verde puro y rojo de marca salen (0, 253, 0) y (226, 37, 37) en 320x180 y 1920x1080; solo
# etiquetar sin convertir los movía a (0, 215, 0) y (244, 56, 36). Antes, el HD sin etiqueta se veía con ese corrimiento
# en los reproductores que asumen bt709 para HD (Windows, navegadores): ahora los colores de marca salen exactos.
COLOR_SALIDA = ["-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]
COLA_COLOR = ("scale=in_range=auto:out_range=tv:in_color_matrix=auto:out_color_matrix=bt709,format=yuv420p,"
              "setparams=range=tv:colorspace=bt709:color_primaries=bt709:color_trc=bt709")


def args_salida(venc: list) -> list:
    """Argumentos de video de una SALIDA entregable: yuv420p, perfil High y etiquetas tv/bt709 (lo que no traiga)."""
    v = list(venc)
    if "-pix_fmt" in v:
        v[v.index("-pix_fmt") + 1] = "yuv420p"
    else:
        v += ["-pix_fmt", "yuv420p"]
    codec = v[v.index("-c:v") + 1] if "-c:v" in v else ""
    if "-profile:v" not in v and codec in ("libx264", "h264_nvenc"):
        i = v.index("-pix_fmt")
        v[i:i] = ["-profile:v", "high"]
    for k, val in zip(COLOR_SALIDA[::2], COLOR_SALIDA[1::2]):
        if k not in v:
            v += [k, val]
    return v


NVENC_DELTA_CQ = 7        # CQ de NVENC = calidad (escala CRF) + esto (18 -> 25)
NVENC_MAXRATE_1080P = 9   # Mb/s de techo a 1080p (se escala por alto)
NVENC_PRESET_FINAL = "p5"


def args_video(codec: str, calidad: float, preset_x264: str = "fast", intermedio: bool = False,
               preview: bool = False, alto: int = 1080) -> list:
    """Argumentos de codificación de video (ya resuelto el codec).

    Salida final con NVENC: antes era p6 `-cq 18 -b:v 0` (VBR sin techo), que en el tráiler de 81 s daba
    159 MB contra 71 MB de libx264 CRF 18 con la misma calidad visual. El CQ de NVENC y el CRF de x264 no
    están en la misma escala: ahora se usa p5 + lookahead + AQ temporal + B-frames como referencia, CQ =
    calidad + 7 (25) y un techo de 9 Mb/s a 1080p (proporcional a la resolución). Medido con el tráiler
    v2.1: 76.6 MB en 24 s, SSIM 0.9925 contra la v2.1 original (x264 slow: 71.8 MB, 91 s, 0.9935).
    Para máxima compresión usa proyecto.codificacion.codec = "libx264" (CRF 18, preset slow).
    `preview=True`: codificación rápida para la vista previa (calidad menor, archivo pequeño).
    """
    q = f"{calidad:g}"
    if codec == "h264_nvenc":
        if intermedio:
            return ["-c:v", "h264_nvenc", "-preset", "p4", "-tune", "hq", "-rc", "vbr",
                    "-cq", q, "-b:v", "0", "-spatial-aq", "1", "-profile:v", "high", "-pix_fmt", "yuv420p"]
        if preview:
            return ["-c:v", "h264_nvenc", "-preset", "p2", "-rc", "vbr", "-cq", f"{calidad + 8:g}", "-b:v", "0",
                    "-profile:v", "high", "-pix_fmt", "yuv420p"]
        tope = max(3, int(round(NVENC_MAXRATE_1080P * alto / 1080)))
        return ["-c:v", "h264_nvenc", "-preset", NVENC_PRESET_FINAL, "-tune", "hq", "-rc", "vbr", "-cq", f"{calidad + NVENC_DELTA_CQ:g}",
                "-b:v", "0", "-maxrate", f"{tope}M", "-bufsize", f"{2 * tope}M",
                "-spatial-aq", "1", "-temporal-aq", "1", "-rc-lookahead", "32", "-bf", "3",
                "-b_ref_mode", "middle", "-profile:v", "high", "-pix_fmt", "yuv420p"]
    if preview:
        return ["-c:v", "libx264", "-preset", "veryfast", "-crf", f"{calidad + 5:g}", "-pix_fmt", "yuv420p"]
    return ["-c:v", "libx264", "-preset", preset_x264, "-crf", q, "-pix_fmt", "yuv420p"]
