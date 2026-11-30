# -*- coding: utf-8 -*-
"""Crítica visual con Claude: una llamada suelta con la lámina (referencias + hoja + momentos) adjunta para `Read`,
las reglas G del usuario, la rúbrica, los chequeos que fallaron y un resumen del plan. ≤ 6k tokens por vuelta.

    from videostudio.critico import visual
    r = visual.criticar(ctx, chequeos, "ia/revision/ronda_1/critica.jpg", llamar=None)
    r["puntaje"], r["criterios"], r["problemas"], r["tokens"]

`llamar(prompt, adjuntos, schema, **kw)` permite inyectar un falso en pruebas; debe devolver lo mismo que
`brain.cli_claude.ejecutar_claude` ({"json", "uso", "modelo", "costo_usd", ...}) o directamente el JSON.
Sin `llamar`, se usa el proveedor de la tarea «critico» (Claude Code por defecto) SOLO si `ia_permitida()`: dentro de
`python -m unittest` no se gastan tokens salvo con DEVEYES_PRUEBAS_PESADAS=1; DEVEYES_CRITICO_IA=0 lo apaga siempre.
"""
from __future__ import annotations

import json
import os
import re
import sys

DIR = os.path.dirname(os.path.abspath(__file__))
DIR_PROMPTS = os.path.join(os.path.dirname(DIR), "brain", "prompts")
RAIZ = os.path.dirname(os.path.dirname(DIR))
FEEDBACK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "rubricas", "reglas_usuario.md")
SISTEMA = ("Eres el crítico de video de Dev-eyes Studio, un director de arte exigente. Respondes SOLO con JSON "
           "válido, sin texto antes ni después.")
# reglas G que se ven en la imagen (las de voz/música las cubren los chequeos de audio)
REGLAS_VISUALES = ("R1", "R3", "R6", "R7", "R9", "R22", "R29", "R30", "R31", "R40", "R63", "R65", "R66", "R68",
                   "R70", "R73")
MAX_CHARS_PLAN = 1200
SCHEMA = {
    "type": "object", "required": ["criterios", "problemas"],
    "properties": {
        "criterios": {"type": "object", "additionalProperties": {"type": "number", "minimum": 0, "maximum": 10}},
        "problemas": {"type": "array", "maxItems": 8, "items": {
            "type": "object", "required": ["tipo", "gravedad", "sugerencia"],
            "properties": {"t": {}, "tipo": {"type": "string"}, "gravedad": {"enum": ["grave", "media", "leve"]},
                           "sugerencia": {"type": "string"}, "parche": {"type": "array"}}}},
        "resumen": {"type": "string"}}}


def ia_permitida() -> bool:
    """¿Se puede llamar a Claude de verdad? No en pruebas unitarias (sin tokens) salvo DEVEYES_PRUEBAS_PESADAS=1."""
    if os.environ.get("DEVEYES_CRITICO_IA", "1") == "0":
        return False
    en_unittest = "unittest" in (sys.argv[0] if sys.argv else "") or any("unittest" in a for a in sys.argv[:3])
    return not en_unittest or os.environ.get("DEVEYES_PRUEBAS_PESADAS") == "1"


def leer_prompt(nombre: str) -> str:
    with open(os.path.join(DIR_PROMPTS, f"{nombre}.md"), encoding="utf-8") as fh:
        return fh.read().strip()


def leer_rubrica(nombre: str) -> dict:
    with open(os.path.join(DIR, "rubricas", f"{nombre}.json"), encoding="utf-8") as fh:
        return json.load(fh)


_cache_reglas: dict = {}


def reglas_g(ids=REGLAS_VISUALES, ruta: str = FEEDBACK) -> str:
    """Las reglas G del usuario (critico/rubricas/reglas_usuario.md), una por línea y sin las citas."""
    clave = (ruta, tuple(ids))
    if clave in _cache_reglas:
        return _cache_reglas[clave]
    try:
        with open(ruta, encoding="utf-8") as fh:
            texto = fh.read()
    except OSError:
        return ""
    reglas = {}
    for m in re.finditer(r"^- \*\*(R\d+) \[([^\]]+)\]\*\*(.*)$", texto, re.M):
        rid, etiqueta, cuerpo = m.group(1), m.group(2), m.group(3)
        if "G" not in etiqueta or "REVERTIDA" in cuerpo:
            continue
        cuerpo = re.split(r" — «| — \(|\(S[,)]", cuerpo)[0]
        cuerpo = re.sub(r"\*\*|\*", "", cuerpo).strip(" .")
        reglas[rid] = cuerpo[:110]
    out = "\n".join(f"- {r}: {reglas[r]}." for r in ids if r in reglas)
    _cache_reglas[clave] = out
    return out


def texto_rubrica(rub: dict, solo_visual: bool = False) -> str:
    return "\n".join(f"- {c['id']} ({c['nombre']}): {c.get('pregunta', '')}" for c in rub["criterios"]
                     if not solo_visual or c.get("visual"))


def puntaje_rubrica(criterios: dict, rub: dict, solo_visual: bool = False) -> float | None:
    """Suma ponderada (0-10) de los criterios calificados; los que faltan no cuentan (se renormaliza)."""
    tot, peso = 0.0, 0.0
    for c in rub["criterios"]:
        if solo_visual and not c.get("visual"):
            continue
        v = criterios.get(c["id"])
        if isinstance(v, (int, float)):
            tot += max(0.0, min(10.0, float(v))) * c["peso"]
            peso += c["peso"]
    return round(tot / peso, 2) if peso else None


def resumen_plan(ctx, max_chars: int = MAX_CHARS_PLAN, medidas: dict | None = None) -> str:
    """Plan compacto para la crítica: formato, lo medido en la imagen, tomas, overlays/gráficos con su ruta, cues y
    conteos. Sin plan (un MP4 de fuera) lo dice: así la IA no cree que «no hay efectos»."""
    p = ctx.plan or {}
    lin = [f"{ctx.W}x{ctx.H} · {ctx.fps:g} fps · dura {ctx.dur_video or ctx.total or 0:.2f} s"
           + (f" · pedido {ctx.duracion_objetivo:g} s" if ctx.duracion_objetivo else " · sin duración pedida")
           + f" · tipo {ctx.tipo or 'no dicho (no supongas que es teaser)'}"]
    e = (medidas or {}).get("energia") or {}
    if e.get("indice") is not None:
        lin.append(f"medido en la imagen: cámara en movimiento {e['camara_frac'] * 100:.0f} % del tiempo, "
                   f"{e['eventos_s']:.2f} golpes/cortes por s, índice de energía {e['indice']:.1f}/10")
    if not p.get("timeline"):
        lin.append("SIN PLAN: video hecho fuera del editor; juzga solo lo que ves y no propongas parches")
        return "\n".join(lin)
    for t in ctx.tomas[:14]:
        tm = _get(p, t["ruta"]) or {}
        extra = " ".join(f"{k}={json.dumps(tm[k], ensure_ascii=False)}" for k in ("zoom", "efectos", "movimiento")
                         if k in tm)
        lin.append(f"{t['ruta']}: {t['t0']:.1f}-{t['t1']:.1f}s {'NEGRO' if t['negro'] else tm.get('fuente', '')}"
                   + (" +cuadro" if tm.get("cuadro") is not None else "") + (f" {extra}" if extra else ""))
    if len(ctx.tomas) > 14:
        lin.append(f"... {len(ctx.tomas) - 14} tomas más")
    for i, o in enumerate(p.get("overlays") or []):
        if not isinstance(o, dict):
            continue
        que = f"«{str(o['texto'])[:28]}»" if "texto" in o else (f"imagen {o.get('imagen')}" if "imagen" in o else
                                                                 next((k for k in o if k in ("escena", "resplandor")), "?"))
        lin.append(f"/overlays/{i}: {o.get('t_in')}-{o.get('t_out')} {que} pos={o.get('pos', 'centro')}"
                   + (f" estilo={o['estilo']}" if o.get("estilo") else "") + (f" anim={o['anim']}" if o.get("anim") else ""))
    for i, g in enumerate(p.get("graficos") or []):
        if isinstance(g, dict):
            cuando = (f"{g.get('t_in')}-{g.get('t_out', g.get('dur'))}" if "t_in" in g else f"cue {g.get('cue')}")
            lin.append(f"/graficos/{i}: {g.get('elemento')} {cuando} plano={g.get('plano', 'delante')} "
                       f"zona={g.get('zona', 'auto')}")
    if ctx.cues:
        lin.append("cues: " + ", ".join(f"{c.get('id')}@{float(c['t']):.2f}({c.get('tipo', '')})" for c in ctx.cues[:12]))
    cuenta = {k: len(p.get(k) or []) for k in ("sfx", "flashes", "efectos")}
    cuenta["luz"] = len((p.get("luz") or {}).get("eventos") or [])
    lin.append("conteos en el plan: " + ", ".join(f"{k}={v}" for k, v in cuenta.items()))
    txt = "\n".join(lin)
    return txt if len(txt) <= max_chars else txt[:max_chars - 20] + "\n... (recortado)"


def _get(doc, ruta):
    try:
        cur = doc
        for x in ruta.lstrip("/").split("/"):
            cur = cur[int(x)] if isinstance(cur, list) else cur[x]
        return cur
    except (KeyError, IndexError, ValueError, TypeError):
        return None


def texto_chequeos(lista: list[dict], max_items: int = 10) -> str:
    malos = [c for c in lista if not c.get("ok")]
    orden = {"grave": 0, "media": 1, "leve": 2}
    malos.sort(key=lambda c: orden.get(c.get("gravedad"), 3))
    if not malos:
        return "- ninguno"
    return "\n".join(f"- [{c['gravedad']}] {c['id']}"
                     + (f" {c['t'][0]:.1f}-{c['t'][1]:.1f}s" if isinstance(c.get("t"), list) and None not in c["t"]
                        else "") + f": {c.get('detalle', '')[:140]}" for c in malos[:max_items])


def construir_prompt(ctx, chequeos: list[dict], rub: dict | None = None, medidas: dict | None = None) -> str:
    rub = rub or leer_rubrica("video")
    return (leer_prompt("critico").replace("{{REGLAS}}", reglas_g()).replace("{{RUBRICA}}", texto_rubrica(rub))
            .replace("{{CHEQUEOS}}", texto_chequeos(chequeos))
            .replace("{{PLAN}}", resumen_plan(ctx, medidas=medidas)))


def llamar_claude(prompt: str, adjuntos: list[str], schema: dict, *, etiqueta: str = "critico_visual",
                  tarea: str = "critico", **kw) -> dict:
    """Llamada real. Con Claude Code (el proveedor por defecto) las imágenes van DENTRO del mensaje
    (`--input-format stream-json`, un solo turno y sin la herramienta Read: ~3-4k tokens en vez de ~11k medidos con
    Read, 9-nov-2026); si eso falla, o si Ajustes eligió otro proveedor, va por `brain.planificador._llamar` con los
    adjuntos para Read."""
    modelo = os.environ.get("DEVEYES_MODELO_CRITICO") or None
    opciones = dict(sistema=SISTEMA, esfuerzo=os.environ.get("DEVEYES_ESFUERZO_CRITICO", "low"), timeout=300,
                    etiqueta=etiqueta)
    opciones.update(kw)
    prov = "claude"
    try:
        from videostudio.brain import proveedores
        prov = proveedores.proveedor_de(tarea)
    except Exception:  # noqa: BLE001
        pass
    if prov == "claude" and os.environ.get("DEVEYES_CRITICO_IMAGEN_EN_LINEA", "1") != "0":
        try:
            return claude_con_imagenes(prompt, adjuntos, schema, modelo, **opciones)
        except Exception as e:  # noqa: BLE001  (CLI viejo o error de formato: se reintenta por la vía clásica)
            from videostudio.brain.cli_claude import ErrorClaude
            if isinstance(e, ErrorClaude) and not isinstance(e, _ErrorFormato):
                raise
    try:
        from videostudio.brain import planificador
        return planificador._llamar(prompt, adjuntos, schema, modelo, tarea, **opciones)
    except AttributeError:
        from videostudio.brain.cli_claude import ejecutar_claude
        return ejecutar_claude(prompt, adjuntos, schema, modelo, **opciones)


class _ErrorFormato(RuntimeError):
    """La vía stream-json no dio una respuesta usable (se cae a la vía clásica)."""


def claude_con_imagenes(prompt: str, imagenes: list[str], schema: dict | None, modelo: str | None = None, *,
                        sistema: str = SISTEMA, esfuerzo: str | None = "low", timeout: float = 300,
                        etiqueta: str = "critico_visual") -> dict:
    """`claude -p --input-format stream-json`: texto + imágenes JPEG/PNG en base64 en un solo mensaje, sin
    herramientas. Devuelve lo mismo que `cli_claude.ejecutar_claude` ({json, texto, modelo, costo_usd, uso,
    duracion_s, intentos}). Proceso registrado en la tarea (se cancela con el render)."""
    import base64
    import datetime as _dt
    import subprocess
    import time
    from videostudio.brain import cli_claude as C
    from videostudio.engine import procesos
    contenido = []
    for ruta in imagenes or []:
        with open(ruta, "rb") as fh:
            datos = base64.b64encode(fh.read()).decode("ascii")
        tipo = "image/png" if ruta.lower().endswith(".png") else "image/jpeg"
        contenido.append({"type": "image", "source": {"type": "base64", "media_type": tipo, "data": datos}})
    contenido.append({"type": "text", "text": prompt})
    msg = json.dumps({"type": "user", "message": {"role": "user", "content": contenido}}, ensure_ascii=False)
    cli = C.localizar_claude()
    modelo = modelo or C.MODELO_POR_DEFECTO
    cmd = [cli, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
           *C.args_sistema(sistema), "--tools", "", "--safe-mode", "--strict-mcp-config",
           "--no-session-persistence", "--permission-prompts", "none", "--model", modelo]
    if esfuerzo:
        cmd += ["--effort", esfuerzo]
    cwd = os.path.join(__import__("tempfile").gettempdir(), "deveyes_claude")
    os.makedirs(cwd, exist_ok=True)
    t0 = time.perf_counter()
    p = procesos.popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=cwd,
                       env=C._entorno(), creationflags=C._NO_WINDOW)
    try:
        out, err = p.communicate(input=(msg + "\n").encode("utf-8"), timeout=timeout)
    except subprocess.TimeoutExpired as e:
        procesos.matar_arbol(p.pid)
        p.communicate()
        raise C.ClaudeTimeout(f"Claude no respondió en {timeout:.0f} s (crítica visual).") from e
    finally:
        procesos.quitar(p)
    dur = round(time.perf_counter() - t0, 2)
    texto_out = out.decode("utf-8", "replace")
    res = None
    for ln in texto_out.splitlines():
        try:
            d = json.loads(ln)
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("type") == "result":
            res = d
    if res is None:
        txt = err.decode("utf-8", "replace") + "\n" + texto_out[-400:]
        clase = C._clasificar(txt)
        if clase:
            raise clase(f"{C._MENSAJES.get(clase, 'Claude Code terminó con error')}\nDetalle: {txt.strip()[:300]}")
        raise _ErrorFormato(f"sin línea de resultado (código {p.returncode}): {txt.strip()[:300]}")
    uso = C._uso(res)
    C._registrar({"ts": _dt.datetime.now().isoformat(timespec="seconds"), "etiqueta": etiqueta, "modelo": modelo,
                  "intento": 1, "costo_usd": res.get("total_cost_usd"), "uso": uso, "duracion_s": dur,
                  "turnos": res.get("num_turns"), "subtipo": res.get("subtype"), "ok": not res.get("is_error"),
                  "via": "stream-json"})
    if res.get("is_error") or res.get("subtype") not in (None, "success"):
        detalle = f"{res.get('result')} {res.get('subtype')}"
        clase = C._clasificar(detalle) or C.ErrorClaude
        raise clase(f"{C._MENSAJES.get(clase, 'Claude devolvió un error')}\nDetalle: {detalle[:300]}")
    texto = res.get("result") or ""
    try:
        dato = C.extraer_json(texto)
    except ValueError as e:   # ya se gastó la llamada: no se repite por la vía cara
        raise C.ClaudeRespuestaInvalida(f"la crítica no trae JSON: {texto[:200]}") from e
    errores = C.errores_schema(dato, schema)
    if errores:
        raise C.ClaudeRespuestaInvalida("el JSON de la crítica no cumple el esquema: " + "; ".join(errores)[:300])
    modelo = next(iter(res.get("modelUsage") or {}), modelo)
    return {"json": dato, "texto": texto, "modelo": modelo, "costo_usd": round(float(res.get("total_cost_usd") or 0), 6),
            "uso": uso, "duracion_s": dur, "intentos": 1, "errores_validacion": [], "via": "stream-json"}


def tokens_de(res: dict) -> dict:
    """Uso de tokens de una respuesta: bruto (todo lo que pasó) y efectivo (caché leída al 10 %, como se cobra)."""
    u = (res or {}).get("uso") or {}
    e, s = int(u.get("entrada") or 0), int(u.get("salida") or 0)
    cl, ce = int(u.get("cache_lectura") or 0), int(u.get("cache_escritura") or 0)
    return {"entrada": e, "salida": s, "cache_lectura": cl, "cache_escritura": ce, "total": e + s + cl + ce,
            "efectivos": int(e + s + ce + 0.1 * cl)}


def criticar(ctx, chequeos: list[dict], lamina: str | None, *, llamar=None, rub: dict | None = None,
             medidas: dict | None = None) -> dict:
    """Crítica visual de la lámina. → {modelo, tokens, puntaje, criterios, problemas, resumen, prompt_chars} o
    {omitido: motivo} si no se puede llamar a la IA."""
    rub = rub or leer_rubrica("video")
    if llamar is None:
        if not ia_permitida():
            return {"omitido": "sin IA (pruebas o DEVEYES_CRITICO_IA=0)"}
        llamar = llamar_claude
    if not lamina or not os.path.isfile(lamina):
        return {"omitido": "no hay lámina"}
    prompt = construir_prompt(ctx, chequeos, rub, medidas)
    try:
        res = llamar(prompt, [lamina], SCHEMA)
    except Exception as e:  # noqa: BLE001  (sin sesión, límite de uso...: la revisión sigue con lo medible)
        return {"omitido": f"la crítica visual falló: {str(e)[:200]}", "error": True}
    dato = res.get("json") if isinstance(res, dict) and "json" in res else res
    if not isinstance(dato, dict):
        return {"omitido": "respuesta sin JSON", "error": True}
    criterios = {k: float(v) for k, v in (dato.get("criterios") or {}).items() if isinstance(v, (int, float))}
    problemas = [p for p in dato.get("problemas") or [] if isinstance(p, dict)][:8]
    for p in problemas:
        if p.get("gravedad") not in ("grave", "media", "leve"):
            p["gravedad"] = "media"
    return {"modelo": res.get("modelo") if isinstance(res, dict) else None, "tokens": tokens_de(res),
            "costo_usd": res.get("costo_usd") if isinstance(res, dict) else None,
            "puntaje": puntaje_rubrica(criterios, rub), "criterios": criterios, "problemas": problemas,
            "resumen": str(dato.get("resumen", ""))[:300], "prompt_chars": len(prompt)}
