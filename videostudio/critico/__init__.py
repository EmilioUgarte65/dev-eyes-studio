# -*- coding: utf-8 -*-
"""Crítico interno de Dev-eyes Studio (paquete P, ronda 2): revisa el video ANTES de enseñárselo al usuario.

Ciclo «desde la primera» (docs/critico.md): vista previa → hoja y tiras alrededor de cada momento clave → chequeos
medibles (texto sobre cara, cortado por el borde, cuadro 0, negro inicial, huecos, logo agrandado, campanitas al
final, duración, voz sobre el resto, LUFS/pico, parpadeo, texto ilegible, video «plano») → crítica visual de Claude
(lámina con las referencias aprobadas + reglas G del usuario) → parches JSON al plan → otra vista previa, hasta N
vueltas. También puntúa con una rúbrica los elementos del Taller de creación.

    from videostudio import critico
    errs = critico.validar(plan_raw.get("critico"), "plan.critico")          # [] si está bien
    inf = critico.revisar("proyectos/X", "proyectos/X/salidas/preview.mp4", plan_raw=plan_raw, ronda=1)
    inf["puntaje"], inf["decision"], inf["parches"]                          # 7.4 "otra_vuelta" [{"op",...}]
    r = critico.vueltas(proy, rep, max_vueltas=2, umbral=8.0)               # {"vueltas": 2, "rondas": [...], ...}
    c = critico.revisar_elemento("proyectos/X/ia/taller/barras", prueba)    # rúbrica del Taller

Informe `deveyes-critica/1` en `<proyecto>/ia/revision/ronda_<n>/informe.json` (+ hoja.jpg, tira_<momento>.jpg y
critica.jpg, la lámina que mira Claude). Sin `llamar=`, la crítica visual usa Claude de verdad salvo en pruebas
unitarias (ver visual.ia_permitida); los chequeos medibles nunca gastan tokens.
"""
from __future__ import annotations

import json
import os
import time

from .rubrica import revisar_elemento  # noqa: F401

FORMATO = "deveyes-critica/1"
VERSION = "1.0"
UMBRAL = 8.0
MAX_VUELTAS = 2
MAX_TIRAS = 4


def validar(spec, donde: str = "plan.critico") -> list[str]:
    """Valida la clave `critico` del plan: {"vueltas": 0-4, "umbral": 0-10, "visual": bool, "duracion_objetivo": s,
    "tipo": str}. → lista de errores (vacía si está bien)."""
    if spec is None:
        return []
    if not isinstance(spec, dict):
        return [f"{donde}: debe ser un objeto como {{\"vueltas\": 2, \"umbral\": 8.0}}"]
    errs = []
    conocidas = {"vueltas", "umbral", "visual", "duracion_objetivo", "tipo"}
    for k in spec:
        if k not in conocidas and not str(k).startswith("_"):
            errs.append(f"{donde}.{k}: clave desconocida (válidas: {', '.join(sorted(conocidas))})")
    v = spec.get("vueltas")
    if v is not None and (isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 4):
        errs.append(f"{donde}.vueltas: debe ser un entero de 0 a 4")
    u = spec.get("umbral")
    if u is not None and (isinstance(u, bool) or not isinstance(u, (int, float)) or not 0 <= u <= 10):
        errs.append(f"{donde}.umbral: debe ser un número de 0 a 10")
    if "visual" in spec and not isinstance(spec["visual"], bool):
        errs.append(f"{donde}.visual: debe ser true o false")
    d = spec.get("duracion_objetivo")
    if d is not None and (isinstance(d, bool) or not isinstance(d, (int, float)) or d <= 0):
        errs.append(f"{donde}.duracion_objetivo: debe ser un número de segundos mayor que 0")
    if "tipo" in spec and not isinstance(spec["tipo"], str):
        errs.append(f"{donde}.tipo: debe ser texto (teaser, reel, entrevista...)")
    return errs


def _escribir_json(ruta: str, datos: dict):
    os.makedirs(os.path.dirname(os.path.abspath(ruta)), exist_ok=True)
    tmp = ruta + f".tmp{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(datos, fh, ensure_ascii=False, indent=2, default=str)
    os.replace(tmp, ruta)


def _carpeta_ronda(carpeta_proyecto: str | None, salida: str, ronda: int) -> str:
    base = os.path.join(os.path.abspath(carpeta_proyecto), "ia", "revision") if carpeta_proyecto else \
        os.path.join(os.path.dirname(os.path.abspath(salida)), "revision")
    return os.path.join(base, f"ronda_{int(ronda)}")


def _momentos(lista: list[dict], ctx, med: dict) -> list[tuple]:
    """Momentos para las tiras: chequeos que fallaron (graves primero), cues fuertes y los eventos más grandes."""
    from .hojas import nombre_seguro
    dur = (ctx.dur_video or ctx.total or 0) - 0.05
    orden = {"grave": 0, "media": 1, "leve": 2}
    out, vistos = [], []

    def agregar(t, eti):
        if t is None or dur <= 0:
            return
        t = max(0.0, min(dur, float(t)))
        if all(abs(t - v) > 0.6 for v in vistos):
            vistos.append(t)
            out.append((round(t, 2), nombre_seguro(eti)))
    for c in sorted((c for c in lista if not c.get("ok") and isinstance(c.get("t"), list) and c["t"]
                     and c["t"][0] is not None), key=lambda c: orden.get(c.get("gravedad"), 3)):
        a, b = c["t"][0], c["t"][-1] if c["t"][-1] is not None else c["t"][0]
        t = (a + b) / 2 if c["id"] not in ("portada", "negro_inicial") else 0.0
        agregar(t, f"{c['id']}_{t:.1f}s")
    for cue in sorted(ctx.cues, key=lambda c: -(c.get("fuerza") or 1)):
        agregar(cue.get("t"), cue.get("id") or "cue")
    for t in (med.get("energia") or {}).get("eventos") or []:
        agregar(t, f"evento_{t:.1f}")
    return out[:MAX_TIRAS]


def _confirmar_visuales(problemas: list[dict], lista: list[dict], con_parche: set) -> tuple[list, list]:
    """Una opinión «grave» de la crítica visual BLOQUEA (otra vuelta obligatoria) solo si es accionable (trae un
    parche que pasó el filtro) o si la confirma un chequeo medible que falló en el mismo tramo. Las demás quedan como
    opinión: ya bajan el puntaje por la rúbrica, pero no obligan a una vuelta que no tiene cómo arreglarlas (así un
    flash o una transición atrapados en la hoja no detienen un video bueno). → (confirmadas, opiniones)."""
    def tramo(t):
        if isinstance(t, (int, float)):
            return float(t), float(t)
        if isinstance(t, list) and t and all(isinstance(x, (int, float)) for x in t):
            return float(t[0]), float(t[-1])
        return None
    medidos = [tramo(c.get("t")) for c in lista if not c.get("ok") and c.get("gravedad") in ("grave", "media")]
    medidos = [m for m in medidos if m]
    conf, op = [], []
    for p in problemas:
        if p.get("gravedad") != "grave":
            continue
        tp = tramo(p.get("t"))
        cruza = tp is not None and any(a - 0.5 <= tp[1] and tp[0] <= b + 0.5 for a, b in medidos)
        (conf if ("visual:" + str(p.get("tipo", ""))[:40]) in con_parche or cruza else op).append(p)
    return conf, op


def revisar(carpeta_proyecto: str, salida_mp4: str, *, plan_raw: dict | None = None, ronda: int = 1,
            visual: bool = True, llamar=None, extra: dict | None = None) -> dict:
    """Revisa un MP4 (vista previa o final) contra su plan. → informe `deveyes-critica/1`:
    {formato, ronda, salida, puntaje, chequeos, visual, parches, decision, ...}; lo escribe en
    `<proyecto>/ia/revision/ronda_<n>/informe.json`. `extra` (opcional): {"caras", "cajas", "audio_pro",
    "cuestionario", "tipo", "duracion_objetivo", "preview", "umbral", "detector_caras", "validar"}."""
    from videostudio.engine import qa
    from . import chequeos as CH, hojas, medir, parches as PA, visual as VI
    from .contexto import Contexto
    t_ini = time.perf_counter()
    extra = dict(extra or {})
    plan_raw = plan_raw or {}
    salida = os.path.abspath(salida_mp4)
    dir_r = _carpeta_ronda(carpeta_proyecto, salida, ronda)
    umbral = float((plan_raw.get("critico") or {}).get("umbral", extra.get("umbral", UMBRAL)))
    inf = {"formato": FORMATO, "version": VERSION, "ronda": int(ronda), "salida": salida, "puntaje": 0.0,
           "chequeos": [], "visual": None, "parches": [], "decision": "otra_vuelta", "umbral": umbral}
    if not os.path.isfile(salida):
        inf["chequeos"] = [{"id": "archivo", "ok": False, "t": None, "gravedad": "grave",
                            "detalle": f"no existe {os.path.basename(salida)}"}]
        _escribir_json(os.path.join(dir_r, "informe.json"), inf)
        return inf
    info = medir.info_video(salida)
    ctx = Contexto.desde(carpeta_proyecto, plan_raw, salida, extra=extra, dur_video=info["dur"] or None)
    tipo_qa = ctx.tipo if (ctx.tipo or "").lower() in qa.TIPOS else None
    try:
        qa_res = qa.revisar(salida, carpeta_proyecto, tipo=tipo_qa, hoja=False, guardar=False)
    except Exception as e:  # noqa: BLE001
        qa_res = {"problemas": [], "medidas": {"error": str(e)[:200]}}
    med = medir.analizar(salida, excluir_parpadeo=ctx.flashes)
    rms = None
    if ctx.voz_fuente is None and ((qa_res.get("medidas") or {}).get("audio")):
        def rms():
            return qa.rms_ventanas(salida)
    lista = CH.correr(ctx, med, qa_res, rms=rms)
    # hojas y tiras (para el usuario, el chat y la crítica visual)
    momentos = _momentos(lista, ctx, med)
    arch = {"hoja": None, "tiras": {}, "lamina": None}
    try:   # todos los cuadros de hoja, tiras y lámina en UNA decodificación
        fin = max(0.0, info["dur"] - 1.0 / max(1.0, info["fps"]))
        ts = hojas.tiempos_hoja(salida) + [fin * k / 11 for k in range(12)]
        ts += [max(0.0, min(fin, t + (k - 2) * 0.2)) for t, _ in momentos for k in range(5)]
        hojas.precargar(salida, ts, 160 if info["H"] > info["W"] else 240)
    except Exception:  # noqa: BLE001  (sin precarga cada imagen decodifica lo suyo)
        pass
    try:
        arch["hoja"] = hojas.hoja(salida, os.path.join(dir_r, "hoja.jpg"), n=12)
    except Exception as e:  # noqa: BLE001
        inf["error_hoja"] = str(e)[:200]
    for t, eti in momentos:
        try:
            arch["tiras"][eti] = hojas.tira(salida, t, os.path.join(dir_r, f"tira_{eti}.jpg"), etiqueta=eti)
        except Exception:  # noqa: BLE001  (una tira que falla no tumba la revisión)
            pass
    if visual:
        try:
            arch["lamina"] = hojas.lamina(salida, momentos[:2], os.path.join(dir_r, "critica.jpg"))
        except Exception as e:  # noqa: BLE001
            inf["error_lamina"] = str(e)[:200]
        vis = VI.criticar(ctx, lista, arch["lamina"], llamar=llamar, medidas=med)
        if arch["lamina"]:
            vis["tokens_imagen_aprox"] = hojas.tokens_imagen(arch["lamina"])
    else:
        vis = {"omitido": "visual desactivada"}
    # parches: deterministas + los de la IA (filtrados); se validan cuando se aplican (vueltas)
    visuales, descartados = PA.filtrar_visuales(vis.get("problemas") or [])
    if not plan_raw.get("timeline"):      # sin plan (un MP4 de fuera) no hay dónde aplicar parches
        visuales, descartados = [], descartados + [str(g["ops"])[:120] for g in visuales]
    try:
        grupos = PA.para_chequeos(ctx, lista, visuales)
    except Exception as e:  # noqa: BLE001  (sin arreglos automáticos la revisión sigue valiendo)
        grupos, inf["error_parches"] = list(visuales), str(e)[:200]
    # puntaje y decisión
    medible = CH.puntaje(lista)
    graves = [c for c in lista if not c.get("ok") and c.get("gravedad") == "grave"]
    graves_vis, opiniones = _confirmar_visuales(vis.get("problemas") or [], lista,
                                                {g["chequeo"] for g in visuales})
    if vis.get("puntaje") is not None:
        puntaje = round(0.5 * medible + 0.5 * float(vis["puntaje"]), 1)
    else:
        puntaje = medible
    if graves or graves_vis:
        puntaje = min(puntaje, 6.5)
    inf.update(puntaje=puntaje, puntaje_medible=medible, chequeos=lista, visual=vis,
               parches=[op for g in grupos for op in g["ops"]],
               grupos_parches=[{k: g[k] for k in ("chequeo", "motivo", "ops")} for g in grupos],
               parches_descartados=descartados,
               graves=[f"{c['id']}: {c['detalle']}" for c in graves] + [f"visual: {p.get('sugerencia', '')}"
                                                                          for p in graves_vis],
               opiniones_graves=[f"visual (sin confirmar): {p.get('sugerencia', '')}" for p in opiniones],
               decision="entregar" if not graves and not graves_vis and puntaje >= umbral else "otra_vuelta",
               medidas={"energia": {k: v for k, v in (med.get("energia") or {}).items() if k != "eventos"},
                        "negro_inicial": med.get("negro_inicial"), "duracion": info["dur"],
                        "duracion_objetivo": ctx.duracion_objetivo, "tipo": ctx.tipo,
                        "lufs_i": (qa_res.get("medidas") or {}).get("lufs_i"),
                        "tp": (qa_res.get("medidas") or {}).get("tp"), "cajas": len(ctx.cajas),
                        "sonidos": len(ctx.sonidos), "voz": ctx.voz_fuente},
               hoja=arch["hoja"], tiras=arch["tiras"], lamina=arch["lamina"], avisos=ctx.avisos,
               tiempo_s=round(time.perf_counter() - t_ini, 2))
    hojas.limpiar(salida)
    _escribir_json(os.path.join(dir_r, "informe.json"), inf)
    return inf


def resumen_texto(inf: dict, max_lineas: int = 6) -> str:
    """3-6 líneas en español para el chat: puntaje, decisión y lo más grave."""
    lin = [f"Crítico (ronda {inf.get('ronda')}): {inf.get('puntaje')}/10 · "
           + ("listo para enseñar" if inf.get("decision") == "entregar" else "hay que mejorarlo")]
    malos = [c for c in inf.get("chequeos") or [] if not c.get("ok")]
    orden = {"grave": 0, "media": 1, "leve": 2}
    for c in sorted(malos, key=lambda c: orden.get(c.get("gravedad"), 3))[:max_lineas - 2]:
        lin.append(f"- [{c['gravedad']}] {c['detalle']}")
    v = inf.get("visual") or {}
    if v.get("resumen"):
        lin.append(f"Mirada de Claude: {v['resumen']}")
    return "\n".join(lin[:max_lineas])


# ====================================================================== vueltas
def _render_preview(proy, rep):
    from videostudio.pipeline import pasos
    return pasos.render(proy, rep, preview=True)


def _log(rep, msg: str):
    if rep is not None:
        try:
            rep.log(msg)
        except Exception:  # noqa: BLE001
            pass


def vueltas(proy, rep, *, max_vueltas: int = MAX_VUELTAS, umbral: float = UMBRAL, llamar=None, renderizar=None,
            visual: bool | None = None, extra: dict | None = None) -> dict:
    """preview → revisar → parches → validar → preview, hasta `max_vueltas` (o `plan.critico.vueltas`).
    `proy` = pipeline.proyecto.Proyecto (plan(), carpeta, salida(), cuestionario(), guardar_version());
    `rep` = pipeline.pasos.Reporte o None; `renderizar(proy, rep) -> info` (por defecto pasos.render de la vista
    previa). Cada plan corregido se guarda como versión «crítico ronda N» (se puede deshacer).
    → {vueltas, rondas: [{ronda, puntaje, graves, decision, informe, aceptados, rechazados, tokens}], puntaje,
       decision, graves, tokens: {total, efectivos, por_vuelta}, informe}."""
    renderizar = renderizar or _render_preview
    plan = proy.plan() or {}
    spec = plan.get("critico") or {}
    max_vueltas = int(spec.get("vueltas", max_vueltas))
    umbral = float(spec.get("umbral", umbral))
    visual = bool(spec.get("visual", True if visual is None else visual))
    carpeta = proy.carpeta
    salida = proy.salida(True)
    extra = dict(extra or {})
    try:
        cu = proy.cuestionario() or {}
        extra.setdefault("cuestionario", cu)
    except Exception:  # noqa: BLE001
        pass
    extra.setdefault("preview", True)
    extra.setdefault("umbral", umbral)
    if rep is not None:
        try:
            rep.empezar("critico", f"hasta {max_vueltas} vuelta(s), umbral {umbral:g}")
        except Exception:  # noqa: BLE001
            pass
    if not os.path.isfile(salida):
        renderizar(proy, rep)
    rondas, hechas = [], 0
    tok_total, tok_efec, por_vuelta = 0, 0, []
    inf = None
    for ronda in range(1, max_vueltas + 2):
        inf = revisar(carpeta, salida, plan_raw=plan, ronda=ronda, visual=visual, llamar=llamar, extra=extra)
        tk = (inf.get("visual") or {}).get("tokens") or {}
        tok_total += tk.get("total", 0)
        tok_efec += tk.get("efectivos", 0)
        por_vuelta.append(tk.get("total", 0))
        if rep is not None and tk:
            try:
                v = inf["visual"]
                rep.llamada("crítico visual", {"uso": {"entrada": tk.get("entrada"), "salida": tk.get("salida"),
                                                      "cache_lectura": tk.get("cache_lectura"),
                                                      "cache_escritura": tk.get("cache_escritura")},
                                              "modelo": v.get("modelo"), "costo_usd": v.get("costo_usd")})
            except Exception:  # noqa: BLE001
                pass
        fila = {"ronda": ronda, "puntaje": inf["puntaje"], "graves": inf.get("graves", []),
                "decision": inf["decision"], "informe": os.path.join(_carpeta_ronda(carpeta, salida, ronda),
                                                                    "informe.json"), "tokens": tk.get("total", 0)}
        rondas.append(fila)
        _log(rep, f"   crítico ronda {ronda}: {inf['puntaje']}/10, {len(inf.get('graves', []))} grave(s) → "
                  f"{inf['decision']}")
        if inf["decision"] == "entregar" or ronda > max_vueltas:
            break
        from . import parches as PA
        nuevo, aceptados, rechazados = PA.aplicar_validado(plan, inf.get("grupos_parches") or [], carpeta,
                                                           validar=extra.get("validar"))
        fila.update(aceptados=[f"{g['chequeo']}: {g['motivo']}" for g in aceptados],
                    rechazados=[f"{r['grupo']['chequeo']}: {r['error']}" for r in rechazados])
        for r in rechazados:
            _log(rep, f"   parche descartado ({r['grupo']['chequeo']}): {r['error'][:160]}")
        if not aceptados:
            _log(rep, "   el crítico no encontró arreglos automáticos que valgan; se entrega con sus notas")
            break
        plan = nuevo
        try:
            proy.guardar_version(plan, f"crítico ronda {ronda}", puntaje=inf["puntaje"],
                                 arreglos=[g["motivo"] for g in aceptados])
        except AttributeError:
            _escribir_json(os.path.join(carpeta, "plan.json"), plan)
        for g in aceptados:
            _log(rep, f"   arreglo: {g['motivo']}")
        renderizar(proy, rep)
        hechas += 1
    out = {"vueltas": hechas, "rondas": rondas, "puntaje": inf["puntaje"] if inf else None,
           "decision": inf["decision"] if inf else None, "graves": inf.get("graves", []) if inf else [],
           "tokens": {"total": tok_total, "efectivos": tok_efec, "por_vuelta": por_vuelta},
           "informe": rondas[-1]["informe"] if rondas else None,
           "resumen": resumen_texto(inf) if inf else ""}
    if rep is not None:
        try:
            rep.terminar("critico", f"{out['puntaje']}/10 tras {hechas} vuelta(s)"
                         + (f" · {len(out['graves'])} grave(s)" if out["graves"] else ""))
        except Exception:  # noqa: BLE001
            pass
    return out
