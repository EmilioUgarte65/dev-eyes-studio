# -*- coding: utf-8 -*-
"""Look de la toma por cuadro: LUT `.cube` 3D (interpolación trilineal), curva S, balance de blancos, saturación,
vibrancia, exposición y viñeta.

Todo lo que es por píxel (balance → LUT → curva S → vibrancia/saturación → exposición) se hornea en UNA tabla 3D
(`tabla(spec)`); el compositor la aplica en el decodificador de ffmpeg (`lut3d`, en C y en paralelo con Python) y
`aplicar` es la versión de referencia en numpy (misma tabla, interpolación trilineal). La viñeta es espacial: va
después de la cámara (`vineta`), a resolución de salida, antes de los gráficos (los gráficos no se gradúan).

    from videostudio.cuadro import color
    spec = {"lut": "assets/luts/promos_epicas.cube", "curva_s": 0.25, "balance": "auto", "vineta": 0.2}
    out = color.aplicar(img_u8, spec)                       # referencia (lenta: pruebas y miniaturas)
    filtro = color.filtro_ffmpeg(spec, cache_dir, base_dir)  # "lut3d=file=...:interp=tetrahedral" o ""
    out = color.vineta(img_u8, 0.2)                          # rápida (máscara cacheada)

Campos de `look`: `lut` (ruta .cube, relativa al proyecto), `lut_mezcla` 0..1 (1), `curva_s` 0..1 (0.25 = la curva
de la entrevista), `negros`/`blancos` (0..0.3, puntos de negro y blanco), `balance` ("auto" | [r, g, b] ganancias
| {"temperatura": -1..1, "tinte": -1..1}), `saturacion` (1 = igual), `vibrancia` 0..1, `exposicion` (pasos, ±2),
`vineta` 0..1 (0.2 = la de la entrevista). Sin campos = sin efecto (la imagen sale igual).
"""
from __future__ import annotations

import functools
import hashlib
import json
import os
import sys

from videostudio import legado as _legado

CLAVES = ("lut", "lut_mezcla", "curva_s", "negros", "blancos", "balance", "saturacion", "vibrancia", "exposicion",
          "vineta")
_LUMW = (0.2126, 0.7152, 0.0722)


# ====================================================================== validación
def _ruta_lut(lut: str, base_dir: str = "") -> str:
    """Ruta real de un .cube: absoluta, del proyecto o de la app (assets/luts; es la que citan las guías de la IA)."""
    if os.path.isabs(lut):
        return _legado.ruta_asset(lut)
    raiz = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    for base in (base_dir or "", raiz, os.path.join(raiz, "assets", "luts")):
        p = os.path.join(base, lut)
        if os.path.isfile(p):
            return p
    return _legado.ruta_asset(os.path.join(base_dir or "", lut))


def validar(spec, donde: str) -> list[str]:
    """Errores del bloque `look` (lista vacía = válido)."""
    if spec is None:
        return []
    if not isinstance(spec, dict):
        return [f"{donde}: 'look' debe ser un objeto"]
    errs = []
    for k in spec:
        if k not in CLAVES:
            import difflib
            sug = difflib.get_close_matches(k, CLAVES, n=1)
            errs.append(f"{donde}: campo no reconocido '{k}'" + (f" (¿quisiste decir '{sug[0]}'?)" if sug else ""))

    def num(k, a, b):
        v = spec.get(k)
        if v is None:
            return
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not (a <= v <= b):
            errs.append(f"{donde}.{k}: debe ser un número entre {a:g} y {b:g} (vale {v!r})")
    num("lut_mezcla", 0, 1)
    num("curva_s", 0, 1)
    num("negros", 0, 0.3)
    num("blancos", 0, 0.3)
    num("saturacion", 0, 3)
    num("vibrancia", 0, 1)
    num("exposicion", -2, 2)
    num("vineta", 0, 1)
    b = spec.get("balance")
    ok_lista = isinstance(b, list) and len(b) == 3 and all(isinstance(x, (int, float)) and 0.5 <= x <= 2 for x in b)
    if b is not None and not (b == "auto" or ok_lista or isinstance(b, dict)):
        errs.append(f"{donde}.balance: usa \"auto\", [r, g, b] (0.5..2) o {{\"temperatura\", \"tinte\"}} (-1..1)")
    if isinstance(b, dict):
        for k, v in b.items():
            if k not in ("temperatura", "tinte"):
                errs.append(f"{donde}.balance: campo no reconocido '{k}' (usa temperatura/tinte)")
            elif not isinstance(v, (int, float)) or not (-1 <= v <= 1):
                errs.append(f"{donde}.balance.{k}: debe estar entre -1 y 1")
    lut = spec.get("lut")
    if lut is not None and (not isinstance(lut, str) or not lut.lower().endswith(".cube")):
        errs.append(f"{donde}.lut: debe ser la ruta de un archivo .cube")
    return errs


def neutro(spec) -> bool:
    """True si el look no cambia nada por píxel (sin LUT, curva, balance, saturación, vibrancia ni exposición)."""
    if not spec:
        return True
    return not (spec.get("lut") or spec.get("curva_s") or spec.get("negros") or spec.get("blancos")
                or spec.get("balance") or spec.get("vibrancia") or spec.get("exposicion")
                or (spec.get("saturacion") not in (None, 1, 1.0)))


# ====================================================================== .cube
@functools.lru_cache(maxsize=16)
def _leer_cube(ruta: str, tam, mtime):
    import numpy as np
    n, dmin, dmax, vals = None, [0.0, 0.0, 0.0], [1.0, 1.0, 1.0], []
    with open(ruta, encoding="utf-8", errors="replace") as fh:
        for linea in fh:
            s = linea.strip()
            if not s or s.startswith("#"):
                continue
            k = s.split()
            cab = k[0].upper()
            if cab == "LUT_3D_SIZE":
                n = int(k[1])
            elif cab == "LUT_1D_SIZE":
                raise ValueError("solo se aceptan LUT 3D (.cube con LUT_3D_SIZE)")
            elif cab == "DOMAIN_MIN":
                dmin = [float(x) for x in k[1:4]]
            elif cab == "DOMAIN_MAX":
                dmax = [float(x) for x in k[1:4]]
            elif cab == "TITLE":
                continue
            else:
                try:
                    vals.append([float(x) for x in k[:3]])
                except ValueError:
                    continue
    if not n or len(vals) != n ** 3:
        raise ValueError(f"LUT .cube inválida ({len(vals)} valores para tamaño {n})")
    t = np.asarray(vals, np.float32).reshape(n, n, n, 3)   # [b][g][r] (r cambia más rápido)
    return t, np.asarray(dmin, np.float32), np.asarray(dmax, np.float32)


def leer_cube(ruta: str):
    """(tabla float32 [b][g][r][3], dominio_min, dominio_max) de un .cube 3D."""
    st = os.stat(ruta)
    return _leer_cube(os.path.abspath(ruta), st.st_size, st.st_mtime_ns)


def _trilineal(tabla, x):
    """Interpola la tabla [b][g][r][3] en x (..., 3) con valores 0..1 (trilineal)."""
    import numpy as np
    n = tabla.shape[0]
    p = np.clip(x, 0.0, 1.0) * (n - 1)
    i0 = np.minimum(np.floor(p).astype(np.int32), n - 2)
    f = (p - i0).astype(np.float32)
    r0, g0, b0 = i0[..., 0], i0[..., 1], i0[..., 2]
    fr, fg, fb = f[..., 0:1], f[..., 1:2], f[..., 2:3]
    out = 0.0
    for db, wb in ((0, 1 - fb), (1, fb)):
        for dg, wg in ((0, 1 - fg), (1, fg)):
            c0 = tabla[b0 + db, g0 + dg, r0]
            c1 = tabla[b0 + db, g0 + dg, r0 + 1]
            out = out + (c0 * (1 - fr) + c1 * fr) * (wg * wb)
    return out


# ====================================================================== curva y ganancias
def ganancias_balance(b, muestras=None) -> tuple:
    """Ganancias (r, g, b) del balance. "auto" = mundo gris sobre los medios tonos poco saturados de `muestras`
    (cuadros uint8 RGB), limitado a ±12 % y normalizado para no cambiar la luminancia."""
    if not b:
        return (1.0, 1.0, 1.0)
    if isinstance(b, (list, tuple)):
        g = tuple(float(x) for x in b)
    elif isinstance(b, dict):
        tmp, tin = float(b.get("temperatura", 0)), float(b.get("tinte", 0))
        g = (1.0 + 0.10 * tmp, 1.0 - 0.06 * tin, 1.0 - 0.10 * tmp)
    elif b == "auto":
        import numpy as np
        if not muestras:
            return (1.0, 1.0, 1.0)
        acc, cnt = np.zeros(3), 0
        for m in muestras:
            f = m.reshape(-1, 3).astype(np.float32) / 255.0
            lum = f @ np.asarray(_LUMW, np.float32)
            sel = (lum > 0.18) & (lum < 0.82) & (f.max(1) - f.min(1) < 0.25)
            if sel.sum() > 100:
                acc += f[sel].mean(0)
                cnt += 1
        if not cnt:
            return (1.0, 1.0, 1.0)
        media = acc / cnt
        g = tuple(float(x) for x in np.clip(media.mean() / np.maximum(media, 1e-3), 0.88, 1.12))
    else:
        return (1.0, 1.0, 1.0)
    y = sum(w * x for w, x in zip(_LUMW, g))
    return tuple(round(x / y, 6) for x in g)


def _curva(x, spec):
    import numpy as np
    n0, n1 = float(spec.get("negros") or 0.0), 1.0 - float(spec.get("blancos") or 0.0)
    y = np.clip((x - n0) / max(n1 - n0, 1e-3), 0.0, 1.0) if (n0 or n1 != 1.0) else x
    k = 0.52 * float(spec.get("curva_s") or 0.0)
    if k:
        y = y - k * np.sin(2 * np.pi * y) / (2 * np.pi)
    return y


def evaluar(x, spec, ganancias=(1.0, 1.0, 1.0), base_dir: str = ""):
    """Look por píxel sobre x float32 (..., 3) 0..1 → float32 0..1 (función de referencia para hornear la tabla)."""
    import numpy as np
    y = np.clip(x * np.asarray(ganancias, np.float32), 0.0, 1.0)
    lut = spec.get("lut")
    ruta = _ruta_lut(lut, base_dir) if lut else ""
    if lut and not os.path.isfile(ruta):
        print(f"   aviso: no está el filtro de color «{lut}»; se deja el video sin él", file=sys.stderr)
    elif lut:
        t, dmin, dmax = leer_cube(ruta)
        z = _trilineal(t, (y - dmin) / np.maximum(dmax - dmin, 1e-6))
        m = 1.0 if spec.get("lut_mezcla") is None else float(spec["lut_mezcla"])
        y = z if m >= 1 else y * (1 - m) + z * m
    y = _curva(y, spec)
    sat, vib = spec.get("saturacion"), float(spec.get("vibrancia") or 0.0)
    if (sat not in (None, 1, 1.0)) or vib:
        lum = (y @ np.asarray(_LUMW, np.float32))[..., None]
        fac = float(sat if sat is not None else 1.0)
        if vib:
            s = np.clip((y.max(-1, keepdims=True) - y.min(-1, keepdims=True)) * 1.6, 0, 1)
            fac = fac * (1.0 + vib * (1.0 - s))
        y = lum + (y - lum) * fac
    ex = float(spec.get("exposicion") or 0.0)
    if ex:
        y = np.clip(y, 0, 1)
        y = 1.0 - (1.0 - y) ** (2.0 ** ex) if ex > 0 else y * (2.0 ** ex)
    return np.clip(y, 0.0, 1.0).astype(np.float32)


def tabla(spec, ganancias=(1.0, 1.0, 1.0), base_dir: str = "", n: int = 33):
    """Tabla 3D [b][g][r][3] (n³) con todo el look por píxel horneado."""
    import numpy as np
    v = np.linspace(0.0, 1.0, n, dtype=np.float32)
    b, g, r = np.meshgrid(v, v, v, indexing="ij")
    return evaluar(np.stack([r, g, b], axis=-1), spec, ganancias, base_dir)


def escribir_cube(t, ruta: str, titulo: str = "Dev-eyes Studio look"):
    """Escribe una tabla [b][g][r][3] como .cube (r cambia más rápido), de forma atómica."""
    n = t.shape[0]
    tmp = ruta + f".tmp{os.getpid()}"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(f'TITLE "{titulo}"\nLUT_3D_SIZE {n}\nDOMAIN_MIN 0 0 0\nDOMAIN_MAX 1 1 1\n')
        fh.write("\n".join(f"{a:.6f} {b:.6f} {c:.6f}" for a, b, c in t.reshape(-1, 3).tolist()))
        fh.write("\n")
    os.replace(tmp, ruta)


def huella(spec, ganancias=(1.0, 1.0, 1.0), base_dir: str = "") -> str:
    """Hash del look por píxel (incluye la LUT por tamaño y fecha)."""
    from videostudio.engine.cache import id_archivo
    s = {k: spec.get(k) for k in CLAVES if k != "vineta" and spec.get(k) is not None}
    lut = spec.get("lut")
    if lut:
        p = _ruta_lut(lut, base_dir)
        s["_lut"] = id_archivo(p)[1:] if os.path.isfile(p) else "falta"
    s["_g"] = [round(float(x), 5) for x in ganancias]
    return hashlib.sha256(json.dumps(s, sort_keys=True, default=str).encode()).hexdigest()[:16]


def ruta_lut(spec, cache_dir: str, ganancias=(1.0, 1.0, 1.0), base_dir: str = "") -> str | None:
    """.cube horneado (cacheado en `<caché>/cuadro/luts/<hash>.cube`) o None si el look es neutro."""
    spec = spec or {}
    if neutro(spec) and tuple(ganancias) == (1.0, 1.0, 1.0):
        return None
    d = os.path.join(cache_dir, "cuadro", "luts")
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, huella(spec, ganancias, base_dir) + ".cube")
    if not os.path.exists(p):
        escribir_cube(tabla(spec, ganancias, base_dir), p)
    return p


def escapar_ruta_filtro(p: str) -> str:
    """Ruta lista para un argumento de filtro de ffmpeg (Windows: C\\:/...)."""
    return p.replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def filtro_ffmpeg(spec, cache_dir: str, base_dir: str = "", ganancias=(1.0, 1.0, 1.0)) -> str:
    """Segmento de filtro ffmpeg del look por píxel ("" si es neutro)."""
    p = ruta_lut(spec or {}, cache_dir, ganancias, base_dir)
    if not p:
        return ""
    return f"lut3d=file='{escapar_ruta_filtro(p)}':interp=tetrahedral"


# ====================================================================== aplicar (referencia) y viñeta
def aplicar(img_u8, spec, *, escala: float = 1.0, ganancias=None, base_dir: str = ""):
    """Look completo sobre un cuadro uint8 RGB (referencia en numpy: tabla 33³ + trilineal + viñeta). Sin efecto →
    el MISMO arreglo. `ganancias` = las del balance ya calculadas (si no, "auto" usa el propio cuadro)."""
    import numpy as np
    if not spec:
        return img_u8
    g = ganancias if ganancias is not None else ganancias_balance(spec.get("balance"), [img_u8])
    out = img_u8
    if not (neutro(spec) and tuple(g) == (1.0, 1.0, 1.0)):
        t = tabla(spec, g, base_dir)
        out = (_trilineal(t, img_u8.astype(np.float32) / 255.0) * 255.0 + 0.5).astype(np.uint8)
    if spec.get("vineta"):
        out = vineta(out, float(spec["vineta"]))
    return out


@functools.lru_cache(maxsize=8)
def _mascara_vineta(W: int, H: int, fuerza: float):
    import cv2
    import numpy as np
    w, h = max(8, W // 4), max(8, H // 4)   # suave: se calcula a 1/4 y se sube (bilineal)
    xs = ((np.arange(w, dtype=np.float32) + 0.5) * W / w - W / 2.0) / (W / 2.0)
    ys = ((np.arange(h, dtype=np.float32) + 0.5) * H / h - H * 0.47) / (H * 0.573)
    r = np.sqrt(xs[None, :] ** 2 + ys[:, None] ** 2)
    v = 1.0 - fuerza * np.clip((r - 0.55) / 0.65, 0, 1) ** 1.6
    v = cv2.resize(v.astype(np.float32), (W, H), interpolation=cv2.INTER_LINEAR)
    v8 = (np.clip(v, 0, 1) * 255.0 + 0.5).astype(np.uint8)
    return cv2.merge([v8, v8, v8])


def vineta(img_u8, fuerza: float):
    """Viñeta suave (la de la entrevista con fuerza 0.2). Rápida: máscara cacheada + cv2.multiply."""
    if not fuerza:
        return img_u8
    import cv2
    H, W = img_u8.shape[:2]
    return cv2.multiply(img_u8, _mascara_vineta(W, H, round(float(fuerza), 4)), scale=1.0 / 255.0)
