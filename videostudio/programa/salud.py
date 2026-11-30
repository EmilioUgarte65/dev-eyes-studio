# -*- coding: utf-8 -*-
"""Salud de una captura: ¿la página cargó bien o está caída, con error, bloqueada o en blanco? Se decide SOLO con
señales reales (docs/programa.md §6.1):

- la respuesta HTTP (5xx; 404/410 solo si además la página se ve vacía o es una plantilla de error);
- que la página no haya abierto (`caida`: no resolvió, tardó demasiado, página de error del navegador);
- errores de JavaScript sin atrapar (`pageerror`) solo cuentan junto con una pantalla en blanco (muchas apps sanas
  tiran errores en consola);
- pantalla en blanco o de un solo color (`uniformidad` ≥ 0.995 de la captura);
- plantillas de error conocidas en el TÍTULO, o en el texto cuando la página casi no tiene texto (404, 500, «Page
  not found», «Application error», Cloudflare/«Just a moment…», «Verify you are human», GitHub Pages, Vercel…).

NUNCA por palabras sueltas del texto normal de la app («error», «cleared», «warning», «Browser storage can be
cleared unexpectedly»): esas no son plantillas y el texto de una app sana es largo.

    from videostudio.programa import salud as S
    S.evaluar({"http": 200, "titulo": "Excalidraw", "texto": "...", "largo": 900, "uniforme": 0.97})
    # -> {"estado": "ok", "motivos": [], "http": 200, "errores_js": 0, "uniforme": 0.97}
    S.salud_de_archivo(r"C:\\...\\programa\\recorridos\\recorrido_1.mp4")    # la salud que guardó la ficha (o None)

Estados: ok | vacia | error | bloqueo (reto anti-robots o sin permiso) | caida.
"""
from __future__ import annotations

import io
import json
import os
import re
from videostudio import legado as _legado

ESTADOS = ("ok", "vacia", "error", "bloqueo", "caida")
UMBRAL_UNIFORME = 0.995
LARGO_CORTO = 500                # con menos texto que esto, la página «es» lo que dice su texto
_PRIORIDAD = {"ok": 0, "vacia": 1, "error": 2, "bloqueo": 3, "caida": 4}

# (patrón, estado, motivo, dónde): dónde = "titulo" (solo el <title>), "cabeza" (título o h1), "corto" (título, h1
# o el texto si la página casi no tiene texto) o "cualquiera" (frases tan específicas que no salen en una app sana)
PLANTILLAS = [
    (r"application error: a client-side exception has occurred", "error", "la app tronó (Application error)",
     "cualquiera"),
    (r"^\s*application error\s*$", "error", "la app tronó (Application error)", "titulo"),
    (r"\b404: ?not_found\b|\bdeployment_not_found\b|\bno such app\b", "error", "el sitio no existe (404)",
     "cualquiera"),
    (r"there isn.t a github pages site here", "error", "el sitio no existe (GitHub Pages)", "cualquiera"),
    (r"^\s*(error\s*)?(404|410|500|502|503|504)\s*($|[-|:·–—]|\b(not|no|error|p[aá]gina|page|bad|service|internal|"
     r"server)\b)", "error", "página de error ({m})", "titulo"),
    (r"\b(404|410|500|502|503|504)\b.{0,30}\b(not found|no encontrad\w*|error|bad gateway|unavailable|"
     r"no disponible)\b", "error", "página de error ({m})", "corto"),
    (r"\b(page|página|pagina|site|sitio) (not found|no encontrad\w*|no existe|could not be found)\b", "error",
     "página no encontrada", "corto"),
    (r"^\s*not found\s*$", "error", "página no encontrada", "cabeza"),
    (r"\binternal server error\b|\bbad gateway\b|\bservice (temporarily )?unavailable\b|\bgateway time-?out\b|"
     r"\berror interno del servidor\b|\bservicio no disponible\b", "error", "error del servidor", "corto"),
    (r"\b(something went wrong|algo sali[oó] mal|an (unexpected )?error (has )?occurred|ocurri[oó] un error)\b",
     "error", "la app mostró un error", "corto"),
    (r"this (site|page) can.?t be reached|no se puede acceder a este sitio|\berr_[a-z_]{4,}\b", "caida",
     "el navegador no pudo abrirla", "corto"),
    (r"^\s*(just a moment|un momento|attention required|access denied|acceso denegado|checking your browser|"
     r"verificando( tu navegador)?)\s*(\.{0,3}|…)\s*($|[-|:·–—])", "bloqueo", "pide verificar que no eres robot",
     "titulo"),
    (r"verify you are human|verifica que eres (un )?humano|checking (if the site connection is secure|your browser)|"
     r"enable javascript and cookies to continue|ddos protection by|cf-browser-verification|"
     r"needs to review the security of your connection", "bloqueo", "pide verificar que no eres robot",
     "cualquiera"),
]
_PLANTILLAS = [(re.compile(p, re.I), e, m, d) for p, e, m, d in PLANTILLAS]

JS_SENALES = r"""
() => {
  const t = (s, n) => (s || '').replace(/\s+/g, ' ').trim().slice(0, n);
  const body = document.body ? (document.body.innerText || '') : '';
  const limpio = body.replace(/\s+/g, ' ').trim();
  return {titulo: t(document.title, 200), h1: t((document.querySelector('h1') || {}).innerText, 200),
          texto: limpio.slice(0, 700), largo: limpio.length, url: location.href,
          elementos: document.body ? document.body.getElementsByTagName('*').length : 0,
          reto: !!document.querySelector('#challenge-form, #cf-challenge-running, #challenge-running, #challenge-stage, '
            + '#cf-error-details, .cf-error-details, #cf-wrapper, script[src*="/cdn-cgi/challenge-platform/"], '
            + 'iframe[src*="challenges.cloudflare.com"], #px-captcha')};
}
"""


# ====================================================================== imagen
def uniformidad(fuente) -> float:
    """Fracción de la pantalla que es del color más común (±6 por canal): 1.0 = pantalla de un solo color.
    `fuente`: ruta, bytes (JPEG/PNG) o PIL.Image."""
    import numpy as np
    from PIL import Image
    if isinstance(fuente, (bytes, bytearray)):
        img = Image.open(io.BytesIO(fuente))
    elif isinstance(fuente, str):
        img = Image.open(fuente)
    else:
        img = fuente
    img = img.convert("RGB")
    if img.width > 480:
        img = img.resize((480, max(1, round(img.height * 480 / img.width))), Image.BILINEAR)
    a = np.asarray(img, dtype=np.int16).reshape(-1, 3)
    if not len(a):
        return 1.0
    q = (a // 8).astype(np.int32)
    claves = q[:, 0] * 1024 + q[:, 1] * 32 + q[:, 2]
    vals, cuentas = np.unique(claves, return_counts=True)
    moda = vals[int(np.argmax(cuentas))]
    centro = a[claves == moda].mean(axis=0)
    cerca = (np.abs(a - centro) <= 6).all(axis=1)
    return round(float(cerca.mean()), 4)


def cambio(a, b) -> float:
    """Fracción de pixeles que cambiaron (> 24 niveles) entre dos cuadros (bytes, ruta o PIL)."""
    import numpy as np
    from PIL import Image

    def gris(f):
        im = Image.open(io.BytesIO(f)) if isinstance(f, (bytes, bytearray)) else (Image.open(f) if isinstance(f, str) else f)
        im = im.convert("L")
        return im.resize((320, max(1, round(im.height * 320 / im.width))), Image.BILINEAR)
    ga, gb = gris(a), gris(b)
    if ga.size != gb.size:
        gb = gb.resize(ga.size)
    d = np.abs(np.asarray(ga, dtype=np.int16) - np.asarray(gb, dtype=np.int16))
    return round(float((d > 24).mean()), 4)


# ====================================================================== decisión
def _peor(a: str, b: str) -> str:
    return a if _PRIORIDAD.get(a, 0) >= _PRIORIDAD.get(b, 0) else b


def evaluar(s: dict) -> dict:
    """Señales → {estado, motivos, http, errores_js, uniforme}. Señales (todas opcionales): http, fallo (texto si
    no abrió), url, titulo, h1, texto, largo, reto, elementos, errores_js, uniforme."""
    from .seguridad import texto_seguro
    estado, motivos = "ok", []

    def marca(e, m):
        nonlocal estado
        estado = _peor(estado, e)
        m = texto_seguro(m, 100, comillas=False)
        if m not in motivos:
            motivos.append(m)
    http = s.get("http")
    errores = int(s.get("errores_js") or 0)
    uniforme = s.get("uniforme")
    if s.get("fallo"):
        marca("caida", f"no abrió: {s['fallo']}")
    if str(s.get("url") or "").startswith(("chrome-error:", "edge-error:")):
        marca("caida", "el navegador no pudo abrirla")
    titulo, h1, texto = s.get("titulo") or "", s.get("h1") or "", s.get("texto") or ""
    largo = int(s.get("largo") if s.get("largo") is not None else len(texto))
    corto = largo < LARGO_CORTO
    plantilla = False
    for rx, e, m, donde in _PLANTILLAS:
        lugares = {"titulo": [titulo], "cabeza": [titulo, h1], "corto": [titulo, h1] + ([texto] if corto else []),
                   "cualquiera": [titulo, h1, texto]}[donde]
        for lugar in lugares:
            hit = rx.search(lugar)
            if hit:
                marca(e, m.format(m=hit.group(0).strip()[:30]))
                plantilla = True
                break
    if s.get("reto"):
        marca("bloqueo", "pide verificar que no eres robot")
    if isinstance(http, int) and http:
        if http >= 500:
            marca("error", f"el servidor respondió {http}")
        elif http in (404, 410):
            if corto or plantilla:
                marca("error", f"respondió {http} (no encontrada)")
            else:
                motivos.append(f"respondió {http} pero la página se ve completa")
        elif http in (401, 403):
            if corto or plantilla or s.get("reto"):
                marca("bloqueo", f"respondió {http} (pide permiso)")
            else:
                motivos.append(f"respondió {http} pero la página se ve completa")
        elif http >= 400:
            if corto:
                marca("error", f"respondió {http}")
    vacia = (uniforme is not None and float(uniforme) >= UMBRAL_UNIFORME) or \
        (s.get("elementos") is not None and int(s.get("elementos") or 0) <= 2 and largo == 0)
    if vacia:
        if errores:
            marca("error", f"pantalla en blanco con {errores} error(es) de JavaScript")
        else:
            marca("vacia", "pantalla en blanco o de un solo color")
    out = {"estado": estado, "motivos": motivos[:4]}
    if isinstance(http, int) and http:
        out["http"] = http
    out["errores_js"] = errores
    if uniforme is not None:
        out["uniforme"] = round(float(uniforme), 4)
    return out


def escuchar(page) -> dict:
    """Cuenta los errores de JavaScript sin atrapar y los console.error de la página (dict que se va llenando)."""
    cuenta = {"js": 0, "consola": 0}

    def _js(_e):
        cuenta["js"] += 1

    def _consola(m):
        try:
            if m.type == "error":
                cuenta["consola"] += 1
        except Exception:  # noqa: BLE001
            pass
    try:
        page.on("pageerror", _js)
        page.on("console", _consola)
    except Exception:  # noqa: BLE001  (página de prueba sin eventos)
        pass
    return cuenta


def senales(page) -> dict:
    try:
        return page.evaluate(JS_SENALES) or {}
    except Exception:  # noqa: BLE001  (página cerrada a media lectura)
        return {}


def de_pagina(page, *, http=None, fallo=None, errores: dict | None = None, captura=None) -> dict:
    """Salud de una página abierta: señales del DOM + respuesta + errores + uniformidad de la captura."""
    s = senales(page) if page is not None and not fallo else {}
    s["http"] = http
    s["fallo"] = fallo
    s["errores_js"] = (errores or {}).get("js", 0)
    if captura is not None:
        try:
            s["uniforme"] = uniformidad(captura)
        except (OSError, ValueError):
            pass
    return evaluar(s)


def de_recorrido(pagina: dict | None, primero, ultimo, errores_js: int = 0) -> dict:
    """Salud de un recorrido: la de su página, más pantallas en blanco al empezar y al terminar."""
    u = []
    for c in (primero, ultimo):
        if c is not None:
            try:
                u.append(uniformidad(c))
            except (OSError, ValueError):
                pass
    s = {"uniforme": min(u) if u else None, "errores_js": errores_js}
    r = evaluar(s)
    if pagina and pagina.get("estado") not in (None, "ok"):
        r["estado"] = _peor(r["estado"], pagina["estado"])
        r["motivos"] = list(dict.fromkeys((pagina.get("motivos") or []) + r["motivos"]))[:4]
    if pagina and pagina.get("http"):
        r["http"] = pagina["http"]
    return r


def resumen(salud: dict | None) -> str:
    """«ok» o «error: el servidor respondió 502; …» (para la ficha y el texto para la IA)."""
    if not salud:
        return ""
    if salud.get("estado") == "ok":
        return "ok"
    return f"{salud.get('estado')}: " + "; ".join(salud.get("motivos") or [])


# ====================================================================== para el análisis
def salud_de_archivo(ruta: str) -> dict | None:
    """La salud que la ficha guardó para ese recorrido o captura (busca `ficha.json` en las carpetas de arriba).
    None si el archivo no salió de una captura de programa."""
    try:
        ruta = os.path.normcase(os.path.abspath(ruta))
    except (TypeError, ValueError):
        return None
    d = os.path.dirname(ruta)
    for _ in range(3):
        f = os.path.join(d, "ficha.json")
        if os.path.isfile(f):
            try:
                with open(f, encoding="utf-8-sig") as fh:
                    ficha = json.load(fh)
            except (OSError, ValueError):
                return None
            if not isinstance(ficha, dict) or not str(_legado.formato(ficha.get("v", ""))).startswith("de-programa/"):
                return None
            proyecto = os.path.dirname(d)
            for x in (ficha.get("recorridos") or []) + (ficha.get("capturas") or []):
                r = x.get("ruta") or ""
                r = r if os.path.isabs(r) else os.path.join(proyecto, r)
                if os.path.normcase(os.path.abspath(r)) == ruta:
                    s = x.get("salud")
                    return s if isinstance(s, dict) and s.get("estado") in ESTADOS else None
            return None
        nueva = os.path.dirname(d)
        if nueva == d:
            break
        d = nueva
    return None
