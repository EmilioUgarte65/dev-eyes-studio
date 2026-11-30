# -*- coding: utf-8 -*-
"""Aparición animada de imágenes (logo, dibujo, foto, diagrama) de muchas maneras, con descripción en lenguaje
natural. Actor `aparicion` (anim/actores/aparicion.js) + actor `firma` para el contorno del pizarrón.

    from videostudio.animacion import aparicion as A
    A.interpretar("que se dibuje como en pizarrón y luego se coloree, lento, con sonido de gis")
    r = A.escena("logo.png", descripcion="rompecabezas que se arma", ancho=1920, alto=1080, carpeta=...)
    r["escena"], r["sonidos"]
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile

import numpy as np
from PIL import Image, ImageFilter, ImageOps

from . import sonidos as S
from .escena import FORMATO

ESTILOS = {
    # id: (nombre, descripción, duración por defecto, sonido)
    "pizarron": ("Pizarrón (whiteboard)", "Se traza el contorno a mano y luego entra el color.", 3.2, "marcador"),
    "boceto": ("Boceto que se colorea", "Líneas de lápiz y después se pinta.", 2.8, "lapiz"),
    "pincel": ("Pincelada", "Brochazos que van revelando la imagen.", 1.8, "brocha"),
    "tinta": ("Tinta", "Manchas de tinta que se expanden.", 1.8, None),
    "acuarela": ("Acuarela", "Manchas suaves que se esparcen.", 2.4, None),
    "pixel": ("Pixel 8-bit", "Aparece por bloques y se va definiendo.", 1.6, "powerup"),
    "rompecabezas": ("Rompecabezas", "Las piezas llegan volando y se acomodan.", 2.2, "papel"),
    "particulas": ("Partículas", "Partículas que se juntan y forman la imagen.", 2.2, "puf"),
    "barrido": ("Barrido con máscara", "Se revela con un barrido (lineal, diagonal, circular, diamante, persiana).", 1.2, None),
    "escaner": ("Escáner", "Una línea de luz la imprime de arriba abajo.", 1.8, "escaner"),
    "holograma": ("Holograma", "Aparece como holograma con líneas y se estabiliza.", 1.6, "glitch"),
    "glitch": ("Glitch", "Interferencia digital que se estabiliza.", 1.0, "glitch"),
    "papel": ("Recorte de papel", "Cae un recorte con borde blanco y se pega.", 1.0, "papel"),
    "sello": ("Sello", "Golpea como un sello.", 0.9, "sello"),
    "capas": ("Por capas", "Primero las formas grandes, luego el detalle.", 2.4, None),
    "fundido": ("Fundido", "Aparece suave.", 0.8, None),
}
PALABRAS = [   # (patrón, estilo) — el primero que coincide gana
    (r"pizarr|whiteboard|a mano|contorno", "pizarron"), (r"boceto|bosquej|l[aá]piz", "boceto"),
    (r"acuarel", "acuarela"), (r"tinta|mancha", "tinta"), (r"pincel|brocha|pintur", "pincel"),
    (r"pixel|8.?bit|bloque|retro", "pixel"), (r"rompecabeza|puzzle|pieza", "rompecabezas"),
    (r"part[ií]cul|polvo|arena|se junta", "particulas"), (r"esc[aá]ne|impresor", "escaner"),
    (r"holograma", "holograma"), (r"glitch|falla|interferencia", "glitch"), (r"recorte|papel|pegad", "papel"),
    (r"sello|estampa", "sello"), (r"capa|por partes|construcci", "capas"),
    (r"barrid|cortina|m[aá]scara|revela|persiana|circul|diagonal|diamante", "barrido"), (r"fundid|suave|aparece", "fundido"),
]


def lista() -> list[dict]:
    return [{"id": k, "nombre": v[0], "descripcion": v[1], "dur": v[2], "sonido": v[3]} for k, v in ESTILOS.items()]


def interpretar(texto: str) -> dict:
    """Descripción libre → opciones {estilo, dur_factor, forma, direccion, color, sonido, entendido: [frases]}."""
    t = (texto or "").lower()
    op, ent = {}, []
    for pat, est in PALABRAS:
        if re.search(pat, t):
            op["estilo"] = est
            ent.append(ESTILOS[est][0].lower())
            break
    if re.search(r"muy r[aá]pid", t):
        op["dur_factor"] = 0.45
    elif re.search(r"r[aá]pid|veloz", t):
        op["dur_factor"] = 0.65
    elif re.search(r"muy lent", t):
        op["dur_factor"] = 2.0
    elif re.search(r"lent|calma|pausad", t):
        op["dur_factor"] = 1.5
    if "dur_factor" in op:
        ent.append("más rápido" if op["dur_factor"] < 1 else "más lento")
    for pat, forma in ((r"circul", "circular"), (r"diagonal", "diagonal"), (r"diamante|rombo", "diamante"), (r"persiana", "persiana")):
        if re.search(pat, t):
            op["forma"] = forma
    for pat, d in ((r"de derecha|hacia la izquierda", "izq"), (r"de arriba|hacia abajo", "abajo"), (r"de abajo|hacia arriba", "arriba")):
        if re.search(pat, t):
            op["direccion"] = d
    m = re.search(r"#[0-9a-f]{6}", t)
    colores = {"dorad": "#D4A017", "azul": "#2F7DE1", "roj": "#E0245E", "verde": "#2BAE66", "blanc": "#FFFFFF",
               "negr": "#111111", "cian": "#35F2FF", "morad": "#8E44AD", "rosa": "#FF5C8A", "naranja": "#FF8A2B"}
    if m:
        op["color"] = m.group(0)
    else:
        for k, v in colores.items():
            if k in t:
                op["color"] = v
                break
    if re.search(r"sin sonido|en silencio|mudo", t):
        op["sonido"] = False
    elif re.search(r"sonido|que suene|ruido|se escuche", t):
        op["sonido"] = True
        ent.append("con sonido")
    if re.search(r"mano|l[aá]piz que dibuja", t) and op.get("estilo") == "pizarron":
        op["mano"] = True
    op["entendido"] = ent
    return op


# ------------------------------------------------------------------ recursos derivados
def _clave(*x) -> str:
    return hashlib.sha1(json.dumps(x, default=str).encode()).hexdigest()[:12]


def _abrir(ruta: str, max_lado: int = 1200) -> Image.Image:
    im = Image.open(ruta).convert("RGBA")
    k = min(1.0, max_lado / max(im.size))
    if k < 1:
        im = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
    return im


def boceto(ruta: str, carpeta: str) -> str:
    """Versión a lápiz (esquiva de color: gris / (1 - desenfoque del negativo)), con el alfa de la original."""
    out = os.path.join(carpeta, f"boceto_{_clave(ruta, os.path.getmtime(ruta))}.png")
    if os.path.isfile(out):
        return out
    im = _abrir(ruta)
    g = np.asarray(ImageOps.grayscale(im.convert("RGB")), dtype=np.float32)
    inv = 255 - g
    bl = np.asarray(Image.fromarray(inv.astype(np.uint8)).filter(ImageFilter.GaussianBlur(6)), dtype=np.float32)
    sk = np.clip(g * 255 / np.maximum(1, 255 - bl), 0, 255)
    sk = 255 - (255 - sk) * 1.6
    rgb = np.clip(np.stack([sk * 0.98, sk * 0.97, sk * 0.94], -1), 0, 255).astype(np.uint8)
    res = Image.fromarray(rgb, "RGB").convert("RGBA")
    res.putalpha(im.getchannel("A"))
    os.makedirs(carpeta, exist_ok=True)
    res.save(out)
    return out


def capas(ruta: str, carpeta: str) -> list[str]:
    """[manchas de color, formas medianas] (la imagen final va aparte)."""
    im = _abrir(ruta)
    outs = []
    for i, (blur, bits) in enumerate(((18, 2), (5, 3))):
        o = os.path.join(carpeta, f"capa{i}_{_clave(ruta, os.path.getmtime(ruta), blur)}.png")
        if not os.path.isfile(o):
            os.makedirs(carpeta, exist_ok=True)
            rgb = ImageOps.posterize(im.convert("RGB").filter(ImageFilter.GaussianBlur(blur)), bits)
            rgba = rgb.convert("RGBA")
            rgba.putalpha(im.getchannel("A").filter(ImageFilter.GaussianBlur(blur / 3)))
            rgba.save(o)
        outs.append(o)
    return outs


def contorno(ruta: str, carpeta: str, max_trazos: int = 140) -> dict:
    """Trazos del contorno y los bordes internos (Canny + esqueleto de firma.py), en px de la imagen reducida."""
    out = os.path.join(carpeta, f"contorno_{_clave(ruta, os.path.getmtime(ruta), max_trazos)}.json")
    if os.path.isfile(out):
        with open(out, encoding="utf-8") as fh:
            return json.load(fh)
    import cv2
    from .firma import FORMATO as FF, vectorizar
    im = _abrir(ruta, 700)
    a = np.asarray(im)
    g = cv2.cvtColor(a[..., :3], cv2.COLOR_RGB2GRAY)
    g = cv2.GaussianBlur(g, (5, 5), 0)
    bordes = cv2.Canny(g, 60, 150) > 0
    alfa = a[..., 3] > 127
    if not alfa.all():
        bordes |= cv2.morphologyEx(alfa.astype(np.uint8), cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8)) > 0
        bordes &= cv2.dilate(alfa.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    tinta = cv2.dilate(bordes.astype(np.uint8), np.ones((2, 2), np.uint8)) > 0
    trazos = vectorizar(tinta, suavizado=1, eps=1.2, min_largo=12)
    trazos.sort(key=lambda t: -float(np.sum(np.hypot(*np.diff(np.asarray(t)[:, :2], axis=0).T))))
    trazos = trazos[:max_trazos]
    trazos.sort(key=lambda t: (float(np.min(np.asarray(t)[:, 0])) // 60, float(np.min(np.asarray(t)[:, 1]))))
    d = {"formato": FF, "ancho": im.width, "alto": im.height,
         "trazos": [[[round(float(x), 1), round(float(y), 1), 3.0] for x, y, _w in t] for t in trazos]}
    os.makedirs(carpeta, exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(d, fh)
    return d


# ------------------------------------------------------------------ escena
def actores(imagen: str, estilo: str | None = None, descripcion: str | None = None, *, x: float, y: float,
            ancho_img: float, inicio: float = 0.0, dur: float | None = None, carpeta: str, id_: str = "img",
            color: str | None = None, sonido: bool | None = None, **extra) -> tuple[list, list, dict]:
    """Actores de la aparición (en una escena existente) + sonidos [{archivo|tipo, t}] + opciones entendidas."""
    op = interpretar(descripcion) if descripcion else {"entendido": []}
    est = estilo or op.get("estilo") or "fundido"
    if est not in ESTILOS:
        raise ValueError(f"estilo de aparición '{est}' no existe (hay: {', '.join(ESTILOS)})")
    base_dur, snd = ESTILOS[est][2], ESTILOS[est][3]
    dur = float(dur or base_dur * op.get("dur_factor", 1.0))
    color = color or op.get("color")
    son = op.get("sonido", True) if sonido is None else sonido
    with Image.open(imagen) as im:
        w0, h0 = im.size
    alto_img = ancho_img * h0 / w0
    p = {"src": imagen.replace("\\", "/"), "ancho": round(ancho_img, 1), "estilo": est, "inicio": inicio, "dur": dur}
    for k in ("forma", "direccion"):
        if op.get(k) or extra.get(k):
            p[k] = extra.get(k) or op[k]
    if color:
        p["color"] = color
    for k in ("bloques", "n", "ease", "giro", "tiras", "pasadas"):
        if k in extra:
            p[k] = extra[k]
    acts, sonidos = [], []
    if est == "boceto":
        p["boceto"] = boceto(imagen, carpeta).replace("\\", "/")
    if est == "capas":
        p["capas"] = [c.replace("\\", "/") for c in capas(imagen, carpeta)] + [p["src"]]
    if est == "pizarron":
        cont = contorno(imagen, carpeta)
        t_trazo = dur * 0.62
        acts.append({"id": f"{id_}_contorno", "tipo": "firma", "x": x, "y": y, "z": 2, "t_out": inicio + dur + 0.6,
                     "params": {"trazos": cont, "ancho": round(ancho_img, 1), "color": color or "#1B1B2F",
                                "pluma": "marcador", "grosor_marcador": max(2.5, ancho_img / 260), "inicio": inicio,
                                "dur": t_trazo, "pausa": 0.03, "brillo": False,
                                **({"mano": extra.get("mano") or op.get("mano")} if (extra.get("mano") or op.get("mano")) else {})},
                     "keyframes": [{"t": inicio + dur, "opacidad": 1}, {"t": inicio + dur + 0.6, "opacidad": 0}]})
        p.update(estilo="fundido", inicio=round(inicio + t_trazo, 3), dur=round(dur - t_trazo, 3))
        if son:
            sonidos.append({"trazo": "marcador", "tramos": [[inicio, inicio + t_trazo]], "t": inicio})
    acts.insert(0, {"id": id_, "tipo": "aparicion", "x": x, "y": y, "z": 1, "params": p})
    if son and snd and est != "pizarron":
        if snd in S.TRAZOS:
            sonidos.append({"trazo": snd, "tramos": [[inicio, inicio + dur * (0.55 if est == "boceto" else 1)]], "t": inicio})
        else:
            t_s = inicio + (dur * 0.35 if est == "sello" else 0)
            sonidos.append({"tipo": snd, "t": t_s})
    info = {"estilo": est, "dur": dur, "alto": alto_img, "entendido": op.get("entendido", [])}
    return acts, sonidos, info


def sonidos_a_archivos(sonidos: list, carpeta: str) -> list[dict]:
    """[{trazo, tramos, t} | {tipo, t}] → [{archivo, t, volumen}] (t del primero = inicio del WAV)."""
    out = []
    for s in sonidos:
        if "trazo" in s:
            t0 = min(a for a, _ in s["tramos"])
            ruta = S.wav_trazo(s["trazo"], [[a - t0, b - t0] for a, b in s["tramos"]], carpeta)
            out.append({"archivo": ruta.replace("\\", "/"), "t": round(t0, 4), "volumen": 0.6, "tipo": s["trazo"]})
        else:
            ruta, _ = S.wav_sfx(s["tipo"], carpeta)
            out.append({"archivo": ruta.replace("\\", "/"), "t": round(s["t"], 4), "volumen": 0.7, "tipo": s["tipo"]})
    return out


def escena(imagen: str, estilo: str | None = None, descripcion: str | None = None, ancho: int = 1920, alto: int = 1080,
           dur: float | None = None, ancho_img: float | None = None, fondo: str | None = None, carpeta: str | None = None,
           semilla: int = 5, **extra) -> dict:
    """Escena completa con la aparición centrada. Devuelve {escena, sonidos, info}."""
    carpeta = carpeta or os.path.join(tempfile.gettempdir(), "deveyes_apariciones")
    acts, snd, info = actores(imagen, estilo, descripcion, x=ancho / 2, y=alto / 2, ancho_img=ancho_img or min(ancho, alto * 1.4) * 0.6,
                              inicio=0.3, dur=dur, carpeta=carpeta, **extra)
    esc = {"formato": FORMATO, "ancho": ancho, "alto": alto, "duracion": round(info["dur"] + 1.5, 2), "semilla": semilla,
           "recursos": {}, "actores": acts}
    if fondo:
        esc["fondo"] = fondo
    return {"escena": esc, "sonidos": sonidos_a_archivos(snd, os.path.join(carpeta, "sonidos")), "info": info}
