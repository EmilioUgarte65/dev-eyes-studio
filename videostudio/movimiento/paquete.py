# -*- coding: utf-8 -*-
"""Arma el programa del navegador (runtime + estilos + fuentes) y las páginas que lo usan.

Un solo runtime para todo: la vista previa que se reproduce en vivo y el render cuadro por cuadro son el mismo código.
"""
from __future__ import annotations

import base64
import functools
import glob
import json
import os
import re

AQUI = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(AQUI, "web")
FUENTES = os.path.join(AQUI, "fuentes")
THREE = os.path.join(os.path.dirname(AQUI), "app", "static", "anim", "vendor", "three", "three.module.js")


def _firma() -> tuple:
    fs = sorted(glob.glob(os.path.join(WEB, "*.js")) + glob.glob(os.path.join(WEB, "estilos", "*.js")))
    return tuple((f, os.path.getmtime(f)) for f in fs)


def motor_js() -> str:
    """Runtime completo como un solo guion clásico (sin módulos, sin eval)."""
    return _motor(_firma())


@functools.lru_cache(maxsize=2)
def _motor(firma: tuple) -> str:
    base = [f for f, _ in firma if os.path.dirname(f) == WEB]
    est = [f for f, _ in firma if os.path.dirname(f) != WEB]
    orden = [f for f in base if os.path.basename(f) < "7"] + est + [f for f in base if os.path.basename(f) >= "7"]
    partes = []
    for f in orden:
        with open(f, encoding="utf-8") as fh:
            partes.append(_aligerar(fh.read()))
    return '(()=>{"use strict";\n' + "\n".join(partes) + "\n})();"


def _aligerar(s: str) -> str:
    """Quita los renglones que son solo comentario y la sangría (no toca cadenas ni plantillas de una línea)."""
    out, en_plantilla = [], False
    for ln in s.splitlines():
        t = ln if en_plantilla else ln.strip()
        if not en_plantilla and (not t or t.startswith("//")):
            continue
        out.append(t)
        if ln.count("`") % 2:
            en_plantilla = not en_plantilla
    return "\n".join(out)


@functools.lru_cache(maxsize=64)
def fuente_b64(nombre: str) -> str:
    with open(os.path.join(FUENTES, nombre + ".woff2"), "rb") as fh:
        return base64.b64encode(fh.read()).decode("ascii")


def todas_las_fuentes() -> list[str]:
    return sorted(os.path.splitext(f)[0] for f in os.listdir(FUENTES) if f.endswith(".woff2"))


@functools.lru_cache(maxsize=2)
def _fuentes_por_estilo(firma: tuple) -> dict:
    out = {}
    for m in re.finditer(r'\bid:\s*"([a-z0-9_]+)",\s*nombre:\s*"([^"]+)",\s*fuentes:\s*\[([^\]]*)\]', _motor(firma)):
        out[m.group(1)] = re.findall(r'"([^"]+)"', m.group(3))
    return out


def fuentes_de(estilos) -> list[str]:
    mapa = _fuentes_por_estilo(_firma())
    return sorted({f for e in estilos for f in mapa.get(e, [])})


def json_html(d) -> str:
    return (json.dumps(d, ensure_ascii=False, separators=(",", ":"))
            .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
            .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))


def codigo_js(pieza: dict) -> str:
    """Escenas con código propio (ya revisadas) como funciones que devuelven su objeto."""
    unicos, partes = {}, []
    for i, s in enumerate(pieza.get("escenas", [])):
        if s.get("codigo"):
            k = unicos.setdefault(s["codigo"], len(unicos))
            partes.append(f"{i}:F[{k}]")
    if not partes:
        return ""
    fs = ["()=>{" + re.sub(r"(?m)^\s*export\s+default\b", "return", c, count=1) + "\n}" for c in unicos]
    return "window.MOV_CODIGO=(()=>{const F=[" + ",".join(fs) + "];return{" + ",".join(partes) + "}})();"


def usa_three(pieza: dict) -> bool:
    return any(re.search(r"\bTHREE\b|renderer3d", s.get("codigo") or "") for s in pieza.get("escenas", []))


@functools.lru_cache(maxsize=1)
def three_js() -> str:
    """three.js (módulo) convertido en guion clásico `window.THREE`, para incrustarlo sin red ni módulos."""
    def ambito(f: str, de: str = "") -> str:
        """Un archivo como función con su propio ámbito que devuelve lo que exporta (los dos repiten nombres internos)."""
        with open(f, encoding="utf-8") as fh:
            t = fh.read()
        sale: dict[str, str] = {}

        def exporta(m):
            for par in m.group(1).split(","):
                a, _, b = par.strip().partition(" as ")
                if a and not m.group(2):          # lo que solo reexporta del núcleo ya viene en el núcleo
                    sale[(b or a).strip()] = a.strip()
            return ""
        entra = "".join("const {" + re.sub(r"\s+as\s+", ":", m.group(1)) + "}=" + de + ";" for m in re.finditer(r"""import\s*\{([^}]*)\}\s*from\s*['"][^'"]*['"]""", t)) if de else ""
        t = re.sub(r"""import\s*\{[^}]*\}\s*from\s*['"][^'"]*['"]\s*;?""", "", t)
        t = re.sub(r"""export\s*\{([^}]*)\}(\s*from\s*['"][^'"]*['"])?\s*;?""", exporta, t)
        t = re.sub(r"\bexport\s+(?=(?:class|function|const|let|var)\b)", "", t)
        return "(()=>{" + entra + t + "\nreturn{" + ",".join(f"{json.dumps(k)}:{v}" for k, v in sale.items()) + "}})()"
    nucleo = os.path.join(os.path.dirname(THREE), "three.core.js")      # desde r172 viene en dos archivos
    if os.path.isfile(nucleo):
        return "(()=>{const C=" + ambito(nucleo) + ";window.THREE={...C,..." + ambito(THREE, "C") + "};})();"
    return "window.THREE=" + ambito(THREE) + ";"


def sin_codigo(pieza: dict) -> dict:
    """La pieza que viaja como datos: sin el código (va aparte) para que no se duplique."""
    def limpia(s):
        s = {**s, "codigo": True} if s.get("codigo") else dict(s)
        if isinstance(s.get("voz"), dict):                # la ruta del WAV no viaja al navegador
            s["voz"] = {k: v for k, v in s["voz"].items() if k != "ruta"}
        return s
    return {**pieza, "escenas": [limpia(s) for s in pieza["escenas"]]}


CSS = """:root{color-scheme:light dark;--f:#f4f4f6;--t:#17171c;--b:#fff;--l:#0000001c;--a:#5b5bf6}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--f:#131318;--t:#ececf1;--b:#1f1f27;--l:#ffffff1f;--a:#8d8dff}}
:root[data-theme=dark]{--f:#131318;--t:#ececf1;--b:#1f1f27;--l:#ffffff1f;--a:#8d8dff}
*{box-sizing:border-box}html,body{margin:0;background:var(--f);color:var(--t);font:500 13px/1.3 "Segoe UI",system-ui,sans-serif}
#app{display:flex;flex-direction:column;align-items:center;gap:10px;padding:12px;max-width:100%}
.marco{position:relative;width:min(100%,calc(var(--alto,min(78vh,640px))*var(--asp,.5625)));border-radius:14px;overflow:hidden;background:#0c0c10;cursor:pointer;box-shadow:0 8px 30px #0003}
.marco canvas{display:block;width:100%;height:100%}
.oir{position:absolute;left:50%;bottom:14px;transform:translateX(-50%);border:0;border-radius:999px;padding:10px 18px;font:600 15px system-ui,sans-serif;background:#fff;color:#111;cursor:pointer;box-shadow:0 6px 24px rgba(0,0,0,.35)}
.aviso{position:absolute;inset:0;display:grid;place-items:center;text-align:center;padding:20px;color:#fff}.aviso.mal{color:#ffb4b4}
.barra{display:flex;align-items:center;gap:8px;width:min(100%,640px);background:var(--b);border:1px solid var(--l);border-radius:12px;padding:6px 8px}
button{display:grid;place-items:center;width:34px;height:34px;flex:none;border:0;border-radius:9px;background:transparent;color:inherit;cursor:pointer;transition:transform 140ms cubic-bezier(.23,1,.32,1),background-color 140ms}
button svg{width:20px;height:20px;fill:currentColor}button:active{transform:scale(.94)}
@media (hover:hover){button:hover{background:var(--l)}}
button:focus-visible,input:focus-visible{outline:2px solid var(--a);outline-offset:2px}
output{font-variant-numeric:tabular-nums;white-space:nowrap;opacity:.75;min-width:86px;text-align:right}
input[type=range]{appearance:none;-webkit-appearance:none;flex:1;min-width:60px;height:24px;margin:0;border:0;background:transparent;cursor:pointer;border-radius:8px}
input[type=range]::-webkit-slider-runnable-track{height:5px;border-radius:3px;background:linear-gradient(to right,var(--a) var(--k,0%),var(--l) var(--k,0%))}
input[type=range]::-webkit-slider-thumb{-webkit-appearance:none;width:15px;height:15px;margin-block-start:-5px;border-radius:50%;background:var(--a);border:2px solid var(--b)}
input[type=range]::-moz-range-track{height:5px;border-radius:3px;background:var(--l)}
input[type=range]::-moz-range-progress{height:5px;border-radius:3px;background:var(--a)}
input[type=range]::-moz-range-thumb{width:13px;height:13px;border-radius:50%;background:var(--a);border:2px solid var(--b)}
@media (max-width:360px){.barra{gap:4px;padding:4px 6px}.barra>*{flex-shrink:0}input[type=range]{min-width:36px;flex-shrink:1}}"""


def html_previa(pieza: dict | None) -> str:
    """Página única: sin red, sin eval, sin almacenamiento. Con `pieza=None` es la plantilla para MCP Apps."""
    fs = fuentes_de({s.get("estilo") for s in pieza["escenas"]}) if pieza else todas_las_fuentes()
    if pieza and any(s.get("elementos") or s.get("escenario") for s in pieza["escenas"]):
        fs = sorted(set(fs) | {"bricolage", "archivoblack", "outfit600", "londrina"})
    if pieza:
        fs = sorted(set(fs) | ({f for s in pieza["escenas"] if s.get("codigo") for f in (s.get("params") or {}).get("fuentes") or []} & set(todas_las_fuentes())))
    js = ["window.MOV_FUENTES={" + ",".join(f'"{f}":"{fuente_b64(f)}"' for f in fs) + "};"]
    datos = ""
    if pieza:
        if usa_three(pieza):
            js.append(three_js())
        js.append(codigo_js(pieza))
        datos = f'<script type="application/json" id="pieza">{json_html(sin_codigo(pieza))}</script>'
    js += [motor_js(), "window.MOV_INICIAR();"]
    cuerpo = "\n".join(j.replace("</script", "<\\/script").replace("<!--", "<\\!--") for j in js if j)
    return ('<!doctype html><html lang="es"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; script-src 'unsafe-inline'; "
            "style-src 'unsafe-inline'; img-src data:; connect-src 'none'; font-src 'none'; base-uri 'none'; "
            "form-action 'none'\">"
            f"<title>Vista previa</title><style>{CSS}</style></head><body><div id=\"app\"></div>{datos}"
            f"<script>{cuerpo}</script></body></html>")


def html_taller() -> str:
    """Página vacía con el runtime por archivos (servidor local): hoja de contacto y render."""
    return ('<!doctype html><html lang="es"><head><meta charset="utf-8"><title>movimiento</title></head><body>'
            '<script src="codigo.js"></script><script src="fuentes.js"></script><script src="motor.js"></script></body></html>')


def escribir_taller(carpeta: str, pieza: dict | None = None) -> None:
    """Deja en `carpeta` los archivos que sirve el servidor local."""
    fs = todas_las_fuentes()
    arch = {"motor.js": motor_js(),
            "fuentes.js": "window.MOV_FUENTES={" + ",".join(f'"{f}":"{fuente_b64(f)}"' for f in fs) + "};",
            "codigo.js": ((three_js() if usa_three(pieza) else "") + "\n" + codigo_js(pieza)) if pieza else ""}
    for n, s in arch.items():
        with open(os.path.join(carpeta, n), "w", encoding="utf-8") as fh:
            fh.write(s)
