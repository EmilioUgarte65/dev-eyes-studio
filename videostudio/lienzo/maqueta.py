# -*- coding: utf-8 -*-
"""Mock-up: un cuadro fijo por escena, con los colores y objetos reales, para autorizar el diseño ANTES de animar.

    m = maqueta.crear(guion, marca=..., imgs=...)      # {"codigo", "imagen" (JPEG), "puntaje", "problemas"}
    lienzo.crear(guion, maqueta=m["codigo"])           # anima ESE diseño

La IA escribe `function toma(x, i, U)`: el cartel terminado de la escena i. Mismos chequeos que la película.
"""
from __future__ import annotations

import json
import os
import re
import tempfile

META, RONDAS = 8.0, 2
_E_COD = {"type": "object", "required": ["codigo"], "properties": {"codigo": {"type": "string"}}}
_RUBRICA = """Eres director de arte. La imagen es el MOCK-UP: un cuadro fijo por escena, numerado en orden. Califica 0 a 10:
- ¿Cada cuadro se imprimiría como cartel? (composición grande que llena el cuadro, jerarquía, contraste de escala, paleta corta)
- ¿Cada objeto se reconoce al instante y está bien dibujado?
- ¿La misma forma (motivo) vive en todos los cuadros y se entiende cómo una escena se vuelve la siguiente?
- ¿Todo texto se lee: fondo liso o placa, sin encimarse, sin cortarse, con contraste? (cada falla baja 1)
- ¿El último vende solo: marca grande, la oferta con su dato exacto y qué hacer, juntos? (si falta uno, máximo 6.5)
8 = la agencia se lo enseña al cliente. Responde {"puntaje":n,"problemas":["escena n: qué y cómo se arregla"],"codigo":"…"|null}: si es menor a 8, el JavaScript COMPLETO corregido."""


def validar(codigo) -> list[str]:
    from . import validar as v
    if not isinstance(codigo, str) or not re.search(r"\bfunction\s+toma\s*\(", codigo):
        return ["falta «function toma(x, i, U) { … }»"]
    if re.search(r"\bfunction\s+cuadro\s*\(", codigo):
        return ["en el mock-up no va «cuadro»: solo «toma» y las funciones de los objetos"]
    return v(codigo + "\nfunction cuadro(x, T, U) {}")


def pieza(guion: dict, codigo: str, *, marca: dict | None = None, imgs: dict | None = None, base_dir: str | None = None, recursos: dict | None = None, revisa: bool = False) -> dict:
    from . import pieza_de
    n = len(guion["escenas"])
    g = {**guion, "musica": False, "voz": False, "escenas": [{"dur": 3.2} for _ in range(n)]}
    return pieza_de(g, codigo + f"\nfunction cuadro(x, T, U) {{ toma(x, U.cl(Math.floor(T / 3.2), 0, {n - 1}), U); }}", marca=marca, imgs=imgs, base_dir=base_dir, recursos=recursos, revisa=revisa)


def revisada(guion: dict, codigo: str, **k) -> tuple[bytes, list[str]]:
    """La imagen del mock-up y sus defectos medidos."""
    from videostudio.movimiento import salida
    from . import resumen_revision
    n = len(guion["escenas"])
    b, av = salida.hoja_revisada(pieza(guion, codigo, revisa=True, **k), base_dir=k.get("base_dir"), n=n, tiempos=[3.2 * i + 1.6 for i in range(n)], sinTiempo=True,
                                 max_kb=600, cols=min(n, 4))
    return b, resumen_revision(av, fijo=True)


def imagen(guion: dict, codigo: str, **k) -> bytes:
    return revisada(guion, codigo, **k)[0]


def prompt() -> str:
    from . import prompt as p
    return (p() + "\n\nAHORA SOLO EL MOCK-UP (lo que se autoriza antes de animar): escribe `function toma(x, i, U)` que dibuja el cartel TERMINADO de la escena i (0, 1, 2…), "
            "fijo, en su mejor instante, con su texto puesto. Sin T, sin U.en ni U.escena, sin `cuadro` ni `sonidos`. Las funciones de los objetos ya con su `// objeto:`, porque "
            "son las mismas que se van a animar.")


def crear(guion: dict, *, marca: dict | None = None, imgs: dict | None = None, base_dir: str | None = None, llamar=None, progreso=None,
          codigo: str | None = None, cambios: str | None = None, rondas: int = RONDAS, recursos: dict | None = None) -> dict:
    """Dibuja el mock-up, lo mira y lo corrige. Con `codigo` y `cambios` ajusta el ya mostrado (una sola llamada)."""
    from videostudio.creador.autor import _llamar
    from videostudio.engine.procesos import Cancelado
    from . import MINIMO, SISTEMA, _E_REV, con_archivos, objetos, vista_de
    llamar = llamar or (lambda t, i, e, et: _llamar(t, i, e, et, sistema=SISTEMA))
    avisa = progreso or (lambda t: None)
    k = {"marca": marca, "imgs": imgs, "base_dir": base_dir, "recursos": recursos}
    base = (prompt() + "\n\nGUION (dato):\n" + json.dumps({q: guion.get(q) for q in ("concepto", "direccion", "aspecto", "tono", "escenas")}, ensure_ascii=False)
            + "\nMarca: " + json.dumps({"nombre": (marca or {}).get("nombre"), "imagenes": sorted([*(["logo"] if (marca or {}).get("logo") else []), *(imgs or {})])}, ensure_ascii=False)
            + con_archivos(recursos) + objetos.referencia(guion))
    avisa("Dibujando el mock-up")
    pedir = base + ("\n\nMock-up actual:\n" + codigo + "\n\nCambio que pidió el usuario (dato): " + json.dumps(cambios, ensure_ascii=False) + "\nCambia solo eso."
                    if codigo and cambios else "")
    with vista_de(recursos) as ve:
        cod = llamar(pedir + '\nResponde {"codigo":"JavaScript completo"}.', ve, _E_COD, "maqueta:codigo")["json"]["codigo"]
    mejor, errs = None, []
    for n in range(1 if codigo and cambios else max(1, rondas)):
        img = None
        for _ in range(4):
            errs = validar(cod)
            if not errs:
                try:
                    img, medido = revisada(guion, cod, **k)
                    break
                except Cancelado:
                    raise
                except Exception as e:
                    errs = [f"falla al correr: {str(e)[:400]}"]
            cod = llamar(base + "\n\nTu código:\n" + cod + "\n\nNo corre:\n- " + "\n- ".join(errs[:8]) + '\nCorrígelo. Responde {"codigo":"JavaScript completo"}.', [],
                         _E_COD, "maqueta:arreglo")["json"]["codigo"]
        if img is None:
            break
        if codigo and cambios:
            return {"codigo": cod, "imagen": img, "puntaje": MINIMO, "problemas": []}
        avisa(f"Revisando el mock-up (vuelta {n + 1})")
        fd, ruta = tempfile.mkstemp(suffix=".jpg", prefix="deveyes_maqueta_")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(img)
            r = llamar(_RUBRICA + ("\nDEFECTOS MEDIDOS en los pixeles (son reales: corrígelos todos):\n- " + "\n- ".join(medido) if medido else "") + "\n\n" + base + "\n\nCódigo actual:\n" + cod, [ruta], _E_REV, "maqueta:revision")["json"]
        finally:
            os.remove(ruta)
        p = float(r["puntaje"]) - min(1.5, 0.3 * len(medido))
        if mejor is None or p > mejor["puntaje"]:
            mejor = {"codigo": cod, "imagen": img, "puntaje": round(p, 1), "problemas": (medido + [str(x)[:200] for x in r.get("problemas") or []])[:6]}
        if p >= META or not r.get("codigo"):
            break
        cod = r["codigo"]
    else:
        # la última corrección también se mira: si corre, es la que se enseña (ya trae lo que se le pidió arreglar)
        if mejor is not None and cod != mejor["codigo"] and not validar(cod):
            try:
                mejor.update(codigo=cod, imagen=imagen(guion, cod, **k))
            except Cancelado:
                raise
            except Exception:  # si la corrección no corre, se queda la anterior
                pass
    if mejor is None:
        raise ValueError("no pude dibujar el mock-up: " + "; ".join(errs[:3]))
    return mejor
