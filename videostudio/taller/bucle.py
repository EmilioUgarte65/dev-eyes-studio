# -*- coding: utf-8 -*-
"""Bucle del autor del Taller: autor (sesión Claude aparte) → validar → probar → criticar → informe → otra ronda
(la MISMA sesión, reanudada) hasta `rondas` (≤ 3) → promover si puntaje ≥ 7.5 y sin problemas graves.

    r = autor("proyectos/X", "glitch_arcoiris")                       # Claude real (brain.sesion_claude)
    r = autor("proyectos/X", "glitch_arcoiris", llamar=autor_falso)   # pruebas: el autor falso escribe archivos
    r["ok"], r["ref"], r["puntaje"], r["rondas"], r["informe"]

`llamar(mensaje, *, carpeta, ronda, sistema, session_id, nueva) -> dict | None` reemplaza a Claude (devuelve
opcionalmente {"texto", "uso", "costo_usd", "modelo"}). `criticar(carpeta, prueba) -> dict` reemplaza al crítico;
sin él se usa `videostudio.critico.revisar_elemento` (P) y, si no está o no puntúa, el puntaje por medidas.
La sesión real: `turno_sesion(..., cwd=<carpeta del elemento>, herramientas=Read,Write,Edit,Grep)` con
`--restricted` (solo esa carpeta), prompt de sistema `brain/prompts/taller.md` (K2) o el de respaldo del paquete."""
from __future__ import annotations

import datetime as _dt
import json
import os
import uuid

from .borrador import dir_borrador, guardar_estado, leer_estado, leer_pedido
from .tipos import ARCHIVO

PUNTAJE_MIN = 7.5
RONDAS_MAX = 3
RAIZ_VS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROMPT_K2 = os.path.join(RAIZ_VS, "brain", "prompts", "taller.md")
PROMPT_RESPALDO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "prompts", "autor_base.md")


def prompt_sistema() -> str:
    for p in (PROMPT_K2, PROMPT_RESPALDO):
        if os.path.isfile(p):
            with open(p, encoding="utf-8") as fh:
                return fh.read()
    return "Eres el autor de un elemento de video. Lee pedido.json y contrato.md y escribe manifest.json y el código."


def _sumar(a: dict, b: dict) -> dict:
    return {k: (a.get(k, 0) or 0) + (b.get(k, 0) or 0) for k in set(a) | set(b)
            if isinstance(a.get(k, 0) or 0, (int, float)) and isinstance(b.get(k, 0) or 0, (int, float))}


def _resumen_informe(inf: dict) -> str:
    """Resumen corto del informe para el mensaje de la siguiente ronda (lo completo está en informe.json)."""
    L = [f"Ronda {inf['ronda']}: decisión {inf['decision']}."]
    if inf.get("errores"):
        L.append("ERRORES (arréglalos primero):")
        L += [f"- {e}" for e in inf["errores"][:10]]
    med = inf.get("medidas") or {}
    if med:
        claves = ("ms_cuadro_p95", "ms_extra_vs_identidad", "parpadeo", "respuesta_golpe", "cambio_vs_entrada",
                  "recorte_pct", "nan_pct", "fuera_zona_segura_pct", "sobre_caras_pct", "halo", "alfa_max",
                  "inicio_vs_A", "fin_vs_B", "pico_dbfs", "rms_dbfs", "dur")
        L.append("Medidas: " + ", ".join(f"{k}={med[k]}" for k in claves if med.get(k) is not None))
    cr = inf.get("critica") or {}
    if cr.get("puntaje") is not None:
        L.append(f"Puntaje: {cr['puntaje']} (mínimo {PUNTAJE_MIN}; fuente: {cr.get('fuente', 'critico')}).")
    probs = sorted(cr.get("problemas") or [], key=lambda p: {"grave": 0, "media": 1, "leve": 2}.get(
        p.get("gravedad"), 3))
    if probs:
        L.append("Problemas (de más a menos grave):")
        for p in probs[:10]:
            sug = p.get("sugerencia") or p.get("detalle") or ""
            L.append(f"- [{p.get('gravedad', '?')}] {p.get('tipo', p.get('criterio', ''))}: {sug}"[:300])
    if inf.get("tira"):
        L.append(f"Mira la tira: {os.path.basename(inf['tira'])} (Read).")
    return "\n".join(L)


def mensaje_ronda(ronda: int, rondas: int, pedido: dict, previo: dict | None) -> str:
    cod = ARCHIVO.get(pedido.get("motor") or "", "el archivo de código del tipo")
    if ronda == 1 or previo is None:
        return (f"Ronda 1 de {rondas}. Crea el elemento del pedido en ESTA carpeta (solo aquí). Lee pedido.json, "
                f"contrato.md y ejemplos/ antes de escribir. Entrega manifest.json y {cod}.\n\n"
                "pedido.json:\n" + json.dumps(pedido, ensure_ascii=False, indent=1))
    return (f"Ronda {ronda} de {rondas}. La prueba y la crítica de tu entrega están en informe.json. Corrige el "
            f"elemento en los mismos archivos (manifest.json y {cod}).\n\n" + _resumen_informe(previo))


def _turno_real(mensaje: str, *, carpeta: str, ronda: int, sistema: str, session_id: str, nueva: bool,
                estado: dict, modelo=None, esfuerzo=None, timeout: float = 900.0) -> dict:
    from videostudio.brain.sesion_claude import SesionPerdida, candado, turno_sesion
    kw = dict(cwd=carpeta, sistema=sistema, modelo=modelo or os.environ.get("DEVEYES_TALLER_MODELO") or None,
              esfuerzo=esfuerzo or os.environ.get("DEVEYES_TALLER_ESFUERZO") or None,
              herramientas=["Read", "Write", "Edit", "Grep"], timeout=timeout,
              etiqueta=f"taller:{os.path.basename(carpeta)}:r{ronda}")
    with candado(carpeta):
        try:
            return turno_sesion(mensaje, session_id=session_id, nueva=nueva,
                                costo_previo=float(estado.get("costo_sesion") or 0.0), **kw)
        except SesionPerdida:
            # la sesión guardada se perdió: una nueva con el pedido y el último informe
            nuevo = str(uuid.uuid4())
            estado["session_id"] = nuevo
            estado["costo_sesion"] = 0.0
            pedido = estado.get("pedido") or {}
            previo = (estado.get("informes") or [None])[-1]
            msg = mensaje_ronda(1, RONDAS_MAX, pedido, None)
            if previo:
                msg += "\n\nYa hay una entrega en la carpeta; este fue su informe:\n" + _resumen_informe(previo)
            return turno_sesion(msg, session_id=nuevo, nueva=True, costo_previo=0.0, **kw)


def _criticar(carpeta: str, prueba: dict, criticar=None, llamar_critico=None) -> tuple[dict, list[str]]:
    """Crítica del elemento → (critica, avisos). Tolera el stub de P (puntaje None) usando las medidas."""
    from .prueba import puntaje_tecnico
    avisos = []
    c = None
    try:
        if criticar is not None:
            c = criticar(carpeta, prueba)
        else:
            from videostudio.critico import revisar_elemento
            c = revisar_elemento(carpeta, prueba, llamar=llamar_critico)
    except ImportError:
        avisos.append("crítico (P) no instalado: puntaje por medidas")
    except Exception as e:  # noqa: BLE001  (si el crítico falla, el elemento se juzga por medidas)
        avisos.append(f"el crítico falló ({type(e).__name__}: {str(e)[:160]}): puntaje por medidas")
        c = None
    tec = puntaje_tecnico(prueba)
    if not isinstance(c, dict) or not isinstance(c.get("puntaje"), (int, float)):
        if c is not None and not avisos:
            avisos.append("el crítico no dio puntaje: puntaje por medidas")
        return tec, avisos
    out = {"puntaje": float(c["puntaje"]), "criterios": c.get("criterios") or {}, "fuente": c.get("fuente", "critico"),
           "problemas": list(c.get("problemas") or [])}
    vistos = {(p.get("tipo"), p.get("detalle")) for p in out["problemas"]}
    for p in tec["problemas"]:              # las medidas graves siempre cuentan, aunque el crítico no las vea
        if (p.get("tipo"), p.get("detalle")) not in vistos:
            out["problemas"].append(p)
    for k in ("modelo", "tokens", "costo_usd"):
        if k in c:
            out[k] = c[k]
    out["puntaje_medidas"] = tec["puntaje"]
    return out, avisos


def _escribir_json(ruta: str, d) -> None:
    tmp = ruta + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, ruta)


def autor(carpeta_proyecto: str, id: str, *, rondas: int = 3, llamar=None, progreso=None, criticar=None,
          llamar_critico=None, modelo=None, esfuerzo=None, timeout: float = 900.0, promover_auto: bool = True,
          origen: str = "personal", dur_prueba: float = 2.0, prueba_kw: dict | None = None) -> dict:
    """Bucle completo. → {"ok", "ref", "puntaje", "rondas", "decision", "informe", "informes", "carpeta",
    "uso", "costo_usd", "avisos", "errores"}. No lanza por culpa del elemento (todo queda en el informe)."""
    from .biblioteca import TallerError, promover
    from .prueba import probar
    from .validar import validar
    carpeta = dir_borrador(carpeta_proyecto, id)
    if not os.path.isdir(carpeta):
        raise TallerError(f"no existe el borrador {id} (usa crear_borrador)")
    pedido = leer_pedido(carpeta)
    if not pedido:
        raise TallerError(f"el borrador {id} no tiene un pedido válido")
    estado = leer_estado(carpeta) or {"pedido": pedido, "informes": [], "uso": {}, "costo_usd": 0.0}
    if (estado.get("promovido") or {}).get("ref"):
        ref = estado["promovido"]["ref"]
        inf = (estado.get("informes") or [{}])[-1]
        return {"ok": True, "ref": ref, "puntaje": (inf.get("critica") or {}).get("puntaje"), "rondas": 0,
                "decision": "promover", "informe": inf, "informes": estado.get("informes") or [], "carpeta": carpeta,
                "uso": estado.get("uso") or {}, "costo_usd": estado.get("costo_usd") or 0.0, "avisos": ["ya promovido"],
                "errores": []}
    rondas = max(1, min(int(rondas), int(pedido.get("rondas_max") or RONDAS_MAX), RONDAS_MAX))
    sistema = prompt_sistema()
    estado.setdefault("session_id", None)
    if not estado.get("session_id"):
        estado["session_id"] = str(uuid.uuid4())
        estado["sesion_creada"] = False
    avisos, previo, ref = [], None, None
    ya = len(estado.get("informes") or [])
    if ya:
        previo = estado["informes"][-1]

    def avisar(etapa: str, fr: float):
        if progreso:
            try:
                progreso(fr, etapa)
            except Exception:  # noqa: BLE001  (la interfaz nunca tumba el bucle)
                pass

    inf = previo
    restantes = max(0, rondas - ya)          # el tope de rondas es por elemento (≤ 3), también al reanudar
    for r in range(ya + 1, rondas + 1):
        base = (r - ya - 1) / max(1, restantes)
        avisar(f"ronda {r}: autor", base)
        msg = mensaje_ronda(r if previo else 1, rondas, pedido, previo)
        nueva = not estado.get("sesion_creada")
        try:
            if llamar is not None:
                res = llamar(msg, carpeta=carpeta, ronda=r, sistema=sistema, session_id=estado["session_id"],
                             nueva=nueva) or {}
            else:
                res = _turno_real(msg, carpeta=carpeta, ronda=r, sistema=sistema, session_id=estado["session_id"],
                                  nueva=nueva, estado=estado, modelo=modelo, esfuerzo=esfuerzo, timeout=timeout)
        except Exception as e:  # noqa: BLE001  (Claude caído: se informa y se corta el bucle)
            avisos.append(f"el autor falló en la ronda {r}: {type(e).__name__}: {str(e)[:300]}")
            break
        estado["sesion_creada"] = True
        estado["uso"] = _sumar(estado.get("uso") or {}, res.get("uso") or {})
        estado["costo_usd"] = round(float(estado.get("costo_usd") or 0) + float(res.get("costo_usd") or 0), 6)
        if res.get("costo_sesion") is not None:
            estado["costo_sesion"] = float(res["costo_sesion"])
        if res.get("modelo"):
            estado["modelo"] = res["modelo"]
        resumen = _resumen_autor(res.get("texto") or "")
        paso = 1.0 / max(1, restantes)
        avisar(f"ronda {r}: validar", base + 0.45 * paso)
        errores = validar(carpeta)
        prueba, critica = None, None
        if not errores:
            avisar(f"ronda {r}: probar", base + 0.55 * paso)
            prueba = probar(carpeta, dur=dur_prueba, ronda=r, **(prueba_kw or {}))
            errores = list(prueba.get("errores") or [])
            if prueba.get("ok"):
                avisar(f"ronda {r}: criticar", base + 0.8 * paso)
                critica, av = _criticar(carpeta, prueba, criticar, llamar_critico)
                avisos += av
        graves = [p for p in (critica or {}).get("problemas", []) if p.get("gravedad") == "grave"]
        pj = (critica or {}).get("puntaje")
        if critica and isinstance(pj, (int, float)) and pj >= PUNTAJE_MIN and not graves and not errores:
            decision = "promover"
        else:
            decision = "iterar" if r < rondas else "rechazar"
        inf = {"formato": "deveyes-informe-taller/1", "ronda": r, "valido": not errores, "errores": errores,
               "medidas": (prueba or {}).get("medidas") or {}, "critica": critica,
               "tira": (prueba or {}).get("tira"), "decision": decision,
               "fecha": _dt.datetime.now().isoformat(timespec="seconds"), "resumen_autor": resumen,
               "segundos_prueba": (prueba or {}).get("segundos")}
        estado.setdefault("informes", []).append(inf)
        guardar_estado(carpeta, estado)
        _escribir_json(os.path.join(carpeta, "informe.json"), inf)
        _escribir_json(os.path.join(carpeta, f"informe_r{r}.json"), inf)
        if decision == "promover":
            if promover_auto:
                avisar(f"ronda {r}: promover", base + 0.95 * paso)
                try:
                    ref = promover(carpeta, origen, informe=inf)
                except TallerError as e:
                    avisos.append(str(e))
                    inf["decision"] = "rechazar"
            break
        previo = inf
    estado = leer_estado(carpeta) or estado
    avisar("listo", 1.0)
    return {"ok": bool(ref) or (not promover_auto and bool(inf) and inf.get("decision") == "promover"),
            "ref": ref, "puntaje": ((inf or {}).get("critica") or {}).get("puntaje"),
            "rondas": len(estado.get("informes") or []), "decision": (inf or {}).get("decision"), "informe": inf,
            "informes": estado.get("informes") or [], "carpeta": carpeta, "uso": estado.get("uso") or {},
            "costo_usd": estado.get("costo_usd") or 0.0, "avisos": avisos,
            "errores": (inf or {}).get("errores") or ([] if inf else ["el autor no entregó nada"])}


def _resumen_autor(texto: str) -> str:
    """La última línea JSON {"listo", "archivos", "resumen"} que pide brain/prompts/taller.md (o el texto corto)."""
    for linea in reversed((texto or "").strip().splitlines()):
        linea = linea.strip().strip("`")
        if linea.startswith("{") and linea.endswith("}"):
            try:
                d = json.loads(linea)
                return str(d.get("resumen") or "")[:300]
            except ValueError:
                continue
    return (texto or "").strip()[:300]
