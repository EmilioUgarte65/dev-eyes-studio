# -*- coding: utf-8 -*-
"""Claude crea fondos y ambientes COMO CÓDIGO (svg por capas, pixel art procedural, shader GLSL o escena 3D con
three.js) desde una descripción. Usa la licencia de Claude Code (brain.cli_claude.ejecutar_claude) con el modelo de
Ajustes (DEVEYES_MODELO_FONDOS o DEVEYES_MODELO). El resultado se valida, se prueba renderizándolo (vista previa) y se
guarda en la biblioteca del perfil: después se reusa sin IA."""
from __future__ import annotations

import json
import os
import tempfile

from . import biblioteca as B
from .validar import FondoError, validar

SISTEMA = ("Eres ilustrador técnico de fondos para videos de videojuegos. Escribes fondos como CÓDIGO determinista "
           "(mismo t = mismo cuadro). Respondes SOLO un objeto JSON válido, sin texto extra ni ```.")

CONTRATOS = {
    "svg": ('"capas": [{"svg": "<svg xmlns=\\"http://www.w3.org/2000/svg\\" viewBox=\\"0 0 {W} {H}\\">…</svg>", '
            '"profundidad": 0..1, "deriva": px/s opcional}] con 3 a 5 capas ordenadas de lejos (0, cielo, opaca) a cerca '
            '(1, primer plano, transparente salvo sus formas). Ilustración plana con degradados (defs/linearGradient), '
            'siluetas y detalles. Prohibido: script, image, use, animate/set, foreignObject, eventos on*, enlaces '
            'externos. Solo url(#id). Nubes con "deriva" pequeña (5-20).'),
    "pixel": ('"codigo": "var CAPAS = 3; function pintar(ctx, t, info) {…}", "res": [{w}, {h}]. pintar se llama por '
              'capa (info.capa 0 = lejos y OPACA, las demás transparentes) sobre un lienzo de info.w × info.h px que '
              'luego se escala sin suavizado: dibuja con ctx.fillRect y colores enteros de una paleta limitada (8-16, '
              'en "paleta"), estilo pixel art 16-bit. Anima sutil con t (nubes que se mueven, estrellas que titilan, '
              'agua, luces). Azar SOLO con info.rand(i, canal) ∈ [0,1) y info.ruido(x, canal) ∈ [-1,1]. Prohibido '
              'Math.random, Date, performance, DOM, red y eval.'),
    "shader": ('"codigo": "vec4 fondo(vec2 uv, float t) {…}" (GLSL ES 1.0; uv 0..1 con y hacia arriba; hay uniform '
               'vec2 u_res; puedes definir funciones auxiliares y constantes antes). Animado y opaco (alfa 1). '
               'Prohibido: #directivas, texturas, main, gl_FragColor.'),
    "3d": ('"codigo": "function construir(T, escena, info) {…}" donde T es three.js r186 y escena un THREE.Scene. '
           'Arma el ambiente con primitivas (PlaneGeometry, BoxGeometry, CylinderGeometry, ConeGeometry, '
           'SphereGeometry, TorusGeometry, MeshStandardMaterial con colores, flatShading), escena.background = new '
           'T.Color(…), escena.fog, luces (HemisphereLight + DirectionalLight con castShadow). Suelo en y = 0; deja '
           'LIBRE la zona x∈[-4,4], z∈[-1,2] (ahí se paran los personajes). Devuelve {camara: {pos: [x,y,z], mira: '
           '[x,y,z], fov}, animar: function (t) {…}} (animar mueve objetos solo en función de t). Azar con '
           'info.rand(i, canal). Prohibido: cargadores, texturas de archivo, Math.random, Date, DOM, red, eval.'),
}

PLANTILLA = """Crea un fondo de tipo "{tipo}" para una escena de video de {W}×{H} px ({orient}).
Descripción del usuario: «{desc}»
Formato de la respuesta (JSON): {{"nombre": "<2-5 palabras en español>", "suelo": <0.55-0.92: fracción de la altura
donde pisan los personajes>, "paleta": ["#hex", …], {contrato}}}
Reglas: que sirva de fondo para personajes (zona central libre, sin texto escrito), bonito y coherente con la
descripción, y ligero (código < 12 000 caracteres)."""

VARIANTE = """Modifica este fondo según la instrucción y devuelve el fondo COMPLETO con el mismo formato JSON.
Instrucción: «{instr}»
Fondo actual: {actual}"""

ESQUEMA = {"type": "object", "required": ["nombre"], "properties": {"nombre": {"type": "string"}}}


def modelo_defecto() -> str:
    return os.environ.get("DEVEYES_MODELO_FONDOS") or os.environ.get("DEVEYES_MODELO") or "sonnet"


def _llamar(prompt: str, llamar=None, modelo: str | None = None) -> dict:
    if llamar is not None:
        return llamar(prompt)
    from videostudio.brain.cli_claude import ejecutar_claude
    return ejecutar_claude(prompt, schema=ESQUEMA, sistema=SISTEMA, modelo=modelo or modelo_defecto(),
                           etiqueta="fondo_ia", reintentos_json=1, timeout=420, esfuerzo="low")


def _sumar(a: dict, b: dict) -> dict:
    return {k: (a or {}).get(k, 0) + (b or {}).get(k, 0) for k in set(a or {}) | set(b or {})}


def vista_previa(f: dict, salida: str, ancho: int = 960, alto: int = 540, t: float = 1.0) -> dict:
    """Renderiza el fondo (con una silueta de referencia en el suelo) y devuelve {archivo, errores}."""
    from ..render import renderizar
    esc = {"formato": "deveyes/escena@1", "ancho": ancho, "alto": alto, "semilla": 3, "actores": [
        {"id": "fondo", "tipo": "fondo_codigo", "x": ancho / 2, "y": alto / 2, "params": {"fondo": f}},
        {"id": "ref", "tipo": "silueta", "x": ancho / 2, "y": alto * f.get("suelo", 0.8), "opacidad": 0.35,
         "params": {"alto": alto * 0.3, "nombre": ""}}]}
    info = renderizar(esc, salida, desde=t, escala=1.0)
    return {"archivo": salida, "errores": info.get("errores") or []}


def _probar_y_guardar(f: dict, meta: dict, uso: dict, llamar=None, reintento=None) -> dict:
    tmp = tempfile.mkdtemp(prefix="deveyes_fondo_")
    vista = os.path.join(tmp, "vista.png")
    errs = []
    try:
        f = validar(f)
        errs = vista_previa(f, vista, *((540, 960) if f.get("alto", 1080) > f.get("ancho", 1920) else (960, 540)))["errores"]
    except FondoError as e:
        errs = [str(e)]
    except Exception as e:  # noqa: BLE001 (sin navegador: se guarda sin vista)
        errs = [] if "navegador" in str(e).lower() else [f"no se pudo renderizar: {e}"]
    if errs and reintento:
        return reintento(errs)
    if errs:
        raise FondoError("; ".join(errs[:3]))
    f.update(meta, uso=uso)
    return B.guardar(f, vista if os.path.isfile(vista) else None)


def _parsear(r: dict) -> dict:
    d = r.get("json")
    if not isinstance(d, dict):
        d = json.loads(r.get("texto") or "{}")
    return d


def crear(descripcion: str, tipo: str = "svg", ancho: int = 1920, alto: int = 1080, modelo: str | None = None,
          llamar=None, reusar: bool = True) -> dict:
    """Crea (o reusa de la biblioteca) un fondo. Devuelve el resumen de la biblioteca + "uso" (tokens)."""
    if tipo not in CONTRATOS:
        raise FondoError(f"tipo '{tipo}' no existe (hay: {', '.join(CONTRATOS)})")
    if reusar:
        ya = B.buscar(descripcion, tipo)
        if ya:
            return {**ya, "reusado": True}
    vertical = alto > ancho
    W0, H0 = (1080, 1920) if vertical else (1920, 1080)
    w, h = (180, 320) if vertical else (320, 180)
    contrato = CONTRATOS[tipo].replace("{W}", str(W0)).replace("{H}", str(H0)).replace("{w}", str(w)).replace("{h}", str(h))
    prompt = PLANTILLA.format(tipo=tipo, W=W0, H=H0, orient="vertical" if vertical else "horizontal",
                              desc=descripcion, contrato=contrato)
    r = _llamar(prompt, llamar, modelo)
    uso = dict(r.get("uso") or {})
    base = {"tipo": tipo, "ancho": W0, "alto": H0, "descripcion": descripcion}
    meta = {"descripcion": descripcion, "modelo": r.get("modelo"), "huella": B.huella(descripcion, tipo)}

    def reintento(errs):
        r2 = _llamar(f"Tu fondo falló al validarlo o dibujarlo: {'; '.join(errs)[:900]}\nCorrígelo y devuelve el JSON "
                     f"completo con el mismo formato.\nFondo: {json.dumps(_parsear(r), ensure_ascii=False)[:30000]}",
                     llamar, modelo)
        uso2 = _sumar(uso, r2.get("uso") or {})
        return _probar_y_guardar({**_parsear(r2), **base}, meta, uso2)
    return {**_probar_y_guardar({**_parsear(r), **base}, meta, uso, reintento=reintento), "reusado": False}


def variante(fid: str, instruccion: str, modelo: str | None = None, llamar=None) -> dict:
    """«hazlo de noche», «más lluvia»… → fondo nuevo en la biblioteca (padre = fid)."""
    f0 = B.cargar(fid)
    actual = {k: f0[k] for k in ("nombre", "suelo", "paleta", "capas", "codigo", "res") if k in f0}
    r = _llamar(VARIANTE.format(instr=instruccion, actual=json.dumps(actual, ensure_ascii=False)), llamar, modelo)
    d = _parsear(r)
    base = {"tipo": f0["tipo"], "ancho": f0.get("ancho"), "alto": f0.get("alto")}
    desc = f"{f0.get('descripcion', '')} · {instruccion}"
    meta = {"descripcion": desc, "padre": fid, "modelo": r.get("modelo"), "huella": B.huella(desc, f0["tipo"])}
    return _probar_y_guardar({**d, **base, "id": None}, meta, r.get("uso") or {})
