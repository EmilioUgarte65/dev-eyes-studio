# -*- coding: utf-8 -*-
"""Calidad del render (Rápida / Normal / Máxima), presets por plataforma y tiempo estimado.

    from videostudio.engine.calidad import CALIDADES, PLATAFORMAS, perfil, estimar
    render(plan, salida, calidad="rapida", plataforma="tiktok")

La calidad elige los codificadores de los intermedios (tomas y racimos) y de la salida:

| modo    | intermedios (tomas)                    | salida final                                  |
|---------|----------------------------------------|-----------------------------------------------|
| rapida  | NVENC p1 CQ 18 (CPU: x264 ultrafast)   | NVENC p2 CQ calidad+9 (CPU: x264 veryfast)    |
| normal  | NVENC p4 CQ 12 (CPU: x264 fast CRF 12) | NVENC p5 CQ calidad+7, techo 9 Mb/s (CPU: x264 medium) |
| maxima  | libx264 CRF 12 fast (como el plan)     | libx264 CRF calidad, preset del plan (slow)   |

`proyecto.codificacion.codec_intermedio` del plan solo manda en «maxima»: en rápida y normal los intermedios van
por NVENC si la GPU lo tiene (medido: 73 tomas del tráiler en 28 s contra 78 s con libx264). DEVEYES_ENCODER=cpu
(Ajustes) fuerza la CPU en todo. Por defecto: DEVEYES_CALIDAD_RENDER o «normal».

Las plataformas ajustan formato (lo aplica pipeline.formatos.crear_version), volumen (LUFS), alto máximo (lado
corto: «720p» en vertical es 720x1280), fps máximo, tope de bitrate/peso y audio. `aplicar_plataforma(plan_dict, id)`
las deja en el plan; el render lee el tope de peso. `whatsapp_estado` (9:16 con las zonas del estado) y
`whatsapp_ligero` (copia ≤ 16 MB a 30 fps) se agregaron el 9-nov-2026 (docs/formatos.md §7, docs/calidad.md).
Toda salida termina en yuv420p, perfil High y etiquetas tv/bt709 (`ffmpeg.args_salida`).
"""
from __future__ import annotations

import json
import os

from . import ffmpeg as ff

CALIDADES = {
    "rapida": {"nombre": "Rápida", "nota": "borrador: lo más veloz, archivo más pesado", "modo": "rapida"},
    "normal": {"nombre": "Normal", "nota": "buena calidad con la GPU (recomendada)", "modo": "normal"},
    "maxima": {"nombre": "Máxima", "nota": "la mejor imagen y el menor peso; tarda más (CPU)", "modo": "maxima"},
}
MODOS = tuple(CALIDADES)

PLATAFORMAS = {
    "youtube": {"nombre": "YouTube", "formato": "16:9", "lufs": -14, "audio_kbps": 256, "nota": "1080p alta calidad"},
    "shorts": {"nombre": "YouTube Shorts", "formato": "9:16", "lufs": -14, "audio_kbps": 192,
               "nota": "vertical 1080x1920"},
    "tiktok": {"nombre": "TikTok", "formato": "9:16", "lufs": -14, "audio_kbps": 192, "maxrate_mbps": 10,
               "nota": "vertical; se sube mejor bajo 287 MB"},
    "reels": {"nombre": "Instagram Reels", "formato": "9:16", "lufs": -14, "audio_kbps": 192, "maxrate_mbps": 8,
              "nota": "vertical, zonas seguras de Meta"},
    "instagram_1x1": {"nombre": "Instagram cuadrado", "formato": "1:1", "lufs": -14, "audio_kbps": 192,
                      "maxrate_mbps": 8, "nota": "1080x1080"},
    "linkedin": {"nombre": "LinkedIn", "formato": "1:1", "lufs": -14, "audio_kbps": 192, "maxrate_mbps": 8,
                 "nota": "cuadrado, se ve mejor en el feed"},
    "whatsapp": {"nombre": "WhatsApp", "formato": None, "lufs": -14, "alto_max": 720, "mb_max": 16,
                 "audio_kbps": 128, "fps_max": 30, "nota": "720p ligero (≈16 MB); en vertical, 720x1280"},
    # 9-nov-2026: el vertical de los videos de referencia se etiquetó instagram_1x1 porque no había preset de estado de WhatsApp
    "whatsapp_estado": {"nombre": "Estado de WhatsApp", "formato": "9:16", "lufs": -14, "audio_kbps": 128,
                        "maxrate_mbps": 8, "fps_max": 30,
                        "nota": "vertical 1080x1920 con las zonas del estado (barras arriba, responder abajo)"},
    "whatsapp_ligero": {"nombre": "WhatsApp ligera (para mandar)", "formato": None, "lufs": -14, "audio_kbps": 128,
                        "maxrate_mbps": 7, "mb_max": 16, "fps_max": 30,
                        "nota": "formato del proyecto, ~6-8 Mb/s a 1080p, 30 fps, ≤ 16 MB (15 s caben a 1080p)"},
    "evento": {"nombre": "Pantalla de evento", "formato": "16:9", "lufs": -16, "calidad_min": "maxima",
               "audio_kbps": 320, "nota": "1080p máxima calidad, volumen más bajo para sala"},
    "original": {"nombre": "Como está", "formato": None, "lufs": None, "nota": "formato del proyecto"},
}


def modo(calidad: str | None = None) -> str:
    m = (calidad or os.environ.get("DEVEYES_CALIDAD_RENDER") or "normal").strip().lower()
    m = {"rápida": "rapida", "rapido": "rapida", "borrador": "rapida", "máxima": "maxima", "max": "maxima",
         "alta": "maxima"}.get(m, m)
    return m if m in MODOS else "normal"


def perfil(plan, calidad: str | None = None, preview: bool = False, plataforma: str | None = None) -> dict:
    """Codificadores para un plan ya cargado: {modo, codec_int, venc_int, codec, venc}."""
    m = modo(calidad)
    if preview:
        venc_int = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p"]
        cint = "libx264"
        if m != "maxima" and ff.resolver_codec("auto") == "h264_nvenc":
            cint = "h264_nvenc"
            venc_int = ["-c:v", "h264_nvenc", "-preset", "p2", "-rc", "vbr", "-cq", "18", "-b:v", "0",
                        "-profile:v", "high", "-pix_fmt", "yuv420p"]
        codec = ff.resolver_codec(plan.cod["codec"])
        return dict(modo=m, codec_int=cint, venc_int=venc_int, codec=codec,
                    venc=ff.args_salida(ff.args_video(codec, plan.cod["calidad"], plan.cod["preset"], preview=True,
                                                      alto=plan.H)))
    q, qi = plan.cod["calidad"], plan.cod["calidad_int"]
    if m == "maxima":
        cint = ff.resolver_codec(plan.cod["codec_int"])
        venc_int = ff.args_video(cint, qi, "fast", intermedio=True)
        codec = plan.cod["codec"]
        codec = ff.resolver_codec("libx264" if codec == "auto" else codec)
        venc = ff.args_video(codec, q, plan.cod["preset"], alto=plan.H)
    else:
        auto = ff.resolver_codec("auto")
        cint = auto
        if cint == "h264_nvenc":
            venc_int = (["-c:v", "h264_nvenc", "-preset", "p1", "-rc", "vbr", "-cq", f"{qi + 6:g}", "-b:v", "0",
                         "-profile:v", "high", "-pix_fmt", "yuv420p"] if m == "rapida"
                        else ff.args_video(cint, qi, "fast", intermedio=True))
        else:
            venc_int = ["-c:v", "libx264", "-preset", "ultrafast" if m == "rapida" else "fast", "-crf", f"{qi:g}",
                        "-pix_fmt", "yuv420p"]
        codec = ff.resolver_codec(plan.cod["codec"])
        if codec == "h264_nvenc":
            if m == "rapida":
                venc = ["-c:v", "h264_nvenc", "-preset", "p2", "-rc", "vbr", "-cq", f"{q + 9:g}", "-b:v", "0",
                        "-profile:v", "high", "-pix_fmt", "yuv420p"]
            else:
                venc = ff.args_video(codec, q, plan.cod["preset"], alto=plan.H)
        else:
            venc = ["-c:v", "libx264", "-preset", "veryfast" if m == "rapida" else "medium",
                    "-crf", f"{q + (4 if m == 'rapida' else 0):g}", "-pix_fmt", "yuv420p"]
    pl = PLATAFORMAS.get(plataforma or "") or {}
    tope = pl.get("maxrate_mbps")
    if pl.get("mb_max"):   # tope por peso; si la plataforma también tiene techo de tasa, manda el más bajo
        por_peso = max(0.4, (pl["mb_max"] * 8 / max(1.0, plan.total)) * 0.92 - pl.get("audio_kbps", 128) / 1000)
        tope = min(tope, por_peso) if tope else por_peso
    if tope:
        venc = _con_tope(venc, tope)
    venc = ff.args_salida(venc)   # yuv420p, High y etiquetas tv/bt709 (nunca yuvj420p)
    return dict(modo=m, codec_int=cint, venc_int=venc_int, codec=venc[1], venc=venc)


def _con_tope(venc: list, mbps: float) -> list:
    """Agrega (o baja) el techo de bitrate de la salida."""
    v = list(venc)
    for k in ("-maxrate", "-bufsize"):
        if k in v:
            i = v.index(k)
            del v[i:i + 2]
    t = f"{mbps:.2f}M"
    b = f"{2 * mbps:.2f}M"
    i = v.index("-pix_fmt") if "-pix_fmt" in v else len(v)
    return v[:i] + ["-maxrate", t, "-bufsize", b] + v[i:]


def aplicar_plataforma(plan: dict, plataforma: str) -> tuple[dict, list]:
    """Copia del plan (dict) con el formato, el volumen, el audio y el alto máximo de la plataforma."""
    import copy
    p = copy.deepcopy(plan)
    pl = PLATAFORMAS.get(plataforma) or PLATAFORMAS["original"]
    cambios = []
    fmt = pl.get("formato")
    pr = p.setdefault("proyecto", {})
    if fmt:
        from .formatos import PLATAFORMAS_VERTICALES
        w, h = int(pr.get("ancho", 1920)), int(pr.get("alto", 1080))
        actual = "16:9" if w * 9 == h * 16 else "9:16" if w * 16 == h * 9 else "1:1" if w == h else None
        if actual != fmt:
            from videostudio.pipeline.formatos import crear_version
            p, cambios = crear_version(p, fmt, plataforma if plataforma in PLATAFORMAS_VERTICALES else None)
            pr = p.setdefault("proyecto", {})
        elif plataforma == "whatsapp_estado" and pr.get("plataforma") != plataforma:
            pr["plataforma"] = plataforma   # ya es 9:16: solo cambian las zonas seguras (las del estado)
            cambios.append(f"zonas seguras de {pl['nombre']}")
    if pl.get("fps_max") and float(pr.get("fps", 30)) > pl["fps_max"]:
        cambios.append(f"{pr.get('fps')} fps -> {pl['fps_max']} fps (pesa la mitad)")
        pr["fps"] = pl["fps_max"]
    if pl.get("lufs") is not None:
        p.setdefault("mezcla", {})["lufs"] = pl["lufs"]
        cambios.append(f"volumen {pl['lufs']} LUFS")
    if pl.get("audio_kbps"):
        pr.setdefault("codificacion", {})["audio_kbps"] = pl["audio_kbps"]
    return p, cambios


# ====================================================================== tiempo estimado
# segundos de trabajo por segundo de video (1080p, i5-12450H + RTX 3050), medidos el 5-oct-2026 con el tráiler
# (81 s, 73 tomas). Se recalibran solos con cada render (tiempos_render.json, media móvil).
FACTORES = {"rapida": {"tomas": 0.25, "union": 0.04, "final": 0.12},
            "normal": {"tomas": 0.32, "union": 0.06, "final": 0.18},
            "maxima": {"tomas": 0.95, "union": 0.12, "final": 0.85}}
FIJO_S = 3.0


def _ruta_calib() -> str:
    base = os.environ.get("DEVEYES_LOG_DIR") or os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"),
                                                          "DevEyesStudio")
    return os.path.join(base, "tiempos_render.json")


def _factores(m: str) -> dict:
    f = dict(FACTORES[m])
    try:
        with open(_ruta_calib(), encoding="utf-8") as fh:
            f.update({k: float(v) for k, v in (json.load(fh).get(m) or {}).items() if k in f})
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return f


def calibrar(m: str, etapa_s: dict, seg_video: dict):
    """Actualiza los factores con un render real: etapa_s = segundos por etapa, seg_video = segundos de video
    REALMENTE procesados en cada etapa (sin lo que vino de caché)."""
    try:
        ruta = _ruta_calib()
        try:
            with open(ruta, encoding="utf-8") as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            d = {}
        f = d.setdefault(m, {})
        for k in ("tomas", "union", "final"):
            sv = seg_video.get(k) or 0
            if sv >= 5 and etapa_s.get(k):
                nuevo = etapa_s[k] / sv
                f[k] = round(0.7 * float(f.get(k, FACTORES[m][k])) + 0.3 * nuevo, 4)
        os.makedirs(os.path.dirname(ruta), exist_ok=True)
        with open(ruta, "w", encoding="utf-8") as fh:
            json.dump(d, fh, indent=1)
    except Exception:  # noqa: BLE001  (la calibración nunca rompe un render)
        pass


def estimar(ruta_plan: str, calidad: str | None = None, preview: bool = False, cache_dir: str | None = None) -> dict:
    """Tiempo estimado del render con la caché actual: {modo, segundos, frio_s, tomas_nuevas, tomas, ...}."""
    from .cache import Cache
    from .plan import cargar_plan
    from .video import preparar_tomas
    plan, _ = cargar_plan(ruta_plan)
    m = modo(calidad)
    raiz = os.path.abspath(cache_dir) if cache_dir else Cache().raiz
    if preview:
        from .render import escala_preview, escalar_plan
        escalar_plan(plan, escala_preview())
        raiz = os.path.join(raiz, "preview")
    cache = Cache(raiz)
    pf = perfil(plan, m, preview=preview)
    grupos = preparar_tomas(plan, cache, pf["venc_int"])
    unicas = {t.key: t for g in grupos for t in g}
    faltan = [t for t in unicas.values() if not os.path.exists(t.out)]
    f = _factores(m)
    escala_px = (plan.W * plan.H) / (1920 * 1080)
    seg_tomas = sum(t.frames for t in faltan) / plan.fps
    seg_tot = sum(t.frames for t in unicas.values()) / plan.fps
    # pasada final por segmentos con caché (render inteligente): sin tomas nuevas suele cambiar 1-2 segmentos
    seg_final = plan.total if seg_tot <= 0 else min(plan.total, max(0.2 * plan.total, 1.5 * plan.total * seg_tomas / seg_tot))
    s = FIJO_S + escala_px * (f["tomas"] * seg_tomas + f["union"] * min(seg_tomas, plan.total) + f["final"] * seg_final)
    frio = FIJO_S + escala_px * (f["tomas"] * seg_tot + f["union"] * plan.total + f["final"] * plan.total)
    return {"modo": m, "segundos": round(s, 1), "frio_s": round(frio, 1), "tomas": len(unicas),
            "tomas_nuevas": len(faltan), "segundos_final_nuevos": round(seg_final, 2), "duracion": plan.total,
            "nvenc": ff.resolver_codec("auto") == "h264_nvenc"}
