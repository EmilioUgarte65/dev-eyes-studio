# -*- coding: utf-8 -*-
"""Texto en vivo: genera el PNG de un overlay con EL MISMO código del motor (engine.plan normaliza el estilo y
engine.texto dibuja con Pillow), y calcula dónde cae en el cuadro (centro x/y en px de salida).

Los PNG estáticos se guardan en la caché de render del motor (misma clave), así que el render final los reusa.
Las animaciones letra por letra (maquina, glitch_texto, contador...) se previsualizan con la secuencia de
efectos/texto_fx a 10 cuadros/s en la caché del editor.
"""
from __future__ import annotations

import glob
import json
import os
import threading

from . import modelo as M
from .medios import _ruta_cache

ANIMS_BASE = ("fade", "punch", "slam", "slide", "ninguna")
FPS_PREVIA = 10
_lock_fuentes = threading.Lock()
_fuentes = None


class TextoError(ValueError):
    pass


def _norm(plan: dict, base_dir: str):
    from videostudio.engine.plan import _Norm
    data = dict(plan)
    data.setdefault("proyecto", {})
    return _Norm(data, os.path.join(base_dir, "plan.json"))


TF = ("escala", "opacidad", "rotacion", "keyframes")


def separar_tf(o: dict) -> tuple[dict, dict]:
    """(overlay sin transformaciones, transformaciones). El visor dibuja el PNG base y aplica escala, opacidad,
    rotación y keyframes con CSS, así el PNG es el mismo mientras se anima."""
    base = {k: v for k, v in o.items() if k not in TF}
    tf = {k: o[k] for k in TF if k in o}
    return base, tf


def overlay_norm(plan: dict, o: dict, i: int, base_dir: str):
    """Overlay normalizado del motor (engine.plan.Overlay), sin transformaciones. Lanza TextoError."""
    o, _ = separar_tf(o)
    tot = M.total(plan) or 1.0
    o = dict(o)
    o.setdefault("t_in", 0)
    if isinstance(o.get("t_out"), (int, float)) and o["t_out"] > tot:
        o["t_out"] = tot
    if isinstance(o.get("t_out"), (int, float)) and o["t_out"] <= o["t_in"]:
        o["t_out"] = o["t_in"] + 1
    data = dict(plan)
    data.setdefault("proyecto", {})
    try:
        from videostudio.engine.plan import PlanError, normalizar_overlay
    except ImportError:          # motor anterior
        n = _norm(plan, base_dir)
        d = M.dimensiones(plan)
        pos = n.posiciones(d["W"], d["H"], d["VH"], d["pad_y"])
        ov = n.overlay(o, i, pos, max(tot, float(o["t_in"]) + 1), d["W"])
        if n.err or ov is None:
            raise TextoError("; ".join(n.err) or "overlay inválido")
        return ov
    try:
        ov = normalizar_overlay(data, o, i, os.path.join(base_dir, "plan.json"), max(tot, float(o["t_in"]) + 1))
    except PlanError as e:
        raise TextoError("; ".join(e.errores))
    if ov is None:
        raise TextoError("overlay inválido")
    return ov


def png_de(ov, t_rel: float | None = None) -> str:
    """Ruta del PNG del overlay normalizado (cuadro `t_rel` si la animación es letra por letra)."""
    from videostudio.engine.cache import Cache
    from videostudio.engine.texto import png_overlay
    if ov.tipo == "texto" and ov.anim not in ANIMS_BASE and t_rel is not None:
        try:
            from videostudio.efectos.texto_fx import ANIMS_TEXTO, VERSION_TEXTO, generar
        except Exception:
            ANIMS_TEXTO = {}
        if ov.anim in ANIMS_TEXTO:
            from videostudio.engine.cache import clave, id_archivo
            dur = round(ov.t_out - ov.t_in, 3)
            k = clave("editor_seq", ov.anim, ov.spec, [id_archivo(ov.spec["fuente"])], dur, FPS_PREVIA, VERSION_TEXTO)
            carpeta = _ruta_cache("texto_seq", k)
            if not os.path.isfile(os.path.join(carpeta, "listo.txt")):
                generar(ov.spec, ov.anim, dur, FPS_PREVIA, carpeta)
            archivos = sorted(glob.glob(os.path.join(carpeta, "f_*.png")))
            if archivos:
                idx = int(max(0, min(len(archivos) - 1, round(t_rel * FPS_PREVIA))))
                return archivos[idx]
    if ov.tipo == "texto" and ov.anim not in ANIMS_BASE:
        ov.anim = "fade"            # estático: el mismo PNG que dibuja el motor
    ruta, _ = png_overlay(ov, Cache())
    return ruta


def _tam(ruta: str) -> tuple[int, int]:
    from PIL import Image
    with Image.open(ruta) as im:
        return im.size


def geometria(plan: dict, ov, w: int, h: int, x_linea: float | None = None) -> dict:
    W = M.dimensiones(plan)["W"]
    if x_linea is not None:
        cx = x_linea
    elif ov.x is not None:
        cx = ov.x
    elif ov.alinear == "derecha":
        cx = W - ov.margen - w / 2
    elif ov.alinear == "izquierda":
        cx = ov.margen + w / 2
    else:
        cx = W / 2
    return {"w": w, "h": h, "cx": round(cx, 1), "cy": round(ov.y, 1)}


def escena_vivo(o: dict, i: int, a: float, b: float, base_dir: str) -> dict:
    """Overlay `escena` para el visor: NO se renderiza (la secuencia PNG sale en el navegador headless del motor,
    lenta); el navegador del editor la dibuja en vivo con /anim/core/motor.js. Se devuelve la escena con sus rutas
    ya absolutas (si era la ruta a un .escena.json, se lee)."""
    d = {"i": i, "tipo": "escena", "t_in": a, "t_out": b, "pista": int(o.get("pista", 1) or 1), "id": o.get("id")}
    try:
        from videostudio.animacion import escena as AE
        d["escena"] = AE.resolver_rutas(AE.cargar(o["escena"], base_dir), base_dir)
    except Exception as e:  # noqa: BLE001 - se muestra en el visor
        d["escena"] = o["escena"] if isinstance(o.get("escena"), dict) else None
        d["error"] = f"no se pudo leer la escena: {e}"
    return d


def render_overlay(plan: dict, o: dict, i: int, base_dir: str, t_rel: float | None = None) -> tuple[str, dict]:
    """(ruta_png, geometría) de un overlay (guardado o en edición)."""
    if "escena" in o:
        raise TextoError("las escenas animadas se dibujan en el navegador; no tienen PNG")
    ov = overlay_norm(plan, o, i, base_dir)
    ruta = png_de(ov, t_rel)
    w, h = _tam(ruta)
    return ruta, {**geometria(plan, ov, w, h), "tf": separar_tf(o)[1]}


def activos(plan: dict, t: float, base_dir: str) -> list[dict]:
    """Overlays visibles en `t` con su PNG y geometría (en orden de dibujo)."""
    tot = M.total(plan)
    ovs = plan.get("overlays") or []
    out, anchos_linea = [], {}
    for i, o in enumerate(ovs):
        a, b = float(o.get("t_in", 0)), M.t_out(o, tot)
        if not (a - 1e-6 <= t < b):
            continue
        if "escena" in o:
            out.append(escena_vivo(o, i, a, b, base_dir))
            continue
        try:
            ov = overlay_norm(plan, o, i, base_dir)
            ruta = png_de(ov, t - a)
            w, h = _tam(ruta)
            xl = None
            if ov.linea:
                xl = _x_linea(plan, ovs, ov.linea, i, base_dir, anchos_linea)
            out.append({"i": i, "tipo": ov.tipo, "png": ruta, "anim": o.get("anim", "fade"), "t_in": a, "t_out": b,
                        "tf": separar_tf(o)[1], "pista": int(o.get("pista", 1) or 1), **geometria(plan, ov, w, h, xl)})
        except Exception as e:
            out.append({"i": i, "error": str(e), "t_in": a, "t_out": b})
    return out


def todos(plan: dict, base_dir: str) -> list[dict]:
    """Todos los overlays con su PNG estático y geometría (para la reproducción en vivo del navegador)."""
    tot = M.total(plan)
    ovs = plan.get("overlays") or []
    out, anchos_linea = [], {}
    for i, o in enumerate(ovs):
        a, b = float(o.get("t_in", 0)), M.t_out(o, tot)
        if "escena" in o:
            out.append(escena_vivo(o, i, a, b, base_dir))
            continue
        try:
            ov = overlay_norm(plan, o, i, base_dir)
            anim = o.get("anim", "fade")
            ruta = png_de(ov, None)
            w, h = _tam(ruta)
            xl = _x_linea(plan, ovs, ov.linea, i, base_dir, anchos_linea) if ov.linea else None
            out.append({"i": i, "tipo": ov.tipo, "png": ruta, "anim": anim, "letra": anim not in ANIMS_BASE,
                        "t_in": a, "t_out": b, "tf": separar_tf(o)[1], "pista": int(o.get("pista", 1) or 1),
                        **geometria(plan, ov, w, h, xl)})
        except Exception as e:
            out.append({"i": i, "error": str(e), "t_in": a, "t_out": b})
    return out


def _x_linea(plan, ovs, linea, i, base_dir, cache: dict) -> float | None:
    if linea not in cache:
        idx = [j for j, o in enumerate(ovs) if o.get("linea") == linea and "escena" not in o]
        ws, gap = [], 0
        for j in idx:
            try:
                ov = overlay_norm(plan, ovs[j], j, base_dir)
                ov.anim = "fade"
                ws.append(_tam(png_de(ov))[0])
                gap = max(gap, ov.separacion)
            except Exception:
                ws.append(0)
        W = M.dimensiones(plan)["W"]
        izq = W / 2 - (sum(ws) + gap * (len(ws) - 1)) / 2
        xs = {}
        for j, w in zip(idx, ws):
            xs[j] = izq + w / 2
            izq += w + gap
        cache[linea] = xs
    return cache[linea].get(i)


# ====================================================================== tipografías del sistema
def fuentes_sistema() -> list[dict]:
    """Tipografías instaladas: [{archivo (valor para el plan), familia, estilo}] (con caché en disco)."""
    global _fuentes
    with _lock_fuentes:
        if _fuentes is not None:
            return _fuentes
        dirs = [r"C:\Windows\Fonts", os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows", "Fonts")]
        archivos = []
        for d in dirs:
            if os.path.isdir(d):
                for n in os.listdir(d):
                    if n.lower().endswith((".ttf", ".otf", ".ttc")):
                        archivos.append(os.path.join(d, n))
        firma = str(len(archivos)) + "|" + str(sum(int(os.path.getmtime(a)) for a in archivos[:50]))
        cache = _ruta_cache("", "fuentes_sistema.json")
        try:
            with open(cache, encoding="utf-8") as fh:
                d = json.load(fh)
            if d.get("firma") == firma:
                _fuentes = d["fuentes"]
                return _fuentes
        except (OSError, ValueError, KeyError):
            pass
        from PIL import ImageFont
        out = []
        for a in archivos:
            try:
                fam, est = ImageFont.truetype(a, 12).getname()
            except Exception:
                continue
            val = os.path.basename(a) if os.path.dirname(a).lower() == r"c:\windows\fonts" else a.replace("\\", "/")
            out.append({"archivo": val, "familia": fam or os.path.basename(a), "estilo": est or ""})
        out.sort(key=lambda x: (x["familia"].lower(), x["estilo"].lower()))
        try:
            with open(cache, "w", encoding="utf-8") as fh:
                json.dump({"firma": firma, "fuentes": out}, fh, ensure_ascii=False)
        except OSError:
            pass
        _fuentes = out
        return out
