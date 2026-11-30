# -*- coding: utf-8 -*-
"""Ingesta universal de metraje crudo: un proxy por archivo, compartido por la toma clásica y la toma por cuadro.

Un video de teléfono puede venir en HDR (HLG/PQ, bt2020), con cuadros de duración variable (VFR), girado por metadatos,
en 10 bits, con medidas impares o sin audio. `analizar` lo detecta con ffprobe y, si `requiere` un proxy, `preparar`
crea UNO por archivo y lo cachea en `<caché>/ingesta/<hash>_<fps>.mp4`: SDR bt709 (HDR con tone mapping «hable»), CFR,
rotación aplicada, rango limitado, 8 bits con dither, medidas pares, x264 crf 14 (GOP de 1 s: el compositor salta
rápido) y audio 48 kHz estéreo AAC 256k (mono duplicado; sin audio, silencio).

    from videostudio.cuadro import ingesta
    info = ingesta.analizar("media/iphone.mov")      # {"hdr": True, "vfr": True, "rotacion": 90, ...}
    if ingesta.requiere("media/iphone.mov"):
        proxy = ingesta.preparar("media/iphone.mov", fps=30)
    ingesta.ruta_efectiva("media/iphone.mov", fps=30)  # el proxy si ya existe; si no, la misma ruta (sin ffmpeg)
    n = ingesta.preparar_plan(plan, log=print)          # cambia sh.src y las rutas de `fuentes` al proxy

Un archivo «normal» (SDR, CFR, sin girar, 8 bits, medidas pares) NO lleva proxy: la ruta no cambia y las claves de la
caché quedan idénticas a las de antes. El rango completo (yuvj) solo no obliga a un proxy: la pasada final ya lo lleva
a rango tv y el compositor lo decodifica con `in_range=auto`.
"""
from __future__ import annotations

import functools
import glob
import json
import os
import subprocess

VERSION_INGESTA = "i1.0"   # súbelo si cambia la receta del proxy (invalida los proxies)
_HDR_TRC = ("arib-std-b67", "smpte2084")
_EXT_IMAGEN = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif")
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# tone mapping HDR -> SDR (receta del contrato §1.3); la entrada se lee de las etiquetas del cuadro
FILTRO_HDR = ("zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=hable:desat=0,"
              "zscale=t=bt709:m=bt709:r=tv")


# ====================================================================== análisis
def _cache_raiz(cache_dir: str | None) -> str:
    from videostudio.engine.cache import CACHE_DEFECTO
    return os.path.abspath(cache_dir or os.environ.get("DEVEYES_CACHE") or CACHE_DEFECTO)


def _fps(txt) -> float:
    try:
        a, b = str(txt).split("/")
        return float(a) / float(b) if float(b) else 0.0
    except (ValueError, ZeroDivisionError):
        try:
            return float(txt)
        except (TypeError, ValueError):
            return 0.0


def _ffprobe(args: list, timeout: float = 60) -> dict:
    from videostudio.engine.ffmpeg import FFPROBE
    p = subprocess.run([FFPROBE, "-v", "error", *args, "-of", "json"], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=timeout, creationflags=_NO_WINDOW)
    if p.returncode != 0:
        raise RuntimeError(f"ffprobe no pudo leer el archivo: {p.stderr.strip()[-200:]}")
    return json.loads(p.stdout or "{}")


def _vfr_por_paquetes(ruta: str, fps_nominal: float) -> tuple[bool, float]:
    """Duraciones de cuadro irregulares en los primeros ~10 s (pts ordenados). → (vfr, fps_medio)."""
    try:
        d = _ffprobe(["-select_streams", "v:0", "-read_intervals", "%+10", "-show_entries", "packet=pts_time", ruta])
    except Exception:  # noqa: BLE001
        return False, fps_nominal
    pts = sorted(float(p["pts_time"]) for p in d.get("packets", []) if p.get("pts_time") not in (None, "N/A"))
    if len(pts) < 8:
        return False, fps_nominal
    dif = [b - a for a, b in zip(pts, pts[1:])]
    dif_ok = sorted(x for x in dif if x > 1e-6)
    if not dif_ok:
        return True, fps_nominal
    med = dif_ok[len(dif_ok) // 2]
    raras = sum(1 for x in dif if abs(x - med) > 0.2 * med)
    fps_medio = (len(pts) - 1) / max(pts[-1] - pts[0], 1e-6)
    return raras > max(1, 0.02 * len(dif)), fps_medio


@functools.lru_cache(maxsize=256)
def _analizar(ruta: str, tam, mtime) -> dict:
    info = {"ruta": ruta, "imagen": False, "video": False, "ancho": 0, "alto": 0, "fps": 0.0, "fps_medio": 0.0,
            "duracion": 0.0, "rotacion": 0, "vfr": False, "hdr": False, "bt2020": False, "rango_completo": False,
            "bits": 8, "pix_fmt": "", "impar": False, "audio": None, "codec": ""}
    if os.path.splitext(ruta)[1].lower() in _EXT_IMAGEN:
        info["imagen"] = True
        return info
    d = _ffprobe(["-show_format", "-show_streams", ruta])
    vs = [s for s in d.get("streams", []) if s.get("codec_type") == "video"
          and not (s.get("disposition") or {}).get("attached_pic")]
    aus = [s for s in d.get("streams", []) if s.get("codec_type") == "audio"]
    try:
        info["duracion"] = float((d.get("format") or {}).get("duration") or 0.0)
    except (TypeError, ValueError):
        info["duracion"] = 0.0
    if aus:
        a = aus[0]
        info["audio"] = {"canales": int(a.get("channels") or 0), "sr": int(a.get("sample_rate") or 0),
                         "codec": a.get("codec_name", "")}
    if not vs:
        return info
    v = vs[0]
    info["video"] = True
    info["codec"] = v.get("codec_name", "")
    info["ancho"], info["alto"] = int(v.get("width") or 0), int(v.get("height") or 0)
    pf = str(v.get("pix_fmt") or "")
    info["pix_fmt"] = pf
    info["rango_completo"] = pf.startswith("yuvj") or v.get("color_range") == "pc"
    bits = 8
    for b in (16, 14, 12, 10, 9):
        if f"p{b}" in pf or pf.endswith(f"{b}le") or pf.endswith(f"{b}be"):
            bits = b
            break
    try:
        bits = max(bits, int(v.get("bits_per_raw_sample") or 0))
    except (TypeError, ValueError):
        pass
    info["bits"] = bits
    trc, prim = str(v.get("color_transfer") or ""), str(v.get("color_primaries") or "")
    info["hdr"] = trc in _HDR_TRC
    info["bt2020"] = prim == "bt2020" or str(v.get("color_space") or "").startswith("bt2020")
    info["color"] = {"transfer": trc, "primarias": prim, "matriz": v.get("color_space") or "",
                     "rango": v.get("color_range") or ""}
    rot = 0
    try:
        rot = int(float((v.get("tags") or {}).get("rotate", 0) or 0))
    except (TypeError, ValueError):
        rot = 0
    for sd in v.get("side_data_list") or []:
        if "rotation" in sd:
            try:
                rot = int(round(float(sd["rotation"])))
            except (TypeError, ValueError):
                pass
    info["rotacion"] = rot % 360
    r, avg = _fps(v.get("r_frame_rate")), _fps(v.get("avg_frame_rate"))
    info["fps"] = r or avg
    info["fps_medio"] = avg or r
    vfr = bool(r and avg and abs(r - avg) / r > 0.01)
    vfr_p, fps_med = _vfr_por_paquetes(ruta, r or avg or 30.0)
    info["vfr"] = vfr or vfr_p
    if vfr_p and fps_med:
        info["fps_medio"] = fps_med
    w, h = info["ancho"], info["alto"]
    info["impar"] = bool(w % 2 or h % 2)
    return info


def analizar(ruta: str) -> dict:
    """Qué trae un archivo: {imagen, video, ancho, alto, fps, fps_medio, duracion, rotacion, vfr, hdr, bt2020,
    rango_completo, bits, pix_fmt, impar, audio: {canales, sr, codec} | None, codec, color}. Cacheado por
    (ruta, tamaño, fecha). Un archivo que no existe o no se puede leer → {"error": ...}."""
    ruta = os.path.abspath(str(ruta))
    try:
        st = os.stat(ruta)
    except OSError as e:
        return {"ruta": ruta, "error": f"no existe: {e}"}
    try:
        return dict(_analizar(ruta, st.st_size, st.st_mtime_ns))
    except Exception as e:  # noqa: BLE001
        return {"ruta": ruta, "error": str(e)[-200:]}


def motivos(info: dict) -> list[str]:
    """Razones por las que un archivo necesita proxy (vacío = no necesita)."""
    if not info or info.get("error") or info.get("imagen") or not info.get("video"):
        return []
    m = []
    if info.get("hdr"):
        m.append(f"HDR ({(info.get('color') or {}).get('transfer')})")
    if info.get("vfr"):
        m.append("cuadros de duración variable (VFR)")
    if info.get("rotacion"):
        m.append(f"girado {info['rotacion']}° en metadatos")
    if info.get("bits", 8) > 8:
        m.append(f"{info['bits']} bits")
    if info.get("impar"):
        m.append(f"medidas impares ({info['ancho']}x{info['alto']})")
    return m


def requiere(ruta: str) -> bool:
    """True si el archivo necesita proxy (HDR, VFR, rotación, > 8 bits o medidas impares)."""
    return bool(motivos(analizar(ruta)))


# ====================================================================== proxy
def _hash_fuente(ruta: str) -> str:
    from videostudio.engine.cache import clave, id_archivo
    return clave("ingesta", VERSION_INGESTA, id_archivo(os.path.abspath(ruta)))


def fps_proxy(info: dict, fps: int | float = 30) -> int:
    """fps del proxy: el del plan; si la fuente trae ≥ 1.5× más (60 fps de teléfono), se conserva redondeada para
    no perder cuadros en cámara lenta."""
    f = int(round(float(fps or 30)))
    nat = float(info.get("fps_medio") or info.get("fps") or 0)
    if nat >= 1.5 * f:
        return int(round(nat))
    return f


def ruta_proxy(ruta: str, fps: int, cache_dir: str | None = None) -> str:
    return os.path.join(_cache_raiz(cache_dir), "ingesta", f"{_hash_fuente(ruta)}_{int(fps)}.mp4")


def filtro_proxy(info: dict, fps: int) -> str:
    """Cadena -vf del proxy (la rotación la aplica ffmpeg solo: autorotate)."""
    partes = []
    if info.get("hdr"):
        partes.append(FILTRO_HDR)
        partes.append("format=yuv420p")
    else:
        partes.append("scale=in_range=auto:out_range=tv:in_color_matrix=auto:out_color_matrix=bt709:"
                      "flags=accurate_rnd+full_chroma_int")
        partes.append("format=yuv420p")
    partes.append("scale=trunc(iw/2)*2:trunc(ih/2)*2:flags=lanczos")
    partes.append(f"fps={int(fps)}")
    partes.append("setparams=range=tv:colorspace=bt709:color_primaries=bt709:color_trc=bt709")
    return ",".join(partes)


def args_proxy(ruta: str, info: dict, fps: int, salida: str) -> list:
    entrada = ["-i", ruta]
    audio = info.get("audio")
    if not audio:
        entrada += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
    a = ["-map", "0:v:0", "-map", "0:a:0" if audio else "1:a:0"]
    v = ["-vf", filtro_proxy(info, fps), "-fps_mode", "cfr", "-r", str(int(fps)),
         "-c:v", "libx264", "-preset", "fast", "-crf", "14", "-g", str(int(fps)), "-pix_fmt", "yuv420p",
         "-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]
    au = ["-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2"]
    dur = float(info.get("duracion") or 0.0)
    t = ["-t", f"{dur:.6f}"] if dur > 0 else ["-shortest"]
    return entrada + a + v + au + t + ["-movflags", "+faststart", salida]


def preparar(ruta: str, *, fps: int = 30, cache_dir: str | None = None, progreso=None) -> str:
    """Crea (si falta) el proxy de `ruta` y devuelve su ruta. Si el archivo no necesita proxy, devuelve `ruta`.
    `progreso(fraccion)` opcional. Cancelable (ffmpeg registrado en la tarea)."""
    ruta = os.path.abspath(str(ruta))
    info = analizar(ruta)
    if not motivos(info):
        return ruta
    f = fps_proxy(info, fps)
    out = ruta_proxy(ruta, f, cache_dir)
    if os.path.exists(out):
        return out
    os.makedirs(os.path.dirname(out), exist_ok=True)
    from videostudio.engine import ffmpeg as ff
    from videostudio.engine.cache import Cache
    tmp = Cache.tmp_de(out)
    try:
        ff.run(args_proxy(ruta, info, f, tmp), desc=f"ingesta de {os.path.basename(ruta)}",
               total_s=float(info.get("duracion") or 0) or None, progreso=progreso)
        Cache.publicar(tmp, out)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
    _escribir_indice(out, ruta, info, f)
    return out


def _escribir_indice(proxy: str, ruta: str, info: dict, fps: int):
    meta = {"formato": "deveyes-ingesta/1", "version": VERSION_INGESTA, "fuente": ruta, "proxy": proxy, "fps": fps,
            "motivos": motivos(info), "analisis": {k: v for k, v in info.items() if k != "ruta"}}
    p = os.path.splitext(proxy)[0] + ".json"
    tmp = p + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(meta, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, p)
    except OSError:
        pass


def ruta_efectiva(ruta: str, fps: int | float | None = None, cache_dir: str | None = None) -> str:
    """El proxy de `ruta` si YA existe (barato: solo busca archivos; nunca corre ffmpeg); si no, `ruta` tal cual.
    Con `fps`, busca el proxy de ese fps (o el de fps nativo conservado); sin `fps`, cualquiera (prefiere 30)."""
    if not ruta or os.path.splitext(str(ruta))[1].lower() in _EXT_IMAGEN:
        return ruta
    try:
        base = os.path.join(_cache_raiz(cache_dir), "ingesta", _hash_fuente(ruta))
    except Exception:  # noqa: BLE001
        return ruta
    cands = []
    if fps:
        cands.append(f"{base}_{int(round(float(fps)))}.mp4")
    cands.append(f"{base}_30.mp4")
    for c in cands:
        if os.path.exists(c):
            return c
    otros = [o for o in sorted(glob.glob(glob.escape(base) + "_*.mp4")) if ".tmp" not in os.path.basename(o)]
    return otros[0] if otros else ruta


def es_proxy(ruta: str, cache_dir: str | None = None) -> bool:
    try:
        d = os.path.dirname(os.path.abspath(ruta))
        return os.path.basename(d) == "ingesta" and os.path.exists(os.path.splitext(ruta)[0] + ".json")
    except Exception:  # noqa: BLE001
        return False


def huella(ruta: str) -> list:
    """Lo que la ingesta aporta a una clave de caché: versión de la receta y si `ruta` es un proxy o directa."""
    if not ruta:
        return [VERSION_INGESTA, None]
    return [VERSION_INGESTA, "proxy" if es_proxy(ruta) else "directo"]


def preparar_plan(plan, log=print, *, cache_dir: str | None = None, progreso=None) -> int:
    """Pasa las tomas (`sh.src`) y las rutas de `fuentes` del plan crudo (clips de pistas libres, efectos) a sus
    proxies, preparando los que falten. Devuelve cuántos archivos usan proxy. Un plan con fuentes normales no cambia.
    `progreso(etapa, fraccion)` con etapa «ingesta»."""
    fps = int(getattr(plan, "fps", 30) or 30)
    usados: dict[str, str] = {}
    pend: list[str] = []
    rutas = []
    for g in getattr(plan, "grupos", None) or []:
        for sh in g.tomas:
            if sh.src and not sh.negro:
                rutas.append(sh.src)
    raw = getattr(plan, "raw", None) or {}
    base = getattr(plan, "base_dir", "") or ""
    fu = raw.get("fuentes") or {}
    abs_alias = {}
    for alias, v in fu.items():
        r = v if isinstance(v, str) else (v.get("ruta") if isinstance(v, dict) else None)
        if not r:
            continue
        r = os.path.expandvars(os.path.expanduser(r))
        ra = os.path.normpath(r if os.path.isabs(r) else os.path.join(base, r))
        abs_alias[alias] = ra
        rutas.append(ra)
    for r in rutas:
        if r in usados or r in pend:
            continue
        if es_proxy(r) or not os.path.isfile(r) or not requiere(r):
            usados[r] = r
        else:
            pend.append(r)
    for i, r in enumerate(pend):
        info = analizar(r)
        out = ruta_proxy(r, fps_proxy(info, fps), cache_dir)
        if not os.path.exists(out):
            log(f"   ingesta: {os.path.basename(r)} → proxy ({', '.join(motivos(info))})")

        def pr(f, i=i):
            if progreso:
                progreso("ingesta", (i + f) / max(1, len(pend)))
        usados[r] = preparar(r, fps=fps, cache_dir=cache_dir, progreso=pr)
    for g in getattr(plan, "grupos", None) or []:
        for sh in g.tomas:
            if sh.src and usados.get(sh.src, sh.src) != sh.src:
                sh.src = usados[sh.src]
    for alias, ra in abs_alias.items():
        nuevo = usados.get(ra, ra)
        if nuevo != ra:
            v = fu[alias]
            fu[alias] = nuevo if isinstance(v, str) else {**v, "ruta": nuevo}
    if progreso and pend:
        progreso("ingesta", 1.0)
    return sum(1 for r, p in usados.items() if p != r)
