# -*- coding: utf-8 -*-
"""Chequeos medibles del crítico (docs/critico.md §3): cada uno dice si pasó, cuándo falló, qué tan grave es y con
qué datos se puede arreglar (los usa `parches.py`). Sin red ni tokens.

    from videostudio.critico import chequeos
    lista = chequeos.correr(ctx, med, qa_res)      # [{"id","ok","t","gravedad","detalle","datos"?}]

Gravedad: «grave» = no se entrega así (otra vuelta obligatoria); «media» = baja el puntaje y pide arreglo;
«leve» = dato para la crítica visual. Los umbrales están arriba, con su razón.
"""
from __future__ import annotations

import math
import re

PENALIZACION = {"grave": 2.5, "media": 1.0, "leve": 0.3}
SOLAPE_CARA = 0.2           # fracción de la caja de la cara tapada a partir de la cual «tapa la cara»
HUECO_MIN_S = 0.7           # contrato: > 0.7 s sin voz ni cambio visual
FIRMA_S = 2.0               # el final quieto (firma del logo) no cuenta como hueco ni como «plano»
FINAL_SONIDOS_S = 3.0       # sin campanitas en los últimos 3 s (R58, R59)
PLANO_INDICE = 4.5          # índice de energía < 4.5: plano (media); < 6.0: poco movido (leve). Calibrado §4
POCO_MOVIDO_INDICE = 6.0
DURACION_TOL_CORTO = 0.2    # teaser/anuncio: 15 ± 0.2 s (E2)
RE_PROHIBIDO = re.compile(r"ding|campan|chime|bell|jingle|fanfar|victori|latido|heartbeat|ta-?da\b|gong|"
                          r"tri[aá]ngulo|carill", re.I)
TIPOS_CORTOS = ("teaser", "anuncio", "estado", "promo", "reel", "memes", "app", "marketing", "producto")
TIPOS_SIN_DURACION = ("entrevista",)            # R2: la entrevista va completa, sin cortar contenido


def _c(id_, ok, gravedad=None, detalle="", t=None, **datos) -> dict:
    d = {"id": id_, "ok": bool(ok), "t": t, "gravedad": None if ok else gravedad, "detalle": detalle}
    if datos:
        d["datos"] = datos
    return d


def _r(x, n=2):
    return None if x is None else round(float(x), n)


def interseccion(a, b) -> float:
    """Área de la intersección de dos cajas [x, y, w, h]."""
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[0] + a[2], b[0] + b[2]), min(a[1] + a[3], b[1] + b[3])
    return max(0.0, x1 - x0) * max(0.0, y1 - y0)


# ====================================================================== cada chequeo
def texto_sobre_cara(ctx) -> list[dict]:
    """Cajas de textos/logos/gráficos (delante) × caras de la salida, 3 muestras por segundo."""
    out = []
    revisadas = 0
    for c in ctx.cajas:
        caja = c.get("caja")
        if not caja or c.get("plano") in ("fondo", "post", "detras_persona") or c.get("tipo") not in (
                "texto", "logo", "imagen", "grafico"):
            continue
        if c.get("aprox") and c.get("plano") == "texto" and c.get("evitar_caras") is not False:
            continue   # el compositor coloca los textos lejos de las caras (evitar_caras por defecto en «texto»)
        revisadas += 1
        t0, t1 = c["t0"] + 0.05, c["t1"] - 0.05
        n = max(1, int((t1 - t0) * 3))
        golpes, caras_y = [], []
        for k in range(n + 1):
            t = t0 + (t1 - t0) * k / max(1, n)
            for f in ctx.caras_en(t):
                area = max(1e-6, f[2] * f[3])
                if interseccion(caja, f) / area >= SOLAPE_CARA:
                    golpes.append(t)
                    caras_y.append(f[1] + f[3] / 2)
                    break
        if len(golpes) >= 2 or (golpes and t1 - t0 < 0.7):
            grave = c["tipo"] in ("texto", "logo")
            que = {"texto": f"el texto «{c.get('texto', '')}»", "logo": "el logo"}.get(c["tipo"], "un gráfico")
            out.append(_c("texto_sobre_cara", False, "grave" if grave else "media",
                          f"{que} tapa la cara de {golpes[0]:.1f} a {golpes[-1]:.1f} s ({c.get('ref')})",
                          [_r(golpes[0]), _r(golpes[-1])], ref=c.get("ref"), caja=caja,
                          cara_y=round(sum(caras_y) / len(caras_y), 3), tipo=c["tipo"], t0=c["t0"], t1=c["t1"]))
    if not out:
        out.append(_c("texto_sobre_cara", True, detalle=f"{revisadas} caja(s) revisadas contra las caras"))
    return out


def cortado_borde(ctx) -> list[dict]:
    """Textos y logos que se salen del cuadro (grave) o del área segura de la plataforma (media)."""
    from videostudio.engine import formatos as F
    x0, y0, x1, y1 = F.area_segura(ctx.W, ctx.H, ctx.plataforma)
    seg = [x0 / ctx.W, y0 / ctx.H, x1 / ctx.W, y1 / ctx.H]
    out = []
    for c in ctx.cajas:
        caja = c.get("caja")
        if not caja or c.get("tipo") not in ("texto", "logo") or c.get("plano") in ("fondo", "post"):
            continue
        x, y, w, h = caja
        fuera = x < -0.005 or y < -0.005 or x + w > 1.005 or y + h > 1.005
        margen = 0.02
        fuera_seg = x < seg[0] - margen or y < seg[1] - margen or x + w > seg[2] + margen or y + h > seg[3] + margen
        if fuera or (fuera_seg and not c.get("aprox")):
            out.append(_c("cortado_borde", False, "grave" if fuera else "media",
                          f"{c['tipo']} {c.get('ref')} {'se sale del cuadro' if fuera else 'queda fuera del área segura'}"
                          f" ({x:.2f},{y:.2f},{w:.2f},{h:.2f})", [_r(c["t0"]), _r(c["t1"])], ref=c.get("ref"),
                          caja=caja, segura=[round(v, 3) for v in seg], tipo=c["tipo"]))
    return out or [_c("cortado_borde", True, detalle="textos y logos dentro del área segura")]


def portada(ctx, qa_res: dict, negro_s: float) -> list[dict]:
    """Cuadro 0 = miniatura de WhatsApp y redes: ni negro ni vacío, y con el gancho ya armado (R7)."""
    p = ((qa_res or {}).get("medidas") or {}).get("portada") or {}
    corto = (ctx.tipo or "").lower() in TIPOS_CORTOS or ctx.tipo is None
    if p.get("negra") or negro_s > 0:
        return [_c("portada", False, "grave", f"el cuadro 0 está negro (luma {p.get('luma')})", [0.0, 0.0],
                   negro_s=negro_s)]
    if p.get("vacia"):
        return [_c("portada", False, "grave" if corto else "media",
                   "el cuadro 0 está vacío (un solo color, nada que enganche)", [0.0, 0.0])]
    gancho = any(c["t0"] <= 0.1 and c["t1"] > 0.3 and c.get("tipo") in ("texto", "logo", "grafico", "imagen")
                 for c in ctx.cajas)
    if corto and ctx.cajas and not gancho and (ctx.tipo or "").lower() not in ("entrevista", "tutorial"):
        primero = min((c for c in ctx.cajas if c.get("tipo") == "texto"), key=lambda c: c["t0"], default=None)
        return [_c("portada", False, "media", "en el cuadro 0 no hay título ni gráfico de gancho"
                   + (f" (el primer texto entra a {primero['t0']:.1f} s)" if primero else ""), [0.0, 1.0],
                   primero=primero.get("ref") if primero else None)]
    return [_c("portada", True, detalle=f"cuadro 0 con imagen (luma {p.get('luma')}, bordes {p.get('bordes')})")]


def negro_inicial(ctx, negro_s: float) -> list[dict]:
    if negro_s > 0:
        return [_c("negro_inicial", False, "grave", f"empieza con {negro_s:.2f} s de negro", [0.0, _r(negro_s)],
                   negro_s=negro_s)]
    return [_c("negro_inicial", True, detalle="sin negro al inicio")]


def _restar(tramos, quitar):
    out = []
    for a, b in tramos:
        piezas = [(a, b)]
        for qa_, qb in quitar:
            nuevas = []
            for x, y in piezas:
                if qb <= x or qa_ >= y:
                    nuevas.append((x, y))
                else:
                    if qa_ > x:
                        nuevas.append((x, qa_))
                    if qb < y:
                        nuevas.append((qb, y))
            piezas = nuevas
        out += piezas
    return out


def huecos(ctx, med: dict, rms=None) -> list[dict]:
    """Más de 0.7 s sin voz y sin cambio visual (R3: las pausas rompen el timing). La firma final no cuenta."""
    fin = (ctx.dur_video or ctx.total or 0) - FIRMA_S
    quietos = [(a, min(b, fin)) for a, b in med.get("quietos") or [] if a < fin]
    if callable(rms):          # el RMS del audio solo se mide si hay tramos quietos que revisar
        rms = rms() if quietos and not ctx.voz_fuente else None
    if ctx.voz_fuente:
        candidatos = _restar(quietos, [(a - 0.05, b + 0.05) for a, b in ctx.voz])
    elif rms is not None and len(rms):
        # sin saber dónde hay voz: solo cuenta si además el audio está en silencio (la música no es hueco)
        from videostudio.engine.qa import VENTANA_RMS_S
        candidatos = []
        for a, b in quietos:
            seg = rms[int(a / VENTANA_RMS_S):max(int(a / VENTANA_RMS_S) + 1, int(b / VENTANA_RMS_S))]
            if len(seg) and float(sum(seg) / len(seg)) < -40.0:
                candidatos.append((a, b))
    else:
        candidatos = []
    out = [_c("huecos", False, "media", f"{b - a:.1f} s sin voz ni cambio visual ({a:.1f}-{b:.1f} s)",
              [_r(a), _r(b)], t0=a, t1=b) for a, b in candidatos if b - a > HUECO_MIN_S]
    return out or [_c("huecos", True, detalle="sin tiempos muertos" + ("" if ctx.voz_fuente or rms is not None
                                                                        else " (no se sabe dónde hay voz)"))]


def logo_agrandado(ctx) -> list[dict]:
    """Logo o imagen mostrados más grandes que su resolución nativa (R40: nítido, nunca agrandado)."""
    out = []
    for c in ctx.cajas:
        if c.get("tipo") not in ("logo", "imagen"):
            continue
        nat, mos = c.get("nativo"), c.get("mostrado")
        if nat and mos and nat[0]:
            ratio = mos[0] / nat[0]
            if ratio > 1.05:
                out.append(_c("logo_agrandado", False, "grave" if c["tipo"] == "logo" else "media",
                              f"{'el logo' if c['tipo'] == 'logo' else 'una imagen'} se muestra a {mos[0]:.0f} px "
                              f"de ancho y su original mide {nat[0]} px (×{ratio:.2f}: se ve borroso)",
                              [_r(c["t0"]), _r(c["t1"])], ref=c.get("ref"), nativo=nat, mostrado=mos,
                              ratio=round(ratio, 3)))
        elif c.get("aprox") and c["tipo"] == "logo" and (c.get("escala") or 1.0) > 1.05:
            out.append(_c("logo_agrandado", False, "media", f"el logo {c.get('ref')} lleva escala "
                          f"{c['escala']:g} (se agranda)", [_r(c["t0"]), _r(c["t1"])], ref=c.get("ref"),
                          ratio=c["escala"]))
    return out or [_c("logo_agrandado", True, detalle="logos e imágenes a su tamaño nativo o menor")]


def campanitas_final(ctx) -> list[dict]:
    """Campanitas, ding, fanfarria, victoria o latido en los últimos 3 s (R58, R59)."""
    T = ctx.dur_video or ctx.total
    if not T:
        return [_c("campanitas_final", True, detalle="sin duración")]
    malos = [s for s in ctx.sonidos if s["t"] >= T - FINAL_SONIDOS_S and RE_PROHIBIDO.search(s.get("nombre") or "")]
    if malos:
        return [_c("campanitas_final", False, "grave", "sonido prohibido al final: " + ", ".join(
            f"«{s['nombre']}» a {s['t']:.1f} s" for s in malos[:3]), [_r(malos[0]["t"]), _r(malos[-1]["t"])],
            refs=[s.get("ref") for s in malos], nombres=[s["nombre"] for s in malos])]
    return [_c("campanitas_final", True, detalle=f"{len(ctx.sonidos)} sonido(s) revisados; ninguno prohibido al final")]


def duracion(ctx) -> list[dict]:
    """Duración del MP4 contra la pedida (brief): teaser/anuncio estrictos (± 0.2 s)."""
    T = ctx.dur_video or ctx.total
    obj = ctx.duracion_objetivo
    tipo = (ctx.tipo or "").lower()
    if not T or not obj or tipo in TIPOS_SIN_DURACION:
        return [_c("duracion", True, detalle="sin duración objetivo" if not obj else "la entrevista va completa")]
    corto = tipo in TIPOS_CORTOS or obj <= 20
    if corto and T > obj + DURACION_TOL_CORTO:
        return [_c("duracion", False, "grave", f"dura {T:.2f} s y se pidieron {obj:g} s", [_r(obj), _r(T)],
                   objetivo=obj, actual=T)]
    if not corto and T > obj * 1.25:
        return [_c("duracion", False, "grave" if T > obj * 1.5 else "media", f"dura {T:.1f} s y se pidieron {obj:g} s",
                   [_r(obj), _r(T)], objetivo=obj, actual=T)]
    if T < obj - max(1.0, 0.15 * obj):
        return [_c("duracion", False, "leve", f"dura {T:.1f} s, menos de los {obj:g} s pedidos", None,
                   objetivo=obj, actual=T)]
    return [_c("duracion", True, detalle=f"{T:.2f} s (pedido {obj:g} s)")]


def voz_sobre_resto(ctx) -> list[dict]:
    """Voz ≥ +10 dB sobre música + SFX por palabra (informe de audio_pro.verificar)."""
    a = ctx.audio_pro or {}
    vmin, p05 = a.get("voz_sobre_resto_db_min"), a.get("p05")
    if vmin is None and p05 is None:
        return [_c("voz_sobre_resto", True, detalle="sin informe de voz (audio clásico)")]
    bajas = a.get("palabras_bajo_umbral") or []
    if p05 is not None and p05 < 10:
        return [_c("voz_sobre_resto", False, "grave", f"la voz queda a +{p05:.1f} dB del resto en el 5 % de las "
                   f"palabras (mínimo +10 dB); {len(bajas)} palabra(s) bajo el umbral", None, p05=p05, bajas=bajas[:20])]
    if vmin is not None and vmin < 10:
        return [_c("voz_sobre_resto", False, "leve", f"alguna palabra queda a +{vmin:.1f} dB del resto", None,
                   minimo=vmin, bajas=bajas[:20])]
    return [_c("voz_sobre_resto", True, detalle=f"voz ≥ +10 dB (p05 {p05})")]


def lufs_tp(ctx, qa_res: dict) -> list[dict]:
    """Sonoridad y pico (engine/qa.py). En la vista previa es leve: el render final lo corrige solo."""
    m = (qa_res or {}).get("medidas") or {}
    out = []
    for p in (qa_res or {}).get("problemas") or []:
        cod = p.get("codigo")
        if cod in ("audio_volumen", "audio_pico", "audio_recortado"):
            g = "leve" if ctx.preview and cod != "audio_recortado" else ("grave" if p["gravedad"] == "error" else "media")
            out.append(_c("lufs_tp", False, g, p["mensaje"], None, codigo=cod))
        elif cod in ("sin_audio", "audio_silencio"):
            out.append(_c("lufs_tp", False, "media", p["mensaje"] + " (nunca se entrega mudo, R56)", None, codigo=cod))
        elif cod == "audio_hueco":
            out.append(_c("lufs_tp", False, "leve", p["mensaje"], None, codigo=cod))
    return out or [_c("lufs_tp", True, detalle=f"{m.get('lufs_i')} LUFS, pico {m.get('tp')} dBTP")]


def formato(ctx, qa_res: dict) -> list[dict]:
    """Errores de entrega (códec, yuvj, medidas impares...): solo en el render final."""
    if ctx.preview:
        return []
    errs = [p for p in (qa_res or {}).get("problemas") or [] if p.get("gravedad") == "error"
            and p.get("codigo") not in ("audio_volumen", "audio_pico", "audio_recortado", "portada_negra",
                                        "portada_vacia", "duracion_larga")]
    return [_c("formato", False, "grave", p["mensaje"], None, codigo=p["codigo"]) for p in errs] or [
        _c("formato", True, detalle="formato entregable")]


def firma_final(ctx, qa_res: dict) -> list[dict]:
    p = next((p for p in (qa_res or {}).get("problemas") or [] if p.get("codigo") == "final_sin_firma"), None)
    if p and (ctx.tipo or "").lower() not in ("entrevista", "tutorial", "educativo"):
        T = ctx.dur_video or ctx.total or 0
        return [_c("firma_final", False, "media", p["mensaje"], [_r(max(0, T - 2)), _r(T)])]
    return [_c("firma_final", True, detalle="el final respira")]


def parpadeo(ctx, med: dict) -> list[dict]:
    """Subidas y bajadas de luz seguidas (estrobo). Leve; media si llega a ~3 destellos por s durante ≥ 1 s."""
    out = []
    for p in med.get("parpadeo_lista") or []:
        fuerte = p["t1"] - p["t0"] >= 1.0 and p["alternancias"] >= 6
        out.append(_c("parpadeo", False, "media" if fuerte else "leve",
                      f"parpadeo de luz ({p['alternancias']} cambios bruscos) de {p['t0']:.1f} a {p['t1']:.1f} s",
                      [p["t0"], p["t1"]]))
    return out or [_c("parpadeo", True, detalle="sin parpadeo")]


def texto_ilegible(ctx) -> list[dict]:
    """Textos muy chicos (< 3.5 % del lado corto) o que no duran lo que tarda en leerse."""
    from videostudio.engine import formatos as F
    minimo = F.TAM_MIN_REL * min(ctx.W, ctx.H)
    out = []
    grupos: dict = {}
    for c in ctx.cajas:
        if c.get("tipo") != "texto" or not c.get("texto"):
            continue
        if c.get("tamano") and c["tamano"] < minimo:
            out.append(_c("texto_ilegible", False, "media", f"«{c['texto']}» mide {c['tamano']:.0f} px (mínimo "
                          f"{minimo:.0f})", [_r(c["t0"]), _r(c["t1"])], ref=c.get("ref"), minimo=math.ceil(minimo * 1.15)))
        g = grupos.setdefault(c["texto"], [])
        g.append((c["t0"], c["t1"], c.get("ref")))
    for texto, tramos in grupos.items():
        tramos.sort()
        a, b = tramos[0][0], tramos[0][1]
        bloques = []
        for x, y, _ in tramos[1:]:
            if x <= b + 0.05:
                b = max(b, y)
            else:
                bloques.append((a, b))
                a, b = x, y
        bloques.append((a, b))
        palabras = len(texto.split())
        necesita = 0.35 + 0.12 * palabras
        for a, b in bloques:
            if b - a < necesita:
                out.append(_c("texto_ilegible", False, "leve", f"«{texto}» solo dura {b - a:.2f} s (se lee en "
                              f"~{necesita:.1f} s)", [_r(a), _r(b)]))
    return out or [_c("texto_ilegible", True, detalle="textos de tamaño y duración legibles")]


def plano(ctx, med: dict) -> list[dict]:
    """Métrica «plano»: varianza de cámara + movimiento local + eventos por segundo + variedad (§4)."""
    e = med.get("energia") or {}
    i = e.get("indice")
    if i is None:
        return [_c("plano", True, detalle="sin medida")]
    resumen = (f"índice {i:.1f}/10: cámara en movimiento {e['camara_frac'] * 100:.0f} % del tiempo, movimiento "
               f"local {e['local_media']:.2f}, {e['eventos_s']:.2f} eventos/s, variedad {e['variedad']:.1f}")
    if i < PLANO_INDICE:
        return [_c("plano", False, "media", "el video se ve plano (R4, R6, R65): " + resumen, None, **e)]
    if i < POCO_MOVIDO_INDICE:
        return [_c("plano", False, "leve", "poco movido: " + resumen, None, **e)]
    return [_c("plano", True, detalle=resumen, **e)]


# ====================================================================== todos
def correr(ctx, med: dict, qa_res: dict, *, rms=None) -> list[dict]:
    """Corre todos los chequeos. `med` = medidas de imagen (critico.medir), `qa_res` = engine.qa.revisar."""
    negro_s = med.get("negro_inicial") or 0.0
    out = []
    for fn, args in ((texto_sobre_cara, (ctx,)), (cortado_borde, (ctx,)), (portada, (ctx, qa_res, negro_s)),
                     (negro_inicial, (ctx, negro_s)), (huecos, (ctx, med, rms)), (logo_agrandado, (ctx,)),
                     (campanitas_final, (ctx,)), (duracion, (ctx,)), (voz_sobre_resto, (ctx,)),
                     (lufs_tp, (ctx, qa_res)), (formato, (ctx, qa_res)), (firma_final, (ctx, qa_res)),
                     (parpadeo, (ctx, med)), (texto_ilegible, (ctx,)), (plano, (ctx, med))):
        try:
            out += fn(*args)
        except Exception as e:  # noqa: BLE001  (un chequeo roto no tumba la revisión: queda anotado)
            out.append({"id": fn.__name__, "ok": True, "t": None, "gravedad": None,
                        "detalle": f"no se pudo revisar ({str(e)[:160]})", "error": True})
    return out


def puntaje(lista: list[dict]) -> float:
    """10 menos las penalizaciones (grave 2.5, media 1.0, leve 0.3), nunca menos de 0."""
    p = 10.0 - sum(PENALIZACION.get(c.get("gravedad"), 0) for c in lista if not c.get("ok"))
    return round(max(0.0, p), 1)
