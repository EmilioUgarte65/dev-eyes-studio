"""Expresiones faciales y CAPA DE EMOCIÓN para la postura (la misma tabla vive en app/static/anim/caras/expresiones.js;
`tests/test_caras.py` comprueba que coinciden).

Cara (valores para mezclar con el visema):
    boca: {curva (-1 triste … +1 sonrisa), abre (extra en reposo), ancho, ladeo (-1..1, hacia un lado)}
    cejas: {alto (-1 bajas … +1 altas), angulo (+ = interior arriba / tristeza; - = interior abajo / enojo)}
    ojos: {abre (0 cerrados … 1 normal … 1.3 muy abiertos), pupila (escala), mirada [x, y] por defecto, rubor (0-1)}
Postura (capa de emoción que el rig suma a CUALQUIER animación; términos semánticos, el rig pone el signo según
hacia dónde mira el personaje):
    cabeza (grados, + = hacia abajo/adelante), torso (grados, + = encorvado), hombros (0-1, + = caídos),
    velocidad (× de la animación), amplitud (×), rebote (× del rebote vertical), temblor (grados a 9 Hz)
"""
from __future__ import annotations

EXPRESIONES: dict[str, dict] = {
    "normal": {"boca": {"curva": 0.0, "abre": 0.0, "ancho": 0.0, "ladeo": 0.0}, "cejas": {"alto": 0.0, "angulo": 0.0},
               "ojos": {"abre": 1.0, "pupila": 1.0, "mirada": [0, 0], "rubor": 0.0},
               "postura": {"cabeza": 0, "torso": 0, "hombros": 0.0, "velocidad": 1.0, "amplitud": 1.0, "rebote": 1.0, "temblor": 0.0}},
    "feliz": {"boca": {"curva": 0.8, "abre": 0.1, "ancho": 0.35, "ladeo": 0.0}, "cejas": {"alto": 0.35, "angulo": 0.0},
              "ojos": {"abre": 0.85, "pupila": 1.0, "mirada": [0, 0], "rubor": 0.15},
              "postura": {"cabeza": -5, "torso": -3, "hombros": -0.2, "velocidad": 1.15, "amplitud": 1.15, "rebote": 1.3, "temblor": 0.0}},
    "triste": {"boca": {"curva": -0.8, "abre": 0.0, "ancho": -0.1, "ladeo": 0.0}, "cejas": {"alto": 0.1, "angulo": 0.9},
               "ojos": {"abre": 0.7, "pupila": 1.0, "mirada": [0, 0.5], "rubor": 0.0},
               "postura": {"cabeza": 14, "torso": 8, "hombros": 0.8, "velocidad": 0.75, "amplitud": 0.7, "rebote": 0.5, "temblor": 0.0}},
    "enojado": {"boca": {"curva": -0.5, "abre": 0.0, "ancho": 0.15, "ladeo": 0.0}, "cejas": {"alto": -0.7, "angulo": -1.0},
                "ojos": {"abre": 0.75, "pupila": 0.85, "mirada": [0, 0], "rubor": 0.25},
                "postura": {"cabeza": 7, "torso": 5, "hombros": -0.3, "velocidad": 1.1, "amplitud": 1.1, "rebote": 0.8, "temblor": 0.3}},
    "sorprendido": {"boca": {"curva": 0.0, "abre": 0.6, "ancho": -0.3, "ladeo": 0.0}, "cejas": {"alto": 1.0, "angulo": 0.2},
                    "ojos": {"abre": 1.3, "pupila": 0.8, "mirada": [0, 0], "rubor": 0.0},
                    "postura": {"cabeza": -8, "torso": -6, "hombros": -0.4, "velocidad": 1.0, "amplitud": 1.0, "rebote": 1.0, "temblor": 0.0}},
    "asustado": {"boca": {"curva": -0.4, "abre": 0.3, "ancho": 0.4, "ladeo": 0.0}, "cejas": {"alto": 0.8, "angulo": 0.8},
                 "ojos": {"abre": 1.25, "pupila": 0.7, "mirada": [-0.4, 0], "rubor": 0.0},
                 "postura": {"cabeza": 6, "torso": 7, "hombros": -0.5, "velocidad": 1.2, "amplitud": 0.8, "rebote": 0.6, "temblor": 1.2}},
    "enamorado": {"boca": {"curva": 0.6, "abre": 0.05, "ancho": 0.2, "ladeo": 0.0}, "cejas": {"alto": 0.4, "angulo": 0.4},
                  "ojos": {"abre": 0.8, "pupila": 1.25, "mirada": [0.3, -0.2], "rubor": 0.9},
                  "postura": {"cabeza": -6, "torso": -2, "hombros": 0.0, "velocidad": 0.9, "amplitud": 1.0, "rebote": 1.1, "temblor": 0.0}},
    "pensativo": {"boca": {"curva": -0.15, "abre": 0.0, "ancho": -0.2, "ladeo": 0.6}, "cejas": {"alto": 0.2, "angulo": -0.4},
                  "ojos": {"abre": 0.85, "pupila": 1.0, "mirada": [0.6, -0.7], "rubor": 0.0},
                  "postura": {"cabeza": 5, "torso": 2, "hombros": 0.1, "velocidad": 0.85, "amplitud": 0.8, "rebote": 0.7, "temblor": 0.0}},
}
# sinónimos que escribe la IA o vienen de los globos (amor/grito/susurro/pensamiento)
ALIAS = {"alegre": "feliz", "contento": "feliz", "celebrar": "feliz", "amor": "enamorado", "enamorada": "enamorado",
         "grito": "enojado", "enojada": "enojado", "molesto": "enojado", "furioso": "enojado", "sorpresa": "sorprendido",
         "sorprendida": "sorprendido", "miedo": "asustado", "asustada": "asustado", "nervioso": "asustado",
         "pensamiento": "pensativo", "duda": "pensativo", "pensativa": "pensativo", "triste": "triste", "tristeza": "triste",
         "susurro": "normal", "neutral": "normal", "neutro": "normal", "": "normal"}


def nombre(emocion: str | None) -> str:
    e = (emocion or "normal").strip().lower()
    return e if e in EXPRESIONES else ALIAS.get(e, "normal")


def _mezcla(a, b, w):
    if isinstance(a, list):
        return [x + (y - x) * w for x, y in zip(a, b)]
    return a + (b - a) * w


def expresion(emocion: str | None, intensidad: float = 1.0) -> dict:
    """Expresión completa (cara + postura) escalada por intensidad (0 = normal, 1 = tabla, >1 exagerada)."""
    n, e = EXPRESIONES["normal"], EXPRESIONES[nombre(emocion)]
    return {g: {k: _mezcla(n[g][k], e[g][k], float(intensidad)) for k in e[g]} for g in e}


def capa_emocion(emocion: str | None, intensidad: float = 1.0) -> dict:
    """Solo la postura (para el agente de rig: se suma a cualquier clip)."""
    return expresion(emocion, intensidad)["postura"]


def tramos_desde_dialogos(dialogos: list, por_defecto: str = "normal", fundido: float = 0.3) -> list[dict]:
    """[{t, hasta, emocion}] (o (t0, t1, emocion)) → tramos normalizados [{desde, hasta, emocion, intensidad, fundido}]."""
    out = []
    for d in dialogos:
        if isinstance(d, dict):
            a, b, e, i = d.get("desde", d.get("t", 0)), d.get("hasta"), d.get("emocion"), d.get("intensidad", 1.0)
        else:
            a, b, e = d[0], d[1], d[2]
            i = d[3] if len(d) > 3 else 1.0
        e = nombre(e)
        if e == por_defecto:
            continue
        out.append({"desde": round(float(a), 3), "hasta": None if b is None else round(float(b), 3), "emocion": e,
                    "intensidad": float(i), "fundido": fundido})
    return out


def emocion_en(tramos: list, t: float, base: str = "normal") -> list[tuple[str, float]]:
    """Pesos [(emocion, peso)] activos en t (con fundido de entrada y salida). La misma regla en JS."""
    out = []
    for tr in tramos or []:
        a = float(tr.get("desde", 0))
        b = tr.get("hasta")
        b = float("inf") if b is None else float(b)
        f = max(1e-3, float(tr.get("fundido", 0.3)))
        if t < a - 1e-9 or t > b + f:
            continue
        w = min(1.0, (t - a) / f + 0.0) if t < a + f else 1.0
        if t > b:
            w *= max(0.0, 1 - (t - b) / f)
        out.append((nombre(tr.get("emocion")), w * float(tr.get("intensidad", 1.0))))
    return out or [(nombre(base), 1.0)]


__all__ = ["EXPRESIONES", "ALIAS", "nombre", "expresion", "capa_emocion", "tramos_desde_dialogos", "emocion_en"]
