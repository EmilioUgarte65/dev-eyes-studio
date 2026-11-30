# -*- coding: utf-8 -*-
"""Validación de seguridad del código de un plugin (sin ejecutarlo).

  * ffmpeg (efecto): la plantilla solo puede usar filtros de la LISTA BLANCA, etiquetas internas simples
    ([a], [b1]...) y ninguna opción que lea archivos, red, dispositivos o librerías (movie=, amovie=, sendcmd,
    zmq, frei0r, ladspa, subtitles, fontfile/textfile, lut3d file=...). Sin rutas.
  * ffmpeg (transición): solo una EXPRESIÓN de xfade custom (A, B, P, X, Y, W, H, PLANE y funciones de
    expresión de ffmpeg); sin comillas, corchetes ni punto y coma, así que no puede inyectar filtros.
  * GLSL: los shaders no tienen acceso a archivos ni red por naturaleza; solo se rechazan directivas de
    preprocesador peligrosas (#include, #extension, #version, directivas //! de libplacebo) y samplers extra.
    Los del Taller (defx/2) usan además `validar_glsl(..., estricto=True)`: ninguna directiva '#', sin texturas ni
    HOOKED, sin while/do y cada for con límites literales ≤ 64 vueltas (≤ 256 anidados) para no colgar la GPU.
  * JS: se rechaza código que nombre APIs de red, archivos, DOM o eval; además corre en un Worker sin esas
    APIs (ver app/static/plugins_sandbox_worker.js), así que aunque algo se escape no tiene a qué llamar.
"""
from __future__ import annotations

import math
import re

from .manifest import PluginError

FILTROS_PERMITIDOS = frozenset("""
null copy format setsar setdar scale crop pad hflip vflip transpose rotate
eq hue curves colorbalance colorchannelmixer colorlevels colortemperature vibrance colorcontrast colorcorrect
colorize monochrome huesaturation exposure negate lutrgb lutyuv lut geq selectivecolor grayworld
boxblur gblur avgblur smartblur unsharp dblur bilateral median
noise vignette lenscorrection chromashift rgbashift shufflepixels swaprect perspective
edgedetect sobel prewitt roberts convolution dilation erosion deflate inflate
split overlay blend tblend lagfun tmix maskedmerge alphamerge alphaextract
drawbox drawgrid fade elbg pixelize posterize displace tile
colorkey chromakey despill hqx xbr scale2ref
""".split())
PALABRAS_PROHIBIDAS = ("movie", "amovie", "sendcmd", "asendcmd", "zmq", "azmq", "frei0r", "ladspa", "lv2",
                       "subtitles", "http", "https", "ftp", "rtmp", "udp", "tcp", "file:", "pipe:", "concat:",
                       "lavfi", "openclsrc", "program_opencl", "libplacebo", "vulkan", "drawtext", "ass=",
                       "lut3d", "haldclut", "coreimage", "vapoursynth", "avisynth")
CLAVES_PROHIBIDAS = ("file", "path", "movie", "shader", "script", "dll", "program", "source", "url", "font",
                     "psfile", "filename")
RE_ETIQ = re.compile(r"\[([^\]]*)\]")
RE_ETIQ_OK = re.compile(r"^[a-z][a-z0-9_]{0,15}$")


def _sin_comillas(s: str) -> tuple[str, list[str]]:
    """Reemplaza los tramos '...' por Q y devuelve también su contenido (para revisarlo aparte)."""
    partes, out, i, dentro, buf = [], [], 0, False, []
    for ch in s:
        if ch == "'":
            if dentro:
                partes.append("".join(buf))
                buf = []
                out.append("Q")
            dentro = not dentro
            continue
        (buf if dentro else out).append(ch)
    if dentro:
        raise PluginError("comilla sin cerrar en la plantilla de filtros")
    return "".join(out), partes


def _revisar_texto(s: str, donde: str):
    bajo = s.lower()
    for p in PALABRAS_PROHIBIDAS:
        if re.search(r"(?<![a-z0-9_])" + re.escape(p) + r"(?![a-z0-9_])", bajo) or (p.endswith((":", "=")) and p in bajo):
            raise PluginError(f"{donde}: '{p}' no está permitido en un plugin")
    if re.search(r"[a-zA-Z]:[\\/]|\\\\|(^|[=:'\s])/[a-zA-Z]|\.\.[\\/]|~[\\/]", s):
        raise PluginError(f"{donde}: no se permiten rutas de archivo")
    if "%" in s and re.search(r"%[A-Za-z_]+%", s):
        raise PluginError(f"{donde}: no se permiten variables de entorno")


def validar_filtro_ffmpeg(plantilla: str) -> list[str]:
    """Valida una plantilla de filtros de efecto (ya con las {variables} sustituidas o no). Devuelve los
    nombres de filtro usados. Lanza PluginError si algo no está permitido."""
    if not isinstance(plantilla, str) or not plantilla.strip():
        raise PluginError("la plantilla de filtros está vacía")
    if len(plantilla) > 8000:
        raise PluginError("la plantilla de filtros es demasiado larga (máx. 8000 caracteres)")
    if any(c in plantilla for c in "\n\r\t`$\x00"):
        raise PluginError("la plantilla tiene caracteres no permitidos (saltos de línea, `, $)")
    # las {variables} se evalúan a números/expresiones: se validan como texto neutro
    s = re.sub(r"\{[A-Za-z_][A-Za-z0-9_]*\}", "1", plantilla)
    _revisar_texto(s, "plantilla")
    plano, citas = _sin_comillas(s)
    for c in citas:
        if re.search(r"[\[\];]", c):
            raise PluginError("las expresiones entre comillas no pueden tener [ ] ni ;")
    for et in RE_ETIQ.findall(plano):
        if not RE_ETIQ_OK.match(et):
            raise PluginError(f"etiqueta [{et}] no permitida (solo etiquetas internas como [a], [capa1]; nada de [0:v])")
    usados = []
    for cadena in plano.split(";"):
        cadena = RE_ETIQ.sub("", cadena).strip()
        if not cadena:
            raise PluginError("hay una cadena vacía en la plantilla")
        for f in cadena.split(","):
            f = f.strip()
            m = re.match(r"^([a-z0-9_]+)(@[a-z0-9_]+)?(=(.*))?$", f, re.S)
            if not m:
                raise PluginError(f"filtro mal formado: {f[:60]!r}")
            nombre, opts = m.group(1), m.group(4) or ""
            if nombre not in FILTROS_PERMITIDOS:
                raise PluginError(f"el filtro '{nombre}' no está en la lista blanca de plugins")
            for par in opts.split(":"):
                clave = par.split("=", 1)[0].strip().lower() if "=" in par else ""
                if clave and any(k in clave for k in CLAVES_PROHIBIDAS):
                    raise PluginError(f"{nombre}: la opción '{clave}' no está permitida (archivos/red)")
            usados.append(nombre)
    return usados


FUNCS_EXPR = {"if", "ifnot", "lt", "lte", "gt", "gte", "eq", "between", "clip", "abs", "min", "max", "sin", "cos",
              "tan", "asin", "acos", "atan", "atan2", "exp", "log", "pow", "sqrt", "floor", "ceil", "round", "trunc",
              "mod", "hypot", "st", "ld", "not", "sgn", "squish", "gauss", "random", "bitand", "bitor", "isnan",
              "isinf", "lerp", "PI", "E", "PHI", "A", "B", "P", "X", "Y", "W", "H", "PLANE", "a0", "a1", "a2", "a3",
              "b0", "b1", "b2", "b3", "while", "taylor", "root", "print", "floor"}


def validar_expr_xfade(expr: str) -> None:
    """Expresión de xfade custom (transiciones del motor ffmpeg)."""
    if not isinstance(expr, str) or not expr.strip():
        raise PluginError("la expresión de la transición está vacía")
    if len(expr) > 6000:
        raise PluginError("la expresión es demasiado larga (máx. 6000 caracteres)")
    s = re.sub(r"\{[A-Za-z_][A-Za-z0-9_]*\}", "1", expr)
    if re.search(r"[^A-Za-z0-9_().,+\-*/^<>=!?:\s]", s):
        raise PluginError("la expresión tiene caracteres no permitidos (solo números, operadores y funciones)")
    for w in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", s):
        if w not in FUNCS_EXPR:
            raise PluginError(f"'{w}' no es una variable ni función permitida en la expresión de xfade")


def validar_glsl(src: str, tipo: str, estricto: bool = False) -> dict:
    """Revisa un shader (formato gl-transitions para transiciones; `vec4 efecto(vec2 uv)` para efectos) y
    devuelve sus uniforms: {nombre: (tipo, defecto_texto)}."""
    if not isinstance(src, str) or not src.strip():
        raise PluginError("el shader está vacío")
    if len(src) > 48000:
        raise PluginError("el shader es demasiado largo")
    for d in ("#include", "#extension", "#version", "#pragma", "//!"):
        if d in src:
            raise PluginError(f"el shader no puede usar '{d}'")
    fn = {"transicion": "transition", "fondo": "fondo"}.get(tipo, "efecto")
    if not re.search(r"vec4\s+" + fn + r"\s*\(\s*vec2\s+\w+\s*\)", src):
        raise PluginError(f"el shader debe definir 'vec4 {fn}(vec2 uv)'")
    if estricto:
        validar_glsl_estricto(src)
    unis = {}
    for m in re.finditer(r"uniform\s+(\w+)\s+(\w+)\s*;[ \t]*(?://\s*=\s*([^\n]+))?", src):
        t, nom, dv = m.group(1), m.group(2), (m.group(3) or "").strip().rstrip(";")
        if t.startswith("sampler"):
            raise PluginError(f"el uniform '{nom}' es una textura ({t}); los plugins no pueden leer imágenes extra")
        if t not in ("float", "int", "bool", "vec2", "vec3", "vec4", "ivec2"):
            raise PluginError(f"tipo de uniform no soportado: {t} {nom}")
        unis[nom] = (t, dv)
    return unis


MAX_ITER_BUCLE = 64          # §4.4: tope de iteraciones por bucle en un shader del Taller
MAX_ITER_ANIDADO = 256       # producto de bucles anidados (por píxel): evita colgar la GPU (TDR)
GLSL_PROHIBIDO_2 = ("sampler", "texture", "texture2D", "textureLod", "textureGrad", "textureGather", "texelFetch", "textureSize", "imageLoad", "imageStore", "image2D",
                    "buffer", "shared", "atomic", "barrier", "HOOKED", "while", "do", "goto", "asm")
_RE_FOR = re.compile(r"\bfor\s*\(")
_RE_CAB = re.compile(r"^\s*(?:(?:int|float|uint)\s+)?(\w+)\s*=\s*([-+]?\d+(?:\.\d*)?)\s*;\s*(\w+)\s*(<=|<|>=|>)\s*"
                     r"([-+]?\d+(?:\.\d*)?)\s*;\s*(?:(\+\+|--)\s*(\w+)|(\w+)\s*(\+\+|--|\+=|-=)\s*"
                     r"([-+]?\d+(?:\.\d*)?)?)\s*$")


def _sin_comentarios_glsl(src: str) -> str:
    return re.sub(r"//[^\n]*|/\*.*?\*/", " ", src, flags=re.S)


def _fin_bloque(s: str, i: int) -> int:
    """Índice del final del cuerpo de un bucle que empieza en s[i:] (bloque {..} o una sentencia ;)."""
    while i < len(s) and s[i].isspace():
        i += 1
    if i < len(s) and s[i] == "{":
        prof = 0
        for j in range(i, len(s)):
            if s[j] == "{":
                prof += 1
            elif s[j] == "}":
                prof -= 1
                if prof == 0:
                    return j + 1
        raise PluginError("llaves sin cerrar en el shader")
    j = s.find(";", i)
    return len(s) if j < 0 else j + 1


def validar_glsl_estricto(src: str) -> None:
    """Reglas extra de los shaders del Taller (defx/2): sin ninguna directiva `#`, sin texturas ni recursos de
    GPU, sin while/do, y cada `for` con límites literales y ≤ 64 iteraciones (≤ 256 anidados). Lanza PluginError."""
    s = _sin_comentarios_glsl(src)
    if "#" in s:
        raise PluginError("los shaders del Taller no pueden usar directivas '#' (usa const float PI = 3.14159;)")
    for w in GLSL_PROHIBIDO_2:
        if re.search(r"(?<![A-Za-z0-9_])" + w + r"(?![A-Za-z0-9_])" if w not in ("sampler", "HOOKED", "image2D")
                     else w, s):
            raise PluginError(f"el shader no puede usar '{w}' (solo getColor/getFromColor/getToColor leen la imagen)")
    tramos = []
    for m in _RE_FOR.finditer(s):
        prof, j = 0, m.end() - 1
        for j in range(m.end() - 1, len(s)):
            if s[j] == "(":
                prof += 1
            elif s[j] == ")":
                prof -= 1
                if prof == 0:
                    break
        cab = s[m.end():j]
        mm = _RE_CAB.match(cab)
        if not mm:
            raise PluginError(f"bucle 'for ({cab.strip()[:60]})' sin límites literales: usa for (int i = 0; i < 16; i++)")
        var, a, var2, op, b = mm.group(1), float(mm.group(2)), mm.group(3), mm.group(4), float(mm.group(5))
        inc_var = mm.group(7) or mm.group(8)
        inc_op = mm.group(6) or mm.group(9)
        paso = float(mm.group(10)) if mm.group(10) else 1.0
        if var2 != var or inc_var != var:
            raise PluginError(f"bucle 'for ({cab.strip()[:60]})': la variable del límite y del paso debe ser '{var}'")
        if inc_op in ("--", "-="):
            paso = -paso
        if paso == 0 or (op in ("<", "<=") and paso < 0) or (op in (">", ">=") and paso > 0):
            raise PluginError(f"bucle 'for ({cab.strip()[:60]})' no termina")
        rango = (b - a) / paso
        if rango < 0:
            n = 0
        elif op in ("<=", ">="):
            n = math.floor(rango + 1e-9) + 1
        else:
            n = math.ceil(rango - 1e-9)
        if n > MAX_ITER_BUCLE:
            raise PluginError(f"bucle 'for ({cab.strip()[:60]})' de {n} vueltas: máximo {MAX_ITER_BUCLE}")
        fin = _fin_bloque(s, j + 1)
        cuerpo = s[j + 1:fin]
        if re.search(r"(?<![A-Za-z0-9_.])" + re.escape(var) + r"\s*(?:[-+*/]?=(?!=)|\+\+|--)|(?:\+\+|--)\s*"
                     + re.escape(var) + r"(?![A-Za-z0-9_])", cuerpo):
            raise PluginError(f"el bucle cambia su variable '{var}' por dentro (podría no terminar)")
        tramos.append((m.start(), fin, n))
    for a, b, n in tramos:
        prod = n
        for a2, b2, n2 in tramos:
            if a2 < a and b <= b2:
                prod *= max(n2, 1)
        if prod > MAX_ITER_ANIDADO:
            raise PluginError(f"bucles anidados de {prod} vueltas por píxel: máximo {MAX_ITER_ANIDADO}")


JS_PROHIBIDO = ("fetch", "XMLHttpRequest", "WebSocket", "importScripts", "import", "require", "eval", "Function",
                "document", "window", "localStorage", "sessionStorage", "indexedDB", "navigator", "location",
                "postMessage", "EventSource", "Worker", "SharedWorker", "WebAssembly", "caches", "globalThis",
                "constructor", "__proto__", "prototype", "process", "setTimeout", "setInterval",
                "Atomics", "SharedArrayBuffer", "BroadcastChannel", "self", "createObjectURL")


def validar_js(src: str) -> None:
    """Código JS (motor de animación): debe definir `function dibujar(ctx, t, p, info)` y no nombrar APIs
    peligrosas. Corre además en un Worker sin red ni DOM."""
    if not isinstance(src, str) or not src.strip():
        raise PluginError("el código JS está vacío")
    if len(src) > 48000:
        raise PluginError("el código JS es demasiado largo")
    if not re.search(r"function\s+dibujar\s*\(", src):
        raise PluginError("el código debe definir 'function dibujar(ctx, t, p, info)'")
    sin_com = re.sub(r"//[^\n]*|/\*.*?\*/", "", src, flags=re.S)
    sin_txt = re.sub(r"'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\"", "''", sin_com)
    if "`" in sin_txt:
        raise PluginError("no se permiten plantillas con ` en el código del plugin")
    for w in JS_PROHIBIDO:
        if re.search(r"(?<![A-Za-z0-9_$])" + re.escape(w) + r"(?![A-Za-z0-9_$])", sin_txt):
            raise PluginError(f"el código no puede usar '{w}' (sandbox de plugins)")
    if re.search(r"[\w$)\]]\s*\[\s*['\"]", sin_com):
        raise PluginError("no se permite acceso a propiedades por cadena (obj['...']) en el sandbox")
