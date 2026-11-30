# -*- coding: utf-8 -*-
"""Adaptar un video existente a otro formato ("Crear versión para…" 9:16, 1:1, 4:5 o 16:9).

`crear_version(plan, "9:16")` devuelve un plan NUEVO (no toca el original) que:
  * cambia el cuadro de salida y la plataforma (engine/formatos.py: área segura, zonas de interfaz, posiciones);
  * reencuadra cada toma con los layouts profesionales del efecto `reencuadre` (efectos/camara.py): `auto` (pila o
    fondo si el recorte perdería mucho; seguir solo con acción centrada) y `fondo` con panel donde hay un texto clave
    al centro (así el texto va sobre el fondo desenfocado y no tapa la acción ni el HUD);
  * suaviza la cámara (zoom <= 1.06) para no recortar el HUD de la franja de gameplay;
  * re-maqueta los textos: tamaños del formato nuevo, frases largas divididas en pantallas de 2-3 palabras (vertical)
    con la palabra activa resaltada, posiciones con nombre por zonas seguras y grupos `linea` apilados;
  * reescala imágenes, resplandores y márgenes; conserva ritmo, música, SFX, flashes y voz.
`crear_version_proyecto(proy, "9:16")` además lo guarda como versión nueva del proyecto (plan.history).
"""
from __future__ import annotations

import copy
import re

from videostudio.engine import formatos as F

from .integracion import tomas_planas

ESTILOS_CLAVE = ("cumbre", "clave", "titulo")
ZOOM_MAX = 1.06


def _palabras_por_pantalla(W: int, H: int) -> int:
    return 3 if H / W >= 1.5 else 4


def dividir_frase(texto: str, max_pal: int) -> list[str]:
    """Pantallas de hasta `max_pal` palabras, balanceadas (sin una palabra sola al final)."""
    pal = texto.replace("\n", " ").split()
    if len(pal) <= max_pal:
        return [" ".join(pal)]
    n = -(-len(pal) // max_pal)
    base, extra = divmod(len(pal), n)
    out, i = [], 0
    for k in range(n):
        m = base + (1 if k < extra else 0)
        out.append(" ".join(pal[i:i + m]))
        i += m
    return out


def _es_texto_auto(o) -> bool:
    return str(o.get("id", "")).startswith(("sub_",))


def remaquetar_textos(plan: dict, W0: int, H0: int, cambios: list, resaltar: bool = True) -> None:
    """Re-maqueta los overlays de texto del plan (ya con el formato nuevo en proyecto)."""
    from videostudio.engine.plan import ESTILOS_BASE, estilos_base
    pr = plan["proyecto"]
    W, H = pr["ancho"], pr["alto"]
    vertical = H / W >= 1.5
    f_lado = min(W, H) / min(W0, H0)
    f_ancho = W / W0
    eb = estilos_base(W, H)
    # estilos materializados con tamaños del formato anterior: se pasan a los del formato nuevo
    est = plan.get("estilos") or {}
    viejos = estilos_base(W0, H0)
    for nom, e in est.items():
        if nom in eb and "tamano" in e:
            if int(e["tamano"]) == int(viejos[nom]["tamano"]):
                e["tamano"] = eb[nom]["tamano"]
            else:
                e["tamano"] = max(8, int(round(e["tamano"] * eb[nom]["tamano"] / viejos[nom]["tamano"])))
    nuevos, n_div, n_pos = [], 0, 0
    lineas = {}
    for o in plan.get("overlays", []):
        if "texto" not in o:
            nuevos.append(o)
            continue
        o = dict(o)
        nom = o.get("estilo")
        if "tamano" in o:
            if nom in eb:
                ref = (est.get(nom) or {}).get("tamano", eb[nom]["tamano"])
                viejo = viejos[nom]["tamano"] if nom in viejos else ref
                o["tamano"] = max(8, int(round(o["tamano"] * ref / max(1, viejo))))
            else:
                o["tamano"] = max(8, int(round(o["tamano"] * f_lado)))
        for k in ("x", "dx", "margen", "separacion"):
            if isinstance(o.get(k), (int, float)):
                o[k] = round(o[k] * f_ancho, 1)
        if isinstance(o.get("dy"), (int, float)):
            o["dy"] = round(o["dy"] * f_lado * (1.25 if vertical else 1.0), 1)
        pos = o.get("pos", "centro")
        if isinstance(pos, (int, float)):
            o["pos"] = round(pos * H / H0, 1)
        elif vertical and pos in ("barra_inferior", "abajo"):
            o["pos"] = "tercio_inferior"
            n_pos += 1
        elif vertical and pos == "barra_superior":
            o["pos"] = "arriba"
            n_pos += 1
        if vertical and o.get("anim") == "slam":
            o["anim"] = "punch"          # el slam (x2.1) se saldría del cuadro angosto en su primer cuadro
        if o.get("linea"):
            lineas.setdefault(o["linea"], []).append(o)
        # frases largas -> pantallas de 2-3 palabras
        maxp = _palabras_por_pantalla(W, H)
        t0 = float(o.get("t_in", 0))
        t1 = o.get("t_out", "fin")
        partes = dividir_frase(o["texto"], maxp) if not o.get("linea") and not _es_texto_auto(o) \
            and not o.get("keyframes") and nom not in ESTILOS_CLAVE else [o["texto"]]
        if len(partes) > 1 and isinstance(t1, (int, float)) and t1 - t0 >= 0.5 * len(partes):
            n_div += 1
            pesos = [len(p) + 4 for p in partes]
            tt, acc = t1 - t0, t0
            for k, p in enumerate(partes):
                fin = t1 if k == len(partes) - 1 else round(acc + tt * pesos[k] / sum(pesos), 3)
                q = {**o, "texto": p, "t_in": round(acc, 3), "t_out": fin}
                if "id" in q:
                    q["id"] = f"{o['id']}_{k + 1}"
                if k and q.get("anim") in ("slide", "fade"):
                    q["anim"] = "punch"
                nuevos += _con_resaltado(q, vertical and resaltar)
                acc = fin
        else:
            nuevos += _con_resaltado(o, vertical and resaltar and len(partes) == 1 and not o.get("linea"))
    # grupos "linea" (varias piezas en una línea): en vertical y cuadrado se apilan
    if not F.es_horizontal(W, H):
        for grupo in lineas.values():
            n = len(grupo)
            for k, o in enumerate(grupo):
                nom = o.get("estilo")
                tam = o.get("tamano") or (est.get(nom) or eb.get(nom) or {}).get("tamano", 120)
                o.pop("linea", None)
                o.pop("separacion", None)
                o["dy"] = round(o.get("dy", 0) + (k - (n - 1) / 2) * tam * 1.15, 1)
    plan["overlays"] = nuevos
    if n_div:
        cambios.append(f"{n_div} frase(s) larga(s) divididas en pantallas de hasta {_palabras_por_pantalla(W, H)} "
                       "palabras")
    if n_pos:
        cambios.append(f"{n_pos} texto(s) movidos del borde al tercio medio-bajo (fuera de la interfaz)")


def _con_resaltado(o: dict, activar: bool) -> list:
    """Texto tipo reels: la pieza base + una pieza encima por palabra con la palabra activa en el color de acento
    (misma geometría: todas pasan por el dibujo avanzado)."""
    pal = o["texto"].replace("\n", " ").split()
    t0, t1 = float(o.get("t_in", 0)), o.get("t_out")
    if not activar or not isinstance(t1, (int, float)) or not 2 <= len(pal) <= 3 or o.get("keyframes") \
            or o.get("estilo") in ESTILOS_CLAVE or "resaltar" in o:
        return [o]
    ini = t0 + (0.15 if o.get("anim") in ("punch", "slam") else 0.05)
    fin = float(t1) - (0.36 if o.get("anim", "fade") == "fade" else 0.13)
    if fin - ini < 0.3 * len(pal):
        return [o]
    base = {**o, "resaltar": {"palabra": -1}}
    out = [base]
    pesos = [len(p) + 3 for p in pal]
    acc = ini
    for k in range(len(pal)):
        b = fin if k == len(pal) - 1 else round(acc + (fin - ini) * pesos[k] / sum(pesos), 3)
        q = {c: v for c, v in o.items() if c not in ("id", "anim", "t_in", "t_out")}
        q.update({"t_in": round(acc, 3), "t_out": round(b, 3), "anim": "ninguna", "resaltar": {"palabra": k}})
        if "id" in o:
            q["id"] = f"{o['id']}_w{k + 1}"
        out.append(q)
        acc = b
    return out


def _texto_clave_en(plan: dict, a: float, b: float) -> bool:
    for o in plan.get("overlays", []):
        if "texto" not in o:
            continue
        t0 = float(o.get("t_in", 0))
        t1 = o.get("t_out", "fin")
        t1 = 1e9 if t1 == "fin" else float(t1)
        if t0 < b and t1 > a and (o.get("estilo") in ESTILOS_CLAVE or o.get("pos", "centro") == "centro"):
            return True
    return False


def _sin_reencuadre(efs):
    return [e for e in (efs or []) if (e if isinstance(e, str) else e.get("efecto") or e.get("preset"))
            not in ("reencuadre", "reencuadre_9x16")]


def reencuadrar_tomas(plan: dict, cambios: list) -> None:
    """Reencuadre por toma: `fondo` (panel para el texto) donde hay un texto clave encima; `auto` en el resto."""
    if plan.get("efectos"):
        plan["efectos"] = _sin_reencuadre(plan["efectos"]) or None
        if plan["efectos"] is None:
            plan.pop("efectos")
    t = 0.0
    spans = {}
    for ruta, tt, d in tomas_planas(plan):
        m = re.match(r"/timeline/(\d+)/tomas/(\d+)", ruta)
        k = (int(m.group(1)), int(m.group(2)))
        a, b = spans.get(k, (t, t))
        spans[k] = (min(a, t), t + d)
        t += d
    n_fondo = n_auto = n_zoom = 0
    for (gi, ti), (a, b) in spans.items():
        g = plan["timeline"][gi]
        toma = g["tomas"][ti]
        if toma.get("negro"):
            continue
        if g.get("efectos"):
            g["efectos"] = _sin_reencuadre(g["efectos"])
            if not g["efectos"]:
                g.pop("efectos")
        modo = "fondo" if _texto_clave_en(plan, a, b) else "auto"
        efs = _sin_reencuadre(toma.get("efectos"))
        toma["efectos"] = [{"efecto": "reencuadre", "modo": modo}] + efs
        n_fondo += modo == "fondo"
        n_auto += modo == "auto"
        # cámara suave: el zoom fuerte recortaría el HUD de la franja de gameplay
        if isinstance(toma.get("zoom"), list):
            z = [min(float(v), ZOOM_MAX) for v in toma["zoom"]]
            if z != toma["zoom"]:
                toma["zoom"] = z
                n_zoom += 1
        elif toma.get("movimiento") not in (None, "fijo"):
            toma["intensidad"] = round(min(float(toma.get("intensidad", 1.0)), 0.4), 2)
            n_zoom += 1
        for kf in toma.get("keyframes") or []:
            if "zoom" in kf:
                kf["zoom"] = min(float(kf["zoom"]), ZOOM_MAX)
    cambios.append(f"reencuadre por toma: {n_auto} auto (pila/fondo/seguir según el contenido), {n_fondo} fondo con "
                   "panel para textos clave")
    if n_zoom:
        cambios.append(f"cámara suavizada en {n_zoom} toma(s) (zoom <= {ZOOM_MAX}) para no recortar el HUD")


def formato_de(formato_o_plataforma: str) -> tuple[str, str | None]:
    """("9:16", None) para "9:16"; ("9:16", "whatsapp_estado") para "whatsapp_estado" o su alias "estado".
    Acepta un formato o un id de plataforma de engine.formatos (las verticales, 1:1, 4:5 y 16:9)."""
    if formato_o_plataforma in F.FORMATOS_VERSION:
        return formato_o_plataforma, None
    pid = F.ALIAS.get(formato_o_plataforma, formato_o_plataforma)
    pre = F.PRESETS.get(pid)
    if not pre:
        return formato_o_plataforma, None
    W, H = pre["ancho"], pre["alto"]
    fmt = next((k for k, (w, h, _) in F.FORMATOS_VERSION.items() if w * H == h * W), None)
    return (fmt, pid) if fmt else (formato_o_plataforma, None)


def crear_version(plan: dict, formato: str = "9:16", plataforma: str | None = None) -> tuple[dict, list[str]]:
    """Plan nuevo adaptado a `formato` ("9:16", "1:1", "4:5" o "16:9"). Devuelve (plan, cambios).
    `formato` también puede ser una plataforma: crear_version(plan, "whatsapp_estado") = 9:16 con las zonas seguras
    del estado de WhatsApp (barras arriba, «Responder» abajo; engine/formatos.py)."""
    formato, plat_de_formato = formato_de(formato)
    plataforma = plataforma or plat_de_formato
    if formato not in F.FORMATOS_VERSION:
        raise ValueError(f"formato '{formato}' no soportado; opciones: {', '.join(F.FORMATOS_VERSION)}")
    W, H, plat_def = F.FORMATOS_VERSION[formato]
    plan = copy.deepcopy(plan)
    pr = plan.setdefault("proyecto", {})
    W0, H0 = int(pr.get("ancho", 1920)), int(pr.get("alto", 1080))
    cambios = [f"formato {W0}x{H0} -> {W}x{H} ({F.PRESETS[F.nombre_plataforma(W, H, plataforma or plat_def)]['nombre']})"]
    pr["ancho"], pr["alto"] = W, H
    pr["plataforma"] = F.nombre_plataforma(W, H, plataforma or plat_def)
    if not F.es_horizontal(W, H) and pr.pop("letterbox", None):
        cambios.append("sin letterbox (solo en 16:9)")
    if pr.pop("posiciones", None):
        cambios.append("posiciones propias en px descartadas (se usan las del formato)")
    f_ancho = W / W0
    wm = pr.get("marca_agua")
    if isinstance(wm, dict):
        wm["ancho"] = int(round(wm.get("ancho", 190) * f_ancho * 1.3))
        if "margen" in wm:
            wm["margen"] = int(round(wm["margen"] * f_ancho))
    # imágenes y resplandores
    for o in plan.get("overlays", []):
        if "imagen" in o and o.get("ancho"):
            o["ancho"] = int(min(round(o["ancho"] * f_ancho * 1.3), F.ancho_util(W, H, pr["plataforma"])))
        if "resplandor" in o:
            r = o["resplandor"] = dict(o["resplandor"] or {})
            for k, d in (("ancho", 1700), ("alto", 760), ("margen_x", 200), ("margen_y", 150),
                         ("desenfoque", 120)):
                r[k] = int(round(r.get(k, d) * f_ancho * (1.3 if k != "desenfoque" else 1)))
        if "escena" in o:
            cambios.append("aviso: las escenas animadas conservan sus coordenadas; revísalas en el editor")
        if "imagen" in o or "resplandor" in o:
            if isinstance(o.get("dy"), (int, float)):
                o["dy"] = round(o["dy"] * min(W, H) / min(W0, H0) * (1.25 if H / W >= 1.5 else 1.0), 1)
            if isinstance(o.get("pos"), (int, float)):
                o["pos"] = round(o["pos"] * H / H0, 1)
    if not F.es_horizontal(W, H):
        reencuadrar_tomas(plan, cambios)
    else:
        for g in plan.get("timeline", []):
            for t in g.get("tomas", []):
                if t.get("efectos"):
                    t["efectos"] = _sin_reencuadre(t["efectos"])
        if plan.get("efectos"):
            plan["efectos"] = _sin_reencuadre(plan["efectos"])
    remaquetar_textos(plan, W0, H0, cambios)
    plan["_version_de_formato"] = {"origen": f"{W0}x{H0}", "formato": formato, "plataforma": pr["plataforma"]}
    return plan, cambios


def crear_version_proyecto(proy, formato: str = "9:16", plataforma: str | None = None) -> dict:
    """Crea la versión adaptada del plan actual del proyecto y la guarda como versión nueva (la vuelve la actual).
    Devuelve {"version": info, "cambios": [...], "errores": [...], "avisos": [...]}."""
    plan = proy.plan()
    if plan is None:
        raise ValueError("el proyecto todavía no tiene plan")
    nuevo, cambios = crear_version(plan, formato, plataforma)
    from .integracion import validar_con_motor
    errores, avisos = validar_con_motor(nuevo, proy.carpeta)
    info = proy.guardar_version(nuevo, f"versión {formato}", formato=formato, cambios=cambios,
                                errores=errores, avisos=avisos[:20])
    return {"version": info, "cambios": cambios, "errores": errores, "avisos": avisos}
