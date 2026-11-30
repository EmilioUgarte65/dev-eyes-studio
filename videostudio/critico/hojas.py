# -*- coding: utf-8 -*-
"""Hojas de contacto, tiras alrededor de cada cue y la «lámina» que mira la crítica visual (una sola imagen chica:
referencias aprobadas + hoja del video + tiras de los momentos clave, ~900-1300 tokens de imagen).

    from videostudio.critico import hojas
    hojas.tira("preview.mp4", 3.2, "ia/revision/ronda_1/tira_c_gancho.jpg", etiqueta="c_gancho")
    hojas.lamina("preview.mp4", [(3.2, "c_gancho"), (12.4, "texto_sobre_cara")], "ia/revision/ronda_1/critica.jpg")
"""
from __future__ import annotations

import glob
import os
import re

DIR_REFERENCIAS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                               "docs", "aprendizajes", "referencias")
ANCHO_LAMINA = 600         # ~600x1000 px ≈ 800 tokens de imagen
AMARILLO, FONDO, GRIS = (255, 214, 0), (24, 24, 28), (200, 200, 205)


def _fuente(tam: int):
    from videostudio.engine.qa import _fuente as f
    return f(tam)


def nombre_seguro(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", str(s))[:40] or "x"


def _guardar(im, ruta: str, calidad: int = 78) -> str:
    os.makedirs(os.path.dirname(os.path.abspath(ruta)), exist_ok=True)
    tmp = ruta + f".tmp{os.getpid()}.jpg"
    im.save(tmp, "JPEG", quality=calidad, optimize=True)
    os.replace(tmp, ruta)
    return ruta


_MEMO: dict = {}     # (ruta, tamaño, fecha) -> {"ancho": px, "cuadros": {índice: PIL}}: una decodificación por revisión


def _clave(ruta: str):
    st = os.stat(ruta)
    return (os.path.abspath(ruta), st.st_size, st.st_mtime_ns)


def precargar(ruta: str, tiempos, ancho: int) -> None:
    """Decodifica de una vez (a `ancho` px) los cuadros de `tiempos`; hoja, tiras y lámina los reusan."""
    _cuadros(ruta, tiempos, ancho)


def limpiar(ruta: str | None = None) -> None:
    """Suelta los cuadros memorizados (de `ruta` o todos)."""
    for k in [k for k in _MEMO if ruta is None or k[0] == os.path.abspath(ruta)]:
        _MEMO.pop(k, None)


def _cuadros(ruta: str, tiempos, ancho: int) -> dict:
    """{t: imagen PIL de `ancho` px} de los cuadros más cercanos a cada t. Lo que ya se decodificó a ese ancho o más
    se reusa (achicado); lo que falta se decodifica en UNA pasada."""
    from PIL import Image
    from videostudio.engine import qa
    from .medir import info_video
    inf = info_video(ruta)
    ultimo = max(0, inf["n"] - 1)
    idx = {t: min(ultimo, max(0, int(round(t * inf["fps"])))) for t in tiempos}
    clave = _clave(ruta)
    memo = _MEMO.get(clave)
    if memo is None or memo["ancho"] < ancho:
        _MEMO.clear()                      # solo se memoriza el video que se está revisando
        memo = _MEMO[clave] = {"ancho": ancho, "cuadros": {}}
    faltan = sorted({i for i in idx.values() if i not in memo["cuadros"]})
    if faltan:
        w, h = qa._tam_mini(inf["W"], inf["H"], memo["ancho"])
        for i in range(0, len(faltan), 120):         # la expresión select no crece sin límite
            for n, arr in qa._cuadros(ruta, faltan[i:i + 120], w, h, fps=inf["fps"]):
                memo["cuadros"][n] = Image.fromarray(arr)
    w, h = qa._tam_mini(inf["W"], inf["H"], ancho)
    out = {}
    for t, i in idx.items():
        im = memo["cuadros"].get(i)
        if im is not None:
            out[t] = im if im.size == (w, h) else im.resize((w, h), Image.LANCZOS)
    return out


def tiempos_hoja(ruta: str, n: int = 12) -> list[float]:
    """Los tiempos de la hoja de contacto (cuadro 0 … último cuadro, repartidos por igual)."""
    from .medir import info_video
    inf = info_video(ruta)
    total = max(1, inf["n"])
    return [i / inf["fps"] for i in sorted({int(round(k * (total - 1) / (n - 1))) for k in range(n)})]


def hoja(ruta: str, salida: str, n: int = 12) -> str:
    """Hoja de contacto igual a `engine.qa.hoja_contacto` (INICIO = cuadro 0, FIN = último, tiempo en amarillo),
    pero con los cuadros ya decodificados de la revisión."""
    from PIL import Image, ImageDraw
    from .medir import info_video
    inf = info_video(ruta)
    vertical = inf["H"] > inf["W"]
    ancho, cols = (160, 6) if vertical else (240, 4)
    ts = tiempos_hoja(ruta, n)
    cs = _cuadros(ruta, ts, ancho)
    if not cs:
        raise ValueError("no se pudieron leer cuadros para la hoja")
    w, h = next(iter(cs.values())).size
    cols = min(cols, len(ts))
    filas = -(-len(ts) // cols)
    im = Image.new("RGB", (cols * w + (cols + 1) * 4, filas * h + (filas + 1) * 4), FONDO)
    d = ImageDraw.Draw(im)
    f = _fuente(max(11, ancho // 13))
    for k, t in enumerate(ts):
        c = cs.get(t)
        if c is None:
            continue
        x, y = 4 + (k % cols) * (w + 4), 4 + (k // cols) * (h + 4)
        im.paste(c, (x, y))
        eti = f"{t:.2f} s"
        eti = ("INICIO " + eti) if k == 0 else ("FIN " + eti) if k == len(ts) - 1 else eti
        caja = d.textbbox((x + 4, y + 3), eti, font=f)
        d.rectangle((caja[0] - 3, caja[1] - 2, caja[2] + 3, caja[3] + 2), fill=(0, 0, 0))
        d.text((x + 4, y + 3), eti, font=f, fill=AMARILLO)
    return _guardar(im, salida, calidad=80)


def tira(ruta: str, t: float, salida: str, *, n: int = 5, paso: float = 0.2, ancho: int = 150,
         etiqueta: str = "") -> str:
    """`n` cuadros alrededor de `t` (t − 2·paso … t + 2·paso) en fila, con su tiempo; el central marcado."""
    from PIL import Image, ImageDraw
    ts = [round(max(0.0, t + (k - n // 2) * paso), 3) for k in range(n)]
    cs = _cuadros(ruta, ts, ancho)
    if not cs:
        raise ValueError("no se pudieron leer cuadros para la tira")
    w, h = next(iter(cs.values())).size
    alto_eti = 22
    im = Image.new("RGB", (n * (w + 4) + 4, h + 8 + alto_eti), FONDO)
    d = ImageDraw.Draw(im)
    f = _fuente(13)
    d.text((6, 4), f"{etiqueta}  t={t:.2f} s"[:70], font=f, fill=AMARILLO)
    for k, tt in enumerate(ts):
        c = cs.get(tt)
        if c is None:
            continue
        x, y = 4 + k * (w + 4), alto_eti + 4
        im.paste(c, (x, y))
        if k == n // 2:
            d.rectangle((x - 2, y - 2, x + w + 1, y + h + 1), outline=AMARILLO, width=2)
        d.text((x + 3, y + h - 16), f"{tt:.2f}", font=_fuente(11), fill=(255, 255, 255))
    return _guardar(im, salida)


def _fila_referencias(ancho_total: int):
    """Las referencias aprobadas (docs/aprendizajes/referencias/*.png) en una fila chica."""
    from PIL import Image
    rutas = sorted(glob.glob(os.path.join(DIR_REFERENCIAS, "*.png")))[:6]
    if not rutas:
        return None
    n = len(rutas)
    w = (ancho_total - 4 * (n + 1)) // n
    ims = []
    for r in rutas:
        with Image.open(r) as im:
            im = im.convert("RGB")
            ims.append(im.resize((w, max(2, int(im.height * w / im.width))), Image.LANCZOS))
    h = max(i.height for i in ims)
    fila = Image.new("RGB", (ancho_total, h + 8), FONDO)
    for k, i in enumerate(ims):
        fila.paste(i, (4 + k * (w + 4), 4))
    return fila


def lamina(ruta: str, momentos: list[tuple], salida: str, *, n_hoja: int = 12, referencias: bool = True) -> str:
    """Una imagen para la crítica: REFERENCIAS (look aprobado) / HOJA (n_hoja cuadros de principio a fin) /
    MOMENTOS (tiras de 5 cuadros de los `momentos` [(t, etiqueta)], máx. 2). Ancho 600 px."""
    from PIL import Image, ImageDraw
    from .medir import info_video
    inf = info_video(ruta)
    dur = max(0.04, inf["dur"] - 1.0 / max(1.0, inf["fps"]))
    vertical = inf["H"] > inf["W"]
    cols = 6 if vertical else 4
    wc = (ANCHO_LAMINA - 4 * (cols + 1)) // cols
    ts_hoja = [round(dur * k / (n_hoja - 1), 3) for k in range(n_hoja)]
    momentos = [(float(t), str(e)) for t, e in momentos][:2]
    wt = (ANCHO_LAMINA - 4 * 6) // 5
    ts_tiras = [round(max(0.0, min(dur, t + (k - 2) * 0.2)), 3) for t, _ in momentos for k in range(5)]
    cs_hoja = _cuadros(ruta, ts_hoja, wc)
    cs_tira = _cuadros(ruta, ts_tiras, wt) if ts_tiras else {}
    f, fc = _fuente(14), _fuente(11)
    bloques = []

    def titulo(texto):
        b = Image.new("RGB", (ANCHO_LAMINA, 20), FONDO)
        ImageDraw.Draw(b).text((6, 2), texto, font=f, fill=GRIS)
        return b
    if referencias:
        fila = _fila_referencias(ANCHO_LAMINA)
        if fila is not None:
            bloques += [titulo("REFERENCIA: look aprobado por el usuario (no es este video)"), fila]
    if cs_hoja:
        w, h = next(iter(cs_hoja.values())).size
        filas = -(-len(ts_hoja) // cols)
        hoja = Image.new("RGB", (ANCHO_LAMINA, filas * (h + 4) + 4), FONDO)
        d = ImageDraw.Draw(hoja)
        for k, t in enumerate(ts_hoja):
            c = cs_hoja.get(t)
            if c is None:
                continue
            x, y = 4 + (k % cols) * (w + 4), 4 + (k // cols) * (h + 4)
            hoja.paste(c, (x, y))
            caja = d.textbbox((x + 3, y + 2), f"{t:.1f}s", font=fc)
            d.rectangle((caja[0] - 2, caja[1] - 1, caja[2] + 2, caja[3] + 1), fill=(0, 0, 0))
            d.text((x + 3, y + 2), f"{t:.1f}s", font=fc, fill=AMARILLO)
        bloques += [titulo(f"ESTE VIDEO: {len(ts_hoja)} cuadros de 0 a {dur:.1f} s"), hoja]
    for i, (t, eti) in enumerate(momentos):
        cs = [cs_tira.get(ts_tiras[i * 5 + k]) for k in range(5)]
        cs = [c for c in cs if c is not None]
        if not cs:
            continue
        w, h = cs[0].size
        fila = Image.new("RGB", (ANCHO_LAMINA, h + 8), FONDO)
        d = ImageDraw.Draw(fila)
        for k, c in enumerate(cs):
            x = 4 + k * (w + 4)
            fila.paste(c, (x, 4))
            if k == 2:
                d.rectangle((x - 2, 2, x + w + 1, h + 5), outline=AMARILLO, width=2)
        bloques += [titulo(f"MOMENTO {i + 1}: {eti} (t={t:.2f} s, ±0.4 s)"[:90]), fila]
    if not bloques:
        raise ValueError("no hay cuadros para la lámina")
    alto = sum(b.height for b in bloques)
    im = Image.new("RGB", (ANCHO_LAMINA, alto), FONDO)
    y = 0
    for b in bloques:
        im.paste(b, (0, y))
        y += b.height
    return _guardar(im, salida, calidad=74)


def tokens_imagen(ruta: str) -> int:
    """Tokens aproximados de una imagen para Claude: ancho × alto / 750 (con tope de 1.15 MP)."""
    from PIL import Image
    with Image.open(ruta) as im:
        w, h = im.size
    return int(min(w * h, 1_150_000) / 750)
