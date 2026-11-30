# -*- coding: utf-8 -*-
"""Validación de seguridad y forma de un fondo creado como código (sin ejecutarlo). Mismo criterio que los plugins
(videostudio/plugins/sandbox.py): el código JS no puede nombrar APIs de red, archivos, DOM, eval ni relojes; el SVG
no puede tener scripts, eventos, enlaces externos ni animaciones SMIL (no deterministas); el GLSL no puede usar
directivas ni texturas. Además el actor lo prueba en cargar() (t = 0 y 1.3) y la vista previa lo renderiza."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

FORMATO = "deveyes/fondo@1"
TIPOS = ("svg", "pixel", "shader", "3d")
MAX = 60000
JS_PROHIBIDO = ("fetch", "XMLHttpRequest", "WebSocket", "importScripts", "import", "require", "eval", "Function",
                "document", "window", "localStorage", "sessionStorage", "indexedDB", "navigator", "location",
                "postMessage", "EventSource", "Worker", "SharedWorker", "WebAssembly", "caches", "globalThis",
                "constructor", "__proto__", "prototype", "process", "setTimeout", "setInterval", "requestAnimationFrame",
                "Atomics", "SharedArrayBuffer", "BroadcastChannel", "self", "createObjectURL", "Date", "performance",
                "Math.random", "TextureLoader", "FileLoader", "ImageLoader", "Loader", "Image")
SVG_PROHIBIDO = {"script", "foreignObject", "iframe", "embed", "object", "animate", "animateTransform",
                 "animateMotion", "set", "image", "use", "audio", "video"}


class FondoError(ValueError):
    pass


def _sin_textos(src: str) -> str:
    s = re.sub(r"//[^\n]*|/\*.*?\*/", "", src, flags=re.S)
    return re.sub(r"'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\"", "''", s)


def validar_js(src: str, funcion: str) -> None:
    if not isinstance(src, str) or not src.strip():
        raise FondoError("el código está vacío")
    if len(src) > MAX:
        raise FondoError("el código es demasiado largo")
    if not re.search(r"function\s+" + funcion + r"\s*\(", src):
        raise FondoError(f"el código debe definir 'function {funcion}(…)'")
    s = _sin_textos(src)
    if "`" in s:
        raise FondoError("no se permiten plantillas con `")
    for w in JS_PROHIBIDO:
        if re.search(r"(?<![A-Za-z0-9_$])" + re.escape(w) + r"(?![A-Za-z0-9_$])", s):
            raise FondoError(f"el código no puede usar '{w}' (debe ser determinista y sin red, archivos ni DOM)")
    if re.search(r"\[\s*''\s*\]", s):
        raise FondoError("no se permite acceso a propiedades por texto (obj['…'])")


def validar_glsl(src: str) -> None:
    if not isinstance(src, str) or not src.strip():
        raise FondoError("el shader está vacío")
    if len(src) > MAX:
        raise FondoError("el shader es demasiado largo")
    for d in ("#include", "#extension", "#version", "#pragma", "//!", "gl_FragColor", "void main"):
        if d in src:
            raise FondoError(f"el shader no puede usar '{d}' (solo define vec4 fondo(vec2 uv, float t))")
    if not re.search(r"vec4\s+fondo\s*\(\s*vec2\s+\w+\s*,\s*float\s+\w+\s*\)", src):
        raise FondoError("el shader debe definir 'vec4 fondo(vec2 uv, float t)'")
    if re.search(r"uniform\s+sampler", src):
        raise FondoError("el shader no puede leer texturas")


def validar_svg(svg: str) -> None:
    if not isinstance(svg, str) or "<svg" not in svg:
        raise FondoError("la capa no es un SVG")
    if len(svg) > MAX:
        raise FondoError("la capa SVG es demasiado larga")
    try:
        raiz = ET.fromstring(svg)
    except ET.ParseError as e:
        raise FondoError(f"SVG inválido: {e}")
    for el in raiz.iter():
        tag = el.tag.split("}")[-1]
        if tag in SVG_PROHIBIDO:
            raise FondoError(f"el SVG no puede tener <{tag}>")
        for k, v in el.attrib.items():
            kk = k.split("}")[-1].lower()
            if kk.startswith("on"):
                raise FondoError(f"el SVG no puede tener eventos ({kk})")
            if kk == "href" and not str(v).startswith("#"):
                raise FondoError("el SVG no puede enlazar recursos externos")
            if "url(" in str(v) and not re.fullmatch(r"\s*url\(#[\w-]+\)\s*", str(v)):
                raise FondoError("el SVG solo puede usar url(#id) internas")
        if tag == "style" and re.search(r"url\((?!#)|@import", el.text or ""):
            raise FondoError("el estilo del SVG no puede cargar recursos")


def validar(f: dict) -> dict:
    """Revisa un fondo deveyes/fondo@1 y lo normaliza. Lanza FondoError."""
    if not isinstance(f, dict):
        raise FondoError("el fondo debe ser un objeto")
    f = dict(f)
    f["formato"] = FORMATO
    t = f.get("tipo")
    if t not in TIPOS:
        raise FondoError(f"tipo de fondo '{t}' no existe (hay: {', '.join(TIPOS)})")
    f["suelo"] = float(min(0.98, max(0.3, float(f.get("suelo", 0.8)))))
    if t == "svg":
        capas = f.get("capas") or []
        if not capas or len(capas) > 6:
            raise FondoError("un fondo SVG necesita de 1 a 6 capas")
        norm = []
        for c in capas:
            validar_svg(c.get("svg"))
            norm.append({"svg": c["svg"], "profundidad": float(min(1, max(0, float(c.get("profundidad", 0.5))))),
                         **({"deriva": float(c["deriva"])} if c.get("deriva") else {})})
        f["capas"] = sorted(norm, key=lambda c: c["profundidad"])
    elif t == "pixel":
        validar_js(f.get("codigo"), "pintar")
        w, h = (f.get("res") or [320, 180])[:2]
        if not (32 <= int(w) <= 640 and 32 <= int(h) <= 640):
            raise FondoError("res del pixel art fuera de rango (32-640)")
        f["res"] = [int(w), int(h)]
    elif t == "shader":
        validar_glsl(f.get("codigo"))
        f["res"] = [int(x) for x in (f.get("res") or [640, 360])[:2]]
    else:
        validar_js(f.get("codigo"), "construir")
        f["res"] = [int(x) for x in (f.get("res") or [1280, 720])[:2]]
    return f
