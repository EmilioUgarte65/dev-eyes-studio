# -*- coding: utf-8 -*-
"""Rig "por piezas" para personajes (humanoide y cuadrúpedo): evita membranas, astillas y bordes cortados.

1. Limpieza del alfa: huecos internos finos (líneas transparentes dentro de la figura) se tapan con color
   interpolado; alfa casi nulo → 0; en pixel art el alfa queda binario.
2. Segmentación por partes: cada píxel va al hueso cuya SUPERFICIE (distancia al segmento menos su grosor) está
   más cerca, penalizando los píxeles que quedan detrás de la articulación de inicio (la pierna no se come el
   cinturón, el brazo no se come el hombro). Se limpian islas sueltas.
3. Grupos: núcleo (pelvis, torso, cabeza) y una cadena por extremidad (brazo+antebrazo+mano, muslo+pierna+pie…).
   Cada grupo es una MALLA SEPARADA con su propia CAPA de textura (atlas): un brazo nunca arrastra píxeles del
   torso, y el torso nunca se estira con el brazo.
4. Relleno detrás: donde una extremidad del frente tapa al núcleo, la capa del núcleo se rellena (inpainting)
   para que al mover el brazo no quede un hueco.
5. Pesos analíticos: 1.0 al hueso de la pieza (manos, pies, cabeza y accesorios rígidos) y mezcla suave SOLO en
   un radio corto alrededor de cada articulación (codo, rodilla, hombro, cadera), dentro de la misma pieza.
6. Cobertura del contorno: cada capa se triangula sobre su región dilatada y se verifica que el 100 % de los
   píxeles visibles caiga dentro de algún triángulo (si no, se dilata más). Los colores se extienden unos
   píxeles hacia lo transparente ("defringe") para que el filtrado no traiga orillas oscuras o blancas.
"""
from __future__ import annotations

import math

import cv2
import numpy as np
from scipy import ndimage

from . import malla, pesos

NUCLEO = {"pelvis", "torso", "cabeza", "cuello", "lomo", "grupa", "centro"}

# Gancho "relleno real detrás con IA" (lo puede cubrir el agente generativo): función
#   fn(capa_rgba: HxWx4 uint8, hueco: HxW bool, contexto: dict) -> HxWx4 uint8 | None
# que inventa lo que queda detrás de un brazo (inpainting). contexto = {"original": rgba completo, "estilo",
# "etiquetas": mapa de partes, "nombres": huesos}. Si devuelve None o falla, se usa el relleno clásico (color del
# tronco más cercano, suavizado). Registrar con `registrar_relleno_ia(fn)` o la variable de entorno
# DEVEYES_RELLENO_IA="paquete.modulo:funcion".
RELLENO_IA = None


def registrar_relleno_ia(fn) -> None:
    global RELLENO_IA
    RELLENO_IA = fn


def _relleno_ia():
    if RELLENO_IA:
        return RELLENO_IA
    ref = __import__("os").environ.get("DEVEYES_RELLENO_IA")
    if ref and ":" in ref:
        try:
            import importlib
            mod, fn = ref.split(":", 1)
            return getattr(importlib.import_module(mod), fn)
        except Exception:
            return None
    return None
RIGIDOS = ("mano", "pie", "cabeza", "pata")


# ------------------------------------------------------------------ alfa
def limpiar_alfa(tex: np.ndarray, pixel: bool = False, hueco_max: float = 0.004) -> np.ndarray:
    """Tapa huecos internos pequeños (con color interpolado), quita alfa casi nulo y binariza en pixel art."""
    t = tex.copy()
    a = t[..., 3]
    a[a < 12] = 0
    m = (a > 0).astype(np.uint8)
    area = float(m.sum()) or 1.0
    inv = np.pad((m == 0).astype(np.uint8), 1, constant_values=1)
    n, et, st, _ = cv2.connectedComponentsWithStats(inv, connectivity=4)
    fondo = et[0, 0]
    et = et[1:-1, 1:-1]
    hueco = np.zeros_like(m)
    for i in range(1, n):
        if i != fondo and st[i, cv2.CC_STAT_AREA] <= hueco_max * area:
            hueco[et == i] = 1
    cerr = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    hueco |= (cerr > 0) & (m == 0)
    if hueco.any():
        rgb = cv2.inpaint(np.ascontiguousarray(t[..., :3]), hueco, 3, cv2.INPAINT_TELEA)
        t[..., :3] = np.where(hueco[..., None] > 0, rgb, t[..., :3])
        a[hueco > 0] = 255
    if pixel:
        a[:] = np.where(a >= 128, 255, 0)
    t[..., 3] = a
    return t


def es_pixel_art(rgba: np.ndarray) -> int:
    """Tamaño del bloque (>= 2 px) si la imagen es pixel art escalado por bloques; 0 si no. Los cambios de color
    (y de alfa) caen todos en múltiplos del bloque, en filas y en columnas."""
    a = rgba[..., 3] > 0
    if a.sum() < 64:
        return 0
    x = np.concatenate([rgba[..., :3].astype(np.int16), (a * 255).astype(np.int16)[..., None]], -1)
    cx = np.nonzero(np.abs(np.diff(x, axis=1)).sum(-1).any(0) if False else np.abs(np.diff(x, axis=1)).sum(-1) > 0)
    cy = np.nonzero(np.abs(np.diff(x, axis=0)).sum(-1) > 0)
    pos_x, pos_y = cx[1] + 1, cy[0] + 1
    if len(pos_x) < 20 or len(pos_y) < 20:
        return 0
    rng = np.random.default_rng(0)
    if len(pos_x) > 20000:
        pos_x = rng.choice(pos_x, 20000, replace=False)
    if len(pos_y) > 20000:
        pos_y = rng.choice(pos_y, 20000, replace=False)
    for b in range(32, 1, -1):
        ok = True
        for pos in (pos_x, pos_y):
            frac = np.bincount(pos % b, minlength=b).max() / len(pos)
            if frac < 0.97:
                ok = False
                break
        if ok:
            return b
    return 0


def estilo_imagen(rgba: np.ndarray) -> str:
    """'pixel' | 'dibujo' | 'foto' (heurística: colores únicos y proporción de zonas planas)."""
    if es_pixel_art(rgba):
        return "pixel"
    a = rgba[..., 3] > 0
    px = rgba[..., :3][a]
    if len(px) < 100:
        return "dibujo"
    q = (px >> 3).astype(np.int32)
    unicos = len(np.unique(q[:, 0] * 1024 + q[:, 1] * 32 + q[:, 2]))
    g = cv2.Laplacian(cv2.cvtColor(np.ascontiguousarray(rgba[..., :3]), cv2.COLOR_RGB2GRAY), cv2.CV_32F)
    plano = float((np.abs(g[a]) < 2).mean())
    return "foto" if plano < 0.25 else "dibujo"


# ------------------------------------------------------------------ segmentación
def _grupos(huesos: list) -> list[list[int]]:
    """[núcleo, cadena1, cadena2, …] (índices). Una cadena empieza en un hueso no-núcleo hijo del núcleo."""
    idx = {b["nombre"]: i for i, b in enumerate(huesos)}
    base = lambda n: n.rsplit("_", 1)[0] if n.endswith(("_i", "_d")) else n  # noqa: E731
    nucleo = [i for i, b in enumerate(huesos) if base(b["nombre"]) in NUCLEO or not b.get("padre")]
    grupo = {i: 0 for i in nucleo}
    out = [nucleo]
    for i, b in enumerate(huesos):
        if i in grupo:
            continue
        p = idx.get(b.get("padre"))
        if p is None or p in nucleo:
            grupo[i] = len(out)
            out.append([i])
    cambio = True
    while cambio:
        cambio = False
        for i, b in enumerate(huesos):
            p = idx.get(b.get("padre"))
            if i not in grupo and p in grupo:
                grupo[i] = grupo[p]
                out[grupo[p]].append(i)
                cambio = True
    for i in range(len(huesos)):  # huérfanos → núcleo
        if i not in grupo:
            grupo[i] = 0
            out[0].append(i)
    return out


def _geodesicas(m: np.ndarray, rgb: np.ndarray | None, huesos: list, esc: int = 2, beta: float = 14.0) -> np.ndarray:
    """Distancia (px) de cada píxel de la máscara a cada hueso caminando DENTRO de la figura, donde cruzar un
    contorno del dibujo (borde fuerte de color) cuesta caro: así el brazo no se come el peto que tiene al lado."""
    from skimage.graph import MCP_Geometric
    h, w = m.shape
    hs, ws = (h + esc - 1) // esc, (w + esc - 1) // esc
    mm = cv2.resize(m.astype(np.uint8), (ws, hs), interpolation=cv2.INTER_NEAREST) > 0
    costo = np.ones((hs, ws))
    if rgb is not None:
        g = cv2.cvtColor(np.ascontiguousarray(rgb), cv2.COLOR_RGB2LAB).astype(np.float32)
        mag = sum(np.abs(cv2.Sobel(g[..., c], cv2.CV_32F, 1, 0)) + np.abs(cv2.Sobel(g[..., c], cv2.CV_32F, 0, 1)) for c in range(3))
        mag = cv2.resize(mag, (ws, hs), interpolation=cv2.INTER_AREA)
        ref = float(np.percentile(mag[mm], 90)) or 1.0
        costo += beta * np.clip(mag / ref, 0, 1.5) ** 2
    costo[~mm] = 1e6
    out = np.empty((len(huesos), h, w), np.float32)
    for j, b in enumerate(huesos):
        a, c = np.array(b["inicio"], float) / esc, np.array(b["fin"], float) / esc
        n = max(2, int(np.linalg.norm(c - a)))
        q = np.round(a + (c - a) * np.linspace(0.1, 0.9, n)[:, None]).astype(int)
        q = q[(q[:, 0] >= 0) & (q[:, 0] < ws) & (q[:, 1] >= 0) & (q[:, 1] < hs)]
        sem = [(int(y), int(x)) for x, y in q if mm[y, x]] or [(int(y), int(x)) for x, y in q]
        if not sem:
            out[j] = 1e6
            continue
        d, _ = MCP_Geometric(costo).find_costs(sem)
        out[j] = cv2.resize(np.minimum(d, 1e6).astype(np.float32), (w, h), interpolation=cv2.INTER_LINEAR) * esc
    return out


def etiquetas(mascara: np.ndarray, huesos: list, radios: np.ndarray | None = None, rgb: np.ndarray | None = None) -> np.ndarray:
    """Mapa HxW con el índice de hueso de cada píxel (-1 fuera). Con `rgb` usa distancias geodésicas que respetan
    los contornos del dibujo."""
    m = mascara > 0
    if radios is None:
        radios = pesos.radios(m, huesos)
    radios = np.array(radios, float).copy()
    idx = {b["nombre"]: i for i, b in enumerate(huesos)}
    base = lambda n: n.rsplit("_", 1)[0] if n.endswith(("_i", "_d")) else n  # noqa: E731
    # el grosor de un hueso pegado al cuerpo sale subestimado: al menos el de su hijo (brazo >= antebrazo)
    for j in reversed(range(len(huesos))):
        p = idx.get(huesos[j].get("padre"))
        if p is not None and base(huesos[p]["nombre"]) not in NUCLEO:
            radios[p] = max(radios[p], 1.1 * radios[j])
    if "pelvis" in idx and "torso" in idx:  # la pelvis es la parte baja del tronco (cinturón, bolsas)
        radios[idx["pelvis"]] = max(radios[idx["pelvis"]], radios[idx["torso"]])
    ys, xs = np.nonzero(m)
    P = np.stack([xs, ys], 1).astype(float)
    S = np.empty((len(P), len(huesos)))
    tiene_padre = [bool(b.get("padre")) for b in huesos]
    geo = _geodesicas(m, rgb, huesos) if rgb is not None else None
    for j, b in enumerate(huesos):
        a, c = np.array(b["inicio"], float), np.array(b["fin"], float)
        ab = c - a
        L = float(np.linalg.norm(ab)) or 1.0
        u = ab / L
        proy = (P - a) @ u
        t = np.clip(proy / L, 0, 1)
        d = np.linalg.norm(P - (a + t[:, None] * ab), axis=1)
        if geo is not None:
            d = np.maximum(d, geo[j][ys, xs])
        S[:, j] = d - radios[j]
        if base(b["nombre"]) not in NUCLEO:  # una extremidad no reclama píxeles lejos de su eje
            S[:, j] += 3.0 * np.maximum(0, d - 1.7 * radios[j])
        if tiene_padre[j]:  # detrás de la articulación de inicio: es del padre
            S[:, j] += 3.0 * np.maximum(0, -proy)
    lab = np.full(m.shape, -1, int)
    lab[ys, xs] = np.argmin(S, 1)
    lab = _mangas_abiertas(lab, m, huesos, radios)
    return _limpiar_islas(lab)


def _columna_tronco(m: np.ndarray, huesos: list):
    """(eje(y), semiancho, brazos_abiertos) del tronco: tramo continuo de la máscara que contiene el eje del torso,
    medido en la mitad baja del torso. brazos_abiertos = [(índice del brazo, lado ±1, y límite)] en pose A o T."""
    idx = {b["nombre"]: i for i, b in enumerate(huesos)}
    if "torso" not in idx:
        return None
    t0, t1 = (np.array(huesos[idx["torso"]][k], float) for k in ("inicio", "fin"))
    if abs(t1[1] - t0[1]) < 4:
        return None
    H, W = m.shape
    eje = lambda y: t0[0] + (t1[0] - t0[0]) * (np.asarray(y, float) - t0[1]) / (t1[1] - t0[1])  # noqa: E731
    ya, yb = sorted((t0[1] + 0.15 * (t1[1] - t0[1]), t0[1] + 0.5 * (t1[1] - t0[1])))
    semi = []
    for y in range(max(0, int(ya)), min(H, int(yb) + 1)):
        x = int(round(float(eje(y))))
        if not (0 <= x < W) or not m[y, x]:
            continue
        fila = m[y]
        izq = x
        while izq > 0 and fila[izq - 1]:
            izq -= 1
        der = x
        while der < W - 1 and fila[der + 1]:
            der += 1
        semi.append(min(x - izq, der - x))
    if len(semi) < 3:
        return None
    hw = float(np.median(semi)) * 1.06 + 1
    abiertos = []
    for s in ("_i", "_d"):
        ib = idx.get("brazo" + s)
        if ib is None:
            continue
        b0, b1 = np.array(huesos[ib]["inicio"], float), np.array(huesos[ib]["fin"], float)
        ang = abs((math.degrees(math.atan2(b1[1] - b0[1], b1[0] - b0[0])) - 90 + 180) % 360 - 180)
        if ang < 25:  # brazo colgando: no aplica (las bolsas de la cadera, etc. siguen en el tronco)
            continue
        # (y límite = mitad del torso: la orilla de abajo de la manga, junto a la axila, también es del brazo)
        abiertos.append((ib, 1.0 if b0[0] >= float(eje(b0[1])) else -1.0, max(b0[1], (t0[1] + t1[1]) / 2), abs(b1[1] - b0[1])))
    return eje, hw, abiertos


def _mangas_abiertas(lab: np.ndarray, m: np.ndarray, huesos: list, radios: np.ndarray) -> np.ndarray:
    """Brazos en A o en T: la manga ancha (más gruesa que el brazo desnudo) quedaba como TORSO y al bajar el brazo
    se veía un "fantasma" de manga horizontal en el hombro. Todo lo que sale de la columna del tronco hacia el lado
    de un brazo abierto (arriba de la cadera) es de ese brazo (también la orilla que reclamaba la cabeza)."""
    col = _columna_tronco(m, huesos)
    if not col or not col[2]:
        return lab
    eje, hw, abiertos = col
    idx = {b["nombre"]: i for i, b in enumerate(huesos)}
    core = [idx[n] for n in ("torso", "pelvis", "cabeza", "cuello") if n in idx]
    out = lab.copy()
    yy, xx = np.nonzero(np.isin(lab, core))
    dx0 = xx - eje(yy)
    H_, W_ = m.shape
    for ib, lado, y0, alto in abiertos:
        ylim = y0 + 2.5 * float(radios[ib]) + 0.5 * alto
        # axila: primera fila (bajando desde el hombro) en que justo afuera de la columna ya no hay figura; lo de
        # abajo es el costado del tronco (la camisa que se abre), no la manga
        yb = int(round(float(huesos[ib]["inicio"][1])))
        for y in range(max(0, yb), min(H_, int(ylim) + 1)):
            x = int(round(float(eje(y)) + lado * (hw + 4)))
            if 0 <= x < W_ and not m[y, x]:
                ylim = min(ylim, y + 2)
                break
        sel = (dx0 * lado > hw) & (yy <= ylim)
        if not sel.any():
            continue
        # cada píxel al hueso más cercano de la cadena del brazo (brazo, antebrazo, mano)
        cadena, j = [ib], ib
        while True:
            hijos = [k for k, b in enumerate(huesos) if idx.get(b.get("padre")) == j]
            if not hijos:
                break
            j = hijos[0]
            cadena.append(j)
        P = np.stack([xx[sel], yy[sel]], 1).astype(float)
        D = []
        for k in cadena:
            a, c = np.array(huesos[k]["inicio"], float), np.array(huesos[k]["fin"], float)
            ab = c - a
            u = np.clip(((P - a) @ ab) / max(1e-9, ab @ ab), 0, 1)
            D.append(np.linalg.norm(P - (a + u[:, None] * ab), axis=1))
        out[yy[sel], xx[sel]] = np.array(cadena)[np.argmin(np.stack(D, 1), 1)]
    return out


def _nucleo_compacto(lab: np.ndarray, G: list, rad: np.ndarray, alfa: np.ndarray) -> np.ndarray:
    """El tronco (y la cabeza) no pueden tener astillas largas: los píxeles del núcleo fuera de la envolvente de su
    propia parte (tras quitar tiras finas) pasan a la extremidad más cercana. Evita tiras de manga pegadas al torso
    que se quedan quietas y se estiran como listones."""
    otros = np.isin(lab, [i for g in G[1:] for i in g])
    if not otros.any():
        return lab
    env = np.zeros(lab.shape, np.uint8)
    for i in G[0]:
        m = (lab == i).astype(np.uint8)
        if m.sum() < 20:
            continue
        k = max(3, int(rad[i] * 0.6)) | 1
        mo = cv2.morphologyEx(m, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
        n, et, st, _ = cv2.connectedComponentsWithStats(mo, connectivity=8)
        if n < 2:
            continue
        mayor = (et == 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA]))).astype(np.uint8)
        cnts, _ = cv2.findContours(mayor, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cv2.fillPoly(env, [cv2.convexHull(np.vstack(cnts))], 1)
    if not env.any():
        return lab
    env = cv2.dilate(env, np.ones((5, 5), np.uint8)) > 0
    malos = np.isin(lab, G[0]) & ~env & alfa
    if not malos.any():
        return lab
    out = lab.copy()
    dist, (iy, ix) = ndimage.distance_transform_edt(~otros, return_indices=True)
    # solo lo que está pegado a la extremidad (tiras de manga); un costado de la camisa lejos del brazo (pose T:
    # debajo de la axila) se queda en el tronco: si no, al levantar el brazo sale volando como una astilla
    rt = float(max((rad[i] for i in G[0]), default=10.0))
    malos &= dist <= max(6.0, 0.3 * rt)
    out[malos] = lab[iy[malos], ix[malos]]
    return out


def _limpiar_islas(lab: np.ndarray) -> np.ndarray:
    """Cada etiqueta conserva su componente más grande; las islas pasan a la etiqueta vecina más cercana."""
    out = lab.copy()
    malos = np.zeros(lab.shape, bool)
    for k in np.unique(lab[lab >= 0]):
        n, et, st, _ = cv2.connectedComponentsWithStats((lab == k).astype(np.uint8), connectivity=4)
        if n <= 2:
            continue
        mayor = 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA]))
        malos |= (et > 0) & (et != mayor)
    if malos.any():
        validos = (out >= 0) & ~malos
        _, (iy, ix) = ndimage.distance_transform_edt(~validos, return_indices=True)
        out[malos] = out[iy[malos], ix[malos]]
    return out


# ------------------------------------------------------------------ capas
def _sangrar(rgba: np.ndarray, radio: int = 6) -> np.ndarray:
    """Extiende el color de los píxeles visibles hacia los transparentes cercanos (alfa se queda en 0)."""
    vis = rgba[..., 3] > 0
    if not vis.any():
        return rgba
    d, (iy, ix) = ndimage.distance_transform_edt(~vis, return_indices=True)
    zona = (~vis) & (d <= radio)
    out = rgba.copy()
    out[..., :3][zona] = rgba[..., :3][iy[zona], ix[zona]]
    return out


def _cobertura(V: np.ndarray, T: np.ndarray, forma) -> np.ndarray:
    lienzo = np.zeros(forma, np.uint8)
    for tri in T:
        pts = np.round(V[tri] * 4).astype(np.int32)
        cv2.fillPoly(lienzo, [pts], 1, lineType=cv2.LINE_8, shift=2)
    return lienzo > 0


def _triangular_cubriendo(region: np.ndarray, huesos: list, paso: float | None) -> tuple[dict, float]:
    """Triangula la región dilatada y garantiza el 100 % de cobertura (centro de cada píxel visible dentro de un
    triángulo): los píxeles sueltos que queden en el borde se cubren con cuadritos extra (2 triángulos por grupo)."""
    mejor = None
    for extra in (2, 4, 7):
        ext = cv2.dilate(region.astype(np.uint8), np.ones((2 * extra + 1,) * 2, np.uint8))
        M = malla.triangular(ext, huesos, paso)
        falta = region & ~_cobertura(M["vertices"], M["triangulos"], region.shape)
        if mejor is None or falta.sum() < mejor[1].sum():
            mejor = (M, falta)
        if not falta.any():
            break
    M, falta = mejor
    cob = 1.0 - float(falta.sum()) / max(1, int(region.sum()))
    centros = np.zeros((0, 2))
    if falta.any():
        # parches chicos por baldosa de 6 px (nunca cajas largas que crucen otras partes); cada vértice del parche
        # toma la pieza de los píxeles que cubre (ver `centros`)
        V, T, C = [M["vertices"]], [M["triangulos"]], []
        base = len(M["vertices"])
        ys, xs = np.nonzero(falta)
        for (by, bx) in {(int(y) // 6, int(x) // 6) for y, x in zip(ys, xs)}:
            sel = (ys // 6 == by) & (xs // 6 == bx)
            x0, x1, y0, y1 = xs[sel].min(), xs[sel].max() + 1, ys[sel].min(), ys[sel].max() + 1
            V.append(np.array([[x0 - 0.6, y0 - 0.6], [x1 + 0.6, y0 - 0.6], [x1 + 0.6, y1 + 0.6], [x0 - 0.6, y1 + 0.6]]))
            C.append(np.repeat([[xs[sel].mean(), ys[sel].mean()]], 4, axis=0))
            T.append(np.array([[base, base + 1, base + 2], [base, base + 2, base + 3]]))
            base += 4
        M = {**M, "vertices": np.vstack(V), "triangulos": np.vstack(T)}
        centros = np.vstack(C)
    M["centros"] = centros
    return M, cob


def _smooth(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def construir(tex: np.ndarray, huesos: list, tipo: str = "humanoide", frente: float = 1.0, vista: str = "perfil",
              pixel: bool = False, recortado: bool = False) -> dict:
    """recortado=True (fotos): "títere recortado", piezas casi rígidas con giro en las articulaciones."""
    """Arma la malla por piezas. Devuelve {atlas, vertices, uv, triangulos, indices, valores, z, meta}."""
    tex = limpiar_alfa(tex, pixel)
    H, W = tex.shape[:2]
    alfa = tex[..., 3] > 0
    rad = pesos.radios(alfa, huesos)
    lab = etiquetas(alfa, huesos, rad, tex[..., :3])
    G = _grupos(huesos)
    nombres = [b["nombre"] for b in huesos]
    grupo_de = {i: g for g, lst in enumerate(G) for i in lst}
    # capas z: extremidades del lado lejano detrás del núcleo, las del lado cercano delante
    lejos = _lado_lejano(huesos, frente)
    z = []
    for n in nombres:
        if n.endswith(("_i", "_d")) and n.split("_")[0] not in NUCLEO:
            if vista == "frente":
                z.append(1 if not n.startswith(("muslo", "pierna", "pie")) else 0)
            else:
                z.append(-1 if n.endswith(lejos) else 1)
        else:
            z.append(0)
    frontales = {g for g, lst in enumerate(G) if g > 0 and max(z[i] for i in lst) > 0}
    lab = _nucleo_compacto(lab, G, rad, alfa)
    # relleno detrás: dentro de la envolvente del núcleo, lo que tapan las piezas del frente
    # relleno detrás: lo que tapan las piezas del FRENTE (brazos) dentro de la envolvente de las piezas de atrás
    # (tronco, cadera, piernas): al mover el brazo aparece ropa, no un hueco
    atras = [i for g, lst in enumerate(G) if g not in frontales for i in lst]
    fondo = np.isin(lab, atras) & alfa
    relleno = np.zeros_like(alfa)
    rt = float(max((rad[i] for i in G[0]), default=10.0))
    ny = nx = None
    if fondo.any() and frontales:
        d_f, (ny, nx) = ndimage.distance_transform_edt(~fondo, return_indices=True)
        tapado = np.isin(lab, [i for g in frontales for i in G[g]]) & alfa
        env = np.zeros(alfa.shape, np.uint8)
        for i in atras:  # envolvente de cada parte de atrás sin tiras finas (en una pose en T no quedan muñones)
            m = (lab == i).astype(np.uint8)
            if m.sum() < 20:
                continue
            k = max(3, int(rad[i] * 0.6)) | 1
            mo = cv2.morphologyEx(m, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
            n_, et, st, _ = cv2.connectedComponentsWithStats(mo, connectivity=8)
            if n_ > 1:
                mayor = (et == 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA]))).astype(np.uint8)
                cnts, _ = cv2.findContours(mayor, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                cv2.fillPoly(env, [cv2.convexHull(np.vstack(cnts))], 1)
        # huecos que quedan entre partes de atrás (cintura bajo las manos): también
        env = cv2.morphologyEx(env, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (int(rt) | 1, int(rt) | 1)))
        # + una franja corta pegada a lo de atrás aunque salga de la envolvente (brazos pegados al cuerpo)
        relleno = tapado & (((d_f <= 1.1 * rt) & (env > 0)) | (d_f <= 0.35 * rt))
        col = _columna_tronco(alfa, huesos)
        if col and col[2]:  # brazos abiertos (A/T): detrás de la manga solo hay fondo, no tronco
            eje, hw, abiertos = col
            ry, rx = np.nonzero(relleno)
            ylim = max(y0 + 2.5 * float(rad[ib]) + 0.5 * alto for ib, _, y0, alto in abiertos)
            fuera = (np.abs(rx - eje(ry)) > hw) & (ry <= ylim)
            relleno[ry[fuera], rx[fuera]] = False
    # traslape entre piezas: cada capa se extiende unos píxeles sobre sus vecinas (doble cobertura en las uniones,
    # sin costura semitransparente que deje ver el fondo)
    tras = max(2, int(round(min(H, W) / 300)))
    # atlas: una capa por grupo en una rejilla
    ng = len(G)
    cols = int(math.ceil(math.sqrt(ng)))
    filas = int(math.ceil(ng / cols))
    atlas = np.zeros((filas * H, cols * W, 4), np.uint8)
    Vs, UVs, Ts, Is, Ws, off, cob_min = [], [], [], [], [], 0, 1.0
    info = []
    paso = max(4.0, float(np.sqrt(alfa.sum() / 1100.0)))
    _col = _columna_tronco(alfa, huesos)
    brazos_abiertos = {ib for ib, *_ in (_col[2] if _col else [])}
    for g, lst in enumerate(G):
        propio = np.isin(lab, lst) & alfa
        propio = cv2.dilate(propio.astype(np.uint8), np.ones((2 * tras + 1,) * 2, np.uint8)).astype(bool) & alfa
        capa = np.zeros_like(tex)
        capa[propio] = tex[propio]
        region = propio.copy()
        if g == 0 and relleno.any():
            hueco = relleno & ~propio
            # color del tronco más cercano, suavizado (sin traer el fondo ni el color del brazo)
            rgb = tex[..., :3][ny, nx].astype(np.float32)
            k = max(3, int(rt * 0.35) | 1)
            rgb = cv2.GaussianBlur(rgb, (k, k), 0)
            capa[hueco, :3] = np.clip(rgb[hueco], 0, 255).astype(np.uint8)
            capa[hueco, 3] = 255
            fn = _relleno_ia()
            if fn:
                try:
                    ia = fn(capa.copy(), hueco.copy(), {"original": tex, "etiquetas": lab, "nombres": nombres,
                                                        "estilo": "pixel" if pixel else "auto"})
                    if ia is not None and getattr(ia, "shape", None) == capa.shape:
                        capa[hueco] = ia[hueco]
                except Exception:
                    pass
            region |= hueco
        if not region.any():
            continue
        capa = _sangrar(capa, 6)
        fy, fx = divmod(g, cols)
        atlas[fy * H:(fy + 1) * H, fx * W:(fx + 1) * W] = capa
        hs = [huesos[i] for i in lst]
        M, cob0 = _triangular_cubriendo(region, hs, paso)
        cob = float(_cobertura(M["vertices"], M["triangulos"], region.shape)[region].mean())
        cob_min = min(cob_min, cob)
        V = M["vertices"]
        # pieza de cada vértice: etiqueta del grupo más cercana
        dentro = np.isin(lab, lst)
        _, (iy, ix) = ndimage.distance_transform_edt(~dentro, return_indices=True)
        Vq = V.copy()
        nc = len(M.get("centros", []))
        if nc:
            Vq[-nc:] = M["centros"]  # los parches toman la pieza de los píxeles que tapan
        vi = np.clip(np.round(Vq).astype(int), 0, [W - 1, H - 1])
        parte = lab[iy[vi[:, 1], vi[:, 0]], ix[vi[:, 1], vi[:, 0]]]
        I, Wt = _pesos(V, parte, huesos, rad, set(lst), 1.0, abiertos=brazos_abiertos)
        Vs.append(V)
        UVs.append(V + np.array([fx * W, fy * H], float))
        Ts.append(M["triangulos"] + off)
        Is.append(I)
        Ws.append(Wt)
        off += len(V)
        info.append({"huesos": [nombres[i] for i in lst], "vertices": int(len(V)), "cobertura": round(cob, 5)})
    return {"atlas": atlas, "vertices": np.vstack(Vs), "uv": np.vstack(UVs), "triangulos": np.vstack(Ts),
            "indices": np.vstack(Is), "valores": np.vstack(Ws), "z": z, "textura_limpia": tex,
            "meta": {"metodo": "piezas", "modo": "recortado" if recortado else "piezas", "grupos": info, "relleno_px": int(relleno.sum()), "cobertura_min": round(cob_min, 5),
                     "capas": [cols, filas], "lado_lejano": lejos, "vista": vista}}


def _lado_lejano(huesos: list, frente: float) -> str:
    por = {b["nombre"]: b for b in huesos}
    for base in ("brazo", "muslo_del", "muslo"):
        a, d = por.get(base + "_i"), por.get(base + "_d")
        if a and d:
            return "_i" if a["inicio"][0] * frente > d["inicio"][0] * frente else "_d"
    return "_i" if frente >= 0 else "_d"


def _pesos(V: np.ndarray, parte: np.ndarray, huesos: list, rad: np.ndarray, grupo: set,
           escala: float = 1.0, abiertos: set | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Peso 1 a la pieza; mezcla corta con el padre alrededor de la articulación de inicio (y, dentro del grupo,
    los vértices del padre cerca de la articulación del hijo mezclan igual, para que no haya grietas)."""
    n = len(V)
    idx = {b["nombre"]: i for i, b in enumerate(huesos)}
    I = np.zeros((n, 4), int)
    Wt = np.zeros((n, 4))
    I[:, 0] = parte
    Wt[:, 0] = 1.0
    hijos = {}
    for i, b in enumerate(huesos):
        p = idx.get(b.get("padre"))
        if p is not None:
            hijos.setdefault(p, []).append(i)

    def radio_mezcla(i):
        n_ = huesos[i]["nombre"]
        L = float(np.linalg.norm(np.subtract(huesos[i]["fin"], huesos[i]["inicio"]))) or 1.0
        # las uniones SE ESTIRAN (piel/tela) en vez de abrirse: mezcla amplia en hombros, caderas, codos y rodillas;
        # manos, pies y cabeza siguen como bloque (mezcla corta)
        k = 0.5 if n_.startswith(RIGIDOS) else (1.3 if i in grupo and idx.get(huesos[i].get("padre")) not in grupo else 1.0)
        return float(np.clip(k * escala * rad[i], 2.0, 0.45 * L))

    for v in range(n):
        b = int(parte[v])
        cands = []
        p = idx.get(huesos[b].get("padre"))
        if p is not None:
            cands.append((b, p))
        for c in hijos.get(b, []):
            if c in grupo:
                cands.append((c, b))
        mejor = None
        for c, p_ in cands:
            J = np.array(huesos[c]["inicio"], float)
            d = np.array(huesos[c]["fin"], float) - J
            L = np.linalg.norm(d) or 1.0
            proy = float((V[v] - J) @ (d / L))
            r = radio_mezcla(c)
            if abs(proy) >= r or np.linalg.norm(V[v] - J) > 2.5 * max(r, rad[c]):
                continue
            s = float(_smooth((proy + r) / (2 * r)))
            if abiertos and c in abiertos:  # hombro de un brazo en A/T: la manga lejos del eje va entera con el brazo
                perp = float(np.linalg.norm((V[v] - J) - proy * d / L))
                s = max(s, float(_smooth((perp - 0.8 * rad[c]) / max(1.0, 0.6 * rad[c]))))
            if mejor is None or abs(proy) < mejor[0]:
                mejor = (abs(proy), c, p_, s)
        if mejor:
            _, c, p_, s = mejor
            I[v, 0], Wt[v, 0], I[v, 1], Wt[v, 1] = c, s, p_, 1 - s
    return I, Wt
