# -*- coding: utf-8 -*-
"""Formato `deveyes-movimiento/1`: validación con mensajes claros, valores por defecto y sugerencias sin IA."""
from __future__ import annotations

import base64
import difflib
import functools
import io
import os
import re

from .catalogo import CATALOGO, TRANSICIONES

FORMATO = "deveyes-movimiento/1"
ASPECTOS = {"9:16": (1080, 1920), "1:1": (1080, 1080), "16:9": (1920, 1080), "4:5": (1080, 1350)}
FPS = (24, 25, 30, 50, 60)
TIPOS = ("titulo", "lista", "numero", "grafica", "imagen", "cita", "cierre")
CLAVES_PIEZA = {"formato", "aspecto", "fps", "marca", "estilo", "escenas", "musica", "sfx", "bpm", "titulo", "energia",
                "dur"}
CLAVES_MARCA = {"nombre", "color", "color2", "logo"}
TEXTOS = {"titulo": 160, "sub": 160, "antetitulo": 60, "etiqueta": 120, "cta": 48, "prefijo": 8, "sufijo": 12,
          "cita": 220, "autor": 60}
CLAVES_ESCENA = set(TEXTOS) | {"estilo", "tipo", "dur", "transicion", "items", "valor", "datos", "grafica", "imagen",
                               "codigo", "params", "recursos", "fondo", "post", "acento", "energia"}
MAX_ESCENAS, MAX_DUR, MIN_DUR = 30, 120.0, 0.8
MAX_IMG_LADO, MAX_IMG_KB = 1400, 320
_HEX = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
_DATA = re.compile(r"^data:image/(png|jpeg|jpg|webp|svg\+xml);base64,[A-Za-z0-9+/=\s]+$")


class PiezaError(ValueError):
    """La pieza no se puede usar; `errores` trae la lista en español."""

    def __init__(self, errores: list[str]):
        self.errores = list(errores)
        super().__init__("La pieza tiene detalles por corregir:\n- " + "\n- ".join(self.errores))


def _parecido(v, opciones) -> str:
    m = difflib.get_close_matches(str(v), list(opciones), 1, 0.5)
    return f" ¿Quisiste decir «{m[0]}»?" if m else ""


def _lista(op) -> str:
    return ", ".join(op)


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) < 1e15


def _imagen_error(v, base_dir) -> str | None:
    if not isinstance(v, str) or not v.strip():
        return "la imagen debe ser una ruta o un texto data:image/…"
    if v.startswith("data:"):
        if len(v) > 12_000_000:
            return "la imagen pesa demasiado (máximo 9 MB)"
        return None if _DATA.match(v) else "la imagen data: debe ser PNG, JPG, WEBP o SVG en base64"
    if re.match(r"^[a-z]+://", v, re.I):
        return "no se aceptan imágenes de internet: usa un archivo de tu computadora"
    p = v if os.path.isabs(v) else os.path.join(base_dir or os.getcwd(), v)
    if not os.path.isfile(p):
        return f"no encontré la imagen «{os.path.basename(v)}»"
    if os.path.splitext(p)[1].lower() not in (".png", ".jpg", ".jpeg", ".webp", ".svg"):
        return "la imagen debe ser PNG, JPG, WEBP o SVG"
    return None


def tipo_de(s: dict, ultima: bool = False) -> str:
    if s.get("tipo"):
        return s["tipo"]
    if s.get("datos"):
        return "grafica"
    if s.get("items"):
        return "lista"
    if s.get("valor") is not None:
        return "numero"
    if s.get("imagen"):
        return "imagen"
    if s.get("cita"):
        return "cita"
    if s.get("cta") or (ultima and not s.get("sub") and s.get("titulo") is None):
        return "cierre"
    return "titulo"


def validar(pieza, base_dir: str | None = None) -> list[str]:
    """Errores en español, listos para mostrar. Lista vacía = la pieza está bien."""
    e: list[str] = []
    if not isinstance(pieza, dict):
        return ["La pieza debe ser un objeto JSON con «escenas»."]
    f = pieza.get("formato", FORMATO)
    if f != FORMATO:
        e.append(f"«formato» debe ser «{FORMATO}» (llegó «{f}»).")
    for k in pieza:
        if k not in CLAVES_PIEZA and not str(k).startswith("_"):
            e.append(f"No conozco el campo «{k}».{_parecido(k, CLAVES_PIEZA)}")
    if pieza.get("aspecto", "9:16") not in ASPECTOS:
        e.append(f"«aspecto» debe ser uno de: {_lista(ASPECTOS)}.")
    if pieza.get("fps", 30) not in FPS:
        e.append(f"«fps» debe ser uno de: {_lista(map(str, FPS))}.")
    if pieza.get("bpm") is not None and not (_num(pieza["bpm"]) and 60 <= pieza["bpm"] <= 180):
        e.append("«bpm» debe ser un número entre 60 y 180.")
    if pieza.get("energia") is not None and not (_num(pieza["energia"]) and 0 <= pieza["energia"] <= 1.5):
        e.append("«energia» va de 0 (calmado) a 1.5 (al máximo).")
    m = pieza.get("marca", {})
    if not isinstance(m, dict):
        e.append("«marca» debe ser un objeto con nombre, color, color2 y logo.")
        m = {}
    for k in m:
        if k not in CLAVES_MARCA:
            e.append(f"«marca» no tiene el campo «{k}».{_parecido(k, CLAVES_MARCA)}")
    for k in ("color", "color2"):
        if m.get(k) and not (isinstance(m[k], str) and _HEX.match(m[k])):
            e.append(f"marca.{k} debe ser un color como «#5B5BF6».")
    if m.get("logo"):
        er = _imagen_error(m["logo"], base_dir)
        if er:
            e.append("marca.logo: " + er + ".")
    if pieza.get("estilo") and pieza["estilo"] not in CATALOGO:
        e.append(f"No existe el estilo «{pieza['estilo']}».{_parecido(pieza['estilo'], CATALOGO)} Hay: {_lista(CATALOGO)}.")
    for k in ("musica", "sfx"):
        v = pieza.get(k, True)
        if not isinstance(v, bool) and not (k == "musica" and isinstance(v, str)):
            e.append(f"«{k}» debe ser true o false.")
    esc = pieza.get("escenas")
    if not isinstance(esc, list) or not esc:
        return e + ["Falta «escenas»: una lista con al menos una escena."]
    if len(esc) > MAX_ESCENAS:
        e.append(f"Son demasiadas escenas ({len(esc)}); el máximo es {MAX_ESCENAS}.")
    total = 0.0
    for i, s in enumerate(esc[:MAX_ESCENAS]):
        e += _validar_escena(i, s, pieza, base_dir, i == len(esc) - 1)
        if isinstance(s, dict):
            total += float(s["dur"]) if _num(s.get("dur")) else dur_defecto(s)
    if total > MAX_DUR:
        e.append(f"El video dura {total:.0f} s; el máximo es {MAX_DUR:.0f} s.")
    return e


def _validar_escena(i, s, pieza, base_dir, ultima) -> list[str]:
    q = f"Escena {i + 1}: "
    if not isinstance(s, dict):
        return [q + "debe ser un objeto."]
    e = []
    for k in s:
        if k not in CLAVES_ESCENA and not str(k).startswith("_"):
            e.append(f"{q}no conozco el campo «{k}».{_parecido(k, CLAVES_ESCENA)}")
    est = s.get("estilo") or pieza.get("estilo")
    if s.get("codigo") is not None:
        return e + _validar_codigo(q, s)
    if est and est not in CATALOGO and s.get("estilo"):
        e.append(f"{q}no existe el estilo «{est}».{_parecido(est, CATALOGO)}")
    if s.get("tipo") and s["tipo"] not in TIPOS:
        e.append(f"{q}«tipo» debe ser uno de: {_lista(TIPOS)}.{_parecido(s['tipo'], TIPOS)}")
        return e
    if s.get("transicion") and s["transicion"] not in TRANSICIONES:
        e.append(f"{q}no existe la transición «{s['transicion']}».{_parecido(s['transicion'], TRANSICIONES)} "
                 f"Hay: {_lista(TRANSICIONES)}.")
    if s.get("dur") is not None and not (_num(s["dur"]) and MIN_DUR <= s["dur"] <= 30):
        e.append(f"{q}«dur» va de {MIN_DUR} a 30 segundos.")
    if s.get("energia") is not None and not (_num(s["energia"]) and 0 <= s["energia"] <= 1.5):
        e.append(q + "«energia» va de 0 a 1.5.")
    for k in ("acento", "fondo"):
        if s.get(k) and not (isinstance(s[k], str) and _HEX.match(s[k])):
            e.append(f"{q}«{k}» debe ser un color como «#FFC400».")
    for k, mx in TEXTOS.items():
        v = s.get(k)
        if v is None:
            continue
        if not isinstance(v, (str, int, float)) or isinstance(v, bool):
            e.append(f"{q}«{k}» debe ser texto.")
        elif len(str(v)) > mx:
            e.append(f"{q}«{k}» es muy largo ({len(str(v))} letras; máximo {mx}).")
    t = tipo_de(s, ultima)
    if t == "lista":
        it = s.get("items")
        if not isinstance(it, list) or not it:
            e.append(q + "una lista necesita «items» con 1 a 6 renglones.")
        elif len(it) > 6:
            e.append(f"{q}son {len(it)} renglones; para que se lean, máximo 6 (reparte en dos escenas).")
        else:
            for j, x in enumerate(it):
                tx = x if isinstance(x, str) else (x.get("titulo") or x.get("texto")) if isinstance(x, dict) else None
                if not isinstance(tx, str) or not tx.strip():
                    e.append(f"{q}el renglón {j + 1} debe ser texto o {{titulo, texto}}.")
                elif len(tx) > 90:
                    e.append(f"{q}el renglón {j + 1} es muy largo (máximo 90 letras).")
    elif t == "numero":
        if not _num(s.get("valor")):
            e.append(q + "«valor» debe ser un número (usa «prefijo» y «sufijo» para $ o %).")
    elif t == "grafica":
        d = s.get("datos")
        if not isinstance(d, list) or not 2 <= len(d) <= 12:
            e.append(q + "«datos» necesita de 2 a 12 parejas como [\"Ene\", 120].")
        else:
            for j, x in enumerate(d):
                v = x[1] if isinstance(x, (list, tuple)) and len(x) == 2 else x.get("valor") if isinstance(x, dict) else None
                if not _num(v):
                    e.append(f"{q}el dato {j + 1} debe ser [\"etiqueta\", número].")
                elif v < 0:
                    e.append(f"{q}el dato {j + 1} es negativo; las gráficas usan valores de 0 en adelante.")
        if s.get("grafica") not in (None, "barras", "linea"):
            e.append(q + "«grafica» puede ser «barras» o «linea».")
    elif t == "imagen":
        if s.get("imagen"):
            er = _imagen_error(s["imagen"], base_dir)
            if er:
                e.append(q + er + ".")
        elif est != "producto":
            e.append(q + "falta «imagen» (solo el estilo «producto» puede inventar una pantalla).")
    elif t == "cita":
        if not (s.get("cita") or s.get("titulo")):
            e.append(q + "falta el texto de la «cita».")
    elif t == "titulo":
        if not str(s.get("titulo") or "").strip():
            e.append(q + "falta «titulo».")
    elif t == "cierre":
        if not (s.get("titulo") or s.get("cta") or (pieza.get("marca") or {}).get("nombre")
                or (pieza.get("marca") or {}).get("logo")):
            e.append(q + "el cierre necesita «titulo», «cta» o la marca.")
    return e


def _validar_codigo(q, s) -> list[str]:
    from videostudio.escenas import seguridad
    c = s["codigo"]
    if not isinstance(c, str) or "export default" not in c or "dibujar" not in c:
        return [q + "«codigo» debe ser un módulo con «export default { iniciar, dibujar(t) }» (mira docs/escenas.md)."]
    e = [q + x for x in seguridad.revisar_js("codigo", c)]
    if re.search(r"(?m)^\s*import\b", c):
        e.append(q + "el código propio no puede usar «import» (three.js ya está en ctx.THREE).")
    if len(re.findall(r"\bexport\b", c)) != 1:
        e.append(q + "deja un solo «export default».")
    if re.search(r"\bwindow\b|\bglobalThis\b|\bMOV\b|\bparent\b|\btop\s*\.", c):
        e.append(q + "el código propio solo puede usar «ctx» (nada de window ni globalThis).")
    if not _num(s.get("dur")):
        e.append(q + "una escena con «codigo» necesita «dur».")
    return e


def dur_defecto(s: dict) -> float:
    """Tiempo para leer sin prisa y sin aburrir."""
    pal = sum(len(str(s.get(k) or "").split()) for k in ("titulo", "sub", "etiqueta", "cita", "antetitulo", "cta"))
    for x in s.get("items") or []:
        pal += len(str(x if isinstance(x, str) else " ".join(str(v) for v in x.values())).split()) * 0.8 if x else 0
    t = tipo_de(s)
    base = {"titulo": 1.5, "lista": 1.9, "numero": 2.3, "grafica": 2.6, "imagen": 2.6, "cita": 2.0, "cierre": 2.8}.get(t, 2)
    return round(max(1.8, min(6.0, base + pal * 0.16)), 2)


@functools.lru_cache(maxsize=64)
def _imagen_archivo(p: str, mt: float, lado: int) -> str:
    if p.lower().endswith(".svg"):
        from videostudio.escenas import seguridad
        with open(p, encoding="utf-8") as fh:
            s = fh.read()
        er = seguridad.revisar_html(os.path.basename(p), s, svg=True)
        if er:
            raise PiezaError(er)
        return "data:image/svg+xml;base64," + base64.b64encode(s.encode("utf-8")).decode("ascii")
    with open(p, "rb") as fh:
        return _achicar(fh.read(), lado)


def _achicar(b: bytes, lado: int) -> str:
    from PIL import Image, ImageOps
    with Image.open(io.BytesIO(b)) as im0:
        im = ImageOps.exif_transpose(im0)
        im.load()
        alfa = im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info
        if alfa:
            im = im.convert("RGBA")
            alfa = im.getchannel("A").getextrema()[0] < 250
        im = im.convert("RGBA" if alfa else "RGB")
        im.thumbnail((lado, lado), Image.LANCZOS)
        for q in (88, 80, 70, 58):
            o = io.BytesIO()
            if alfa:
                im.save(o, "WEBP", quality=q, method=2)
            else:
                im.save(o, "JPEG", quality=q, optimize=True, subsampling=0 if q > 80 else 2)
            if o.tell() <= MAX_IMG_KB * 1024:
                break
        return f"data:image/{'webp' if alfa else 'jpeg'};base64," + base64.b64encode(o.getvalue()).decode("ascii")


@functools.lru_cache(maxsize=32)
def _imagen_data(v: str, lado: int) -> str:
    cab, _, b64 = v.partition(",")
    if "svg" in cab:
        from videostudio.escenas import seguridad
        s = base64.b64decode(b64).decode("utf-8", "replace")
        er = seguridad.revisar_html("svg", s, svg=True)
        if er:
            raise PiezaError(er)
        return v
    if len(v) < MAX_IMG_KB * 1024:
        return re.sub(r"\s", "", v)
    return _achicar(base64.b64decode(b64), lado)


def _imagen(v: str, base_dir, lado: int) -> str:
    try:
        if v.startswith("data:"):
            return _imagen_data(v, lado)
        p = os.path.realpath(v if os.path.isabs(v) else os.path.join(base_dir or os.getcwd(), v))
        return _imagen_archivo(p, os.path.getmtime(p), lado)
    except PiezaError:
        raise
    except Exception as ex:
        raise PiezaError([f"No se pudo abrir la imagen «{os.path.basename(v)[:60]}»: {ex}"])


def normalizar(pieza: dict, base_dir: str | None = None) -> dict:
    """Pieza completa y autosuficiente (imágenes incrustadas, defectos puestos). Lanza PiezaError si algo está mal."""
    er = validar(pieza, base_dir)
    if er:
        raise PiezaError(er)
    m = dict(pieza.get("marca") or {})
    marca = {"nombre": str(m.get("nombre") or ""), "color": m.get("color") or "#5B5BF6", "color2": m.get("color2"),
             "logo": _imagen(m["logo"], base_dir, 900) if m.get("logo") else None}
    est0 = pieza.get("estilo") or next((s.get("estilo") for s in pieza["escenas"] if s.get("estilo")), "cinetico")
    escenas, n = [], len(pieza["escenas"])
    for i, s in enumerate(pieza["escenas"]):
        t = {k: v for k, v in s.items() if not k.startswith("_") and v not in (None, "", [])}
        t["estilo"] = s.get("estilo") or est0
        if not s.get("codigo"):
            t["tipo"] = tipo_de(s, i == n - 1)
            if t["tipo"] == "cita":
                t["titulo"] = str(s.get("cita") or s.get("titulo"))
                if s.get("autor"):
                    t["sub"] = "— " + str(s["autor"])
            for k in TEXTOS:
                if k in t:
                    t[k] = re.sub(r"[ \t]+", " ", str(t[k])).strip()
            if t.get("imagen"):
                t["imagen"] = _imagen(t["imagen"], base_dir, MAX_IMG_LADO)
            if pieza.get("energia") is not None:
                t.setdefault("energia", pieza["energia"])
        t["dur"] = float(s["dur"]) if _num(s.get("dur")) else dur_defecto(s)
        escenas.append(t)
    if escenas[-1].get("tipo") == "cierre" and not _num(pieza["escenas"][-1].get("dur")):
        escenas[-1]["dur"] = max(escenas[-1]["dur"], 3.0)
    c = CATALOGO.get(escenas[0]["estilo"], CATALOGO["cinetico"])
    mus = pieza.get("musica", True)
    return {"formato": FORMATO, "aspecto": pieza.get("aspecto", "9:16"), "fps": int(pieza.get("fps", 30)),
            "titulo": str(pieza.get("titulo") or ""), "marca": marca, "estilo": est0,
            "bpm": float(pieza["bpm"]) if pieza.get("bpm") else float(c["bpm"]), "escenas": escenas,
            "musica": mus if isinstance(mus, (bool, str)) else True, "sfx": bool(pieza.get("sfx", True))}


def duracion(pieza: dict) -> float:
    return sum(float(s["dur"]) for s in pieza["escenas"])


# ---------------------------------------------------------------- sugerencia determinista (sin IA)
_PISTAS = [("producto", "app aplicación software celular teléfono pantalla plataforma saas lanzamiento producto tecnología"),
           ("hype", "deporte gym fitness gimnasio carrera torneo reto energía hype fútbol evento motor"),
           ("comic", "oferta promo promoción descuento rebaja venta liquidación niños juguete fiesta divertido buen fin"),
           ("datos", "resultado reporte datos cifras métrica crecimiento ventas kpi informe estadística porcentaje"),
           ("lujo", "lujo premium joya perfume exclusivo elegante boda hotel reloj inmobiliaria residencial"),
           ("editorial", "revista moda diseño arquitectura cultura libro café artículo historia museo"),
           ("papel", "escuela infantil artesanal hecho mano panadería jardín campaña social comunidad kermés"),
           ("neon", "juego gamer videojuego noche antro concierto dj cripto inteligencia artificial futuro"),
           ("vhs", "retro ochenta noventa nostalgia música disco vintage"),
           ("brutal", "agencia startup creativo curso podcast creador freelance taller"),
           ("cristal", "banco finanzas fintech ia nube seguridad digital interfaz"),
           ("liquido", "belleza salud bienestar spa cosmético música agua meditación"),
           ("geometrico", "festival arte exposición conferencia teatro universidad")]


def sugerir(brief) -> dict:
    """Pieza de arranque a partir de un texto corto o {titulo, puntos, cta, marca, color, aspecto, estilo, numero…}."""
    b = {"texto": brief} if isinstance(brief, str) else dict(brief or {})
    texto = re.sub(r"\s+", " ", str(b.get("texto") or b.get("brief") or "")).strip()
    llano = (texto + " " + str(b.get("titulo") or "") + " " + " ".join(map(str, b.get("puntos") or []))).lower()
    est = b.get("estilo") if b.get("estilo") in CATALOGO else None
    if not est:
        pts = {k: sum(1 for p in v.split() if re.search(r"\b" + re.escape(p), llano)) for k, v in _PISTAS}
        est = max(pts, key=pts.get) if max(pts.values()) else "cinetico"
    asp = b.get("aspecto") if b.get("aspecto") in ASPECTOS else ("16:9" if re.search(r"16:9|horizontal|youtube|presentaci", llano)
                                                                  else "1:1" if re.search(r"1:1|cuadrad|facebook", llano) else "9:16")
    fr = [f.strip(" ,;-•") for f in re.split(r"[.\n;!?]+", texto) if f.strip(" ,;-•")]
    tit = str(b.get("titulo") or (fr[0] if fr else "Algo nuevo está aquí"))[:90]
    puntos = [str(p) for p in (b.get("puntos") or [])][:5]
    if not puntos:
        for f in fr[1:]:
            t = [x.strip() for x in re.split(r",| y (?=\w+$)", f) if x.strip()]
            if len(t) >= 3:
                puntos = [x[:1].upper() + x[1:60] for x in t[:5]]
                fr.remove(f)
                break
    esc: list[dict] = [{"tipo": "titulo", "titulo": tit, **({"sub": fr[1][:120]} if len(fr) > 1 and not puntos else {})}]
    if b.get("imagen") or est == "producto":
        esc.append({"tipo": "imagen", "titulo": str(b.get("frase") or (fr[1] if len(fr) > 1 else "Mírala en acción"))[:80],
                    **({"imagen": b["imagen"]} if b.get("imagen") else {})})
    if puntos:
        esc.append({"tipo": "lista", "titulo": str(b.get("titulo_lista") or "Así funciona"), "items": puntos})
    num = b.get("numero")
    m = re.search(r"(\$)?\s?(\d[\d,]*(?:\.\d+)?)\s?(%|x|mil|millones)?", texto) if num is None else None
    if isinstance(num, dict):
        esc.append({"tipo": "numero", **{k: num[k] for k in ("valor", "prefijo", "sufijo", "etiqueta") if k in num}})
    elif _num(num):
        esc.append({"tipo": "numero", "valor": num, "etiqueta": str(b.get("etiqueta") or "")})
    elif m and (m.group(1) or m.group(3)):
        resto = texto[m.end():].strip(" .,;:").split(".")[0]
        esc.append({"tipo": "numero", "valor": float(m.group(2).replace(",", "")), **({"prefijo": "$"} if m.group(1) else {}),
                    **({"sufijo": m.group(3) if m.group(3) in "%x" else " " + m.group(3)} if m.group(3) else {}),
                    "etiqueta": resto[:60] or "y contando"})
    if b.get("datos"):
        esc.append({"tipo": "grafica", "titulo": str(b.get("titulo_datos") or "Los números hablan"), "datos": b["datos"]})
    marca = b.get("marca") if isinstance(b.get("marca"), dict) else {"nombre": str(b.get("marca") or "")}
    marca = {**marca, **({"color": b["color"]} if b.get("color") else {}), **({"logo": b["logo"]} if b.get("logo") else {})}
    esc.append({"tipo": "cierre", "titulo": str(b.get("cierre") or marca.get("nombre") or "Empieza hoy"),
                "cta": str(b.get("cta") or "Conócelo hoy")[:48]})
    return {"formato": FORMATO, "aspecto": asp, "marca": {k: v for k, v in marca.items() if v}, "estilo": est, "escenas": esc}
