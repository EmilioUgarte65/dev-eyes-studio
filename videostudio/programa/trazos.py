# -*- coding: utf-8 -*-
"""Trazos a mano para el recorrido: rectángulos, círculos, flechas, líneas, una palabra corta escrita a mano y
trazos libres. Todo en px CSS de la pantalla; cada trazo es una lista de «golpes» (el mouse baja, se mueve y sube)
con puntos densos y suaves (Catmull-Rom), un temblor leve y determinista (como una mano) y velocidad de mano
(arranca y frena suave: perfil de jerk mínimo).

    from videostudio.programa import trazos as T
    golpes = T.forma("rect", (100, 100, 300, 160), modo="contorno")      # [[(x, y), ...], ...]
    golpes = T.forma("palabra", (100, 300, 260, 90), texto="Hola")
    T.muestrear(golpes, dur=1.2, fps=30, sub=4)   # [(t, x, y, abajo), ...] para cada submovimiento

En modo «arrastre» (cuando la app tiene la herramienta de esa forma activa) el golpe es UNO: de una esquina a la
otra (rect/elipse) o de la cola a la punta (flecha/línea), que es como se dibuja con esas herramientas.
"""
from __future__ import annotations

import math
import random

# letras a mano: golpes en una caja de 1 de alto (0 = arriba, 1 = renglón) y su ancho
_GLIFOS: dict[str, tuple[float, list[list[tuple[float, float]]]]] = {
    "a": (0.62, [[(0.47, 0.56), (0.32, 0.46), (0.12, 0.55), (0.05, 0.78), (0.18, 0.99), (0.40, 0.92), (0.48, 0.70),
                  (0.48, 0.47), (0.48, 0.90), (0.56, 1.0)]]),
    "b": (0.58, [[(0.07, 0.0), (0.06, 1.0)], [(0.06, 0.70), (0.24, 0.47), (0.46, 0.60), (0.46, 0.86), (0.25, 1.0),
                                               (0.07, 0.93)]]),
    "c": (0.52, [[(0.45, 0.55), (0.28, 0.46), (0.09, 0.56), (0.05, 0.80), (0.22, 1.0), (0.46, 0.93)]]),
    "d": (0.62, [[(0.47, 0.56), (0.32, 0.46), (0.12, 0.55), (0.05, 0.78), (0.18, 0.99), (0.40, 0.92), (0.48, 0.70)],
                 [(0.49, 0.0), (0.49, 0.92), (0.56, 1.0)]]),
    "e": (0.55, [[(0.08, 0.74), (0.47, 0.72), (0.42, 0.52), (0.26, 0.46), (0.08, 0.57), (0.05, 0.80), (0.20, 0.99),
                  (0.46, 0.94)]]),
    "h": (0.6, [[(0.07, 0.0), (0.06, 1.0)], [(0.06, 0.64), (0.26, 0.46), (0.46, 0.54), (0.49, 1.0)]]),
    "i": (0.26, [[(0.09, 0.47), (0.09, 1.0)], [(0.09, 0.27), (0.10, 0.30)]]),
    "l": (0.3, [[(0.09, 0.0), (0.08, 0.93), (0.18, 1.0)]]),
    "m": (0.78, [[(0.05, 0.47), (0.05, 1.0)], [(0.05, 0.62), (0.19, 0.46), (0.34, 0.55), (0.36, 1.0)],
                 [(0.36, 0.62), (0.51, 0.46), (0.66, 0.55), (0.68, 1.0)]]),
    "n": (0.58, [[(0.06, 0.47), (0.06, 1.0)], [(0.06, 0.63), (0.24, 0.46), (0.44, 0.55), (0.47, 1.0)]]),
    "o": (0.6, None),        # elipse (se arma abajo)
    "r": (0.42, [[(0.06, 0.47), (0.06, 1.0)], [(0.06, 0.66), (0.18, 0.49), (0.37, 0.47)]]),
    "s": (0.5, [[(0.43, 0.53), (0.28, 0.45), (0.10, 0.52), (0.14, 0.68), (0.38, 0.78), (0.44, 0.92), (0.26, 1.0),
                 (0.05, 0.94)]]),
    "t": (0.42, [[(0.19, 0.12), (0.18, 0.92), (0.30, 1.0), (0.40, 0.95)], [(0.04, 0.46), (0.38, 0.46)]]),
    "u": (0.58, [[(0.06, 0.47), (0.07, 0.86), (0.23, 1.0), (0.42, 0.90), (0.48, 0.47)], [(0.48, 0.47), (0.49, 1.0)]]),
    "v": (0.54, [[(0.03, 0.47), (0.26, 1.0), (0.50, 0.47)]]),
    "!": (0.24, [[(0.09, 0.0), (0.09, 0.70)], [(0.09, 0.95), (0.10, 0.99)]]),
    "¡": (0.24, [[(0.09, 0.30), (0.10, 0.34)], [(0.09, 0.50), (0.09, 1.0)]]),
    " ": (0.36, []),
}
LETRAS = "".join(sorted(k for k in _GLIFOS if k != " ")) + " (y espacio)"


def letras_validas(texto: str) -> bool:
    return all(c.lower() in _GLIFOS for c in texto)


def _glifo(c: str) -> tuple[float, list]:
    ancho, golpes = _GLIFOS[c]
    if golpes is None:              # «o»: una vuelta (contra reloj, como se escribe) y un poquito más
        golpes = [[(0.30 + 0.25 * math.cos(-math.pi / 2 - 2 * math.pi * k / 24 * 1.04),
                    0.73 + 0.27 * math.sin(-math.pi / 2 - 2 * math.pi * k / 24 * 1.04)) for k in range(25)]]
    return ancho, golpes


# ====================================================================== curvas
def catmull(puntos: list[tuple[float, float]], por_tramo: int = 10) -> list[tuple[float, float]]:
    """Curva suave que pasa por los puntos (Catmull-Rom centrípeta simplificada, uniforme)."""
    if len(puntos) < 3:
        if len(puntos) == 2:
            (x0, y0), (x1, y1) = puntos
            n = max(2, por_tramo)
            return [(x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n) for k in range(n + 1)]
        return list(puntos)
    p = [puntos[0]] + list(puntos) + [puntos[-1]]
    out = []
    for i in range(1, len(p) - 2):
        p0, p1, p2, p3 = p[i - 1], p[i], p[i + 1], p[i + 2]
        for k in range(por_tramo):
            t = k / por_tramo
            t2, t3 = t * t, t * t * t
            out.append(tuple(0.5 * ((2 * p1[j]) + (-p0[j] + p2[j]) * t + (2 * p0[j] - 5 * p1[j] + 4 * p2[j] - p3[j]) * t2
                                    + (-p0[j] + 3 * p1[j] - 3 * p2[j] + p3[j]) * t3) for j in (0, 1)))
    out.append(tuple(puntos[-1]))
    return out


def recta(puntos: list[tuple[float, float]], paso: float = 4.0) -> list[tuple[float, float]]:
    """Polilínea muestreada cada `paso` px (esquinas firmes, como un rectángulo a mano)."""
    out = [tuple(puntos[0])]
    for (x0, y0), (x1, y1) in zip(puntos, puntos[1:]):
        n = max(1, int(math.hypot(x1 - x0, y1 - y0) / paso))
        out += [(x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n) for k in range(1, n + 1)]
    return out


def temblor(puntos: list[tuple[float, float]], amp: float, semilla: int = 7) -> list[tuple[float, float]]:
    """Ondulación leve perpendicular al trazo (determinista): se ve dibujado a mano, no por regla."""
    if amp <= 0 or len(puntos) < 3:
        return puntos
    rnd = random.Random(semilla)
    f1, f2 = rnd.uniform(0.7, 1.3), rnd.uniform(2.1, 3.3)
    fase1, fase2 = rnd.uniform(0, 6.28), rnd.uniform(0, 6.28)
    largo = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(puntos, puntos[1:])) or 1.0
    out, s = [], 0.0
    for k, (x, y) in enumerate(puntos):
        if k:
            s += math.hypot(x - puntos[k - 1][0], y - puntos[k - 1][1])
        a, b = puntos[max(0, k - 1)], puntos[min(len(puntos) - 1, k + 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        n = math.hypot(dx, dy) or 1.0
        u = s / largo
        d = amp * (0.6 * math.sin(2 * math.pi * f1 * u + fase1) + 0.4 * math.sin(2 * math.pi * f2 * u + fase2))
        d *= math.sin(math.pi * min(1.0, u * 6)) if u < 1 / 6 else 1.0      # sin temblor justo al empezar
        out.append((x - dy / n * d, y + dx / n * d))
    return out


# ====================================================================== formas
def forma(tipo: str, caja: tuple[float, float, float, float], *, modo: str = "contorno", texto: str = "",
          puntos: list | None = None, semilla: int = 7) -> list[list[tuple[float, float]]]:
    """Golpes (listas de puntos en px CSS) de una forma dentro de `caja` = (x, y, ancho, alto)."""
    x, y, w, h = (float(v) for v in caja)
    amp = max(0.6, min(2.2, min(w, h) * 0.012))
    if tipo == "libre":
        return [temblor(catmull([tuple(p) for p in puntos or []], 8), amp * 0.5, semilla)]
    if modo == "arrastre" and tipo in ("rect", "elipse"):
        # con la herramienta de la app: de una esquina a la contraria, con un arco leve de mano
        return [catmull([(x, y), (x + w * 0.55, y + h * 0.42), (x + w, y + h)], 12)]
    if modo == "arrastre" and tipo in ("flecha", "linea"):
        a, b = _extremos(x, y, w, h)
        medio = ((a[0] + b[0]) / 2 + (b[1] - a[1]) * 0.04, (a[1] + b[1]) / 2 - (b[0] - a[0]) * 0.04)
        return [catmull([a, medio, b], 12)]
    if tipo == "rect":
        sobra = min(w, h) * 0.06
        esquinas = [(x, y), (x + w, y + 0.6), (x + w - 0.8, y + h), (x + 0.6, y + h - 0.6), (x - 0.4, y - sobra * 0.2),
                    (x + sobra, y + 0.3)]
        return [temblor(recta(esquinas, 3.0), amp, semilla)]
    if tipo == "elipse":
        cx, cy, rx, ry = x + w / 2, y + h / 2, w / 2, h / 2
        pts = [(cx + rx * math.cos(-2.3 + 2 * math.pi * 1.06 * k / 72), cy + ry * math.sin(-2.3 + 2 * math.pi * 1.06 * k / 72))
               for k in range(73)]
        return [temblor(pts, amp, semilla)]
    if tipo in ("flecha", "linea"):
        a, b = _extremos(x, y, w, h)
        medio = ((a[0] + b[0]) / 2 + (b[1] - a[1]) * 0.05, (a[1] + b[1]) / 2 - (b[0] - a[0]) * 0.05)
        golpes = [temblor(catmull([a, medio, b], 14), amp * 0.6, semilla)]
        if tipo == "flecha":
            ang = math.atan2(b[1] - medio[1], b[0] - medio[0])
            largo = max(10.0, min(math.hypot(b[0] - a[0], b[1] - a[1]) * 0.22, 46.0))
            ala1 = (b[0] - largo * math.cos(ang - 0.5), b[1] - largo * math.sin(ang - 0.5))
            ala2 = (b[0] - largo * math.cos(ang + 0.5), b[1] - largo * math.sin(ang + 0.5))
            golpes.append(recta([ala1, b, ala2], 2.5))
        return golpes
    if tipo == "palabra":
        return palabra(texto, (x, y, w, h), semilla=semilla)
    raise ValueError(f"forma desconocida: {tipo}")


def _extremos(x, y, w, h):
    """Flecha y línea: de izquierda a derecha si la caja es ancha; de arriba a abajo si es alta."""
    if w >= h:
        return (x, y + h / 2), (x + w, y + h / 2)
    return (x + w / 2, y), (x + w / 2, y + h)


def palabra(texto: str, caja, *, semilla: int = 7) -> list[list[tuple[float, float]]]:
    """La palabra escrita a mano dentro de la caja (centrada, un poco inclinada)."""
    x, y, w, h = (float(v) for v in caja)
    letras = [c.lower() for c in texto if c.lower() in _GLIFOS]
    ancho_total = sum(_GLIFOS[c][0] for c in letras) + 0.06 * max(0, len(letras) - 1)
    if not letras or ancho_total <= 0:
        return []
    esc = min(h, w / ancho_total)
    x0 = x + (w - ancho_total * esc) / 2
    y0 = y + (h - esc) / 2
    rnd = random.Random(semilla)
    golpes = []
    cur = x0
    for c in letras:
        ancho, gs = _glifo(c)
        dy = rnd.uniform(-0.03, 0.03) * esc
        for g in gs:
            pts = [(cur + (gx + (1 - gy) * 0.12) * esc, y0 + gy * esc + dy) for gx, gy in g]
            golpes.append(temblor(catmull(pts, 8), max(0.4, esc * 0.006), semilla + len(golpes)))
        cur += (ancho + 0.06) * esc
    return [g for g in golpes if g]


def caja_de(golpes: list[list[tuple[float, float]]]) -> tuple[float, float, float, float] | None:
    pts = [p for g in golpes for p in g]
    if not pts:
        return None
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)


# ====================================================================== tiempo
def jerk_minimo(u: float) -> float:
    u = max(0.0, min(1.0, u))
    return u * u * u * (10 - 15 * u + 6 * u * u)


def _largo(g):
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(g, g[1:]))


def _en(g, s):
    """Punto a la distancia `s` sobre la polilínea g."""
    acc = 0.0
    for a, b in zip(g, g[1:]):
        d = math.hypot(b[0] - a[0], b[1] - a[1])
        if acc + d >= s and d > 0:
            k = (s - acc) / d
            return a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k
        acc += d
    return g[-1]


def muestrear(golpes: list[list[tuple[float, float]]], dur: float, fps: int = 30, sub: int = 4,
              pausa: float = 0.12) -> list[list[tuple[float, float, bool, str]]]:
    """Reparte los golpes en `dur` segundos: por cada cuadro, la lista de submovimientos (x, y, abajo, evento) donde
    evento es "baja" (mouse.down), "sube" (mouse.up) o "" (mover). Entre golpes el mouse viaja levantado `pausa` s.
    Cada golpe va con velocidad de mano (jerk mínimo). Siempre termina con el mouse arriba."""
    golpes = [g for g in golpes if len(g) >= 2]
    if not golpes:
        return []
    n_cuadros = max(1, int(round(dur * fps)))
    largos = [max(1.0, _largo(g)) for g in golpes]
    viajes = len(golpes) - 1
    t_viaje = min(pausa, dur * 0.3 / max(1, viajes)) if viajes else 0.0
    t_trazo = max(0.05, dur - t_viaje * viajes)
    tiempos = [t_trazo * l / sum(largos) for l in largos]
    tramos, t = [], 0.0          # (t0, t1, "golpe"|"viaje", golpe | (a, b))
    for k, g in enumerate(golpes):
        tramos.append((t, t + tiempos[k], "golpe", g))
        t += tiempos[k]
        if k < viajes:
            tramos.append((t, t + t_viaje, "viaje", (g[-1], golpes[k + 1][0])))
            t += t_viaje
    escala = dur / max(1e-9, t)
    tramos = [(a * escala, b * escala, tipo, d) for a, b, tipo, d in tramos]
    transiciones = []
    for a, b, tipo, g in tramos:
        if tipo == "golpe":
            transiciones += [(a, 0, "baja", g[0]), (b, 1, "sube", g[-1])]
    transiciones.sort(key=lambda x: (x[0], x[1]))

    def pos(tt):
        for a, b, tipo, d in tramos:
            if tt <= b + 1e-9:
                break
        u = max(0.0, min(1.0, (tt - a) / max(1e-9, b - a)))
        if tipo == "golpe":
            x, y = _en(d, jerk_minimo(u) * _largo(d))
            return x, y, True
        (x0, y0), (x1, y1) = d
        k = jerk_minimo(u)
        return x0 + (x1 - x0) * k, y0 + (y1 - y0) * k - math.sin(math.pi * u) * 6, False

    cuadros, k_tr, abajo = [], 0, False
    for i in range(1, n_cuadros + 1):
        movs = []
        for j in range(1, sub + 1):
            tt = dur * ((i - 1) + j / sub) / n_cuadros
            while k_tr < len(transiciones) and transiciones[k_tr][0] <= tt + 1e-9:
                _t, _o, ev, p = transiciones[k_tr]
                if ev == "baja":
                    movs += [(p[0], p[1], False, ""), (p[0], p[1], True, "baja")]
                    abajo = True
                else:
                    movs += [(p[0], p[1], True, ""), (p[0], p[1], False, "sube")]
                    abajo = False
                k_tr += 1
            x, y, en_golpe = pos(tt)
            movs.append((x, y, abajo and en_golpe, ""))
        cuadros.append(movs)
    while k_tr < len(transiciones):         # por redondeo: que ningún golpe se quede con el mouse abajo
        _t, _o, ev, p = transiciones[k_tr]
        cuadros[-1] += ([(p[0], p[1], False, ""), (p[0], p[1], True, "baja")] if ev == "baja"
                        else [(p[0], p[1], True, ""), (p[0], p[1], False, "sube")])
        k_tr += 1
    return cuadros


def camino_mano(a: tuple[float, float], b: tuple[float, float], n: int, semilla: int = 3) -> list[tuple[float, float]]:
    """n puntos del cursor de `a` a `b` como una mano: arco leve (Bézier cúbica), arranca suave, frena al llegar
    y se asienta (un poquito de sobrepaso que regresa)."""
    rnd = random.Random(semilla)
    (x0, y0), (x1, y1) = a, b
    d = math.hypot(x1 - x0, y1 - y0)
    if n <= 0:
        return []
    if d < 1:
        return [b] * n
    nx, ny = -(y1 - y0) / d, (x1 - x0) / d
    arco = d * rnd.uniform(0.06, 0.12) * (1 if rnd.random() < 0.6 else -1)
    c1 = (x0 + (x1 - x0) * 0.3 + nx * arco, y0 + (y1 - y0) * 0.3 + ny * arco)
    c2 = (x0 + (x1 - x0) * 0.75 + nx * arco * 0.5, y0 + (y1 - y0) * 0.75 + ny * arco * 0.5)
    out = []
    for k in range(1, n + 1):
        u = k / n
        s = jerk_minimo(min(1.0, u * 1.06))            # llega un poco antes y se asienta con un sobrepaso mínimo
        if u > 0.94:
            s += 0.012 * math.sin(math.pi * (u - 0.94) / 0.06)
        s = max(0.0, min(1.012, s))
        m = 1 - s
        x = m ** 3 * x0 + 3 * m * m * s * c1[0] + 3 * m * s * s * c2[0] + s ** 3 * x1
        y = m ** 3 * y0 + 3 * m * m * s * c1[1] + 3 * m * s * s * c2[1] + s ** 3 * y1
        out.append((x, y))
    out[-1] = b
    return out
