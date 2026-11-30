# -*- coding: utf-8 -*-
""""Gusto" determinista: lo que hace que el tráiler automático se vea como la v2.1 hecha a mano, sin gastar
tokens del LLM. Se aplica UNA vez, al plan recién generado (marca `_gusto` en el plan: los ajustes posteriores
del usuario no se deshacen). La regla de formato 9:16 (reencuadre) se aplica siempre.

Qué fija (plantilla épica; referencia: ejemplos/trailer_v2_1.plan.json y la presentación original (Trailer.mp4, carpeta externa)):
  * Look, letterbox cinemascope, color de acento de la marca y estilos de texto con nombre (los del motor:
    engine.plan.ESTILOS_BASE) escritos explícitos en el plan para que cualquier lector los vea.
  * Tamaños mínimos de texto: ~130 px en la barra inferior, >= 190 px (hasta 250) el mensaje clave al centro,
    siempre ajustados para que quepan a lo ancho.
  * Apertura con logo grande + resplandor + "PRESENTA" (si el primer grupo es negro).
  * Cierre: logo grande (~1150 px) con resplandor en el golpe final, título del juego y texto de cierre, flash,
    boom y la toma de fondo desenfocada.
  * Marca de agua del logo en la barra superior entre la apertura y el cierre.
  * Reparto de tomas entre TODAS las fuentes de video (cambia tomas de los montajes rápidos por segmentos
    buenos de la fuente menos usada, dentro del análisis y fuera de los tramos a evitar).
  * Efectos con criterio si el LLM no puso ninguno: preset "impacto" en el primer golpe del drop.
Todo en px de 1920x1080; en otros formatos se escala.

Tipo «promo de app» (plantilla `app`, 9-nov-2026): NO usa nada de lo épico. Reglas duras del usuario (ver
`_gusto_app`): sin negro ni «PRESENTA» al inicio y sin fundido de entrada; golpe de sonido (y de zoom) en t = 0;
cierre de máximo 3 s desde que aterriza el logo; teaser o promo de máximo 15 s; el logo nunca se agranda; contorno
grueso en los textos; nada de campanitas, fanfarrias ni latidos al final; caída corta del sonido al terminar. El kit
de marca aplica colores, tipografía y marca de agua, pero no su intro/outro (romperían el gancho y el cierre).

Ronda 2 (9-nov-2026): la plantilla sale de `analysis.perfiles.familia_de(brief, análisis)`; la familia `teaser`
(promo o teaser, también desde cero) lleva las mismas reglas duras que `app`. Esas reglas entienden las claves nuevas
del plan: una pieza de logo en `graficos` cuenta como cierre (no se duplica), las tomas negras con `graficos` encima
son contenido (no se quitan), recortar el teaser recorre también `graficos`, `cues` y `luz` con tiempo, el golpe de
t = 0 no se repite si el bus de `audio_pro` ya suena ahí y la cámara de `cuadro` no recibe un `crash_zoom` extra.

    plan, cambios = aplicar_gusto(plan, analisis, {"tipo_video": "marketing", "familia": "teaser"})
"""
from __future__ import annotations

import copy
import math
import os
import re

from .integracion import consumo_fuente, dur_toma, medios_por_id, rangos_evitar, tomas_planas, total_timeline

MARCA = "_gusto"
LOOK_EPICO = {"contraste": 1.12, "saturacion": 1.32, "brillo": 0.02, "vineta": "PI/4.2"}
# mínimos (px a 1920x1080): palabra suelta / frase en la barra, mensaje clave al centro (corto = golpe final)
MIN_BARRA_PALABRA, MIN_BARRA, MIN_CENTRO_CORTO, MIN_CENTRO, MIN_OTRO = 130, 110, 250, 200, 90
CORTO = 10   # caracteres
LOGO_GRANDE, MARCA_AGUA = 1150, 190
CIERRE_MIN = 6.0   # s: con menos no se agrega el bloque de cierre (logo, título, flash, boom)
# tipo «promo de app» (reglas del usuario, docs/analisis-y-cerebro.md §6.5)
TOPE_TEASER = 15.0        # s: teaser o promo («no más de 15 s y siempre con un gancho»)
CIERRE_APP_MAX = 3.0      # s: del aterrizaje del logo al final
CIERRE_APP = 2.5          # s: cierre cuando la app lo arma o lo recorta (logo cae ~1 s y se sostiene 1-1.5 s)
GANCHO_APP = 1.2          # s: el gancho no se recorta nunca
RESERVA_REMATE = 2.0      # s: antes del cierre (el remate) tampoco se recorta si hay de dónde
CONTORNO_APP = 0.10       # contorno de los textos = 0.10 x tamaño (grueso, estilo comercial / juego)
APP_FUNDIDO_VIDEO = 0.3   # s máx. de fundido a negro al final: el logo se sostiene, no se apaga
APP_FUNDIDO_AUDIO = 0.8   # s máx. de fundido final del audio: golpe corto y caída natural
LOGO_APP_ANCHO, LOGO_APP_ALTO = 0.62, 0.30   # fracción del cuadro para el logo de cierre que agrega la app
# nombres de archivo de sfx que no van al final (campanitas, ding, fanfarria, victoria 8-bit, coros) y nunca (latidos)
_RE_SFX_FINAL_MALO = re.compile(r"campan|(?<![a-z])ding(?![a-z])|chime|(?<![a-z])bells?(?![a-z])|fanfar|victor|"
                                r"(?<![a-z])coro(?![a-z])|choir|jingle|(?<![a-z])tada(?![a-z])", re.I)
_RE_SFX_LATIDO = re.compile(r"latid|heart_?beat", re.I)
FAMILIAS_REGLAS_APP = ("app", "teaser")   # familias con las reglas duras de la promo corta (teaser ≤ 15 s, cierre ≤ 3 s…)
PROHIBIDOS_AL_FINAL = ["ding", "victoria", "campanita", "fanfarria", "latido"]
_RE_LOGO_ELEMENTO = re.compile(r"(^|[._])logo", re.I)


# ====================================================================== utilidades
def estilo_usuario() -> dict:
    """Valores de las plantillas SIN IA del perfil de estilo del usuario (estilo.defaults_plantilla(): color de
    acento, tipografía, tamaño y posición de texto, anim, transición...). {} si no hay perfil o falla."""
    try:
        from videostudio.estilo.perfil import defaults_plantilla
        d = defaults_plantilla()
        return d if isinstance(d, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def plantilla_sin_ia(cuestionario: dict | None = None) -> dict:
    """Parámetros de partida para una plantilla sin IA: el estilo del usuario, con lo que diga el cuestionario
    encima (color_principal, formato). Lo usan las plantillas rápidas y el gusto cuando el plan no trae algo."""
    d = dict(estilo_usuario())
    c = cuestionario or {}
    if c.get("color_principal"):
        d["color_acento"] = c["color_principal"]
    return d


def escala(plan: dict) -> float:
    pr = plan.get("proyecto") or {}
    W, H = pr.get("ancho", 1920), pr.get("alto", 1080)
    return max(W / 1920.0, min(W, H) / 1080.0 * 0.75)


def _num(x, n=3):
    return round(_f(x), n)


def _f(v, defecto: float = 0.0) -> float:
    """float tolerante (datos escritos por la IA): None, bool o texto raro -> defecto."""
    if isinstance(v, bool) or v is None:
        return defecto
    try:
        return float(v)
    except (TypeError, ValueError):
        return defecto


def beats_salida(plan: dict) -> list[float]:
    """Segundos de SALIDA de cada beat (sigue la canción reeditada por tramos)."""
    m = plan.get("musica") or {}
    bpm = m.get("bpm")
    if not bpm:
        return []
    spb = 60.0 / bpm
    sc = spb * m.get("beats_por_compas", 4)
    pb = float(m.get("primer_beat", 0.0))
    out = set()
    for t in m.get("tramos", []):
        if "fuente" in t and t["fuente"] != m.get("fuente"):
            continue
        a = t["desde"] if "desde" in t else pb + t.get("compas_desde", 0) * sc
        b = t["hasta"] if "hasta" in t else pb + t.get("compas_hasta", 0) * sc
        en = t["en"] if "en" in t else t.get("en_compas", 0) * sc
        k = max(0, int((a - pb) // spb))
        while pb + k * spb < b - 1e-6:
            tb = pb + k * spb
            if tb >= a - 1e-6:
                out.add(round(en + tb - a, 3))
            k += 1
    return sorted(out)


def _cerca(beats, t, maxd=0.3):
    if not beats:
        return t
    b = min(beats, key=lambda x: abs(x - t))
    return b if abs(b - t) <= maxd else t


def _fuente_tipografia(plan: dict, nombre: str) -> str | None:
    from videostudio.engine.plan import FONTS_WIN, TIPOGRAFIAS_BASE
    p = {**TIPOGRAFIAS_BASE, **(plan.get("tipografias") or {})}.get(nombre, nombre)
    for c in (p, os.path.join(FONTS_WIN, p), os.path.join(FONTS_WIN, os.path.basename(p))):
        if os.path.isfile(c):
            return c
    return None


def _ancho_texto(fuente: str | None, texto: str, tam: int) -> float:
    try:
        from PIL import ImageFont
        f = ImageFont.truetype(fuente, tam)
        l, _, r, _ = f.getbbox(texto, stroke_width=max(4, tam // 16))
        return r - l
    except Exception:
        return len(texto) * tam * 0.72


def _estilos(plan: dict) -> dict:
    from videostudio.engine.plan import ESTILOS_BASE
    return {**ESTILOS_BASE, **(plan.get("estilos") or {})}


def _tam_efectivo(plan: dict, ov: dict) -> tuple[int, str]:
    est = _estilos(plan).get(ov.get("estilo") or "", {})
    return int(ov.get("tamano", est.get("tamano", 120))), ov.get("tipografia", est.get("tipografia", "seguibl.ttf"))


def _ruta_fuente(fu: dict, alias) -> str:
    v = fu.get(alias, alias)
    return os.path.normcase(os.path.abspath(str(v if isinstance(v, str) else (v or {}).get("ruta", alias))))


def _es_logo(plan, ov) -> bool:
    """El overlay usa EL logo del proyecto: alias "logo" (el medio con rol logo) o la misma ruta. Las demás
    imágenes (img1, img2…, aunque su archivo se llame «logo…») no cuentan como logo."""
    if "imagen" not in ov:
        return False
    if ov["imagen"] == "logo":
        return True
    fu = plan.get("fuentes") or {}
    return "logo" in fu and _ruta_fuente(fu, ov["imagen"]) == _ruta_fuente(fu, "logo")


def _texto_norm(s: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFD", str(s or "")).encode("ascii", "ignore").decode().upper()
    return re.sub(r"[^A-Z0-9]+", " ", s).strip()


# ====================================================================== reglas
def regla_formato(plan: dict, analisis: dict | None) -> list[str]:
    """Planes verticales (alto > ancho) con fuentes horizontales: reencuadre global obligatorio (si no, el
    motor estira la imagen)."""
    from videostudio.engine.formatos import es_horizontal
    pr = plan.get("proyecto") or {}
    W, H = pr.get("ancho", 1920), pr.get("alto", 1080)
    if es_horizontal(W, H):
        return []
    efs = plan.get("efectos") or []
    nombres = {(e if isinstance(e, str) else e.get("efecto") or e.get("preset")) for e in efs}
    if nombres & {"reencuadre", "reencuadre_9x16"}:
        return []
    for g in plan.get("timeline", []):          # reencuadre por toma (p. ej. "Crear versión para…"): ya está
        for t in [g] + list(g.get("tomas", [])):
            if any((e if isinstance(e, str) else e.get("efecto")) in ("reencuadre", "reencuadre_9x16")
                   for e in t.get("efectos") or []):
                return []
    plan["efectos"] = [{"efecto": "reencuadre", "modo": "auto"}] + list(efs)
    return [f"{W}x{H}: se agregó el reencuadre global (modo auto: pila, fondo o seguir según la toma) para no "
            "estirar las fuentes horizontales"]


def _reglas_vertical(plan, cambios):
    """Vertical y cuadrado: frases cortas (2-3 palabras por pantalla en 9:16, con la palabra activa resaltada),
    textos del borde al tercio medio-bajo (fuera de la interfaz de TikTok/Reels/Shorts). El motor además ajusta todo
    texto al área segura (engine/formatos.py)."""
    from videostudio.engine.formatos import es_horizontal
    pr = plan.get("proyecto") or {}
    W, H = pr.get("ancho", 1920), pr.get("alto", 1080)
    if es_horizontal(W, H):
        return
    from .formatos import remaquetar_textos
    remaquetar_textos(plan, W, H, cambios)


def _defaults_proyecto(plan, cuest, cambios):
    pr = plan.setdefault("proyecto", {})
    if "look" not in pr:
        pr["look"] = dict(LOOK_EPICO)
        cambios.append("look épico por defecto")
    W, H = pr.get("ancho", 1920), pr.get("alto", 1080)
    if "letterbox" not in pr and W > H and cuest.get("letterbox") is not False:
        pr["letterbox"] = {"alto_imagen": int(round(H * 780 / 1080 / 2)) * 2}
        cambios.append("letterbox cinemascope")
    col = plan.setdefault("colores", {})
    if cuest.get("color_principal") and "acento" not in col:
        col["acento"] = cuest["color_principal"]
    elif "acento" not in col and estilo_usuario().get("color_acento"):
        col["acento"] = estilo_usuario()["color_acento"]   # perfil de estilo del usuario (docs/estilo.md)


def _materializar_estilos(plan):
    """Copia al plan los estilos/tipografías base que usa (el plan queda autocontenido para otros lectores)."""
    from videostudio.engine.plan import TIPOGRAFIAS_BASE, estilos_base
    pr = plan.get("proyecto") or {}
    base = estilos_base(pr.get("ancho", 1920), pr.get("alto", 1080))     # tamaños del formato de salida
    est = plan.setdefault("estilos", {})
    usados = {o.get("estilo") for o in plan.get("overlays", []) if o.get("estilo")}
    for n in sorted(usados):
        if n not in est and n in base:
            est[n] = dict(base[n])
    tips = plan.setdefault("tipografias", {})
    for e in est.values():
        t = e.get("tipografia")
        if t in TIPOGRAFIAS_BASE and t not in tips:
            tips[t] = TIPOGRAFIAS_BASE[t]
    col = plan.setdefault("colores", {})
    if any(e.get("color") == "acento" for e in est.values()) and "acento" not in col:
        col["acento"] = estilo_usuario().get("color_acento") or "#FFD23F"
    for k in ("estilos", "tipografias", "colores"):
        if not plan[k]:
            plan.pop(k)


def _tamanos(plan, cambios, esc):
    pr = plan.get("proyecto") or {}
    W = pr.get("ancho", 1920)
    from videostudio.engine.formatos import es_horizontal
    if not es_horizontal(W, pr.get("alto", 1080)):
        return            # vertical/cuadrado: tamaños del formato; el motor parte en líneas lo que no cabe
    max_w = 0.92 * W
    n = 0
    for ov in plan.get("overlays") or []:
        if not isinstance(ov, dict) or "texto" not in ov or str(ov.get("id", "")).startswith(("sub_", "auto_")):
            continue
        if ov.get("estilo") in ("presenta", "cierre"):
            continue
        tam, tip = _tam_efectivo(plan, ov)
        pos = ov.get("pos", "centro")
        corto = len(str(ov["texto"]).strip()) <= CORTO
        if pos in ("barra_inferior", "barra_superior"):
            minimo = MIN_BARRA_PALABRA if corto else MIN_BARRA
        elif pos == "centro":
            minimo = MIN_CENTRO_CORTO if corto else MIN_CENTRO
        else:
            minimo = MIN_OTRO
        minimo *= esc
        objetivo = max(tam, int(round(minimo)))
        fuente = _fuente_tipografia(plan, tip)
        w = _ancho_texto(fuente, str(ov["texto"]), objetivo)
        if w > max_w:
            objetivo = int(objetivo * max_w / w)
        if objetivo != tam:
            ov["tamano"] = objetivo
            n += 1
    # contornos que el LLM dejó finos para textos que ahora son más grandes
    est = plan.get("estilos") or {}
    for nom, e in est.items():
        if not isinstance(e, dict):
            continue
        tams = [int(_f(o.get("tamano", e.get("tamano", 120)), 120)) for o in plan.get("overlays") or []
                if isinstance(o, dict) and o.get("estilo") == nom]
        if "borde" in e and tams and _f(e["borde"], 99) < 0.6 * max(4, max(tams) / 16):
            e.pop("borde")
    if n:
        cambios.append(f"tamaño de {n} texto(s) ajustado (barra >= {int(MIN_BARRA * esc)}-{int(MIN_BARRA_PALABRA * esc)}"
                       f" px, centro >= {int(MIN_CENTRO * esc)}-{int(MIN_CENTRO_CORTO * esc)} px, sin salirse del ancho)")


def _apertura(plan, cuest, cambios, esc):
    fu = plan.get("fuentes") or {}
    if "logo" not in fu or not plan.get("timeline"):
        return 0.0
    g0 = plan["timeline"][0]
    if not isinstance(g0, dict) or not g0.get("tomas") or not all(t.get("negro") for t in g0["tomas"]):
        return 0.0
    d0 = sum(dur_toma(t, plan) for t in g0["tomas"])
    ovs = plan.setdefault("overlays", [])
    if d0 < 1.5 or any(_es_logo(plan, o) and _f(o.get("t_in", 0)) < d0 for o in ovs):
        return d0 if d0 >= 1.5 else 0.0
    fin = _num(d0 - 0.05)
    # textos "PRESENTA" que el LLM haya puesto en la apertura se reemplazan por el bloque
    plan["overlays"] = ovs = [o for o in ovs if not ("texto" in o and _f(o.get("t_in", 0)) < d0
                                                    and "PRESENTA" in _texto_norm(o["texto"]))]
    bloque = [
        {"id": "auto_apertura_resplandor", "resplandor": {}, "t_in": 0.2, "t_out": fin, "anim": "fade", "pos": "centro",
         "dy": _num(-30 * esc, 1)},
        {"id": "auto_apertura_logo", "imagen": "logo", "ancho": int(LOGO_GRANDE * esc), "t_in": 0.3, "t_out": fin,
         "anim": "fade", "pos": "centro", "dy": _num(-30 * esc, 1)},
        {"id": "auto_apertura_presenta", "texto": "PRESENTA", "estilo": "presenta", "t_in": min(1.2, _num(d0 * 0.5)),
         "t_out": fin, "anim": "fade", "pos": "centro", "dy": _num(190 * esc, 1)},
    ]
    plan["overlays"] = bloque + ovs
    cambios.append("apertura: logo grande + resplandor + PRESENTA")
    return d0


def _golpe_cierre(plan, total, beats):
    """Instante del golpe del logo final: inicio del último grupo si cae en los últimos 3-8 s, si no total-5,
    llevado al beat más cercano."""
    tl = plan.get("timeline") or []
    ini_ult = total - sum(d for r, _t, d in tomas_planas(plan) if r.startswith(f"/timeline/{len(tl) - 1}/"))
    t = ini_ult if 3.0 <= total - ini_ult <= 8.0 else total - 5.0
    t = _cerca(beats, t, 0.6)
    return _num(max(0.0, min(max(t, total - 8.0), total - 3.0)))


def _cierre(plan, cuest, cambios, esc, total, beats):
    fu = plan.get("fuentes") or {}
    ovs = plan.setdefault("overlays", [])
    if total < CIERRE_MIN:   # video demasiado corto para el bloque de cierre (quedaría en tiempos negativos)
        return _num(total)
    tg = _golpe_cierre(plan, total, beats)
    ventana = total - 9.0
    grande = [o for o in ovs if _es_logo(plan, o) and _f(o.get("t_in", 0)) >= ventana
              and _f(o.get("ancho") or 0) >= 0.75 * LOGO_GRANDE * esc]
    if grande or "logo" not in fu:
        return tg
    nombre, cierre = cuest.get("nombre"), cuest.get("texto_cierre") or cuest.get("cta")
    quitar = {_texto_norm(x) for x in (nombre, cierre) if x}
    nuevos, recortados = [], 0
    for o in ovs:
        t_in = _f(o.get("t_in", 0))
        t_out = total if o.get("t_out", "fin") in ("fin", None) else _f(o["t_out"], total)
        if t_in >= ventana and (_es_logo(plan, o) or "resplandor" in o):
            continue   # logo chico o resplandor del LLM: lo reemplaza el bloque
        if "texto" in o and t_in >= ventana and _texto_norm(o["texto"]) in quitar:
            continue
        if t_out > tg and t_in < tg:   # nada encima del logo
            o = dict(o, t_out=_num(max(t_in + 0.3, tg - 0.05)))
            recortados += 1
        elif t_in >= tg and "texto" in o:
            continue
        nuevos.append(o)
    bpm = _f((plan.get("musica") or {}).get("bpm"), 0.0)
    spb = (60.0 / bpm) if bpm > 0 else 0.5
    t_tit = _num(tg + 2 * spb)
    t_txt = _num(tg + 2 * spb + 0.55)
    bloque = [
        {"id": "auto_cierre_resplandor", "resplandor": {}, "t_in": _num(max(0, tg - 0.15)), "t_out": "fin",
         "anim": "fade", "pos": "centro", "dy": _num(-90 * esc, 1)},
        {"id": "auto_cierre_logo", "imagen": "logo", "ancho": int(LOGO_GRANDE * esc), "t_in": tg, "t_out": "fin",
         "anim": "slam", "pos": "centro", "dy": _num(-90 * esc, 1)},
    ]
    if nombre:
        bloque.append({"id": "auto_cierre_titulo", "texto": str(nombre).upper(), "estilo": "titulo", "t_in": t_tit,
                       "t_out": "fin", "anim": "slam", "pos": "centro", "dy": _num(170 * esc, 1)})
    if cierre:
        bloque.append({"id": "auto_cierre_texto", "texto": str(cierre).upper(), "estilo": "cierre", "t_in": t_txt,
                       "t_out": "fin", "anim": "fade", "pos": "centro", "dy": _num(290 * esc, 1)})
    # el título no puede salirse del ancho
    for o in bloque:
        if "texto" in o:
            tam, tip = _tam_efectivo(plan, o)
            tam = int(tam * esc)
            w = _ancho_texto(_fuente_tipografia(plan, tip), o["texto"], tam)
            W = (plan.get("proyecto") or {}).get("ancho", 1920)
            if w > 0.9 * W:
                tam = int(tam * 0.9 * W / w)
            if tam != _tam_efectivo(plan, o)[0]:
                o["tamano"] = tam
    plan["overlays"] = nuevos + bloque
    # flash y sonido en el golpe
    fl = plan.setdefault("flashes", [])
    if not any(isinstance(f, dict) and isinstance(f.get("t"), (int, float)) and abs(f["t"] - tg) < 0.2 for f in fl):
        fl.append({"t": tg, "intensidad": 1.0})
    sfx = plan.setdefault("sfx", [])
    # los sfx con "archivo" (blips, efectos de escenas) no traen "tipo"; "t" puede faltar o no ser número
    def _t(s):
        t = s.get("t") if isinstance(s, dict) else None
        return t if isinstance(t, (int, float)) else None
    if not any(_t(s) is not None and s.get("tipo") == "boom" and _t(s) is not None and abs(_t(s) - tg) < 0.35 for s in sfx):
        sfx.append({"tipo": "boom", "t": tg})
    if nombre and not any(_t(s) is not None and abs(_t(s) - t_tit) < 0.2 for s in sfx):
        sfx.append({"tipo": "golpe", "t": t_tit})
    _fondo_desenfocado(plan, tg, cambios)
    cambios.append(f"cierre: logo {int(LOGO_GRANDE * esc)} px + resplandor en {tg} s"
                   + (f", título '{nombre}'" if nombre else "") + (f", '{cierre}'" if cierre else "")
                   + (f"; {recortados} overlay(s) terminan antes del logo" if recortados else ""))
    return tg


def _fondo_desenfocado(plan, tg, cambios):
    """La toma bajo el logo final va desenfocada (como la v2.1). Si empieza mucho antes del golpe, se parte."""
    tl = plan.get("timeline") or []
    if not tl or not isinstance(tl[-1], dict) or not tl[-1].get("tomas"):
        return
    g = tl[-1]
    t = total_timeline(plan) - sum(dur_toma(x, plan) * (len(x.get("serie", [])) or 1) for x in g["tomas"])
    for i, x in enumerate(g["tomas"]):
        n = len(x.get("serie", [])) or 1
        d = dur_toma(x, plan)
        fin = t + d * n
        if fin > tg + 0.3:
            if x.get("negro") or x.get("desenfoque"):
                return
            if "serie" in x or "rampa" in x or x.get("congelar"):
                if t >= tg - 1.0:
                    x["desenfoque"] = True
                return
            corte = tg - t
            if corte >= 0.8:   # partir: la primera parte normal, la segunda desenfocada
                vel = _f(x.get("velocidad", 1.0), 1.0)
                a = {k: v for k, v in x.items() if k not in ("dur", "beats", "oscurecer")}
                b = copy.deepcopy(a)
                a["dur"] = _num(corte)
                b["dur"] = _num(d - corte)
                b["inicio"] = _num(_f(x.get("inicio", 0)) + corte * vel)
                b["desenfoque"] = True
                for k in ("zoom", "pan_x", "pan_y", "shake"):
                    b.pop(k, None)
                b["zoom"] = [1.0, 1.08]
                g["tomas"][i:i + 1] = [a, b]
            else:
                x["desenfoque"] = True
            cambios.append("cierre: toma de fondo desenfocada bajo el logo")
            return
        t = fin


def _marca_agua(plan, cambios, esc, t_desde, t_hasta):
    pr = plan.setdefault("proyecto", {})
    if "logo" not in (plan.get("fuentes") or {}) or pr.get("marca_agua"):
        return
    if t_hasta - t_desde < 5:
        return
    pr["marca_agua"] = {"imagen": "logo", "ancho": int(MARCA_AGUA * esc), "desde": _num(t_desde, 2),
                        "hasta": _num(t_hasta, 2), "pos": "barra_superior", "alinear": "derecha",
                        "margen": int(40 * esc)}
    cambios.append(f"marca de agua del logo en la barra superior ({t_desde:.1f}-{t_hasta:.1f} s)")


def _repartir_fuentes(plan, analisis, cuest, cambios, cuota: float = 0.7):
    """Cada video debe tener al menos cuota/N de las tomas; si no, se cambian tomas de las series de la fuente
    más usada por los mejores segmentos no usados de la que falta."""
    med = medios_por_id(analisis or {})
    vids = [k for k, m in med.items() if m.get("tipo") == "video" and k in (plan.get("fuentes") or {})]
    if len(vids) < 2:
        return
    tomas = [(r, t, d) for r, t, d in tomas_planas(plan) if not t.get("negro") and t.get("fuente") in vids]
    if len(tomas) < 6:
        return
    evitar = rangos_evitar(cuest)
    usados = {a: [(_f(t.get("inicio")), _f(t.get("inicio")) + consumo_fuente(t, d)) for r, t, d in tomas
                  if t["fuente"] == a] for a in vids}
    minimo = math.ceil(cuota / len(vids) * len(tomas) - 1e-9)   # 2 videos: >= 35 % cada uno
    cambiadas = {}
    for falta in vids:
        cuenta = lambda a: sum(1 for _r, t, _d in tomas if t["fuente"] == a)  # noqa: E731
        necesita = minimo - cuenta(falta)
        if necesita <= 0:
            continue
        a_mus = med[falta].get("analisis") or {}
        muertos = [(m["t0"], m["t1"]) for m in a_mus.get("muertos", [])]
        # sin anuncios/cargas (perfil: "evitar"); punt ya pondera el contenido clave del perfil
        segs = sorted((s for s in a_mus.get("segmentos", []) if not s.get("muerto") and not s.get("evitar")),
                      key=lambda s: -s["punt"])
        # candidatos a reemplazar: elementos de series (montaje rápido) de la fuente más usada, alternados
        mas = max(vids, key=cuenta)
        cands = [(r, t, d) for r, t, d in tomas if t["fuente"] == mas and "/serie/" in r]
        cands = cands[1::2] + cands[0::2]
        for r, t, d in cands:
            if necesita <= 0:
                break
            c = consumo_fuente(t, d)
            elegido = None
            for s in segs:
                if s["t1"] - s["t0"] < c + 0.05:
                    continue
                ini = min(max(s["t0"], s.get("pico", s["t0"]) - 0.3 * c), s["t1"] - c - 0.02)
                fin = ini + c
                if any(ea == falta and ini < e1 and fin > e0 for ea, e0, e1, _ in evitar):
                    continue
                if any(ini < m1 and fin > m0 for m0, m1 in muertos):
                    continue
                if any(min(fin, u1) - max(ini, u0) > 0 for u0, u1 in usados[falta]):
                    continue
                elegido = _num(ini, 2)
                usados[falta].append((ini, fin))
                break
            if elegido is None:
                break
            p = r.strip("/").split("/")
            it = plan["timeline"][int(p[1])]["tomas"][int(p[3])]["serie"][int(p[5])]
            if isinstance(it, list):
                it[0], it[1] = falta, elegido
            else:
                it["fuente"], it["inicio"] = falta, elegido
            t["fuente"] = falta
            cambiadas[falta] = cambiadas.get(falta, 0) + 1
            necesita -= 1
    for a, n in cambiadas.items():
        cambios.append(f"reparto de fuentes: {n} toma(s) de montaje ahora usan {a}")


def _efectos_con_criterio(plan, cambios):
    usa = bool(plan.get("efectos")) or any(g.get("efectos") or any(t.get("efectos") for t in g.get("tomas") or [])
                                           for g in plan.get("timeline") or [])
    if usa:
        return
    from videostudio.efectos.transiciones import TRANSICIONES
    if any(isinstance(g.get("transicion"), dict) and g["transicion"].get("tipo") in TRANSICIONES
           for g in plan.get("timeline", [])):
        return
    # el drop: grupo con id/etiqueta "drop"; si no, el que tenga más tomas
    tl = plan.get("timeline", [])
    cands = ([g for g in tl if re.search(r"drop", str(g.get("id", "")), re.I)]
             or [g for g in tl if re.match(r"\s*drop", str(g.get("etiqueta", "")), re.I)])
    g = cands[0] if cands else (max(tl[1:], key=lambda g: len(g.get("tomas", []))) if len(tl) > 1 else None)
    if not g or not g.get("tomas"):
        return
    t0 = g["tomas"][0]
    if "serie" in t0:   # el preset va solo en la primera toma de la serie: se separa esa toma
        if not t0["serie"]:
            return
        prim = t0["serie"][0]
        a, ini = (prim[0], prim[1]) if isinstance(prim, list) else (prim.get("fuente"), prim.get("inicio", 0))
        sola = {k: v for k, v in t0.items() if k != "serie"}
        sola.update(fuente=a, inicio=ini, efectos=["impacto"])
        if len(t0["serie"]) > 1:
            t0["serie"] = t0["serie"][1:]
            g["tomas"].insert(0, sola)
        else:
            g["tomas"][0] = sola
    else:
        t0["efectos"] = ["impacto"]
    cambios.append(f"efectos: preset 'impacto' en el primer golpe de '{g.get('id', 'drop')}'")


# ====================================================================== kit de marca (docs/marca.md §2)
POS_MARCA = {"esquina_sup_der": ("barra_superior", "derecha"), "esquina_sup_izq": ("barra_superior", "izquierda"),
             "esquina_inf_der": ("barra_inferior", "derecha"), "esquina_inf_izq": ("barra_inferior", "izquierda"),
             "arriba": ("barra_superior", "derecha"), "abajo": ("barra_inferior", "derecha"),
             "sup_der": ("barra_superior", "derecha"), "sup_izq": ("barra_superior", "izquierda"),
             "inf_der": ("barra_inferior", "derecha"), "inf_izq": ("barra_inferior", "izquierda")}


def kit_de(carpeta: str | None) -> dict | None:
    """Kit de marca del proyecto (<proyecto>/marca.json) None si no tiene (los proyectos viejos no toman el kit actual)."""
    try:
        from videostudio.marca import kit_proyecto
        k = kit_proyecto(carpeta) if carpeta else None
        return k if isinstance(k, dict) else None
    except Exception:  # noqa: BLE001
        return None


def _desplazar(plan: dict, dt: float):
    """Corre todo lo que tiene tiempo de salida `dt` segundos (al poner un intro al principio)."""
    def mov(d, *claves):
        for k in claves:
            if isinstance(d.get(k), (int, float)) and not isinstance(d.get(k), bool):
                d[k] = _num(d[k] + dt)
    for o in plan.get("overlays") or []:
        if isinstance(o, dict):
            mov(o, "t_in", "t_out")
    for lst in ("sfx", "flashes", "marcadores", "_musica_volumen"):
        for x in plan.get(lst) or []:
            if isinstance(x, dict):
                mov(x, "t", "desde", "hasta")
    for e in plan.get("efectos") or []:
        if isinstance(e, dict):
            mov(e, "t", "desde", "hasta")
    for c in plan.get("clips") or []:
        if isinstance(c, dict):
            mov(c, "en")
    mus = plan.get("musica") if isinstance(plan.get("musica"), dict) else {}
    for t in mus.get("tramos") or []:
        if isinstance(t, dict) and "en" in t:
            mov(t, "en")
    for c in ((plan.get("voz") or {}).get("continua") or []) if isinstance(plan.get("voz"), dict) else []:
        if isinstance(c, dict):
            mov(c, "en")
    ma = (plan.get("proyecto") or {}).get("marca_agua")
    if isinstance(ma, dict):
        mov(ma, "desde", "hasta")


def _kit_marca(plan: dict, kit: dict, cambios: list, intro_outro: bool = True):
    """Aplica el kit: color de acento, tipografía de títulos, marca de agua (activa, posición, ancho, opacidad) e
    intro/outro como grupos al principio/final del timeline."""
    col = plan.setdefault("colores", {})
    kc = kit.get("colores") or {}
    ac = kc.get("acento") or kc.get("primario")
    if ac and "acento" not in col:
        col["acento"] = ac
        cambios.append(f"kit de marca: color de acento {ac}")
    t = (kit.get("tipografias_rutas") or {}).get("titulos")
    if t and os.path.isfile(str(t)):
        plan.setdefault("tipografias", {})["marca"] = str(t).replace("\\", "/")
        for n in ("titulo", "clave", "cierre"):
            e = (plan.get("estilos") or {}).get(n)
            if isinstance(e, dict):
                e["tipografia"] = "marca"
        cambios.append("kit de marca: tipografía de títulos")
    ma_k = kit.get("marca_agua") or {}
    pr = plan.setdefault("proyecto", {})
    ma = pr.get("marca_agua")
    if ma_k.get("activa") is False and isinstance(ma, dict) and str(ma.get("imagen")) == "logo":
        pr.pop("marca_agua", None)
        cambios.append("kit de marca: sin marca de agua")
    elif isinstance(ma, dict):
        pos = POS_MARCA.get(str(ma_k.get("pos") or "").lower())
        if pos:
            ma["pos"], ma["alinear"] = pos
        if ma_k.get("ancho"):
            ma["ancho"] = int(ma_k["ancho"])
        if ma_k.get("opacidad") is not None and float(ma_k["opacidad"]) < 1:
            ma["opacidad"] = round(max(0.0, float(ma_k["opacidad"])), 3)
    if not intro_outro:
        return
    fu = plan.setdefault("fuentes", {})
    tl = plan.get("timeline")
    if not isinstance(tl, list):
        return
    for lado in ("intro", "outro"):
        it = kit.get(lado) or {}
        ruta = it.get("ruta")
        if not ruta or not os.path.isfile(str(ruta)) or any(isinstance(g, dict) and g.get("id") == f"auto_{lado}"
                                                           for g in tl):
            continue
        dur = _f(it.get("dur")) or 0.0
        if dur <= 0:
            try:
                from videostudio.engine.ffmpeg import duracion
                dur = duracion(ruta) or 0.0
            except Exception:  # noqa: BLE001
                dur = 0.0
        if dur <= 0.2:
            continue
        dur = round(min(dur, 15.0), 3)
        fu[lado] = str(ruta).replace("\\", "/")
        g = {"id": f"auto_{lado}", "etiqueta": f"{lado} del kit de marca",
             "tomas": [{"fuente": lado, "inicio": 0, "dur": dur}]}
        if lado == "intro":
            _desplazar(plan, dur)
            tl.insert(0, g)
        else:
            tl.append(g)
        if isinstance(pr.get("duracion"), (int, float)):
            pr["duracion"] = _num(pr["duracion"] + dur)
        cambios.append(f"kit de marca: {lado} ({dur:g} s)")


# ====================================================================== tipo «promo de app»
def es_teaser(cuest: dict | None) -> bool:
    """¿La pieza es un teaser o promo corta (máximo 15 s)? Manda tipo_pieza; luego la palabra «teaser» en el brief;
    luego una duración pedida de más de 15 s (o un tutorial) dice que no. Sin datos: sí (lo normal de una promo)."""
    c = cuest or {}
    pieza = str(c.get("tipo_pieza") or "").strip().lower()
    if pieza == "teaser":
        return True
    if pieza in ("trailer", "presentacion"):
        return False
    textos = " ".join(str(c.get(k) or "") for k in ("tipo_detalle", "objetivo", "notas", "piezas"))
    if re.search(r"teaser", _texto_norm(textos), re.I):
        return True
    if _f(c.get("duracion_s"), 0.0) > TOPE_TEASER:
        return False
    return str(c.get("objetivo_promo") or "") != "tutorial_corto" or pieza == "promo"


def _seg_beat_plan(plan: dict) -> float | None:
    bpm = _f((plan.get("musica") or {}).get("bpm") if isinstance(plan.get("musica"), dict) else None, 0.0)
    return 60.0 / bpm if bpm > 0 else None


def _t_out(o: dict, total: float) -> float | None:
    """t_out numérico de un overlay; None = "fin" (hasta el final)."""
    v = o.get("t_out", "fin")
    return None if v in ("fin", None) or isinstance(v, str) else _f(v, total)


def _tramo_seg(t: dict, mus: dict) -> tuple[float, float, float] | None:
    """(desde, hasta, en) en segundos de un tramo de música (en compases o en segundos); None si no se puede saber
    (otra pista en compases, o sin bpm)."""
    bpm = _f(mus.get("bpm"), 0.0)
    otra = t.get("fuente") not in (None, mus.get("fuente"))
    sc = 60.0 / bpm * max(1, int(_f(mus.get("beats_por_compas"), 4) or 4)) if bpm > 0 and not otra else None
    pb = _f(mus.get("primer_beat"), 0.0)
    if "desde" in t:
        a = _f(t["desde"])
    elif "compas_desde" in t and sc:
        a = pb + _f(t["compas_desde"]) * sc
    else:
        return None
    if "hasta" in t:
        b = _f(t["hasta"])
    elif "compas_hasta" in t and sc:
        b = pb + _f(t["compas_hasta"]) * sc
    else:
        b = a + 3600.0            # sin fin: hasta que acabe la pista
    if "en" in t:
        en = _f(t["en"])
    elif "en_compas" in t:
        if not sc:
            return None
        en = _f(t["en_compas"]) * sc
    else:
        en = 0.0
    return a, b, en


def _poner_tramo(t: dict, a: float, b: float, en: float) -> dict:
    n = {k: v for k, v in t.items() if k not in ("desde", "hasta", "compas_desde", "compas_hasta", "en", "en_compas")}
    n.update(desde=_num(max(0.0, a)), hasta=_num(b), en=_num(max(0.0, en)))
    return n


def _musica_sin(plan: dict, x0: float, x1: float, modo: str):
    """Quita de la música el tramo de salida [x0, x1).
    modo "correr": la música se recorre con la imagen (sin el negro inicial, todo queda igual de sincronizado).
    modo "continua": la música NO salta (sin cortes raros); lo que empieza después se recorre y lo que cruza el
    corte solo termina antes."""
    mus = plan.get("musica")
    if not isinstance(mus, dict) or not isinstance(mus.get("tramos"), list):
        return
    d = x1 - x0
    out = []
    for t in mus["tramos"]:
        seg = _tramo_seg(t, mus) if isinstance(t, dict) else None
        if seg is None:
            out.append(t)
            continue
        a, b, en = seg
        fin = en + (b - a)
        if fin <= x0 + 1e-6:
            out.append(t)
        elif en >= x1 - 1e-6:
            out.append(_poner_tramo(t, a, b, en - d))
        elif modo == "correr":
            if en < x0 - 0.05:
                out.append(_poner_tramo(t, a, a + (x0 - en), en))
            a2 = a + (x1 - en)
            if b - a2 > 0.05:
                out.append(_poner_tramo(t, a2, b, x0))
        else:
            b2 = b - min(d, fin - x0)
            if b2 - a > 0.05:
                out.append(_poner_tramo(t, a, b2, min(en, x0)))
    mus["tramos"] = out


def _expandir_serie(x: dict) -> list[dict]:
    comun = {k: v for k, v in x.items() if k != "serie"}
    out = []
    for i, it in enumerate(x.get("serie") or []):
        if isinstance(it, (list, tuple)) and len(it) >= 2:
            a, ini = it[0], _f(it[1])
        elif isinstance(it, dict) and "fuente" in it:
            a, ini = it["fuente"], _f(it.get("inicio", 0))
        else:
            continue
        p = {**comun, "fuente": a, "inicio": ini}
        if "id" in comun:
            p["id"] = f"{comun['id']}_{i + 1}"
        out.append(p)
    return out


def _timeline_sin(plan: dict, x0: float, x1: float):
    """Quita del timeline el tramo de salida [x0, x1): tomas completas fuera, las que cruzan se acortan (si el
    corte les quita el principio, su inicio avanza lo mismo). Las series que cruzan se separan en tomas."""
    tl = plan.get("timeline")
    if not isinstance(tl, list):
        return
    t = 0.0
    grupos = []
    for g in tl:
        if not isinstance(g, dict) or not isinstance(g.get("tomas"), list):
            grupos.append(g)
            continue
        tomas = []
        for x in g["tomas"]:
            if not isinstance(x, dict):
                continue
            n = len(x["serie"]) if isinstance(x.get("serie"), list) else 0
            d = dur_toma(x, plan)
            if t + d * max(1, n) <= x0 + 1e-6 or t >= x1 - 1e-6:
                tomas.append(x)
                t += d * max(1, n)
                continue
            for p in (_expandir_serie(x) if n else [x]):
                s, e = t, t + d
                t = e
                if e <= x0 + 1e-6 or s >= x1 - 1e-6:
                    tomas.append(p)
                    continue
                quita = min(e, x1) - max(s, x0)
                if d - quita < 0.05:
                    continue
                p = {k: v for k, v in p.items() if k != "beats"}
                p["dur"] = _num(d - quita)
                if s >= x0 - 1e-6 and not (p.get("congelar") or p.get("negro") or p.get("rampa")):
                    p["inicio"] = _num(_f(p.get("inicio")) + consumo_fuente(p, quita))
                tomas.append(p)
        if tomas:
            grupos.append({**g, "tomas": tomas})
    if grupos and isinstance(grupos[0], dict):
        grupos[0].pop("transicion", None)          # el primer grupo no entra desde nada
    plan["timeline"] = grupos


def _quitar_salida(plan: dict, x0: float, x1: float, musica: str = "continua") -> None:
    """Quita el tramo de SALIDA [x0, x1) de todo el plan: timeline, overlays, sfx, flashes, efectos de la raíz,
    marcadores, clips, voz continua, marca de agua y música (ver _musica_sin). Lo que estaba después se recorre."""
    d = x1 - x0
    if d <= 1e-6:
        return
    total = total_timeline(plan)

    def p(t):   # punto
        return t if t < x0 else (t - d if t >= x1 else x0)

    def dentro(t):
        return x0 - 1e-6 <= t < x1 - 1e-6

    _timeline_sin(plan, x0, x1)
    ovs = []
    for o in plan.get("overlays") or []:
        if not isinstance(o, dict):
            ovs.append(o)
            continue
        ti, to = _f(o.get("t_in", 0)), _t_out(o, total)
        if ti >= x0 - 1e-6 and (to if to is not None else total) <= x1 + 1e-6:
            continue                               # todo dentro del corte
        o = dict(o, t_in=_num(p(ti)))
        if to is not None:
            o["t_out"] = _num(p(to))
            if o["t_out"] - o["t_in"] < 0.1:
                continue
        ovs.append(o)
    if "overlays" in plan:
        plan["overlays"] = ovs
    for lst in ("sfx", "flashes", "marcadores", "_musica_volumen", "efectos"):
        if not isinstance(plan.get(lst), list):
            continue
        out = []
        for x in plan[lst]:
            if not isinstance(x, dict):
                out.append(x)
                continue
            x = dict(x)
            if isinstance(x.get("t"), (int, float)) and not isinstance(x.get("t"), bool):
                if dentro(x["t"]):
                    continue
                x["t"] = _num(p(x["t"]))
            if isinstance(x.get("desde"), (int, float)) or isinstance(x.get("hasta"), (int, float)):
                a, b = _f(x.get("desde"), 0.0), _f(x.get("hasta"), total)
                a, b = p(a), p(b)
                if b - a < 0.05:
                    continue
                if "desde" in x:
                    x["desde"] = _num(a)
                if "hasta" in x:
                    x["hasta"] = _num(b)
            out.append(x)
        plan[lst] = out
    for cont in (plan.get("clips"), ((plan.get("voz") or {}).get("continua") if isinstance(plan.get("voz"), dict)
                                     else None)):
        if not isinstance(cont, list):
            continue
        for c in list(cont):
            if isinstance(c, dict) and isinstance(c.get("en"), (int, float)):
                if dentro(c["en"]):
                    cont.remove(c)
                elif c["en"] >= x1:
                    c["en"] = _num(c["en"] - d)
    ma = (plan.get("proyecto") or {}).get("marca_agua")
    if isinstance(ma, dict):
        for k in ("desde", "hasta"):
            if isinstance(ma.get(k), (int, float)):
                ma[k] = _num(p(ma[k]))
    _claves_nuevas_sin(plan, x0, x1, total, p, dentro)
    _musica_sin(plan, x0, x1, musica)
    pr = plan.setdefault("proyecto", {})
    pr["duracion"] = _num(total_timeline(plan))


def _es_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _claves_nuevas_sin(plan: dict, x0: float, x1: float, total: float, p, dentro) -> None:
    """Parte de _quitar_salida para las claves de la ronda 2: `graficos` con t_in/t_out/dur, `cues` con "t" y eventos
    de `luz` con "t". Lo anclado a palabra, toma o acción se mueve solo (lo resuelve la línea de salida)."""
    if isinstance(plan.get("graficos"), list):
        out = []
        for g in plan["graficos"]:
            if not isinstance(g, dict) or not _es_num(g.get("t_in")):
                out.append(g)
                continue
            ti = float(g["t_in"])
            to = (float(g["t_out"]) if _es_num(g.get("t_out")) else
                  ti + float(g["dur"]) if _es_num(g.get("dur")) else None)   # None = hasta el final ("fin")
            if ti >= x0 - 1e-6 and (to if to is not None else total) <= x1 + 1e-6:
                continue                               # todo dentro del corte
            a, b = p(ti), (p(to) if to is not None else None)
            g = dict(g, t_in=_num(a))
            if b is not None:
                if b - a < 0.1:
                    continue
                if _es_num(g.get("t_out")):
                    g["t_out"] = _num(b)
                else:
                    g["dur"] = _num(b - a)
            out.append(g)
        plan["graficos"] = out
    if isinstance(plan.get("cues"), list):
        plan["cues"] = [dict(c, t=_num(p(float(c["t"])))) if isinstance(c, dict) and _es_num(c.get("t")) else c
                        for c in plan["cues"]
                        if not (isinstance(c, dict) and _es_num(c.get("t")) and dentro(float(c["t"])))]
    luz = plan.get("luz")
    if isinstance(luz, dict) and isinstance(luz.get("eventos"), list):
        luz["eventos"] = [dict(e, t=_num(p(float(e["t"])))) if isinstance(e, dict) and _es_num(e.get("t")) else e
                          for e in luz["eventos"]
                          if not (isinstance(e, dict) and _es_num(e.get("t")) and dentro(float(e["t"])))]


def _t_de_cue(plan: dict, cue_id) -> float | None:
    """Segundo de salida de un cue anclado a "t" (+ desfase); None si está anclado a palabra, toma o acción."""
    for c in plan.get("cues") or []:
        if isinstance(c, dict) and c.get("id") == cue_id and _es_num(c.get("t")):
            return float(c["t"]) + (float(c["desfase"]) if _es_num(c.get("desfase")) else 0.0)
    return None


def _t_grafico(plan: dict, g: dict) -> float | None:
    """Inicio (s de salida) de un ítem de `graficos` si se puede saber sin la línea de palabras."""
    if _es_num(g.get("t_in")):
        return float(g["t_in"])
    if g.get("cue") is not None:
        t = _t_de_cue(plan, g["cue"])
        if t is not None:
            return t + (float(g["desfase"]) if _es_num(g.get("desfase")) else 0.0)
    return None


def _es_logo_grafico(g) -> bool:
    """Un ítem de `graficos` que es el logo: un elemento de logo (de.logo_aterriza, de.pieza_logo_final…) o
    cualquiera que reciba el logo del proyecto como parámetro."""
    if not isinstance(g, dict):
        return False
    if _RE_LOGO_ELEMENTO.search(str(g.get("elemento") or "").split("@")[0]):
        return True
    return any(v == "logo" for v in (g.get("params") or {}).values()) if isinstance(g.get("params"), dict) else False


def _negro_inicial(plan: dict) -> float:
    """Segundos de tomas en negro al principio, si se pueden quitar: no si todo es negro (escena compuesta a
    pantalla completa) ni si hay una escena, un guion o un clip encima del negro (eso es contenido)."""
    d = 0.0
    for _r, t, dt in tomas_planas(plan):
        if not t.get("negro"):
            break
        d += dt
    if d <= 0 or d >= total_timeline(plan) - 0.5:
        return 0.0
    for o in plan.get("overlays") or []:
        if isinstance(o, dict) and ("escena" in o or "guion" in o) and _f(o.get("t_in", 0)) < d:
            return 0.0
    for c in plan.get("clips") or []:
        if isinstance(c, dict) and c.get("tipo", "video") in ("video", "imagen", "secuencia") and _f(c.get("en")) < d:
            return 0.0
    for g in plan.get("graficos") or []:   # desde cero: lo negro con gráficos encima ES el video
        if isinstance(g, dict):
            t = _t_grafico(plan, g)
            if t is None or t < d - 1e-6:
                return 0.0
    for _r, t, _dt in tomas_planas(plan):
        if not t.get("negro"):
            break
        if isinstance(t.get("cuadro"), dict) and t["cuadro"].get("fondo"):
            return 0.0
    return _num(d)


def _t_cierre(plan: dict, total: float) -> float | None:
    """Segundo en que aterriza el logo del cierre (el último logo, o una escena animada, en los últimos 6 s)."""
    ts = [_f(o.get("t_in", 0)) for o in plan.get("overlays") or []
          if isinstance(o, dict) and (_es_logo(plan, o) or "escena" in o) and _f(o.get("t_in", 0)) >= total - 6.0]
    for g in plan.get("graficos") or []:
        if _es_logo_grafico(g):
            t = _t_grafico(plan, g)
            if t is not None and t >= total - 6.0:
                ts.append(t)
    return max(ts) if ts else None


def _logo_en_graficos(plan: dict) -> bool:
    """¿El plan ya cierra con un logo de la Biblioteca (aunque su tiempo dependa de una palabra)?"""
    return any(_es_logo_grafico(g) for g in plan.get("graficos") or [])


def _tam_logo(plan: dict) -> tuple[int, int] | None:
    fu = plan.get("fuentes") or {}
    if "logo" not in fu:
        return None
    try:
        from PIL import Image
        with Image.open(_ruta_fuente(fu, "logo")) as im:
            return im.size
    except Exception:  # noqa: BLE001 - logo ilegible o ausente: no se puede medir, no se toca
        return None


def _app_cierre(plan: dict, cambios: list) -> None:
    """Si hay logo y el plan no cierra con él, lo pone a aterrizar al centro (slam) en los últimos 2.5 s, con boom,
    a su tamaño nativo como máximo, sin textos encima y con la toma de fondo desenfocada."""
    total = total_timeline(plan)
    tam = _tam_logo(plan)
    if tam is None or total < 4.0 or _t_cierre(plan, total) is not None or _logo_en_graficos(plan):
        return
    t = _cerca(beats_salida(plan), total - CIERRE_APP, 0.3)
    if not (2.0 <= total - t <= CIERRE_APP_MAX):
        t = total - CIERRE_APP
    t = _num(t)
    pr = plan.get("proyecto") or {}
    W, H = pr.get("ancho", 1920), pr.get("alto", 1080)
    nw, nh = tam
    ancho = int(min(nw, LOGO_APP_ANCHO * W, nw * LOGO_APP_ALTO * H / max(nh, 1)))
    ovs = []
    for o in plan.get("overlays") or []:
        if isinstance(o, dict) and "texto" in o and o.get("pos", "centro") == "centro":
            to = _t_out(o, total)
            if (to is None or to > t) and _f(o.get("t_in", 0)) < total:
                if _f(o.get("t_in", 0)) >= t - 0.3:
                    continue                       # el texto caería encima del logo
                o = dict(o, t_out=_num(t - 0.05))
        ovs.append(o)
    logo = {"id": "auto_cierre_logo", "imagen": "logo", "t_in": t, "t_out": "fin", "anim": "slam", "pos": "centro"}
    if ancho < nw:
        logo["ancho"] = ancho
    plan["overlays"] = ovs + [logo]
    sfx = plan.setdefault("sfx", [])
    if not any(isinstance(s, dict) and isinstance(s.get("t"), (int, float)) and abs(s["t"] - t) < 0.35
               and s.get("tipo") in ("boom", "golpe", "hit") for s in sfx):
        sfx.append({"tipo": "boom", "t": t, "volumen": 0.75})
    _fondo_desenfocado(plan, t, cambios)
    cambios.append(f"app: cierre con el logo aterrizando en {t:g} s ({ancho} px, nunca agrandado) + boom")


def _app_golpe_inicial(plan: dict, cambios: list) -> None:
    """Gancho desde el cuadro 0: un golpe de sonido en t = 0 (si no hay ninguno antes de 0.12 s) y un zoom de golpe
    en la primera toma si no trae movimiento ni efectos."""
    sfx = plan.setdefault("sfx", [])
    if not any(isinstance(s, dict) and isinstance(s.get("t"), (int, float)) and s["t"] <= 0.12 for s in sfx) \
            and not _bus_suena_al_inicio(plan):
        sfx.insert(0, {"tipo": "golpe", "t": 0.0, "volumen": 0.9})
        cambios.append("app: golpe de sonido en t = 0 (gancho desde el primer cuadro)")
    todas = isinstance(plan.get("cuadro"), dict) and bool(plan["cuadro"].get("todas"))
    for g in plan.get("timeline") or []:
        if isinstance(g, dict) and g.get("tomas"):
            x = g["tomas"][0]
            if isinstance(x, dict) and not x.get("negro") and "serie" not in x and not todas and \
                    not isinstance(x.get("cuadro"), dict) and not any(
                    x.get(k) for k in ("efectos", "zoom", "movimiento", "pan_x", "pan_y", "shake", "rampa")) \
                    and not g.get("efectos"):
                x["efectos"] = [{"efecto": "crash_zoom", "fuerza": 0.12, "retorno": True, "mantener": 0.05,
                                 "soltar": 0.2}]
                cambios.append("app: zoom de golpe en la primera toma")
            break


def _bus_suena_al_inicio(plan: dict) -> bool:
    """¿El bus automático de audio_pro ya pone un sonido en t <= 0.12 (un cue o un gráfico que suena ahí)?"""
    ap = plan.get("audio_pro")
    if not (isinstance(ap, dict) and isinstance(ap.get("sfx"), dict) and ap["sfx"].get("bus") == "auto"):
        return False
    if any(isinstance(c, dict) and _es_num(c.get("t")) and c["t"] <= 0.12 for c in plan.get("cues") or []):
        return True
    for g in plan.get("graficos") or []:
        if isinstance(g, dict) and g.get("sonido", "auto") is not False:
            t = _t_grafico(plan, g)
            if t is not None and t <= 0.12:
                return True
    return False


def _app_sonido_final(plan: dict, cambios: list) -> None:
    """Nada de latidos; nada de campanitas, ding, fanfarria, victoria ni coros en los últimos 3 s; nada que suba o
    barra (riser, whoosh) después de que aterriza el logo."""
    total = total_timeline(plan)
    t_logo = _t_cierre(plan, total)
    out, quitados = [], 0
    for s in plan.get("sfx") or []:
        if isinstance(s, dict):
            t = s.get("t") if isinstance(s.get("t"), (int, float)) else None
            nombre = os.path.basename(str(s.get("archivo") or ""))
            malo = bool(nombre) and (_RE_SFX_LATIDO.search(nombre)
                                     or (t is not None and t >= total - 3.0 and _RE_SFX_FINAL_MALO.search(nombre)))
            tarde = t_logo is not None and t is not None and t >= t_logo + 0.05 and s.get("tipo") in ("riser", "whoosh")
            if malo or tarde:
                quitados += 1
                continue
        out.append(s)
    if quitados:
        plan["sfx"] = out
        cambios.append(f"app: {quitados} sonido(s) fuera del final (campanitas, fanfarria, latidos o colas)")
    ap = plan.get("audio_pro")
    if isinstance(ap, dict):                   # la mezcla de producción tampoco pone campanitas al final
        s = ap.setdefault("sfx", {}) if isinstance(ap.get("sfx", {}), dict) else None
        if s is not None:
            antes = list(s.get("prohibidos_al_final") or [])
            s["prohibidos_al_final"] = antes + [x for x in PROHIBIDOS_AL_FINAL if x not in antes]
            if len(s["prohibidos_al_final"]) != len(antes):
                cambios.append("app: audio_pro sin campanitas, ding, fanfarria ni latidos al final")


def _app_fundidos(plan: dict, cambios: list) -> None:
    pr = plan.setdefault("proyecto", {})
    antes = (pr.get("fundido_entrada"), pr.get("fundido_salida"), (plan.get("mezcla") or {}).get("fundido_salida"))
    pr["fundido_entrada"] = 0
    pr["fundido_salida"] = _num(min(_f(pr.get("fundido_salida"), 1.3), APP_FUNDIDO_VIDEO))
    mz = plan.setdefault("mezcla", {})
    mz["fundido_salida"] = _num(min(_f(mz.get("fundido_salida"), 2.5), APP_FUNDIDO_AUDIO))
    if antes != (pr["fundido_entrada"], pr["fundido_salida"], mz["fundido_salida"]):
        cambios.append(f"app: sin fundido de entrada; al final {pr['fundido_salida']:g} s de imagen y "
                       f"{mz['fundido_salida']:g} s de sonido (golpe corto y caída natural)")


def _app_logo_nativo(plan: dict, cambios: list) -> None:
    """El logo nunca se agranda: ni "ancho" mayor que su archivo ni "escala" que lo pase."""
    tam = _tam_logo(plan)
    if tam is None:
        return
    nw = tam[0]
    n = 0
    for o in plan.get("overlays") or []:
        if not isinstance(o, dict) or not _es_logo(plan, o):
            continue
        ancho = int(_f(o.get("ancho"), 0)) or nw
        esc = _f(o.get("escala"), 1.0) or 1.0
        tope = int(nw / esc) if esc > 1 else nw
        if ancho > tope:
            o["ancho"] = tope
            n += 1
    ma = (plan.get("proyecto") or {}).get("marca_agua")
    if isinstance(ma, dict) and (ma.get("imagen") == "logo") and int(_f(ma.get("ancho"), MARCA_AGUA)) > nw:
        ma["ancho"] = nw
        n += 1
    if n:
        cambios.append(f"app: logo a su tamaño nativo ({nw} px) en {n} lugar(es): nunca se agranda")


def _app_contorno(plan: dict, cambios: list) -> None:
    """Textos grandes con contorno grueso (0.10 x tamaño): los estilos usados se escriben en el plan con su borde."""
    if not any(isinstance(o, dict) and "texto" in o for o in plan.get("overlays") or []):
        return
    _materializar_estilos(plan)
    n = 0
    for nom, e in (plan.get("estilos") or {}).items():
        if not isinstance(e, dict) or isinstance(e.get("caja"), dict):
            continue                               # subtítulos con caja: no llevan contorno grueso
        tams = [int(_f(o.get("tamano", e.get("tamano", 120)), 120)) for o in plan.get("overlays") or []
                if isinstance(o, dict) and o.get("estilo") == nom] or [int(_f(e.get("tamano"), 120))]
        objetivo = max(4, int(round(CONTORNO_APP * max(tams))))
        if _f(e.get("borde"), 0.0) < objetivo:
            e["borde"] = objetivo
            n += 1
    if n:
        cambios.append(f"app: contorno grueso en {n} estilo(s) de texto")


def _gusto_app(plan: dict, cuest: dict, cambios: list) -> None:
    """Reglas duras del tipo «promo de app» (en este orden: lo que cambia la duración primero)."""
    # 1) sin negro ni «PRESENTA» al inicio
    d0 = _negro_inicial(plan)
    if d0 > 0:
        _quitar_salida(plan, 0.0, d0, musica="correr")
        cambios.append(f"app: sin negro al inicio (se quitaron {d0:g} s; la música se recorrió igual)")
    ovs = plan.get("overlays") or []
    sin = [o for o in ovs if not (isinstance(o, dict) and _f(o.get("t_in", 0)) < 3.0
                                  and (o.get("estilo") == "presenta"
                                       or ("texto" in o and "PRESENTA" in _texto_norm(o["texto"]))))]
    if len(sin) != len(ovs):
        plan["overlays"] = sin
        cambios.append("app: sin «PRESENTA» al inicio")
    # 2) cierre de máximo 3 s desde que aterriza el logo
    total = total_timeline(plan)
    tc = _t_cierre(plan, total)
    if tc is not None and total - tc > CIERRE_APP_MAX + 0.01:
        _quitar_salida(plan, _num(tc + CIERRE_APP), total, musica="continua")
        cambios.append(f"app: cierre recortado a {CIERRE_APP:g} s (era de {total - tc:.1f} s)")
    # 3) teaser o promo: máximo 15 s (se quita del medio: el gancho, el remate y el cierre se quedan)
    total = total_timeline(plan)
    if es_teaser(cuest) and total > TOPE_TEASER + 0.05:
        tc = _t_cierre(plan, total)
        ini_cierre = tc if tc is not None else max(0.0, total - CIERRE_APP)
        exceso = total - TOPE_TEASER
        spb = _seg_beat_plan(plan)
        if spb:                                    # en beats enteros: los cortes siguen cayendo en el beat
            exceso = math.ceil(exceso / spb - 1e-6) * spb
        x1 = max(GANCHO_APP + exceso, ini_cierre - RESERVA_REMATE)
        x1 = min(x1, ini_cierre)
        x0 = max(GANCHO_APP, x1 - exceso)
        if x1 - x0 > 0.05:
            _quitar_salida(plan, _num(x0), _num(x1), musica="continua")
        total2 = total_timeline(plan)
        if total2 > TOPE_TEASER + 0.05:            # no alcanzó (todo era gancho o cierre): se recorta el final
            _quitar_salida(plan, TOPE_TEASER, total2, musica="continua")
        cambios.append(f"app: teaser de {total:.1f} s recortado a {total_timeline(plan):.1f} s (máximo "
                       f"{TOPE_TEASER:g} s; se quitó {x0:.1f}-{x1:.1f} s del medio)")
    # 4) cierre con el logo si falta; 5) gancho en t = 0; 6) sonidos del final; 7) fundidos; 8) logo nativo
    _app_cierre(plan, cambios)
    _app_golpe_inicial(plan, cambios)
    _app_sonido_final(plan, cambios)
    _app_fundidos(plan, cambios)
    _app_logo_nativo(plan, cambios)
    # el color de la marca del brief (el del kit de marca entra después; el contorno grueso, al final)
    if cuest.get("color_principal") and "acento" not in (plan.get("colores") or {}):
        plan.setdefault("colores", {})["acento"] = cuest["color_principal"]


# ====================================================================== el metraje del usuario se ve
def usa_metraje(plan: dict) -> bool:
    """¿Alguna toma muestra un archivo (video o foto) del proyecto?"""
    return any(isinstance(t, dict) and t.get("fuente") for g in plan.get("timeline") or [] if isinstance(g, dict)
               for t in g.get("tomas") or [])


def fondos_que_tapan(plan: dict) -> list[str]:
    """Quita los gráficos de plano «fondo» (opacos) que caen sobre tomas con metraje: lo taparían por completo.
    Se quedan sobre tomas negras, con `modo`/`opacidad` que dejan ver, o si la toma recorta a la persona."""
    tramos, t = [], 0.0
    for g in plan.get("timeline") or []:
        for x in (g.get("tomas") or []) if isinstance(g, dict) else []:
            if not isinstance(x, dict):
                continue
            d = _f(x.get("dur"), 0.0) or 0.0
            persona = ((x.get("cuadro") or {}).get("persona") or {}).get("recorte")
            if x.get("fuente") and not persona:
                tramos.append((t, t + d))
            t += d
    if not tramos:
        return []
    cues = {c.get("id"): c.get("t") for c in plan.get("cues") or [] if isinstance(c, dict)}
    quedan, fuera = [], []
    for it in plan.get("graficos") or []:
        tapa = (isinstance(it, dict) and it.get("plano") == "fondo" and it.get("modo", "normal") == "normal"
                and (_f(it.get("opacidad", 1.0), 1.0) or 0) > 0.85)
        if tapa:
            a = _f(it.get("t_in") if it.get("t_in") is not None else cues.get(it.get("cue")), 0.0) or 0.0
            b = _f(it["t_out"], t) if isinstance(it.get("t_out"), (int, float)) else (
                a + _f(it.get("dur"), t) if it.get("dur") is not None else t)
            if any(a < y - 0.05 and b > x + 0.05 for x, y in tramos):
                fuera.append(str(it.get("id") or it.get("elemento")))
                continue
        quedan.append(it)
    if fuera:
        plan["graficos"] = quedan
    return [f"fondo «{x}» quitado: tapaba el metraje" for x in fuera]


# ====================================================================== entrada
def aplicar_gusto(plan: dict, analisis: dict | None, cuestionario: dict | None,
                  carpeta: str | None = None) -> tuple[dict, list[str]]:
    """Devuelve (plan_nuevo, cambios). Idempotente: si el plan ya tiene la marca `_gusto`, solo aplica la regla
    de formato."""
    plan = copy.deepcopy(plan)
    cuest = cuestionario or {}
    cambios = regla_formato(plan, analisis) + fondos_que_tapan(plan)
    if plan.get(MARCA):
        return plan, cambios
    from videostudio.analysis.perfiles import familia_de   # videojuego (y el viejo "epico") -> gusto épico
    plantilla = familia_de(cuest, analisis)
    reglas_app = plantilla in FAMILIAS_REGLAS_APP
    if reglas_app:                                    # promo de app o teaser: reglas duras propias, nada épico
        _gusto_app(plan, cuest, cambios)
    elif plantilla == "epico":
        esc = escala(plan)
        _defaults_proyecto(plan, cuest, cambios)
        total = total_timeline(plan)
        beats = beats_salida(plan)
        _repartir_fuentes(plan, analisis, cuest, cambios)
        fin_apertura = _apertura(plan, cuest, cambios, esc)
        tg = _cierre(plan, cuest, cambios, esc, total, beats)
        _marca_agua(plan, cambios, esc, max(fin_apertura + 1.0, 3.0), tg - 2.0)
        _efectos_con_criterio(plan, cambios)
        _materializar_estilos(plan)
        _tamanos(plan, cambios, esc)
    kit = kit_de(carpeta or (analisis or {}).get("carpeta_salida"))
    if kit:   # en una promo de app la intro/outro del kit rompería el gancho del primer segundo y el cierre corto
        _kit_marca(plan, kit, cambios, intro_outro=not reglas_app)
    if reglas_app:   # después del kit: su color de acento manda sobre el del perfil de estilo
        _app_contorno(plan, cambios)
    _reglas_vertical(plan, cambios)
    plan[MARCA] = {"version": 1, "cambios": cambios}
    return plan, cambios
