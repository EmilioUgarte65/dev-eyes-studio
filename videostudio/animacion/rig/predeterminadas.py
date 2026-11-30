# -*- coding: utf-8 -*-
"""Genera la biblioteca de animaciones predeterminadas en assets/animaciones/ (clips de-anim + GIF + PNG).

- Las procedurales de anim/rig/nucleo.js (idle, respirar, caminar, correr, saltar, saludar, bailar, ondear, rebotar)
  se HORNEAN cuadro a cuadro con Node sobre el esqueleto canónico y se reducen (Ramer-Douglas-Peucker).
- Las nuevas (celebrar, señalar, aplaudir, agacharse, golpear con martillo, lanzar, caer, sentarse, pensar,
  asentir, negar, victoria, latir) se escriben como POSES CLAVE; `suelo=True` baja/sube la raíz para que los pies
  queden en el piso (cinemática directa sobre el esqueleto canónico).

    python -m videostudio.animacion.rig.predeterminadas [--solo caminar,celebrar] [--carpeta DIR]
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import tempfile

import numpy as np

from . import clips as C

AQUI = os.path.dirname(os.path.abspath(__file__))

# ------------------------------------------------------------------ procedurales (horneadas)
# id: (nombre, anim de nucleo.js, duración, rig, bucle, bucle_desde, etiquetas, descripción, extra)
PROCEDURALES = {
    "idle": ("Reposo (idle)", "idle", 6.4, "humano", True, 0, ["reposo", "bucle"],
             "Respira y mueve apenas cabeza y torso.", {}),
    "respirar": ("Respirar", "respirar", 3.2, "humano", True, 0, ["reposo", "bucle"], "Respiración suave.", {}),
    "caminar": ("Caminar", "caminar", 1.1, "humano", True, 0, ["locomoción", "bucle"], "Ciclo de caminata en el lugar (de perfil).",
                {"variantes": {"frente": "caminar_frente"}}),
    "correr": ("Correr", "correr", 0.66, "humano", True, 0, ["locomoción", "bucle"], "Ciclo de carrera en el lugar (de perfil).",
               {"variantes": {"frente": "correr_frente"}}),
    "saltar": ("Saltar", "saltar", 1.6, "humano", True, 0, ["locomoción", "salto", "bucle"],
               "Se agacha, despega, vuela y cae.", {"eventos": [{"t": 0.48, "nombre": "despega"}, {"t": 1.28, "nombre": "aterriza"}],
                                                   "variantes": {"frente": "saltar_frente"}}),
    "saludar": ("Saludar", "saludar", 0.35 + 5 / 2.4, "humano", True, 0.35, ["gesto", "bucle"],
                "Levanta el brazo del frente y saluda.", {}),
    "bailar": ("Bailar al beat", "bailar", 1.0, "humano", True, 0, ["baile", "al beat", "bucle"],
               "Paso de baile de 2 beats; se sincroniza con el ritmo de la escena.", {"ritmo": {"beats": 2, "bpm_ref": 120}}),
    "ondear": ("Ondear", "ondear", 1 / 1.1, "cadena", True, 0, ["objeto", "cadena", "bucle"],
               "Onda por la cadena de huesos (banderas, colas, logos, tentáculos).", {"tipo_rig": "cadena"}),
    "rebotar": ("Rebotar", "saltar", 1.2, "objeto", True, 0, ["objeto", "salto", "bucle"],
                "Salto con aplastar y estirar (cualquier rig).", {"tipo_rig": "cualquiera"}),
    # estilos de caminar (5-oct)
    "caminar_cansado": ("Caminar cansado", "caminar_cansado", 1.45, "humano", True, 0, ["locomoción", "estilo", "bucle"],
                        "Pasos cortos y lentos, encorvado, brazos colgando.", {"variantes": {"frente": "caminar_frente"}}),
    "caminar_feliz": ("Caminar feliz", "caminar_feliz", 0.9, "humano", True, 0, ["locomoción", "estilo", "alegría", "bucle"],
                      "Paso ligero con rebote y brazos sueltos.", {"variantes": {"frente": "caminar_frente"}}),
    "caminar_sigiloso": ("Caminar sigiloso", "caminar_sigiloso", 1.7, "humano", True, 0, ["locomoción", "estilo", "bucle"],
                         "Agachado, de puntitas, manos al frente.", {}),
    "caminar_triste": ("Caminar triste", "caminar_triste", 1.35, "humano", True, 0, ["locomoción", "estilo", "tristeza", "bucle"],
                       "Cabeza baja y pasos arrastrados.", {"variantes": {"frente": "caminar_frente"}}),
    "caminar_presumido": ("Caminar presumido", "caminar_presumido", 1.0, "humano", True, 0, ["locomoción", "estilo", "bucle"],
                          "Pecho afuera, barbilla arriba, brazos amplios.", {"variantes": {"frente": "caminar_frente"}}),
    "trotar": ("Trotar", "trotar", 0.8, "humano", True, 0, ["locomoción", "bucle"], "Carrera suave.",
               {"variantes": {"frente": "correr_frente"}}),
}


def _hornear_node(rig: dict, anim: str, dur: float, fps: int, op: dict | None = None) -> dict:
    node = shutil.which("node")
    if not node:
        raise RuntimeError("Hace falta Node.js para hornear las animaciones procedurales")
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as fh:
        json.dump(rig, fh)
        ruta = fh.name
    try:
        r = subprocess.run([node, os.path.join(AQUI, "hornear_procedurales.mjs"), ruta, anim, str(dur), str(fps),
                            json.dumps(op or {})], capture_output=True, text=True, timeout=120)
        if r.returncode:
            raise RuntimeError(r.stderr[-600:])
        return json.loads(r.stdout)
    finally:
        os.remove(ruta)


def procedural(cid: str, fps: int = 30) -> dict:
    nombre, anim, dur, cual, bucle, bdesde, etiq, desc, extra = PROCEDURALES[cid]
    rig = {"humano": C.rig_canonico, "cadena": C.cadena_canonica, "objeto": C.cadena_canonica}[cual]()
    m = _hornear_node(rig, anim, dur, fps, {"bpm": 120} if anim == "bailar" else {"altura": 0.18} if cual == "objeto" else {})
    if cual == "cadena":  # por posición en la cadena: "@u" (u = profundidad / profundidad máxima)
        prof = C.profundidades(rig)
        mx = max(prof.values())
        m2 = {f"@{prof[n] / mx:.3f}": v for n, v in m.items() if n in prof and prof[n] > 0}
        m2.update({k: m[k] for k in ("dx", "dy", "giro", "ex", "ey")})
        m = m2
    elif cual == "objeto":  # solo raíz (aplastar/estirar)
        m = {k: m[k] for k in ("dx", "dy", "giro", "ex", "ey")}
    else:
        m = {k: v for k, v in m.items() if not k.endswith((".sl", ".sa")) or k.startswith("torso.")}
    pistas, raiz = C.hornear(m, fps, bucle=bucle, bucle_desde=bdesde)
    dur = (len(next(iter(m.values()))) - 1) / fps
    c = C.nuevo_clip(cid, nombre, dur, pistas, raiz, bucle=bucle, origen="procedural", etiquetas=etiq,
                     descripcion=desc, fps=fps, procedural=anim)
    if bdesde:
        c["bucle_desde"] = round(bdesde, 4)
    c.update(extra)
    return c


# ------------------------------------------------------------------ poses clave
def sim(**kw) -> dict:
    """sim(brazo=-90) → {"brazo_i": -90, "brazo_d": -90}; las claves con sufijo se dejan tal cual."""
    out = {}
    for k, v in kw.items():
        if k.endswith(("_i", "_d")) or k in ("pelvis", "torso", "cabeza", "dx", "dy", "giro", "ex", "ey"):
            out[k] = v
        else:
            out[k + "_i"] = v
            out[k + "_d"] = v
    return out


def _dy_suelo(pose: dict) -> float:
    """dy (fracción del alto) que deja el punto más bajo de pies/piernas en el piso canónico (y = 985)."""
    rig = C.rig_canonico()
    rot = {k: v for k, v in pose.items() if k in C.PADRES}
    J = C.articulaciones(rig, rot, giro=pose.get("giro", 0))
    y = max(max(a[1], b[1]) for n, (a, b) in J.items() if C.base_de(n) in ("pie", "pierna"))
    return (985 - y) / 1000


def por_poses(cid: str, nombre: str, dur: float, poses: list, bucle: bool = False, etiquetas=(), desc: str = "",
              eventos=(), easing: str = "curva", tipo_rig: str = "humanoide") -> dict:
    """poses: [(t, {hueso|dx|dy|giro|ex|ey: valor}, {"suelo": bool, "ease": str})]. Los huesos que una pose no
    nombra valen 0 (reposo) en esa pose."""
    huesos = sorted({k for _, p, *_ in poses for k in p if k in C.PADRES})
    raices = sorted({k for _, p, *_ in poses for k in p if k in C.LIMITES_RAIZ})
    pistas = {h: [] for h in huesos}
    raiz = {r: [] for r in raices}
    usa_suelo = any((o[0] if o else {}).get("suelo") for _, _, *o in poses)
    if usa_suelo:
        raiz.setdefault("dy", [])
    for t, p, *o in poses:
        op = o[0] if o else {}
        e = op.get("ease")
        for h in huesos:
            pistas[h].append([t, p.get(h, 0)] + ([e] if e else []))
        dy = p.get("dy", 0) + (_dy_suelo(p) if op.get("suelo") else 0)
        for r in raiz:
            v = dy if r == "dy" else p.get(r, 1 if r in ("ex", "ey") else 0)
            raiz[r].append([t, round(v, 4)] + ([e] if e else []))
    raiz = {k: v for k, v in raiz.items() if any(abs(x[1] - (1 if k in ("ex", "ey") else 0)) > 1e-4 for x in v)}
    pistas = {k: v for k, v in pistas.items() if any(abs(x[1]) > 1e-6 for x in v)}
    return C.nuevo_clip(cid, nombre, dur, pistas, raiz, bucle=bucle, etiquetas=list(etiquetas), descripcion=desc,
                        eventos=[{"t": t, "nombre": n} for t, n in eventos], origen="poses", easing=easing,
                        tipo_rig=tipo_rig)


S = {"suelo": True}


def nuevas() -> list[dict]:
    reposo = {}
    out = []
    # celebrar: saltitos con los puños arriba (alterna los brazos)
    a = lambda bi, ai, bd, ad, arriba: {**sim(muslo=0 if arriba else -18, pierna=4 if arriba else 36, pie=0 if arriba else -16),  # noqa: E731
                                        "brazo_i": bi, "antebrazo_i": ai, "brazo_d": bd, "antebrazo_d": ad,
                                        "torso": -4 if arriba else 6, "cabeza": -14 if arriba else -6,
                                        "dy": -0.07 if arriba else 0}
    out.append(por_poses("celebrar", "Celebrar", 1.0, [
        (0, a(-150, -40, -165, -12, False), S), (0.25, a(-176, -6, -170, -8, True), {"suelo": False}),
        (0.5, a(-165, -12, -150, -40, False), S), (0.75, a(-170, -8, -176, -6, True), {"suelo": False}),
        (1.0, a(-150, -40, -165, -12, False), S)], bucle=True, etiquetas=["reacción", "alegría", "bucle"],
        desc="Saltitos con los puños arriba, alternando los brazos."))
    # señalar al frente con el brazo del frente
    out.append(por_poses("senalar", "Señalar", 1.2, [
        (0, reposo), (0.32, {"brazo_i": -102, "antebrazo_i": -10, "mano_i": -6, "torso": 7, "cabeza": 4, "brazo_d": 8}, {"ease": "suave"}),
        (0.48, {"brazo_i": -92, "antebrazo_i": -2, "mano_i": 0, "torso": 5, "cabeza": 2, "brazo_d": 6}),
        (1.2, {"brazo_i": -92, "antebrazo_i": -2, "mano_i": 0, "torso": 5, "cabeza": 2, "brazo_d": 6})],
        etiquetas=["gesto"], desc="Apunta al frente y se queda señalando.", eventos=[(0.32, "senala")]))
    # aplaudir (bucle de 0.5 s: una palmada)
    ab = lambda ai, ad: {"brazo_i": -52, "antebrazo_i": ai, "brazo_d": -48, "antebrazo_d": ad, "torso": 3, "cabeza": -3}  # noqa: E731
    out.append(por_poses("aplaudir", "Aplaudir", 0.5, [
        (0, ab(-38, -105)), (0.18, ab(-74, -74), {"ease": "salida"}), (0.26, ab(-68, -80)), (0.5, ab(-38, -105))],
        bucle=True, etiquetas=["gesto", "alegría", "bucle"], desc="Palmadas frente al pecho.", eventos=[(0.18, "palmada")]))
    # agacharse (y quedarse agachado)
    ag = {**sim(muslo=-95, pierna=128, pie=-33, brazo=-48, antebrazo=-38), "torso": 34, "cabeza": -16}
    out.append(por_poses("agacharse", "Agacharse", 1.0, [
        (0, reposo, S), (0.5, ag, S), (0.65, {**ag, "torso": 30, **sim(muslo=-90, pierna=122, pie=-32)}, S),
        (1.0, {**ag, "torso": 30, **sim(muslo=-90, pierna=122, pie=-32)}, S)],
        etiquetas=["postura"], desc="Flexiona rodillas y se queda en cuclillas."))
    # golpear con martillo (bucle): alza con las dos manos y golpea al frente
    piernas = {"muslo_i": -16, "pierna_i": 22, "pie_i": -6, "muslo_d": 12, "pierna_d": 14, "pie_d": -12}
    m = lambda b, an, to, ca: {**piernas, **sim(brazo=b, antebrazo=an), "torso": to, "cabeza": ca}  # noqa: E731
    out.append(por_poses("golpear_martillo", "Golpear con martillo", 1.1, [
        (0, m(-55, -40, 8, 2), S), (0.42, m(-192, -45, -12, -8), {"suelo": True, "ease": "entrada"}),
        (0.6, m(-62, -4, 28, 10), S), (0.76, m(-74, -16, 22, 8), S), (1.1, m(-55, -40, 8, 2), S)],
        bucle=True, etiquetas=["trabajo", "bucle"], desc="Levanta el martillo sobre la cabeza y golpea.",
        eventos=[(0.6, "golpe")]))
    # lanzar
    out.append(por_poses("lanzar", "Lanzar", 1.3, [
        (0, reposo, S),
        (0.4, {"brazo_i": 48, "antebrazo_i": -105, "mano_i": -20, "brazo_d": -62, "antebrazo_d": -20, "torso": -12,
               "cabeza": -4, "muslo_i": -28, "pierna_i": 10, "muslo_d": 12, "pierna_d": 18}, {"suelo": True, "ease": "entrada"}),
        (0.6, {"brazo_i": -150, "antebrazo_i": -22, "mano_i": -10, "brazo_d": 10, "antebrazo_d": -10, "torso": 18,
               "cabeza": 4, "muslo_i": -30, "pierna_i": 16, "muslo_d": 16, "pierna_d": 22}, S),
        (0.85, {"brazo_i": -62, "antebrazo_i": -10, "brazo_d": 30, "antebrazo_d": -10, "torso": 30, "cabeza": 10,
                "muslo_i": -26, "pierna_i": 22, "muslo_d": 20, "pierna_d": 26}, S),
        (1.3, {"brazo_i": -18, "antebrazo_i": -12, "brazo_d": 6, "torso": 8, "cabeza": 3, "muslo_i": -14,
               "pierna_i": 10, "muslo_d": 8, "pierna_d": 10}, S)],
        etiquetas=["acción"], desc="Toma impulso atrás y lanza por arriba.", eventos=[(0.6, "soltar")]))
    # caer de espaldas
    out.append(por_poses("caer", "Caer", 1.4, [
        (0, reposo),
        (0.25, {"torso": -16, "cabeza": 14, "brazo_i": -120, "antebrazo_i": -40, "brazo_d": -140, "antebrazo_d": -30,
                "muslo_i": -35, "pierna_i": 22, "giro": -8}),
        (0.8, {"torso": -8, "cabeza": 10, "brazo_i": -168, "antebrazo_i": -20, "brazo_d": -175, "antebrazo_d": -20,
               "muslo_i": -42, "pierna_i": 34, "muslo_d": -20, "pierna_d": 28, "giro": -80, "dy": -0.02}, {"ease": "entrada"}),
        (0.95, {"torso": 0, "cabeza": -6, "brazo_i": -150, "antebrazo_i": -10, "brazo_d": -160, "antebrazo_d": -10,
                "muslo_i": -30, "pierna_i": 26, "muslo_d": -14, "pierna_d": 20, "giro": -93, "dy": -0.035}),
        (1.1, {"torso": 0, "cabeza": -2, "brazo_i": -155, "antebrazo_i": -14, "brazo_d": -163, "antebrazo_d": -12,
               "muslo_i": -36, "pierna_i": 30, "muslo_d": -18, "pierna_d": 22, "giro": -88, "dy": -0.045}),
        (1.4, {"torso": 0, "cabeza": -8, "brazo_i": -150, "antebrazo_i": -10, "brazo_d": -158, "antebrazo_d": -10,
               "muslo_i": -34, "pierna_i": 28, "muslo_d": -16, "pierna_d": 20, "giro": -90, "dy": -0.04})],
        etiquetas=["reacción", "caída"], desc="Tropieza y cae de espaldas.", eventos=[(0.95, "golpe")]))
    # sentarse (sin silla visible: queda en posición de sentado)
    sen = {**sim(muslo=-90, pierna=90, pie=0, brazo=-38, antebrazo=-48), "torso": 5, "cabeza": 0}
    out.append(por_poses("sentarse", "Sentarse", 1.4, [
        (0, reposo, S), (0.7, {**sim(muslo=-84, pierna=86, brazo=-36, antebrazo=-35), "torso": 22, "cabeza": -4}, S),
        (1.0, {**sen, "torso": 8}, S), (1.4, sen, S)], etiquetas=["postura"], desc="Se sienta (poner una silla detrás)."))
    # pensar (mano en la barbilla)
    pe = lambda c, t, mi: {"brazo_i": -45, "antebrazo_i": -140, "mano_i": mi, "brazo_d": -12, "antebrazo_d": -95,  # noqa: E731
                           "cabeza": c, "torso": t}
    out.append(por_poses("pensar", "Pensar", 3.0, [(0, pe(12, 4, -30)), (1.5, pe(6, 2, -20)), (3.0, pe(12, 4, -30))],
                         bucle=True, etiquetas=["gesto", "reposo", "bucle"], desc="Mano en la barbilla, pensativo."))
    # asentir y negar
    out.append(por_poses("asentir", "Asentir", 1.2, [
        (0, {"cabeza": 0, "torso": 0}), (0.2, {"cabeza": 17, "torso": 2}), (0.4, {"cabeza": -2, "torso": 0}),
        (0.6, {"cabeza": 14, "torso": 2}), (0.8, {"cabeza": 0, "torso": 0}), (1.2, {"cabeza": 0, "torso": 0})],
        bucle=True, etiquetas=["gesto", "cabeza", "bucle"], desc="Dice que sí con la cabeza."))
    out.append(por_poses("negar", "Negar", 1.0, [
        (0, {"cabeza": 0, "torso": 0}), (0.15, {"cabeza": -11, "torso": -2}), (0.35, {"cabeza": 10, "torso": 2}),
        (0.55, {"cabeza": -9, "torso": -2}), (0.75, {"cabeza": 7, "torso": 1}), (1.0, {"cabeza": 0, "torso": 0})],
        bucle=True, etiquetas=["gesto", "cabeza", "bucle"], desc="Dice que no moviendo la cabeza."))
    # victoria: salto y brazos en V
    V = lambda bi, bd, c: {"brazo_i": bi, "antebrazo_i": -8, "brazo_d": bd, "antebrazo_d": -10, "cabeza": c, "torso": -4}  # noqa: E731
    out.append(por_poses("victoria", "Victoria", 2.0, [
        (0, reposo, S), (0.25, {**sim(muslo=-32, pierna=58, pie=-24, brazo=22, antebrazo=-20), "torso": 16, "cabeza": 6}, S),
        (0.52, {**V(-165, -152, -14), **sim(muslo=-24, pierna=40, pie=10), "dy": -0.13}, {"ease": "salida"}),
        (0.8, {**V(-168, -156, -10), **sim(muslo=-22, pierna=38, pie=-18)}, S),
        (1.1, {**V(-172, -160, -12)}, S), (1.6, {**V(-176, -164, -14)}, S), (2.0, {**V(-172, -160, -12)}, S)],
        etiquetas=["reacción", "alegría"], desc="Salta y queda con los brazos en V.", eventos=[(0.8, "aterriza")]))
    # variantes DE FRENTE (una sola imagen de frente no puede caminar de lado): paso en el sitio sin cruzar las
    # piernas, balanceo de cadera y brazos hacia afuera; se eligen solas si el rig tiene vista "frente".
    def paso(li, ld, bi, bd, dy, to):
        return {"muslo_i": li, "muslo_d": ld, "brazo_i": bi, "brazo_d": bd, "torso": to, "cabeza": -to * 0.6, "dy": dy}
    for cid, nombre, dur, k, bote in (("caminar_frente", "Caminar (de frente)", 1.0, 1.0, 0.012),
                                      ("correr_frente", "Correr (de frente)", 0.6, 1.8, 0.03)):
        out.append(por_poses(cid, nombre, dur, [
            (0, paso(0, 0, -4 * k, 4 * k, 0, 0)), (dur * .25, paso(-3 * k, 0, -8 * k, 2 * k, -bote, 1.5 * k)),
            (dur * .5, paso(0, 0, -4 * k, 4 * k, 0, 0)), (dur * .75, paso(0, 3 * k, -2 * k, 8 * k, -bote, -1.5 * k)),
            (dur, paso(0, 0, -4 * k, 4 * k, 0, 0))], bucle=True, etiquetas=["locomoción", "frente", "bucle"],
            desc="Paso en el sitio para personajes de frente (sin cruzar las piernas)."))
    out.append(por_poses("saltar_frente", "Saltar (de frente)", 1.3, [
        (0, {"ex": 1, "ey": 1}), (0.25, {"dy": 0.03, "ex": 1.06, "ey": 0.92, "brazo_i": -8, "brazo_d": 8}, {"ease": "salida"}),
        (0.4, {"dy": -0.02, "ex": 0.95, "ey": 1.07, "brazo_i": -60, "brazo_d": 60}, {"ease": "salida"}),
        (0.7, {"dy": -0.16, "ex": 1, "ey": 1, "brazo_i": -80, "brazo_d": 80}, {"ease": "entrada"}),
        (0.98, {"dy": 0.02, "ex": 1.07, "ey": 0.92, "brazo_i": -20, "brazo_d": 20}, {"ease": "salida"}),
        (1.3, {"dy": 0, "ex": 1, "ey": 1})], bucle=True, etiquetas=["locomoción", "salto", "frente", "bucle"],
        desc="Salto con aplastar y estirar para personajes de frente.", eventos=[(0.4, "despega"), (0.98, "aterriza")]))
    # latir (objetos y cualquier rig): doble pulso de escala
    out.append(por_poses("latir", "Latir", 1.0, [
        (0, {"ex": 1, "ey": 1}), (0.1, {"ex": 1.1, "ey": 1.1}, {"ease": "salida"}), (0.22, {"ex": 1, "ey": 1}),
        (0.32, {"ex": 1.06, "ey": 1.06}, {"ease": "salida"}), (0.5, {"ex": 1, "ey": 1}), (1.0, {"ex": 1, "ey": 1})],
        bucle=True, etiquetas=["objeto", "bucle"], desc="Doble pulso como un corazón (cualquier rig).",
        tipo_rig="cualquiera"))
    return out + mas()


def _con(c: dict, extra: dict) -> dict:
    """Agrega pistas extra (p. ej. "brazo_i.z" profundidad o "torso.sl") a un clip ya armado."""
    c["pistas"].update(extra)
    return c


def mas() -> list[dict]:
    """Biblioteca ampliada (5-oct): gestos, emociones, bailes, obra, en pareja. Convención: brazo_i = brazo del
    frente (como "señalar"); brazo -90 = horizontal al frente, -180 = arriba; antebrazo negativo dobla el codo.
    Pistas "<hueso>.z": capas EXTRA hacia la cámara (+2 = delante del cuerpo aunque sea el brazo de atrás)."""
    R0 = {}
    out = []
    # --- gestos
    out.append(por_poses("encogerse_hombros", "Encogerse de hombros", 1.4, [
        (0, R0), (0.35, {**sim(brazo=-18, antebrazo=-80, mano=30), "cabeza": -8, "torso": -2}, {"ease": "salida"}),
        (0.95, {**sim(brazo=-20, antebrazo=-82, mano=34), "cabeza": -10, "torso": -2}), (1.4, R0)],
        etiquetas=["gesto", "duda"], desc="Sube hombros y abre las palmas: «no sé».") | {})
    out[-1]["pistas"]["torso.sl"] = [[0, 1], [0.35, 1.035], [0.95, 1.035], [1.4, 1]]
    out.append(por_poses("pulgar_arriba", "Pulgar arriba", 1.2, [
        (0, R0), (0.3, {"brazo_i": -55, "antebrazo_i": -105, "mano_i": -25, "cabeza": -4}, {"ease": "salida"}),
        (0.42, {"brazo_i": -60, "antebrazo_i": -110, "mano_i": -30, "cabeza": -5}), (1.2, {"brazo_i": -58, "antebrazo_i": -108, "mano_i": -28, "cabeza": -4})],
        etiquetas=["gesto", "aprobación"], desc="Levanta el pulgar y lo sostiene.", eventos=[(0.3, "pulgar")]))
    cb = {**sim(brazo=-14, antebrazo=-96, mano=0), "torso": -3, "cabeza": -3}
    out.append(_con(por_poses("cruzar_brazos", "Cruzar los brazos", 1.0, [
        (0, R0), (0.5, cb, {"ease": "salida"}), (1.0, {**cb, "cabeza": -5})],
        etiquetas=["gesto", "postura", "2.5D"], desc="Cruza los brazos sobre el pecho (el brazo de atrás pasa por delante del cuerpo)."),
        {"brazo_i.z": [[0, 0], [0.2, 0], [0.3, 2], [1.0, 2]], "brazo_d.z": [[0, 0], [0.2, 0], [0.3, 2], [1.0, 2]]}))
    out.append(por_poses("manos_en_cintura", "Manos en la cintura", 0.8, [
        (0, R0), (0.45, {**sim(brazo=28, antebrazo=-115, mano=10), "torso": -3, "cabeza": -4}, {"ease": "salida"}),
        (0.8, {**sim(brazo=28, antebrazo=-115, mano=10), "torso": -3, "cabeza": -4})], etiquetas=["gesto", "postura"],
        desc="Brazos en jarra, seguro de sí."))
    rs = lambda m: {"brazo_i": -150, "antebrazo_i": -125, "mano_i": m, "cabeza": 8, "torso": 3}  # noqa: E731
    out.append(por_poses("rascarse_cabeza", "Rascarse la cabeza", 1.6, [
        (0, R0), (0.4, rs(-10), {"ease": "salida"}), (0.6, rs(15)), (0.8, rs(-15)), (1.0, rs(15)), (1.2, rs(-5)), (1.6, R0)],
        etiquetas=["gesto", "duda"], desc="Se rasca la cabeza, confundido."))
    out.append(_con(por_poses("taparse_cara", "Taparse la cara", 1.6, [
        (0, R0), (0.35, {"brazo_i": -112, "antebrazo_i": -140, "mano_i": -10, "cabeza": 18, "torso": 8}, {"ease": "entrada"}),
        (1.2, {"brazo_i": -110, "antebrazo_i": -142, "mano_i": -10, "cabeza": 20, "torso": 9}), (1.6, R0)],
        etiquetas=["gesto", "vergüenza", "comedia"], desc="Se da una palmada en la frente («¡no puede ser!»)."),
        {"brazo_i.z": [[0, 0], [0.3, 2], [1.3, 2], [1.6, 0]]}))
    ll = lambda a: {"brazo_i": -80, "antebrazo_i": a, "mano_i": -20, "cabeza": -3}  # noqa: E731
    out.append(por_poses("llamar", "Llamar («ven aquí»)", 1.0, [
        (0, ll(-20)), (0.25, ll(-105)), (0.5, ll(-20)), (0.75, ll(-105)), (1.0, ll(-20))], bucle=True,
        etiquetas=["gesto", "bucle"], desc="Mueve la mano llamando a alguien."))
    out.append(por_poses("senalar_arriba", "Señalar arriba", 1.0, [
        (0, R0), (0.3, {"brazo_i": -165, "antebrazo_i": -6, "cabeza": -18, "torso": -3}, {"ease": "salida"}),
        (1.0, {"brazo_i": -168, "antebrazo_i": -4, "cabeza": -20, "torso": -3})], etiquetas=["gesto"], desc="Apunta hacia el cielo."))
    # --- emociones
    out.append(por_poses("triste", "Triste", 3.0, [
        (0, {"torso": 14, "cabeza": 22, **sim(brazo=4, antebrazo=-4)}), (1.5, {"torso": 16, "cabeza": 25, **sim(brazo=5, antebrazo=-6)}),
        (3.0, {"torso": 14, "cabeza": 22, **sim(brazo=4, antebrazo=-4)})], bucle=True, etiquetas=["emoción", "tristeza", "reposo", "bucle"],
        desc="Encorvado y cabizbajo, respira lento."))
    en = lambda p: {"torso": 8, "cabeza": 6, **sim(brazo=14, antebrazo=-35), "muslo_i": -20 * p, "pierna_i": 30 * p}  # noqa: E731
    out.append(por_poses("enojado", "Enojado", 1.0, [
        (0, en(0), S), (0.2, en(1), S), (0.32, en(0), S), (1.0, en(0), S)], bucle=True, etiquetas=["emoción", "enojo", "bucle"],
        desc="Puños apretados y pisotón.", eventos=[(0.32, "pisoton")]))
    out.append(por_poses("sorprendido", "Sorprendido (take)", 1.2, [
        (0, R0), (0.12, {"torso": 6, "cabeza": 8, **sim(muslo=-10, pierna=18)}, S),
        (0.25, {"torso": -14, "cabeza": -16, **sim(brazo=-62, antebrazo=-100, mano=-20), "dy": -0.03}, {"ease": "salida"}),
        (0.5, {"torso": -10, "cabeza": -12, **sim(brazo=-58, antebrazo=-96, mano=-18)}, S),
        (1.2, {"torso": -8, "cabeza": -10, **sim(brazo=-55, antebrazo=-92, mano=-15)}, S)],
        etiquetas=["emoción", "sorpresa", "comedia"], desc="Doble toma: se encoge y salta hacia atrás con las manos arriba.",
        eventos=[(0.25, "take")]))
    out[-1]["raiz"]["ey"] = [[0, 1], [0.12, 0.94], [0.25, 1.08], [0.4, 1], [1.2, 1]]
    out[-1]["raiz"]["ex"] = [[0, 1], [0.12, 1.04], [0.25, 0.95], [0.4, 1], [1.2, 1]]
    ash = lambda s: {"torso": 10 + s, "cabeza": 12, **sim(muslo=-22, pierna=40, pie=-18, brazo=-95, antebrazo=-125)}  # noqa: E731
    out.append(por_poses("asustado", "Asustado", 0.6, [(0, ash(0), S), (0.15, ash(3), S), (0.3, ash(-1), S), (0.45, ash(2), S), (0.6, ash(0), S)],
                         bucle=True, etiquetas=["emoción", "miedo", "bucle"], desc="Agachado, cubriéndose, temblando."))
    nv = lambda d, m: {"torso": 4, "cabeza": 6 + d, **sim(brazo=-30, antebrazo=-100 + m), "dx": 0.006 * d}  # noqa: E731
    out.append(por_poses("nervioso", "Nervioso", 1.6, [(0, nv(0, 0)), (0.4, nv(2, 12)), (0.8, nv(0, -8)), (1.2, nv(-2, 10)), (1.6, nv(0, 0))],
                         bucle=True, etiquetas=["emoción", "nervios", "bucle"], desc="Juega con las manos y se balancea."))
    rr = lambda a: {"torso": a, "cabeza": -10 - a * 0.5, **sim(brazo=-20, antebrazo=-90)}  # noqa: E731
    out.append(por_poses("reir", "Reír a carcajadas", 0.6, [(0, rr(-6)), (0.15, rr(10)), (0.3, rr(-4)), (0.45, rr(12)), (0.6, rr(-6))],
                         bucle=True, etiquetas=["emoción", "alegría", "bucle"], desc="Se dobla de risa."))
    # --- bailes (al beat)
    ba = lambda arr, aba, b: {**{"brazo" + arr: -148, "antebrazo" + arr: -20, "brazo" + aba: -10, "antebrazo" + aba: -60},  # noqa: E731
                              **sim(muslo=-16 * b, pierna=30 * b, pie=-14 * b), "torso": 4 * b, "cabeza": -6 + 8 * b}
    c = por_poses("baile_brazos_arriba", "Baile: brazos arriba", 1.0, [
        (0, ba("_i", "_d", 1), S), (0.25, ba("_i", "_d", 0), S), (0.5, ba("_d", "_i", 1), S), (0.75, ba("_d", "_i", 0), S), (1.0, ba("_i", "_d", 1), S)],
        bucle=True, etiquetas=["baile", "al beat", "bucle"], desc="Alterna los brazos arriba al ritmo (2 beats).")
    c["ritmo"] = {"beats": 2, "bpm_ref": 120}
    out.append(c)
    rb = lambda bi, bd, ai, ad, c_: {"brazo_i": bi, "brazo_d": bd, "antebrazo_i": ai, "antebrazo_d": ad, "cabeza": c_}  # noqa: E731
    c = por_poses("baile_robot", "Baile robot", 2.0, [
        (0, rb(-90, 0, -90, 0, 0)), (0.25, rb(-90, 0, -90, 0, 0)), (0.5, rb(0, -90, 0, -90, 15)), (0.75, rb(0, -90, 0, -90, 15)),
        (1.0, rb(-90, -90, 0, 0, 0)), (1.25, rb(-90, -90, 0, 0, 0)), (1.5, rb(-45, -45, -90, -90, -15)), (1.75, rb(-45, -45, -90, -90, -15)),
        (2.0, rb(-90, 0, -90, 0, 0))], bucle=True, etiquetas=["baile", "al beat", "bucle"], desc="Movimientos secos de robot (4 beats).",
        easing="salida")
    c["ritmo"] = {"beats": 4, "bpm_ref": 120}
    out.append(c)
    bl = lambda dx, b: {"dx": dx, **sim(muslo=-12 * b, pierna=24 * b), "torso": -4 * b, "brazo_i": -40 * b, "brazo_d": 20 * b, "antebrazo_i": -60, "antebrazo_d": -60}  # noqa: E731
    c = por_poses("baile_lado", "Baile de lado a lado", 1.0, [(0, bl(0, 0), S), (0.25, bl(0.04, 1), S), (0.5, bl(0, 0), S), (0.75, bl(-0.04, 1), S), (1.0, bl(0, 0), S)],
                  bucle=True, etiquetas=["baile", "al beat", "bucle"], desc="Paso lateral con los brazos (2 beats).")
    c["ritmo"] = {"beats": 2, "bpm_ref": 120}
    out.append(c)
    # --- obra
    cc = lambda li, ld: {**sim(brazo=-58, antebrazo=-62, mano=-10), "torso": -5, "cabeza": 2, "muslo_i": li, "muslo_d": ld,  # noqa: E731
                         "pierna_i": 12 + max(0, -li) * 0.9, "pierna_d": 12 + max(0, -ld) * 0.9}
    out.append(por_poses("cargar_caja", "Cargar una caja", 1.2, [
        (0, cc(-18, 14), S), (0.3, cc(0, 0), S), (0.6, cc(14, -18), S), (0.9, cc(0, 0), S), (1.2, cc(-18, 14), S)], bucle=True,
        etiquetas=["trabajo", "obra", "locomoción", "bucle"], desc="Camina con una caja pesada en los brazos (pega la caja a mano_i)."))
    pl = lambda bi, ai, bd, ad, to, mu: {"brazo_i": bi, "antebrazo_i": ai, "brazo_d": bd, "antebrazo_d": ad, "torso": to, "cabeza": -to * 0.3,  # noqa: E731
                                         **sim(muslo=mu, pierna=-mu * 1.6, pie=mu * 0.6)}
    out.append(por_poses("palear", "Palear", 1.6, [
        (0, pl(-40, -30, -10, -60, 10, -10), S), (0.45, pl(-15, -10, 20, -40, 30, -26), {"suelo": True, "ease": "entrada"}),
        (0.75, pl(-25, -20, 10, -50, 26, -22), S), (1.15, pl(-110, -40, -80, -60, -6, -8), {"suelo": True, "ease": "salida"}),
        (1.6, pl(-40, -30, -10, -60, 10, -10), S)], bucle=True, etiquetas=["trabajo", "obra", "bucle"],
        desc="Clava la pala, carga y avienta la tierra.", eventos=[(0.45, "clavar"), (1.15, "aventar")]))
    out.append(por_poses("medir", "Medir con cinta", 2.4, [
        (0, R0, S), (0.6, {**sim(muslo=-28, pierna=46, pie=-16), "torso": 28, "cabeza": -10, "brazo_i": -70, "antebrazo_i": -10, "brazo_d": -40, "antebrazo_d": -30}, S),
        (1.6, {**sim(muslo=-28, pierna=46, pie=-16), "torso": 28, "cabeza": -6, "brazo_i": -95, "antebrazo_i": -4, "brazo_d": -38, "antebrazo_d": -30}, S),
        (2.4, {**sim(muslo=-28, pierna=46, pie=-16), "torso": 28, "cabeza": -6, "brazo_i": -95, "antebrazo_i": -4, "brazo_d": -38, "antebrazo_d": -30}, S)],
        etiquetas=["trabajo", "obra"], desc="Se agacha y extiende la cinta métrica con un brazo."))
    cl = lambda b, a, t_: {**sim(muslo=-30, pierna=48, pie=-16), "torso": t_, "cabeza": 4, "brazo_i": b, "antebrazo_i": a, "brazo_d": -60, "antebrazo_d": -20}  # noqa: E731
    out.append(por_poses("clavar", "Clavar (agachado)", 0.8, [
        (0, cl(-150, -40, 26), S), (0.28, cl(-40, -10, 34), {"suelo": True, "ease": "entrada"}), (0.4, cl(-55, -20, 32), S), (0.8, cl(-150, -40, 26), S)],
        bucle=True, etiquetas=["trabajo", "obra", "bucle"], desc="Agachado, martilla un clavo en el piso.", eventos=[(0.28, "golpe")]))
    sr = lambda a: {"brazo_i": -60 + a, "antebrazo_i": -50 - a, "brazo_d": -20, "antebrazo_d": -70, "torso": 22, "cabeza": 4, "muslo_i": -20, "pierna_i": 25}  # noqa: E731
    out.append(por_poses("serruchar", "Serruchar", 0.7, [(0, sr(0), S), (0.35, sr(-35), S), (0.7, sr(0), S)], bucle=True,
                         etiquetas=["trabajo", "obra", "bucle"], desc="Mueve el serrucho adelante y atrás."))
    # --- en pareja (alinear manos con ik.objetivo {actor, punto}; reacciones con retraso: entrada.reaccion)
    dm = lambda a: {"brazo_i": -48, "antebrazo_i": -38 + a, "mano_i": -10, "torso": 4, "cabeza": 2}  # noqa: E731
    out.append(por_poses("dar_mano", "Dar la mano", 1.6, [
        (0, R0), (0.4, dm(0), {"ease": "salida"}), (0.6, dm(-10)), (0.8, dm(8)), (1.0, dm(-10)), (1.2, dm(4)), (1.6, dm(0))],
        etiquetas=["pareja", "saludo"], desc="Extiende la mano y la sacude (usar con ik hacia la mano del otro).", eventos=[(0.4, "contacto")]))
    out.append(_con(por_poses("abrazar", "Abrazar", 2.0, [
        (0, R0), (0.45, {**sim(brazo=-85, antebrazo=-75, mano=-10), "torso": 10, "cabeza": 6}, {"ease": "salida"}),
        (1.6, {**sim(brazo=-82, antebrazo=-85, mano=-10), "torso": 12, "cabeza": 10}), (2.0, {**sim(brazo=-82, antebrazo=-85), "torso": 10, "cabeza": 8})],
        etiquetas=["pareja", "cariño"], desc="Abre los brazos y abraza (el brazo de atrás rodea por delante).", eventos=[(0.45, "contacto")]),
        {"brazo_i.z": [[0, 0], [0.3, 0], [0.45, 2], [2.0, 2]], "brazo_d.z": [[0, 0], [0.3, 0], [0.45, 2], [2.0, 2]]}))
    out.append(por_poses("chocar_cinco", "Chocar los cinco", 1.2, [
        (0, R0), (0.25, {"brazo_i": -150, "antebrazo_i": -30, "mano_i": -10, "torso": -4}, {"ease": "entrada"}),
        (0.42, {"brazo_i": -125, "antebrazo_i": -5, "mano_i": 0, "torso": 6, **sim(muslo=-8, pierna=10)}, {"ease": "salida"}),
        (0.6, {"brazo_i": -128, "antebrazo_i": -10, "torso": 4}), (1.2, R0)], etiquetas=["pareja", "alegría"],
        desc="Levanta la mano y choca los cinco.", eventos=[(0.42, "choque")]))
    out.append(por_poses("entregar", "Entregar un objeto", 1.4, [
        (0, {**sim(brazo=-20, antebrazo=-80)}), (0.5, {"brazo_i": -78, "antebrazo_i": -12, "mano_i": -10, "brazo_d": -10, "antebrazo_d": -40, "torso": 8}, {"ease": "salida"}),
        (1.0, {"brazo_i": -80, "antebrazo_i": -10, "mano_i": -10, "torso": 8}), (1.4, R0)], etiquetas=["pareja", "objeto"],
        desc="Extiende el brazo para dar algo (pegar el objeto a mano_i).", eventos=[(0.55, "entrega")]))
    out.append(por_poses("recibir", "Recibir un objeto", 1.4, [
        (0, R0), (0.45, {**sim(brazo=-60, antebrazo=-50, mano=-25), "torso": 6, "cabeza": 6}, {"ease": "salida"}),
        (0.9, {**sim(brazo=-45, antebrazo=-75, mano=-20), "torso": 2, "cabeza": 8}), (1.4, {**sim(brazo=-40, antebrazo=-80), "cabeza": 6})],
        etiquetas=["pareja", "objeto"], desc="Toma lo que le dan con las dos manos.", eventos=[(0.5, "recibe")]))
    out.append(por_poses("recibir_golpe", "Recibir un golpe", 1.2, [
        (0, R0, S), (0.1, {"torso": -22, "cabeza": -26, **sim(brazo=40, antebrazo=-30), "muslo_d": -20, "pierna_d": 30, "dx": -0.04}, {"suelo": True, "ease": "salida"}),
        (0.45, {"torso": -6, "cabeza": -6, **sim(brazo=15, antebrazo=-20), "muslo_i": 10, "dx": -0.07}, S),
        (1.2, {"torso": 4, "cabeza": 6, "dx": -0.07}, S)], etiquetas=["pareja", "reacción", "comedia"],
        desc="Recibe un golpe: la cabeza y el torso salen hacia atrás y retrocede un paso.", eventos=[(0.1, "impacto")]))
    out.append(por_poses("empujar", "Empujar", 1.2, [
        (0, R0, S), (0.3, {**sim(brazo=-55, antebrazo=-70), "torso": 6, "muslo_i": -20, "pierna_i": 20}, {"suelo": True, "ease": "entrada"}),
        (0.5, {**sim(brazo=-88, antebrazo=-8), "torso": 20, "muslo_i": -35, "pierna_i": 30, "muslo_d": 20, "dx": 0.03}, {"suelo": True, "ease": "salida"}),
        (1.2, {**sim(brazo=-80, antebrazo=-15), "torso": 14, "muslo_i": -28, "pierna_i": 25, "muslo_d": 16, "dx": 0.03}, S)],
        etiquetas=["pareja", "acción"], desc="Empuja con las dos manos.", eventos=[(0.5, "empuje")]))
    return out


def generar(carpeta: str | None = None, solo: list[str] | None = None) -> list[str]:
    carpeta = carpeta or C.carpeta()
    os.makedirs(carpeta, exist_ok=True)
    clips = [procedural(c) for c in PROCEDURALES if not solo or c in solo]
    clips += [c for c in nuevas() if not solo or c["id"] in solo]
    hechos = []
    for c in clips:
        c["predeterminada"] = True
        c, errores, avisos = C.validar(c)
        if errores:
            raise ValueError(f"{c['id']}: {errores}")
        ruta = os.path.join(carpeta, c["id"] + C.EXT)
        C.generar_preview(c, carpeta)
        c["preview"] = c["id"] + ".gif"
        with open(ruta, "w", encoding="utf-8") as fh:
            json.dump(c, fh, ensure_ascii=False, separators=(",", ":"))
        n = sum(len(k) for k in c["pistas"].values()) + sum(len(k) for k in c["raiz"].values())
        print(f"{c['id']:18s} {c['duracion']:5.2f}s  {len(c['pistas']):2d} pistas  {n:4d} keyframes  {'; '.join(avisos)[:90]}")
        hechos.append(ruta)
    return hechos


if __name__ == "__main__":
    ap = argparse.ArgumentParser(prog="python -m videostudio.animacion.rig.predeterminadas")
    ap.add_argument("--carpeta")
    ap.add_argument("--solo")
    a = ap.parse_args()
    generar(a.carpeta, a.solo.split(",") if a.solo else None)
