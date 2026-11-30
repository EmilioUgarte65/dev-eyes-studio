# -*- coding: utf-8 -*-
"""Formatos de salida por plataforma: áreas seguras, zonas de interfaz, posiciones con nombre y ajuste de texto.

Un plan elige su plataforma con `proyecto.plataforma` (opcional). Si falta, se deduce de la proporción:
16:9 (o más ancho) -> youtube, 9:16 -> vertical (unión conservadora de TikTok, Reels y Shorts), 1:1 ->
instagram_1x1, 4:5 -> instagram_4x5. Todo está en FRACCIONES del cuadro, así sirve a cualquier resolución.

  * `margenes` (izq, arriba, der, abajo): el ÁREA SEGURA para textos es el cuadro menos esos márgenes. En las
    plataformas verticales los márgenes ya excluyen las zonas de interfaz (barra inferior con usuario, descripción
    y música; botones de la derecha; pestañas de arriba).
  * `zonas`: rectángulos [x0, y0, x1, y1] de la interfaz de la plataforma (para las guías del editor y los avisos).
  * `fuente`: de dónde salen los números. Las zonas de TikTok, Reels y Shorts son APROXIMACIONES a partir de las
    guías publicadas por cada plataforma para anuncios (varían con el teléfono, el idioma y la versión de la app):
    compruébalas en el visor con la guía de la plataforma.

Retrocompatibilidad: en formatos horizontales las posiciones con nombre son las de siempre (letterbox incluido) y
el ajuste de texto solo actúa si el texto se sale del área segura a lo ancho; un plan cuyos textos ya caben no
cambia (mismo spec, mismo PNG, misma caché).
"""
from __future__ import annotations

import math

# ====================================================================== presets de plataforma
_EBU = "EBU R95 / SMPTE ST 2046-1: acción segura 93 %, títulos 90 % (16:9)"
_META = ("Meta, guía de anuncios de Reels (zonas seguras 9:16): dejar libre de texto ~14 % arriba, ~35 % abajo "
         "y ~6 % a los lados. APROXIMADO")
_TIKTOK = ("TikTok Ads Manager, zona segura del anuncio In-Feed 9:16: pestañas arriba (~130 px de 1920), "
           "usuario/descripción/música abajo (~370-480 px), botones a la derecha (~130-140 px). APROXIMADO")
_SHORTS = ("YouTube, especificaciones de Shorts: título, canal y botón de suscribirse abajo (~20-25 %), acciones a la "
           "derecha (~12 %), búsqueda y cámara arriba (~7 %). APROXIMADO")
_WA_ESTADO = ("WhatsApp no publica guía de zonas seguras del estado; medido sobre la app (Android/iOS, 2025-2026): "
              "barras de avance + foto, nombre y hora arriba (~10 %), «Responder» y reacciones abajo (~12 %) y el texto "
              "que escribe quien publica encima de eso (hasta ~6 % más). Sin botones a los lados. APROXIMADO")

PRESETS = {
    "youtube": dict(nombre="YouTube 16:9", ancho=1920, alto=1080, margenes=(0.035, 0.035, 0.035, 0.035),
                    zonas=[dict(nombre="controles (al pausar)", rect=[0.0, 0.88, 1.0, 1.0])], fuente=_EBU),
    "evento": dict(nombre="Pantalla de evento / presentación 16:9", ancho=1920, alto=1080,
                   margenes=(0.05, 0.05, 0.05, 0.05), zonas=[],
                   fuente=_EBU + "; proyectores con sobrebarrido: títulos dentro del 90 %"),
    "vertical": dict(nombre="Vertical 9:16 (TikTok, Reels y Shorts)", ancho=1080, alto=1920,
                     margenes=(0.06, 0.14, 0.13, 0.26),
                     zonas=[dict(nombre="pestañas y búsqueda", rect=[0.0, 0.0, 1.0, 0.10]),
                            dict(nombre="botones (me gusta, comentar, compartir)", rect=[0.87, 0.42, 1.0, 0.88]),
                            dict(nombre="usuario, descripción y música", rect=[0.0, 0.76, 0.87, 1.0])],
                     fuente="unión conservadora de TikTok, Reels y Shorts. " + _META),
    "tiktok": dict(nombre="TikTok 9:16", ancho=1080, alto=1920, margenes=(0.06, 0.09, 0.13, 0.24),
                   zonas=[dict(nombre="Siguiendo | Para ti", rect=[0.0, 0.0, 1.0, 0.07]),
                          dict(nombre="botones (avatar, me gusta, comentar, guardar, compartir)",
                               rect=[0.87, 0.40, 1.0, 0.86]),
                          dict(nombre="usuario, descripción y música", rect=[0.0, 0.78, 0.87, 1.0])],
                   fuente=_TIKTOK),
    "reels": dict(nombre="Instagram / Facebook Reels 9:16", ancho=1080, alto=1920, margenes=(0.06, 0.14, 0.12, 0.30),
                  zonas=[dict(nombre="cámara y título Reels", rect=[0.0, 0.0, 1.0, 0.10]),
                         dict(nombre="botones", rect=[0.88, 0.50, 1.0, 0.90]),
                         dict(nombre="usuario, descripción y audio", rect=[0.0, 0.72, 0.88, 1.0])],
                  fuente=_META),
    "shorts": dict(nombre="YouTube Shorts 9:16", ancho=1080, alto=1920, margenes=(0.06, 0.09, 0.13, 0.25),
                   zonas=[dict(nombre="búsqueda y cámara", rect=[0.0, 0.0, 1.0, 0.07]),
                          dict(nombre="botones", rect=[0.87, 0.45, 1.0, 0.88]),
                          dict(nombre="título, canal y suscribirse", rect=[0.0, 0.78, 0.87, 1.0])],
                   fuente=_SHORTS),
    "whatsapp_estado": dict(nombre="Estado de WhatsApp 9:16", ancho=1080, alto=1920, margenes=(0.06, 0.12, 0.06, 0.18),
                            zonas=[dict(nombre="barras de avance, foto, nombre y hora", rect=[0.0, 0.0, 1.0, 0.10]),
                                   dict(nombre="texto de quien publica (si escribe uno)", rect=[0.0, 0.82, 1.0, 0.88]),
                                   dict(nombre="responder y reacciones", rect=[0.0, 0.88, 1.0, 1.0])],
                            fuente=_WA_ESTADO),
    "instagram_1x1": dict(nombre="Feed de Instagram 1:1", ancho=1080, alto=1080, margenes=(0.05, 0.05, 0.05, 0.05),
                          zonas=[], fuente="el feed no dibuja interfaz sobre la imagen; margen de cortesía de 5 % "
                                           "(APROXIMADO)"),
    "instagram_4x5": dict(nombre="Feed de Instagram 4:5", ancho=1080, alto=1350, margenes=(0.05, 0.05, 0.05, 0.05),
                          zonas=[dict(nombre="recorte 3:4 de la cuadrícula del perfil", rect=[0.0, 0.0, 0.03, 1.0]),
                                 dict(nombre="recorte 3:4 de la cuadrícula del perfil", rect=[0.97, 0.0, 1.0, 1.0])],
                          fuente="margen de cortesía de 5 %; la cuadrícula del perfil recorta a 3:4 (APROXIMADO)"),
}
ALIAS = {"16:9": "youtube", "9:16": "vertical", "1:1": "instagram_1x1", "4:5": "instagram_4x5",
         "reel": "reels", "instagram_reels": "reels", "youtube_shorts": "shorts", "presentacion": "evento",
         "cuadrado": "instagram_1x1", "feed": "instagram_4x5", "estado": "whatsapp_estado",
         "estado_whatsapp": "whatsapp_estado", "whatsapp_status": "whatsapp_estado"}
# plataformas 9:16 con zonas propias: "Crear versión para…" y la cola por plataforma les pasan su id
PLATAFORMAS_VERTICALES = ("tiktok", "reels", "shorts", "whatsapp_estado")
# formatos de "Crear versión para…": (ancho, alto, plataforma por defecto)
FORMATOS_VERSION = {"9:16": (1080, 1920, "vertical"), "1:1": (1080, 1080, "instagram_1x1"),
                    "4:5": (1080, 1350, "instagram_4x5"), "16:9": (1920, 1080, "youtube")}

TAM_MIN_REL = 0.035      # mínimo legible: 3.5 % del lado corto (38 px en 1080)
MAX_LINEAS = {"barra": 2, "acento": 2, "clave": 2, "titulo": 2, "reels": 2, "subtitulo": 2, "presenta": 1,
              "cierre": 2}
MAX_LINEAS_DEFECTO = 3


def nombre_plataforma(W: int, H: int, plataforma: str | None = None) -> str:
    if plataforma:
        p = ALIAS.get(plataforma, plataforma)
        if p in PRESETS:
            return p
    ar = W / max(H, 1)
    if ar >= 1.3:
        return "youtube"
    if ar <= 0.7:
        return "vertical"
    if ar <= 0.9:
        return "instagram_4x5"
    return "instagram_1x1"


def es_horizontal(W: int, H: int) -> bool:
    return W / max(H, 1) >= 1.3


def preset(W: int, H: int, plataforma: str | None = None) -> dict:
    n = nombre_plataforma(W, H, plataforma)
    return {"id": n, **PRESETS[n]}


def area_segura(W: int, H: int, plataforma: str | None = None) -> tuple[float, float, float, float]:
    """(x0, y0, x1, y1) en px del área segura para textos."""
    l, t, r, b = preset(W, H, plataforma)["margenes"]
    return W * l, H * t, W * (1 - r), H * (1 - b)


def ancho_util(W: int, H: int, plataforma: str | None = None) -> float:
    """Ancho seguro SIMÉTRICO (el texto centrado en W/2 no toca ningún margen)."""
    l, _, r, _ = preset(W, H, plataforma)["margenes"]
    return W * (1 - 2 * max(l, r))


def zonas_px(W: int, H: int, plataforma: str | None = None) -> list[dict]:
    return [dict(nombre=z["nombre"], rect=[z["rect"][0] * W, z["rect"][1] * H, z["rect"][2] * W, z["rect"][3] * H])
            for z in preset(W, H, plataforma)["zonas"]]


def posiciones(W: int, H: int, VH: int, pad_y: int, plataforma: str | None = None) -> dict:
    """Posiciones verticales con nombre (centro Y en px). Horizontal: las de siempre. Vertical/cuadrado: repartidas
    dentro del área segura (barra_inferior y tercio_inferior quedan ENCIMA de la interfaz de la plataforma)."""
    if es_horizontal(W, H):
        pos = {"centro": H / 2, "arriba": H * 0.15, "abajo": H * 0.85, "tercio_inferior": H * 0.8}
        if pad_y > 0:
            pos["barra_superior"] = pad_y / 2
            pos["barra_inferior"] = (pad_y + VH + H) / 2
        else:
            pos["barra_superior"] = H * 0.07
            pos["barra_inferior"] = H * 0.9
        pos["subtitulos"] = pos["tercio_inferior"]
        pos["tercio_superior"] = H * 0.25
        return pos
    _, y0, _, y1 = area_segura(W, H, plataforma)
    h = y1 - y0
    return {"centro": H / 2, "barra_superior": y0 + 0.05 * h, "arriba": y0 + 0.12 * h,
            "tercio_superior": y0 + 0.28 * h, "tercio_inferior": y0 + 0.80 * h, "subtitulos": y0 + 0.80 * h,
            "barra_inferior": y0 + 0.90 * h, "abajo": y0 + 0.95 * h}


def info_formato(W: int, H: int, plataforma: str | None = None) -> dict:
    """Todo lo que necesita un cliente (editor, conversación) para dibujar guías y avisar."""
    p = preset(W, H, plataforma)
    return {"id": p["id"], "nombre": p["nombre"], "ancho": W, "alto": H, "margenes": list(p["margenes"]),
            "area_segura": [round(v, 1) for v in area_segura(W, H, p["id"])], "zonas": p["zonas"],
            "fuente": p["fuente"], "posiciones": {k: round(v, 1) for k, v in posiciones(W, H, H, 0, p["id"]).items()}}


# ====================================================================== medición y ajuste de texto
def _font(fuente: str, size: int):
    from PIL import ImageFont
    return ImageFont.truetype(fuente, max(4, int(size)))


def ancho_linea(font, ln: str, esp: float = 0.0) -> float:
    if not ln:
        return 0.0
    if not esp:
        return float(font.getlength(ln))
    return sum(font.getlength(c) for c in ln) + esp * (len(ln) - 1)


def extra_tinta(spec: dict) -> float:
    """px que la tinta sólida ocupa FUERA del avance del texto por cada lado (contorno, caja, resplandor). La sombra
    difusa no cuenta: es semitransparente y se desplaza pocos px."""
    e = spec.get("borde", 0)
    if spec.get("caja"):
        e = max(e, spec["caja"].get("relleno", 0) + spec.get("borde", 0))
    if spec.get("resplandor"):
        e = max(e, spec["resplandor"].get("radio", 0) * 1.2)
    return e


def medir_texto(spec: dict, texto: str | None = None) -> tuple[float, float]:
    """(ancho, alto) aproximados de la TINTA del texto (sin el relleno transparente del PNG)."""
    texto = spec["texto"] if texto is None else texto
    font = _font(spec["fuente"], spec["tamano"])
    esp = float(spec.get("espaciado", 0) or 0)
    lineas = texto.split("\n")
    asc, desc = font.getmetrics()
    inter = float(spec.get("interlineado", 1.0) or 1.0)
    w = max(ancho_linea(font, ln, esp) for ln in lineas)
    if len(lineas) == 1 and not esp:
        l, t, r, b = font.getbbox(texto)
        w, h = r - l, b - t
    else:
        h = (asc + desc) * inter * (len(lineas) - 1) + asc + desc * 0.3
    e = extra_tinta(spec)
    return w + 2 * e, h + 2 * e


def partir_balanceado(font, palabras: list[str], k: int, esp: float = 0.0) -> tuple[list[str], float]:
    """Divide `palabras` en k líneas minimizando la línea más ancha; en empate prefiere líneas parejas y evita
    una última línea de una sola palabra (viuda) si hay 3 o más palabras. Devuelve (líneas, ancho_máx)."""
    n = len(palabras)
    k = max(1, min(k, n))
    mejor, mejor_c = None, None

    def rec(i, resto, acc):
        nonlocal mejor, mejor_c
        if resto == 1:
            lin = acc + [" ".join(palabras[i:])]
            ws = [ancho_linea(font, ln, esp) for ln in lin]
            viuda = 1 if (n >= 3 and len(lin) > 1 and len(palabras[i:]) == 1) else 0
            c = (max(ws), viuda, max(ws) - min(ws))
            if mejor_c is None or (c[0] * (1.08 if c[1] else 1), c[2]) < (mejor_c[0] * (1.08 if mejor_c[1] else 1),
                                                                         mejor_c[2]):
                mejor, mejor_c = lin, c
            return
        for j in range(i + 1, n - resto + 2):
            rec(j, resto - 1, acc + [" ".join(palabras[i:j])])
    if n <= 14:
        rec(0, k, [])
    else:                                  # textos muy largos: reparto voraz por ancho objetivo
        total = ancho_linea(font, " ".join(palabras), esp)
        obj, lin, cur = total / k, [], []
        for p in palabras:
            if cur and ancho_linea(font, " ".join(cur + [p]), esp) > obj * 1.05 and len(lin) < k - 1:
                lin.append(" ".join(cur))
                cur = []
            cur.append(p)
        lin.append(" ".join(cur))
        mejor, mejor_c = lin, (max(ancho_linea(font, ln, esp) for ln in lin), 0, 0)
    return mejor, mejor_c[0]


def ajustar(spec: dict, ancho_max: float, alto_max: float, max_lineas: int = MAX_LINEAS_DEFECTO,
            tam_min: int = 38, rehacer=None) -> tuple[dict, list[str]]:
    """Ajusta el texto de `spec` para que su tinta quepa en ancho_max x alto_max: primero ajuste de línea
    balanceado (hasta `max_lineas`), luego reducción de tamaño hasta `tam_min` y, si aun así no cabe, más
    reducción + aviso. `rehacer(texto, tamano) -> spec` reconstruye el spec (bordes, caja y resplandor derivados del
    tamaño). Devuelve (spec, avisos). Si ya cabe, devuelve el MISMO spec sin tocar."""
    w, h = medir_texto(spec)
    if w <= ancho_max and h <= alto_max:
        return spec, []
    if rehacer is None:
        def rehacer(t, s):
            return {**spec, "texto": t, "tamano": s, "borde": max(2, round(spec["borde"] * s / spec["tamano"]))}
    avisos = []
    texto0 = spec["texto"]
    size0 = spec["tamano"]
    esp = float(spec.get("espaciado", 0) or 0)
    fijas = "\n" in texto0                          # el usuario ya partió las líneas: se respetan
    palabras = texto0.split()
    cand = spec
    if not fijas and len(palabras) > 1:
        # menos líneas es mejor: se acepta un reparto con un 15 % menos de tamaño antes que agregar otra línea
        font = _font(spec["fuente"], size0)
        opciones = [(1, w, h, spec)]
        for k in range(2, min(max_lineas, len(palabras)) + 1):
            lin, _ = partir_balanceado(font, palabras, k, esp)
            c = rehacer("\n".join(lin), size0)
            cw, ch = medir_texto(c)
            opciones.append((k, cw, ch, c))
        for k, cw, ch, c in opciones:
            f = min(1.0, ancho_max / cw, alto_max / ch)
            if f >= 1.0:
                return c, avisos
            if f >= 0.85 and int(size0 * f * 0.995) >= tam_min:
                s2 = int(math.floor(size0 * f * 0.995))
                c2 = rehacer(c["texto"], s2)
                for _ in range(4):
                    cw2, ch2 = medir_texto(c2)
                    if cw2 <= ancho_max and ch2 <= alto_max:
                        return c2, avisos
                    s2 = int(s2 * 0.97)
                    c2 = rehacer(c["texto"], s2)
        cand = opciones[-1][3]
    # reducir tamaño con el mejor reparto (se recalcula el reparto a cada tamaño)
    size = size0
    for _ in range(12):
        cw, ch = medir_texto(cand)
        f = min(ancho_max / cw, alto_max / ch)
        if f >= 1:
            break
        size = int(math.floor(cand["tamano"] * f * 0.995))
        if size < tam_min and cand["tamano"] > tam_min:
            size = tam_min
        elif size < tam_min:
            if not any("demasiado largo" in a for a in avisos):
                avisos.append("demasiado largo")
            size = max(8, size)
        if not fijas and len(palabras) > 1:
            font = _font(spec["fuente"], size)
            mejor = None
            for k in range(1, min(max_lineas, len(palabras)) + 1):
                lin, _ = partir_balanceado(font, palabras, k, esp)
                c = rehacer("\n".join(lin), size)
                cw2, ch2 = medir_texto(c)
                if cw2 <= ancho_max and ch2 <= alto_max:
                    mejor = c
                    break
                if mejor is None or cw2 / ancho_max + ch2 / alto_max < medir_texto(mejor)[0] / ancho_max + \
                        medir_texto(mejor)[1] / alto_max:
                    mejor = c
            cand = mejor
        else:
            cand = rehacer(cand["texto"], size)
        if size <= 8:
            break
    return cand, avisos


def bbox_tinta(im, umbral: int = 40):
    """Recuadro (x0, y0, x1, y1) de los píxeles con alfa > umbral de una imagen RGBA."""
    a = im.getchannel("A").point(lambda v: 255 if v > umbral else 0)
    return a.getbbox()
