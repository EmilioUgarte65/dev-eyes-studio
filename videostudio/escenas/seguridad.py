# -*- coding: utf-8 -*-
"""Seguridad de los elementos `html` del Taller (contrato §4.4): chequeo estático + CSP de la página.

Capas de defensa (todas a la vez):
1. **Estático** (`validar_elemento`): sin red (`fetch`, `XMLHttpRequest`, `WebSocket`, `EventSource`, `sendBeacon`),
   sin código dinámico (`eval`, `Function`, `import()`, `importScripts`, `setTimeout("...")`, `.constructor`), sin
   HTML crudo (`innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write`), sin almacenamiento ni identidad
   (`document.cookie`, `localStorage`, `sessionStorage`, `indexedDB`, `navigator`, `location`), sin ventanas ni hilos
   (`open(`, `postMessage`, `Worker`), sin acceso indirecto al global (`window[...]`, `globalThis[...]`), sin URLs
   absolutas (salvo los espacios de nombres de SVG del W3C) e `import` solo relativos o de `three`.
2. **En ejecución** (servidor + navegador): el servidor solo sirve la carpeta del elemento y three.js; Playwright
   aborta toda petición fuera de `/elemento/<id>/` y `/vendor/three/`; la página lleva la CSP de abajo
   (`connect-src` solo admite la ruta de salida de cuadros con su token); `fetch`/`XMLHttpRequest`/`WebSocket` se
   reemplazan por versiones que registran y fallan; perfil temporal, sin descargas, sin service workers.

    from videostudio.escenas.seguridad import validar_elemento
    validar_elemento("ia/taller/barras/")   # -> ["escena.js:12: 'fetch' no está permitido (red)"]
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re

ARCHIVO_ESCENA = "escena.js"
ARCHIVO_HTML = "escena.html"
EXT_CODIGO = (".js", ".mjs")
EXT_PERMITIDAS = {".js", ".mjs", ".html", ".css", ".json", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".ttf",
                  ".otf", ".woff", ".woff2", ".glb", ".gltf", ".bin", ".ktx2", ".hdr", ".txt", ".md", ".mp4", ".webm"}
MAX_JS = 256 * 1024              # por archivo de código
MAX_JS_TOTAL = 512 * 1024
MAX_HTML = 128 * 1024
MAX_CARPETA = 40 * 1024 * 1024
MAX_ARCHIVOS = 200

# import map de la página: los elementos (y los addons de three) importan "three" y "three/addons/..."
IMPORTMAP = json.dumps({"imports": {"three": "/vendor/three/three.module.js", "three/addons/": "/vendor/three/addons/"}},
                       separators=(",", ":"))
HASH_IMPORTMAP = "sha256-" + base64.b64encode(hashlib.sha256(IMPORTMAP.encode("utf-8")).digest()).decode("ascii")

# (regex, motivo). Se buscan en el código sin comentarios (las cadenas cuentan: ocultar una URL en una cadena no vale).
_PROHIBIDOS_JS = [
    (r"\bfetch\b", "'fetch' no está permitido (red)"),
    (r"\bXMLHttpRequest\b", "'XMLHttpRequest' no está permitido (red)"),
    (r"\bWebSocket\b", "'WebSocket' no está permitido (red)"),
    (r"\bEventSource\b", "'EventSource' no está permitido (red)"),
    (r"\bsendBeacon\b", "'sendBeacon' no está permitido (red)"),
    (r"\bRTCPeerConnection\b", "'RTCPeerConnection' no está permitido (red)"),
    (r"\bWebTransport\b", "'WebTransport' no está permitido (red)"),
    (r"\bimport\s*\(", "'import()' dinámico no está permitido (usa import estático relativo o de 'three')"),
    (r"\bimportScripts\b", "'importScripts' no está permitido"),
    (r"\beval\b", "'eval' no está permitido"),
    (r"\bFunction\b", "'Function' no está permitido (código dinámico)"),
    (r"\.\s*constructor\b|\[\s*['\"`]constructor['\"`]\s*\]", "acceder a '.constructor' no está permitido"),
    (r"__proto__", "'__proto__' no está permitido"),
    (r"\b(?:setTimeout|setInterval)\s*\(\s*['\"`]", "setTimeout/setInterval con texto (código dinámico) no está permitido"),
    (r"\binnerHTML\b", "'innerHTML' no está permitido (usa textContent o createElement)"),
    (r"\bouterHTML\b", "'outerHTML' no está permitido"),
    (r"\binsertAdjacentHTML\b", "'insertAdjacentHTML' no está permitido"),
    (r"\bcreateContextualFragment\b", "'createContextualFragment' no está permitido"),
    (r"\bDOMParser\b", "'DOMParser' no está permitido"),
    (r"\bdocument\s*\.\s*write", "'document.write' no está permitido"),
    (r"\bcookie\b", "'document.cookie' no está permitido"),
    (r"\blocalStorage\b", "'localStorage' no está permitido"),
    (r"\bsessionStorage\b", "'sessionStorage' no está permitido"),
    (r"\bindexedDB\b", "'indexedDB' no está permitido"),
    (r"\bcaches\b", "'caches' no está permitido"),
    (r"\bnavigator\b", "'navigator' no está permitido"),
    (r"\blocation\b", "'location' no está permitido"),
    (r"\bhistory\s*\.", "'history' no está permitido"),
    (r"(?<![\w$.])open\s*\(|\.\s*open\s*\(", "'open(' no está permitido (ventanas)"),
    (r"\bpostMessage\b", "'postMessage' no está permitido"),
    (r"\b(?:Shared|Service)?Worker\b|\bserviceWorker\b|\bWorklet\b", "Worker/Worklet no está permitido"),
    (r"\bWebAssembly\b", "'WebAssembly' no está permitido"),
    (r"(?<![\w$.])(?:window|self|globalThis|top|parent|frames|document)\s*\[", "acceso indirecto al global "
     "(window[...], document[...]) no está permitido"),
    (r"(?<![\w$.])(?:top|parent|opener|frameElement)\s*\.", "acceder a otras ventanas (top, parent, opener) no está "
     "permitido"),
    (r"\bdocument\s*\.\s*domain\b", "'document.domain' no está permitido"),
    (r"\bjavascript\s*:", "URLs 'javascript:' no están permitidas"),
    (r"__deveyes", "'__deveyes' es del motor: no lo toques"),
]
_PROHIBIDOS_JS = [(re.compile(rx), m) for rx, m in _PROHIBIDOS_JS]

_ESPACIOS_W3C = ("http://www.w3.org/2000/svg", "http://www.w3.org/1999/xhtml", "http://www.w3.org/1999/xlink",
                 "http://www.w3.org/XML/1998/namespace", "http://www.w3.org/2000/xmlns/")
_RE_URL_ABS = re.compile(r"\b[a-zA-Z][a-zA-Z0-9+.\-]{1,15}://[^\s'\"`)<>]*")
_RE_URL_PROTO_REL = re.compile(r"""(?:['"`(]|url\(\s*['"]?)\s*//[A-Za-z0-9]""")
_RE_IMPORT = re.compile(r"""(?:^|[;\n}])\s*(?:import|export)\b[^'"`;]*?\bfrom\s*(['"])(.*?)\1"""
                        r"""|(?:^|[;\n}])\s*import\s*(['"])(.*?)\3""", re.S)
_PROHIBIDOS_HTML = [
    (r"<\s*script\b", "<script> no está permitido en escena.html (el código va en escena.js)"),
    (r"<\s*(?:iframe|frame|frameset|object|embed|applet|portal)\b", "marcos y objetos incrustados no están permitidos"),
    (r"<\s*(?:link|meta|base)\b", "<link>, <meta> y <base> no están permitidos"),
    (r"<\s*(?:form|input|button|textarea|select)\b", "formularios no están permitidos"),
    (r"<\s*(?:video|audio|source|track)\b", "video y audio no se cargan en una escena (usa imágenes y el bus de sonido)"),
    (r"\son[a-zA-Z]+\s*=", "atributos de evento (onload=, onclick=...) no están permitidos"),
    (r"\bsrcdoc\s*=", "'srcdoc' no está permitido"),
    (r"\bformaction\s*=", "'formaction' no está permitido"),
    (r"\bhttp-equiv\b", "'http-equiv' no está permitido"),
    (r"@import\b", "'@import' en CSS no está permitido"),
    (r"\bjavascript\s*:", "URLs 'javascript:' no están permitidas"),
    (r"\bexpression\s*\(", "'expression(' en CSS no está permitido"),
]
_PROHIBIDOS_HTML = [(re.compile(rx, re.I), m) for rx, m in _PROHIBIDOS_HTML]
_PROHIBIDOS_SVG = [p for p in _PROHIBIDOS_HTML if p[1].startswith(("<script>", "atributos de evento", "URLs"))]


def csp(puerto: int, sesion) -> str:
    """Cabecera Content-Security-Policy de la página (la del contrato, con connect-src limitado a la salida)."""
    salida = f"http://127.0.0.1:{puerto}{sesion.salida}"
    return ("default-src 'none'; "
            f"script-src 'self' '{HASH_IMPORTMAP}'; "
            "img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; font-src 'self'; "
            f"connect-src {salida}; "
            "media-src 'none'; object-src 'none'; frame-src 'none'; worker-src 'none'; manifest-src 'none'; "
            "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


def _sin_comentarios_js(src: str) -> str:
    """Quita comentarios // y /* */ respetando cadenas y plantillas (lo suficiente para el chequeo; no es un parser).
    Conserva los saltos de línea para que los números de línea de los errores sigan siendo correctos."""
    out, i, n = [], 0, len(src)
    while i < n:
        c = src[i]
        if c in "'\"`":
            j = i + 1
            while j < n and src[j] != c:
                j += 2 if src[j] == "\\" else 1
            out.append(src[i:j + 1])
            i = j + 1
        elif src.startswith("//", i):
            j = src.find("\n", i)
            i = n if j < 0 else j
        elif src.startswith("/*", i):
            j = src.find("*/", i + 2)
            out.append("\n" * src.count("\n", i, n if j < 0 else j))
            i = n if j < 0 else j + 2
        else:
            out.append(c)
            i += 1
    return "".join(out)


def _linea(texto: str, pos: int) -> int:
    return texto.count("\n", 0, pos) + 1


def _urls_absolutas(nombre: str, texto: str) -> list[str]:
    e = []
    for m in _RE_URL_ABS.finditer(texto):
        u = m.group(0)
        if u.startswith(_ESPACIOS_W3C):
            continue
        e.append(f"{nombre}:{_linea(texto, m.start())}: URL absoluta no permitida ({u[:60]}): usa archivos de la "
                 "carpeta del elemento o parámetros de imagen")
    for m in _RE_URL_PROTO_REL.finditer(texto):
        e.append(f"{nombre}:{_linea(texto, m.start())}: URL '//...' no permitida")
    return e


def revisar_js(nombre: str, src: str, carpeta: str | None = None) -> list[str]:
    """Errores de un archivo JS del elemento (`nombre` relativo a la carpeta, para los mensajes)."""
    e = []
    if len(src.encode("utf-8")) > MAX_JS:
        e.append(f"{nombre}: pesa más de {MAX_JS // 1024} KB")
    limpio = _sin_comentarios_js(src)
    for rx, motivo in _PROHIBIDOS_JS:
        m = rx.search(limpio)
        if m:
            e.append(f"{nombre}:{_linea(limpio, m.start())}: {motivo}")
    e += _urls_absolutas(nombre, limpio)
    for m in _RE_IMPORT.finditer(limpio):
        esp = m.group(2) if m.group(2) is not None else m.group(4)
        if esp is None or esp == "three" or esp.startswith("three/addons/"):
            continue
        if not (esp.startswith("./") or esp.startswith("../")):
            e.append(f"{nombre}: import '{esp[:60]}' no permitido (solo relativos './x.js' o 'three')")
            continue
        if carpeta is not None:
            base = os.path.dirname(os.path.join(carpeta, nombre))
            dest = os.path.realpath(os.path.join(base, esp))
            raiz = os.path.realpath(carpeta)
            if not dest.startswith(raiz + os.sep):
                e.append(f"{nombre}: import '{esp[:60]}' sale de la carpeta del elemento")
            elif not os.path.isfile(dest):
                e.append(f"{nombre}: import '{esp[:60]}' no existe")
    return e


def revisar_html(nombre: str, src: str, *, svg: bool = False) -> list[str]:
    """Errores de escena.html, de un .css o de un .svg del elemento."""
    e = []
    if len(src.encode("utf-8")) > MAX_HTML:
        e.append(f"{nombre}: pesa más de {MAX_HTML // 1024} KB")
    for rx, motivo in (_PROHIBIDOS_SVG if svg else _PROHIBIDOS_HTML):
        m = rx.search(src)
        if m:
            e.append(f"{nombre}:{_linea(src, m.start())}: {motivo}")
    e += _urls_absolutas(nombre, src)
    return e


def fragmento_html(src: str) -> str:
    """escena.html como fragmento: quita doctype, <html>, <head>, <body> y <title> (deja estilos y contenido)."""
    s = re.sub(r"<!doctype[^>]*>", "", src, flags=re.I)
    s = re.sub(r"<title\b[^>]*>.*?</title\s*>", "", s, flags=re.I | re.S)
    s = re.sub(r"</?\s*(?:html|head|body)\b[^>]*>", "", s, flags=re.I)
    return s


def archivo_codigo(carpeta: str) -> str:
    """Nombre del módulo principal: `codigo` del manifest si es un .js simple, si no `escena.js`."""
    mp = os.path.join(carpeta, "manifest.json")
    try:
        with open(mp, encoding="utf-8") as fh:
            m = json.load(fh)
        cod = m.get("codigo") if isinstance(m, dict) else None
        if isinstance(cod, str) and cod.endswith(EXT_CODIGO) and os.path.basename(cod) == cod:
            return cod
    except (OSError, ValueError):
        pass
    return ARCHIVO_ESCENA


def validar_elemento(carpeta: str) -> list[str]:
    """Chequeo estático de la carpeta de un elemento `html`. Lista vacía = válido."""
    if not carpeta or not os.path.isdir(carpeta):
        return [f"no existe la carpeta del elemento: {carpeta}"]
    e: list[str] = []
    raiz = os.path.realpath(carpeta)
    mp = os.path.join(carpeta, "manifest.json")
    if os.path.isfile(mp):
        try:
            with open(mp, encoding="utf-8") as fh:
                m = json.load(fh)
            if not isinstance(m, dict):
                e.append("manifest.json: debe ser un objeto")
            elif m.get("motor") not in (None, "html"):
                e.append(f"manifest.json: motor {m.get('motor')!r} no es 'html'")
        except (OSError, ValueError) as ex:
            e.append(f"manifest.json ilegible: {ex}")
    archivo = archivo_codigo(carpeta)
    if not os.path.isfile(os.path.join(carpeta, archivo)):
        return e + [f"falta {archivo} (módulo ES con export default {{ iniciar, dibujar, ... }})"]
    total, total_js, n = 0, 0, 0
    for dirpath, dirnames, files in os.walk(carpeta):
        for d in list(dirnames):
            if d == "__pycache__":
                dirnames.remove(d)
            elif d.startswith((".", "__")):
                e.append(f"carpeta '{d}' no permitida (sin ocultas ni '__')")
                dirnames.remove(d)
        for f in files:
            p = os.path.join(dirpath, f)
            rel = os.path.relpath(p, carpeta).replace("\\", "/")
            n += 1
            if os.path.islink(p) or not os.path.realpath(p).startswith(raiz + os.sep):
                e.append(f"{rel}: enlaces fuera de la carpeta no están permitidos")
                continue
            if f.startswith((".", "__")):
                e.append(f"{rel}: archivos ocultos o con '__' no están permitidos")
                continue
            ext = os.path.splitext(f)[1].lower()
            if ext not in EXT_PERMITIDAS:
                e.append(f"{rel}: tipo de archivo no permitido ({ext or 'sin extensión'})")
                continue
            tam = os.path.getsize(p)
            total += tam
            if ext not in EXT_CODIGO and ext not in (".html", ".css", ".svg"):
                continue
            try:
                with open(p, encoding="utf-8") as fh:
                    texto = fh.read()
            except (OSError, UnicodeDecodeError) as ex:
                e.append(f"{rel}: ilegible ({ex})")
                continue
            if ext in EXT_CODIGO:
                total_js += tam
                e += revisar_js(rel, texto, carpeta)
            else:
                e += revisar_html(rel, texto, svg=ext == ".svg")
    if n > MAX_ARCHIVOS:
        e.append(f"demasiados archivos ({n} > {MAX_ARCHIVOS})")
    if total > MAX_CARPETA:
        e.append(f"la carpeta pesa {total / 1e6:.1f} MB (máximo {MAX_CARPETA // (1024 * 1024)} MB)")
    if total_js > MAX_JS_TOTAL:
        e.append(f"el código suma {total_js // 1024} KB (máximo {MAX_JS_TOTAL // 1024} KB)")
    try:
        with open(os.path.join(carpeta, archivo), encoding="utf-8") as fh:
            src = _sin_comentarios_js(fh.read())
        if not re.search(r"\bexport\s+default\b", src):
            e.append(f"{archivo}: falta 'export default {{ ... }}'")
        if not re.search(r"\bdibujar\b", src):
            e.append(f"{archivo}: falta dibujar(t)")
    except (OSError, UnicodeDecodeError):
        pass
    return e
