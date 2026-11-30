# -*- coding: utf-8 -*-
"""Capas con alfa: lectura de `deveyes-capa/1` (FFV1 `bgra` en .mkv, ProRes 4444, secuencia o imagen PNG) y
composición premultiplicada.

Convención (contrato §3): en disco, alfa RECTO (el manifiesto dice `"alfa": "recto"`); en memoria entre módulos,
`float32` H×W×4 RGB PREMULTIPLICADO 0..1. Quien lee premultiplica: `leer` lo hace.

    from videostudio.cuadro import capas
    img = capas.leer("ia/capas/t1/capa.json", 12)          # float32 premultiplicado (H, W, 4) o None fuera de rango
    base = capas.componer(base_f32, img, modo="normal", opacidad=0.9)
    base_u8 = capas.componer_u8(base_u8, rgba_u8_recto, x=40, y=120, modo="pantalla")   # rápido, solo en la caja

Modos: normal (sobre), pantalla, agregar, multiplicar. Manifiesto mínimo: {"archivo": "capa.mkv", "W", "H", "fps",
"n"} (+ "t0", "dur", "cajas", "eventos", "alfa"). `archivo` relativo a la carpeta del manifiesto; también acepta
"x_%05d.png" (secuencia, n desde 0) o una imagen PNG fija.
"""
from __future__ import annotations

import json
import os
import subprocess

MODOS = ("normal", "pantalla", "agregar", "multiplicar")
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def cargar_manifiesto(manifiesto) -> dict:
    """dict del manifiesto con `_dir` (carpeta) y `_archivo` (ruta absoluta del medio)."""
    if isinstance(manifiesto, dict):
        m = dict(manifiesto)
        d = m.get("_dir") or m.get("carpeta") or ""
    else:
        p = str(manifiesto)
        if os.path.isdir(p):
            p = os.path.join(p, "capa.json")
        with open(p, encoding="utf-8") as fh:
            m = json.load(fh)
        d = os.path.dirname(os.path.abspath(p))
    arch = m.get("archivo") or m.get("imagen") or ""
    m["_dir"] = d
    m["_archivo"] = arch if os.path.isabs(arch) else os.path.join(d, arch)
    r = m.get("ruta")   # escenas (S1) devuelve también la ruta absoluta del .mkv
    if isinstance(r, str) and os.path.isabs(r) and (not os.path.exists(m["_archivo"]) or not arch):
        m["_archivo"] = r
    return m


def premultiplicar(rgba_u8):
    """RGBA uint8 alfa recto → float32 premultiplicado 0..1."""
    import numpy as np
    f = rgba_u8.astype(np.float32) * (1.0 / 255.0)
    f[..., :3] *= f[..., 3:4]
    return f


def a_recto(img_f32):
    """float32 premultiplicado → RGBA uint8 alfa recto (para disco)."""
    import numpy as np
    a = img_f32[..., 3:4]
    rgb = np.where(a > 1e-6, img_f32[..., :3] / np.maximum(a, 1e-6), 0.0)
    out = np.concatenate([rgb, a], axis=-1)
    return (np.clip(out, 0, 1) * 255.0 + 0.5).astype(np.uint8)


class LectorCapa:
    """Lee los cuadros de una capa en orden (un ffmpeg abierto; salta con -ss si se pide un cuadro lejano)."""

    def __init__(self, manifiesto):
        self.m = cargar_manifiesto(manifiesto)
        self.ruta = self.m["_archivo"]
        self.W, self.H = int(self.m.get("W") or 0), int(self.m.get("H") or 0)
        self.fps = float(self.m.get("fps") or 30)
        self.n = int(self.m.get("n") or 0)
        self._p = None
        self._k = -1          # último cuadro leído
        self._ult = None
        self._fija = None
        ext = os.path.splitext(self.ruta)[1].lower()
        self.tipo = "secuencia" if "%" in os.path.basename(self.ruta) else ("imagen" if ext in (
            ".png", ".webp", ".jpg", ".jpeg") else "video")
        if self.tipo == "imagen" or (not self.W and self.tipo != "secuencia"):
            self._medidas()

    def _medidas(self):
        if self.tipo == "imagen":
            im = self._leer_png(self.ruta)
            if im is not None:
                self._fija = im
                self.H, self.W = im.shape[:2]
                self.n = self.n or 1 << 30
            return
        from videostudio.engine import ffmpeg as ff
        st = [s for s in ff.probe_cache(self.ruta).get("streams", []) if s.get("codec_type") == "video"][0]
        self.W, self.H = int(st["width"]), int(st["height"])
        if not self.n:
            try:
                self.n = int(st.get("nb_frames") or 0) or int(round(float(st.get("duration") or 0) * self.fps))
            except (TypeError, ValueError):
                self.n = 0

    @staticmethod
    def _leer_png(p):
        import cv2
        im = cv2.imread(p, cv2.IMREAD_UNCHANGED)
        if im is None:
            return None
        if im.ndim == 2:
            im = cv2.cvtColor(im, cv2.COLOR_GRAY2BGRA)
        if im.shape[2] == 3:
            im = cv2.cvtColor(im, cv2.COLOR_BGR2BGRA)
        return cv2.cvtColor(im, cv2.COLOR_BGRA2RGBA)

    def _abrir(self, k: int):
        self.cerrar()
        from videostudio.engine.ffmpeg import FFMPEG
        ss = max(0.0, (k - 0.5) / self.fps)
        cmd = [FFMPEG, "-hide_banner", "-nostdin", "-v", "error"] + (["-ss", f"{ss:.6f}"] if k > 0 else []) + [
            "-i", self.ruta, "-map", "0:v:0", "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "rgba", "-"]
        from videostudio.engine import procesos
        self._p = procesos.popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=_NO_WINDOW,
                                 bufsize=self.W * self.H * 4 * 2)
        self._k = k - 1

    def cuadro_u8(self, k: int):
        """RGBA uint8 alfa recto del cuadro k (0..n-1) o None si está fuera de la capa."""
        import numpy as np
        if k < 0 or (self.n and k >= self.n):
            return None
        if self._fija is not None:
            return self._fija
        if self.tipo == "secuencia":
            p = self.ruta % k
            return self._leer_png(p) if os.path.exists(p) else None
        if k == self._k and self._ult is not None:
            return self._ult
        if self._p is None or k < self._k or k > self._k + 90:
            self._abrir(k)
        tam = self.W * self.H * 4
        while self._k < k:
            b = self._p.stdout.read(tam)
            if len(b) < tam:
                self._ult = None if self._ult is None else self._ult
                self._k = k
                return self._ult
            self._k += 1
            self._ult = np.frombuffer(b, np.uint8).reshape(self.H, self.W, 4)
        return self._ult

    def cerrar(self):
        if self._p is not None:
            try:
                self._p.stdout.close()
            except Exception:  # noqa: BLE001
                pass
            try:
                self._p.kill()
                self._p.wait(timeout=5)
            except Exception:  # noqa: BLE001
                pass
            try:
                from videostudio.engine import procesos
                procesos.quitar(self._p)
            except Exception:  # noqa: BLE001
                pass
        self._p = None


_LECTORES: dict = {}


def lector(manifiesto) -> LectorCapa:
    """Lector compartido por manifiesto (uno por proceso)."""
    k = json.dumps(manifiesto, sort_keys=True, default=str) if isinstance(manifiesto, dict) else os.path.abspath(
        str(manifiesto))
    if k not in _LECTORES:
        _LECTORES[k] = LectorCapa(manifiesto)
    return _LECTORES[k]


def cerrar_todos():
    for lc in _LECTORES.values():
        lc.cerrar()
    _LECTORES.clear()


def leer(manifiesto, n: int):
    """Cuadro n (local a la capa) como float32 H×W×4 PREMULTIPLICADO, o None fuera de rango."""
    im = lector(manifiesto).cuadro_u8(int(n))
    return None if im is None else premultiplicar(im)


def componer(base_f32, capa_f32, modo: str = "normal", opacidad: float = 1.0):
    """Compone una capa premultiplicada (H×W×4) sobre `base_f32` (H×W×3 o ×4, premultiplicada si tiene alfa) del
    mismo tamaño. Devuelve un arreglo nuevo. Modos: normal | pantalla | agregar | multiplicar."""
    import numpy as np
    if capa_f32 is None or opacidad <= 0:
        return base_f32
    c = capa_f32 * float(opacidad) if opacidad < 1 else capa_f32
    rgb, a = c[..., :3], c[..., 3:4]
    b = base_f32[..., :3]
    if modo == "pantalla":
        out = b + rgb - b * rgb
    elif modo == "agregar":
        out = np.minimum(b + rgb, 1.0)
    elif modo == "multiplicar":
        out = b * (rgb + (1.0 - a))
    else:
        out = rgb + b * (1.0 - a)
    if base_f32.shape[-1] == 4:
        ab = base_f32[..., 3:4]
        return np.concatenate([out, a + ab * (1.0 - a)], axis=-1)
    return out


def componer_u8(base_u8, rgba_u8, x: int = 0, y: int = 0, modo: str = "normal", opacidad: float = 1.0,
                premult: bool = False):
    """Compone RGBA uint8 (alfa recto, o premultiplicado si `premult`) sobre base uint8 RGB, con su esquina en
    (x, y) px. Solo trabaja en la intersección. Modifica y devuelve `base_u8` (el llamador pasa su propia copia)."""
    import numpy as np
    if rgba_u8 is None or opacidad <= 0:
        return base_u8
    H, W = base_u8.shape[:2]
    h, w = rgba_u8.shape[:2]
    xa, ya, xb, yb = max(0, x), max(0, y), min(W, x + w), min(H, y + h)
    if xa >= xb or ya >= yb:
        return base_u8
    sub = rgba_u8[ya - y:yb - y, xa - x:xb - x]
    import cv2
    al = sub[..., 3]
    bx, by, bw, bh = cv2.boundingRect(al if al.flags["C_CONTIGUOUS"] else np.ascontiguousarray(al))
    if bw == 0 or bh == 0:
        return base_u8
    if bw < sub.shape[1] or bh < sub.shape[0]:      # solo lo visible: un texto ocupa una fracción del cuadro
        sub = sub[by:by + bh, bx:bx + bw]
        xa, ya = xa + bx, ya + by
        xb, yb = xa + bw, ya + bh
        al = sub[..., 3]
    if modo == "normal" and opacidad >= 1:           # en uint8 con cv2 (SIMD, varios hilos): igual ±1 nivel
        a3 = cv2.cvtColor(np.ascontiguousarray(al), cv2.COLOR_GRAY2RGB)
        c3 = cv2.cvtColor(np.ascontiguousarray(sub), cv2.COLOR_RGBA2RGB)
        if not premult:
            c3 = cv2.multiply(c3, a3, scale=1.0 / 255.0)
        reg = np.ascontiguousarray(base_u8[ya:yb, xa:xb])
        base_u8[ya:yb, xa:xb] = cv2.add(c3, cv2.multiply(reg, cv2.bitwise_not(a3), scale=1.0 / 255.0))
        return base_u8
    a = sub[..., 3:4].astype(np.float32) * (float(opacidad) / 255.0)
    rgb = sub[..., :3].astype(np.float32) * (1.0 / 255.0)
    if premult:
        rgb = rgb * float(opacidad)
    else:
        rgb = rgb * a
    reg = base_u8[ya:yb, xa:xb].astype(np.float32) * (1.0 / 255.0)
    if modo == "pantalla":
        out = reg + rgb - reg * rgb
    elif modo == "agregar":
        out = reg + rgb
    elif modo == "multiplicar":
        out = reg * (rgb + (1.0 - a))
    else:
        out = rgb + reg * (1.0 - a)
    base_u8[ya:yb, xa:xb] = (np.clip(out, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)
    return base_u8


def caja_alfa(rgba_u8, umbral: int = 8):
    """Caja [x, y, w, h] en px de lo visible (alfa > umbral) o None si la capa está vacía."""
    import numpy as np
    a = rgba_u8[..., 3] > umbral
    filas = np.flatnonzero(a.any(axis=1))
    if not len(filas):
        return None
    cols = np.flatnonzero(a.any(axis=0))
    return [int(cols[0]), int(filas[0]), int(cols[-1] - cols[0] + 1), int(filas[-1] - filas[0] + 1)]


def escribir_png(ruta: str, img_f32_premult) -> None:
    """Guarda una capa premultiplicada como PNG RGBA alfa recto (escritura atómica)."""
    import cv2
    rgba = a_recto(img_f32_premult)
    tmp = ruta + f".tmp{os.getpid()}.png"
    cv2.imwrite(tmp, cv2.cvtColor(rgba, cv2.COLOR_RGBA2BGRA))
    os.replace(tmp, ruta)
