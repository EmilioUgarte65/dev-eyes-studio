# -*- coding: utf-8 -*-
"""Pistas libres y composición por capas (paridad con Premiere / After Effects).

El plan clásico tiene UNA pista de video secuencial (V1 = `timeline`, grupos de tomas) y capas de texto/imagen
(`overlays`). Este módulo agrega, de forma aditiva, la lista `clips` del plan: clips libres en cualquier pista
(V2, V3… con huecos) y en pistas de audio (A1, A2…), cada uno con su punto de entrada en la fuente:

    {"id": "c1", "tipo": "video", "pista": 2, "fuente": "A", "inicio": 12.0, "en": 3.5, "dur": 4.0,
     "opacidad": 0.8, "fusion": "pantalla", "escala": 0.5, "x": 400, "y": -200,
     "mascaras": [{"tipo": "elipse", "x": .1, "y": .1, "w": .8, "h": .8, "feather": 40}],
     "mate": {"clip": "c0", "tipo": "luma"}}
    {"id": "a1", "tipo": "audio", "pista": 1, "fuente": "A", "inicio": 12.0, "en": 3.5, "dur": 4.0,
     "volumen": 1.0, "volumen_kf": [{"t": 0, "v": 0}, {"t": 1, "v": 1}], "enlace": "c1"}
    {"id": "aj", "tipo": "ajuste", "pista": 3, "en": 2, "dur": 3, "ajuste": {"contraste": 1.3, "byn": true}}
    {"id": "n1", "tipo": "secuencia", "pista": 2, "secuencia": "intro", "inicio": 0, "en": 0, "dur": 5}

Render: `componer_capas` recibe la base ya unida (V1) y compone encima, en orden de pista, cada clip de video,
imagen o secuencia anidada (precomp), con su transformación, opacidad (y sus keyframes), máscaras (rectángulo,
elipse y pluma, con feather, invertir y keyframes), modo de fusión, mate de pista (alfa o luma) y capas de
ajuste (efecto aplicado a todo lo que está debajo). Después la pasada final del motor pone look, textos e
imágenes encima de todo, como antes. `mezclar_audio_capas` suma los clips de audio (volumen con keyframes,
fundidos, velocidad) al audio del motor. Sin `clips` en el plan, las dos funciones devuelven su entrada tal cual
(el render de un plan clásico no cambia en nada).
"""
from __future__ import annotations

import copy
import json
import math
import os
from videostudio import legado as _legado
import threading

from . import ffmpeg as ff
from . import recorte as _rec
from .cache import Cache, clave, id_archivo
from .plan import interpolar

TIPOS_VIDEO = ("video", "imagen", "secuencia")
IMAGEN_EXT = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif")
# modos de fusión del plan (español) -> all_mode del filtro blend de ffmpeg
FUSION = {"normal": None, "multiplicar": "multiply", "pantalla": "screen", "superponer": "overlay",
          "agregar": "addition", "aclarar": "lighten", "oscurecer": "darken", "diferencia": "difference",
          "luz_suave": "softlight", "luz_fuerte": "hardlight", "exclusion": "exclusion",
          "sobreexponer": "dodge", "subexponer": "burn"}
_local = threading.local()      # secuencias en curso (evita ciclos al anidar)


# ====================================================================== utilidades
def clips_de(raw: dict) -> list[dict]:
    return [c for c in (raw.get("clips") or []) if isinstance(c, dict) and not c.get("deshabilitado")]


def _tipo(c: dict) -> str:
    return c.get("tipo") or "video"


def _abs(base_dir: str, p: str) -> str:
    p = os.path.expandvars(os.path.expanduser(str(p)))
    return os.path.normpath(_legado.ruta_asset(p if os.path.isabs(p) else os.path.join(base_dir, p)))


def fuente(raw: dict, base_dir: str, alias: str) -> tuple[str | None, object]:
    """(ruta_abs, recorte) de un alias de `fuentes` (o de una ruta)."""
    fu = raw.get("fuentes") or {}
    if alias in fu:
        v = fu[alias]
        ruta, rec = (v, 0) if isinstance(v, str) else (v.get("ruta"), v.get("recorte", 0))
        try:
            rec = _rec.normalizar(rec)
        except ValueError:
            rec = 0
        return _abs(base_dir, ruta), rec
    if alias:
        r = _abs(base_dir, alias)
        return (r, 0) if os.path.exists(r) else (None, 0)
    return None, 0


def _dims(ruta: str) -> tuple[int, int]:
    try:
        from PIL import Image
        if ruta.lower().endswith(IMAGEN_EXT):
            with Image.open(ruta) as im:
                return im.width, im.height
    except Exception:
        pass
    try:
        d = ff.probe(ruta)
        v = next(s for s in d.get("streams", []) if s.get("codec_type") == "video")
        w, h = int(v["width"]), int(v["height"])
        rot = abs(int((v.get("tags") or {}).get("rotate", 0) or 0))
        for sd in v.get("side_data_list") or []:
            rot = abs(int(sd.get("rotation", rot) or rot))
        return (h, w) if rot in (90, 270) else (w, h)
    except Exception:
        return 1920, 1080


def _tiene_audio(ruta: str) -> bool:
    try:
        return any(s.get("codec_type") == "audio" for s in ff.probe(ruta).get("streams", []))
    except Exception:
        return False


def _par(x: float) -> int:
    return max(2, int(round(x / 2.0)) * 2)


def _consumo(c: dict) -> float:
    return float(c.get("dur", 0)) * float(c.get("velocidad", 1.0) or 1.0)


# ====================================================================== secuencias anidadas (precomp)
CLAVES_SECUENCIA = ("timeline", "overlays", "efectos", "flashes", "sfx", "musica", "voz", "clips", "marcadores",
                    "area_trabajo", "ritmo", "mezcla")


def plan_de_secuencia(raw: dict, sid: str, base_dir: str) -> dict | None:
    """Plan completo de la secuencia `sid` (guardada en `secuencias`), con las rutas de fuentes absolutas para
    poder escribirlo en la caché. None si no existe."""
    sec = next((s for s in raw.get("secuencias") or [] if isinstance(s, dict) and s.get("id") == sid), None)
    if sec is None:
        return None
    sub = {k: copy.deepcopy(v) for k, v in raw.items() if k not in CLAVES_SECUENCIA + ("secuencias", "secuencia")}
    for k in CLAVES_SECUENCIA:
        if k in sec:
            sub[k] = copy.deepcopy(sec[k])
    # el look, la franja, la marca de agua y los fundidos del proyecto los pone la secuencia que la contiene
    # (si no, se aplicarían dos veces); la secuencia anidada puede definir los suyos en su propio "proyecto"
    base_pr = {k: v for k, v in copy.deepcopy(raw.get("proyecto") or {}).items()
               if k not in ("duracion", "letterbox", "look", "marca_agua")}
    base_pr.update(fundido_entrada=0, fundido_salida=0)
    sub["proyecto"] = {**base_pr, **copy.deepcopy(sec.get("proyecto") or {})}
    sub["proyecto"].pop("duracion", None)
    fu = {}
    for a, v in (raw.get("fuentes") or {}).items():
        if isinstance(v, str):
            fu[a] = _abs(base_dir, v)
        else:
            fu[a] = {**v, "ruta": _abs(base_dir, v.get("ruta", ""))}
    sub["fuentes"] = fu
    if isinstance(sub.get("tipografias"), dict):
        sub["tipografias"] = {k: (_abs(base_dir, v) if os.path.exists(_abs(base_dir, v)) else v)
                              for k, v in sub["tipografias"].items()}
    sub["secuencias"] = [s for s in raw.get("secuencias") or [] if isinstance(s, dict) and s.get("id") != sid]
    return sub


def render_secuencia(raw: dict, sid: str, base_dir: str, cache: Cache, preview: bool, escala: float | None,
                     log=print) -> str | None:
    """Renderiza la secuencia `sid` a un MP4 de la caché (con audio) y devuelve su ruta."""
    en_curso = getattr(_local, "pila", None)
    if en_curso is None:
        en_curso = _local.pila = []
    if sid in en_curso:
        log(f"   aviso: la secuencia '{sid}' se contiene a sí misma; se omite")
        return None
    sub = plan_de_secuencia(raw, sid, base_dir)
    if sub is None:
        log(f"   aviso: no existe la secuencia '{sid}'")
        return None
    if not sub.get("timeline"):
        return None
    k = clave("secuencia", sub, preview, escala)
    out = cache.ruta("secuencias", k, ".mp4")
    if os.path.exists(out):
        return out
    os.makedirs(os.path.dirname(out), exist_ok=True)
    ruta_sub = cache.ruta("secuencias", k, ".plan.json")
    with open(ruta_sub, "w", encoding="utf-8") as fh:
        json.dump(sub, fh, ensure_ascii=False, indent=1)
    from .render import render
    en_curso.append(sid)
    try:
        raiz = os.path.dirname(cache.raiz) if preview else cache.raiz
        render(ruta_sub, out, cache_dir=raiz, preview=preview, escala=escala, log=lambda *a: None)
    finally:
        en_curso.pop()
    return out if os.path.exists(out) else None


# ====================================================================== máscaras (PIL)
def _kf(c: dict, lista: str, prop_origen: str = "v") -> list:
    return [{"t": float(k.get("t", 0)), "v": k.get(prop_origen), "ease": k.get("ease")} for k in c.get(lista) or []
            if k.get(prop_origen) is not None]


def opacidad_en(c: dict, tl: float) -> float:
    return max(0.0, min(1.0, interpolar(_kf(c, "opacidad_kf"), "v", tl, float(c.get("opacidad", 1.0)))))


def _mascara_en(m: dict, tl: float) -> dict:
    """Valores de una máscara en el segundo local tl (keyframes sobre x, y, w, h, feather, opacidad, expansion)."""
    kfs = m.get("keyframes") or []
    out = dict(m)
    for p in ("x", "y", "w", "h", "feather", "opacidad", "expansion"):
        if p in m or any(p in k for k in kfs):
            out[p] = interpolar(kfs, p, tl, float(m.get(p, {"opacidad": 1.0}.get(p, 0.0))))
    pts = m.get("puntos")
    kp = [k for k in kfs if k.get("puntos")]
    if pts and kp:                           # puntos animados: se interpolan punto a punto
        kp = sorted(kp, key=lambda k: k["t"])
        if tl <= kp[0]["t"]:
            out["puntos"] = kp[0]["puntos"]
        elif tl >= kp[-1]["t"]:
            out["puntos"] = kp[-1]["puntos"]
        else:
            for a, b in zip(kp, kp[1:]):
                if a["t"] <= tl < b["t"] and len(a["puntos"]) == len(b["puntos"]):
                    p = (tl - a["t"]) / max(1e-9, b["t"] - a["t"])
                    out["puntos"] = [[pa[0] + (pb[0] - pa[0]) * p, pa[1] + (pb[1] - pa[1]) * p]
                                     for pa, pb in zip(a["puntos"], b["puntos"])]
                    break
    return out


def _suavizar(pts: list, n: int = 8) -> list:
    """Catmull-Rom cerrado: la pluma con `suave: true` pasa por los puntos con curvas."""
    if len(pts) < 3:
        return pts
    out = []
    L = len(pts)
    for i in range(L):
        p0, p1, p2, p3 = pts[(i - 1) % L], pts[i], pts[(i + 1) % L], pts[(i + 2) % L]
        for s in range(n):
            t = s / n
            t2, t3 = t * t, t * t * t
            out.append(tuple(0.5 * ((2 * p1[j]) + (-p0[j] + p2[j]) * t + (2 * p0[j] - 5 * p1[j] + 4 * p2[j] - p3[j]) * t2
                                    + (-p0[j] + 3 * p1[j] - 3 * p2[j] + p3[j]) * t3) for j in (0, 1)))
    return out


def dibujar_mascara(mascaras: list, w: int, h: int, tl: float, opacidad: float = 1.0):
    """Imagen 'L' (0-255) de w×h: combinación de máscaras en el instante tl, por la opacidad del clip."""
    from PIL import Image, ImageChops, ImageDraw, ImageFilter
    ms = [m for m in mascaras or [] if isinstance(m, dict)]
    hay_suma = any((m.get("modo") or "sumar") == "sumar" for m in ms)
    acum = Image.new("L", (w, h), 0 if (ms and hay_suma) else 255)
    for m0 in ms:
        m = _mascara_en(m0, tl)
        capa = Image.new("L", (w, h), 0)
        d = ImageDraw.Draw(capa)
        tipo = m.get("tipo", "rect")
        e = float(m.get("expansion", 0) or 0)
        if tipo in ("rect", "elipse"):
            x0, y0 = float(m.get("x", 0)) * w - e, float(m.get("y", 0)) * h - e
            x1, y1 = x0 + float(m.get("w", 1)) * w + 2 * e, y0 + float(m.get("h", 1)) * h + 2 * e
            caja = [min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)]
            (d.ellipse if tipo == "elipse" else d.rectangle)(caja, fill=255)
        elif tipo == "pluma":
            pts = [(float(p[0]) * w, float(p[1]) * h) for p in m.get("puntos") or []]
            if m.get("suave"):
                pts = _suavizar(pts)
            if len(pts) >= 3:
                d.polygon(pts, fill=255)
        f = float(m.get("feather", 0) or 0)
        if f > 0.5:
            capa = capa.filter(ImageFilter.GaussianBlur(f / 2))
        op = max(0.0, min(1.0, float(m.get("opacidad", 1.0))))
        if op < 1:
            capa = capa.point(lambda v, op=op: int(v * op))
        if m.get("invertir"):
            capa = ImageChops.invert(capa)
        modo = m.get("modo") or "sumar"
        if modo == "restar":
            acum = ImageChops.subtract(acum, capa)
        elif modo == "intersectar":
            acum = ImageChops.darker(acum, capa)
        else:
            acum = ImageChops.lighter(acum, capa)
    if opacidad < 0.999:
        acum = acum.point(lambda v: int(v * opacidad))
    return acum


def _animada(c: dict) -> bool:
    return bool(c.get("opacidad_kf")) or any((m or {}).get("keyframes") for m in c.get("mascaras") or [])


def preparar_mascara(c: dict, w: int, h: int, fps: int, cache: Cache) -> tuple[list, str] | None:
    """Argumentos de entrada ffmpeg de la máscara de alfa del clip (PNG fijo o secuencia de PNG) o None si el clip
    es opaco. Caché por contenido."""
    ms = c.get("mascaras") or []
    op = float(c.get("opacidad", 1.0))
    if not ms and op >= 0.999 and not c.get("opacidad_kf"):
        return None
    dur = float(c.get("dur", 1))
    k = clave("mascara", ms, op, c.get("opacidad_kf"), w, h, fps, dur if _animada(c) else 0)
    carpeta = os.path.join(cache.raiz, "mascaras")
    os.makedirs(carpeta, exist_ok=True)
    if not _animada(c):
        out = os.path.join(carpeta, k + ".png")
        if not os.path.exists(out):
            tmp = Cache.tmp_de(out)
            dibujar_mascara(ms, w, h, 0.0, op).save(tmp, compress_level=1)
            Cache.publicar(tmp, out)
        return ["-loop", "1", "-framerate", str(fps), "-t", f"{dur:.4f}", "-i", out], out
    d = os.path.join(carpeta, k)
    n = max(1, int(math.ceil(dur * fps)))
    listo = os.path.join(d, "listo")
    if not os.path.exists(listo):
        os.makedirs(d, exist_ok=True)
        for i in range(n):
            tl = i / fps
            dibujar_mascara(ms, w, h, tl, opacidad_en(c, tl)).save(os.path.join(d, f"{i:05d}.png"), compress_level=1)
        open(listo, "w").close()
    return ["-framerate", str(fps), "-i", os.path.join(d, "%05d.png")], d


# ====================================================================== composición de video
def _geometria(c: dict, sw: int, sh: int, W: int, H: int, s: float) -> tuple[int, int, float, float]:
    """(cw, ch, cx, cy): tamaño escalado del clip y centro en el lienzo W×H. escala 1 = ajustado al cuadro."""
    fit = min(W / max(1, sw), H / max(1, sh))
    e = float(c.get("escala", 1.0) or 1.0)
    cw, ch = _par(sw * fit * e), _par(sh * fit * e)
    cx = W / 2 + float(c.get("x", 0) or 0) * s
    cy = H / 2 + float(c.get("y", 0) or 0) * s
    return cw, ch, cx, cy


def _ajuste_filtros(aj: dict, s: float) -> list[str]:
    """Filtros de una capa de ajuste (se aplican a todo lo que está debajo)."""
    f = []
    con, sat, bri = aj.get("contraste"), aj.get("saturacion"), aj.get("brillo")
    if con is not None or sat is not None or bri is not None:
        f.append(f"eq=contrast={float(con if con is not None else 1):.4f}:saturation={float(sat if sat is not None else 1):.4f}"
                 f":brightness={float(bri if bri is not None else 0):.4f}")
    if aj.get("byn"):
        f.append("hue=s=0")
    if aj.get("tono"):
        f.append(f"hue=h={float(aj['tono']):.2f}")
    if aj.get("desenfoque"):
        f.append(f"gblur=sigma={max(0.5, float(aj['desenfoque']) * s):.2f}")
    if aj.get("invertir"):
        f.append("negate")
    if aj.get("vineta"):
        f.append("vignette=angle=PI/4")
    if aj.get("nitidez"):
        f.append(f"unsharp=5:5:{float(aj['nitidez']):.2f}")
    return f


def _en_rango(c: dict, a: float | None, b: float | None) -> bool:
    if a is None:
        return True
    en, d = float(c.get("en", 0)), float(c.get("dur", 0))
    return en < b and en + d > a


def componer_capas(ruta_plan: str, plan, base: str, cache: Cache, venc: list, t_base: float = 0.0,
                   rango: tuple | None = None, preview: bool = False, escala: float | None = None, log=print) -> str:
    """Compone los clips de video de las pistas V2+ sobre la base (V1). Devuelve la base nueva (MP4 de la caché) o
    `base` tal cual si el plan no tiene clips de video."""
    raw = plan.raw or {}
    todos = clips_de(raw)
    visibles = [c for c in todos if _tipo(c) in TIPOS_VIDEO + ("ajuste",) and float(c.get("dur", 0)) > 0]
    if not visibles:
        return base
    a_r, b_r = (float(rango[0]), float(rango[1])) if rango else (None, None)
    por_id = {c.get("id"): c for c in todos if c.get("id")}
    mates = {c["mate"]["clip"] for c in visibles if isinstance(c.get("mate"), dict) and c["mate"].get("clip")}
    capas = [c for c in visibles if c.get("id") not in mates and _en_rango(c, a_r, b_r)]
    if not capas:
        return base
    capas.sort(key=lambda c: (int(c.get("pista", 2) or 2), float(c.get("en", 0))))
    W, H, fps = plan.VW, plan.VH, plan.fps
    ancho0 = float((raw.get("proyecto") or {}).get("ancho", plan.W) or plan.W)
    s = plan.W / ancho0 if ancho0 else 1.0
    # duración de la base (en rango, la base empieza en t_base)
    D = plan.total if rango is None else _duracion_base(base, plan.total)
    args = ff_entrada_base(base)
    fc, ids, n_in = [], [], 1
    cur = "0:v"
    partes_clave = [id_archivo(base) if not base.endswith(".txt") else base, W, H, fps, t_base, D, venc]

    def entrada_clip(c):
        """Argumentos e info de entrada del clip (video, imagen o secuencia). None si no hay fuente."""
        nonlocal n_in
        t = _tipo(c)
        if t == "secuencia":
            ruta = render_secuencia(raw, c.get("secuencia"), plan.base_dir, cache, preview, escala, log)
            rec = 0
        else:
            ruta, rec = fuente(raw, plan.base_dir, c.get("fuente"))
        if not ruta or not os.path.exists(ruta):
            log(f"   aviso: el clip '{c.get('id')}' no tiene archivo; se omite")
            return None
        dur = float(c["dur"])
        es_img = ruta.lower().endswith(IMAGEN_EXT)
        if es_img:
            a = ["-loop", "1", "-framerate", str(fps), "-t", f"{dur:.4f}", "-i", ruta]
        else:
            a = ["-ss", f"{float(c.get('inicio', 0)):.4f}", "-t", f"{_consumo(c) + 0.1:.4f}", "-i", ruta]
        sw, sh = _dims(ruta)
        if rec:
            try:
                sw, sh = _rec.tamano(sw, sh, rec)
            except Exception:
                pass
        idx = n_in
        n_in += 1
        partes_clave.append([c, id_archivo(ruta)])
        return dict(args=a, idx=idx, sw=sw, sh=sh, rec=rec, img=es_img, ruta=ruta)

    def cadena_clip(c, info, etq):
        """Filtros del clip hasta dejarlo en RGBA a su tamaño, con máscara/opacidad y desplazado en el tiempo."""
        nonlocal n_in
        cw, ch, cx, cy = _geometria(c, info["sw"], info["sh"], W, H, s)
        vel = float(c.get("velocidad", 1.0) or 1.0)
        f = [f"[{info['idx']}:v]"]
        pasos = []
        if info["rec"]:
            try:
                pasos.append(_rec.filtro(info["rec"]))
            except Exception:
                pass
        pasos.append("setpts=PTS-STARTPTS" if abs(vel - 1) < 1e-9 else f"setpts=(PTS-STARTPTS)/{vel:.6f}")
        pasos += [f"fps={fps}", f"scale={cw}:{ch}:flags=bicubic", "setsar=1", "format=rgba",
                  f"trim=duration={float(c['dur']):.4f}"]
        f.append(",".join(p for p in pasos if p))
        m = preparar_mascara(c, cw, ch, fps, cache)
        if m:
            args.extend(m[0])
            mi = n_in
            n_in += 1
            partes_clave.append(["mascara", m[1]])
            fc.append("".join(f) + f"[{etq}c]")
            fc.append(f"[{mi}:v]format=gray,scale={cw}:{ch}[{etq}m]")
            fc.append(f"[{etq}c][{etq}m]alphamerge[{etq}a]")
            f = [f"[{etq}a]"]
            src = f"{etq}a"
        else:
            fc.append("".join(f) + f"[{etq}a]")
            src = f"{etq}a"
        rot = float(c.get("rotacion", 0) or 0)
        post = []
        if abs(rot) > 1e-6:
            post.append(f"rotate={math.radians(rot):.6f}:ow=rotw({math.radians(rot):.6f}):oh=roth({math.radians(rot):.6f}):c=none")
        post.append(f"setpts=PTS+{max(0.0, float(c.get('en', 0)) - t_base):.6f}/TB")
        fc.append(f"[{src}]" + ",".join(post) + f"[{etq}t]")
        # posición (esquina) tras rotar: se centra con la expresión de overlay (w/h del clip ya rotado)
        return f"{etq}t", cx, cy

    def lienzo(etq, fondo="black@0.0"):
        fc.append(f"color=c={fondo}:s={W}x{H}:r={fps}:d={D:.4f},format=rgba[{etq}]")
        return etq

    def capa_completa(c, info, etq):
        """El clip en un lienzo RGBA del tamaño del cuadro y de toda la duración (para fusión y mates)."""
        t, cx, cy = cadena_clip(c, info, etq)
        lz = lienzo(etq + "lz")
        en = float(c.get("en", 0)) - t_base
        fc.append(f"[{lz}][{t}]overlay=x='{cx:.2f}-w/2':y='{cy:.2f}-h/2':eof_action=pass:format=auto:"
                  f"enable='between(t,{en:.4f},{en + float(c['dur']):.4f})'[{etq}L]")
        return f"{etq}L"

    for n, c in enumerate(capas):
        etq = f"k{n}"
        tipo = _tipo(c)
        en = float(c.get("en", 0)) - t_base
        fin = en + float(c.get("dur", 0))
        if tipo == "ajuste":
            fl = _ajuste_filtros(c.get("ajuste") or {}, s)
            if not fl:
                continue
            partes_clave.append(["ajuste", c])
            if c.get("mascaras"):
                # la máscara limita el ajuste a una zona: se mezcla con maskedmerge
                m = preparar_mascara({**c, "opacidad": c.get("opacidad", 1.0)}, W, H, fps, cache)
                if m:
                    args.extend(m[0])
                    mi = n_in
                    n_in += 1
                    partes_clave.append(["mascara", m[1]])
                    fc.append(f"[{mi}:v]format=gray,scale={W}:{H},setpts=PTS-STARTPTS+{max(0.0, en):.6f}/TB[{etq}mm]")
                    lz = lienzo(etq + "lz", "black")
                    fc.append(f"[{lz}]format=gray[{etq}lg]")
                    fc.append(f"[{etq}lg][{etq}mm]overlay=eof_action=pass:enable='between(t,{en:.4f},{fin:.4f})'[{etq}m2]")
                    fc.append(f"[{cur}]format=gbrp,split[{etq}x][{etq}y]")
                    fc.append(f"[{etq}y]" + ",".join(fl) + f"[{etq}z]")
                    fc.append(f"[{etq}m2]format=gbrp[{etq}mg]")
                    fc.append(f"[{etq}x][{etq}z][{etq}mg]maskedmerge[{etq}o]")
                    cur = f"{etq}o"
                    continue
            op = float(c.get("opacidad", 1.0))
            en_t = f"between(t,{en:.4f},{fin:.4f})"
            if op < 0.999:
                fc.append(f"[{cur}]split[{etq}x][{etq}y]")
                fc.append(f"[{etq}y]" + ",".join(fl) + f"[{etq}z]")
                fc.append(f"[{etq}x][{etq}z]blend=all_mode=normal:all_opacity={op:.4f}:enable='{en_t}'[{etq}o]")
            else:
                fc.append(f"[{cur}]" + ",".join(x + f":enable='{en_t}'" if "=" in x else x + f"=enable='{en_t}'" for x in fl)
                          + f"[{etq}o]")
            cur = f"{etq}o"
            continue
        info = entrada_clip(c)
        if not info:
            continue
        args.extend(info["args"])
        modo = FUSION.get(c.get("fusion") or "normal", None)
        mate = c.get("mate") if isinstance(c.get("mate"), dict) else None
        mc = por_id.get(mate.get("clip")) if mate else None
        if modo is None and not mc:
            t, cx, cy = cadena_clip(c, info, etq)
            fc.append(f"[{cur}][{t}]overlay=x='{cx:.2f}-w/2':y='{cy:.2f}-h/2':eof_action=pass:format=auto:"
                      f"enable='between(t,{en:.4f},{fin:.4f})'[{etq}o]")
            cur = f"{etq}o"
            continue
        L = capa_completa(c, info, etq)
        if mc:
            im = entrada_clip(mc)
            if im:
                args.extend(im["args"])
                Lm = capa_completa(mc, im, etq + "mt")
                if (mate.get("tipo") or "alfa") == "luma":
                    fondo = lienzo(etq + "negro", "black")
                    fc.append(f"[{fondo}][{Lm}]overlay=format=auto,format=gray[{etq}ms]")
                else:
                    fc.append(f"[{Lm}]alphaextract[{etq}ms]")
                if mate.get("invertir"):
                    fc.append(f"[{etq}ms]negate[{etq}msi]")
                    ms = f"{etq}msi"
                else:
                    ms = f"{etq}ms"
                fc.append(f"[{L}]split[{etq}L1][{etq}L2]")
                fc.append(f"[{etq}L2]alphaextract[{etq}al]")
                fc.append(f"[{etq}al][{ms}]blend=all_mode=multiply[{etq}a2]")
                fc.append(f"[{etq}L1][{etq}a2]alphamerge[{etq}Lm]")
                L = f"{etq}Lm"
        if modo is None:
            fc.append(f"[{cur}][{L}]overlay=format=auto[{etq}o]")
        else:
            fc.append(f"[{cur}]format=gbrp,split[{etq}b1][{etq}b2]")
            fc.append(f"[{L}]split[{etq}l1][{etq}l2]")
            fc.append(f"[{etq}l1]format=gbrp[{etq}lr]")
            fc.append(f"[{etq}l2]alphaextract,format=gbrp[{etq}la]")
            fc.append(f"[{etq}b1][{etq}lr]blend=all_mode={modo}[{etq}bl]")
            fc.append(f"[{etq}b2][{etq}bl][{etq}la]maskedmerge[{etq}o]")
        cur = f"{etq}o"
    if cur == "0:v":
        return base
    fc.append(f"[{cur}]format=yuv420p,trim=duration={D:.4f}[vout]")
    k = clave("capas", partes_clave, fc)
    out = cache.ruta("capas", k, ".mp4")
    if os.path.exists(out):
        log("   capas: desde caché")
        return out
    os.makedirs(os.path.dirname(out), exist_ok=True)
    fcf = os.path.join(cache.raiz, "tmp", f"fc_capas_{k}.txt")
    with open(fcf, "w", encoding="utf-8") as fh:
        fh.write(";\n".join(fc))
    tmp = Cache.tmp_de(out)
    ff.run(args + ["-/filter_complex", fcf, "-map", "[vout]", "-an"] + venc + ["-r", str(fps), tmp],
           desc=f"composición de {len(capas)} capa(s)")
    Cache.publicar(tmp, out)
    log(f"   capas: {len(capas)} clip(s) compuestos sobre V1")
    return out


def ff_entrada_base(base: str) -> list:
    from .final import entrada_base   # con -reinit_filter 0 (ver final.entrada_base)
    return entrada_base(base)


def _duracion_base(base: str, defecto: float) -> float:
    """Duración de la base (MP4 o lista de concat: suma de sus piezas)."""
    try:
        if base.lower().endswith(".txt"):
            tot = 0.0
            with open(base, encoding="utf-8") as fh:
                for linea in fh:
                    linea = linea.strip()
                    if linea.startswith("file "):
                        ruta = linea[5:].strip().strip("'").replace("'\''", "'")
                        tot += float(ff.probe(ruta).get("format", {}).get("duration") or 0)
            return tot or defecto
        return float(ff.probe(base).get("format", {}).get("duration") or defecto)
    except Exception:
        return defecto


# ====================================================================== audio
def _expr_volumen(c: dict) -> str | None:
    """Expresión de volumen de ffmpeg (t = segundo local del clip) a partir de volumen_kf (lineal por tramos)."""
    ks = sorted(_kf(c, "volumen_kf"), key=lambda k: k["t"])
    if not ks:
        return None
    if len(ks) == 1:
        return f"{float(ks[0]['v']):.4f}"
    e = f"{float(ks[-1]['v']):.4f}"
    for a, b in reversed(list(zip(ks, ks[1:]))):
        span = max(1e-6, b["t"] - a["t"])
        tramo = f"({float(a['v']):.4f}+({float(b['v']) - float(a['v']):.4f})*(t-{a['t']:.4f})/{span:.4f})"
        e = f"if(lt(t,{b['t']:.4f}),{tramo},{e})"
    return f"if(lt(t,{ks[0]['t']:.4f}),{float(ks[0]['v']):.4f},{e})"


def _atempo(v: float) -> list[str]:
    out = []
    while v > 2.0:
        out.append("atempo=2.0")
        v /= 2.0
    while v < 0.5:
        out.append("atempo=0.5")
        v /= 0.5
    if abs(v - 1) > 1e-6:
        out.append(f"atempo={v:.6f}")
    return out


def mezclar_audio_capas(ruta_plan: str, plan, audio: str, cache: Cache, preview: bool = False,
                        escala: float | None = None, log=print) -> str:
    """Suma los clips de audio (pistas A) al audio del motor. Devuelve un WAV de la caché o `audio` tal cual."""
    raw = plan.raw or {}
    clips = [c for c in clips_de(raw) if _tipo(c) == "audio" and float(c.get("dur", 0)) > 0
             and float(c.get("en", 0)) < plan.total]
    if not clips:
        return audio
    args, fc, labs, partes = ["-i", audio], [], ["[0:a]"], [id_archivo(audio)]
    n = 1
    for i, c in enumerate(clips):
        if c.get("secuencia"):
            ruta = render_secuencia(raw, c["secuencia"], plan.base_dir, cache, preview, escala, log)
        else:
            ruta, _ = fuente(raw, plan.base_dir, c.get("fuente"))
        if not ruta or not os.path.exists(ruta) or not _tiene_audio(ruta):
            continue
        vel = float(c.get("velocidad", 1.0) or 1.0)
        dur = float(c["dur"])
        args += ["-ss", f"{float(c.get('inicio', 0)):.4f}", "-t", f"{dur * vel + 0.05:.4f}", "-i", ruta]
        partes.append([c, id_archivo(ruta)])
        cad = ["asetpts=PTS-STARTPTS", "aformat=sample_rates=48000:channel_layouts=stereo"] + _atempo(vel)
        cad.append(f"atrim=duration={dur:.4f}")
        ex = _expr_volumen(c)
        vol = float(c.get("volumen", 1.0))
        if ex:
            cad.append(f"volume='{ex}*{vol:.4f}':eval=frame")
        elif abs(vol - 1) > 1e-6:
            cad.append(f"volume={vol:.4f}")
        fi, fo = float(c.get("fade_in", 0) or 0), float(c.get("fade_out", 0) or 0)
        if fi > 0:
            cad.append(f"afade=t=in:d={min(fi, dur):.4f}")
        if fo > 0:
            cad.append(f"afade=t=out:st={max(0.0, dur - fo):.4f}:d={min(fo, dur):.4f}")
        cad.append(f"adelay={int(round(float(c.get('en', 0)) * 1000))}:all=1")
        fc.append(f"[{n}:a]" + ",".join(cad) + f"[c{i}]")
        labs.append(f"[c{i}]")
        n += 1
    if len(labs) == 1:
        return audio
    fc.append("".join(labs) + f"amix=inputs={len(labs)}:normalize=0:duration=first:dropout_transition=0,"
              f"atrim=duration={plan.total:.4f}[aout]")
    # nivelado medido (engine/audio.nivelar): la suma va en flotante, sin recortes; el nivel se pone después
    flotante = (plan.mezcla or {}).get("nivelado", "medido") == "medido"
    k = clave("audio_capas", partes, fc, *(["f32"] if flotante else []))
    out = cache.ruta("audio", k, ".wav")
    if os.path.exists(out):
        return out
    fcf = os.path.join(cache.raiz, "tmp", f"fc_acapas_{k}.txt")
    with open(fcf, "w", encoding="utf-8") as fh:
        fh.write(";\n".join(fc))
    tmp = Cache.tmp_de(out)
    ff.run(args + ["-/filter_complex", fcf, "-map", "[aout]", "-c:a", "pcm_f32le" if flotante else "pcm_s16le", tmp],
           desc=f"mezcla de {len(labs) - 1} clip(s) de audio")
    Cache.publicar(tmp, out)
    log(f"   audio: {len(labs) - 1} clip(s) de las pistas A mezclados")
    return out
