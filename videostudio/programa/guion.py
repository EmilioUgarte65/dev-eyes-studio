# -*- coding: utf-8 -*-
"""Guion de recorrido: la lista de ACCIONES que el recorrido hace en el programa mientras se graba (dibujar, escribir,
dar clic, bajar, navegar). Lo da el usuario o la IA (JSON validado aquí) o lo arman las heurísticas
(`heuristicas.automatico`). Formato (docs/programa.md §5.2):

    {"v": "de-guion/1", "pasos": [                         # o directamente la lista de pasos
      {"accion": "esperar", "seg": 0.6, "nota": "inicio"},
      {"accion": "click", "objetivo": {"etiqueta": "Rectangle"}},
      {"accion": "trazo", "forma": "rect", "caja": [0.30, 0.35, 0.18, 0.20], "modo": "arrastre"},
      {"accion": "escribir", "objetivo": "#buscar", "texto": "demo", "cps": 11},
      {"accion": "scroll", "pantallas": 0.8},
      {"accion": "navegar", "url": "/precios"},
      {"accion": "hover", "objetivo": {"texto": "Empieza gratis"}},
      {"accion": "tecla", "tecla": "Escape"}]}

Objetivo: un texto (se busca como etiqueta o texto visible) o {"selector"|"texto"|"etiqueta"|"punto": [fx, fy]}
(se pueden juntar: el primero que aparezca gana; "punto" es el respaldo). Coordenadas SIEMPRE en fracciones de la
pantalla (0-1): sirven igual en celular y escritorio.

Seguridad (se revisa al validar Y otra vez al ejecutar, porque la página es ajena):
- topes: 40 pasos, 30 s en total, 8 s por paso, textos de 80 letras, 200 puntos;
- solo textos de DEMOSTRACIÓN (`texto_demo`: nada de correos reales, teléfonos, tarjetas ni ligas);
- nunca pagar, comprar, registrarse, borrar, enviar/mandar mensajes, publicar, compartir, salir, descargar
  (`riesgo_clic`), nunca un botón que envía un formulario, nunca ligas a otro sitio, nunca campos de contraseña o
  tarjeta; «Enter» solo dentro de un área de texto (en un campo normal enviaría el formulario);
- todo selector o texto de la página es dato no confiable: se usa solo para buscar y se limpia con `texto_seguro`.
"""
from __future__ import annotations

import re
import urllib.parse

from .seguridad import mismo_origen, texto_seguro
from videostudio import legado as _legado

VERSION = "de-guion/1"
MAX_PASOS = 40
DUR_MAX = 30.0                 # tope de un recorrido con acciones (segundos de video)
DUR_PASO_MAX = 8.0
MAX_TEXTO = 80
MAX_PUNTOS = 200
MAX_SELECTOR = 200
ACCIONES = ("click", "escribir", "trazo", "arrastrar", "scroll", "navegar", "esperar", "hover", "tecla")
FORMAS = ("rect", "elipse", "flecha", "linea", "palabra", "libre")
MODOS = ("contorno", "arrastre")
TECLAS = ("Escape", "Tab", "Enter", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "PageUp", "PageDown",
          "Home", "End")
DUR_DEFECTO = {"click": 0.8, "hover": 0.9, "trazo": 1.2, "arrastrar": 1.0, "scroll": 1.2, "navegar": 1.6,
               "esperar": 0.6, "tecla": 0.3}
CPS_DEFECTO = 11.0
DOMINIOS_DEMO = ("ejemplo.com", "ejemplo.mx", "example.com", "example.org", "example.net", "demo.com", "test.com")

# lo que NUNCA se toca con un clic (texto, etiqueta, id, clase, liga del elemento)
RIESGO = re.compile(
    r"\b(pay\w*|pag(o|os|ar|a)\b|checkout|compr(a|ar|as)\b|buy\w*|purchase\w*|order now|ordenar|pedido\w*|carrito|"
    r"cart\b|basket|suscrib\w*|subscri\w*|sign[ -]?up|register\w*|registr\w*|crea(r)? (una |tu )?cuenta|"
    r"create (an |your )?account|join now|[uú]nete|delete\w*|borra\w*|elimina\w*|remove\w*|quita(r)?\b|destroy\w*|"
    r"trash|papelera|discard\w*|descarta\w*|send\w*|envia\w*|envía\w*|mand(ar|a)\b|submit\w*|messag\w*|mensaj\w*|"
    r"publica\w*|publish\w*|post\b|tweet\w*|share\w*|compart\w*|invit\w*|log ?out|sign ?out|cerrar sesi\w*|"
    r"salir|donat\w*|dona(r)?\b|upgrade\w*|premium|trial|prueba gratis|install\w*|instala\w*|download\w*|"
    r"descarga\w*|export\w*|exporta\w*|print\w*|imprim\w*|confirm\w*|accept\w*|acept\w*|agree\w*|"
    r"report (abuse|spam|this)|denuncia\w*|block\w*|bloquea\w*|unfollow|follow\b|seguir\b|like\b|me gusta|"
    r"call\b|llamar\b|whatsapp|mailto|start (a )?session|reset\w*|restablec\w*|pay ?pal|stripe)", re.I)
_CAMPO_PROHIBIDO = re.compile(r"(card|tarjeta|cvv|cvc|iban|clabe|swift|cuenta bancaria|account number|routing|"
                              r"passw|contrase|\bpin\b|\bnip\b|ssn|curp|rfc|social security)", re.I)
_EMAIL = re.compile(r"[\w.+-]+@((?:[\w-]+\.)+[\w-]+)")
_URL = re.compile(r"(https?://|www\.|\b[\w-]+\.(com|net|org|mx|io|app|dev)/)", re.I)
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


class GuionError(ValueError):
    """El guion no es válido (mensaje en español sencillo, la API lo devuelve como 400)."""


# ====================================================================== textos de demostración
def texto_demo(s, maximo: int = MAX_TEXTO) -> str:
    """El texto a escribir, revisado: una línea, ≤ 80 letras y nada que parezca dato real (correo que no sea de
    ejemplo.com, teléfono o tarjeta de 7+ cifras, ligas). Lanza GuionError si no sirve."""
    if not isinstance(s, str):
        raise GuionError("El texto a escribir debe ser texto.")
    t = re.sub(r"\s+", " ", _CONTROL.sub(" ", s)).strip()
    if not t:
        raise GuionError("El texto a escribir está vacío.")
    if len(t) > maximo:
        raise GuionError(f"El texto a escribir es muy largo (máx. {maximo} letras).")
    for m in _EMAIL.finditer(t):
        if not m.group(1).lower().endswith(DOMINIOS_DEMO):
            raise GuionError("Solo escribo correos de demostración (…@ejemplo.com), nunca uno real.")
    if sum(c.isdigit() for c in max(re.findall(r"[\d][\d \-().]*", t) or [""], key=lambda x: sum(c.isdigit() for c in x))) >= 7:
        raise GuionError("No escribo teléfonos, tarjetas ni números largos: usa datos de demostración.")
    if _URL.search(t):
        raise GuionError("No escribo ligas en el recorrido.")
    return t


# ====================================================================== seguridad al ejecutar
def riesgo_clic(info: dict | None, url_pagina: str) -> str | None:
    """¿Se puede dar clic donde apunta `info` (lo que devuelve recorrido.JS_INSPECCIONAR)? None = sí; si no, el
    motivo en palabras sencillas."""
    if not info:
        return None
    if info.get("descarga"):
        return "es una descarga"
    href = (info.get("href") or "").strip()
    if href:
        esquema = urllib.parse.urlsplit(href).scheme.lower()
        if esquema not in ("http", "https"):
            return f"es una liga «{esquema or '?'}:»"
        if url_pagina and not mismo_origen(href, url_pagina):
            return "va a otro sitio"
        ruta = urllib.parse.urlsplit(href)
        m = RIESGO.search((ruta.path or "").replace("-", " ").replace("_", " ") + " " + (ruta.query or ""))
        if m:
            return f"la liga parece «{texto_seguro(m.group(0), 30)}»"
    tipo = (info.get("tipo") or "").lower()
    if tipo in ("submit", "image") and info.get("en_form"):
        return "enviaría un formulario"
    if tipo == "file":
        return "abriría un archivo"
    if tipo == "password":
        return "es un campo de contraseña"
    textos = " ".join(str(x) for x in (info.get("textos") or []) if x)
    m = RIESGO.search(textos.replace("_", " ").replace("-", " "))
    if m:
        return f"parece «{texto_seguro(m.group(0), 30)}» (pagar, borrar, enviar, registrarse…)"
    return None


def riesgo_campo(info: dict | None, tecla: str | None = None) -> str | None:
    """¿Se puede escribir (o dar `tecla`) en el campo que tiene el foco? None = sí."""
    if not info:
        return "no hay ningún campo de texto activo"
    if not info.get("editable"):
        return "lo que tiene el foco no es un campo de texto"
    if (info.get("tipo") or "").lower() == "password" or (info.get("autocomplete") or "").lower().startswith(
            ("cc-", "current-password", "new-password", "one-time-code")):
        return "es un campo de contraseña o tarjeta"
    if _CAMPO_PROHIBIDO.search(info.get("nombre") or ""):
        return "parece un campo de pago o de datos privados"
    if tecla == "Enter" and not info.get("multilinea"):
        return "Enter en un campo de una línea enviaría el formulario"
    return None


# ====================================================================== validación
def _num(v, nombre: str, i: int, lo: float, hi: float) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise GuionError(f"Paso {i}: «{nombre}» debe ser un número.")
    if v != v:      # NaN
        raise GuionError(f"Paso {i}: «{nombre}» no es un número.")
    return max(lo, min(hi, float(v)))


def _cadena(v, nombre: str, i: int, maximo: int = MAX_SELECTOR) -> str:
    if not isinstance(v, str) or not v.strip():
        raise GuionError(f"Paso {i}: «{nombre}» debe ser un texto.")
    s = v.strip()
    if len(s) > maximo or _CONTROL.search(s) or "\n" in s:
        raise GuionError(f"Paso {i}: «{nombre}» es muy largo o trae caracteres raros.")
    return s


def _fraccion(v, nombre: str, i: int, n: int) -> list[float]:
    if not isinstance(v, (list, tuple)) or len(v) != n:
        raise GuionError(f"Paso {i}: «{nombre}» debe ser una lista de {n} números (fracciones de la pantalla, 0-1).")
    out = []
    for x in v:
        if isinstance(x, bool) or not isinstance(x, (int, float)) or not (-0.001 <= x <= 1.001):
            raise GuionError(f"Paso {i}: «{nombre}» usa fracciones de la pantalla (0 a 1).")
        out.append(round(max(0.0, min(1.0, float(x))), 4))
    return out


def objetivo(v, i: int, nombre: str = "objetivo") -> dict:
    """«Rectangle» o {"selector"|"texto"|"etiqueta"|"punto"} → dict normalizado."""
    if isinstance(v, str):
        return {"texto": _cadena(v, nombre, i, 120)}
    if not isinstance(v, dict):
        raise GuionError(f"Paso {i}: «{nombre}» debe ser un texto o un objeto con selector, texto, etiqueta o punto.")
    out = {}
    for k in ("selector", "texto", "etiqueta"):
        if k in v and v[k] is not None:
            out[k] = _cadena(v[k], f"{nombre}.{k}", i, MAX_SELECTOR if k == "selector" else 120)
    if v.get("punto") is not None:
        out["punto"] = _fraccion(v["punto"], f"{nombre}.punto", i, 2)
    if not out:
        raise GuionError(f"Paso {i}: «{nombre}» necesita selector, texto, etiqueta o punto.")
    return out


def _caja(v, i: int) -> list[float]:
    c = _fraccion(v, "caja", i, 4)
    if c[2] < 0.01 or c[3] < 0.01:
        raise GuionError(f"Paso {i}: la «caja» es demasiado chica.")
    if c[0] + c[2] > 1.001 or c[1] + c[3] > 1.001:
        raise GuionError(f"Paso {i}: la «caja» se sale de la pantalla.")
    return c


def normalizar_paso(p, i: int) -> dict:
    if not isinstance(p, dict):
        raise GuionError(f"El paso {i} debe ser un objeto con «accion».")
    acc = p.get("accion")
    if acc not in ACCIONES:
        raise GuionError(f"Paso {i}: no conozco la acción «{texto_seguro(acc, 20)}» "
                         f"(usa {', '.join(ACCIONES)}).")
    out: dict = {"accion": acc}
    if p.get("dur") is not None:
        out["dur"] = round(_num(p["dur"], "dur", i, 0.1, DUR_PASO_MAX), 3)
    if p.get("nota") is not None:
        out["nota"] = texto_seguro(_cadena(p["nota"], "nota", i, 200), MAX_TEXTO)
    if acc in ("click", "hover"):
        out["objetivo"] = objetivo(p.get("objetivo"), i)
    elif acc == "escribir":
        out["texto"] = texto_demo(p.get("texto"))
        if p.get("objetivo") is not None:
            out["objetivo"] = objetivo(p["objetivo"], i)
        out["cps"] = round(_num(p.get("cps", CPS_DEFECTO), "cps", i, 4.0, 25.0), 2)
    elif acc == "trazo":
        forma = p.get("forma")
        if forma not in FORMAS:
            raise GuionError(f"Paso {i}: «forma» debe ser una de {', '.join(FORMAS)}.")
        out["forma"] = forma
        if forma == "libre":
            pts = p.get("puntos")
            if not isinstance(pts, list) or not 2 <= len(pts) <= MAX_PUNTOS:
                raise GuionError(f"Paso {i}: un trazo libre necesita de 2 a {MAX_PUNTOS} «puntos».")
            out["puntos"] = [_fraccion(x, "puntos", i, 2) for x in pts]
        else:
            out["caja"] = _caja(p.get("caja"), i)
        if forma == "palabra":
            from .trazos import letras_validas
            t = p.get("texto")
            if not isinstance(t, str) or not t.strip() or len(t.strip()) > 14:
                raise GuionError(f"Paso {i}: una «palabra» necesita un «texto» corto (máx. 14 letras).")
            if not letras_validas(t):
                from .trazos import LETRAS
                raise GuionError(f"Paso {i}: la palabra a mano solo puede usar estas letras: {LETRAS}.")
            out["texto"] = t.strip()
        modo = p.get("modo", "contorno")
        if modo not in MODOS:
            raise GuionError(f"Paso {i}: «modo» debe ser contorno o arrastre.")
        out["modo"] = "contorno" if forma in ("palabra", "libre") else modo
    elif acc == "arrastrar":
        out["desde"] = objetivo(p.get("desde"), i, "desde")
        out["hasta"] = objetivo(p.get("hasta"), i, "hasta")
    elif acc == "scroll":
        n = sum(1 for k in ("dy", "pantallas", "hasta") if p.get(k) is not None)
        if n != 1:
            raise GuionError(f"Paso {i}: «scroll» lleva uno de dy (px), pantallas o hasta (objetivo).")
        if p.get("dy") is not None:
            out["dy"] = round(_num(p["dy"], "dy", i, -20000, 20000))
        elif p.get("pantallas") is not None:
            out["pantallas"] = round(_num(p["pantallas"], "pantallas", i, -5, 5), 3)
        else:
            out["hasta"] = objetivo(p["hasta"], i, "hasta")
        if p.get("en") is not None:
            out["en"] = _cadena(p["en"], "en", i)
    elif acc == "navegar":
        if (p.get("url") is None) == (p.get("objetivo") is None):
            raise GuionError(f"Paso {i}: «navegar» lleva «url» (del mismo sitio) u «objetivo» (la liga).")
        if p.get("url") is not None:
            u = _cadena(p["url"], "url", i, 2048)
            esquema = urllib.parse.urlsplit(u).scheme.lower()
            if esquema not in ("", "http", "https"):
                raise GuionError(f"Paso {i}: solo navego a ligas web del mismo sitio.")
            out["url"] = u
        else:
            out["objetivo"] = objetivo(p["objetivo"], i)
    elif acc == "esperar":
        if p.get("selector") is not None:
            out["selector"] = _cadena(p["selector"], "selector", i)
            out["max"] = round(_num(p.get("max", 3.0), "max", i, 0.2, 6.0), 2)
        else:
            out["seg"] = round(_num(p.get("seg", p.get("dur", DUR_DEFECTO["esperar"])), "seg", i, 0.0, 6.0), 3)
            out.pop("dur", None)
    elif acc == "tecla":
        if p.get("tecla") not in TECLAS:
            raise GuionError(f"Paso {i}: «tecla» debe ser una de {', '.join(TECLAS)} (sin atajos de letras: en "
                             "algunas apps borran o envían).")
        out["tecla"] = p["tecla"]
    return out


def duracion_paso(p: dict) -> float:
    """Segundos de video que ocupa el paso (estimado: navegar o esperar un selector pueden durar menos)."""
    acc = p["accion"]
    if acc == "esperar":
        return float(p.get("seg") if "seg" in p else p.get("max", 3.0))
    if acc == "escribir":
        base = (0.8 if p.get("objetivo") else 0.2) + len(p["texto"]) / float(p.get("cps") or CPS_DEFECTO) + 0.3
        return float(p.get("dur") or base)
    return float(p.get("dur") or DUR_DEFECTO.get(acc, 1.0))


def duracion(pasos: list[dict]) -> float:
    return round(sum(duracion_paso(p) for p in pasos or []), 3)


def normalizar(guion) -> list[dict]:
    """Valida un guion (lista de pasos o {"v", "pasos"}) y lo devuelve normalizado. Lanza GuionError."""
    if guion is None:
        return []
    if isinstance(guion, dict):
        if _legado.formato(guion.get("v")) not in (None, VERSION):
            raise GuionError(f"Formato de guion desconocido (uso «{VERSION}»).")
        guion = guion.get("pasos")
    if not isinstance(guion, list):
        raise GuionError("El guion debe ser una lista de pasos (o {\"pasos\": [...]}).")
    if len(guion) > MAX_PASOS:
        raise GuionError(f"El guion tiene {len(guion)} pasos; el máximo es {MAX_PASOS}.")
    pasos = [normalizar_paso(p, i) for i, p in enumerate(guion, 1)]
    d = duracion(pasos)
    if d > DUR_MAX:
        raise GuionError(f"El guion dura unos {d:.0f} s; el máximo es {DUR_MAX:.0f} s.")
    return pasos


def normalizar_por_vista(guion) -> dict:
    """La opción «guion» de la captura: una lista (para todas las vistas) o {"movil": [...], "escritorio": [...]}.
    Devuelve {"movil": pasos|None, "escritorio": pasos|None} (None = que lo arme la heurística)."""
    if guion is None or guion == [] or guion == {}:
        return {"movil": None, "escritorio": None}
    if isinstance(guion, dict) and ("movil" in guion or "escritorio" in guion) and "pasos" not in guion:
        extra = set(guion) - {"movil", "escritorio"}
        if extra:
            raise GuionError("El guion por vista solo lleva «movil» y «escritorio».")
        return {v: (normalizar(guion[v]) or None) if guion.get(v) is not None else None
                for v in ("movil", "escritorio")}
    pasos = normalizar(guion) or None
    return {"movil": pasos, "escritorio": pasos}


def describir(p: dict) -> str:
    """Frase corta de lo que hace el paso (para los tramos de la ficha y la nota del medio)."""
    if p.get("nota"):
        return p["nota"]
    acc = p["accion"]
    ob = p.get("objetivo") or {}
    nombre = texto_seguro(ob.get("etiqueta") or ob.get("texto") or "", 40)
    if acc == "click":
        return f"clic en «{nombre}»" if nombre else "clic"
    if acc == "hover":
        return f"el cursor pasa por «{nombre}»" if nombre else "el cursor se mueve"
    if acc == "escribir":
        return f"escribe «{texto_seguro(p['texto'], 40)}»"
    if acc == "trazo":
        if p["forma"] == "palabra":
            return f"escribe a mano «{texto_seguro(p.get('texto'), 20)}»"
        return {"rect": "dibuja un rectángulo", "elipse": "dibuja un círculo", "flecha": "dibuja una flecha",
                "linea": "dibuja una línea", "libre": "dibuja a mano"}[p["forma"]]
    if acc == "arrastrar":
        return "arrastra un elemento"
    if acc == "scroll":
        return "baja" if (p.get("dy") or p.get("pantallas") or 1) > 0 else "sube"
    if acc == "navegar":
        return f"abre «{nombre or texto_seguro(p.get('url'), 40)}»"
    if acc == "tecla":
        return f"tecla {p['tecla']}"
    return "espera"
