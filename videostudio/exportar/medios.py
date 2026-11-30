# -*- coding: utf-8 -*-
"""Generación de los medios de la exportación: capas PNG (letterbox, viñeta), overlays a pantalla completa
(PNG fijo + .mov ProRes 4444 con alfa para las animaciones), flashes, fundidos, SFX en WAV y la LUT del look.

Los overlays replican la aritmética de `engine/final.py` (escala de punch/slam, fundidos de alfa, slide, posición
con truncado a par como hace `overlay` de ffmpeg sobre yuv420p), cuadro por cuadro de la SECUENCIA.
"""
from __future__ import annotations

import glob
import math
import os
import re
import shutil
import subprocess

import numpy as np
from PIL import Image

from videostudio.engine import ffmpeg as ff

from .modelo import Medio

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
EPS = 1e-9


# ====================================================================== sondeo de medios
_PROBES: dict = {}


def sondear(ruta: str, tipo: str | None = None) -> Medio:
    ruta = os.path.abspath(ruta)
    if ruta in _PROBES:
        return _PROBES[ruta]
    ext = os.path.splitext(ruta)[1].lower()
    if ext in (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"):
        with Image.open(ruta) as im:
            m = Medio(ruta=ruta, tipo="imagen", ancho=im.width, alto=im.height, tiene_video=True,
                      alfa=im.mode in ("RGBA", "LA", "P"))
        _PROBES[ruta] = m
        return m
    info = ff.probe(ruta)
    v = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), None)
    a = next((s for s in info.get("streams", []) if s.get("codec_type") == "audio"), None)
    dur = float(info.get("format", {}).get("duration") or 0)
    fps = 0.0
    if v is not None:
        r = v.get("avg_frame_rate") or v.get("r_frame_rate") or "0/1"
        try:
            n, d = r.split("/")
            fps = float(n) / float(d) if float(d) else 0.0
        except ValueError:
            fps = 0.0
    if v is not None and fps > 0 and str(v.get("nb_frames", "")).isdigit() and int(v["nb_frames"]) > 0:
        dur = int(v["nb_frames"]) / fps          # la duración del contenedor puede no ser exacta en cuadros
    alfa = bool(v and ("yuva" in (v.get("pix_fmt") or "") or v.get("pix_fmt") in ("argb", "rgba", "bgra")))
    m = Medio(ruta=ruta, tipo=tipo or ("video" if v is not None else "audio"),
              ancho=int(v.get("width", 0)) if v else 0, alto=int(v.get("height", 0)) if v else 0,
              fps=fps, dur_s=dur, tiene_video=v is not None, tiene_audio=a is not None,
              canales=int(a.get("channels", 0)) if a else 0, sr=int(a.get("sample_rate", 0)) if a else 0, alfa=alfa)
    _PROBES[ruta] = m
    return m


# ====================================================================== utilidades
def slug(s: str, n: int = 28) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()
    s = re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_")
    return (s[:n] or "x")


def encode_mov(frames, W: int, H: int, fps: int, out: str):
    """Codifica una lista/iterable de imágenes RGBA (PIL o ndarray HxWx4) como ProRes 4444 con alfa."""
    tmp = out + ".tmp.mov"
    cmd = [ff.FFMPEG, "-hide_banner", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}",
           "-r", str(fps), "-i", "-",
           "-vf", "scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_int",
           "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt", "yuva444p10le",
           "-alpha_bits", "16", "-vendor", "apl0", "-r", str(fps), tmp]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=_NO_WINDOW)
    try:
        for fr in frames:
            arr = np.asarray(fr, dtype=np.uint8)
            p.stdin.write(arr.tobytes())
        p.stdin.close()
    except BrokenPipeError:
        pass
    err = p.stderr.read().decode("utf-8", "replace")
    p.wait()
    if p.returncode != 0:
        raise ff.FFmpegError(f"no se pudo codificar {os.path.basename(out)}: {err[-400:]}")
    os.replace(tmp, out)


# ====================================================================== capas fijas
def png_letterbox(W, H, VH, pad_y, out):
    a = np.zeros((H, W, 4), np.uint8)
    a[..., 3] = 255
    a[pad_y:pad_y + VH, :, 3] = 0
    Image.fromarray(a, "RGBA").save(out, optimize=True)


def png_vineta(W, H, VW, VH, pad_y, angulo, out):
    """Viñeta: se aplica el mismo filtro `vignette` a un cuadro blanco (gris) del tamaño de la imagen y el
    factor resultante f(x,y) se guarda como negro con alfa 1-f (negro encima con alfa 1-f == multiplicar por f)."""
    tmp = out + ".gris.png"
    ff.run(["-f", "lavfi", "-i", f"color=white:s={VW}x{VH}:d=0.04", "-vf",
            f"format=gray,vignette=angle={angulo}:dither=0,format=gray", "-frames:v", "1", tmp], desc="viñeta")
    f = np.asarray(Image.open(tmp).convert("L"), dtype=np.float32) / 255.0
    os.remove(tmp)
    a = np.zeros((H, W, 4), np.uint8)
    # el vignette de ffmpeg multiplica Y (sin restar el negro 16) y la croma: en RGB eso es f*RGB - 18.6*(1-f).
    # Una capa negra solo puede escalar, así que se ajusta el factor para un gris medio (128): k = f - 18.6(1-f)/128
    k = np.clip(f - (255 * 16 / 219) * (1 - f) / 128.0, 0, 1)
    a[pad_y:pad_y + VH, :VW, 3] = np.clip(np.round((1.0 - k) * 255), 0, 255).astype(np.uint8)
    Image.fromarray(a, "RGBA").save(out, optimize=True)


def cube_look(look: dict, out: str, n: int = 33):
    """LUT .cube equivalente al `eq` del look (contraste, saturación, brillo) del plan: se pasa una rejilla de
    colores por el mismo filtro en YUV (BT.709, rango TV, como el video del motor) y se lee el resultado."""
    r = np.linspace(0, 1, n)
    # orden .cube: R varía más rápido, luego G, luego B
    B, G, R = np.meshgrid(r, r, r, indexing="ij")
    rgb = np.stack([R, G, B], axis=-1).reshape(n * n, n, 3)       # (n*n, n) px
    img = np.clip(np.round(rgb * 255), 0, 255).astype(np.uint8)
    src = out + ".in.png"
    dst = out + ".out.png"
    Image.fromarray(img, "RGB").save(src)

    def num(x):
        return f"{x:g}"
    eq = f"eq=contrast={num(look.get('contraste', 1))}:saturation={num(look.get('saturacion', 1))}:" \
         f"brightness={num(look.get('brillo', 0))}"
    ff.run(["-i", src, "-vf",
            f"scale=out_color_matrix=bt709:out_range=tv:flags=neighbor+accurate_rnd+full_chroma_int,format=yuv444p,"
            f"{eq},scale=in_color_matrix=bt709:in_range=tv:flags=neighbor+accurate_rnd+full_chroma_int,format=rgb24",
            "-frames:v", "1", dst], desc="LUT del look")
    o = np.asarray(Image.open(dst).convert("RGB"), dtype=np.float64) / 255.0
    # referencia: la identidad pasada por la misma ida y vuelta sin eq (quita el error de cuantización)
    os.remove(src)
    os.remove(dst)
    o = o.reshape(n * n * n, 3)
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# Dev-eyes Studio: look del plan (eq de ffmpeg) como LUT 3D\n")
        fh.write(f"# {eq}\n")
        fh.write('TITLE "look_plan"\n')
        fh.write(f"LUT_3D_SIZE {n}\n")
        fh.write("DOMAIN_MIN 0.0 0.0 0.0\nDOMAIN_MAX 1.0 1.0 1.0\n")
        for v in o:
            fh.write(f"{v[0]:.6f} {v[1]:.6f} {v[2]:.6f}\n")


def leer_cube(ruta: str):
    n, vals = None, []
    with open(ruta, encoding="utf-8") as fh:
        for ln in fh:
            ln = ln.strip()
            if not ln or ln.startswith("#"):
                continue
            if ln.upper().startswith("LUT_3D_SIZE"):
                n = int(ln.split()[1])
                continue
            if ln[0].isalpha():
                continue
            vals.append([float(x) for x in ln.split()[:3]])
    lut = np.array(vals, np.float32).reshape(n, n, n, 3)   # [b][g][r]
    return lut


def aplicar_cube(img: np.ndarray, lut: np.ndarray) -> np.ndarray:
    """Aplica una LUT (leer_cube) a un arreglo RGB uint8 con interpolación trilineal."""
    n = lut.shape[0]
    x = img.astype(np.float32) / 255.0 * (n - 1)
    i0 = np.clip(np.floor(x).astype(int), 0, n - 2)
    f = x - i0
    r0, g0, b0 = i0[..., 0], i0[..., 1], i0[..., 2]
    fr, fg, fb = f[..., 0:1], f[..., 1:2], f[..., 2:3]
    out = 0
    for db in (0, 1):
        for dg in (0, 1):
            for dr in (0, 1):
                w = (fr if dr else 1 - fr) * (fg if dg else 1 - fg) * (fb if db else 1 - fb)
                out = out + w * lut[b0 + db, g0 + dg, r0 + dr]
    return np.clip(np.round(out * 255), 0, 255).astype(np.uint8)


# ====================================================================== SFX
def wav_sfx(tipo: str, out: str):
    """Mismo sintetizador que engine/audio.py (aevalsrc determinista), a volumen 1: el volumen va en el clip."""
    from videostudio.engine.audio import SFX_EXPR
    expr, d, filt = SFX_EXPR[tipo]
    ff.run(["-f", "lavfi", "-i", f"aevalsrc='{expr}':s=48000:d={d}", "-af",
            f"{filt},aformat=sample_rates=48000:channel_layouts=stereo", "-c:a", "pcm_s16le", out], desc=f"sfx {tipo}")
    return d


# ====================================================================== overlays
def _rhu(x: float) -> int:
    """Redondeo hacia arriba en .5 (con tolerancia de coma flotante)."""
    return int(math.floor(x + 0.5 + 1e-9))


class Overlay:
    """Anima un overlay del plan en cuadros de la secuencia, igual que engine/final.py."""

    def __init__(self, ov, png: str, W: int, H: int, fps: int, total_frames: int, x_linea: float | None):
        self.ov, self.W, self.H, self.fps = ov, W, H, fps
        self.anim = ov.anim
        self.T0, self.T1 = ov.t_in, ov.t_out
        self.dur = self.T1 - self.T0
        self.secuencia = "%" in os.path.basename(png)
        if self.secuencia:
            carpeta = os.path.dirname(png)
            self.cuadros_seq = sorted(glob.glob(os.path.join(carpeta, "f_*.png")))
            if not self.cuadros_seq:
                raise FileNotFoundError(f"secuencia vacía: {png}")
            self.base = None
        else:
            self.base = Image.open(png).convert("RGBA")
            self.base.load()
        self.x_linea = x_linea
        # cuadros de la secuencia: -loop 1 -framerate fps -t dur => N cuadros con pts k/fps
        self.N = max(1, math.ceil(self.dur * fps - EPS))
        # la pasada final hace setpts=PTS-STARTPTS+T0/TB: el pts del cuadro k es trunc(T0/TB) + k (se trunca,
        # no se redondea), y overlay muestra ese cuadro en el cuadro de salida con el mismo pts.
        self.base_m = int(math.floor(self.T0 / (1.0 / fps) + 1e-6))
        self.m0 = max(0, self.base_m)
        self.m1 = max(self.m0, min(total_frames, self.base_m + self.N))
        a = self.anim
        self.fin_d = 0.12 if a != "fade" else 0.35
        self.fi_d = 0.06 if a in ("punch", "slam") else 0.35

    def k(self, m: int) -> int:
        return m - self.base_m

    def _img(self, k: int) -> Image.Image:
        if self.base is not None:
            return self.base
        p = self.cuadros_seq[k % len(self.cuadros_seq)]
        im = Image.open(p).convert("RGBA")
        im.load()
        return im

    def estado(self, m: int):
        """(escala_w_factor, alfa_factor, dx_slide, k) del cuadro m de la secuencia."""
        k = self.k(m)
        t = k / self.fps
        a = self.anim
        fw = 1.0
        if a == "punch":
            fw = 1 + 0.45 * max(0.0, 1 - t / 0.14) ** 2
        elif a == "slam":
            fw = 1 + 1.1 * max(0.0, 1 - t / 0.18) ** 3
        al = 1.0
        if a != "ninguna":
            # el filtro fade de ffmpeg trabaja por cuadros: inicio = redondeo(st*fps), largo = redondeo(d*fps)
            fps = self.fps
            n_in = max(1, _rhu(self.fi_d * fps))
            al *= min(1.0, max(0.0, k / n_in))
            st = max(0.0, self.dur - self.fin_d)
            s0, n_out = _rhu(st * fps), max(1, _rhu(self.fin_d * fps))
            al *= min(1.0, max(0.0, 1 - (k - s0) / n_out))
        dx = 0.0
        if a == "slide":
            tm = m / self.fps
            dx = round(700 * self.W / 1920, 3) * max(0.0, 1 - (tm - self.T0) / 0.25) ** 3
        return fw, al, dx, k

    def es_fijo(self, m: int) -> bool:
        if self.secuencia:
            return False
        fw, al, dx, _ = self.estado(m)
        return abs(fw - 1) < 1e-9 and al >= 1 - 1e-9 and abs(dx) < 1e-9

    def cuadro(self, m: int) -> Image.Image:
        fw, al, dx, k = self.estado(m)
        im = self._img(k)
        iw, ih = im.size
        if abs(fw - 1) > 1e-9:
            w = int(iw * fw)
            h = max(1, int(round(w * ih / iw)))
            im = im.resize((w, h), Image.BICUBIC)
        w, h = im.size
        if al < 1 - 1e-9:
            arr = np.array(im)
            arr[..., 3] = np.round(arr[..., 3].astype(np.float32) * al).astype(np.uint8)
            im = Image.fromarray(arr, "RGBA")
        ov, W = self.ov, self.W
        if self.anim == "slide":
            x = (W - w) / 2 + dx
        elif self.x_linea is not None:
            x = self.x_linea - w / 2
        elif ov.x is not None:
            x = ov.x - w / 2
        elif ov.alinear == "derecha":
            x = W - w - ov.margen
        elif ov.alinear == "izquierda":
            x = ov.margen
        else:
            x = (W - w) / 2
        y = ov.y - h / 2
        xi, yi = int(x) & ~1, int(y) & ~1          # overlay de ffmpeg sobre yuv420p
        lienzo = Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0))
        # pegado con recorte a los bordes
        x0, y0 = max(0, xi), max(0, yi)
        x1, y1 = min(self.W, xi + w), min(self.H, yi + h)
        if x1 > x0 and y1 > y0:
            recorte = im.crop((x0 - xi, y0 - yi, x1 - xi, y1 - yi))
            lienzo.paste(recorte, (x0, y0))
        return lienzo

    def segmentos(self) -> list:
        """[(m_a, m_b, 'fijo'|'anim')] que cubren [m0, m1)."""
        if self.m1 <= self.m0:
            return []
        fijos = [self.es_fijo(m) for m in range(self.m0, self.m1)]
        if not any(fijos):
            return [(self.m0, self.m1, "anim")]
        i0 = fijos.index(True)
        i1 = len(fijos) - fijos[::-1].index(True)
        if not all(fijos[i0:i1]) or (i1 - i0) < 3:
            return [(self.m0, self.m1, "anim")]
        out = []
        if i0 > 0:
            out.append((self.m0, self.m0 + i0, "anim"))
        out.append((self.m0 + i0, self.m0 + i1, "fijo"))
        if i1 < len(fijos):
            out.append((self.m0 + i1, self.m1, "anim"))
        return out


def flashes_agrupados(flashes: list, fps: int, total: int) -> list:
    """[(m_a, m_b, [alfa por cuadro])] de los destellos (suma y recorte a 1 como el brillo del motor)."""
    alfa = {}
    for T, s, d in flashes:
        m = max(0, math.ceil(T * fps - EPS))
        while m < total:
            t = m / fps
            v = s * max(0.0, 1 - (t - T) / d) if t >= T else 0.0
            if v <= 1e-4:
                break
            alfa[m] = alfa.get(m, 0.0) + v
            m += 1
    grupos = []
    for m in sorted(alfa):
        if grupos and m == grupos[-1][1]:
            grupos[-1][1] = m + 1
            grupos[-1][2].append(min(1.0, alfa[m]))
        else:
            grupos.append([m, m + 1, [min(1.0, alfa[m])]])
    return [tuple(g) for g in grupos]


def mov_color(color: tuple, alfas: list, W: int, H: int, fps: int, out: str, zona: tuple | None = None):
    """Clip de color liso con alfa por cuadro (flashes y fundidos). zona = (x, y, w, h) o toda la pantalla."""
    x, y, w, h = zona or (0, 0, W, H)

    def gen():
        for a in alfas:
            arr = np.zeros((H, W, 4), np.uint8)
            arr[y:y + h, x:x + w, :3] = color
            arr[y:y + h, x:x + w, 3] = int(round(max(0.0, min(1.0, a)) * 255))
            yield arr
    encode_mov(gen(), W, H, fps, out)


def copiar(src: str, dst: str) -> str:
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if os.path.exists(dst) and os.path.getsize(dst) == os.path.getsize(src):
        return dst
    try:
        if os.path.exists(dst):
            os.remove(dst)
        os.link(src, dst)          # enlace duro si se puede (misma unidad): instantáneo y sin duplicar espacio
    except OSError:
        shutil.copy2(src, dst)
    return dst
