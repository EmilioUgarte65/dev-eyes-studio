# -*- coding: utf-8 -*-
"""Registro completo: importa todos los módulos de efectos y genera el catálogo (Markdown para el LLM,
tabla para docs) directamente desde el registro."""
from __future__ import annotations

from . import camara, color, distorsion, estilo, particulas, tiempo, transiciones  # noqa: F401
from .nucleo import CATEGORIAS, PARAMS_DISPARO, REGISTRO
from .presets import PRESETS
from .transiciones import TRANSICIONES


def publicos() -> list:
    return [e for e in REGISTRO.values() if not e.nombre.startswith("_")]


def _fmt(v):
    import json
    return json.dumps(v, ensure_ascii=False)


def catalogo_llm(completo: bool = False) -> str:
    """Catálogo para el prompt del LLM. Por defecto la versión COMPACTA (~1k tokens: nombres + 1-2 parámetros
    clave por efecto, presets y transiciones); `completo=True` da una línea con descripción y todos los
    parámetros por efecto (~3.5k tokens)."""
    if not completo:
        return _catalogo_compacto()
    L = ["# Efectos (campo \"efectos\" en toma, grupo o raíz del plan)", "",
         "Cada efecto: \"nombre\" o {\"efecto\": \"nombre\", ...parámetros}. Todos aceptan desde/hasta (s; locales a la "
         "toma, o de SALIDA si van en la raíz). Los marcados ⏱ aceptan t (instante del golpe; por defecto el corte), "
         "al_beat (true = en cada beat) y cada (beats: 0.5, 1, 2, 4 = compás). En un grupo se aplican a cada toma.",
         "Costo: · bajo, ·· medio, ··· alto. Usa pocos efectos por toma (2-4) y sube la intensidad solo en los golpes.",
         ""]
    marca = {"bajo": "·", "medio": "··", "alto": "···"}
    for cat, titulo in CATEGORIAS.items():
        L.append(f"## {titulo}")
        for e in sorted(publicos(), key=lambda x: x.nombre):
            if e.categoria != cat:
                continue
            ps = ", ".join(f"{k}={_fmt(p.defecto)}" + (f"[{'|'.join(map(str, p.opciones))}]" if p.tipo == "enum" and
                                                      len(p.opciones) <= 8 and k != "nombre" else "")
                           for k, p in e.params.items() if k not in PARAMS_DISPARO)
            L.append(f"- {e.nombre}{' ⏱' if e.disparo else ''} {marca[e.costo]}: {e.desc} ({ps})")
        L.append("")
    L.append("## Presets (\"efectos\": [\"impacto\"] o {\"preset\": \"...\", \"desde\", \"hasta\", \"intensidad\"})")
    for k, p in PRESETS.items():
        L.append(f"- {k}: {p['desc']}")
    L.append("")
    L.append("## Transiciones extra (\"transicion\": {\"tipo\": \"...\", \"dur\": 0.3-0.6})")
    for k, t in TRANSICIONES.items():
        L.append(f"- {k}: {t['desc']}")
    L.append("")
    L.append("## Animaciones de texto extra (overlay \"anim\")")
    from .texto_fx import ANIMS_TEXTO
    for k, d in ANIMS_TEXTO.items():
        L.append(f"- {k}: {d}")
    return "\n".join(L) + "\n"


# parámetros que se muestran en el catálogo compacto (el resto va con su valor por defecto)
_CLAVE = {"crash_zoom": ("fuerza", "retorno"), "lut": ("nombre", "intensidad"), "pip": ("fuente", "esquina"),
          "pantalla_dividida": ("paneles", "fuentes"), "chispas": ("paleta", "cantidad"), "ken_burns": ("zoom_fin",),
          "whip_pan": ("modo", "direccion"), "reencuadre": ("modo",), "roll": ("grados", "modo"),
          "impact_frame": ("modo",), "strobe": ("color",), "eco": ("modo",), "light_leak": ("paleta",),
          "duotono": ("sombras", "luces"), "color_pop": ("tono",), "zoom_punto": ("x", "y", "zoom"),
          "onda_expansiva": ("x", "y"), "confeti": ("modo",), "rafagas_luz": ("color",), "espejo": ("modo",),
          "bloom": ("fuerza",), "lens_flare": ("opacidad",), "humo": ("cantidad",), "ripple": ("fuerza",),
          "halation": ("fuerza",), "tilt_shift": (), "rack_focus": ("modo",), "seguir": (), "crt": (),
          "estrellas": ("paleta",), "speed_lines": ("opacidad",)}


def _catalogo_compacto() -> str:
    from .nucleo import CATEGORIAS as CATS
    from .texto_fx import ANIMS_TEXTO
    L = ["# Efectos (clave \"efectos\" en toma, serie, grupo o raíz del plan)",
         "Forma: \"nombre\" | {\"efecto\":\"nombre\",param:valor} | \"preset\" | {\"preset\":\"nombre\",\"desde\",\"hasta\","
         "\"intensidad\"}. desde/hasta en s LOCALES a la toma (en la raíz: s de SALIDA; en un grupo: se aplica a cada "
         "toma). ⏱ = golpe: acepta t (por defecto el corte), al_beat:true y cada (beats; 4 = compás). Entre paréntesis, "
         "los parámetros útiles; omite los demás (van por defecto). *** = caro: solo en ventanas cortas. "
         "Máximo 2-3 efectos por toma; sin efectos en todas las tomas."]
    for cat, titulo in CATS.items():
        items = []
        for e in sorted(publicos(), key=lambda x: x.nombre):
            if e.categoria != cat:
                continue
            ks = _CLAVE.get(e.nombre)
            if ks is None:
                ks = [k for k, p in e.params.items() if k not in PARAMS_DISPARO and p.tipo in ("num", "int")][:1]
            ps = []
            for k in ks:
                p = e.params.get(k)
                if p is None:
                    continue
                if p.tipo == "enum" and len(p.opciones) <= 4:
                    ps.append(f"{k}:{'|'.join(map(str, p.opciones))}")
                else:
                    ps.append(k)
            items.append(f"{e.nombre}{'⏱' if e.disparo else ''}{'***' if e.costo == 'alto' else ''}"
                         + (f"({','.join(ps)})" if ps else ""))
        L.append(f"{titulo}: " + " ".join(items))
    L.append("LUTs (lut.nombre): " + ", ".join(_luts()))
    L.append("Presets: " + "; ".join(f"{k} = {p['desc'].split(':')[0].strip()}" for k, p in PRESETS.items()))
    L.append("Transiciones extra (transicion.tipo, dur 0.3-0.5): " + ", ".join(TRANSICIONES))
    L.append("Anim de texto extra (overlay.anim): " + ", ".join(ANIMS_TEXTO)
             + " (contador: el primer número del texto cuenta desde 0)")
    return "\n".join(L) + "\n"


def _luts() -> list:
    try:
        from .color import LUTS
        return list(LUTS)
    except Exception:
        return ["cine_teal_orange", "neon_gamer", "retro_8bit", "epico_oscuro", "atardecer", "noche_fria",
                "blanqueado", "vhs_desvaido"]


def tabla_docs() -> str:
    """Tabla Markdown completa (todos los parámetros) para docs/efectos.md."""
    L = []
    for cat, titulo in CATEGORIAS.items():
        L.append(f"### {titulo}\n")
        L.append("| Efecto | ⏱ | Costo | Descripción | Parámetros (defecto) |")
        L.append("|---|---|---|---|---|")
        for e in sorted(publicos(), key=lambda x: x.nombre):
            if e.categoria != cat:
                continue
            ps = "<br>".join(f"`{k}`={_fmt(p.defecto)}: {p.desc}" for k, p in e.params.items())
            al = f" (alias: {', '.join(e.alias)})" if e.alias else ""
            L.append(f"| `{e.nombre}`{al} | {'sí' if e.disparo else ''} | {e.costo} | {e.desc} | {ps} |")
        L.append("")
    return "\n".join(L)
