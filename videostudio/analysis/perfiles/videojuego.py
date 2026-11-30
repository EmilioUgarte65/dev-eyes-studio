# -*- coding: utf-8 -*-
"""Tráiler o gameplay de videojuego: base + etiquetas de juego (CLIP) + OCR del HUD + eventos (combo, nivel,
premio, sobres...). Prefiere acción y contenido clave; evita anuncios, cargas y pausas."""
import re

from .base import Etiqueta as E, Perfil, ReglaOCR as R, normalizar

NIVEL = r"N[I1L][UV]EL"
PERFIL = Perfil(
    id="videojuego", nombre="Videojuego", chip="Tráiler o gameplay de videojuego", plantilla="epico",
    etapas=("vision", "ocr"),
    descripcion="juego: busca contenido clave (sobres, construir, premios, niveles) y acción; evita anuncios",
    etiquetas=(
        E("menú", ("a video game menu screen with buttons", "a game settings or options menu"), "neutra", 0.6),
        E("pantalla de carga", ("a video game loading screen", "a loading progress bar on a dark screen"), "evitar"),
        E("personaje saltando", ("a 2D platformer video game character jumping over platforms",
                                 "a side-scrolling platform game level with coins"), "accion", 1.1),
        E("combate o acción", ("a video game combat action scene with explosions",
                               "a character fighting enemies in a video game"), "accion", 1.2),
        E("mapa", ("a video game world map with level nodes", "a level select map screen"), "neutra", 0.8),
        E("tienda", ("a video game shop screen with items and prices",), "neutra", 0.9),
        E("abrir sobre o cartas", ("opening a trading card pack in a video game",
                                   "a collectible card revealed in a video game",
                                   "choosing one of three card packs"), "clave", 1.35),
        E("construcción de casa", ("building a house on a construction site in a video game",
                                   "a video game construction site with bricks and foundations"), "clave", 1.3),
        E("decorar casa", ("decorating a room interior in a video game editor",
                           "an isometric room with furniture and walls editor",
                           "a house facade editor in a video game"), "clave", 1.25),
        E("ruleta o premio", ("a prize wheel roulette in a video game",
                              "a reward screen with coins and prizes"), "clave", 1.3),
        E("nivel completado", ("a level complete results screen with stars and score",), "clave", 1.2),
        E("inicio de nivel", (), "clave", 1.15),
        E("combo", (), "accion", 1.25),   # el contador de combo vive en el HUD: evento (API), no tramo del mapa
        E("regeneración de nivel", (), "clave", 1.25),
        E("pausa", ("a video game pause menu",), "evitar"),
        E("anuncio o video real", ("a real live action photo of a person in a store",
                                   "a real world video advertisement", "live action footage of real people"),
          "evitar"),
    ),
    reglas_ocr=(   # en orden de prioridad; el texto va normalizado (sin espacios ni acentos)
        R("anuncio o video real", (r"SALTAR(ANUNCIO|EN\d|\d)", r"SKIPAD", r"ANUNCIO", r"PUBLICIDAD")),
        R("pantalla de carga", (r"CARGANDO", r"LOADING")),
        R("pausa", (r"^PAUSA$", r"ENPAUSA", r"^PAUSED?$", r"REANUDAR")),
        R("ruleta o premio", (r"RULETA", r"GIRAR", r"PREMIO", r"RECOMPENSA")),
        R("nivel completado", (NIVEL + r"(ES)?TERM", r"COMPLETAD", r"VICTORIA", r"LEVELCOMPLETE", r"GANASTE")),
        R("abrir sobre o cartas", (r"ELIGEUN[O0]", r"C[A-Z0-9]{0,3}TA\d+DE\d+", r"PA[A-Z0-9]UETEDE", r"CARTASNUEVAS")),
        R("construcción de casa", (r"ETAPA\d", r"ETAP[AR]$", r"CIMIENTO", r"TERMINARETAPA", r"CONSTRU")),
        R("decorar casa", (r"FACHADA", r"DESHACER", r"OTRAPARED", r"CUARTO", r"ARRASTRA", r"QUITAR", r"DECORACION"),
          minimo=2),
        R("combo", (r"COMBO",), momentaneo=True),
        R("inicio de nivel", (NIVEL + r"(\d|$)", r"^LEVEL(\d|$)", r"^MUNDO\d"), alto_min=0.055, momentaneo=True),
    ),
    posproceso=lambda tr: regeneraciones(tr),
)


def _nivel(r: dict) -> str | None:
    # primero las lecturas con guion ("NIVEL 1-7" del HUD): el título pixelado grande a veces sale como "NIVEL 57"
    for t in sorted((r.get("_todos") or []) + (r.get("ocr") or []), key=lambda x: "-" not in x):
        m = re.search(r"N[I1L][UV]EL(\d+)-?(\d+)", normalizar(t).replace("O", "0"))
        if m:
            return m.group(1) + "-" + m.group(2)
    return None


def regeneraciones(tramos: list[dict], max_s: float = 45.0) -> list[dict]:
    """El MISMO título de nivel ("NIVEL 1-7") dos o más veces en <= 45 s = el nivel se regeneró (otro trazado u
    hora del día): se junta en un tramo "regeneración de nivel" (contenido clave de juegos procedurales)."""
    out, i = [], 0
    while i < len(tramos):
        r = tramos[i]
        niv = _nivel(r) if r["etq"] == "inicio de nivel" else None
        j_fin = None
        if niv:
            for j in range(i + 1, len(tramos)):
                if tramos[j]["t0"] - r["t0"] > max_s or tramos[j]["clase"] == "evitar":
                    break
                if tramos[j]["etq"] == "inicio de nivel" and _nivel(tramos[j]) == niv:
                    j_fin = j
        if j_fin is None:
            out.append(r)
            i += 1
            continue
        fin = tramos[j_fin]
        t1 = min(fin["t1"] + 4, tramos[j_fin + 1]["t1"]) if j_fin + 1 < len(tramos) else fin["t1"]
        out.append({**r, "etq": "regeneración de nivel", "t1": t1, "conf": 0.9, "clase": "clave",
                    "i1": r["i0"] + int(round(t1 - r["t0"])), "ocr": [f"NIVEL {niv}"]})
        k = j_fin + 1
        while k < len(tramos) and tramos[k]["t1"] <= t1:   # lo absorbido por el tramo nuevo
            k += 1
        if k < len(tramos) and tramos[k]["t0"] < t1:
            tramos[k] = {**tramos[k], "t0": t1}
        i = k
    return out
