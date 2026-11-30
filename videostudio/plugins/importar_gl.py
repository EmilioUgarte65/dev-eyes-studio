# -*- coding: utf-8 -*-
"""Importa transiciones del proyecto abierto gl-transitions (https://gl-transitions.com, licencia MIT) como
plugins GLSL. Solo se importan las que declaran licencia MIT y no usan texturas extra (sampler2D).

    python -m videostudio.plugins importar-gl [RUTA gl-transitions.json | carpeta del paquete npm] [--todas]

Sin ruta, descarga el paquete npm `gl-transitions` (versión fija) del registro público. La atribución (autor,
licencia y enlace) queda en el manifest de cada plugin y la licencia del proyecto en
assets/plugins/_licencias/gl-transitions-LICENSE.txt."""
from __future__ import annotations

import io
import json
import os
import re
import tarfile
import urllib.request

from .biblioteca import INCLUIDA, guardar
from .manifest import PluginError

VERSION_NPM = "1.71.0"
URL_NPM = f"https://registry.npmjs.org/gl-transitions/-/gl-transitions-{VERSION_NPM}.tgz"

# nombre en gl-transitions -> (id, nombre, categoría, descripción)
SELECCION = {
    "crosswarp": ("crosswarp", "Deformación cruzada", "Deformación", "La imagen se estira de lado a lado mientras entra la siguiente."),
    "cube": ("cubo", "Cubo 3D", "3D", "Gira como las caras de un cubo en perspectiva, con reflejo."),
    "directionalwarp": ("barrido_deformado", "Barrido deformado", "Barridos", "Barrido diagonal que deforma el borde."),
    "Dreamy": ("sueno", "Sueño", "Suaves", "Ondulación suave tipo recuerdo o sueño."),
    "DreamyZoom": ("zoom_sueno", "Zoom de sueño", "Zoom", "Zoom con giro y desvanecido suave."),
    "CrossZoom": ("zoom_cruzado", "Zoom cruzado", "Zoom", "Zoom con desenfoque radial hacia el centro (muy dinámico)."),
    "GlitchDisplace": ("glitch_desplazado", "Glitch desplazado", "Glitch", "Desplazamiento digital por bloques."),
    "GlitchMemories": ("glitch_memorias", "Glitch memorias", "Glitch", "Separación RGB y bloques que tiemblan."),
    "pixelize": ("pixelar", "Pixelar", "Retro", "Se pixela hasta cuadros grandes y se despixela en la siguiente."),
    "ripple": ("ondas", "Ondas", "Deformación", "Ondas concéntricas como agua."),
    "Swirl": ("remolino", "Remolino", "Deformación", "La imagen gira en espiral hacia el centro."),
    "WaterDrop": ("gota", "Gota de agua", "Deformación", "Una gota cae y abre ondas hacia la siguiente toma."),
    "burn": ("quemado", "Quemado", "Luz", "Destello cálido que quema la imagen."),
    "circleopen": ("circulo", "Círculo", "Formas", "Círculo que se abre (o cierra) desde el centro."),
    "doorway": ("puerta", "Puerta", "3D", "Se abre como dos puertas en perspectiva."),
    "flyeye": ("ojo_mosca", "Ojo de mosca", "Deformación", "Mosaico de lentes con separación de color."),
    "kaleidoscope": ("caleidoscopio", "Caleidoscopio", "Deformación", "Caleidoscopio giratorio."),
    "morph": ("morph", "Morph", "Suaves", "Una imagen se deforma hacia la otra según sus colores."),
    "perlin": ("ruido_perlin", "Ruido Perlin", "Disolución", "Disolución por manchas de ruido orgánico."),
    "pinwheel": ("molinete", "Molinete", "Formas", "Aspas de molino que giran y revelan."),
    "randomsquares": ("cuadros_azar", "Cuadros al azar", "Retro", "Cuadros que aparecen al azar."),
    "squareswire": ("cuadros_barrido", "Barrido de cuadros", "Retro", "Barrido diagonal por cuadros."),
    "windowslice": ("persiana", "Persiana", "Barridos", "Tiras verticales como una persiana."),
    "wind": ("viento", "Viento", "Barridos", "Barrido irregular como una ráfaga de viento."),
    "ZoomInCircles": ("zoom_circulos", "Zoom en círculos", "Zoom", "Círculos que hacen zoom hacia la siguiente."),
    "hexagonalize": ("hexagonos", "Hexágonos", "Retro", "Se convierte en hexágonos y vuelve."),
    "TVStatic": ("estatica_tv", "Estática de TV", "Glitch", "Corte con estática de televisión."),
    "Overexposure": ("sobreexposicion", "Sobreexposición", "Luz", "Se quema a blanco y aparece la siguiente."),
    "angular": ("reloj", "Reloj", "Barridos", "Barrido angular como las manecillas de un reloj."),
    "heart": ("corazon", "Corazón", "Formas", "Un corazón que se abre desde el centro."),
}
_TIPOS = {"float": "num", "int": "int", "bool": "bool", "vec2": "vec2", "ivec2": "vec2", "vec3": "vec3", "vec4": "vec4"}


def descargar(destino_dir: str) -> str:
    """Descarga el paquete npm y devuelve la ruta a gl-transitions.json."""
    os.makedirs(destino_dir, exist_ok=True)
    with urllib.request.urlopen(URL_NPM, timeout=60) as r:
        datos = r.read()
    with tarfile.open(fileobj=io.BytesIO(datos), mode="r:gz") as t:
        for nombre in ("package/gl-transitions.json", "package/LICENSE"):
            m = t.getmember(nombre)
            with t.extractfile(m) as src, open(os.path.join(destino_dir, os.path.basename(nombre)), "wb") as fh:
                fh.write(src.read())
    return os.path.join(destino_dir, "gl-transitions.json")


def _rango(nombre: str, dv):
    """Rango razonable para el inspector a partir del default."""
    if isinstance(dv, bool) or not isinstance(dv, (int, float)):
        return {}
    if dv == 0:
        return {"min": -1.0, "max": 1.0}
    a = abs(dv)
    return {"min": round(-a * 4 if dv < 0 else 0.0, 4), "max": round(a * 4, 4)}


def a_plugin(t: dict, sel: tuple) -> tuple[dict, str]:
    pid, nombre, cat, desc = sel
    ps = []
    for k, tipo in (t.get("paramsTypes") or {}).items():
        dv = (t.get("defaultParams") or {}).get(k)
        mt = _TIPOS.get(tipo)
        if mt is None:
            raise PluginError(f"tipo {tipo} no soportado")
        p = {"id": k, "nombre": k, "tipo": mt, "defecto": dv}
        if mt == "num":
            p["defecto"] = float(dv)
            p.update(_rango(k, float(dv)))
        elif mt == "int":
            p["defecto"] = int(dv)
            p.update({k2: int(v) for k2, v in _rango(k, int(dv)).items()})
        elif mt.startswith("vec"):
            p["defecto"] = [float(x) for x in dv]
            p["animable"] = False
        ps.append(p)
    autor = re.sub(r"\s*<[^>]*>", "", t.get("author") or "").strip() or "desconocido"
    m = {"formato": "defx/1", "id": f"gl.{pid}", "version": "1.0.0", "nombre": nombre, "categoria": cat,
         "tipo": "transicion", "motor": "glsl", "descripcion": desc, "autor": autor, "licencia": t.get("license"),
         "origen": f"gl-transitions '{t['name']}' (https://gl-transitions.com/editor/{t['name']}), paquete npm "
                   f"gl-transitions@{VERSION_NPM}. Copyright (c) sus autores; licencia MIT.",
         "parametros": ps, "duracion_sugerida": 0.6}
    codigo = f"// {t['name']} de gl-transitions — autor: {autor} — licencia: {t.get('license')}\n" + t["glsl"].strip() + "\n"
    return m, codigo


def importar(ruta_json: str | None = None, destino: str = "incluida", todas: bool = False, probar: bool = True,
             progreso=print) -> dict:
    """Importa la selección (o todas las MIT sin texturas). Devuelve {"ok": [...], "error": {nombre: motivo}}."""
    if ruta_json is None:
        import tempfile
        ruta_json = descargar(os.path.join(tempfile.gettempdir(), "deveyes_gl_transitions"))
    elif os.path.isdir(ruta_json):
        ruta_json = os.path.join(ruta_json, "gl-transitions.json")
    with open(ruta_json, encoding="utf-8") as fh:
        todos = {x["name"]: x for x in json.load(fh)}
    lic = os.path.join(os.path.dirname(ruta_json), "LICENSE")
    if os.path.isfile(lic):
        d = os.path.join(INCLUIDA, "_licencias")
        os.makedirs(d, exist_ok=True)
        with open(lic, encoding="utf-8") as a, open(os.path.join(d, "gl-transitions-LICENSE.txt"), "w", encoding="utf-8") as b:
            b.write(a.read())
    sel = dict(SELECCION)
    if todas:
        for n in todos:
            sel.setdefault(n, (re.sub(r"[^a-z0-9]+", "_", n.lower()).strip("_"), n, "gl-transitions", f"Transición {n} de gl-transitions."))
    ok, err = [], {}
    for nombre, s in sel.items():
        t = todos.get(nombre)
        if not t:
            err[nombre] = "no está en el paquete"
            continue
        if t.get("license") != "MIT":
            err[nombre] = f"licencia {t.get('license')} (solo se importan MIT)"
            continue
        if "sampler2D" in t["glsl"]:
            err[nombre] = "usa texturas extra"
            continue
        try:
            m, codigo = a_plugin(t, s)
            p = guardar(m, codigo, destino, probar=probar)
            ok.append(p.ref)
            if progreso:
                progreso(f"  ok  {p.ref}  ({nombre})")
        except PluginError as e:
            err[nombre] = str(e)[:300]
            if progreso:
                progreso(f"  ERROR {nombre}: {str(e)[:200]}")
    return {"ok": ok, "error": err}
