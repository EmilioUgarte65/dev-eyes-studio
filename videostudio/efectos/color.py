# -*- coding: utf-8 -*-
"""G) COLOR: LUTs .cube generadas con numpy (33³) y aplicadas con lut3d, con intensidad; duotono y
posterizado. Las LUT base viven en assets/efectos/luts/; las de intensidad parcial se generan en la caché."""
from __future__ import annotations

import os

import numpy as np

from . import bloques as B
from .nucleo import sufijo_tmp, VERSION, ASSETS, Param, efecto, hash_corto, hex_rgb, n, ruta_ff

TAM = 33
DIR_LUTS = os.path.join(ASSETS, "luts")

# Paleta NES (2C02) sin los duplicados de negro: base del look "retro_8bit"
NES = ["#7C7C7C", "#0000FC", "#0000BC", "#4428BC", "#940084", "#A80020", "#A81000", "#881400", "#503000",
       "#007800", "#006800", "#005800", "#004058", "#000000", "#BCBCBC", "#0078F8", "#0058F8", "#6844FC",
       "#D800CC", "#E40058", "#F83800", "#E45C10", "#AC7C00", "#00B800", "#00A800", "#00A844", "#008888",
       "#F8F8F8", "#3CBCFC", "#6888FC", "#9878F8", "#F878F8", "#F85898", "#F87858", "#FCA044", "#F8B800",
       "#B8F818", "#58D854", "#58F898", "#00E8D8", "#787878", "#FCFCFC", "#A4E4FC", "#B8B8F8", "#D8B8F8",
       "#F8B8F8", "#F8A4C0", "#F0D0B0", "#FCE0A8", "#F8D878", "#D8F878", "#B8F8B8", "#B8F8D8", "#00FCFC",
       "#D8D8D8"]


def _grid():
    v = np.linspace(0, 1, TAM, dtype=np.float64)
    b, g, r = np.meshgrid(v, v, v, indexing="ij")    # r varía más rápido (orden .cube)
    return np.stack([r, g, b], axis=-1)


def _lum(c):
    return c[..., 0] * 0.2126 + c[..., 1] * 0.7152 + c[..., 2] * 0.0722


def _sat(c, s):
    L = _lum(c)[..., None]
    return L + (c - L) * s


def _curva_s(x, k):
    """Contraste en S alrededor de 0.5 (k=0 nada, 1 fuerte)."""
    s = x * x * (3 - 2 * x)
    return x + (s - x) * k


def _tinte(c, sombras, luces, fuerza=1.0):
    L = _lum(c)[..., None]
    return c + np.array(sombras) * (1 - L) ** 2 * fuerza + np.array(luces) * L ** 2 * fuerza


def lut_teal_orange(c):
    c = _curva_s(c, 0.35)
    calido = np.clip((c[..., 0] - c[..., 2]) * 2.0, -1, 1)[..., None]
    L = _lum(c)[..., None]
    naranja, teal = np.array([1.0, 0.62, 0.32]), np.array([0.05, 0.52, 0.58])
    objetivo = np.where(calido > 0, naranja, teal) * (0.35 + 0.9 * L)
    c = c + (objetivo - c) * 0.22 * np.abs(calido)
    c = _tinte(c, [-0.02, 0.03, 0.06], [0.05, 0.015, -0.04])
    return _sat(c, 1.12)


def lut_neon(c):
    c = _curva_s(c, 0.3)
    c = _tinte(c, [0.05, -0.01, 0.10], [-0.02, 0.04, 0.06])
    mx = c.max(axis=-1, keepdims=True)
    vmin = c.min(axis=-1, keepdims=True)
    vib = 1 + 0.35 * (1 - (mx - vmin))      # vibrance: satura más lo poco saturado
    c = _sat(c, 1.15 * vib)
    return c


def lut_retro(c):
    pal = np.array([hex_rgb(h) for h in NES], dtype=np.float64) / 255
    x = _sat(_curva_s(c, 0.15), 1.1)
    peso = np.array([0.30, 0.59, 0.11]) * 3
    d = (((x[..., None, :] - pal[None, None, None, :, :]) ** 2) * peso).sum(-1)
    return pal[np.argmin(d, axis=-1)]


def lut_epico(c):
    c = c * 0.92
    c = np.clip(c - 0.025, 0, 1) / 0.975
    c = _curva_s(c, 0.55)
    c = _tinte(c, [-0.03, 0.01, 0.06], [0.05, 0.02, -0.03])
    return _sat(c, 0.82)


def lut_atardecer(c):
    c = c * np.array([1.08, 1.0, 0.86])
    c = _tinte(c, [0.06, -0.01, 0.07], [0.07, 0.02, -0.05])
    c = _curva_s(c, 0.2)
    return _sat(c, 1.15)


def lut_noche(c):
    c = c * 0.88 * np.array([0.84, 0.97, 1.14])
    c = _tinte(c, [-0.01, 0.01, 0.05], [-0.04, 0.03, 0.06])
    c = _curva_s(c, 0.3)
    return _sat(c, 0.72)


def lut_blanqueado(c):
    L = _lum(c)[..., None]
    x = _sat(c, 0.45)
    ov = np.where(L < 0.5, 2 * x * L, 1 - 2 * (1 - x) * (1 - L))
    return _curva_s(0.4 * x + 0.6 * ov, 0.25)


def lut_vhs(c):
    c = 0.07 + c * 0.86
    c = _sat(c, 0.78)
    return _tinte(c, [-0.01, 0.04, 0.0], [0.05, -0.02, 0.04])


LUTS = {
    "cine_teal_orange": (lut_teal_orange, "Cine: sombras verde azulado, pieles y luces naranjas", "tetrahedral"),
    "neon_gamer": (lut_neon, "Neón gamer: saturado, negros morados, luces cian", "tetrahedral"),
    "retro_8bit": (lut_retro, "Retro 8-bit: colores cuantizados a la paleta NES", "nearest"),
    "epico_oscuro": (lut_epico, "Épico oscuro: contraste duro, frío en sombras, poco color", "tetrahedral"),
    "atardecer": (lut_atardecer, "Cálido atardecer: naranjas y rosas, sombras moradas", "tetrahedral"),
    "noche_fria": (lut_noche, "Frío noche: azul, oscuro y desaturado", "tetrahedral"),
    "blanqueado": (lut_blanqueado, "Bleach bypass: plata, contraste alto y poco color", "tetrahedral"),
    "vhs_desvaido": (lut_vhs, "VHS desvaído: negros levantados y color lavado", "tetrahedral"),
}


def escribir_cube(ruta: str, c: np.ndarray, titulo: str = ""):
    c = np.clip(c, 0, 1).reshape(-1, 3)
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    tmp = ruta + sufijo_tmp()
    with open(tmp, "w", encoding="ascii") as fh:
        fh.write(f"TITLE \"{titulo}\"\nLUT_3D_SIZE {TAM}\nDOMAIN_MIN 0 0 0\nDOMAIN_MAX 1 1 1\n")
        fh.write("\n".join(f"{r:.5f} {g:.5f} {b:.5f}" for r, g, b in c))
        fh.write("\n")
    os.replace(tmp, ruta)


def ruta_lut(nombre: str) -> str:
    return os.path.join(DIR_LUTS, f"{nombre}.cube")


def generar_lut(nombre: str, ruta: str | None = None, intensidad: float = 1.0):
    fn = LUTS[nombre][0]
    g = _grid()
    c = fn(g)
    if intensidad < 1:
        c = g + (np.clip(c, 0, 1) - g) * intensidad
    escribir_cube(ruta or ruta_lut(nombre), c, f"Dev-eyes {nombre} {intensidad:g}")


def generar_todas():
    for k in LUTS:
        generar_lut(k)


def _lut_para(comp, nombre: str, intensidad: float) -> str:
    if intensidad >= 0.999:
        r = ruta_lut(nombre)
        if not os.path.exists(r):
            comp.archivo_generado(r, lambda r=r: generar_lut(nombre, r))
        return r
    r = os.path.join(comp.ctx.cache_dir, "efectos", "luts", f"{nombre}_{int(round(intensidad * 100))}_{VERSION}.cube")
    comp.archivo_generado(r, lambda r=r: generar_lut(nombre, r, intensidad))
    return r


def _en(i, ctx):
    if i.a <= 1e-3 and i.b >= ctx.dur - 1e-3:
        return ""
    return B.en(f"between(t,{n(i.a)},{n(i.b)})")


@efecto("lut", "color", "Gradación con LUT 3D: " + ", ".join(LUTS) + ".", costo="medio", alias=("gradacion",),
        ejemplo={"efecto": "lut", "nombre": "cine_teal_orange", "intensidad": 0.8},
        nombre=Param("cine_teal_orange", "LUT", "enum", tuple(LUTS)),
        intensidad=Param(1.0, "Mezcla con el original (0..1)", minimo=0, maximo=1),
        archivo=Param("", "Archivo .cube propio (p. ej. el LUT del kit de marca); si se da, manda sobre 'nombre'",
                      "str"))
def lut(i, ctx, comp):
    if i["intensidad"] <= 0:
        return
    arch = str(i["archivo"] or "").strip()
    if arch:   # LUT propio (.cube del kit de marca o del usuario)
        r0 = os.path.normpath(os.path.expandvars(os.path.expanduser(arch)))
        if not os.path.isabs(r0):
            r0 = os.path.join(getattr(ctx, "base_dir", "") or os.getcwd(), r0)
        if not os.path.isfile(r0):
            raise ValueError(f"efecto lut: no encuentro el archivo {arch}")
        st = os.stat(r0)
        r = r0
        if i["intensidad"] < 0.999:   # mezcla con la identidad, en la caché
            r = os.path.join(ctx.cache_dir, "efectos", "luts",
                             "propio_" + hash_corto(r0, st.st_size, st.st_mtime_ns, i["intensidad"]) + ".cube")

            def gen(r=r, r0=r0, it=i["intensidad"]):
                from videostudio.exportar.medios import leer_cube
                c = leer_cube(r0)                      # [b][g][r], r varía más rápido (orden .cube)
                m = c.shape[0]
                v = np.linspace(0, 1, m)
                bb, gg, rr = np.meshgrid(v, v, v, indexing="ij")
                g = np.stack([rr, gg, bb], axis=-1)
                x = np.clip(g + (np.clip(c, 0, 1) - g) * it, 0, 1).reshape(-1, 3)
                os.makedirs(os.path.dirname(r), exist_ok=True)
                with open(r + ".tmp", "w", encoding="ascii") as fh:
                    fh.write(f"TITLE \"Dev-eyes propio {it:g}\"\nLUT_3D_SIZE {m}\nDOMAIN_MIN 0 0 0\nDOMAIN_MAX 1 1 1\n")
                    fh.write("\n".join(f"{a:.5f} {b_:.5f} {c_:.5f}" for a, b_, c_ in x) + "\n")
                os.replace(r + ".tmp", r)
            comp.archivo_generado(r, gen)
        comp.claves.append(["lut_archivo", r0, st.st_size, st.st_mtime_ns, i["intensidad"]])
        comp.add_post(B.O_COLOR, f"format=gbrp,lut3d=file={ruta_ff(r)}:interp=tetrahedral{_en(i, ctx)},format=yuv420p")
        return
    r = _lut_para(comp, i["nombre"], i["intensidad"])
    comp.claves.append(["lut", i["nombre"], i["intensidad"]])
    interp = LUTS[i["nombre"]][2]
    comp.add_post(B.O_COLOR, f"format=gbrp,lut3d=file={ruta_ff(r)}:interp={interp}{_en(i, ctx)},format=yuv420p")


@efecto("duotono", "color", "Duotono / neón: la imagen en dos colores (sombras y luces).", costo="medio",
        alias=("duotone",),
        ejemplo={"efecto": "duotono", "sombras": "#1A0033", "luces": "#00F0FF"},
        sombras=Param("#1A0B3D", "Color de las sombras", "color"),
        luces=Param("#FF3EA5", "Color de las luces", "color"),
        contraste=Param(1.25, "Contraste previo", minimo=0.3, maximo=3),
        intensidad=Param(1.0, "Mezcla con el original", minimo=0, maximo=1))
def duotono(i, ctx, comp):
    a = np.array(hex_rgb(i["sombras"])) / 255
    b = np.array(hex_rgb(i["luces"])) / 255
    k, it = i["contraste"], i["intensidad"]
    ruta = os.path.join(ctx.cache_dir, "efectos", "luts", "duo_" + hash_corto(i["sombras"], i["luces"], k, it) + ".cube")

    def gen(ruta=ruta):
        g = _grid()
        L = np.clip((_lum(g) - 0.5) * k + 0.5, 0, 1)[..., None]
        L = L * L * (3 - 2 * L)
        c = a + (b - a) * L
        escribir_cube(ruta, g + (c - g) * it, "Dev-eyes duotono")
    comp.archivo_generado(ruta, gen)
    comp.add_post(B.O_COLOR, f"format=gbrp,lut3d=file={ruta_ff(ruta)}:interp=tetrahedral{_en(i, ctx)},format=yuv420p")


@efecto("posterizar", "color", "Posterizado: reduce los niveles de color (look de cartel / 8 bits).",
        ejemplo={"efecto": "posterizar", "niveles": 5},
        niveles=Param(5, "Niveles por canal", "int", minimo=2, maximo=32))
def posterizar(i, ctx, comp):
    q = 256 / int(i["niveles"])
    e = f"clip(floor(val/{n(q)})*{n(q)}+{n(q / 2)},0,255)"
    comp.add_post(B.O_COLOR, f"format=gbrp,lutrgb=r='{e}':g='{e}':b='{e}'{_en(i, ctx)},format=yuv420p")


@efecto("color_pop", "color", "Color pop: todo en blanco y negro excepto un tono (p. ej. el dorado de las monedas).",
        costo="medio", ejemplo={"efecto": "color_pop", "tono": 45},
        tono=Param(45.0, "Tono que se conserva en grados (0 rojo, 45 dorado, 120 verde, 210 azul)", minimo=0,
                   maximo=360),
        ancho=Param(30.0, "Tolerancia en grados", minimo=5, maximo=120))
def color_pop(i, ctx, comp):
    h, w = i["tono"], i["ancho"]
    ruta = os.path.join(ctx.cache_dir, "efectos", "luts", "pop_" + hash_corto(h, w) + ".cube")

    def gen(ruta=ruta):
        g = _grid()
        r, gg, b = g[..., 0], g[..., 1], g[..., 2]
        mx, vmin = g.max(-1), g.min(-1)
        d = np.where(mx - vmin < 1e-6, 1, mx - vmin)
        hue = np.where(mx == r, ((gg - b) / d) % 6, np.where(mx == gg, (b - r) / d + 2, (r - gg) / d + 4)) * 60
        dist = np.abs((hue - h + 180) % 360 - 180)
        keep = np.clip(1 - (dist - w / 2) / (w / 2), 0, 1) * np.clip((mx - vmin) * 4, 0, 1)
        L = _lum(g)[..., None]
        c = L + (g - L) * (keep[..., None] * 1.2)
        escribir_cube(ruta, c, "Dev-eyes color pop")
    comp.archivo_generado(ruta, gen)
    comp.add_post(B.O_COLOR, f"format=gbrp,lut3d=file={ruta_ff(ruta)}:interp=tetrahedral{_en(i, ctx)},format=yuv420p")
