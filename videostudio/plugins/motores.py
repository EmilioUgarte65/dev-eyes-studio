# -*- coding: utf-8 -*-
"""Motores de los plugins: traducen (manifest + código + valores de parámetros) a filtros de ffmpeg.

  ffmpeg  efecto: plantilla de filtros con {variables}; transición: expresión de xfade custom.
  glsl    ffmpeg `libplacebo` (Vulkan) con un shader de usuario (formato mpv/libplacebo) generado a partir del
          shader del plugin (formato gl-transitions para transiciones, `vec4 efecto(vec2 uv)` para efectos).
          El MISMO código se envuelve para WebGL en el visor del editor (glsl_webgl()).
  js      motor de animación: `function dibujar(ctx, t, p, info)` en un Worker aislado de un navegador headless
          (motor_js.py) -> capa .mov con alfa superpuesta a la toma.
"""
from __future__ import annotations

import hashlib
import json
import os
import re

from . import params as P
from . import sandbox
from .manifest import PluginError
from videostudio import legado as _legado

VERSION_MOTOR = "defx-m2"   # súbelo si cambia la forma de generar shaders o filtros (invalida caché)
# m2 (9-nov-2026): el contador `frame` de libplacebo empieza en 1 (medido): el cuadro n es frame-1. Antes los
# golpes, ventanas y el progress de las transiciones GLSL iban un cuadro adelantados.
_N = "float(frame - 1)"


# ============================================================================================== utilidades
def _f(x: float) -> str:
    return P._f(x)


def _n(x: float) -> str:
    return P._n(x)


def _hex_rgb01(h: str) -> tuple:
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (1, 3, 5))


def usa_golpe(m: dict, codigo: str) -> bool:
    return bool(re.search(r"\bgolpe\b|\{golpe(_T)?\}|info\.golpe", codigo)) or bool(m.get("al_beat"))


def compilar_prueba(m: dict, codigo: str) -> dict:
    """Validación estática (sandbox) + coherencia código/parámetros. Lanza PluginError. Devuelve info."""
    motor, tipo = m["motor"], m["tipo"]
    ps = {p["id"]: p for p in m.get("parametros", [])}
    if motor == "ffmpeg":
        if any(p.get("tipo") in ("str", "vec2", "vec3", "vec4") for p in ps.values()):
            raise PluginError("el motor ffmpeg solo admite parámetros num, int, bool, color y enum")
        for p in ps.values():
            if p.get("tipo") == "enum" and not all(re.fullmatch(r"[A-Za-z0-9_.-]{1,32}", str(o)) for o in p["opciones"]):
                raise PluginError(f"opciones de '{p['id']}': solo letras, números, . _ -")
        usados = set(re.findall(r"\{([A-Za-z_][A-Za-z0-9_]*)\}", codigo))
        validos = set(ps) | {f"{k}_{s}" for k in ps for s in ("T", "r", "g", "b")} | BUILTINS_FF
        malos = usados - validos
        if malos:
            raise PluginError(f"variables desconocidas en la plantilla: {', '.join(sorted(malos))}")
        if tipo == "transicion":
            sandbox.validar_expr_xfade(codigo)
            if any(p.get("animable") and p.get("tipo") in ("num", "int") for p in ps.values()):
                pass   # en xfade los parámetros son constantes (se animan con P)
        else:
            sandbox.validar_filtro_ffmpeg(codigo)
        return {"motor": motor}
    if motor in ("py", "html", "audio", "pieza"):
        # tipos del Taller (defx/2): la validación vive en videostudio.taller (sandbox de Python, escenas, JSON)
        from videostudio.taller.validar import validar_codigo
        errs = validar_codigo(m, codigo)
        if errs:
            raise PluginError("; ".join(errs[:6]))
        return {"motor": motor}
    if motor == "glsl":
        tipo_gl = "transicion" if tipo == "transicion" else ("fondo" if tipo == "fondo" else "efecto")
        unis = sandbox.validar_glsl(codigo, tipo_gl, estricto=_legado.formato(m.get("formato")) == "defx/2")
        for k, p in ps.items():
            if p.get("tipo") in ("texto", "lista", "lista_texto", "imagen", "trozos"):
                raise PluginError(f"el parámetro '{k}' es {p.get('tipo')}: un shader solo recibe números, "
                                  "colores, bool, enum y vecN")
            if k not in unis:
                raise PluginError(f"el parámetro '{k}' no está declarado en el shader (uniform)")
            esperado = _TIPO_GLSL.get(p.get("tipo", "num"))
            if esperado and unis[k][0].lstrip("i") != esperado.lstrip("i") and not (esperado == "int" and unis[k][0] == "float"):
                raise PluginError(f"el uniform '{k}' es {unis[k][0]} pero el parámetro es {p.get('tipo')} ({esperado})")
        faltan = set(unis) - set(ps)
        if faltan:
            raise PluginError(f"uniforms sin parámetro en el manifest: {', '.join(sorted(faltan))}")
        return {"motor": motor, "uniforms": unis}
    if motor == "js":
        sandbox.validar_js(codigo)
        return {"motor": motor}
    raise PluginError(f"motor desconocido: {motor}")


_TIPO_GLSL = {"num": "float", "int": "int", "bool": "bool", "color": "vec3", "enum": "int", "vec2": "vec2",
              "vec3": "vec3", "vec4": "vec4"}
BUILTINS_FF = {"W", "H", "S", "fps", "dur", "desde", "hasta", "progreso", "progreso_T", "golpe", "golpe_T", "t"}


# ============================================================================================== ffmpeg
def _valor_ff(p: dict, v, var: str, t0: float, beats: list) -> str:
    tipo = p.get("tipo", "num")
    if tipo == "bool":
        return "1" if v else "0"
    if tipo == "color":
        return "0x" + v[1:].upper()
    if tipo == "enum":
        return str(v)
    return P.expr_ffmpeg(v, var, t0, beats)


def expandir_plantilla(m: dict, codigo: str, vals: dict, *, VW: int, VH: int, fps: int, s: float,
                       a: float, b: float, golpes: list, beats_por_param: dict) -> str:
    """Sustituye las {variables} de una plantilla de efecto. Tiempos en segundos LOCALES a la toma."""
    ps = {p["id"]: p for p in m.get("parametros", [])}
    d = max(b - a, 1e-6)
    env = {"W": str(VW), "H": str(VH), "S": _n(s), "fps": str(fps), "dur": _n(d), "desde": _n(a), "hasta": _n(b)}
    for var, suf in (("t", ""), ("T", "_T")):
        env["progreso" + suf] = f"clip(({var}-{_n(a)})/{_n(d)},0,1)"
        env["golpe" + suf] = (P.expr_ffmpeg({"beat": {"base": 0.0, "pico": 1.0, "caida": 8.0, "cada": 1}}, var, 0.0,
                                            golpes) if golpes else "0")
    env["t"] = "t"
    for k, p in ps.items():
        v = vals.get(k, p.get("defecto"))
        bt = beats_por_param.get(k, [])
        env[k] = _valor_ff(p, v, "t", a, [x - a for x in bt])
        env[k + "_T"] = _valor_ff(p, v, "T", a, [x - a for x in bt])
        if p.get("tipo") == "color":
            r, g, bb = (int(v[i:i + 2], 16) for i in (1, 3, 5))
            env[k + "_r"], env[k + "_g"], env[k + "_b"] = str(r), str(g), str(bb)
    return re.sub(r"\{([A-Za-z_][A-Za-z0-9_]*)\}", lambda mm: env.get(mm.group(1), mm.group(0)), codigo)


def segmento_ffmpeg(m: dict, codigo: str, vals: dict, *, VW: int, VH: int, fps: int, s: float, a: float, b: float,
                    dur: float, golpes: list, beats_por_param: dict, prefijo: str) -> str:
    """Segmento para la fase post de una toma (sin coma inicial ni final)."""
    tpl = expandir_plantilla(m, codigo, vals, VW=VW, VH=VH, fps=fps, s=s, a=a, b=b, golpes=golpes,
                             beats_por_param=beats_por_param)
    sandbox.validar_filtro_ffmpeg(tpl)
    tpl = re.sub(r"\[([a-z][a-z0-9_]{0,15})\]", lambda mm: f"[{prefijo}{mm.group(1)}]", tpl)
    cuerpo = f"{tpl},scale={VW}:{VH},setsar=1,format=yuv420p"
    if a <= 1e-6 and b >= dur - 1e-6:
        return cuerpo
    x, y, z = f"{prefijo}_o", f"{prefijo}_e", f"{prefijo}_r"
    return (f"split[{x}][{y}];[{y}]{cuerpo}[{z}];"
            f"[{x}][{z}]overlay=enable='between(t,{_n(a)},{_n(b - 1e-4)})':format=auto,format=yuv420p")


def expr_transicion_ffmpeg(m: dict, codigo: str, vals: dict) -> str:
    """Cadena `custom:expr='...'` para xfade."""
    ps = {p["id"]: p for p in m.get("parametros", [])}
    env = {"progreso": "(1-P)", "golpe": "0"}
    for k, p in ps.items():
        v = vals.get(k, p.get("defecto"))
        if P.es_animado(v):
            v = P.evaluar(v, 0.0)
        env[k] = _valor_ff(p, v, "t", 0.0, [])
    e = re.sub(r"\{([A-Za-z_][A-Za-z0-9_]*)\}", lambda mm: env.get(mm.group(1), mm.group(0)), codigo)
    sandbox.validar_expr_xfade(e)
    return f"custom:expr='{e}'"


# ============================================================================================== GLSL
RE_UNIFORM = re.compile(r"uniform\s+(\w+)\s+(\w+)\s*;[ \t]*(?://[^\n]*)?")


def _lit_glsl(tipo_u: str, p: dict, v) -> str:
    t = p.get("tipo", "num")
    if t == "bool":
        return "true" if v else "false"
    if t == "enum":
        ops = p.get("opciones", [])
        return str(ops.index(v) if v in ops else 0)
    if t == "color":
        r, g, b = _hex_rgb01(v)
        return f"vec3({_f(r)},{_f(g)},{_f(b)})"
    if t.startswith("vec"):
        return f"{tipo_u}({','.join(_f(x) if tipo_u[0] != 'i' else str(int(x)) for x in v)})"
    if tipo_u == "int":
        return str(int(round(v)))
    return _f(v)


def _asignaciones(m: dict, codigo: str, vals: dict, var: str, t0: float, beats_por_param: dict) -> tuple[str, str]:
    """(declaraciones globales que reemplazan a los uniforms, asignaciones al inicio del hook)."""
    ps = {p["id"]: p for p in m.get("parametros", [])}
    unis = {mm.group(2): mm.group(1) for mm in RE_UNIFORM.finditer(codigo)}
    asig = []
    for k, tu in unis.items():
        p = ps.get(k, {"tipo": "num"})
        v = vals.get(k, p.get("defecto"))
        if P.es_animado(v):
            bt = [x - t0 for x in beats_por_param.get(k, [])]
            e = P.expr_glsl(v, var, t0, bt)
            asig.append(f"    {k} = {'int(' + e + ')' if tu == 'int' else e};")
        else:
            asig.append(f"    {k} = {_lit_glsl(tu, p, v)};")
    return "\n".join(asig), ""


def _codigo_sin_uniforms(codigo: str) -> str:
    return RE_UNIFORM.sub(lambda mm: f"{mm.group(1)} {mm.group(2)};", codigo)


_CAB = "//!HOOK MAIN\n//!BIND HOOKED\n//!DESC deveyes {desc}\n\n#define texture2D texture\n"


def glsl_libplacebo_transicion(m: dict, codigo: str, vals: dict, n_cuadros: int, fps: int, ratio: float) -> str:
    """Shader de usuario de libplacebo para una transición. La entrada es A (arriba) y B (abajo) apiladas
    (alto 2H); la salida útil es la mitad de arriba (se recorta después)."""
    asig, _ = _asignaciones(m, codigo, vals, "de_tiempo", 0.0, {})
    cuerpo = _codigo_sin_uniforms(codigo)
    return (_CAB.format(desc=m["id"]) + f"""
float progress;
float ratio;
float de_tiempo;
vec4 de_tex(vec2 uv, float mitad) {{
    float y = clamp(1.0 - uv.y, 0.0, 1.0) * 0.5;
    y = clamp(y, 0.5 / HOOKED_size.y, 0.5 - 0.5 / HOOKED_size.y) + mitad;
    return HOOKED_tex(vec2(clamp(uv.x, 0.0, 1.0), y));
}}
vec4 getFromColor(vec2 uv) {{ return de_tex(uv, 0.0); }}
vec4 getToColor(vec2 uv) {{ return de_tex(uv, 0.5); }}

{cuerpo}

vec4 hook() {{
    vec2 pos = HOOKED_pos;
    if (pos.y >= 0.5) return HOOKED_tex(pos);
    de_tiempo = {_N} / {_f(fps)};
    progress = clamp({_N} / {_f(max(n_cuadros, 1))}, 0.0, 1.0);
    ratio = {_f(ratio)};
{asig}
    vec4 c = transition(vec2(pos.x, 1.0 - pos.y * 2.0));
    return vec4(c.rgb, 1.0);
}}
""")


_CENTINELA = "    if (any(isnan(c)) || any(isinf(c))) c = vec4(1.0, 0.0, 1.0, 1.0);\n"
_LLAMADA_EFECTO = "    vec4 c = efecto(vec2(pos.x, 1.0 - pos.y));\n"


def glsl_libplacebo_fondo(m: dict, codigo: str, vals: dict, *, fps: int, ratio: float, VW: int, VH: int,
                          a: float, b: float, golpes: list, beats_por_param: dict, centinela_nan: bool = False) -> str:
    """Shader de libplacebo para un FONDO procedural (defx/2, `vec4 fondo(vec2 uv)`) en [a, b): se aplica sobre una
    entrada `color=black` del tamaño de la capa; fuera de la ventana deja la entrada. `centinela_nan` pinta de
    magenta puro los píxeles NaN/Inf (lo usa la prueba del Taller para contarlos)."""
    asig, _ = _asignaciones(m, codigo, vals, "de_t", a, beats_por_param)
    cuerpo = _codigo_sin_uniforms(codigo)
    g = ("0.0" if not golpes else
         "min(1.0," + "+".join(f"step({_f(x)},de_t)*exp(-max(de_t-{_f(x)},0.0)*8.0)" for x in golpes[:200]) + ")")
    return (_CAB.format(desc=m["id"]) + f"""
float tiempo;
float progress;
float ratio;
float golpe;
vec2 resolucion;
float de_t;

{cuerpo}

vec4 hook() {{
    vec2 pos = HOOKED_pos;
    de_t = {_N} / {_f(fps)};
    if (de_t < {_f(a)} || de_t >= {_f(b)}) return HOOKED_tex(pos);
    tiempo = de_t - {_f(a)};
    progress = clamp(tiempo / {_f(max(b - a, 1e-6))}, 0.0, 1.0);
    ratio = {_f(ratio)};
    resolucion = vec2({_f(VW)}, {_f(VH)});
    golpe = {g};
{asig}
    vec4 c = fondo(vec2(pos.x, 1.0 - pos.y));
{_CENTINELA if centinela_nan else ""}    return vec4(clamp(c.rgb, 0.0, 1.0), 1.0);
}}
""")


def glsl_libplacebo_efecto(m: dict, codigo: str, vals: dict, *, fps: int, ratio: float, VW: int, VH: int,
                           a: float, b: float, golpes: list, beats_por_param: dict, centinela_nan: bool = False) -> str:
    """Shader de usuario de libplacebo para un efecto por cuadro en la ventana [a, b) (s locales a la toma).
    `centinela_nan` pinta de magenta puro los píxeles NaN/Inf (solo para la prueba del Taller)."""
    if centinela_nan:
        sh = glsl_libplacebo_efecto(m, codigo, vals, fps=fps, ratio=ratio, VW=VW, VH=VH, a=a, b=b, golpes=golpes,
                                    beats_por_param=beats_por_param)
        return sh.replace(_LLAMADA_EFECTO, _LLAMADA_EFECTO + _CENTINELA)
    asig, _ = _asignaciones(m, codigo, vals, "de_t", a, beats_por_param)
    cuerpo = _codigo_sin_uniforms(codigo)
    g = ("0.0" if not golpes else
         "min(1.0," + "+".join(f"step({_f(x)},de_t)*exp(-max(de_t-{_f(x)},0.0)*8.0)" for x in golpes[:200]) + ")")
    return (_CAB.format(desc=m["id"]) + f"""
float tiempo;
float progress;
float ratio;
float golpe;
vec2 resolucion;
float de_t;
vec4 getColor(vec2 uv) {{ return HOOKED_tex(vec2(clamp(uv.x, 0.0, 1.0), clamp(1.0 - uv.y, 0.0, 1.0))); }}

{cuerpo}

vec4 hook() {{
    vec2 pos = HOOKED_pos;
    de_t = {_N} / {_f(fps)};
    if (de_t < {_f(a)} || de_t >= {_f(b)}) return HOOKED_tex(pos);
    tiempo = de_t - {_f(a)};
    progress = clamp(tiempo / {_f(max(b - a, 1e-6))}, 0.0, 1.0);
    ratio = {_f(ratio)};
    resolucion = vec2({_f(VW)}, {_f(VH)});
    golpe = {g};
{asig}
    vec4 c = efecto(vec2(pos.x, 1.0 - pos.y));
    return vec4(c.rgb, 1.0);
}}
""")


def glsl_webgl(m: dict, codigo: str) -> str:
    """Fragment shader WebGL1 (GLSL ES 1.00) para el visor del editor. Uniforms: los del plugin +
    progress, ratio (y en efectos tiempo, golpe, resolucion). Texturas: de_from / de_to (o de_src), subidas con
    UNPACK_FLIP_Y (uv con origen abajo a la izquierda, como gl-transitions)."""
    if m["tipo"] == "transicion":
        pre = ("uniform sampler2D de_from;\nuniform sampler2D de_to;\nuniform float progress;\nuniform float ratio;\n"
               "vec4 getFromColor(vec2 uv){ return texture2D(de_from, uv); }\n"
               "vec4 getToColor(vec2 uv){ return texture2D(de_to, uv); }\n")
        main = "void main(){ gl_FragColor = vec4(transition(vUv).rgb, 1.0); }\n"
    else:
        pre = ("uniform sampler2D de_src;\nuniform float progress;\nuniform float ratio;\nuniform float tiempo;\n"
               "uniform float golpe;\nuniform vec2 resolucion;\n"
               "vec4 getColor(vec2 uv){ return texture2D(de_src, clamp(uv, 0.0, 1.0)); }\n")
        main = "void main(){ gl_FragColor = vec4(efecto(vUv).rgb, 1.0); }\n"
    return "precision highp float;\nvarying vec2 vUv;\n" + pre + "\n" + codigo + "\n" + main


def ruta_shader(cache_dir: str, texto: str) -> str:
    """Guarda el shader en la caché por hash y devuelve la ruta (mismo texto -> mismo archivo)."""
    h = hashlib.sha256((VERSION_MOTOR + texto).encode("utf-8")).hexdigest()[:20]
    d = os.path.join(cache_dir or os.path.join(os.path.expanduser("~"), ".deveyes_cache"), "plugins", "shaders")
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, f"{h}.glsl")
    if not os.path.exists(p):
        tmp = p + f".tmp{os.getpid()}"
        with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(texto)
        os.replace(tmp, p)
    return p


def _ruta_ff(p: str) -> str:
    return "'" + os.path.abspath(p).replace("\\", "/").replace(":", "\\:").replace("'", "\\'") + "'"


def filtro_libplacebo(ruta: str, w: int, h: int) -> str:
    return f"libplacebo=w={w}:h={h}:custom_shader_path={_ruta_ff(ruta)}:dithering=none,format=yuv420p,setsar=1"


_LIBPLACEBO: dict = {}


def libplacebo_disponible() -> bool:
    """¿El ffmpeg trae libplacebo y hay dispositivo Vulkan? (se prueba una vez por proceso)."""
    if "ok" in _LIBPLACEBO:
        return _LIBPLACEBO["ok"]
    import subprocess
    try:
        from videostudio.engine.ffmpeg import FFMPEG
    except Exception:  # pragma: no cover
        FFMPEG = "ffmpeg"
    try:
        r = subprocess.run([FFMPEG, "-hide_banner", "-v", "error", "-f", "lavfi", "-i", "color=c=red:s=64x64:d=0.1",
                            "-vf", "libplacebo=w=64:h=64", "-f", "null", "-"], capture_output=True, timeout=60,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        ok = r.returncode == 0
    except Exception:
        ok = False
    _LIBPLACEBO["ok"] = ok
    return ok


# ============================================================================================== transiciones en la unión
def parsear_tipo(tipo: str) -> tuple[str, dict]:
    """'gl.crosswarp@1.0.0?direction=[1,0]&x=2' -> ('gl.crosswarp@1.0.0', {'direction': [1, 0], 'x': 2})."""
    ref, _, q = tipo.partition("?")
    vals = {}
    for par in filter(None, q.split("&")):
        k, _, v = par.partition("=")
        try:
            vals[k] = json.loads(v)
        except ValueError:
            vals[k] = v
    return ref, vals


def filtro_union_glsl(ruta_shader_: str, cur: str, lab_b: str, T: float, dur: float, fps: int, VW: int, VH: int,
                      salida: str, pref: str) -> str:
    """Reemplazo de `[cur][lab_b]xfade=...:offset=T[salida]` con un shader: la cabeza de B se reemplaza por
    shader(cola de A, cabeza de B) (overlay sobre B, que conserva su base de tiempo) y el xfade final solo copia
    B (`expr='B'`), así la duración, el offset y la base de tiempo son idénticos a los de un xfade normal."""
    nt = int(round(T * fps))
    nd = max(1, int(round(dur * fps)))
    return (f"[{cur}]split[{pref}a0][{pref}a1];"
            f"[{pref}a1]trim=start_frame={nt}:end_frame={nt + nd},setpts=PTS-STARTPTS[{pref}ao];"
            f"[{lab_b}]split[{pref}b0][{pref}b1];"
            f"[{pref}b0]trim=end_frame={nd},setpts=PTS-STARTPTS[{pref}bo];"
            f"[{pref}ao][{pref}bo]vstack,format=yuv420p,{filtro_libplacebo(ruta_shader_, VW, VH * 2)},"
            f"crop={VW}:{VH}:0:0,setsar=1[{pref}tr];"
            f"[{pref}b1][{pref}tr]overlay=eof_action=pass:format=auto,format=yuv420p[{pref}bn];"
            f"[{pref}a0][{pref}bn]xfade=transition=custom:expr='B':duration={dur:.6f}:offset={T:.6f}[{salida}]")
