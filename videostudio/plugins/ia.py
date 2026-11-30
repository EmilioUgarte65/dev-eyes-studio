# -*- coding: utf-8 -*-
"""Crear plugins con IA -> quedan en CÓDIGO (se usan sin IA para siempre).

    r = crear("transición donde la imagen se rompe como vidrio")          # borrador + vista previa
    pl = aceptar(r["borrador"])                                          # a la biblioteca personal
    r = variante("usr.vidrio@1.0.0", "que los pedazos caigan más lento")  # nueva versión del mismo id

Flujo: prompt corto (formato del manifest + ejemplo mínimo) -> Claude (brain.cli_claude.ejecutar_claude) ->
validación (sandbox + compilación) -> vista previa en el clip de muestra; si algo falla, UN reintento pasándole
el error. Los tokens de cada creación quedan en el manifest (`creado_con_ia`) y en <perfil>/plugins_ia.jsonl."""
from __future__ import annotations

import datetime as _dt
import json
import os
import re
import shutil
import uuid

from .manifest import PluginError, normalizar, validar_manifest

ESQUEMA = {"type": "object", "required": ["manifest", "codigo"],
           "properties": {"manifest": {"type": "object", "required": ["id", "nombre", "tipo", "motor", "descripcion"]},
                          "codigo": {"type": "string", "minLength": 20}}}

SISTEMA = ("Programas plugins de efectos de video para Dev-eyes Studio. Respondes SOLO con JSON válido, sin texto "
           "antes ni después y sin bloques de código.")

FORMATO = """Devuelve {"manifest":{...},"codigo":"..."}.
manifest: {"id":"usr.<snake>","version":"1.0.0","nombre":"<es>","categoria":"<es>","tipo":"efecto|transicion|generador","motor":"glsl|ffmpeg|js","descripcion":"<es, 1 frase>","autor":"IA","licencia":"propia","duracion_sugerida":0.6,"parametros":[{"id":"fuerza","nombre":"Fuerza","tipo":"num","min":0,"max":1,"defecto":0.5}]}
tipos de parámetro: num,int,bool,color(#RRGGBB),enum(+opciones),vec2. Máx 4 parámetros; todos se declaran en el código.
MOTORES (prefiere glsl):
- glsl transicion = formato gl-transitions (GLSL ES 1.0): define vec4 transition(vec2 uv); usa getFromColor(uv), getToColor(uv), progress (0..1), ratio (ancho/alto). Parámetro = `uniform float fuerza; // = 0.5` (color -> uniform vec3; enum/int -> int).
- glsl efecto: define vec4 efecto(vec2 uv); usa getColor(uv), tiempo (s), progress (0..1 de la ventana), golpe (1 en cada beat y decae), resolucion (px), ratio. uniforms igual.
- ffmpeg efecto: cadena de filtros ffmpeg (eq,hue,colorbalance,colorchannelmixer,curves,geq,lutrgb,rgbashift,chromashift,gblur,boxblur,noise,vignette,lenscorrection,pixelize,posterize,split,blend,overlay,tblend,lagfun,drawbox,crop,scale,pad,rotate) con {param}; {golpe}/{progreso} son expresiones en t (en geq usa {param_T},{golpe_T}); {W},{H}; etiquetas internas [a]; sin archivos, sin drawtext.
- js generador: function dibujar(ctx,t,p,info){} sobre canvas 2D transparente (overlay); p=parámetros; info={W,H,dur,progreso,golpe,escala}; sin DOM, red ni eval.
uv con origen abajo-izquierda. Sin texturas extra, sin #include, sin bucles de más de 64 pasos. Ejemplo mínimo (glsl efecto):
uniform float fuerza; // = 0.5
vec4 efecto(vec2 uv){ vec4 c=getColor(uv); return vec4(mix(c.rgb,1.0-c.rgb,fuerza*golpe),1.0); }"""


def _dir_trabajo(sub: str) -> str:
    from videostudio.perfiles import carpeta_perfil
    base = os.environ.get("DEVEYES_PLUGINS_BORRADORES") or os.path.join(carpeta_perfil(), "plugins_borradores")
    d = os.path.join(base, sub) if sub else base
    os.makedirs(d, exist_ok=True)
    return d


def _log(evento: dict) -> None:
    try:
        from videostudio.perfiles import carpeta_perfil
        with open(os.path.join(carpeta_perfil(), "plugins_ia.jsonl"), "a", encoding="utf-8") as fh:
            fh.write(json.dumps(evento, ensure_ascii=False) + "\n")
    except OSError:
        pass


def _sumar(a: dict, b: dict) -> dict:
    return {k: (a.get(k, 0) or 0) + (b.get(k, 0) or 0) for k in set(a) | set(b)}


def _id_libre(pid: str) -> str:
    from .biblioteca import versiones
    pid = re.sub(r"[^a-z0-9_.-]", "_", (pid or "usr.plugin").lower())
    if not pid.startswith("usr."):
        pid = "usr." + pid.split(".")[-1]
    pid = pid[:60]
    base, k = pid, 2
    while versiones(pid):
        pid = f"{base}_{k}"
        k += 1
    return pid


def _llamar(prompt: str, llamar=None) -> dict:
    if llamar is not None:           # inyección para pruebas
        return llamar(prompt)
    from videostudio.brain.cli_claude import ejecutar_claude
    return ejecutar_claude(prompt, schema=ESQUEMA, sistema=SISTEMA, etiqueta="plugin_ia", reintentos_json=1,
                           timeout=240)


def _preparar(dato: dict, forzar: dict) -> tuple[dict, str]:
    if not isinstance(dato, dict) or not isinstance(dato.get("manifest"), dict):
        raise PluginError("la respuesta no trae manifest")
    m = dict(dato["manifest"])
    m.update(forzar)
    m.setdefault("formato", "defx/1")
    m.setdefault("version", "1.0.0")
    m.setdefault("autor", "IA (Claude)")
    m.setdefault("licencia", "propia")
    codigo = dato.get("codigo") or ""
    errs = validar_manifest(m)
    if errs:
        raise PluginError("manifest inválido: " + "; ".join(errs))
    return normalizar(m), codigo


def _probar(m: dict, codigo: str, carpeta: str) -> dict:
    from . import motores
    from .prueba import miniatura, render_muestra
    motores.compilar_prueba(m, codigo)
    out = os.path.join(carpeta, "preview.mp4")
    info = render_muestra(m, codigo, out, dur=2.0 if m["tipo"] != "transicion" else None)
    miniatura(out, info["medio"], os.path.join(carpeta, "miniatura.png"))
    return info


def _generar(prompt: str, forzar: dict, etiqueta: str, llamar=None) -> dict:
    """Llama a la IA, valida y prueba; un reintento con el error. Devuelve el borrador."""
    bid = _dt.datetime.now().strftime("%Y%m%d_%H%M%S_") + uuid.uuid4().hex[:6]
    carpeta = _dir_trabajo(bid)
    uso, costo, intentos, modelo, errores = {}, 0.0, 0, None, []
    dato, m, codigo, info = None, None, None, None
    p = prompt
    for intento in (1, 2):
        r = _llamar(p, llamar)
        intentos += 1
        uso = _sumar(uso, r.get("uso") or {})
        costo += float(r.get("costo_usd") or 0)
        modelo = r.get("modelo") or modelo
        dato = r.get("json")
        try:
            m, codigo = _preparar(dato, forzar)
            info = _probar(m, codigo, carpeta)
            break
        except PluginError as e:
            errores.append(str(e)[:600])
            if intento == 2:
                break
            p = ("El plugin que devolviste falló al compilar o renderizar:\n" + str(e)[:900]
                 + "\n\nTu respuesta anterior:\n" + json.dumps(dato, ensure_ascii=False)[:12000]
                 + "\n\nCorrígelo y devuelve el JSON completo {\"manifest\",\"codigo\"}.")
    ok = info is not None
    registro = {"fecha": _dt.datetime.now().isoformat(timespec="seconds"), "pedido": etiqueta, "modelo": modelo,
                "tokens": uso, "tokens_total": sum(v for v in uso.values() if isinstance(v, (int, float))),
                "costo_usd": round(costo, 5), "intentos": intentos, "ok": ok, "errores": errores}
    if m is not None:
        m["creado_con_ia"] = {k: registro[k] for k in ("fecha", "pedido", "modelo", "tokens", "tokens_total",
                                                          "costo_usd", "intentos")}
        with open(os.path.join(carpeta, "manifest.json"), "w", encoding="utf-8") as fh:
            json.dump(m, fh, ensure_ascii=False, indent=2)
        with open(os.path.join(carpeta, m["codigo"]), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(codigo or "")
    _log({**registro, "borrador": bid, "id": m and m.get("id")})
    try:
        from videostudio import estilo
        estilo.registrar("plugin_creado" if ok else "plugin_fallido",
                         {"id": m and m.get("id"), "tipo": m and m.get("tipo"), "pedido": etiqueta})
    except Exception:
        pass
    return {"ok": ok, "borrador": bid, "carpeta": carpeta, "manifest": m, "codigo": codigo,
            "preview": os.path.join(carpeta, "preview.mp4") if ok else None, "uso": registro, "errores": errores}


def crear(descripcion: str, tipo: str | None = None, llamar=None) -> dict:
    """Crea un plugin desde una descripción en lenguaje natural. `tipo`: efecto|transicion|generador (opcional)."""
    if not descripcion or len(descripcion) > 800:
        raise PluginError("describe el efecto en 1-800 caracteres")
    pista = f" (tipo: {tipo})" if tipo else ""
    prompt = f"{FORMATO}\n\nPedido{pista}: {descripcion.strip()}"
    try:
        from videostudio import estilo
        pref = estilo.resumen_para_ia(corto=True)
        if pref:
            prompt += f"\nEstilo del usuario (orientativo): {pref}"
    except Exception:
        pass
    r = _generar(prompt, {}, descripcion, llamar)
    if r["manifest"] and r["ok"]:
        nuevo = _id_libre(r["manifest"]["id"])
        if nuevo != r["manifest"]["id"]:
            _renombrar(r, nuevo)
    return r


def variante(ref: str, instruccion: str, como_nuevo: bool = False, llamar=None) -> dict:
    """Ajusta un plugin existente con una instrucción. Por defecto: nueva VERSIÓN del mismo id (las viejas siguen
    intactas); con como_nuevo=True, un id nuevo."""
    from .biblioteca import cargar, siguiente_version
    pl = cargar(ref)
    base = {k: v for k, v in pl.manifest.items() if k not in ("sha256", "creado_con_ia", "codigo", "formato")}
    prompt = (f"{FORMATO}\n\nPlugin actual:\n" + json.dumps({"manifest": base, "codigo": pl.codigo},
                                                           ensure_ascii=False)
              + f"\n\nAjuste pedido: {instruccion.strip()}\nDevuelve el plugin completo con el ajuste.")
    forzar = {"tipo": pl.tipo}
    if not como_nuevo:
        forzar.update({"id": pl.id, "version": siguiente_version(pl.id)})
    r = _generar(prompt, forzar, f"variante de {pl.ref}: {instruccion}", llamar)
    if como_nuevo and r["manifest"] and r["ok"]:
        _renombrar(r, _id_libre(r["manifest"]["id"]))
    return r


def _renombrar(r: dict, nuevo: str) -> None:
    r["manifest"]["id"] = nuevo
    with open(os.path.join(r["carpeta"], "manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(r["manifest"], fh, ensure_ascii=False, indent=2)


def borrador(bid: str) -> dict:
    from .manifest import leer_carpeta
    if not re.fullmatch(r"[0-9_a-f]{10,40}", bid):
        raise PluginError("borrador inválido")
    carpeta = os.path.join(_dir_trabajo(""), bid)
    m, codigo = leer_carpeta(carpeta)
    return {"borrador": bid, "carpeta": carpeta, "manifest": m, "codigo": codigo}


def aceptar(bid: str, origen: str = "personal", manifest: dict | None = None, codigo: str | None = None):
    """Guarda el borrador (opcionalmente editado) en la biblioteca. Desde aquí se usa SIN IA."""
    from .biblioteca import guardar
    b = borrador(bid)
    m = manifest or b["manifest"]
    if manifest and "creado_con_ia" in b["manifest"]:
        m = {**manifest, "creado_con_ia": b["manifest"]["creado_con_ia"]}
    extras = {}
    for f in ("preview.mp4", "miniatura.png"):
        fp = os.path.join(b["carpeta"], f)
        if os.path.isfile(fp) and manifest is None and codigo is None:
            with open(fp, "rb") as fh:
                extras[f] = fh.read()
    pl = guardar(m, codigo if codigo is not None else b["codigo"], origen, extras=extras, probar=not extras)
    shutil.rmtree(b["carpeta"], ignore_errors=True)
    try:
        from videostudio import estilo
        estilo.registrar("plugin_aceptado", {"id": pl.id, "ref": pl.ref, "tipo": pl.tipo})
    except Exception:
        pass
    return pl


def descartar(bid: str) -> None:
    b = borrador(bid)
    shutil.rmtree(b["carpeta"], ignore_errors=True)
    try:
        from videostudio import estilo
        estilo.registrar("plugin_descartado", {"id": b["manifest"].get("id")})
    except Exception:
        pass
