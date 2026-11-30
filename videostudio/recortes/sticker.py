# -*- coding: utf-8 -*-
"""Sticker (freeze), PiP y «detrás de la persona»: todo en RGBA PREMULTIPLICADO float32 0..1 (convención §3).

Cómo se arma el sticker (el de la entrevista v2: persona recortada, contorno blanco, sombra, un poco girada):
1. Silueta binaria (máscara ≥ 0.5), cerrada para tapar rendijas de menos de un contorno.
2. Contorno = campo de distancia a la silueta, suavizado (esquinas redondas, sin dientes) y cortado en `contorno`
   px@1080 con 1 px de antialias. El cuadro se extiende con REPLICATE antes de medir: el borde del cuadro no se
   dibuja como contorno (una persona cortada por abajo sigue «saliendo» del cuadro).
3. Persona con el alfa ESTRANGULADO (smoothstep 0.4–0.9): el velo del borde, que trae el color del fondo, queda bajo
   el contorno blanco → sin halo.
4. Giro y escala alrededor del centro de la silueta (una sola `warpAffine` del premultiplicado: interpolar
   premultiplicado es lo correcto), y la sombra se calcula DESPUÉS del giro para que la luz no gire.

    from videostudio.recortes import sticker as st
    capa = st.sticker(img_u8, mascara, {"contorno": 10, "giro": -4, "escala": 1.04})    # H×W×4 premultiplicado
    cuadro = st.componer_freeze(img_u8, mascara, {"contorno": 10}, t_local=0.2)         # uint8 listo
"""
from __future__ import annotations

import math

import numpy as np

DEFECTOS = {
    "contorno": 10.0,            # px@1080 (recomendado 6–14)
    "color_contorno": "#FFFFFF",
    "sombra": 0.45,              # opacidad 0..1
    "sombra_desfase": [5.0, 10.0],   # px@1080 (x, y)
    "sombra_desenfoque": 14.0,   # px@1080 (sigma ≈ 1/2)
    "giro": 0.0,                 # grados, horario (como la cámara)
    "escala": 1.0,
    "suavizado": 0.35,           # fracción del contorno con que se redondea la silueta
}
DEFECTOS_FREEZE = {
    "oscurecer": 0.45,           # cuánto se apaga el fondo (0 = nada)
    "desaturar": 0.35,
    "tinte": "#1E2A44",          # el fondo se tiñe un poco a azul noche (look de la entrevista)
    "tinte_fuerza": 0.18,
    "desenfoque_fondo": 2.0,     # px@1080
    "escala": 1.04,
    "giro": -3.0,
    "pop": 0.18,                 # s que dura la entrada (escala con rebote); 0 = sin animación
}


def px1080(v: float, W: int, H: int) -> float:
    """px@1080 → píxeles de este cuadro."""
    return float(v) * min(W, H) / 1080.0


def color_hex(s, defecto=(1.0, 1.0, 1.0)) -> tuple[float, float, float]:
    try:
        s = str(s).lstrip("#")
        if len(s) == 3:
            s = "".join(c * 2 for c in s)
        return tuple(int(s[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    except (TypeError, ValueError):
        return defecto


def _mascara_a(m, W, H) -> np.ndarray:
    import cv2
    m = np.asarray(m, np.float32)
    if m.ndim == 3:
        m = m[..., 0]
    if m.shape != (H, W):
        m = cv2.resize(m, (W, H), interpolation=cv2.INTER_LINEAR)
    return np.clip(m, 0.0, 1.0)


def _estrangular(m, lo=0.4, hi=0.9) -> np.ndarray:
    t = np.clip((m - lo) / (hi - lo), 0.0, 1.0)
    return (t * t * (3.0 - 2.0 * t)).astype(np.float32)


def silueta_contorno(m, r: float, suavizado: float = 0.35, pad: int | None = None) -> np.ndarray:
    """Alfa (float32 0..1) de la silueta ENGORDADA `r` px: persona + contorno, con antialias y borde redondeado.
    El borde del cuadro no cuenta como borde de la persona."""
    import cv2
    H, W = m.shape
    if r <= 0:
        return _estrangular(m)
    pad = int(pad if pad is not None else math.ceil(r * 2 + 4))
    b = (m >= 0.5).astype(np.uint8)
    b = cv2.copyMakeBorder(b, pad, pad, pad, pad, cv2.BORDER_REPLICATE)
    k = max(3, int(round(r)) * 2 + 1)
    b = cv2.morphologyEx(b, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    d = cv2.distanceTransform((1 - b).astype(np.uint8), cv2.DIST_L2, 5)
    sig = max(0.6, suavizado * r)
    d = cv2.GaussianBlur(d, (0, 0), sig)
    a = np.clip(r + 0.5 - d, 0.0, 1.0)
    return a[pad:pad + H, pad:pad + W].astype(np.float32)


def _sombra(alfa, dx, dy, sig, opac) -> np.ndarray:
    import cv2
    H, W = alfa.shape
    M = np.float32([[1, 0, dx], [0, 1, dy]])
    s = cv2.warpAffine(alfa, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    if sig > 0.3:
        s = cv2.GaussianBlur(s, (0, 0), sig)
    return (s * float(opac)).astype(np.float32)


def _sobre(arriba, abajo) -> np.ndarray:
    """Porter-Duff «over» premultiplicado (H×W×4)."""
    return arriba + abajo * (1.0 - arriba[..., 3:4])


def _matriz(cx, cy, giro, escala) -> np.ndarray:
    import cv2
    return cv2.getRotationMatrix2D((float(cx), float(cy)), -float(giro), float(escala)).astype(np.float32)


def centro_silueta(m) -> tuple[float, float] | None:
    ys, xs = np.where(m >= 0.5)
    if len(xs) == 0:
        return None
    return (float(xs.min() + xs.max()) / 2.0, float(ys.min() + ys.max()) / 2.0)


def sticker(img_u8: np.ndarray, mascara, estilo: dict | None = None) -> np.ndarray:
    """Persona recortada con contorno, sombra, giro y escala → RGBA premultiplicado float32 del tamaño del cuadro.
    `mascara` puede venir a otra resolución (se escala). Sin máscara (None) → el cuadro entero opaco (freeze sin
    recorte, comportamiento neutro del contrato)."""
    import cv2
    e = dict(DEFECTOS)
    e.update(estilo or {})
    H, W = img_u8.shape[:2]
    rgb = img_u8[..., :3].astype(np.float32) / 255.0
    if mascara is None:
        out = np.ones((H, W, 4), np.float32)
        out[..., :3] = rgb
        return out
    m = _mascara_a(mascara, W, H)
    r = px1080(e["contorno"], W, H)
    if r > 0:
        r += 0.6     # la orilla con antialias y el campo suavizado quedaban ~0.6 px cortos (medido: 9.0 de 10 a 720p)
    giro, escala = float(e.get("giro") or 0.0), float(e.get("escala") or 1.0)
    transformar = abs(giro) > 1e-3 or abs(escala - 1.0) > 1e-4
    # lienzo extendido (REPLICATE) para que al girar/escalar no aparezcan esquinas vacías ni cortes sin contorno
    pad = int(math.ceil(max(r * 2 + 4, 0.06 * max(W, H) if transformar else 0)))
    rgb_p = cv2.copyMakeBorder(rgb, pad, pad, pad, pad, cv2.BORDER_REPLICATE)
    m_p = cv2.copyMakeBorder(m, pad, pad, pad, pad, cv2.BORDER_REPLICATE)
    ap = _estrangular(m_p)
    ao = silueta_contorno(m_p, r, float(e.get("suavizado", 0.35)), pad=int(math.ceil(r * 2 + 4)))
    ao = np.maximum(ao, ap)
    col = np.array(color_hex(e.get("color_contorno")), np.float32)
    capa = np.empty(m_p.shape + (4,), np.float32)
    # persona sobre contorno: C = rgb·ap + col·ao·(1 − ap) ; A = ap + ao·(1 − ap)
    capa[..., :3] = rgb_p * ap[..., None] + col[None, None, :] * (ao * (1.0 - ap))[..., None]
    capa[..., 3] = ap + ao * (1.0 - ap)
    if transformar:
        c = centro_silueta(m)
        cx, cy = (c if c else (W / 2.0, H / 2.0))
        M = _matriz(cx + pad, cy + pad, giro, escala)
        capa = cv2.warpAffine(capa, M, (capa.shape[1], capa.shape[0]), flags=cv2.INTER_LINEAR,
                              borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))
    capa = np.ascontiguousarray(capa[pad:pad + H, pad:pad + W])
    op = float(e.get("sombra") or 0.0)
    if op > 0:
        dx, dy = (e.get("sombra_desfase") or [0, 0])[:2]
        s = _sombra(capa[..., 3], px1080(dx, W, H), px1080(dy, W, H),
                    px1080(float(e.get("sombra_desenfoque") or 0) / 2.0, W, H), op)
        sombra = np.zeros_like(capa)
        sombra[..., 3] = s
        capa = _sobre(capa, sombra)
    return np.clip(capa, 0.0, 1.0)


def recorte(img_u8: np.ndarray, mascara) -> np.ndarray:
    """La persona sola (sin contorno ni sombra) en RGBA premultiplicado del tamaño del cuadro."""
    H, W = img_u8.shape[:2]
    m = _mascara_a(mascara, W, H)
    out = np.empty((H, W, 4), np.float32)
    out[..., :3] = img_u8[..., :3].astype(np.float32) / 255.0 * m[..., None]
    out[..., 3] = m
    return out


def ocultar_tras_persona(capa: np.ndarray, mascara_salida, *, suavizar: float = 1.0) -> np.ndarray:
    """Capa premultiplicada (texto gigante, rayos…) que debe quedar DETRÁS de la persona: se multiplica por
    (1 − máscara). `mascara_salida` ya en coordenadas de SALIDA (N la proyecta con la matriz de la cámara);
    `suavizar` = sigma en px (la v2 usaba 1 px para que no se vea el escalón de la proyección)."""
    import cv2
    H, W = capa.shape[:2]
    m = _mascara_a(mascara_salida, W, H)
    if suavizar > 0:
        m = cv2.GaussianBlur(m, (0, 0), float(suavizar))
    return capa * (1.0 - m)[..., None]


def fondo_freeze(img_u8: np.ndarray, estilo: dict | None = None) -> np.ndarray:
    """Fondo del freeze: apagado, desaturado, un poco teñido y desenfocado (uint8)."""
    import cv2
    e = dict(DEFECTOS_FREEZE)
    e.update(estilo or {})
    H, W = img_u8.shape[:2]
    f = img_u8[..., :3].astype(np.float32) / 255.0
    sig = px1080(float(e.get("desenfoque_fondo") or 0), W, H)
    if sig > 0.3:
        f = cv2.GaussianBlur(f, (0, 0), sig)
    gris = f @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    ds = float(e.get("desaturar") or 0)
    f = f * (1 - ds) + gris[..., None] * ds
    tf = float(e.get("tinte_fuerza") or 0)
    if tf > 0:
        f = f * (1 - tf) + np.array(color_hex(e.get("tinte"), (0.12, 0.16, 0.27)), np.float32) * tf
    f = f * (1.0 - float(e.get("oscurecer") or 0))
    return np.clip(f * 255.0 + 0.5, 0, 255).astype(np.uint8)


def curva_pop(t_local: float, dur: float) -> float:
    """Factor de escala de la entrada del sticker: 0.9 → 1.05 → 1.0 en `dur` s (ease-out con rebote)."""
    if dur <= 0 or t_local >= dur:
        return 1.0
    x = max(0.0, t_local / dur)
    return 1.0 + (-0.1 * (1 - x) ** 3 + 0.05 * math.sin(math.pi * x) * (1 - x)) if x < 1 else 1.0


def componer_freeze(img_u8: np.ndarray, mascara, estilo: dict | None = None, *, t_local: float | None = None
                    ) -> np.ndarray:
    """Cuadro completo de un freeze (uint8): fondo apagado + sticker. `t_local` (s desde que empieza el freeze)
    anima la entrada (`pop`); None = ya asentado."""
    e = dict(DEFECTOS)
    e.update({k: DEFECTOS_FREEZE[k] for k in ("escala", "giro")})
    e.update(estilo or {})
    fondo = fondo_freeze(img_u8, estilo)
    if mascara is None:
        return fondo
    pop = float((estilo or {}).get("pop", DEFECTOS_FREEZE["pop"]))
    if t_local is not None and pop > 0:
        f = curva_pop(float(t_local), pop)
        e["escala"] = float(e["escala"]) * f
        e["giro"] = float(e["giro"]) * min(1.0, max(0.0, t_local / pop))
    capa = sticker(img_u8, mascara, e)
    base = fondo.astype(np.float32) / 255.0
    out = capa[..., :3] + base * (1.0 - capa[..., 3:4])
    return np.clip(out * 255.0 + 0.5, 0, 255).astype(np.uint8)


def pip(img_u8: np.ndarray, mascara=None, estilo: dict | None = None) -> np.ndarray:
    """Ventana PiP en RGBA premultiplicado, del tamaño de la caja recortada × `escala`.
    estilo: `caja` [x, y, w, h] normalizada de la fuente (defecto: la persona con margen, o el cuadro entero),
    `forma` redondeada|circulo|persona, `escala` (0.4), `borde` px@1080 (8), `radio` px@1080 (36), `sombra` (0.4).
    `forma: "persona"` = la persona recortada con contorno (necesita máscara)."""
    import cv2
    e = {"forma": "redondeada", "escala": 0.4, "borde": 8.0, "radio": 36.0, "sombra": 0.4, "color_borde": "#FFFFFF"}
    e.update(estilo or {})
    H, W = img_u8.shape[:2]
    m = _mascara_a(mascara, W, H) if mascara is not None else None
    caja = e.get("caja")
    if caja:
        x, y, w, h = [float(v) for v in caja]
        x0, y0, x1, y1 = int(x * W), int(y * H), int((x + w) * W), int((y + h) * H)
    elif m is not None and (m >= 0.5).any():
        ys, xs = np.where(m >= 0.5)
        mx, my = int(0.08 * W), int(0.06 * H)
        x0, y0, x1, y1 = xs.min() - mx, ys.min() - my, xs.max() + mx, ys.max() + my
    else:
        x0, y0, x1, y1 = 0, 0, W, H
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
    esc = float(e["escala"])
    ow, oh = max(8, int(round((x1 - x0) * esc))), max(8, int(round((y1 - y0) * esc)))
    rec = cv2.resize(img_u8[y0:y1, x0:x1, :3], (ow, oh), interpolation=cv2.INTER_AREA)
    borde = px1080(e["borde"], W, H) * 1.0
    if e["forma"] == "persona" and m is not None:
        mm = cv2.resize(m[y0:y1, x0:x1], (ow, oh), interpolation=cv2.INTER_AREA)
        # el PiP se pega tal cual (ow×oh) en el cuadro: el contorno debe medir `borde` px@1080 DEL CUADRO, y
        # sticker() mide en px@1080 del recorte → convertir
        est = {"contorno": float(e["borde"]) * min(W, H) / float(max(1, min(ow, oh))), "sombra": e["sombra"]}
        return sticker(rec, mm, est)
    yy, xx = np.mgrid[0:oh, 0:ow].astype(np.float32)
    if e["forma"] == "circulo":
        rr = min(ow, oh) / 2.0
        d = np.sqrt((xx - ow / 2.0 + 0.5) ** 2 + (yy - oh / 2.0 + 0.5) ** 2) - rr
    else:
        rad = min(px1080(e["radio"], W, H), min(ow, oh) / 2.0)
        qx = np.abs(xx - ow / 2.0 + 0.5) - (ow / 2.0 - rad)
        qy = np.abs(yy - oh / 2.0 + 0.5) - (oh / 2.0 - rad)
        d = np.sqrt(np.maximum(qx, 0) ** 2 + np.maximum(qy, 0) ** 2) + np.minimum(np.maximum(qx, qy), 0) - rad
    a_ext = np.clip(0.5 - d, 0, 1).astype(np.float32)               # forma completa (con borde)
    a_int = np.clip(0.5 - (d + borde), 0, 1).astype(np.float32)     # foto
    col = np.array(color_hex(e.get("color_borde")), np.float32)
    out = np.empty((oh, ow, 4), np.float32)
    out[..., :3] = rec.astype(np.float32) / 255.0 * a_int[..., None] + col * (a_ext - a_int)[..., None]
    out[..., 3] = a_ext
    return np.clip(out, 0, 1)
