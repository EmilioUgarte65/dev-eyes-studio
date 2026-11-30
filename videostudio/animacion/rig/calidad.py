# -*- coding: utf-8 -*-
"""Calidad del rig 2D: validación de la pose de reposo + prueba automática de deformación → semáforo.

    evaluar(rig, carpeta) → {"estado": "listo" | "revisa" | "no_apto", "mensaje", "huesos": [...problemas],
                              "animaciones": {id: {ok, estiramiento_p99, pliegues, motivo}}, "cobertura", ...}

- Huesos: cada hueso debe caer DENTRO de la silueta (≥ 70 % de su largo) y, si hubo IA, con confianza ≥ 0.35 en
  sus articulaciones. Si no, se marca para corregirlo en el editor (arrastre guiado) antes de animar.
- Deformación: cada animación predeterminada compatible se muestrea en 10 tiempos con skinning lineal (igual que
  nucleo.js) y se mide el estiramiento de los triángulos (arista deformada / arista en reposo, p99), los pliegues
  (área invertida) y cuánta masa del NÚCLEO (torso, pelvis, cabeza) se mueve con una extremidad.
- Vista: con un personaje de frente, caminar/correr laterales no son aptas (se usan las variantes de frente).
"""
from __future__ import annotations

import json
import math
import os

import numpy as np
from PIL import Image

from . import clips as C

ESTIRA_OK, ESTIRA_MAL = 1.6, 3.0  # el usuario prefiere que las uniones se estiren a que se abran


def matrices(rig: dict, rot: dict, dx=0.0, dy=0.0, giro=0.0, ex=1.0, ey=1.0) -> list:
    """Matrices 3x3 por hueso (mismo orden que rig["huesos"]), como nucleo.matrices."""
    ax, ay = rig.get("ancla") or [rig["ancho"] / 2, rig["alto"] / 2]
    T = lambda x, y: np.array([[1, 0, x], [0, 1, y], [0, 0, 1.0]])  # noqa: E731
    R = lambda g: np.array([[math.cos(math.radians(g)), -math.sin(math.radians(g)), 0],  # noqa: E731
                            [math.sin(math.radians(g)), math.cos(math.radians(g)), 0], [0, 0, 1.0]])
    G = T(ax + dx, ay + dy) @ R(giro) @ np.diag([ex, ey, 1.0]) @ T(-ax, -ay)
    idx = {b["nombre"]: i for i, b in enumerate(rig["huesos"])}
    out = []
    for b in rig["huesos"]:
        ix, iy = b["inicio"]
        L = T(ix, iy) @ R(rot.get(b["nombre"], 0.0)) @ T(-ix, -iy)
        p = idx.get(b.get("padre"))
        out.append((out[p] if p is not None and p < len(out) else G) @ L)
    return out


def deformar(V: np.ndarray, I: np.ndarray, W: np.ndarray, M: list) -> np.ndarray:
    Mx = np.stack(M)  # (B,3,3)
    Vh = np.hstack([V, np.ones((len(V), 1))])
    out = np.zeros_like(V)
    for j in range(I.shape[1]):
        m = Mx[I[:, j]]  # (N,3,3)
        out += W[:, j:j + 1] * np.einsum("nij,nj->ni", m, Vh)[:, :2]
    return out


def _malla(rig: dict):
    V = np.array(rig["malla"]["vertices"], float).reshape(-1, 2)
    T = np.array(rig["malla"]["triangulos"], int).reshape(-1, 3)
    I = np.array(rig["pesos"]["indices"], int).reshape(-1, 4)
    W = np.array(rig["pesos"]["valores"], float).reshape(-1, 4)
    return V, T, I, W


def _aristas(P: np.ndarray, T: np.ndarray) -> np.ndarray:
    return np.stack([np.linalg.norm(P[T[:, a]] - P[T[:, b]], axis=1) for a, b in ((0, 1), (1, 2), (2, 0))], 1)


def _area(P: np.ndarray, T: np.ndarray) -> np.ndarray:
    a, b, c = P[T[:, 0]], P[T[:, 1]], P[T[:, 2]]
    return 0.5 * ((b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1]))


def huecos(P: np.ndarray, T: np.ndarray, marco: tuple, esc: float = 0.35, max_rel: float = 0.02,
           base: np.ndarray | None = None) -> tuple[int, np.ndarray]:
    """Píxeles vacíos ENCERRADOS dentro de la silueta deformada (grietas entre piezas), en un marco fijo
    (x0, y0, ancho, alto) del rig. Con `base` (máscara de huecos en reposo) solo cuentan los huecos NUEVOS.
    Los huecos grandes (un brazo en jarra) no cuentan: son fondo de verdad."""
    import cv2
    x0, y0, w, h = marco
    Q = np.round((P - [x0, y0]) * esc * 4).astype(np.int32)
    m = np.zeros((int(h * esc) + 2, int(w * esc) + 2), np.uint8)
    for q in Q[T]:
        cv2.fillConvexPoly(m, q, 1, shift=2)
    fuera = np.pad(1 - m, 1, constant_values=1)
    n, et, st, _ = cv2.connectedComponentsWithStats(fuera, connectivity=4)
    et = et[1:-1, 1:-1]
    area = float(m.sum()) or 1.0
    minimo = max(4, int(0.0004 * area))  # grietas sub-píxel del rasterizado no cuentan
    mask = np.zeros(m.shape, bool)
    total = 0
    cerca = cv2.dilate(base.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0 if base is not None else None
    for k in range(1, n):
        a = st[k, cv2.CC_STAT_AREA]
        if k == 1 or not (minimo <= a < max_rel * area):
            continue
        comp = et == k
        if not comp.any():
            continue
        x, y, w_, h_ = st[k, :4]
        sub = comp[y:y + h_, x:x + w_].astype(np.uint8)
        if cv2.distanceTransform(np.pad(sub, 1), cv2.DIST_L2, 3).max() > 3.0:
            continue  # abertura ancha (brazos sobre la cabeza, en jarra…): es fondo, no una grieta
        mask |= comp
        if cerca is not None and (comp & cerca).any():
            continue  # ya existía en reposo (hueco del dibujo)
        total += int(a)
    return total, mask


def _cubierta(P: np.ndarray, T: np.ndarray, marco: tuple, esc: float = 0.5) -> np.ndarray:
    import cv2
    x0, y0, w, h = marco
    Q = np.round((P - [x0, y0]) * esc * 4).astype(np.int32)
    m = np.zeros((int(h * esc) + 2, int(w * esc) + 2), np.uint8)
    for q in Q[T]:
        cv2.fillConvexPoly(m, q, 1, shift=2)
    return m > 0


def _en(m: np.ndarray, pts: np.ndarray, marco: tuple, esc: float = 0.5) -> np.ndarray:
    q = np.round((pts - [marco[0], marco[1]]) * esc).astype(int)
    ok = (q[:, 0] >= 0) & (q[:, 0] < m.shape[1]) & (q[:, 1] >= 0) & (q[:, 1] < m.shape[0])
    out = np.zeros(len(pts), bool)
    out[ok] = m[q[ok, 1], q[ok, 0]]
    return out


def _disco(J, r):
    g = np.arange(-r, r + 0.1, max(1.0, r / 6))
    X, Y = np.meshgrid(g, g)
    pts = np.stack([X.ravel(), Y.ravel()], 1)
    return J + pts[np.hypot(pts[:, 0], pts[:, 1]) <= r]


def muestras_uniones(rig: dict, V, T, marco) -> list:
    """Por articulación: radio del disco de prueba y su cobertura en reposo."""
    idx = {b["nombre"]: i for i, b in enumerate(rig["huesos"])}
    cub = _cubierta(V, T, marco)
    out = []
    for i, b in enumerate(rig["huesos"]):
        p = idx.get(b.get("padre"))
        if p is None:
            continue
        J = np.array(b["inicio"], float)
        L = float(np.linalg.norm(np.subtract(b["fin"], b["inicio"]))) or 1.0
        r = max(2.0, min(0.1 * L, 0.008 * rig["alto"]))
        f0 = float(_en(cub, _disco(J, r), marco).mean())
        if f0 > 0.6:
            out.append((i, p, J, r, f0))
    return out


def grietas(rig: dict, P, T, M: list, uniones: list, marco) -> int:
    """Uniones que se ABREN al deformar (la articulación posada deja de estar cubierta): cuenta muestras perdidas.
    El fondo real entre extremidades separadas no cuenta (no está en la articulación)."""
    cub = _cubierta(P, T, marco)
    n = 0
    for i, p, J, r, f0 in uniones:
        Jp = (M[p] @ np.array([J[0], J[1], 1.0]))[:2]
        pts = _disco(Jp, r)
        perd = f0 - float(_en(cub, pts, marco).mean())
        if perd > 0.25:  # abrirse de verdad (no el borde de la silueta que se corre un poco)
            n += int(round(perd * len(pts)))
    return n


def probar_clip(rig: dict, clip: dict, n: int = 10, malla=None, amplitud: float = 1.0, con_huecos: bool = True) -> dict:
    V, T, I, W = malla or _malla(rig)
    ancho, alto = float(rig.get("ancho", 1000)), float(rig.get("alto", 1000))
    marco = (-0.75 * ancho, -0.75 * alto, 2.5 * ancho, 2.5 * alto)
    uniones = muestras_uniones(rig, V, T, marco) if con_huecos else None
    max_h = 0
    L0 = _aristas(V, T)
    A0 = _area(V, T)
    ok_t = (L0.min(1) > 0.5) & (np.abs(A0) > 0.5)
    peor, pliegues = [], 0.0
    for k in range(n):
        t = clip["duracion"] * k / max(1, n - 1)
        p = C.aplicar_a_rig(clip, rig, t)
        if amplitud != 1.0:
            p["rot"] = {k: v * amplitud for k, v in p["rot"].items()}
            p.update(dx=p["dx"] * amplitud, dy=p["dy"] * amplitud, giro=p["giro"] * amplitud,
                     ex=1 + (p["ex"] - 1) * amplitud, ey=1 + (p["ey"] - 1) * amplitud)
        P = deformar(V, I, W, matrices(rig, p["rot"], p["dx"], p["dy"], p["giro"], p["ex"], p["ey"]))
        L = _aristas(P, T)
        est = (L / np.maximum(L0, 1e-6)).max(1)[ok_t]
        peor.append(float(np.percentile(est, 99)) if len(est) else 1.0)
        if con_huecos and k % 2 == 0:
            Mr = matrices(rig, p["rot"])  # sin mover la raíz
            max_h = max(max_h, grietas(rig, deformar(V, I, W, Mr), T, Mr, uniones, marco))
        A = _area(P, T)
        pliegues = max(pliegues, float(((np.sign(A) != np.sign(A0)) & ok_t & (np.abs(A0) > 4)).mean()))
    e = max(peor) if peor else 1.0
    ok = e <= ESTIRA_MAL and pliegues < 0.02 and max_h <= 0
    motivo = "" if ok else ("abre grietas en las uniones" if max_h > 0 else "estira demasiado la imagen" if e > ESTIRA_MAL else "pliega la malla")
    return {"ok": ok, "estiramiento_p99": round(e, 3), "pliegues": round(pliegues, 4), "grietas": int(max(0, max_h)), "huecos_px": int(max(0, max_h)), "motivo": motivo,
            "nivel": "bien" if e <= ESTIRA_OK and pliegues < 0.005 else ("aceptable" if ok else "mal")}


def nucleo_arrastrado(rig: dict, malla=None) -> float:
    """Fracción de vértices del núcleo (torso/pelvis/cabeza) con peso > 0.2 en una extremidad (0 = ideal)."""
    V, T, I, W = malla or _malla(rig)
    nombres = [b["nombre"] for b in rig["huesos"]]
    nuc = np.array([C.base_de(n) in ("pelvis", "torso", "cabeza", "lomo", "grupa") for n in nombres])
    dom = I[np.arange(len(I)), W.argmax(1)]
    es_nuc = nuc[dom]
    extr = ((~nuc[I]) & (W > 0.2)).any(1)
    return float((es_nuc & extr).mean()) if len(V) else 0.0


def huesos_fuera(rig: dict, alfa: np.ndarray | None) -> list[dict]:
    out = []
    conf = (rig.get("pose") or {}).get("puntajes") or {}
    for b in rig["huesos"]:
        if alfa is not None:
            a, c = np.array(b["inicio"], float), np.array(b["fin"], float)
            q = a + (c - a) * np.linspace(0.05, 0.95, 15)[:, None]
            qi = np.round(q).astype(int)
            h, w = alfa.shape
            ok = (qi[:, 0] >= 0) & (qi[:, 0] < w) & (qi[:, 1] >= 0) & (qi[:, 1] < h)
            dentro = np.zeros(len(q), bool)
            dentro[ok] = alfa[qi[ok, 1], qi[ok, 0]]
            frac = float(dentro.mean())
            if C.base_de(b["nombre"]).startswith(("cabeza", "mano", "pie")):
                continue  # huesos cortos de punta: su extremo cae en el borde por diseño
            if frac < 0.7:
                out.append({"hueso": b["nombre"], "problema": f"sale de la silueta ({frac:.0%} adentro)",
                            "sugerencia": "arrastra sus extremos sobre la extremidad real"})
    bajos = [k for k, v in conf.items() if v < 0.35 and k not in ("ojo_i", "ojo_d", "oreja_i", "oreja_d")]
    if bajos:
        out.append({"hueso": ", ".join(bajos), "problema": "la IA no está segura de estas articulaciones",
                    "sugerencia": "revisa su posición en el editor"})
    return out


def evaluar(rig: dict, carpeta: str | None = None, clips: list[dict] | None = None, alfa: np.ndarray | None = None) -> dict:
    if carpeta:
        for f in ("original.png", rig.get("textura", "textura.png")):
            ruta = os.path.join(carpeta, f)
            if os.path.isfile(ruta) and (f == "original.png" or not rig.get("malla", {}).get("uv")):
                alfa = np.array(Image.open(ruta).convert("RGBA"))[..., 3] > 0
                break
    malla = _malla(rig)
    probs = huesos_fuera(rig, alfa) if rig.get("tipo") != "objeto" else []
    if clips is None:
        clips = []
        tipos = C.compatibles(rig.get("tipo", "objeto"))
        d = C.carpeta()
        if os.path.isdir(d):
            for f in sorted(os.listdir(d)):
                if f.endswith(C.EXT):
                    with open(os.path.join(d, f), encoding="utf-8") as fh:
                        c = json.load(fh)
                    c["id"] = f[: -len(C.EXT)]
                    if c.get("tipo_rig", "humanoide") in tipos:
                        clips.append(c)
    anims = {}
    vista = rig.get("vista", "perfil")
    for c in clips:
        r = probar_clip(rig, c, malla=malla)
        if vista == "frente" and "locomoción" in c.get("etiquetas", []) and not c["id"].endswith("_frente"):
            r.update(ok=False, nivel="mal", motivo="es de perfil y el personaje está de frente: usa la versión de frente")
        if not r["ok"]:  # amplitud máxima con la que ya no rompe la imagen
            for a in (0.8, 0.65, 0.5, 0.35):
                r2 = probar_clip(rig, c, malla=malla, amplitud=a, con_huecos=r["huecos_px"] > 0)
                if r2["ok"]:
                    r["amplitud_segura"] = a
                    break
            else:
                r["amplitud_segura"] = 0.35
        anims[c["id"]] = r
    arr = nucleo_arrastrado(rig, malla)
    malas = [k for k, v in anims.items() if not v["ok"] and v.get("amplitud_segura", 0) < 0.5]
    cob = (rig.get("piezas") or {}).get("cobertura_min")
    fuera = [p for p in probs if "silueta" in p["problema"]]
    if any(C.base_de(p["hueso"]) in ("brazo", "antebrazo", "muslo", "pierna", "torso") for p in fuera):
        estado, msg = "no_apto", ("La pose detectada no coincide con la foto (brazos o piernas fuera de la silueta): "
                                  "corrige los huesos marcados en rojo antes de animar.")
    elif fuera:
        estado, msg = "revisa", "Revisa los huesos marcados antes de animar."
    elif arr > 0.05 or (anims and len(malas) > len(anims) / 2):
        estado, msg = "no_apto", "Este rig deforma mucho la imagen: rehazlo por piezas o usa movimientos sutiles."
    elif malas or probs:
        estado, msg = "revisa", f"Listo, pero {len(malas)} animaciones deforman demasiado la imagen (se suavizan solas)."
    else:
        estado, msg = "listo", "Listo para animar."
    seguras = {k: v["amplitud_segura"] for k, v in anims.items() if "amplitud_segura" in v}
    return {"estado": estado, "amplitud_segura": seguras, "mensaje": msg, "huesos": probs, "animaciones": anims, "no_apto_para": malas,
            "nucleo_arrastrado": round(arr, 4), "cobertura": cob, "metodo": rig.get("pesos", {}).get("metodo"),
            "vista": vista, "estilo": rig.get("estilo"),
            "aviso_persona": "Es una foto de una persona real: necesitas su permiso para animar su imagen."
            if rig.get("estilo") == "foto" else None}
