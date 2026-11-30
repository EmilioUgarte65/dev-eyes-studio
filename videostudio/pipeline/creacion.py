# -*- coding: utf-8 -*-
"""Taller de creación cableado al pipeline (contrato-2 §4.3 y §4.7): el pedido que viene del chat (acción «crear»,
alias «crear_efecto») o del paso director se convierte en un borrador del Taller, el autor lo programa, se valida,
se prueba, se critica y, si pasa, se promueve a la biblioteca personal (`usr.<id>@x.y.z`).

    from videostudio.pipeline import creacion
    pedido = creacion.pedido_de(proy, {"pedido": "una gráfica de barras que crecen…", "tipo": "grafico"}, "usuario")
    r = creacion.crear(proy, pedido, rep)          # {"ok", "ref", "puntaje", "rondas", "costo_usd", "uso", ...}
    creacion.evento_creado(r)                      # «Elemento creado usr.x@1.0.0 (puntaje 8.1). Úsalo así: …»

Seguridad (§4.4): el pedido lo escribe el cerebro (≤ 800 caracteres, sin ligas, código ni rutas:
`brain.planificador.problemas_pedido`); la marca va como colores hex validados. Nada de páginas capturadas,
transcripciones ni eventos entra al pedido.
"""
from __future__ import annotations

import os
import re

MAX_PARALELO = 2


class PedidoInvalido(ValueError):
    """El pedido no puede ir al Taller (ligas, código, rutas, muy corto o largo): el motivo va en español."""


def _slug(txt: str) -> str:
    from videostudio.brain.planificador import _slug as s
    return s(txt)


def marca_de(proy) -> dict:
    """{"colores": {nombre: #RRGGBB}, "tipografia"?} del kit del proyecto (o del perfil), solo valores válidos."""
    k = None
    try:
        from videostudio.marca import kit_actual, kit_proyecto
        k = kit_proyecto(proy.carpeta) or kit_actual()
    except Exception:  # noqa: BLE001  (sin kit: el autor usa la paleta TV de los ejemplos)
        k = None
    k = k or {}
    cols = {}
    for nombre, v in (k.get("colores") or {}).items():
        if isinstance(v, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", v.strip()) and re.fullmatch(r"[a-z_]{1,24}", nombre):
            cols[nombre] = v.strip().upper()
    out = {"colores": dict(list(cols.items())[:8])}
    tip = (k.get("tipografias") or {}).get("titulos") if isinstance(k.get("tipografias"), dict) else None
    if isinstance(tip, str):
        tip = os.path.basename(tip.strip())
        if re.fullmatch(r"[A-Za-z0-9 _.-]{2,60}", tip or ""):
            out["tipografia"] = tip
    return out


def _salida(proy) -> list[int]:
    plan = proy.plan() or {}
    p = plan.get("proyecto") or {}
    try:
        w, h = int(p.get("ancho") or 0), int(p.get("alto") or 0)
    except (TypeError, ValueError):
        w = h = 0
    if not (64 <= w <= 4096 and 64 <= h <= 4096):
        c = proy.cuestionario() or {}
        fmt = str(c.get("formato") or c.get("relacion") or "9:16")
        w, h = (1920, 1080) if fmt in ("16:9", "horizontal") else (1080, 1080) if fmt == "1:1" else (1080, 1920)
    return [w, h]


def pedido_de(proy, d: dict, origen: str) -> dict:
    """Pedido `deveyes-pedido/1` desde la acción del chat (`crear` o el alias `crear_efecto`) o una necesidad del
    director. Lanza PedidoInvalido con el motivo en español."""
    from videostudio.brain.planificador import TIPOS_ELEMENTO, problemas_pedido
    d = dict(d or {})
    if "descripcion" in d and "pedido" not in d:          # alias crear_efecto: {"descripcion", "tipo", "ref"}
        if d.get("tipo") not in ("efecto", "transicion"):
            d["tipo"] = "efecto"
        desc = str(d.pop("descripcion") or "").strip()
        pref = "Transición de video: " if d["tipo"] == "transicion" else "Efecto de video: "
        d["pedido"] = desc if len(desc) >= 20 else pref + desc
    texto = str(d.get("pedido") or "").strip()
    malos = problemas_pedido(texto)
    if malos:
        raise PedidoInvalido("; ".join(malos))
    tipo = d.get("tipo") if d.get("tipo") in TIPOS_ELEMENTO else "grafico"
    pid = str(d.get("id") or "").strip().lower()
    if not re.fullmatch(r"[a-z][a-z0-9_]{1,32}", pid):
        pid = _slug(" ".join(texto.split()[:5]))[:32].rstrip("_") or "elemento"
    pedido = {"id": pid, "tipo": tipo, "pedido": texto, "origen": origen, "salida": _salida(proy),
              "marca": marca_de(proy), "rondas_max": 3}
    ps = [p for p in (d.get("params_esperados") or []) if isinstance(p, dict) and p.get("id")][:12]
    if ps:
        pedido["params_esperados"] = [{"id": str(p["id"]), "tipo": str(p.get("tipo") or "num")} for p in ps]
    try:
        dur = float(d.get("dur_sugerida") or d.get("dur") or 0)
        if dur > 0:
            pedido["dur_sugerida"] = round(max(0.1, min(30.0, dur)), 3)
    except (TypeError, ValueError):
        pass
    if d.get("plano") in ("fondo", "detras_persona", "delante", "texto", "post"):
        pedido["plano"] = d["plano"]
    if isinstance(d.get("ref"), str) and d["ref"].startswith("usr."):
        pedido["variante_de"] = d["ref"]
    return pedido


def _id_libre(proy, pid: str) -> str:
    """Un id que no choque con otro borrador del proyecto ni con un elemento personal ya instalado."""
    from videostudio.taller.borrador import dir_borrador
    base, n = pid[:36], 1
    while True:
        cand = base if n == 1 else f"{base}_{n}"
        ocupado = os.path.isdir(dir_borrador(proy.carpeta, cand))
        if not ocupado:
            try:
                from videostudio import taller
                ocupado = bool(taller.huella(f"usr.{cand}"))
            except Exception:  # noqa: BLE001
                ocupado = False
        if not ocupado:
            return cand
        n += 1


def crear(proy, pedido: dict, rep=None, *, llamar=None, criticar=None, llamar_critico=None, etapa: str = "crear",
          peso: tuple[float, float] = (0.0, 1.0)) -> dict:
    """Borrador → autor (≤ 3 rondas: validar, probar, criticar) → promover. Nunca lanza por culpa del elemento:
    {"ok", "ref", "puntaje", "rondas", "decision", "costo_usd", "uso", "errores", "avisos", "id", "pedido"}."""
    from videostudio import taller
    p = dict(pedido)
    p["id"] = _id_libre(proy, p["id"])
    try:
        eid = taller.crear_borrador(proy.carpeta, p)
    except Exception as e:  # noqa: BLE001  (PedidoError u otro: el motivo al usuario)
        return {"ok": False, "ref": None, "puntaje": None, "errores": [str(e)[:300]], "id": p["id"], "pedido": p,
                "costo_usd": 0.0, "uso": {}}
    a, b = peso

    def prog(f, et=""):
        if rep is not None:
            rep.progreso(etapa, a + (b - a) * min(0.99, float(f or 0)), f"{eid}: {et}"[:80] if et else eid)
    modelo = os.environ.get("DEVEYES_TALLER_MODELO") or os.environ.get("DEVEYES_MODELO") or None
    r = taller.autor(proy.carpeta, eid, progreso=prog, llamar=llamar, criticar=criticar, llamar_critico=llamar_critico,
                     modelo=modelo)
    r = dict(r or {})
    r.setdefault("ok", False)
    r["id"], r["pedido"] = eid, p
    if rep is not None:
        if r.get("uso") or r.get("costo_usd"):
            rep.llamada(f"Taller {eid}", {"uso": r.get("uso") or {}, "modelo": r.get("modelo"),
                                         "costo_usd": r.get("costo_usd"), "intentos": r.get("rondas")})
        rep.log(f"   Taller {eid}: " + (f"creado {r.get('ref')} (puntaje {_pt(r)})" if r["ok"] else
                                         "no pasó: " + "; ".join(map(str, (r.get("errores") or [])[:2]))[:200]))
    return r


def _pt(r: dict) -> str:
    v = r.get("puntaje")
    return f"{float(v):.1f}" if isinstance(v, (int, float)) else "—"


def ejemplo_uso(r: dict) -> str:
    """Fragmento JSON para usar el elemento creado en el plan (según su tipo)."""
    ref = r.get("ref") or ""
    p = r.get("pedido") or {}
    tipo = p.get("tipo")
    ps = {x["id"]: "…" for x in p.get("params_esperados") or [] if isinstance(x, dict) and x.get("id")}
    if tipo == "transicion":
        return '"transicion": {"tipo": "%s", "dur": 0.4}' % ref
    if tipo == "sonido":
        return '"graficos": [{"elemento": "...", "sonido": "%s"}] o en "audio_pro.sfx"' % ref
    import json
    it = {"id": p.get("id", "x"), "elemento": ref, "plano": p.get("plano") or "delante",
          "t_in": 0.0, "dur": p.get("dur_sugerida") or 3.0}
    if ps:
        it["params"] = ps
    return json.dumps(it, ensure_ascii=False)


def evento_creado(r: dict) -> str:
    """Texto del [Eventos] que recibe el cerebro al terminar (contrato §4.7)."""
    if r.get("ok") and r.get("ref"):
        return (f"Elemento creado {r['ref']} (puntaje {_pt(r)}). Úsalo así en \"graficos\": {ejemplo_uso(r)}. "
                "Sus parámetros de dato (textos, cifras) los pones tú en \"params\".")
    err = "; ".join(map(str, (r.get("errores") or [])[:2])) or str(r.get("decision") or "no pasó la crítica")
    return f"No se pudo crear «{r.get('id')}»: {err[:300]}. Usa algo de la Biblioteca o propón otra forma."


def crear_necesidades(proy, lista: list[dict], rep=None, *, llamar=None, criticar=None, llamar_critico=None,
                      max_crear: int = 4, paralelo: int = MAX_PARALELO) -> list[dict]:
    """Paso director: crea con el Taller cada necesidad con «crear» (máx. 4, 2 a la vez, ≤ 3 rondas cada una) y
    le pone `resultado: {ref, ok, puntaje, motivo?, params?}`. Devuelve la lista (la guarda quien llama)."""
    from videostudio.engine.procesos import Ejecutor
    pend = [n for n in lista if isinstance(n, dict) and isinstance(n.get("crear"), dict)
            and not (n.get("resultado") or {}).get("ok")][:max_crear]
    if not pend:
        return lista
    if rep is not None:
        rep.empezar("crear", f"{len(pend)} elemento(s) nuevo(s) con el Taller")
    hechos = [0]

    def uno(k, n):
        c = dict(n["crear"])
        try:
            ped = pedido_de(proy, {**c, "tipo": c.get("tipo") or n.get("tipo")}, "director")
        except PedidoInvalido as e:
            return n, {"ok": False, "ref": None, "puntaje": None, "errores": [str(e)]}
        r = crear(proy, ped, rep, llamar=llamar, criticar=criticar, llamar_critico=llamar_critico,
                  peso=(k / len(pend), (k + 1) / len(pend)))
        hechos[0] += 1
        return n, r
    with Ejecutor(max_workers=max(1, min(paralelo, len(pend)))) as ex:
        futs = [ex.submit(uno, k, n) for k, n in enumerate(pend)]
        for f in futs:
            n, r = f.result()
            res = {"ref": r.get("ref"), "ok": bool(r.get("ok")), "puntaje": r.get("puntaje")}
            if not r.get("ok"):
                res["motivo"] = "; ".join(map(str, (r.get("errores") or [])[:2]))[:200] or str(r.get("decision"))
            if r.get("pedido", {}).get("params_esperados"):
                res["params"] = r["pedido"]["params_esperados"]
            if r.get("costo_usd") is not None:
                res["costo_usd"] = r.get("costo_usd")
            n["resultado"] = res
    if rep is not None:
        ok = sum(1 for n in pend if (n.get("resultado") or {}).get("ok"))
        rep.terminar("crear", f"{ok}/{len(pend)} elemento(s) creados")
    return lista
