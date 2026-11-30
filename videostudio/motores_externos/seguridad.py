# -*- coding: utf-8 -*-
"""Revisión del código que escribe la IA para HyperFrames (HTML/CSS/JS) y Remotion (TSX) antes de renderizarlo.

Reusa las reglas de `escenas/seguridad.py` (sin red, sin código dinámico, sin almacenamiento, sin URLs absolutas). Un TSX
solo puede importar `react` y `remotion`: así no entra `fs`, `child_process` ni un cargador de webpack («raw-loader!…»).

    problemas = revisar_tsx(codigo)      # [] = se puede renderizar
"""
from __future__ import annotations

import re

from videostudio.escenas import seguridad as _s

IMPORTES_TSX = ("react", "remotion")
MAX_CODIGO = 200 * 1024
_RE_IMPORT = re.compile(r"""\b(?:import|export)\b[^'"`;]*?\bfrom\s*(['"])(.*?)\1|\bimport\s*(['"])(.*?)\3""", re.S)
_EXTRA = [(re.compile(rx), m) for rx, m in (
    (r"\brequire\b", "'require' no está permitido"),
    (r"\bprocess\s*(?:\.|\[)", "'process' no está permitido"),
    (r"\bglobalThis\b", "'globalThis' no está permitido"),
    (r"\bimport\s*\.\s*meta\b", "'import.meta' no está permitido"),
    (r"\bmodule\s*\.\s*(?:exports|hot)\b|__webpack|__non_webpack", "acceso al empaquetador no está permitido"),
    (r"\bdangerouslySetInnerHTML\b", "'dangerouslySetInnerHTML' no está permitido"),
    (r"<\s*(?:iframe|object|embed|script)\b", "<iframe>, <object>, <embed> y <script> no están permitidos"),
    (r"\bstaticFile\b", "'staticFile' no está permitido aquí"),
)]


def _comunes(nombre: str, src: str) -> list[str]:
    errs = [msg for rx, msg in list(_s._PROHIBIDOS_JS) + _EXTRA if rx.search(src)]
    return errs + _s._urls_absolutas(nombre, src)


def revisar_tsx(codigo: str) -> list[str]:
    """Problemas de un componente de Remotion escrito por la IA ([] = limpio)."""
    src = codigo or ""
    if len(src.encode("utf-8")) > MAX_CODIGO:
        return ["el código pasa de 200 KB"]
    sin = _s._sin_comentarios_js(src)
    errs = [f"import de '{mod}' no está permitido (solo {', '.join(IMPORTES_TSX)})"
            for mod in ((m.group(2) or m.group(4) or "") for m in _RE_IMPORT.finditer(sin)) if mod not in IMPORTES_TSX]
    errs += _comunes("escena.tsx", _RE_IMPORT.sub(" ", sin))
    return list(dict.fromkeys(errs))[:12]


def revisar_html(html: str = "", css: str = "", js: str = "") -> list[str]:
    """Problemas de una pieza de HyperFrames. El JS va en `js`, no en <script> dentro del HTML."""
    if len(((html or "") + (css or "") + (js or "")).encode("utf-8")) > MAX_CODIGO:
        return ["el código pasa de 200 KB"]
    errs = list(_s.revisar_html("escena.html", html or ""))
    sin = _s._sin_comentarios_js(js or "")
    if _RE_IMPORT.search(sin):
        errs.append("el JS de la pieza no puede importar módulos")
    errs += _comunes("escena.js", sin) + _s._urls_absolutas("escena.css", css or "")
    if re.search(r"<\s*/\s*(?:script|style)", (css or "") + (js or ""), re.I):
        errs.append("no cierres <script> ni <style> dentro de css o js")
    return list(dict.fromkeys(errs))[:12]
