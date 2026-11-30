# -*- coding: utf-8 -*-
"""Promo de app o programa (teaser, promo, tráiler o presentación de un software: web app, app móvil, juego), a
partir de su liga o de grabaciones de pantalla. Busca pantallas reales (inicio, tableros, listas, mapas), menús,
notificaciones y avisos, botones o llamados a la acción, clics y movimiento del cursor (zoom ahí) y el texto en
pantalla (OCR) que dice qué función es. EVITA pantallas de carga, pantallas vacías o en blanco y errores.

Las pantallas fijas de una app son contenido (no tramos muertos) y los tramos lentos de una grabación se aceleran.
La plantilla del plan es la propia (`brain/prompts/plan_app.md`) y el gusto determinista tiene reglas duras para
este tipo (`pipeline/gusto.py`: sin negro ni «PRESENTA» al inicio, cierre corto con el logo, teaser ≤ 15 s).

SALUD (9-nov-2026, ronda 2): si el video salió de una captura de programa (`videostudio/programa`), su ficha dice si
la página cargó bien con señales REALES (HTTP, carga, errores de JS con pantalla en blanco, plantillas de error,
pantalla de un solo color: `programa/salud.py`). Entonces:
- captura SANA → nunca se marca EVITAR por «error o página caída» ni «pantalla vacía» (ni por CLIP ni por textos
  como «Browser storage can be cleared unexpectedly» o un «404 visitas» en un tablero); la etiqueta pasa a la mejor
  que no sea de evitar. «Pantalla de carga» leída por OCR («Cargando…») se respeta: ese momento sí existe;
- captura CAÍDA (error, caída, bloqueo, vacía) → bandera honesta: todo el video queda EVITAR con su motivo.
Además, si junto al video está su `<video>.eventos.json` (acciones del recorrido), el mapa trae la línea «acciones
grabadas» con tiempo, tipo y centro de cada acción (para el zoom y los cortes)."""
from __future__ import annotations

import numpy as np

from .base import Etiqueta as E, Perfil, ReglaOCR as R

ERROR = "error o página caída"
VACIA = "pantalla vacía"
CARGA = "pantalla de carga"
PRINCIPAL = "pantalla principal"


def salud_de_medio(medio: dict) -> dict | None:
    """La salud que la ficha de la captura guardó para este video (None si no salió de una captura de programa)."""
    ruta = medio.get("ruta")
    if not ruta:
        return None
    try:
        from videostudio.programa.salud import salud_de_archivo
    except Exception:  # noqa: BLE001  (sin el paquete de captura: análisis de siempre)
        return None
    try:
        return salud_de_archivo(ruta)
    except Exception:  # noqa: BLE001
        return None


def linea_acciones(medio: dict, maximo: int = 10) -> str | None:
    """«acciones grabadas (zoom ahí): 0.9 click «Rectangle» (0.42,0.03); …» desde `<video>.eventos.json`."""
    ruta = medio.get("ruta")
    if not ruta:
        return None
    try:
        from videostudio.programa.eventos import leer
        from videostudio.programa.seguridad import texto_seguro
    except Exception:  # noqa: BLE001
        return None
    evs = leer(ruta)
    if not evs:
        return None
    a = medio.get("analisis") or {}
    w = float(a.get("w") or 0) or max(e["caja"][0] + e["caja"][2] for e in evs) or 1.0
    h = float(a.get("h") or 0) or max(e["caja"][1] + e["caja"][3] for e in evs) or 1.0
    partes = []
    for e in evs[:maximo]:
        x, y, cw, ch = e["caja"]
        t = texto_seguro(e.get("texto"), 24) if e.get("texto") else ""
        partes.append(f"{float(e['t']):.1f} {e['tipo']}" + (f" «{t}»" if t else "")
                      + f" ({(x + cw / 2) / w:.2f},{(y + ch / 2) / h:.2f})")
    resto = f" (+{len(evs) - maximo})" if len(evs) > maximo else ""
    return "acciones grabadas (zoom ahí): " + "; ".join(partes) + resto


class PerfilApp(Perfil):
    """El perfil de app con la salud de la captura y las acciones grabadas (ver arriba)."""

    def aplicar(self, medio: dict, cont: dict) -> dict:
        salud = salud_de_medio(medio)
        if salud:
            cont = dict(cont)
            cont["_salud"] = salud
        r = super().aplicar(medio, cont)
        if salud and salud.get("estado") not in (None, "ok"):
            self._caida(medio, r, salud)
        linea = linea_acciones(medio)
        if linea:
            r["lineas"].append(linea)
        if salud:
            r["salud"] = salud
        return r

    def linea_tiempo(self, cont: dict) -> dict | None:
        lt = super().linea_tiempo(cont)
        s = cont.get("_salud")
        if lt and s and s.get("estado") == "ok":
            self._sana(lt, cont)
        return lt

    # ------------------------------------------------------------------ captura sana: sin falsos «error»
    def _probs(self, cont: dict):
        vis = (cont.get("etapas") or {}).get("vision") or {}
        if not vis.get("emb"):
            return None, None
        try:
            emb = np.load(vis["emb"]).astype(np.float32)
            from videostudio.analysis.etapas import vision as V
            clip = [e for e in self.etiquetas if e.prompts]
            P = V.probabilidades(emb, V.embeber_textos([list(e.prompts) for e in clip]))
        except Exception:  # noqa: BLE001  (sin CLIP: se usa la etiqueta genérica)
            return None, None
        if len(P) >= 3:
            P = (np.vstack([P[:1], P[:-1]]) + P + np.vstack([P[1:], P[-1:]])) / 3
        return [e.id for e in clip], P

    def _sana(self, lt: dict, cont: dict):
        dudosas = []
        for i, (e, f) in enumerate(zip(lt["etq"], lt["fuente"])):
            if e in (ERROR, VACIA) or (e == CARGA and f != "ocr"):
                dudosas.append(i)
        if not dudosas:
            return
        ids, P = self._probs(cont)
        buenas = [j for j, x in enumerate(ids or []) if self.clase(x) != "evitar"]
        for i in dudosas:
            if P is not None and buenas and i < len(P):
                fila = P[i, buenas]
                k = int(np.argmax(fila))
                lt["etq"][i] = ids[buenas[k]]
                lt["conf"][i] = round(float(fila[k] / max(1e-6, float(fila.sum()))), 3)
            else:
                lt["etq"][i] = PRINCIPAL
                lt["conf"][i] = 0.6
            lt["fuente"][i] = "clip"

    # ------------------------------------------------------------------ captura caída: bandera honesta
    def _caida(self, medio: dict, r: dict, salud: dict):
        etq = VACIA if salud.get("estado") == "vacia" else ERROR
        motivos = "; ".join(str(m) for m in (salud.get("motivos") or [])[:2])
        for s in (medio.get("analisis") or {}).get("segmentos") or []:
            s.setdefault("punt_base", s.get("punt", 0))
            s["evitar"] = etq
            s["punt"] = round(s["punt_base"] * 0.05, 2)
        r["lineas"].insert(0, f"salud de la captura: {salud.get('estado')}" + (f" ({motivos})" if motivos else "")
                           + " — EVITAR todo el video")
        r["resumen"][etq] = r["resumen"].get(etq, 0) + 1


PERFIL = PerfilApp(
    id="app", nombre="Promo de app", chip="Promo de app o programa (pego la liga)", plantilla="app",
    etapas=("vision", "ocr", "cursor"), estatico_util=True,
    descripcion=("app: pantallas reales del programa (inicio, tableros, listas, notificaciones, botones y clics: zoom "
                 "ahí); el texto en pantalla dice qué función es; nunca cargas, pantallas vacías ni errores"),
    preguntas=("la liga del programa (url_programa) y si pide iniciar sesión: cuenta de demo (acceso_programa, sin "
               "contraseñas en el chat)",
               "qué pieza (tipo_pieza: teaser o promo de 15 s, tráiler o presentación) y para qué (objetivo_promo)",
               "qué pantalla o función presumir y qué debe hacer quien lo vea (cta, tienda)",
               "propón 3 ideas con un boceto de una línea y que elija (piezas); fecha de lanzamiento "
               "(fecha_lanzamiento)"),
    etiquetas=(
        E("pantalla principal", ("a screenshot of a mobile app home screen", "a web application dashboard in a browser",
                                 "the main screen of a software application"), "clave", 1.25),
        E("notificación o aviso", ("a push notification banner on a phone screen", "a toast message popup in an app",
                                   "an alert badge with a number on an app icon"), "clave", 1.3),
        E("botón o llamado a la acción", ("a big call to action button on an app screen",
                                          "a finger tapping a button on a phone screen"), "clave", 1.25),
        E("tablero o gráfica", ("a dashboard with charts and statistics", "a bar chart and numbers on an app screen"),
          "clave", 1.2),
        E("persona usando la app", ("a person holding a phone and using an app", "hands typing on a laptop keyboard"),
          "clave", 1.2),
        E("logo o bienvenida", ("an app splash screen with a big logo", "a welcome screen of a mobile app"),
          "clave", 1.15),
        E("lista o tarjetas", ("a list of cards in a mobile app", "a feed of items with pictures in an app"),
          "accion", 1.1),
        E("mapa", ("a map with pins inside a mobile app",), "accion", 1.1),
        E("menú o navegación", ("an app navigation menu", "a sidebar menu in a web app", "a dropdown menu in an app"),
          "accion", 1.05),
        E("formulario o inicio de sesión", ("a sign up form with text fields",
                                            "a login screen with email and password"), "neutra", 0.85),
        E("pantalla de carga", ("a loading spinner on a blank screen", "a progress bar loading screen",
                                "a skeleton loading placeholder in an app"), "evitar"),
        E("pantalla vacía", ("a blank empty white screen", "an empty state screen with no content"), "evitar"),
        E("error o página caída", ("an error message page in a web browser", "a 404 page not found"), "evitar"),
    ),
    reglas_ocr=(
        # primero lo que se evita: una lectura clara de carga o error manda sobre lo que crea CLIP (salvo que la
        # ficha de la captura diga que la página está sana: ver PerfilApp._sana)
        R("pantalla de carga", (r"^CARGANDO", r"^LOADING", r"^ESPERAUNMOMENTO", r"^UNMOMENTO", r"PLEASEWAIT")),
        R("error o página caída", (r"^404", r"^ERROR\d*$", r"NOTFOUND", r"PAGINANOENCONTRADA", r"SINCONEXION",
                                   r"ALGOSALIOMAL", r"SOMETHINGWENTWRONG", r"NOINTERNET")),
        R("formulario o inicio de sesión", (r"CONTRASENA", r"PASSWORD", r"INICIA(R)?SESION", r"^ENTRAR$", r"^LOGIN$",
                                            r"CREARCUENTA", r"CORREOELECTRONICO", r"^EMAIL$"), minimo=2),
        # avisos que duran 1-2 s (guardado, enviado, nuevo mensaje): solo valen alrededor de la lectura
        R("notificación o aviso", (r"GUARDADO(CON)?EXITO", r"CAMBIOSGUARDADOS", r"^SEGUARDO", r"^ENVIADO",
                                   r"NUEVO(S)?MENSAJE", r"NUEVANOTIFICACION", r"^TIENES\d+"), momentaneo=True),
        R("botón o llamado a la acción", (r"^EMPIEZA", r"^COMIENZA", r"^DESCARGA", r"^PRUEBA(LA|LO)?(GRATIS|AHORA)",
                                          r"^REGISTRATE", r"^GETSTARTED", r"^SIGNUP", r"^TRYITFREE", r"^DOWNLOAD")),
    ),
    extras=("cursor", "lentos", "estables"),
)
