# -*- coding: utf-8 -*-
"""Capas `deveyes-capa/1`: FFV1 `bgra` con alfa recto en `.mkv` + manifiesto JSON (cajas, eventos, huella).

Escritura: `Codificador` recibe cuadros BGRA recto (bytes W×H×4, en orden de `n`, aunque lleguen desordenados de
varios hilos) y los pasa a ffmpeg (FFV1 nivel 3, todo intra, por rebanadas). Lectura: `leer_cuadro` / `iterar`
devuelven `np.float32` H×W×4 **RGB premultiplicado** 0..1 (la convención entre módulos del contrato §3).

    from videostudio.escenas import capa
    man = capa.cargar("cache/escenas/x/capa.json")
    img = capa.leer_cuadro(man, 12)          # float32 premultiplicado
    for n, img in capa.iterar(man): ...
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import threading
from videostudio import legado as _legado

FORMATO = "deveyes-capa/1"
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
TIPOS_CAJA = ("texto", "logo", "grafico")


def ffmpeg_exe() -> str:
    try:
        from videostudio.engine.ffmpeg import FFMPEG
        return FFMPEG
    except Exception:
        return shutil.which("ffmpeg") or "ffmpeg"


def args_ffv1(hilos: int | None = None) -> list[str]:
    """FFV1 sin pérdida para capas con alfa (medido en docs/escenas.md: rango + 4 rebanadas es el mejor equilibrio)."""
    h = hilos or max(2, min(8, (os.cpu_count() or 4) // 2))
    return ["-c:v", "ffv1", "-level", "3", "-g", "1", "-coder", "1", "-context", "0", "-slices", "16",
            "-slicecrc", "0", "-threads", str(h), "-pix_fmt", "bgra"]


# ---------------------------------------------------------------- escritura
class Codificador:
    """ffmpeg FFV1 por stdin. `escribir(n, datos)` es seguro desde varios hilos y respeta el orden de `cuadros`."""

    def __init__(self, ruta: str, W: int, H: int, fps: float, cuadros: list[int], *, espera_max: float = 120.0):
        self.ruta = ruta
        self.W, self.H = int(W), int(H)
        self.bytes = self.W * self.H * 4
        self.orden = list(cuadros)
        self.pos = {n: i for i, n in enumerate(self.orden)}
        self.sig = 0
        self.escritos = 0
        self.espera_max = espera_max
        self.cond = threading.Condition()
        self.error: Exception | None = None
        self._err = tempfile.TemporaryFile()
        cmd = [ffmpeg_exe(), "-hide_banner", "-nostdin", "-loglevel", "error", "-y", "-f", "rawvideo",
               "-pix_fmt", "bgra", "-s", f"{self.W}x{self.H}", "-framerate", _fps_txt(fps), "-i", "pipe:0", "-an",
               *args_ffv1(), "-f", "matroska", ruta]
        from videostudio.engine import procesos
        self.p = procesos.popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=self._err,
                                creationflags=_NO_WINDOW, bufsize=0)

    def escribir(self, n: int, datos: bytes | memoryview):
        if len(datos) != self.bytes:
            raise ValueError(f"cuadro {n}: {len(datos)} bytes, se esperaban {self.bytes}")
        i = self.pos.get(n)
        if i is None:
            raise ValueError(f"cuadro {n} no es de este tramo")
        with self.cond:
            if i < self.sig:          # repetido (reintento del navegador): se ignora
                return
            fin = self.espera_max
            while i != self.sig and self.error is None:
                if not self.cond.wait(timeout=fin):
                    raise TimeoutError(f"el cuadro {self.orden[self.sig]} nunca llegó")
            if self.error is not None:
                raise self.error
            try:
                self.p.stdin.write(datos)
            except (OSError, ValueError) as ex:
                self.error = RuntimeError("ffmpeg dejó de recibir cuadros: " + self._stderr()[-400:] + f" ({ex})")
                self.cond.notify_all()
                raise self.error
            self.sig += 1
            self.escritos += 1
            self.cond.notify_all()

    def _stderr(self) -> str:
        try:
            self._err.seek(0)
            return self._err.read().decode("utf-8", "replace")
        except Exception:
            return ""

    def cerrar(self, ok: bool = True) -> None:
        from videostudio.engine import procesos
        try:
            try:
                self.p.stdin.close()
            except OSError:
                pass
            if not ok:
                procesos.matar_arbol(self.p.pid)
            try:
                self.p.wait(timeout=120)
            except subprocess.TimeoutExpired:
                procesos.matar_arbol(self.p.pid)
                self.p.wait(timeout=10)
        finally:
            procesos.quitar(self.p)
        err = self._stderr()
        self._err.close()
        if ok and self.p.returncode != 0:
            raise RuntimeError("ffmpeg falló al codificar la capa: " + err[-800:])
        if ok and self.escritos != len(self.orden):
            raise RuntimeError(f"la capa quedó incompleta: {self.escritos}/{len(self.orden)} cuadros")


def unir(partes: list[str], salida: str) -> None:
    """Concatena tramos FFV1 (todo intra) sin recodificar."""
    if len(partes) == 1:
        os.replace(partes[0], salida)
        return
    lista = salida + ".lista.txt"
    with open(lista, "w", encoding="utf-8") as fh:
        for p in partes:
            fh.write("file '" + os.path.abspath(p).replace("\\", "/").replace("'", "'\\''") + "'\n")
    try:
        from videostudio.engine import procesos
        r = procesos.correr([ffmpeg_exe(), "-hide_banner", "-nostdin", "-loglevel", "error", "-y", "-f", "concat",
                             "-safe", "0", "-i", lista, "-c", "copy", "-f", "matroska", salida],
                            text=True, encoding="utf-8", errors="replace", timeout=300)
        if r.returncode != 0:
            raise RuntimeError("ffmpeg no pudo unir los tramos de la capa: " + (r.stderr or "")[-600:])
    finally:
        try:
            os.remove(lista)
        except OSError:
            pass
    for p in partes:
        try:
            os.remove(p)
        except OSError:
            pass


def _fps_txt(fps: float) -> str:
    f = float(fps)
    for num, den in ((24000, 1001), (30000, 1001), (60000, 1001)):
        if abs(f - num / den) < 1e-4:
            return f"{num}/{den}"
    return str(int(f)) if f.is_integer() else repr(f)


# ---------------------------------------------------------------- cajas y eventos (datos no confiables del elemento)
def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) < 1e9


def limpiar_caja(c) -> dict | None:
    """{x,y,w,h,tipo} normalizada (0..1 de la salida) o None si no sirve. Acepta también [x, y, w, h]."""
    if isinstance(c, (list, tuple)) and len(c) >= 4:
        c = {"x": c[0], "y": c[1], "w": c[2], "h": c[3], "tipo": c[4] if len(c) > 4 else "grafico"}
    if not isinstance(c, dict) or not all(_num(c.get(k)) for k in ("x", "y", "w", "h")):
        return None
    x, y, w, h = (float(c[k]) for k in ("x", "y", "w", "h"))
    if w <= 0 or h <= 0:
        return None
    x0, y0 = max(-0.5, min(1.5, x)), max(-0.5, min(1.5, y))
    x1, y1 = max(-0.5, min(1.5, x + w)), max(-0.5, min(1.5, y + h))
    if x1 <= x0 or y1 <= y0:
        return None
    tipo = c.get("tipo") if c.get("tipo") in TIPOS_CAJA else "grafico"
    return {"x": round(x0, 4), "y": round(y0, 4), "w": round(x1 - x0, 4), "h": round(y1 - y0, 4), "tipo": tipo}


def cajas_rle(por_cuadro: dict, cuadros: list[int]) -> list[dict]:
    """{n: [caja, ...]} -> [{"n0","n1","x","y","w","h","tipo"}] uniendo cuadros seguidos con la misma caja."""
    abiertas: dict[tuple, int] = {}
    ultimo: dict[tuple, int] = {}
    out = []
    previo = None
    for n in cuadros:
        actuales = set()
        for c in por_cuadro.get(n, por_cuadro.get(str(n), [])) or []:
            lc = limpiar_caja(c)
            if lc:
                actuales.add((lc["x"], lc["y"], lc["w"], lc["h"], lc["tipo"]))
        for k in list(abiertas):
            if k not in actuales or (previo is not None and ultimo[k] != previo):
                out.append(_caja(k, abiertas.pop(k), ultimo.pop(k)))
        for k in actuales:
            if k not in abiertas:
                abiertas[k] = n
            ultimo[k] = n
        previo = n
    for k, n0 in abiertas.items():
        out.append(_caja(k, n0, ultimo[k]))
    out.sort(key=lambda c: (c["n0"], c["n1"], c["y"], c["x"]))
    return out


def _caja(k, n0, n1) -> dict:
    return {"n0": n0, "n1": n1, "x": k[0], "y": k[1], "w": k[2], "h": k[3], "tipo": k[4]}


def limpiar_eventos(evs, dur: float, max_n: int = 500) -> list[dict]:
    """[{t, tipo, fuerza, caja?}] saneados: t dentro de [0, dur], tipo corto [a-z_], fuerza 1..3."""
    import re
    out = []
    for e in (evs or [])[:max_n] if isinstance(evs, list) else []:
        if not isinstance(e, dict) or not _num(e.get("t")):
            continue
        t = float(e["t"])
        if t < -1e-6 or t > dur + 1e-6:
            continue
        tipo = str(e.get("tipo", "evento"))[:32].lower()
        tipo = re.sub(r"[^a-z0-9_]", "_", tipo) or "evento"
        fz = e.get("fuerza", 1)
        fz = int(round(min(3, max(1, float(fz))))) if _num(fz) else 1
        r = {"t": round(max(0.0, min(dur, t)), 4), "tipo": tipo, "fuerza": fz}
        if "caja" in e:
            lc = limpiar_caja(e["caja"])
            if lc:
                r["caja"] = [lc["x"], lc["y"], lc["w"], lc["h"]]
        out.append(r)
    out.sort(key=lambda r: r["t"])
    return out


# ---------------------------------------------------------------- manifiesto
def guardar(man: dict, ruta: str) -> None:
    tmp = f"{ruta}.tmp{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(man, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, ruta)


def cargar(ruta: str) -> dict:
    with open(ruta, encoding="utf-8") as fh:
        man = json.load(fh)
    if _legado.formato(man.get("formato")) != FORMATO:
        raise ValueError(f"{ruta}: no es {FORMATO}")
    man.setdefault("ruta", os.path.join(os.path.dirname(os.path.abspath(ruta)), man.get("archivo", "capa.mkv")))
    return man


def ruta_video(man: dict) -> str:
    if man.get("ruta"):
        return man["ruta"]
    raise ValueError("el manifiesto no trae 'ruta' (cárgalo con capa.cargar)")


# ---------------------------------------------------------------- lectura (premultiplicado)
def a_premultiplicado(bgra_u8):
    """BGRA recto uint8 H×W×4 -> RGB premultiplicado float32 H×W×4 (0..1)."""
    import numpy as np
    f = bgra_u8.astype(np.float32) * (1.0 / 255.0)
    out = np.empty_like(f)
    a = f[..., 3:4]
    out[..., 0:1] = f[..., 2:3] * a
    out[..., 1:2] = f[..., 1:2] * a
    out[..., 2:3] = f[..., 0:1] * a
    out[..., 3:4] = a
    return out


def _decodificar(ruta: str, W: int, H: int, args_antes: list, args_despues: list):
    import numpy as np
    cmd = [ffmpeg_exe(), "-hide_banner", "-nostdin", "-loglevel", "error", *args_antes, "-i", ruta, *args_despues,
           "-f", "rawvideo", "-pix_fmt", "bgra", "pipe:1"]
    from videostudio.engine import procesos
    p = procesos.popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=_NO_WINDOW)
    tam = W * H * 4
    try:
        while True:
            b = p.stdout.read(tam)
            if len(b) < tam:
                break
            yield np.frombuffer(b, np.uint8).reshape(H, W, 4)
    finally:
        try:
            p.stdout.close()
        except OSError:
            pass
        try:
            p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            procesos.matar_arbol(p.pid)
        procesos.quitar(p)


def iterar(man: dict, *, recto: bool = False):
    """(n, cuadro) de toda la capa: float32 premultiplicado (o uint8 BGRA recto con `recto=True`)."""
    for i, b in enumerate(_decodificar(ruta_video(man), man["W"], man["H"], [], [])):
        yield i, (b if recto else a_premultiplicado(b))


def leer_cuadro(man: dict, n: int, *, recto: bool = False):
    """Cuadro `n` (0 = t0): float32 premultiplicado (o BGRA recto uint8)."""
    n = int(n)
    if n < 0 or n >= int(man["n"]):
        raise IndexError(f"cuadro {n} fuera de la capa (0..{man['n'] - 1})")
    ss = max(0.0, (n - 0.5) / float(man["fps"]))
    for b in _decodificar(ruta_video(man), man["W"], man["H"], ["-ss", f"{ss:.6f}"], ["-frames:v", "1"]):
        return b.copy() if recto else a_premultiplicado(b)
    raise IndexError(f"no se pudo leer el cuadro {n}")
