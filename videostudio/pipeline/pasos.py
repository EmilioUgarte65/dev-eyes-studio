# -*- coding: utf-8 -*-
"""Pasos del pipeline: analizar -> generar plan (Claude) -> validar (motor + análisis, 1 reintento con Claude)
-> render (vista previa o final). También ajustes en texto libre con historial y deshacer.

Cada paso informa su avance a un `Reporte`, que lo escribe en <proyecto>/estado.json (la interfaz lo lee).
"""
from __future__ import annotations

import os
import time
import traceback
import warnings

from .gusto import aplicar_gusto, usa_metraje
from .integracion import preparar_plan, reparar_plan, validar_todo
from .proyecto import Proyecto, ahora

SCHEMA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "schema", "plan.schema.json")

PASOS_NOMBRE = {"lote": "Cola de render", "analisis": "Análisis de medios", "plan": "Plan con Claude", "validar": "Validación",
                "ajuste": "Ajuste con Claude", "preview": "Render vista previa", "final": "Render final",
                "captura": "Captura del programa", "palabras": "Palabras con tiempos", "director": "Director",
                "crear": "Taller: elementos nuevos", "critico": "Crítico interno"}


class Reporte:
    """Guarda el progreso en estado.json y lo repite por consola (log)."""

    def __init__(self, proy: Proyecto | None, tarea: str, pasos: list[str], log=print):
        self.proy, self.log_fn = proy, log
        self.d = {"tarea": tarea, "inicio": ahora(), "fin": None, "ok": None, "error": None,
                  "pasos": [{"id": p, "nombre": PASOS_NOMBRE.get(p, p), "estado": "pendiente",
                             "progreso": 0.0, "detalle": "", "t_s": None} for p in pasos],
                  "log": [], "llamadas": []}
        self._t = {}
        self._flush(forzar=True)
        self._ult = 0.0

    def _flush(self, forzar=False):
        if self.proy is None:
            return
        now = time.time()
        if forzar or now - getattr(self, "_ult", 0) > 0.4:
            self._ult = now
            try:
                self.proy.guardar_estado(self.d)
            except OSError:
                pass

    def _paso(self, pid):
        for p in self.d["pasos"]:
            if p["id"] == pid:
                return p
        p = {"id": pid, "nombre": PASOS_NOMBRE.get(pid, pid), "estado": "pendiente", "progreso": 0.0,
             "detalle": "", "t_s": None}
        self.d["pasos"].append(p)
        return p

    def log(self, msg: str):
        try:
            self.log_fn(msg)
        except UnicodeEncodeError:  # consola cp1252
            self.log_fn(msg.encode("ascii", "replace").decode("ascii"))
        except Exception:
            pass
        self.d["log"] = (self.d["log"] + [f"{time.strftime('%H:%M:%S')} {msg}"])[-200:]
        self._flush()

    def empezar(self, pid, detalle=""):
        p = self._paso(pid)
        p.update(estado="en_curso", detalle=detalle, progreso=0.0)
        self._t[pid] = time.perf_counter()
        self.log(f"▶ {p['nombre']}{': ' + detalle if detalle else ''}")
        self._flush(True)

    def progreso(self, pid, frac, detalle=None):
        p = self._paso(pid)
        p["progreso"] = round(max(0.0, min(1.0, frac)), 3)
        cambio = detalle is not None and detalle != p["detalle"] and not detalle[:5] == p["detalle"][:5]
        if detalle is not None:
            p["detalle"] = detalle
        self._flush(forzar=cambio)

    def terminar(self, pid, detalle=None, estado="ok"):
        p = self._paso(pid)
        p["estado"] = estado
        p["progreso"] = 1.0
        if detalle is not None:
            p["detalle"] = detalle
        p["t_s"] = round(time.perf_counter() - self._t.get(pid, time.perf_counter()), 2)
        self.log(f"{'✔' if estado == 'ok' else '✖'} {p['nombre']} ({p['t_s']} s){' — ' + p['detalle'] if p['detalle'] else ''}")
        self._flush(True)

    def llamada(self, etiqueta: str, cerebro: dict):
        """Registra el uso de tokens de una llamada a Claude (se muestra en la interfaz)."""
        uso = cerebro.get("uso") or {}
        fila = {"etiqueta": etiqueta, "modelo": cerebro.get("modelo"), "uso": uso,
                "costo_usd": cerebro.get("costo_usd"), "duracion_s": cerebro.get("duracion_s"),
                "intentos": cerebro.get("intentos")}
        self.d["llamadas"].append(fila)
        self.log(f"   Claude {etiqueta}: entrada {uso.get('entrada', 0)} + caché {uso.get('cache_lectura', 0)}/"
                 f"{uso.get('cache_escritura', 0)} · salida {uso.get('salida', 0)} tokens · "
                 f"{cerebro.get('duracion_s')} s · {cerebro.get('costo_usd')} USD equiv.")

    def cerrar(self, ok: bool, error: str | None = None):
        self.d.update(fin=ahora(), ok=ok, error=error)
        for p in self.d["pasos"]:
            if p["estado"] == "en_curso":
                p["estado"] = "error" if not ok else "ok"
        self._flush(True)


def _llamadas_de_ajuste(cer: dict) -> list[dict]:
    return cer.get("llamadas") or [cer]


# ====================================================================== pasos
def analizar(proy: Proyecto, rep: Reporte, usar_cache: bool = True) -> dict:
    from videostudio.analysis import analizar as _analizar
    vids, mus = proy.medios("video"), proy.medios("musica")
    rutas = [m["ruta"] for m in vids] + [m["ruta"] for m in mus]
    if not rutas:   # escena compuesta (guion) o solo imágenes: no hay nada que analizar, el plan igual se arma
        import json
        rep.empezar("analisis", "sin videos ni música")
        res = {"version": "de-analisis/1.0", "carpeta_salida": proy.carpeta, "medios": [], "tiempo_total_s": 0}
        with open(proy.ruta("analisis.json"), "w", encoding="utf-8") as fh:
            json.dump(res, fh, ensure_ascii=False)
        rep.terminar("analisis", "sin videos: plan de escena o de imágenes")
        return res
    # el tipo de video (brief.tipo_video, lo primero que pregunta la conversación) elige el perfil de análisis
    from videostudio.analysis.perfiles import perfil_de
    perfil = perfil_de((proy.cuestionario() or {}).get("tipo_video"))
    rep.empezar("analisis", f"{len(vids)} video(s), {len(mus)} música(s)"
                + (f" · perfil {perfil.nombre.lower()}" if perfil else ""))

    def log(msg):
        rep.log("   " + msg)

    def progreso(frac, detalle=""):
        rep.progreso("analisis", min(0.99, frac), detalle or None)
    # metraje crudo (HDR, VFR, girado, 10 bits): el análisis ve el MISMO proxy SDR/CFR que usará el render
    # (cuadro/ingesta.py, contrato §1.3); en analisis.json la ruta sigue siendo la original
    rutas_an, originales = _ingesta_rutas(rutas, rep, (proy.cuestionario() or {}).get("fps"))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        res = _analizar(rutas_an, proy.ruta("analisis.json"), usar_cache=usar_cache, log=log,
                        perfil=perfil.id if perfil else None, progreso=progreso)
    if originales:
        _rutas_originales(res, originales, proy.ruta("analisis.json"))
    rep.terminar("analisis", f"{res['tiempo_total_s']} s · ~{res.get('_tokens_llm_aprox')} tokens para Claude"
                 + (f" · perfil {res['perfil']}" if res.get("perfil") else "")
                 + (f" · {len(originales)} video(s) crudo(s) normalizados" if originales else ""))
    return res


def _ingesta_rutas(rutas: list[str], rep: Reporte, fps=None) -> tuple[list[str], dict]:
    """Proxy de ingesta para cada video que lo necesita. Devuelve (rutas a analizar, {proxy: original})."""
    try:
        from videostudio.cuadro import ingesta
    except ImportError:
        return rutas, {}
    try:
        fps = int(float(fps)) if fps else 30
    except (TypeError, ValueError):
        fps = 30
    out, orig = [], {}
    for r in rutas:
        try:
            if os.path.splitext(r)[1].lower() in (".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".mts") \
                    and ingesta.requiere(r):
                rep.progreso("analisis", 0.02, f"preparando video crudo: {os.path.basename(r)}")
                rep.log(f"   ingesta: {os.path.basename(r)} "
                        f"({', '.join(ingesta.motivos(ingesta.analizar(r))) or 'crudo'})")
                p = ingesta.preparar(r, fps=fps)
                if os.path.normcase(os.path.abspath(p)) != os.path.normcase(os.path.abspath(r)):
                    orig[os.path.normcase(os.path.abspath(p))] = os.path.abspath(r)
                    out.append(p)
                    continue
        except Exception as e:  # noqa: BLE001  (sin proxy: se analiza el original, el render lo vuelve a intentar)
            from videostudio.engine.procesos import Cancelado
            if isinstance(e, Cancelado):
                raise
            rep.log(f"   aviso: no se pudo preparar {os.path.basename(r)} ({e}); se analiza tal cual")
        out.append(r)
    return out, orig


def _rutas_originales(res: dict, originales: dict, ruta_json: str) -> None:
    """En analisis.json cada medio vuelve a su ruta y nombre originales (el plan usa los originales; el motor busca
    solo el proxy ya hecho con ingesta.ruta_efectiva). La ruta analizada queda en `ruta_analizada`."""
    import json
    for m in res.get("medios") or []:
        o = originales.get(os.path.normcase(os.path.abspath(str(m.get("ruta") or ""))))
        if o:
            m["ruta_analizada"], m["ruta"], m["nombre"] = m["ruta"], o, os.path.basename(o)
    try:
        tmp = ruta_json + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({k: v for k, v in res.items() if not k.startswith("_")}, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, ruta_json)
        from videostudio.analysis import a_texto, compactar
        with open(os.path.splitext(ruta_json)[0] + ".llm.json", "w", encoding="utf-8") as fh:
            fh.write(a_texto(compactar(res)))
    except Exception as e:  # noqa: BLE001
        res.setdefault("_avisos", []).append(f"no se reescribió analisis.json con las rutas originales: {e}")


def capturar_programa(proy: Proyecto, rep: Reporte, url: str, opciones: dict | None = None) -> dict:
    """Tarea «programa» (la liga que pegó el usuario en el chat, docs/programa.md): captura el programa (pantallas,
    recorridos grabados, marca), agrega lo capturado como medios con sus notas, pone la marca detectada en
    `<proyecto>\\marca.json` (colores, logo y tipografía instalada: marca.desde_programa) y analiza los recorridos con
    el perfil del tipo de video. Las copias para la IA quedan en `<proyecto>\\ia\\programa\\`. `opciones` puede
    traer `acciones` con una cuenta de prueba: nunca se registran (programa/acciones.py las redacta)."""
    from videostudio.programa import capturar, integrar_medios
    from videostudio.programa.api import resumen
    rep.empezar("captura", url)
    ficha = capturar(url, proy.carpeta, opciones=opciones, log=rep.log,
                     progreso=lambda f, d: rep.progreso("captura", min(0.97, f), d))
    res = {"ficha": resumen(ficha), "medios": integrar_medios(proy.carpeta, ficha)}
    rep.log(f"   agregué {len(res['medios']['agregados'])} medios al proyecto")
    try:   # la marca del programa en el kit del proyecto (lo lee pipeline/gusto.py); nunca tumba la captura
        from videostudio.marca import desde_programa
        k = desde_programa(proy.carpeta, proy)
        if k:
            res["marca"] = {c: v for c, v in (k.get("colores") or {}).items() if v}
            rep.log("   marca del programa: " + ", ".join(f"{c} {v}" for c, v in res["marca"].items())
                    + (" + logo" if k.get("logo") else ""))
    except Exception as e:  # noqa: BLE001
        rep.log(f"   aviso: no se pudo aplicar la marca del programa ({e})")
    rep.terminar("captura", resumen(ficha))
    analizar(proy, rep)
    return res


# ====================================================================== palabras, director, crítico (ronda 2)
def palabras(proy: Proyecto, rep: Reporte, analisis: dict | None = None) -> dict:
    """Palabras con tiempos por medio (videostudio.edicion, faster-whisper con probabilidad): <proyecto>/ia/palabras/
    <alias>.json con alias = id del medio del análisis (el mismo de `fuentes`). En caché: si el medio no cambió no se
    vuelve a transcribir. Suelta la VRAM al final (NVENC y Edge la necesitan). Nunca tumba la tarea."""
    analisis = analisis if analisis is not None else (proy.analisis() or {})
    medios = [m for m in (analisis.get("medios") or []) if m.get("ruta") and (
        m.get("tipo") == "video" or (m.get("tipo") == "audio" and not str(m.get("id", "")).startswith("M")))]
    if not medios:
        _saltar(rep, "palabras", "no hay voz que transcribir")
        return {}
    try:
        from videostudio import edicion
    except ImportError:
        _saltar(rep, "palabras", "edición por palabra no instalada")
        return {}
    rep.empezar("palabras", f"{len(medios)} medio(s)")
    hechos, n_pal = {}, 0
    try:
        for k, m in enumerate(medios):
            def prog(f, d="", _k=k):
                rep.progreso("palabras", min(0.99, (_k + float(f or 0)) / len(medios)), f"{m['id']}: {d}"[:80])
            try:
                doc = edicion.transcribir(m["ruta"], proy.carpeta, m["id"], progreso=prog) or {}
                hechos[m["id"]] = len(doc.get("palabras") or [])
                n_pal += hechos[m["id"]]
            except Exception as e:  # noqa: BLE001  (sin palabras: el plan corta por los tramos de voz del análisis)
                from videostudio.engine.procesos import Cancelado
                if isinstance(e, Cancelado):
                    raise
                rep.log(f"   aviso: no se pudo transcribir {m['id']} ({str(e)[:200]})")
    finally:
        try:
            edicion.liberar_modelo()        # ~1.4 GB de VRAM antes de NVENC/Edge
        except Exception:  # noqa: BLE001
            pass
    rep.terminar("palabras", f"{n_pal} palabras en {len(hechos)} medio(s)")
    return hechos


def director(proy: Proyecto, rep: Reporte, analisis: dict, cuest: dict, *, chat: bool = False,
             modelo: str | None = None, llamar_taller=None) -> dict | None:
    """Paso director (contrato §4.7): el cerebro lista qué elementos lleva el video (ia/necesidades.json), la app
    crea con el Taller lo que falte (máx. 4, 2 a la vez, ≤ 3 rondas cada uno) y deja `resultado` en cada necesidad;
    el plan los recibe en «Elementos disponibles para este video». DEVEYES_DIRECTOR=0 lo apaga. Nunca tumba la tarea."""
    if os.environ.get("DEVEYES_DIRECTOR", "1") == "0":
        _saltar(rep, "director", "apagado")
        return None
    try:
        from videostudio import taller
        if not taller.catalogo_llm():
            _saltar(rep, "director", "sin Taller instalado")
            return None                      # sin Taller instalado: se salta (stub neutro)
    except Exception:  # noqa: BLE001
        _saltar(rep, "director", "sin Taller instalado")
        return None
    from videostudio.brain import planificador as pl
    from videostudio.engine.procesos import Cancelado
    rep.empezar("director", "qué elementos lleva el video")
    try:
        if chat:
            from videostudio.chat import Chat
            r = Chat(proy).dirigir(modelo=modelo)
        else:
            r = pl.dirigir(cuest, analisis, proy.carpeta, modelo=modelo)
        for c in (r.get("cerebro") or {}).get("llamadas") or [r.get("cerebro") or {}]:
            if c:
                rep.llamada("director", c)
        for a in (r.get("avisos") or [])[:8]:
            rep.log(f"   director: {a}")
        lista = r.get("necesidades") or []
        n_crear = sum(1 for n in lista if isinstance(n.get("crear"), dict))
        rep.terminar("director", f"{len(lista)} necesidad(es), {n_crear} por crear")
    except Cancelado:
        raise
    except Exception as e:  # noqa: BLE001
        rep.terminar("director", f"sin paso director ({str(e)[:160]})", estado="ok")
        return None
    if any(isinstance(n.get("crear"), dict) for n in lista):
        from .creacion import crear_necesidades
        try:
            lista = crear_necesidades(proy, lista, rep, llamar=llamar_taller)
        except Cancelado:
            raise
        except Exception as e:  # noqa: BLE001
            rep.log(f"   aviso: el Taller no pudo crear los elementos ({str(e)[:200]})")
        pl.guardar_necesidades(proy.carpeta, lista)
    return {"necesidades": lista}


def _saltar(rep: Reporte, pid: str, detalle: str) -> None:
    """Marca un paso de la lista como hecho sin trabajo (para que la interfaz no lo deje «pendiente»)."""
    p = rep._paso(pid)
    if p.get("estado") == "pendiente":
        rep.empezar(pid, detalle)
        rep.terminar(pid, detalle)


def crear_elemento(proy: Proyecto, rep: Reporte, pedido: dict) -> dict:
    """Tarea «crear» (acción del chat «crear», alias «crear_efecto»): el Taller programa, prueba, critica y promueve
    el elemento (≤ 3 rondas). Al terminar queda en estado.json["crear"] el evento para la conversación
    («Elemento creado usr.x@1.0.0 (puntaje 8.1). Úsalo así: …»)."""
    from .creacion import crear, evento_creado
    rep.empezar("crear", f"{pedido.get('tipo')}: {str(pedido.get('pedido') or '')[:60]}")
    r = crear(proy, pedido, rep)
    rep.d["crear"] = {"ok": bool(r.get("ok")), "ref": r.get("ref"), "puntaje": r.get("puntaje"), "id": r.get("id"),
                      "tipo": (r.get("pedido") or {}).get("tipo"), "rondas": r.get("rondas"),
                      "costo_usd": r.get("costo_usd"), "evento": evento_creado(r),
                      "errores": [str(e)[:200] for e in (r.get("errores") or [])[:3]]}
    rep.terminar("crear", (f"{r.get('ref')} · puntaje {r.get('puntaje')}" if r.get("ok") else
                           "no pasó la revisión") + f" · {r.get('rondas') or 0} ronda(s)",
                 estado="ok")
    return {k: v for k, v in r.items() if k not in ("informes",)}


def vueltas_critico(proy: Proyecto, rep: Reporte) -> dict | None:
    """Crítico interno (docs/critico.md): revisa la vista previa y corrige el plan hasta 2 vueltas antes de
    enseñarla. Nunca tumba la tarea. DEVEYES_CRITICO=0 lo apaga."""
    if os.environ.get("DEVEYES_CRITICO", "1") == "0":
        return None
    try:
        from videostudio import critico
        r = critico.vueltas(proy, rep)
    except Exception as e:  # noqa: BLE001
        from videostudio.engine.procesos import Cancelado
        if isinstance(e, Cancelado):
            raise
        rep.log(f"   aviso: el crítico no pudo revisar ({e})")
        return None
    inf = r.get("informe")
    hoja = os.path.join(os.path.dirname(inf), "hoja.jpg") if inf else None
    rep.d["critico"] = {"puntaje": r.get("puntaje"), "decision": r.get("decision"), "vueltas": r.get("vueltas"),
                        "graves": len(r.get("graves") or []), "resumen": r.get("resumen") or "",
                        "informe": inf, "hoja": hoja if hoja and os.path.isfile(hoja) else None,
                        "tokens": (r.get("tokens") or {}).get("total")}
    rep._flush(True)
    return r


def _escribir_revision(proy: Proyecto, info: dict) -> None:
    """Lo que el motor sabe del video recién hecho, para el crítico (P): ia/revision/cajas.json (deveyes-cajas/1),
    caras.json (deveyes-caras/1) y audio_pro.json (informe de M)."""
    import json
    d = proy.ruta("ia", "revision")
    rev = info.get("revision") or {}
    salidas = {"cajas.json": {"formato": "deveyes-cajas/1", "salida": info.get("salida"), "cajas": rev.get("cajas")}
               if rev.get("cajas") is not None else None,
               "caras.json": {"formato": "deveyes-caras/1", "salida": info.get("salida"), "cuadros": rev.get("caras")}
               if rev.get("caras") else None,
               "audio_pro.json": info.get("audio_pro")}
    for nombre, datos in salidas.items():
        ruta = os.path.join(d, nombre)
        try:
            if datos is None:          # el plan ya no las produce: que el crítico no lea las de otro render
                if os.path.exists(ruta):
                    os.remove(ruta)
                continue
            os.makedirs(d, exist_ok=True)
            with open(ruta + ".tmp", "w", encoding="utf-8") as fh:
                json.dump(datos, fh, ensure_ascii=False)
            os.replace(ruta + ".tmp", ruta)
        except OSError:
            pass


# ====================================================================== música original (videostudio/musica_original)
ESTILO_POR_TIPO = {"videojuego": "juego", "epico": "epica", "evento": "epica", "tutorial": "suave",
                   "educativo": "suave", "ejecutiva": "suave", "ejecutivo": "suave", "entrevista": "suave"}
ESTILO_POR_ENERGIA = {"epica": "epica", "alegre": "alegre", "corporativa": "suave", "tensa": "tecno"}


def estilo_musica(cuest: dict | None) -> str:
    """Estilo de música original según el brief: energía pedida > tono > tipo de video (promo/app/marketing =
    energética). Ver docs/musica-original.md §2."""
    c = cuest or {}
    if c.get("energia_musica") in ESTILO_POR_ENERGIA:
        return ESTILO_POR_ENERGIA[c["energia_musica"]]
    tono = str(c.get("tono") or "").lower()
    for claves, estilo in ((("épic", "epic"), "epica"), (("juego", "divertid", "gamer"), "juego"),
                           (("tecno", "tech", "futur"), "tecno"), (("alegre", "familiar"), "alegre"),
                           (("elegant", "serio", "formal", "corporat", "tranquil"), "suave")):
        if any(k in tono for k in claves):
            return estilo
    return ESTILO_POR_TIPO.get(c.get("tipo_video"), "energetica")


def _sin_beats_sueltos(plan: dict) -> bool:
    """¿Alguna toma mide su duración en beats (sin "dur")? Sin bpm valen 0.5 s: la música debe ir a 120 bpm."""
    for g in plan.get("timeline") or []:
        for t in (g.get("tomas") or []) if isinstance(g, dict) else []:
            for x in [t] + [s for s in (t.get("serie") or []) if isinstance(s, dict)] if isinstance(t, dict) else []:
                if "beats" in x and "dur" not in x:
                    return True
    return False


def musica_original_en_plan(plan: dict, carpeta_proyecto: str, estilo: str = "energetica", voz_tramos=None) -> dict:
    """Pone en el plan una pista ORIGINAL sintetizada a la medida del timeline (paquete E): un impacto en cada corte,
    final corto y rejilla exacta en <pista>.beats.json. `plan["musica"]` queda con un solo tramo de 0 a la duración."""
    from videostudio.editor import modelo as M
    from videostudio.musica_original import musica_en_carpeta
    t, cortes = 0.0, []
    for gi in range(len(plan.get("timeline") or [])):
        for _, _, toma in M.tomas_planas(plan, gi):
            cortes.append(round(t, 4))
            t += M.dur_toma(toma, plan)
    bpm = (plan.get("musica") or {}).get("bpm") if isinstance(plan.get("musica"), dict) else None
    if not bpm and _sin_beats_sueltos(plan):
        bpm = 120.0          # las tomas en beats ya valían 0.5 s: la música no debe cambiarles la duración
    r = musica_en_carpeta(os.path.join(carpeta_proyecto, "audio"), duracion=t, estilo=estilo, golpes=cortes,
                          voz_tramos=voz_tramos, **({"bpm": bpm} if bpm else {}))
    plan.setdefault("fuentes", {})["musica_original"] = r["ruta"]
    plan["musica"] = {"fuente": "musica_original", "bpm": r["bpm"], "primer_beat": r["beats"][0] if r["beats"] else 0.0,
                      "tramos": [{"desde": 0.0, "hasta": round(t, 4), "en": 0.0}],
                      "_original": {"estilo": estilo, "golpes": len(cortes), "lufs": r.get("lufs")}}
    return r


def _musica_valida(plan: dict, proy: Proyecto) -> bool:
    """¿El plan ya suena con una pista que existe (del usuario o del kit)?"""
    mus = plan.get("musica") if isinstance(plan.get("musica"), dict) else None
    if not mus or not (mus.get("tramos") or mus.get("fuente")):
        return False
    fuentes = plan.get("fuentes") or {}
    for alias in {mus.get("fuente")} | {t.get("fuente") for t in mus.get("tramos") or [] if isinstance(t, dict)}:
        v = fuentes.get(alias) if alias else None
        ruta = (v.get("ruta") if isinstance(v, dict) else v) or alias
        if ruta and not os.path.isabs(str(ruta)):
            ruta = os.path.join(proy.carpeta, str(ruta))
        if ruta and os.path.isfile(str(ruta)):
            return True
    return False


def poner_musica_original(plan: dict, proy: Proyecto, cuest: dict, rep: Reporte, *, rehacer: bool = False) -> bool:
    """Música original cuando el proyecto no trae pista (nunca un video mudo) o el brief la pide
    (brief.musica_original); con `rehacer`, la vuelve a cortar a la medida si el plan ya la usa (tras un ajuste).
    Nunca tumba la tarea: si falla, el plan sigue como estaba."""
    usa = isinstance(plan.get("musica"), dict) and plan["musica"].get("fuente") == "musica_original"
    pedir = bool((cuest or {}).get("musica_original"))
    if rehacer:
        if not usa:
            return False
    elif not (pedir or not _musica_valida(plan, proy)):
        return False
    if (plan.get("musica") == "ninguna") or ((plan.get("proyecto") or {}).get("_sin_musica")):
        return False
    try:
        estilo = ((plan.get("musica") or {}).get("_original") or {}).get("estilo") if usa else None
        r = musica_original_en_plan(plan, proy.carpeta, estilo or estilo_musica(cuest))
        rep.log(f"   música original: {r.get('estilo')} {r['bpm']:g} bpm, {r['dur']:.1f} s, golpes en "
                f"{len(r.get('golpes') or [])} cortes ({os.path.basename(r['ruta'])})")
        return True
    except Exception as e:  # noqa: BLE001
        rep.log(f"   aviso: no se pudo componer la música original ({e})")
        return False


def _preparar(plan: dict, analisis: dict, cuest: dict, proy: Proyecto):
    """integracion.preparar_plan con la carpeta del proyecto (si ya la acepta; antes usaba analisis.carpeta_salida,
    que no existe en proyectos sin videos)."""
    import inspect
    params = inspect.signature(preparar_plan).parameters
    kw = next(({k: proy.carpeta} for k in ("carpeta", "carpeta_proyecto") if k in params), {})
    plan, av_ed = _expandir_edicion(plan, proy)   # "edicion" sin tomas -> timeline explícito (contrato §1.4)
    plan, notas = preparar_plan(plan, analisis, cuest, **kw)
    if av_ed:
        notas = list(notas or []) + [f"edición por palabra: {a}" for a in av_ed]
    return plan, notas


def _actualizar_linea(plan: dict, proy: Proyecto) -> None:
    """Mantiene <proyecto>/ia/linea.json al día con las palabras en tiempo de salida del plan actual."""
    if not isinstance(plan, dict) or not plan.get("timeline"):
        return
    if not os.path.isdir(proy.ruta("ia", "palabras")):
        return
    try:
        from videostudio.edicion import linea_salida
        linea_salida(plan, proy.carpeta)
    except Exception:  # noqa: BLE001
        pass


def _expandir_edicion(plan: dict, proy: Proyecto) -> tuple[dict, list[str]]:
    """Edición por palabra (videostudio.edicion.expandir): si el plan trae "edicion" y no trae tomas, se arman los
    cortes en los huecos entre palabras. Con timeline, manda el timeline (no cambia nada). → (plan, avisos)."""
    if not (isinstance(plan, dict) and isinstance(plan.get("edicion"), dict) and not plan.get("timeline")):
        return plan, []
    try:
        from videostudio import edicion
    except ImportError:
        return plan, []
    av = []
    try:
        nuevo = edicion.expandir(plan, proy.carpeta, avisos=av)
    except Exception as e:  # noqa: BLE001  (la validación dirá que falta el timeline)
        return plan, [f"no se pudo expandir ({e})"]
    return (nuevo if isinstance(nuevo, dict) else plan), [str(a) for a in av]


def _validar_y_corregir(proy: Proyecto, plan: dict, rep: Reporte, analisis: dict, cuest: dict,
                        permitir_reintento: bool = True, modelo: str | None = None,
                        chat: bool = False) -> tuple[dict, dict]:
    """Prepara + repara (sin LLM) + valida; si quedan errores, 1 reintento con Claude: JSON Patch en una llamada
    suelta o, con chat=True, en la MISMA conversación del proyecto (Claude edita ia/plan.json)."""
    from videostudio.brain import ajustar_plan
    rep.empezar("validar")
    # reglas «cada vez que… haz…» del proyecto (docs/reglas.md §5): se re-aplican ANTES de validar, así siguen la
    # edición sin una versión «reglas» extra ni otra vista previa
    try:
        from videostudio.reglas import aplicar_a
        plan, res_reglas = aplicar_a(plan, proy)
        if res_reglas:
            rep.log(f"   reglas re-aplicadas: {res_reglas.get('resumen') if isinstance(res_reglas, dict) else res_reglas}"[:300])
    except Exception as e:  # noqa: BLE001  (una regla rota no tumba la tarea)
        rep.log(f"   aviso: no se pudieron re-aplicar las reglas ({e})")
    plan, notas = _preparar(plan, analisis, cuest, proy)
    err0, _ = validar_todo(plan, analisis, cuest, proy.carpeta)
    plan, cambios = reparar_plan(plan, analisis)
    errores, avisos = validar_todo(plan, analisis, cuest, proy.carpeta)
    info = {"errores_iniciales": err0, "reparaciones": cambios, "notas": notas, "reintento_claude": False,
            "errores": errores, "avisos": avisos, "valido_a_la_primera": not err0}
    for c in cambios:
        rep.log(f"   reparado: {c}")
    if errores and permitir_reintento:
        rep.log(f"   {len(errores)} error(es) tras reparar; se piden correcciones a Claude (1 reintento)")
        for e in errores[:10]:
            rep.log(f"     - {e}")
        instr = ("Corrige estos errores de validación del plan cambiando lo mínimo (mantén estilo, ritmo y "
                 "duración total):\n- " + "\n- ".join(errores[:25]))
        if chat:
            from videostudio.chat import Chat
            corregido, cer = Chat(proy).corregir_plan(plan, errores, modelo=modelo)
            d = {"plan": corregido, "patch": None, "cerebro": {"llamadas": [cer], "via": "sesion"}}
        else:
            d = ajustar_plan(plan, instr, SCHEMA, modelo=modelo, devolver_detalle=True, esfuerzo="low")
        for c in _llamadas_de_ajuste(d["cerebro"]):
            rep.llamada("corrección", c)
        plan, notas2 = _preparar(d["plan"], analisis, cuest, proy)
        plan, cambios2 = reparar_plan(plan, analisis)
        errores, avisos = validar_todo(plan, analisis, cuest, proy.carpeta)
        info.update(reintento_claude=True, patch_correccion=d["patch"], cerebro_correccion=d["cerebro"],
                    errores=errores, avisos=avisos, reparaciones=cambios + cambios2)
    if errores:
        rep.terminar("validar", f"{len(errores)} error(es): {errores[0]}", estado="error")
        raise ValueError("El plan no pasó la validación:\n- " + "\n- ".join(errores[:15]))
    rep.terminar("validar", ("válido a la primera" if info["valido_a_la_primera"] else
                             f"válido tras {len(info['reparaciones'])} reparación(es)"
                             + (" y 1 corrección de Claude" if info["reintento_claude"] else ""))
                 + (f" · {len(avisos)} aviso(s)" if avisos else ""))
    return plan, info


def generar_plan(proy: Proyecto, rep: Reporte, modelo: str | None = None, mosaicos: bool = False,
                 chat: bool = False) -> dict:
    """chat=True: el plan se pide en la MISMA conversación del proyecto (videostudio.chat), que ya conoce la
    entrevista; si no, una llamada suelta con el cuestionario (CLI del pipeline)."""
    from videostudio.brain import generar_plan as _gen
    analisis = proy.analisis()
    if analisis is None:
        raise ValueError("Primero hay que analizar los medios")
    cuest = proy.cuestionario_para_claude()
    rep.empezar("plan", f"modelo {modelo or os.environ.get('DEVEYES_MODELO', 'sonnet')}"
                + (" · en la conversación" if chat else ""))
    rep.progreso("plan", 0.1, "esperando a Claude (suele tardar 1-3 min)")
    if chat:
        from videostudio.chat import Chat
        plan = Chat(proy).generar_plan(cuest, analisis, SCHEMA, modelo=modelo)
    else:
        plan = _gen(cuest, analisis, SCHEMA, modelo=modelo, adjuntar_mosaicos=mosaicos)
    cer = plan.pop("_cerebro", {})
    avisos_cerebro = plan.pop("_avisos", [])
    rep.llamada("plan", cer)
    if not chat:   # la sesión del chat ya lo guardó (chat/conversacion.py); la llamada suelta, aquí
        from .recuperar import guardar_crudo
        guardar_crudo(proy, "generar", plan, cerebro=cer, chat=False, avisos_cerebro=avisos_cerebro)
    return _generar_despues_ia(proy, rep, plan, analisis, cuest, cer, avisos_cerebro, modelo=modelo, chat=chat)


def _generar_despues_ia(proy: Proyecto, rep: Reporte, plan: dict, analisis: dict, cuest: dict, cer: dict,
                        avisos_cerebro: list, modelo: str | None = None, chat: bool = False,
                        permitir_reintento: bool = True, resumen: str = "plan inicial") -> dict:
    """Todo lo determinista que sigue al plan de la IA (gusto, validación, versión). Se usa también al retomar sin
    IA (permitir_reintento=False: no vuelve a llamar a Claude)."""
    rep.terminar("plan", f"{sum(1 for _ in plan.get('timeline', []))} grupos, {len(plan.get('overlays', []))} overlays")
    # "gusto" determinista (apertura/cierre con logo, marca de agua, tamaños, reparto de fuentes): sin tokens
    plan, _ = _preparar(plan, analisis, cuest, proy)
    plan, cambios_gusto = aplicar_gusto(plan, analisis, cuest, carpeta=proy.carpeta)
    # sin pista (o si la pidió original): música compuesta a la medida de los cortes YA recortados por el gusto
    if poner_musica_original(plan, proy, cuest, rep):
        cambios_gusto = list(cambios_gusto) + ["música original a la medida de los cortes"]
    for c in cambios_gusto:
        rep.log(f"   gusto: {c}")
    plan, val = _validar_y_corregir(proy, plan, rep, analisis, cuest, modelo=modelo, chat=chat,
                                    permitir_reintento=permitir_reintento)
    val["gusto"] = cambios_gusto
    info = proy.guardar_version(plan, "generar", resumen=resumen, cerebro=cer,
                                avisos_cerebro=avisos_cerebro, validacion=val)
    _actualizar_linea(plan, proy)
    rep.log(f"   plan guardado como versión {info['n']}")
    from .recuperar import actualizar_crudo
    actualizar_crudo(proy, fase="render", version=info["n"])
    if chat and proy.medios("video") and not (cuest.get("solo_guion") or cuest.get("guion")) and not usa_metraje(plan):
        from videostudio.chat import Chat
        Chat(proy).agregar("ia", "Ojo: armé el video SIN usar el que subiste, porque al revisarlo me pareció que no servía "
                           "(por ejemplo, pantalla vacía). Si sí lo quieres, dímelo y lo uso.",
                           opciones=["Úsalo de todos modos", "Así está bien"])
    if chat:
        from videostudio.chat import registrar_evento
        rep_txt = "; ".join(map(str, val.get("reparaciones") or []))[:300]
        registrar_evento(proy, "render", f"Plan guardado como versión {info['n']}; desde ahora ia/plan.json tiene la "
                         "versión actual. La app añadió sola: " + ("; ".join(map(str, cambios_gusto[:8])) or "nada")
                         + (f"; reparaciones: {rep_txt}" if rep_txt else ""), oculto=True)
    return {"plan": plan, "version": info, "cerebro": cer, "validacion": val}


def ajustar_desde_chat(proy: Proyecto, instruccion: str, rep: Reporte, resumen: str = "",
                       modelo: str | None = None) -> dict:
    """El ajuste ya lo hizo Claude en la conversación (editó ia/plan.json): aquí solo se valida (con corrección en
    la misma conversación si hace falta) y se guarda la versión."""
    from videostudio.chat import Chat
    plan0 = proy.plan()
    if not plan0:
        raise ValueError("No hay plan para ajustar")
    analisis = proy.analisis() or {}
    cuest = proy.cuestionario_para_claude()
    rep.empezar("ajuste", instruccion[:80])
    plan = Chat(proy).leer_plan_ia_valido(modelo=modelo)
    from .recuperar import guardar_crudo
    guardar_crudo(proy, "ajustar", plan, instruccion=instruccion, resumen=resumen, chat=True)
    patch = None
    try:
        import jsonpatch  # type: ignore
        from videostudio.brain.planificador import sin_comentarios
        patch = jsonpatch.make_patch(sin_comentarios(plan0), plan).patch
    except Exception:
        pass
    rep.terminar("ajuste", resumen or "cambio hecho en la conversación")
    return _ajuste_despues_ia(proy, rep, plan, analisis, cuest, instruccion, resumen, patch, {"via": "chat"},
                              modelo=modelo, chat=True)


def _ajuste_despues_ia(proy: Proyecto, rep: Reporte, plan: dict, analisis: dict, cuest: dict, instruccion: str,
                       resumen: str, patch, cerebro: dict, modelo: str | None = None, chat: bool = False,
                       permitir_reintento: bool = True) -> dict:
    poner_musica_original(plan, proy, cuest, rep, rehacer=True)   # si cambiaron los cortes, la música los sigue
    nuevo, val = _validar_y_corregir(proy, plan, rep, analisis, cuest, modelo=modelo, chat=chat,
                                     permitir_reintento=permitir_reintento)
    info = proy.guardar_version(nuevo, "ajuste", instruccion=instruccion, resumen=resumen, patch=patch,
                                cerebro=cerebro, validacion=val)
    _actualizar_linea(nuevo, proy)
    rep.log(f"   ajuste guardado como versión {info['n']}")
    from .recuperar import actualizar_crudo
    actualizar_crudo(proy, fase="render", version=info["n"])
    return {"plan": nuevo, "version": info, "patch": patch, "resumen": resumen, "validacion": val}


def ajustar(proy: Proyecto, instruccion: str, rep: Reporte, modelo: str | None = None) -> dict:
    from videostudio.brain import ajustar_plan
    plan = proy.plan()
    if not plan:
        raise ValueError("No hay plan para ajustar")
    analisis = proy.analisis() or {}
    cuest = proy.cuestionario_para_claude()
    rep.empezar("ajuste", instruccion[:80])
    # esfuerzo: Ajustes > «Esfuerzo en ajustes» ($DEVEYES_ESFUERZO_AJUSTE, defecto low); lo resuelve ajustar_plan
    d = ajustar_plan(plan, instruccion, SCHEMA, modelo=modelo, devolver_detalle=True, esfuerzo=None)
    for c in _llamadas_de_ajuste(d["cerebro"]):
        rep.llamada("ajuste", c)
    rep.terminar("ajuste", d.get("resumen", ""))
    if not d["patch"]:
        raise ValueError(f"Claude no cambió nada: {d.get('resumen', '')}")
    from .recuperar import guardar_crudo
    guardar_crudo(proy, "ajustar", d["plan"], instruccion=instruccion, resumen=d.get("resumen", ""),
                  patch=d["patch"], cerebro=d["cerebro"], chat=False)
    return _ajuste_despues_ia(proy, rep, d["plan"], analisis, cuest, instruccion, d.get("resumen", ""), d["patch"],
                              d["cerebro"], modelo=modelo)


def retomar_sin_ia(proy: Proyecto, tarea: str, rep: Reporte) -> dict:
    """Retoma una tarea «recuperable» con el plan de la IA ya guardado (ia/recuperable.json): NO llama a Claude."""
    from .recuperar import exigir_crudo
    d = exigir_crudo(proy, tarea)
    rep.log(f"   retomando «{tarea}» con el plan de la IA guardado el {d.get('fecha')} (sin volver a llamar a la IA)")
    if d.get("fase") == "render" and proy.plan():
        rep.empezar("validar", "la versión ya estaba guardada")
        rep.terminar("validar", f"versión {d.get('version')} ya guardada")
        return {"plan": proy.plan(), "version": {"n": d.get("version")}, "retomado": True}
    analisis = proy.analisis() or {}
    cuest = proy.cuestionario_para_claude()
    plan = d.get("plan")
    if isinstance(plan, str):
        import json
        try:
            plan = json.loads(plan)
        except ValueError as e:
            raise ValueError("El plan guardado de la IA no es JSON válido; usa «Intentar de nuevo» para pedirlo "
                             "otra vez.") from e
    if tarea == "generar":
        from .recuperar import completar_plan_ia
        try:
            plan = completar_plan_ia(plan, analisis, cuest, SCHEMA)
        except Exception as e:  # noqa: BLE001  (la validación de abajo dirá qué falta, con reparaciones)
            rep.log(f"   aviso al completar el plan guardado: {e}")
            from .normalizar import normalizar_plan
            plan = normalizar_plan(plan, analisis)[0]
        avisos = plan.pop("_avisos", [])
        res = _generar_despues_ia(proy, rep, plan, analisis, cuest, d.get("cerebro") or {}, avisos,
                                  chat=bool(d.get("chat")), permitir_reintento=False,
                                  resumen="plan inicial (retomado sin volver a llamar a la IA)")
    else:
        res = _ajuste_despues_ia(proy, rep, plan, analisis, cuest, d.get("instruccion") or "",
                                 ((d.get("resumen") or "") + " (retomado sin IA)").strip(), d.get("patch"),
                                 d.get("cerebro") or {"via": "recuperado"}, chat=bool(d.get("chat")),
                                 permitir_reintento=False)
    res["retomado"] = True
    return res


def validar(proy: Proyecto) -> dict:
    plan, analisis = proy.plan(), proy.analisis() or {}
    if not plan:
        raise ValueError("No hay plan")
    errores, avisos = validar_todo(plan, analisis, proy.cuestionario_para_claude(), proy.carpeta)
    return {"ok": not errores, "errores": errores, "avisos": avisos}


def render(proy: Proyecto, rep: Reporte, preview: bool = True, forzar: bool = False, calidad: str | None = None,
           plataforma: str | None = None) -> dict:
    from videostudio.engine.render import render as _render
    pid = "preview" if preview else "final"
    if not os.path.isfile(proy.ruta("plan.json")):
        raise ValueError("No hay plan para renderizar")
    rep.empezar(pid)
    pesos = {"ingesta": (0.0, 0.05), "tomas": (0.05, 0.55), "union": (0.55, 0.65), "audio": (0.65, 0.7),
             "png": (0.7, 0.72), "final": (0.72, 1.0)}

    def prog(etapa, f):
        a, b = pesos.get(etapa, (0, 1))
        rep.progreso(pid, a + (b - a) * f, f"{etapa} {int(f * 100)}%")
    info = _render(proy.ruta("plan.json"), proy.salida(preview), preview=preview, forzar=forzar,
                   log=lambda m: rep.log("   " + m), progreso=prog, calidad=calidad, plataforma=plataforma)
    _escribir_revision(proy, info)   # cajas, caras y audio para el crítico (ia/revision/)
    if not preview:
        info["qa"] = revisar_salida(proy, rep, proy.salida(False))
    rep.terminar(pid, f"{info['resolucion']} · {info['bytes'] / 1e6:.1f} MB · {info['tiempos_s']['total']} s"
                 + (" · revisión: " + ("lista" if info["qa"]["ok"] else "con problemas") if info.get("qa") else ""))
    return info


def tipo_qa(cuest: dict | None) -> str | None:
    """El tipo con el que se revisa un video (engine.qa.TIPOS): la promo de app que es teaser se revisa como teaser
    (máx. 15 s y gancho obligatorio); los demás con su tipo_video."""
    c = cuest or {}
    tipo = c.get("tipo_video")
    if tipo == "app":
        from .gusto import es_teaser
        if es_teaser(c):
            return "teaser"
    return tipo


def revisar_salida(proy: Proyecto, rep: Reporte | None, ruta: str) -> dict | None:
    """Revisión automática del MP4 terminado (engine/qa.py, docs/calidad.md): escribe salidas/<nombre>.qa.json y la
    hoja de contacto en ia/revision/. Devuelve {ok, resumen, hoja, problemas} o None; nunca tumba el render."""
    try:
        from videostudio.engine import qa
        r = qa.revisar(ruta, proy.carpeta, tipo=tipo_qa(proy.cuestionario()))
        out = {"ok": r["ok"], "resumen": qa.resumen_texto(r), "hoja": r.get("hoja_rel"), "problemas": r["problemas"]}
        if rep is not None:
            for linea in out["resumen"].splitlines():
                rep.log("   " + linea)
        return out
    except Exception as e:  # noqa: BLE001
        if rep is not None:
            rep.log(f"   aviso: no se pudo revisar la salida ({e})")
        return None


def render_lote(proy: Proyecto, rep: Reporte, trabajos: list, calidad: str | None = None) -> list:
    """Cola de render del motor (engine/lote.py): varios formatos/plataformas del plan actual de un jalón.
    El avance de cada trabajo queda en estado.json["lote"]: [{trabajo, estado, pct, salida, error}]."""
    from videostudio.engine.lote import renderizar_lote
    if not os.path.isfile(proy.ruta("plan.json")):
        raise ValueError("No hay plan para renderizar")
    if not trabajos:
        raise ValueError("La cola está vacía: elige al menos un formato o plataforma")
    rep.empezar("lote", f"{len(trabajos)} versión(es)")
    rep.d["lote"] = [{"trabajo": t, "estado": "en_cola", "pct": 0.0} for t in trabajos]
    pesos = {"ingesta": (0.0, 0.05), "tomas": (0.05, 0.55), "union": (0.55, 0.65), "audio": (0.65, 0.7),
             "png": (0.7, 0.72), "final": (0.72, 1.0)}

    def prog(i, n, etapa, f):
        a, b = pesos.get(etapa, (0, 1))
        x = a + (b - a) * float(f or 0)
        for k, fila in enumerate(rep.d["lote"]):
            if k < i and fila["estado"] != "error":
                fila.update(estado="listo", pct=1.0)
        rep.d["lote"][i].update(estado="renderizando", pct=round(x, 3), etapa=etapa)
        rep.progreso("lote", (i + x) / n, f"versión {i + 1}/{n}: {etapa} {int(float(f or 0) * 100)}%")
    res = renderizar_lote(proy.ruta("plan.json"), trabajos, proy.ruta("salidas"), calidad=calidad,
                          log=lambda m: rep.log("   " + m), progreso=prog)
    for k, fila in enumerate(res):
        rep.d["lote"][k].update(estado="listo" if fila["ok"] else "error", pct=1.0 if fila["ok"] else 0.0,
                                salida=fila["salida"], error=fila["error"], calidad=fila["calidad"],
                                segundos=fila.get("segundos"))
    ok = sum(1 for f in res if f["ok"])
    rep.terminar("lote", f"{ok}/{len(res)} versión(es) listas", estado="ok" if ok == len(res) else "error")
    if ok < len(res):
        raise ValueError("No se pudieron renderizar todas las versiones:\n- " + "\n- ".join(
            f"{os.path.basename(f['salida'])}: {f['error']}" for f in res if not f["ok"]))
    return [{k: v for k, v in f.items() if k != "info"} for f in res]


# ====================================================================== tareas compuestas
def _recuperable(proy: Proyecto, tarea: str, inicio: str) -> bool:
    """¿El plan de la IA de ESTA tarea quedó guardado (se puede retomar sin volver a llamarla)?"""
    if tarea not in ("generar", "ajustar"):
        return False
    from .recuperar import leer_crudo
    d = leer_crudo(proy, tarea)
    if not d:
        return False
    f = str(d.get("fecha") or "")
    try:
        return f[:19] >= str(inicio or "")[:19].replace(" ", "T") or not inicio
    except TypeError:
        return True


def ejecutar(proy: Proyecto, tarea: str, log=print, **kw) -> dict:
    """Ejecuta una tarea completa con su Reporte. tarea: generar | ajustar | preview | final | analizar | lote |
    programa (kw: url, opciones; captura del programa + análisis).

    desde_guardado=True (solo generar/ajustar): retoma con el plan de la IA guardado en ia/recuperable.json, sin
    volver a llamar a Claude (botón «Reintentar sin volver a llamar a la IA»).
    Si falla, estado.json lleva: error (mensaje amigable en español), error_tecnico, error_id (también en
    errores.jsonl), recuperable (bool) y traza."""
    from .errores import TareaRecuperable, mensaje_amigable, registrar_error
    desde_guardado = bool(kw.get("desde_guardado")) and tarea in ("generar", "ajustar")
    if desde_guardado:
        pasos = ["validar", "preview"]
    else:
        # generar (contrato §4.7): análisis (con ingesta) → palabras (F) → director (+ Taller) → plan → validar →
        # vista previa → vueltas del crítico (P) → usuario. ajustar NO pasa por el crítico (R104: solo lo pedido)
        pasos = {"generar": ["analisis", "palabras", "director", "plan", "validar", "preview", "critico"],
                 "ajustar": ["ajuste", "validar", "preview"],
                 "preview": ["preview"], "final": ["final"], "analizar": ["analisis"], "lote": ["lote"],
                 "programa": ["captura", "analisis"], "crear": ["crear"]}[tarea]
    rep = Reporte(proy, tarea, pasos, log)
    if desde_guardado:
        rep.d["retomada_sin_ia"] = True
    res = {}
    try:
        if desde_guardado:
            res = retomar_sin_ia(proy, tarea, rep)
            res["render"] = render(proy, rep, preview=True)
        elif tarea == "generar":
            an = analizar(proy, rep)
            palabras(proy, rep, an)
            director(proy, rep, an, proy.cuestionario_para_claude(), chat=bool(kw.get("chat")),
                     modelo=kw.get("modelo"))
            res = generar_plan(proy, rep, modelo=kw.get("modelo"), mosaicos=kw.get("mosaicos", False),
                               chat=bool(kw.get("chat")))
            res["render"] = render(proy, rep, preview=True)
            res["critico"] = vueltas_critico(proy, rep)
            if res["critico"] is None:
                _saltar(rep, "critico", "apagado o no disponible")
        elif tarea == "ajustar":
            if kw.get("desde_chat"):
                res = ajustar_desde_chat(proy, kw["instruccion"], rep, resumen=kw.get("resumen", ""),
                                         modelo=kw.get("modelo"))
            else:
                res = ajustar(proy, kw["instruccion"], rep, modelo=kw.get("modelo"))
            res["render"] = render(proy, rep, preview=True)
        elif tarea == "preview":
            res["render"] = render(proy, rep, preview=True, forzar=kw.get("forzar", False))
        elif tarea == "final":
            res["render"] = render(proy, rep, preview=False, forzar=kw.get("forzar", False),
                                   calidad=kw.get("calidad"), plataforma=kw.get("plataforma"))
        elif tarea == "lote":
            res["lote"] = render_lote(proy, rep, kw.get("trabajos") or [], calidad=kw.get("calidad"))
        elif tarea == "analizar":
            analizar(proy, rep, usar_cache=not kw.get("sin_cache"))
        elif tarea == "programa":
            res["programa"] = capturar_programa(proy, rep, kw["url"], kw.get("opciones"))
        elif tarea == "crear":
            res["crear"] = crear_elemento(proy, rep, kw["pedido"])
        if tarea in ("generar", "ajustar"):
            from .recuperar import borrar_crudo
            borrar_crudo(proy)
        rep.cerrar(True)
    except Exception as e:  # el mensaje queda en estado.json para la interfaz
        cancelado = type(e).__name__ in ("TareaCancelada", "Cancelado") or "Cancelado por el usuario" in str(e)
        recup = not cancelado and (isinstance(e, TareaRecuperable) or _recuperable(proy, tarea, rep.d.get("inicio")))
        paso = next((p["id"] for p in rep.d["pasos"] if p["estado"] == "en_curso"), None)
        amigable = mensaje_amigable(e)
        if recup and not isinstance(e, TareaRecuperable):
            amigable = ("La IA ya terminó su parte y su trabajo quedó guardado, pero falló un paso de la app: "
                        + amigable + " Usa «Reintentar sin volver a llamar a la IA» (no gasta tokens).")
        reg = {"id": None} if cancelado else registrar_error(e, proyecto=proy.id, tarea=tarea, paso=paso,
                                                               extra={"recuperable": recup})
        rep.log(f"ERROR: {e}")
        rep.d["traza"] = traceback.format_exc()[-3000:]
        rep.d.update(error_tecnico=f"{type(e).__name__}: {e}"[:2000], error_id=reg["id"], recuperable=recup,
                     cancelado=cancelado)
        rep.cerrar(False, amigable)
        raise
    res["llamadas"] = rep.d["llamadas"]
    res["pasos"] = rep.d["pasos"]
    return res
