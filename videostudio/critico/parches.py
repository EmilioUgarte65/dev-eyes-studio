# -*- coding: utf-8 -*-
"""Arreglos del crítico como JSON Patch (RFC 6902) sobre el plan crudo; los aplica `brain.planificador.aplicar_patch`.

Dos fuentes: (1) arreglos deterministas por chequeo (sin IA: mover un texto que tapa la cara, regresar el logo a su
tamaño nativo, quitar la campanita final, quitar el negro inicial, recortar lo que sobra de duración) y (2) los
`parche` que propone la crítica visual, filtrados por rutas permitidas. Antes de aceptarlos, cada grupo se aplica y
se valida con el motor (`pipeline.integracion.validar_con_motor`); el que rompe el plan se descarta.

    from videostudio.critico import parches
    grupos = parches.para_chequeos(ctx, chequeos, visuales)   # [{"chequeo", "ops": [{"op","path","value"?}], "motivo"}]
    plan2, aceptados, rechazados = parches.aplicar_validado(plan, grupos, carpeta)
"""
from __future__ import annotations

import copy
import re

MIN_TOMA_S = 0.8            # una toma recortada nunca queda más corta que esto
MIN_GANCHO_S = 1.0          # la primera toma (el gancho) no baja de 1 s
MIN_FIRMA_S = 1.5           # la última (firma del logo) no baja de 1.5 s
# rutas que la crítica visual puede tocar (nunca fuentes, voz ni música: cuestan dinero o cambian el contenido)
RUTAS_PERMITIDAS = re.compile(
    r"^/(overlays|graficos|cues|luz|cuadro|sfx|flashes|efectos|estilos)(/|$)"
    r"|^/timeline/\d+/tomas/\d+/(cuadro|zoom|pan_x|pan_y|efectos|shake|movimiento|keyframes|desenfoque|oscurecer|"
    r"color)(/|$)|^/timeline/\d+/transicion(/|$)|^/proyecto/(fundido_entrada|fundido_salida|look)(/|$)"
    r"|^/audio_pro/(sfx|musica/ducking|swells|silencios_dramaticos|voz_sobre_resto_db)(/|$)")


def _get(doc, ruta: str):
    cur = doc
    for p in [x.replace("~1", "/").replace("~0", "~") for x in ruta.lstrip("/").split("/")] if ruta else []:
        cur = cur[int(p)] if isinstance(cur, list) else cur[p]
    return cur


def _existe(doc, ruta: str) -> bool:
    try:
        _get(doc, ruta)
        return True
    except (KeyError, IndexError, ValueError, TypeError):
        return False


def _set(plan, ruta: str, valor) -> dict:
    """op «replace» si existe, «add» si no (en objetos «add» también reemplaza)."""
    return {"op": "replace" if _existe(plan, ruta) else "add", "path": ruta, "value": valor}


# ====================================================================== tiempos
def mapa_recorte(cortes: list[tuple]):
    """Función t → t' que quita los tramos `cortes` [(a, b)] de la salida (un t dentro de un corte cae en a)."""
    cs = sorted((float(a), float(b)) for a, b in cortes if b > a)

    def f(t: float) -> float:
        quitado = 0.0
        for a, b in cs:
            if t >= b:
                quitado += b - a
            elif t > a:
                return round(a - quitado, 4)
        return round(t - quitado, 4)
    return f


def _remapear(plan: dict, f, total_nuevo: float) -> list[dict]:
    """Ops que mueven todo lo que tiene tiempo absoluto de salida con `f`. Overlays/gráficos que quedan sin
    duración se quitan (de atrás para adelante, para no mover índices)."""
    ops, quitar = [], []

    def mover(ruta, v):
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            n = f(float(v))
            if abs(n - v) > 1e-6:
                ops.append({"op": "replace", "path": ruta, "value": n})
    for clave in ("overlays", "graficos"):
        for i, o in enumerate(plan.get(clave) or []):
            if not isinstance(o, dict):
                continue
            a, b = o.get("t_in"), o.get("t_out")
            if isinstance(a, (int, float)) and isinstance(b, (int, float)) and f(b) - f(a) < 0.1:
                quitar.append((clave, i))
                continue
            mover(f"/{clave}/{i}/t_in", a)
            mover(f"/{clave}/{i}/t_out", b)
    for clave, campo in (("sfx", "t"), ("flashes", "t"), ("cues", "t")):
        for i, o in enumerate(plan.get(clave) or []):
            if isinstance(o, dict):
                mover(f"/{clave}/{i}/{campo}", o.get(campo))
    for i, e in enumerate(plan.get("efectos") or []):
        if isinstance(e, dict):
            for campo in ("t", "desde", "hasta"):
                mover(f"/efectos/{i}/{campo}", e.get(campo))
    for i, e in enumerate((plan.get("luz") or {}).get("eventos") or []):
        if isinstance(e, dict):
            mover(f"/luz/eventos/{i}/t", e.get("t"))
    for i, c in enumerate((plan.get("voz") or {}).get("continua") or []):
        if isinstance(c, dict):
            mover(f"/voz/continua/{i}/en", c.get("en"))
    for i, tr in enumerate((plan.get("musica") or {}).get("tramos") or []):
        if isinstance(tr, dict) and isinstance(tr.get("hasta"), (int, float)) and isinstance(tr.get("en"), (int, float)):
            # la música sigue de corrido: solo se recorta lo que pasa del final nuevo
            fin = tr["en"] + tr["hasta"] - tr.get("desde", 0)
            if fin > total_nuevo + 1e-3:
                ops.append({"op": "replace", "path": f"/musica/tramos/{i}/hasta",
                            "value": round(max(tr.get("desde", 0) + 0.1, tr["hasta"] - (fin - total_nuevo)), 4)})
    if "duracion" in (plan.get("proyecto") or {}):
        ops.append({"op": "replace", "path": "/proyecto/duracion", "value": round(total_nuevo, 4)})
    for clave, i in sorted(quitar, key=lambda p: (p[0], -p[1])):
        ops.append({"op": "remove", "path": f"/{clave}/{i}"})
    return ops


def recortar(ctx, exceso: float, *, evitar: list | None = None, plan: dict | None = None) -> list[dict]:
    """Quita `exceso` s del final de las tomas del medio, prefiriendo las que no tienen voz en ese tramo; si no
    alcanza, también de la primera (sin bajar de 1 s: el gancho) y de la última (sin bajar de 1.5 s: la firma).
    `plan` = plan sobre el que se calculan las rutas de los tiempos (por defecto el del contexto).
    → ops (durs nuevas + tiempos movidos)."""
    tomas = list(ctx.tomas)
    if exceso <= 0.01 or not tomas:
        return []
    medio = tomas[1:-1] if len(tomas) > 2 else tomas
    voz = list(ctx.voz) + list(evitar or [])

    def con_voz(a, b):
        return any(x < b and y > a for x, y in voz)
    cand = sorted(medio, key=lambda t: (con_voz(t["t1"] - min(exceso, t["dur"]), t["t1"]), -t["dur"] * t["n"]))
    if len(tomas) > 2:
        cand += [dict(tomas[0], _min=MIN_GANCHO_S), dict(tomas[-1], _min=MIN_FIRMA_S)]
    resto, ops, cortes = exceso, [], []
    for t in cand:
        if resto <= 0.005:
            break
        libre = (t["dur"] - t.get("_min", MIN_TOMA_S)) * t["n"]
        if libre <= 0.05:
            continue
        q = min(resto, libre)
        ops.append({"op": "replace", "path": t["ruta"] + "/dur", "value": round(t["dur"] - q / t["n"], 4)})
        cortes.append((t["t1"] - q, t["t1"]))
        resto -= q
    if not ops:
        return []
    total = (ctx.total or 0) - (exceso - max(0.0, resto))
    return ops + _remapear(plan if plan is not None else ctx.plan, mapa_recorte(cortes), total)


# ====================================================================== por chequeo
def _posicion_lejos(ctx, ref: str, cara_y: float, t0: float, t1: float) -> str | None:
    """Posición con nombre (engine/formatos.posiciones) para un overlay clásico que tapa una cara: la primera que no
    choca con ninguna cara (agrandada 10 %) en este orden (R30: el texto va abajo, no tapa lo importante); si
    todas chocan, la más lejana."""
    from videostudio.engine import formatos as F
    from .chequeos import interseccion
    pos = F.posiciones(ctx.W, ctx.H, ctx.H, 0, ctx.plataforma)
    caja = next((c for c in ctx.cajas if c.get("ref") == ref), None)
    h = caja["caja"][3] if caja else 0.1
    caras = [[f[0] - 0.1 * f[2], f[1] - 0.1 * f[3], 1.2 * f[2], 1.2 * f[3]]
             for k in range(7) for f in ctx.caras_en(t0 + (t1 - t0) * k / 6)]
    mejor, dmax = None, -1.0
    for nombre in ("tercio_inferior", "abajo", "barra_inferior", "tercio_superior", "arriba", "barra_superior"):
        if nombre not in pos:
            continue
        y = pos[nombre] / ctx.H
        caja2 = [caja["caja"][0], y - h / 2, caja["caja"][2], h] if caja else [0.1, y - h / 2, 0.8, h]
        if not any(interseccion(caja2, f) > 0 for f in caras):
            return nombre
        if abs(y - cara_y) > dmax:
            mejor, dmax = nombre, abs(y - cara_y)
    return mejor


def _simular(plan: dict, grupos: list[dict]) -> dict:
    """El plan como quedaría con `grupos` aplicados (los que fallan se saltan)."""
    from videostudio.brain.planificador import aplicar_patch
    actual = plan
    for g in grupos:
        try:
            actual = aplicar_patch(actual, g["ops"])
        except Exception:  # noqa: BLE001
            pass
    return actual


def para_chequeos(ctx, lista: list[dict], visuales: list[dict] | None = None) -> list[dict]:
    """Grupos de arreglos: [{"chequeo", "ops": [...], "motivo"}]. Orden: primero los que no mueven tiempos ni
    índices, luego los de la IA (`visuales`), luego quitar sonidos y, AL FINAL, el que mueve tiempos (quitar la toma
    negra o recortar duración), calculado sobre el plan ya simulado para que sus rutas e índices sigan valiendo."""
    plan = ctx.plan
    grupos: list[dict] = []

    def grupo(chequeo, ops, motivo):
        ops = [o for o in ops if o]
        if ops:
            grupos.append({"chequeo": chequeo, "ops": ops, "motivo": motivo})
    malos = [c for c in lista if not c.get("ok")]
    negro = any(c["id"] in ("negro_inicial", "portada") and c.get("gravedad") == "grave" for c in malos)
    # 1) negro inicial / portada negra: sin fundido de entrada; el título del gancho se ve completo en el cuadro 0
    if negro:
        ops = []
        if ((plan.get("proyecto") or {}).get("fundido_entrada") or 0) > 0:
            ops.append({"op": "replace", "path": "/proyecto/fundido_entrada", "value": 0})
        for c in ctx.cajas:
            if (c.get("ref") or "").startswith("/overlays/") and c["t0"] <= 0.05 and c.get("tipo") == "texto" \
                    and c.get("anim") not in (None, "ninguna"):
                ops.append(_set(plan, c["ref"] + "/anim", "ninguna"))
                break
        grupo("negro_inicial", ops, "el video empieza con imagen (sin fundido desde negro)")
    # 2) texto o logo sobre la cara: a la posición/zona más lejos de la cara
    for c in malos:
        if c["id"] != "texto_sobre_cara":
            continue
        d = c.get("datos") or {}
        ref = d.get("ref") or ""
        if ref.startswith("/overlays/"):
            o = _get(plan, ref)
            nombre = _posicion_lejos(ctx, ref, d.get("cara_y", 0.4), d.get("t0", 0), d.get("t1", 0))
            ops = [_set(plan, ref + "/pos", nombre)] if nombre else []
            if "dy" in o:
                ops.append({"op": "remove", "path": ref + "/dy"})
            grupo("texto_sobre_cara", ops, f"{ref} a «{nombre}», lejos de la cara")
        elif ref.startswith("/graficos/"):
            zona = "abajo" if d.get("cara_y", 0.4) < 0.55 else "arriba"
            grupo("texto_sobre_cara", [_set(plan, ref + "/zona", zona), _set(plan, ref + "/evitar_caras", True)],
                  f"{ref} a la zona «{zona}» y evitando caras")
    # 3) logo agrandado: a su tamaño nativo
    for c in malos:
        if c["id"] != "logo_agrandado":
            continue
        d = c.get("datos") or {}
        ref = d.get("ref") or ""
        if ref.startswith("/overlays/") and d.get("nativo"):
            o = _get(plan, ref)
            esc = float(o.get("escala", 1.0) or 1.0)
            ops = []
            if esc > 1.0:
                ops.append({"op": "replace", "path": ref + "/escala", "value": 1.0})
                esc = 1.0
            ops.append(_set(plan, ref + "/ancho", int(d["nativo"][0] / esc)))
            grupo("logo_agrandado", ops, f"{ref} a su ancho nativo ({d['nativo'][0]} px)")
        elif ref.startswith("/graficos/") and d.get("ratio"):
            esc = float(_get(plan, ref).get("escala", 1.0) or 1.0)
            grupo("logo_agrandado", [_set(plan, ref + "/escala", round(esc / d["ratio"], 3))],
                  f"{ref}: escala sin agrandar")
    # 4) texto chico: al mínimo legible
    for c in malos:
        d = c.get("datos") or {}
        if c["id"] == "texto_ilegible" and (d.get("ref") or "").startswith("/overlays/") and d.get("minimo"):
            grupo("texto_ilegible", [_set(plan, d["ref"] + "/tamano", int(d["minimo"]))], "texto al mínimo legible")
    # 5) voz baja (audio de producción)
    if any(c["id"] == "voz_sobre_resto" and c.get("gravedad") == "grave" for c in malos) and \
            isinstance(plan.get("audio_pro"), dict):
        actual = float(plan["audio_pro"].get("voz_sobre_resto_db", 10) or 10)
        grupo("voz_sobre_resto", [_set(plan, "/audio_pro/voz_sobre_resto_db", min(16.0, actual + 2.0))],
              "pedirle a la mezcla 2 dB más de voz sobre el resto")
    # 6) plano: tomas clásicas con zoom casi quieto → acercamiento que se note (alternando entrar/salir)
    if any(c["id"] == "plano" and c.get("gravedad") == "media" for c in malos):
        ops, k = [], 0
        for t in ctx.tomas:
            tm = _get(plan, t["ruta"])
            if t["negro"] or tm.get("cuadro") is not None or tm.get("keyframes") or tm.get("movimiento"):
                continue
            z = tm.get("zoom")
            rango = abs(z[1] - z[0]) if isinstance(z, list) and len(z) == 2 else 0.0
            if rango < 0.1:
                ops.append(_set(plan, t["ruta"] + "/zoom", [1.0, 1.18] if k % 2 == 0 else [1.18, 1.02]))
                k += 1
        grupo("plano", ops, "más movimiento de cámara en las tomas quietas")
    grupos.extend(visuales or [])
    # 7) campanitas al final: se quitan (los sfx de atrás para adelante)
    for c in malos:
        if c["id"] != "campanitas_final":
            continue
        refs = (c.get("datos") or {}).get("refs") or []
        ops = [{"op": "remove", "path": f"/sfx/{i}"}
               for i in sorted({int(r.split("/")[2]) for r in refs if r and r.startswith("/sfx/")}, reverse=True)]
        ops += [_set(plan, r, False) for r in sorted(set(refs)) if r and r.startswith("/graficos/")]
        if any(r == "/audio_pro" for r in refs) and isinstance(plan.get("audio_pro"), dict):
            prev = ((plan["audio_pro"].get("sfx") or {}).get("prohibidos_al_final") or [])
            nuevos = sorted(set(prev) | {"ding", "victoria", "campanita", "fanfarria", "latido"})
            ops.append(_set(plan, "/audio_pro/sfx", {**(plan["audio_pro"].get("sfx") or {}),
                                                     "prohibidos_al_final": nuevos}))
        grupo("campanitas_final", ops, "sin campanitas ni ding al final")
    # 8) lo que mueve tiempos, al final y sobre el plan simulado
    primera = ctx.tomas[0] if ctx.tomas else None
    if negro and primera and primera["negro"] and len(ctx.tomas) > 1:
        sim = _simular(plan, grupos)
        gi = int(re.findall(r"\d+", primera["ruta"])[0])
        ops = []
        if len((sim["timeline"][gi] or {}).get("tomas") or []) > 1:
            ops.append({"op": "remove", "path": primera["ruta"]})
        else:
            if len(sim["timeline"]) > gi + 1 and sim["timeline"][gi + 1].get("transicion"):
                ops.append({"op": "remove", "path": f"/timeline/{gi + 1}/transicion"})
            ops.append({"op": "remove", "path": f"/timeline/{gi}"})
        ops += _remapear(sim, mapa_recorte([(0.0, primera["t1"])]), (ctx.total or 0) - primera["t1"])
        grupo("negro_inicial", ops, f"quitar la toma negra del principio ({primera['t1']:.2f} s)")
    else:
        for c in malos:
            if c["id"] == "duracion" and c.get("gravedad") in ("grave", "media"):
                if plan.get("edicion") and not plan.get("timeline"):
                    break
                d = c.get("datos") or {}
                base = ctx.total or d.get("actual") or 0
                exceso = base - float(d.get("objetivo") or base)
                grupo("duracion", recortar(ctx, exceso, plan=_simular(plan, grupos)),
                      f"recortar {exceso:.2f} s de las tomas del medio")
                break
    return grupos


# ====================================================================== parches de la crítica visual
def filtrar_visuales(problemas: list[dict]) -> tuple[list[dict], list[str]]:
    """Grupos con los `parche` que propuso la IA y que tocan solo rutas permitidas (sin quitar elementos de listas:
    movería los índices de los demás arreglos). → (grupos, descartados)."""
    grupos, fuera = [], []
    for p in problemas or []:
        ops = p.get("parche") or []
        if not isinstance(ops, list) or not ops:
            continue
        buenos = []
        for o in ops:
            if not isinstance(o, dict) or o.get("op") not in ("add", "replace", "remove") or \
                    not isinstance(o.get("path"), str) or not RUTAS_PERMITIDAS.search(o["path"]) or \
                    (o["op"] == "remove" and o["path"].rsplit("/", 1)[-1].isdigit()) or \
                    (o["op"] != "remove" and "value" not in o):
                fuera.append(str(o)[:120])
                continue
            buenos.append({k: o[k] for k in ("op", "path", "value") if k in o})
        if buenos:
            grupos.append({"chequeo": "visual:" + str(p.get("tipo", ""))[:40], "ops": buenos,
                           "motivo": str(p.get("sugerencia", ""))[:160]})
    return grupos, fuera


def _validar(plan: dict, carpeta: str | None, validar=None) -> list[str]:
    if validar is not None:
        return validar(plan) or []
    from videostudio.pipeline.integracion import validar_con_motor
    errores, _ = validar_con_motor(plan, carpeta)
    return errores


def aplicar_validado(plan: dict, grupos: list[dict], carpeta: str | None, *, validar=None) -> tuple:
    """Aplica los grupos en orden; un grupo que no se puede aplicar o deja el plan inválido se descarta (los demás
    siguen). → (plan_nuevo, aceptados, rechazados[{grupo, error}])."""
    from videostudio.brain.planificador import aplicar_patch
    actual = copy.deepcopy(plan)
    aceptados, rechazados = [], []
    base = set(_validar(actual, carpeta, validar))     # errores que ya traía el plan no son culpa del parche
    for g in grupos:
        try:
            nuevo = aplicar_patch(actual, g["ops"])
        except Exception as e:  # noqa: BLE001  (ruta inexistente, índice fuera de rango)
            rechazados.append({"grupo": g, "error": f"no se pudo aplicar: {e}"[:200]})
            continue
        errs = [e for e in _validar(nuevo, carpeta, validar) if e not in base]
        if errs:
            rechazados.append({"grupo": g, "error": "; ".join(errs[:3])[:300]})
            continue
        actual = nuevo
        aceptados.append(g)
    return actual, aceptados, rechazados
