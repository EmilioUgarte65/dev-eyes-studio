# -*- coding: utf-8 -*-
"""Validación ESTÁTICA de un elemento del Taller (sin ejecutarlo): manifest `defx/2`, archivos propios y código
según el motor (§4.4 del contrato).

    errs = validar("proyectos/X/ia/taller/barras_monedas")      # [] = válido
    errs = validar_codigo(manifest, codigo)                      # solo el código (lo usa plugins.motores)

Reglas por motor:
  glsl   reglas de plugins/sandbox.py + modo estricto (sin '#', sin texturas, for literal ≤ 64 vueltas)
  ffmpeg lista blanca de filtros de plugins/sandbox.py
  py     lista blanca de AST de taller/sandbox_py.py
  html   chequeo estático propio (red, eval, DOM peligroso, reloj real, URLs absolutas) + el de S1
         (videostudio.escenas.validar_elemento) si está instalado
  audio  receta.json declarativa (taller/sonido.py)
  pieza  pieza.json declarativa (taller/pieza.py)
"""
from __future__ import annotations

import json
import os
import re

from .tipos import (CARPETAS_CONTROL, EXT_PROPIAS, MAX_ARCHIVO, MAX_ARCHIVOS, MAX_TOTAL, RE_NOMBRE, TIPOS,
                    archivos_propios, es_control)
from videostudio import legado as _legado

# §4.4 HTML/JS: APIs prohibidas (además del bloqueo de red en ejecución de S1)
JS_PROHIBIDO = ("fetch", "XMLHttpRequest", "WebSocket", "EventSource", "importScripts", "eval", "Function",
                "innerHTML", "outerHTML", "insertAdjacentHTML", "localStorage", "sessionStorage", "indexedDB",
                "navigator", "location", "postMessage", "Worker", "SharedWorker", "ServiceWorker", "sendBeacon",
                "WebAssembly", "RTCPeerConnection", "caches", "opener", "cookie", "BroadcastChannel",
                "requestAnimationFrame", "setInterval", "setTimeout", "createObjectURL", "execCommand",
                "showModalDialog", "Notification", "geolocation", "clipboard", "WebTransport", "MessageChannel")
JS_PATRONES = ((r"\bimport\s*\(", "import() dinámico"), (r"\bdocument\s*\.\s*write", "document.write"),
               (r"\bwindow\s*\.\s*open\s*\(|(?<![\w.$])open\s*\(", "open("),
               (r"\b(?:https?|wss?|ftp|file|javascript)\s*:(?!//www\.w3\.org/)", "URL absoluta o javascript:"),
               (r"""(?<![\w$])['"`]//[A-Za-z0-9]""", "URL absoluta (//host)"),
               (r"\bDate\s*\.\s*now|\bnew\s+Date\b|\bperformance\s*\.\s*now", "reloj real (dibujar(t) debe ser pura de t)"),
               (r"\b(?:globalThis|self|window|top|parent|frames)\s*\[", "acceso a globales por cadena"),
               (r"\bimport\s+[^;]*?from\s*['\"](?!\./|\.\./|three\b|/vendor/three/)", "import de un módulo externo"),
               (r"\bdocument\s*\.\s*(?:domain|cookie)", "document.domain/cookie"))
HTML_PATRONES = ((r"<\s*(?:iframe|object|embed|form|base|frame|frameset|applet|portal)\b", "etiqueta prohibida"),
                 (r"<\s*meta[^>]+http-equiv", "meta http-equiv"),
                 (r"<\s*script[^>]+src\s*=\s*['\"]?\s*(?:https?:|//|data:|javascript:)", "script externo"),
                 (r"<\s*link[^>]+href\s*=\s*['\"]?\s*(?:https?:|//)", "hoja externa"),
                 (r"\s(?:src|href|action|poster|srcset)\s*=\s*['\"]?\s*(?:https?:|//|javascript:)", "recurso externo"),
                 (r"url\(\s*['\"]?\s*(?:https?:|//)", "url() externa en CSS"),
                 (r"@import", "@import en CSS"))
SVG_PATRONES = ((r"<\s*script\b", "<script> en SVG"), (r"\son[a-z]+\s*=", "manejadores on...= en SVG"),
                (r"<\s*foreignObject\b", "foreignObject en SVG"), (r"<!ENTITY|<!DOCTYPE", "DOCTYPE/ENTITY en SVG"),
                (r"(?:href|src)\s*=\s*['\"]\s*(?:https?:|//|javascript:|data:text)", "enlace externo en SVG"),
                (r"url\(\s*['\"]?\s*(?:https?:|//)", "url() externa en SVG"), (r"@import", "@import en SVG"))


def _sin_comentarios_js(s: str) -> str:
    s = re.sub(r"/\*.*?\*/", " ", s, flags=re.S)
    return re.sub(r"(?<![:'\"\\])//[^\n]*", " ", s)


def validar_js_escena(src: str, nombre: str = "escena.js") -> list[str]:
    """Chequeo estático de un módulo de escena HTML/three.js (contrato de S1)."""
    e = []
    if not isinstance(src, str) or not src.strip():
        return [f"{nombre}: vacío"]
    if len(src) > 256 * 1024:
        return [f"{nombre}: pesa más de 256 KB"]
    s = _sin_comentarios_js(src)
    for w in JS_PROHIBIDO:
        if re.search(r"(?<![A-Za-z0-9_$])" + re.escape(w) + r"(?![A-Za-z0-9_$])", s):
            e.append(f"{nombre}: no puede usar '{w}' (sandbox de escenas)")
    for pat, que in JS_PATRONES:
        if re.search(pat, s):
            e.append(f"{nombre}: {que} no permitido")
    if nombre == "escena.js":
        if not re.search(r"\bexport\s+default\b", s):
            e.append("escena.js: debe exportar 'export default { iniciar(ctx), dibujar(t), ... }'")
        if not re.search(r"\bdibujar\s*\(", s):
            e.append("escena.js: falta dibujar(t)")
    return e


def validar_html(src: str, nombre: str = "escena.html") -> list[str]:
    e = []
    for pat, que in HTML_PATRONES:
        if re.search(pat, src, flags=re.I):
            e.append(f"{nombre}: {que} no permitido")
    for m in re.finditer(r"<\s*script\b[^>]*>(.*?)<\s*/\s*script\s*>", src, flags=re.I | re.S):
        e += validar_js_escena(m.group(1), f"{nombre} <script>")
    if re.search(r"\son[a-z]+\s*=", src, flags=re.I):
        e.append(f"{nombre}: manejadores on...= no permitidos (usa escena.js)")
    return e


def validar_svg(src: str, nombre: str) -> list[str]:
    return [f"{nombre}: {que} no permitido" for pat, que in SVG_PATRONES if re.search(pat, src, flags=re.I)]


def validar_codigo(m: dict, codigo: str) -> list[str]:
    """Errores del código principal de un elemento según su motor (sin mirar la carpeta)."""
    motor = m.get("motor")
    try:
        if motor in ("glsl", "ffmpeg", "js"):
            from videostudio.plugins import motores
            from videostudio.plugins.manifest import PluginError, normalizar
            try:
                motores.compilar_prueba(normalizar(m), codigo)
            except PluginError as ex:
                return [str(ex)]
            return []
        if motor == "py":
            from . import sandbox_py
            e = sandbox_py.validar(codigo)
            ps = {p.get("id") for p in m.get("parametros", []) if isinstance(p, dict)}
            usados = set(re.findall(r"""\bp\s*(?:\[\s*['"]([A-Za-z_]\w*)['"]\s*\]|\.get\(\s*['"]([A-Za-z_]\w*)['"])""",
                                    codigo))
            for a, b in usados:
                k = a or b
                if k and k not in ps:
                    e.append(f"filtro.py usa p['{k}'] pero el manifest no declara ese parámetro")
            return e
        if motor == "html":
            return validar_js_escena(codigo, "escena.js")
        if motor == "audio":
            from .sonido import validar_receta
            return validar_receta(_json(codigo, "receta.json"), m)
        if motor == "pieza":
            from .pieza import validar_pieza
            return validar_pieza(_json(codigo, "pieza.json"), m)
    except ValueError as ex:
        return [str(ex)]
    return [f"motor {motor!r} desconocido"]


def _json(texto: str, nombre: str):
    try:
        return json.loads(texto)
    except ValueError as ex:
        raise ValueError(f"{nombre}: JSON inválido ({ex})")


def validar_archivos(carpeta: str, m: dict) -> list[str]:
    """Archivos propios: planos (sin subcarpetas salvo las de control), extensiones permitidas, tamaños."""
    e = []
    total = 0
    nombres = archivos_propios(carpeta, m)
    if len(nombres) > MAX_ARCHIVOS:
        e.append(f"demasiados archivos ({len(nombres)}; máximo {MAX_ARCHIVOS})")
    for d in os.listdir(carpeta):
        p = os.path.join(carpeta, d)
        if os.path.islink(p):
            e.append(f"{d}: no se permiten enlaces")
        elif os.path.isdir(p) and d not in CARPETAS_CONTROL:
            e.append(f"{d}/: no se permiten subcarpetas (los archivos propios van junto a manifest.json)")
        elif os.path.isfile(p) and not es_control(d) and not d.lower().endswith(EXT_PROPIAS + (".mp4",)) \
                and d != "manifest.json":
            e.append(f"{d}: tipo de archivo no permitido ({', '.join(EXT_PROPIAS)})")
    for f in nombres:
        p = os.path.join(carpeta, f)
        if not RE_NOMBRE.match(f):
            e.append(f"{f}: nombre no permitido (letras, números, . _ -)")
        tam = os.path.getsize(p)
        total += tam
        if tam > MAX_ARCHIVO:
            e.append(f"{f}: pesa más de {MAX_ARCHIVO // (1024 * 1024)} MB")
        bajo = f.lower()
        if bajo.endswith(".svg"):
            e += validar_svg(_leer(p), f)
        elif bajo.endswith(".html"):
            e += validar_html(_leer(p), f)
        elif bajo.endswith(".css"):
            e += [x.replace("escena.html", f) for x in validar_html("<style>" + _leer(p) + "</style>", f)]
        elif bajo.endswith((".js", ".mjs")) and f != m.get("codigo"):
            e += validar_js_escena(_leer(p), f) if m.get("motor") == "html" else [f"{f}: .js solo en gráficos html"]
        elif bajo.endswith(".py") and f != m.get("codigo"):
            e.append(f"{f}: solo se permite el filtro.py principal")
        elif bajo.endswith((".png", ".jpg", ".jpeg", ".webp", ".gif")):
            e += _validar_imagen(p, f)
    if total > MAX_TOTAL:
        e.append(f"los archivos propios pesan {total // (1024 * 1024)} MB (máximo {MAX_TOTAL // (1024 * 1024)})")
    return e


def _leer(p: str) -> str:
    with open(p, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def _validar_imagen(p: str, f: str) -> list[str]:
    try:
        from PIL import Image
        with Image.open(p) as im:
            w, h = im.size
            im.verify()
        if w > 4096 or h > 4096:
            return [f"{f}: imagen de {w}x{h} (máximo 4096x4096)"]
        return []
    except Exception as ex:  # noqa: BLE001  (cualquier fallo al abrirla = imagen inválida)
        return [f"{f}: imagen ilegible ({type(ex).__name__})"]


def leer_manifest(carpeta: str) -> tuple[dict | None, list[str]]:
    mp = os.path.join(carpeta, "manifest.json")
    if not os.path.isfile(mp):
        return None, ["falta manifest.json"]
    try:
        with open(mp, encoding="utf-8") as fh:
            m = json.load(fh)
    except (OSError, ValueError) as ex:
        return None, [f"manifest.json ilegible: {ex}"]
    if not isinstance(m, dict):
        return None, ["manifest.json debe ser un objeto"]
    return m, []


def validar(carpeta: str) -> list[str]:
    """Validación estática completa de la carpeta de un elemento (borrador o instalado). [] = válido."""
    if not os.path.isdir(carpeta):
        return [f"no existe la carpeta {carpeta}"]
    from videostudio.plugins.manifest import ARCHIVO_CODIGO, MAX_CODIGO, normalizar, validar_manifest
    m, e = leer_manifest(carpeta)
    if m is None:
        return e
    e = validar_manifest(m)
    if e:
        return e
    if m.get("tipo") in ("fondo", "filtro_py", "grafico", "sonido", "pieza") or _legado.formato(m.get("formato")) == "defx/2":
        if _legado.formato(m.get("formato")) != "defx/2":
            return ["los elementos del Taller llevan \"formato\": \"defx/2\""]
    m = normalizar(m)
    if m["tipo"] in TIPOS and m["motor"] not in TIPOS[m["tipo"]]["motores"] and _legado.formato(m.get("formato")) == "defx/2":
        e.append(f"el Taller crea '{m['tipo']}' con motor {', '.join(TIPOS[m['tipo']]['motores'])} (no {m['motor']})")
    cod = m.get("codigo") or ARCHIVO_CODIGO.get(m["motor"])
    cp = os.path.join(carpeta, cod)
    if not os.path.isfile(cp):
        return e + [f"falta el código {cod}"]
    if os.path.getsize(cp) > MAX_CODIGO:
        return e + [f"{cod} pesa más de {MAX_CODIGO // 1024} KB"]
    codigo = _leer(cp)
    e += validar_archivos(carpeta, m)
    e += validar_codigo(m, codigo)
    if m["motor"] == "html":
        e += _validar_escena_s1(carpeta)
        e += _validar_params_html(m, codigo)
    e += _validar_sonidos_manifest(m)
    vistos, out = set(), []
    for x in e:
        if x not in vistos:
            vistos.add(x)
            out.append(x)
    return out


def _validar_escena_s1(carpeta: str) -> list[str]:
    try:
        from videostudio import escenas
    except ImportError:
        return []
    try:
        return list(escenas.validar_elemento(carpeta) or [])
    except Exception as ex:  # noqa: BLE001  (un fallo del validador de S1 se informa como error del elemento)
        return [f"validador de escenas: {type(ex).__name__}: {str(ex)[:200]}"]


def _validar_params_html(m: dict, codigo: str) -> list[str]:
    """Los textos que muestra un gráfico deben llegar como parámetros de dato (no escritos en el código)."""
    e = []
    for p in m.get("parametros", []):
        if p.get("tipo") == "str":
            e.append(f"parámetro '{p['id']}': en gráficos usa tipo 'texto' (≤ 200) en vez de 'str'")
    return e


def _validar_sonidos_manifest(m: dict) -> list[str]:
    e = []
    for i, ev in enumerate(m.get("eventos_sonido") or []):
        s = ev.get("sonido", "")
        if s.startswith("musica_original:"):
            try:
                from videostudio.musica_original.sfx import nombre_sfx
                if not nombre_sfx(s.split(":", 1)[1]):
                    e.append(f"eventos_sonido[{i}]: '{s}' no existe en musica_original")
            except ImportError:
                pass
        elif "@" in s:
            try:
                from videostudio.plugins.biblioteca import cargar
                from videostudio.plugins.manifest import PluginError
                try:
                    pl = cargar(s.split(":", 1)[-1])
                    if pl.tipo != "sonido":
                        e.append(f"eventos_sonido[{i}]: '{s}' es un {pl.tipo}, no un sonido")
                except PluginError:
                    e.append(f"eventos_sonido[{i}]: el sonido '{s}' no está instalado")
            except ImportError:
                pass
        elif s not in ("auto",):
            e.append(f"eventos_sonido[{i}]: usa 'musica_original:<sfx>' o una ref 'de.sfx_x@1.0.0'")
    return e
