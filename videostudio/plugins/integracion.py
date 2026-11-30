# -*- coding: utf-8 -*-
"""Enganche de los plugins con el registro de efectos y con la unión de grupos del motor.

Puntos de extensión (aditivos; ver docs/plugins.md §6):
  * efectos/nucleo.py::buscar(nombre)  -> si el nombre no está en el registro, pregunta a `buscar_efecto(nombre)`
    (un plugin de tipo efecto/texto/generador se comporta como cualquier efecto del catálogo: desde/hasta, capas,
    al_beat, caché por toma).
  * engine/video.py::unir_grupos       -> `fijar_transiciones(trans)` antes de calcular la clave (fija
    id@versión#huella) y `filtro_transicion(...)` en lugar del xfade cuando la transición es un plugin GLSL.
"""
from __future__ import annotations

import json
import re

from . import motores
from . import params as P
from .biblioteca import cargar, es_ref_plugin
from .manifest import PluginError

ORDEN_POR_CATEGORIA = {"color": 30, "look": 30, "luz": 40, "deformación": 10, "deformacion": 10, "glitch": 60,
                       "retro": 60, "textura": 60, "overlay": 50, "partículas": 50, "particulas": 50, "texto": 55}
_EFECTOS: dict = {}
_VENTANA = ("desde", "hasta", "t", "al_beat", "cada", "efecto")
# tipos que se comportan como un efecto del catálogo (lista `efectos` del plan); los del Taller van en `graficos`
TIPOS_EFECTO = ("efecto", "texto", "generador")


def _orden(m: dict) -> float:
    if isinstance(m.get("orden"), (int, float)):
        return float(m["orden"])
    if m["tipo"] in ("texto", "generador"):
        return 55.0
    return float(ORDEN_POR_CATEGORIA.get(str(m.get("categoria", "")).lower(), 45))


def buscar_efecto(nombre: str):
    """Efecto (efectos.nucleo.Efecto) para 'id' o 'id@versión' de un plugin, o None si no es un plugin."""
    if not es_ref_plugin(nombre):
        return None
    try:
        pl = cargar(nombre)
    except PluginError:
        return None
    if pl.tipo not in TIPOS_EFECTO:     # transiciones y elementos del Taller (fondo, grafico, sonido, pieza...)
        return None
    clave = (nombre, pl.huella)
    if clave not in _EFECTOS:
        _EFECTOS[clave] = efecto_desde_plugin(pl)
    return _EFECTOS[clave]


def efecto_desde_plugin(pl):
    """Efecto del núcleo a partir de un Plugin (instalado o borrador)."""
    from videostudio.efectos.nucleo import Efecto, Param
    m = pl.manifest
    ps = {}
    for p in m.get("parametros", []):
        # tipo 'plugin': el núcleo no lo valida (puede ser {"kf": ...}); lo valida params.resolver al compilar
        ps[p["id"]] = Param(p.get("defecto"), p.get("nombre", ""), "plugin")
    disparo = motores.usa_golpe(m, pl.codigo)

    def fn(inst, ctx, comp, _pl=pl):
        aplicar_efecto(_pl, inst, ctx, comp)
    costo = {"ffmpeg": "bajo", "glsl": "medio", "js": "medio"}[pl.motor]
    return Efecto(pl.ref, "estilo", fn, ps, f"[plugin] {m.get('descripcion', '')}", costo, disparo, None, ())


def aplicar_efecto(pl, inst, ctx, comp) -> None:
    m = pl.manifest
    vals = P.resolver(m, inst.p, inst.donde or pl.ref, ignorar=_VENTANA)
    a, b = inst.a, inst.b
    golpes = ctx.disparos(inst) if inst.ef.disparo else []
    bpp = {k: ctx.beats_en(a, b, cada) for k, cada in P.usa_beat(vals).items()}
    orden = _orden(m)
    comp.claves.append(["plugin", pl.ref, pl.huella, motores.VERSION_MOTOR])
    if pl.motor == "ffmpeg":
        seg = motores.segmento_ffmpeg(m, pl.codigo, vals, VW=ctx.VW, VH=ctx.VH, fps=ctx.fps, s=ctx.s, a=a, b=b,
                                      dur=ctx.dur, golpes=golpes, beats_por_param=bpp, prefijo=comp.et("pg"))
        comp.add_post(orden, seg)
    elif pl.motor == "glsl":
        if not motores.libplacebo_disponible():
            comp.avisos.append(f"{pl.ref}: este equipo no tiene libplacebo/Vulkan; el efecto GLSL se omite")
            return
        sh = motores.glsl_libplacebo_efecto(m, pl.codigo, vals, fps=ctx.fps, ratio=ctx.VW / ctx.VH, VW=ctx.VW,
                                            VH=ctx.VH, a=a, b=b, golpes=golpes, beats_por_param=bpp)
        ruta = motores.ruta_shader(ctx.cache_dir, sh)
        comp.add_post(orden, motores.filtro_libplacebo(ruta, ctx.VW, ctx.VH))
    elif pl.motor == "js":
        from . import motor_js
        from videostudio.efectos import bloques as B
        ruta, generar = motor_js.capa(pl, vals, ctx, a, b, golpes, bpp)
        idx = comp.entrada_generada(ruta, generar, ident=["plugin_js", pl.huella, ruta[-40:]])
        B.capa_rgba(comp, orden, idx, t0=a, escalado="bicubic")


# ---------------------------------------------------------------------------------------------- transiciones
def fijar_transiciones(trans: list) -> list:
    """[(tipo, dur) | None] -> misma lista, con los plugins resueltos:
    ffmpeg -> ('custom:expr=...', dur) (xfade normal); glsl -> ('defx:id@ver#huella?params', dur)."""
    out = []
    for tr in trans:
        if not tr or not isinstance(tr[0], str) or not es_ref_plugin(tr[0]):
            out.append(tr)
            continue
        ref, vals = motores.parsear_tipo(tr[0])
        try:
            pl = cargar(ref)
        except PluginError as e:   # plugin borrado o de otro perfil: el render sigue con un fundido (y avisa)
            if "no instalado" not in str(e):
                raise
            print(f"   ! {e}: la transición se hace como fundido")
            try:
                from videostudio.engine import ffmpeg as _ff
                _ff.avisos_encoder.append(f"{e}: la transición se hizo como fundido")
            except Exception:  # noqa: BLE001
                pass
            out.append(("fade", tr[1]))
            continue
        if pl.tipo != "transicion":
            raise PluginError(f"'{pl.ref}' es un {pl.tipo}, no una transición")
        vals = P.resolver(pl.manifest, vals, f"transicion {pl.ref}")
        if pl.motor == "ffmpeg":
            out.append((motores.expr_transicion_ffmpeg(pl.manifest, pl.codigo, vals), tr[1]))
        else:
            q = json.dumps(vals, sort_keys=True, separators=(",", ":"))
            out.append((f"defx:{pl.ref}#{pl.huella}?{q}", tr[1]))
    return out


def filtro_transicion(cur: str, lab_b: str, tr, T: float, fps: int, VW: int, VH: int, salida: str,
                      cache_raiz: str) -> str | None:
    """Filtro que reemplaza al xfade para un plugin GLSL (None si `tr` no es un plugin GLSL)."""
    if not tr or not isinstance(tr[0], str) or not tr[0].startswith("defx:"):
        return None
    ref, _, resto = tr[0][5:].partition("#")
    _, _, q = resto.partition("?")
    vals = json.loads(q) if q else {}
    pl = cargar(ref)
    dur = float(tr[1])
    if not motores.libplacebo_disponible():
        print(f"   aviso: sin libplacebo/Vulkan; la transición {ref} se hace como fundido")
        return f"[{cur}][{lab_b}]xfade=transition=fade:duration={dur}:offset={T:.3f}[{salida}]"
    nd = max(1, int(round(dur * fps)))
    sh = motores.glsl_libplacebo_transicion(pl.manifest, pl.codigo, vals, nd, fps, VW / VH)
    ruta = motores.ruta_shader(cache_raiz, sh)
    pref = re.sub(r"[^a-z0-9]", "", salida.lower()) + "g"
    return motores.filtro_union_glsl(ruta, cur, lab_b, T, dur, fps, VW, VH, salida, pref)


# ---------------------------------------------------------------------------------------------- planes
def fijar_versiones(plan: dict) -> list[str]:
    """Reescribe en el plan crudo las referencias a plugins sin versión ('usr.gameboy') a 'usr.gameboy@1.2.0'
    (efectos en raíz, grupos y tomas; transiciones). Devuelve los cambios. Llamarlo al ACEPTAR/guardar un plan
    para que siempre se vea igual."""
    cambios = []

    def fijar_nombre(n: str) -> str:
        ref, sep, q = n.partition("?")
        if es_ref_plugin(ref) and "@" not in ref:
            try:
                nuevo = cargar(ref).ref + (sep + q if sep else "")
                cambios.append(f"{n} -> {nuevo}")
                return nuevo
            except PluginError:
                return n
        return n

    def lista(lst):
        for i, e in enumerate(lst or []):
            if isinstance(e, str):
                lst[i] = fijar_nombre(e)
            elif isinstance(e, dict) and isinstance(e.get("efecto"), str):
                e["efecto"] = fijar_nombre(e["efecto"])
    lista(plan.get("efectos"))
    for g in plan.get("timeline", []) or []:
        lista(g.get("efectos"))
        for t in g.get("tomas", []) or []:
            lista(t.get("efectos"))
        tr = g.get("transicion")
        if isinstance(tr, str):
            g["transicion"] = fijar_nombre(tr)
        elif isinstance(tr, dict) and isinstance(tr.get("tipo"), str):
            tr["tipo"] = fijar_nombre(tr["tipo"])
    for it in plan.get("graficos", []) or []:          # defx/2: elementos del Taller (y su sonido explícito)
        if isinstance(it, dict):
            for k in ("elemento", "sonido"):
                if isinstance(it.get(k), str):
                    it[k] = fijar_nombre(it[k])
    return cambios


def refs_en_plan(plan: dict) -> list[str]:
    """Plugins que usa un plan (para exportarlos junto con el proyecto o registrarlos en el estilo)."""
    out = []

    def ver(n):
        if isinstance(n, str) and es_ref_plugin(n.split("?", 1)[0]):
            out.append(n.split("?", 1)[0])

    def lista(lst):
        for e in lst or []:
            ver(e if isinstance(e, str) else (e or {}).get("efecto"))
    lista(plan.get("efectos"))
    for g in plan.get("timeline", []) or []:
        lista(g.get("efectos"))
        for t in g.get("tomas", []) or []:
            lista(t.get("efectos"))
        tr = g.get("transicion")
        ver(tr if isinstance(tr, str) else (tr or {}).get("tipo") if isinstance(tr, dict) else None)
    for it in plan.get("graficos", []) or []:
        if isinstance(it, dict):
            ver(it.get("elemento"))
            ver(it.get("sonido"))
    return sorted(set(out))
