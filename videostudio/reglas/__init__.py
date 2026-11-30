# -*- coding: utf-8 -*-
"""REGLAS AUTOMÁTICAS «cada vez que… haz…» (docs/reglas.md).

    from videostudio import reglas
    r = reglas.crear(proy, {"texto": "cada vez que diga TV pon un ding",
                            "disparador": {"tipo": "palabra", "valor": "TV", "variantes": ["te ve"]},
                            "acciones": [{"tipo": "sfx", "sonido": "ding"}, {"tipo": "sticker", "imagen": "logo"}],
                            "min_sep": 2, "duracion": 1.2})
    reglas.listar(proy)                          # reglas con sus coincidencias (s de fuente y de salida)
    reglas.decidir(proy, "r1", "c1a2b3c4d", "descartada")      # aprobar o descartar una por una
    reglas.aplicar(proy)                         # pone en el plan lo aprobado (nueva versión) -> {version, resumen}
    reglas.reaplicar(proy)                       # tras editar o agregar material: recalcula y vuelve a aplicar
    reglas.guardar_plantilla(proy, "r1"); reglas.usar_plantilla(proy, "p1")
    reglas.desde_texto("cuando se ría pon risas", proy)          # lenguaje natural -> regla (IA, tarea "reglas")

Disparadores: analysis.eventos.TIPOS (palabra, frase, muletilla, silencio, ocr, escena, corte, aplausos, golpe,
pico, persona, beat, downbeat, gesto, cursor, clic, risa, objeto). Acciones: modelo.ACCIONES.
"""
from __future__ import annotations

import copy

from . import modelo
from .modelo import ACCIONES, ESTADOS, FORMATO, normalizar  # noqa: F401
from .motor import aplicar as _aplicar_plan, calcular, etapas_faltantes, quitar_de_reglas  # noqa: F401


def _analisis(proy) -> dict:
    return proy.analisis() or {"medios": []}


def _recalcular(proy, d: dict, rid: str | None = None):
    an, plan = _analisis(proy), proy.plan()
    for r in d["reglas"]:
        if rid is None or r["id"] == rid:
            try:
                r["coincidencias"] = calcular(r, an, plan, proy.carpeta)
                r["faltan"] = etapas_faltantes(an, r)
                r.pop("error", None)
            except Exception as e:  # noqa: BLE001
                r["error"] = str(e)[:300]


def resumen_regla(r: dict) -> dict:
    cs = r.get("coincidencias") or []
    return {**r, "n": len(cs), "n_aprobadas": sum(c.get("estado") == "aprobada" for c in cs),
            "n_pendientes": sum(c.get("estado") == "pendiente" for c in cs),
            "n_fuera": sum(not c.get("en_edicion") for c in cs)}


def listar(proy) -> dict:
    d = modelo.cargar(proy)
    return {"formato": d["formato"], "reglas": [resumen_regla(r) for r in d["reglas"]],
            "aplicado": d.get("aplicado"), "acciones": list(ACCIONES)}


def obtener(proy, rid: str) -> dict:
    r = next((x for x in modelo.cargar(proy)["reglas"] if x["id"] == rid), None)
    if r is None:
        raise KeyError(f"no existe la regla {rid}")
    return resumen_regla(r)


def crear(proy, regla: dict, origen: str = "panel") -> dict:
    def fn(d):
        r = normalizar({**regla, "origen": regla.get("origen") or origen}, modelo.nuevo_id(d))
        r["coincidencias"] = []
        d["reglas"].append(r)
        _recalcular(proy, d, r["id"])
        return r
    return resumen_regla(modelo.modificar(proy, fn))


def actualizar(proy, rid: str, cambios: dict) -> dict:
    """Cambia nombre, activa, disparador, acciones, min_sep, desfase, duración, max o revisar. Si cambió algo del
    disparador, recalcula las coincidencias (conserva aprobadas/descartadas por id)."""
    def fn(d):
        i = next((k for k, x in enumerate(d["reglas"]) if x["id"] == rid), None)
        if i is None:
            raise KeyError(f"no existe la regla {rid}")
        viejo = d["reglas"][i]
        nuevo = normalizar({**viejo, **{k: v for k, v in cambios.items() if k not in ("id", "coincidencias")}}, rid)
        nuevo["creada"] = viejo.get("creada") or nuevo["creada"]
        nuevo["coincidencias"] = viejo.get("coincidencias") or []
        d["reglas"][i] = nuevo
        if any(k in cambios for k in ("disparador", "min_sep", "max", "revisar")):
            _recalcular(proy, d, rid)
        return nuevo
    return resumen_regla(modelo.modificar(proy, fn))


def borrar(proy, rid: str) -> bool:
    def fn(d):
        n = len(d["reglas"])
        d["reglas"] = [x for x in d["reglas"] if x["id"] != rid]
        return len(d["reglas"]) != n
    return modelo.modificar(proy, fn)


def decidir(proy, rid: str, cid: str, estado: str, ajuste: dict | None = None) -> dict:
    """Aprobar / descartar / dejar pendiente UNA coincidencia; `ajuste` {desfase, duracion} solo para ella."""
    if estado not in ESTADOS:
        raise ValueError(f"estado inválido (opciones: {', '.join(ESTADOS)})")

    def fn(d):
        r = next((x for x in d["reglas"] if x["id"] == rid), None)
        if r is None:
            raise KeyError(f"no existe la regla {rid}")
        c = next((x for x in r.get("coincidencias") or [] if x["id"] == cid), None)
        if c is None:
            raise KeyError(f"no existe la coincidencia {cid}")
        c["estado"] = estado
        if ajuste:
            c["ajuste"] = {k: float(v) for k, v in ajuste.items() if k in ("desfase", "duracion")}
        return c
    return modelo.modificar(proy, fn)


def decidir_todas(proy, rid: str, estado: str) -> int:
    def fn(d):
        r = next((x for x in d["reglas"] if x["id"] == rid), None)
        if r is None:
            raise KeyError(f"no existe la regla {rid}")
        for c in r.get("coincidencias") or []:
            c["estado"] = estado
        return len(r.get("coincidencias") or [])
    return modelo.modificar(proy, fn)


def recalcular(proy, rid: str | None = None) -> dict:
    modelo.modificar(proy, lambda d: _recalcular(proy, d, rid))
    return listar(proy)


def vista_previa(proy) -> tuple[dict, dict]:
    """(plan con las reglas aplicadas, resumen) SIN guardar."""
    plan = proy.plan()
    if plan is None:
        raise ValueError("Todavía no hay video: las reglas se aplican cuando exista el plan")
    d = modelo.cargar(proy)
    return _aplicar_plan(plan, d["reglas"], _analisis(proy), proy.carpeta)


def aplicar(proy, validar: bool = True, guardar: bool = True) -> dict:
    """Aplica lo aprobado al plan actual y lo guarda como versión nueva («reglas»). Devuelve
    {cambio, version, resumen, errores, avisos}. Si el motor rechaza el plan, no se guarda (errores)."""
    nuevo, res = vista_previa(proy)
    actual = proy.plan()
    if nuevo == actual:
        return {"cambio": False, "version": None, "resumen": res, "errores": [], "avisos": []}
    errores, avisos = [], []
    if validar:
        try:
            from videostudio.pipeline.integracion import validar_con_motor
            errores, avisos = validar_con_motor(nuevo, proy.carpeta)
        except Exception as e:  # noqa: BLE001
            avisos = [f"no se pudo validar con el motor: {e}"]
    info = None
    if guardar and not errores:
        puestas = sum(v["puestas"] for v in res["reglas"].values())
        info = proy.guardar_version(nuevo, "reglas", resumen=f"reglas automáticas: {puestas} elementos"
                                    + (f", {res['cortes']} tomas cortadas" if res["cortes"] else ""))
        modelo.modificar(proy, lambda d: d.__setitem__("aplicado", res))
        modelo.modificar(proy, lambda d: _recalcular(proy, d))
    return {"cambio": True, "version": info, "resumen": res, "errores": errores, "avisos": avisos[:10]}


def aplicar_a(plan: dict, proy) -> tuple[dict, dict | None]:
    """PURA (no guarda): `plan` con las reglas del proyecto re-aplicadas (coincidencias recalculadas contra ESE
    plan). Para el pipeline: llamarla antes de validar un plan nuevo (generar, ajustar, guardar del editor), así
    las reglas siguen la edición sin otra versión ni otra vista previa. Sin reglas devuelve (plan, None)."""
    d = modelo.cargar(proy)
    if not d["reglas"]:
        return plan, None
    an = _analisis(proy)
    regs = copy.deepcopy(d["reglas"])
    for r in regs:
        try:
            r["coincidencias"] = calcular(r, an, plan, proy.carpeta)
        except Exception:  # noqa: BLE001
            pass
    return _aplicar_plan(plan, regs, an, proy.carpeta)


def pendiente_reaplicar(proy) -> bool:
    """¿El plan actual no refleja las reglas (p. ej. tras un ajuste o una edición a mano)?"""
    plan = proy.plan()
    if plan is None or not modelo.cargar(proy)["reglas"]:
        return False
    nuevo, _r = aplicar_a(plan, proy)
    return nuevo != plan


def reaplicar(proy, validar: bool = True) -> dict:
    """Al cambiar la edición o agregar material: recalcula las coincidencias y vuelve a aplicar (si hay reglas)."""
    if not modelo.cargar(proy)["reglas"]:
        return {"cambio": False, "version": None, "resumen": None, "errores": [], "avisos": []}
    recalcular(proy)
    return aplicar(proy, validar=validar)


def quitar_todo(proy) -> dict:
    """Quita del plan todo lo que pusieron las reglas (no borra las reglas)."""
    plan = copy.deepcopy(proy.plan() or {})
    n = quitar_de_reglas(plan)
    if not n:
        return {"cambio": False}
    return {"cambio": True, "version": proy.guardar_version(plan, "reglas", resumen=f"se quitaron {n} elementos de reglas")}


# ----------------------------------------------------------------------------- plantillas
def guardar_plantilla(proy, rid: str, nombre: str | None = None) -> dict:
    r = obtener(proy, rid)
    lista = modelo.plantillas()
    p = {k: v for k, v in r.items() if k in ("nombre", "texto", "disparador", "acciones", "min_sep", "desfase",
                                              "duracion", "max", "revisar")}
    p["id"] = "p" + str(1 + max([int(x["id"][1:]) for x in lista if str(x.get("id", "p0"))[1:].isdigit()] or [0]))
    p["nombre"] = (nombre or r["nombre"])[:80]
    p["disparador"] = {k: v for k, v in p["disparador"].items() if k != "medio"}
    lista.append(p)
    modelo.guardar_plantillas(lista)
    return p


def plantillas() -> list[dict]:
    return modelo.plantillas()


def borrar_plantilla(pid: str) -> bool:
    lista = modelo.plantillas()
    nueva = [p for p in lista if p.get("id") != pid]
    modelo.guardar_plantillas(nueva)
    return len(nueva) != len(lista)


def usar_plantilla(proy, pid: str) -> dict:
    p = next((x for x in modelo.plantillas() if x.get("id") == pid), None)
    if p is None:
        raise KeyError(f"no existe la plantilla {pid}")
    return crear(proy, {k: v for k, v in p.items() if k != "id"}, origen="plantilla")


# ----------------------------------------------------------------------------- lenguaje natural (sin chat)
ESQUEMA_REGLA = {
    "type": "object", "required": ["disparador", "acciones"],
    "properties": {"nombre": {"type": "string"}, "disparador": {"type": "object", "required": ["tipo"]},
                   "acciones": {"type": "array", "minItems": 1}, "min_sep": {"type": "number"},
                   "desfase": {"type": "number"}, "duracion": {"type": "number"}}}
INSTRUCCIONES = (
    "Conviertes una instrucción «cada vez que… haz…» en una regla JSON para un editor de video. "
    "disparador.tipo: palabra|frase|muletilla|silencio|ocr|escena|corte|aplausos|golpe|pico|persona|beat|downbeat|"
    "gesto|cursor|clic|risa|objeto. valor = lo que se busca (palabra o frase dicha, texto en pantalla, etiqueta de "
    "escena, gesto: levantar la mano|aplaudir|saltar|señalar, objeto en español) y valor_en = el objeto en inglés "
    "para CLIP; variantes = otras formas de decirlo o de transcribirlo (p. ej. TV: «te ve»); para cifras usa "
    "{\"tipo\":\"palabra\",\"patron\":\"^\\\\d+([.,]\\\\d+)?%?$\"}. acciones (lista): sfx {sonido: ding|salto|moneda|"
    "powerup|corazon|golpe|victoria|palmada|boom|hit|whoosh|riser o un archivo}, efecto {efecto|preset del catálogo, "
    "params}, flash {intensidad}, texto {texto ('{valor}' = lo que se dijo), pos, anim, estilo}, sticker {imagen: "
    "logo|alias|ruta o emoji}, escena {guion}, cortar, acelerar {factor}, camara {efecto: crash_zoom|zoom_punto|"
    "snap_zoom|shake_impacto}, marcador {nombre}. min_sep = s mínimos entre disparos, desfase = s antes(-)/después(+), "
    "duracion = s que dura lo que se pone. Responde SOLO el JSON.")


def desde_texto(texto: str, proy=None, llamar=None) -> dict:
    """Regla (sin guardar) desde lenguaje natural con el proveedor de la tarea «reglas»."""
    if llamar is not None:
        r = llamar(texto)
    else:
        from videostudio.brain import proveedores
        r = proveedores.ejecutar("Instrucción: " + texto.strip(), tarea="reglas", proyecto=proy, schema=ESQUEMA_REGLA,
                                 sistema=INSTRUCCIONES, esfuerzo="low", timeout=120, etiqueta="reglas|desde_texto")
    j = dict(r.get("json") or {})
    j["texto"] = texto.strip()
    return normalizar(j, "nueva")
