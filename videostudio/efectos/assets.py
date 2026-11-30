# -*- coding: utf-8 -*-
"""Genera assets/efectos: LUTs .cube, texturas (scanlines, grano, viñeta, light leak, flare) y hojas de sprites
pixel art de las partículas (también sirven como overlay "imagen" en un plan)."""
from __future__ import annotations

import os

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from . import color
from .capas import CONFETI, PALETAS, textura_scanlines
from .nucleo import ASSETS


def _guardar(im: Image.Image, *partes) -> str:
    ruta = os.path.join(ASSETS, *partes)
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    im.save(ruta)
    return ruta


def _escalar(im: Image.Image, k: int) -> Image.Image:
    return im.resize((im.width * k, im.height * k), Image.NEAREST)


def sprites() -> list:
    out = []
    # chispas: 5 fases de vida (color de fuego) con estela
    hoja = Image.new("RGBA", (5 * 8, 8), (0, 0, 0, 0))
    for i, c in enumerate(PALETAS["fuego"]):
        d = ImageDraw.Draw(hoja)
        x = i * 8 + 4
        d.point((x, 4), fill=c + (255,))
        d.point((x - 1, 5), fill=c + (170,))
        d.point((x - 2, 6), fill=c + (90,))
    out.append(_guardar(_escalar(hoja, 8), "sprites", "chispas.png"))
    # estrellas: 4 tamaños de destello en cruz
    hoja = Image.new("RGBA", (4 * 11, 11), (0, 0, 0, 0))
    pal = PALETAS["oro"]
    for i, L in enumerate((1, 2, 3, 4)):
        d = ImageDraw.Draw(hoja)
        cx, cy = i * 11 + 5, 5
        d.point((cx, cy), fill=pal[0] + (255,))
        for k in range(1, L + 1):
            c = pal[min(k, len(pal) - 1)] + (int(255 * (1 - 0.18 * k)),)
            for dx, dy in ((k, 0), (-k, 0), (0, k), (0, -k)):
                d.point((cx + dx, cy + dy), fill=c)
        if L >= 2:
            for dx, dy in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
                d.point((cx + dx, cy + dy), fill=pal[2] + (150,))
    out.append(_guardar(_escalar(hoja, 8), "sprites", "estrellas.png"))
    # confeti: piezas en 3 fases de giro
    hoja = Image.new("RGBA", (len(CONFETI) * 4, 12), (0, 0, 0, 0))
    d = ImageDraw.Draw(hoja)
    for i, c in enumerate(CONFETI):
        d.rectangle((i * 4, 0, i * 4 + 1, 0), fill=c + (255,))
        d.point((i * 4, 4), fill=tuple(int(v * 0.7) for v in c) + (255,))
        d.rectangle((i * 4, 8, i * 4, 9), fill=c + (255,))
    out.append(_guardar(_escalar(hoja, 8), "sprites", "confeti.png"))
    # humo: bocanada tramada (Bayer 4x4) en 4 etapas
    bayer = (np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]) + 0.5) / 16
    W = 24
    hoja = np.zeros((W, 4 * W, 4), np.uint8)
    yy, xx = np.mgrid[0:W, 0:W]
    for i, (r, a) in enumerate(((4, 0.9), (6, 0.75), (8, 0.55), (10, 0.35))):
        d2 = ((xx - W / 2) ** 2 + (yy - W / 2) ** 2) / (r * r)
        dens = np.clip(1 - d2, 0, 1) * a
        on = dens > np.tile(bayer, (W // 4, W // 4)) * 0.9
        luz = (((xx - W / 2 + r * 0.35) ** 2 + (yy - W / 2 + r * 0.35) ** 2) / (r * r * 0.5)) < 1
        col = np.where(luz[..., None], [170, 170, 180], [120, 120, 130])
        hoja[:, i * W:(i + 1) * W, :3] = col
        hoja[:, i * W:(i + 1) * W, 3] = np.where(on, 220, 0)
    out.append(_guardar(_escalar(Image.fromarray(hoja, "RGBA"), 6), "sprites", "humo.png"))
    # polvo y gota de lluvia
    hoja = Image.new("RGBA", (12, 8), (0, 0, 0, 0))
    d = ImageDraw.Draw(hoja)
    d.point((1, 1), fill=(255, 233, 196, 200))
    d.rectangle((3, 1, 4, 2), fill=(255, 233, 196, 150))
    for j in range(6):
        d.point((8 + j // 3, 1 + j), fill=(191, 217, 255, 200 - 25 * j))
    out.append(_guardar(_escalar(hoja, 8), "sprites", "polvo_lluvia.png"))
    return out


def texturas() -> list:
    out = []
    for W, H in ((1920, 780), (1920, 1080), (1080, 1920)):
        r, gen = textura_scanlines(os.path.join(ASSETS, "_tmp"), W, H, 0.4, 4)
        gen()
        dst = os.path.join(ASSETS, "texturas", f"scanlines_{W}x{H}.png")
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        os.replace(r, dst)
        out.append(dst)
    # viñeta suave
    W, H = 1920, 1080
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    d = np.sqrt(((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2)
    a = np.clip((d - 0.55) / 0.9, 0, 1) ** 1.6 * 230
    v = np.zeros((H, W, 4), np.uint8)
    v[..., 3] = a.astype(np.uint8)
    out.append(_guardar(Image.fromarray(v, "RGBA"), "texturas", "vineta.png"))
    # light leak estático (para usar como imagen)
    w, h = 480, 270
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32) / np.array([h, w], np.float32).reshape(2, 1, 1)
    img = np.zeros((h, w, 3), np.float32)
    for (bx, by, r, c) in ((0.0, 0.3, 0.35, (255, 120, 30)), (0.15, 0.8, 0.25, (255, 60, 90)), (0.05, 0.05, 0.2, (255, 210, 120))):
        img += np.exp(-(((xx - bx) ** 2) * 0.6 + (yy - by) ** 2) / (r * r))[..., None] * np.array(c)
    im = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).resize((1920, 1080), Image.BICUBIC)
    out.append(_guardar(im, "texturas", "light_leak.png"))
    # grano (tileable)
    rng = np.random.default_rng(7)
    g = (128 + rng.normal(0, 28, (512, 512))).clip(0, 255).astype(np.uint8)
    out.append(_guardar(Image.fromarray(g, "L").filter(ImageFilter.GaussianBlur(0.6)), "texturas", "grano.png"))
    try:
        os.rmdir(os.path.join(ASSETS, "_tmp", "efectos", "texturas"))
        os.rmdir(os.path.join(ASSETS, "_tmp", "efectos"))
        os.rmdir(os.path.join(ASSETS, "_tmp"))
    except OSError:
        pass
    return out


def generar_assets() -> list:
    out = []
    color.generar_todas()
    out += [color.ruta_lut(k) for k in color.LUTS]
    out += texturas()
    out += sprites()
    return out
