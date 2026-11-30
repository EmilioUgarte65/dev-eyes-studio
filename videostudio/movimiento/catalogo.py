# -*- coding: utf-8 -*-
"""Catálogo de estilos y transiciones (lo que ve la IA y la interfaz). El dibujo vive en `web/estilos/`."""
from __future__ import annotations

import os

MUESTRAS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "muestras")

# id: (nombre, qué es, cuándo usarlo, bpm, música, transiciones)
_E = {
    "cinetico": ("Tipografía cinética", "Palabras gigantes que llenan el cuadro, entran a latigazos y se invierten al ritmo.",
                 "anuncios directos, frases con fuerza, redes", 126, "energetica", "latigo corte barras zoom"),
    "liquido": ("Degradado líquido", "Gotas brillantes y degradados vivos; texto que se enfoca suave.",
                "belleza, bienestar, marcas jóvenes, música", 108, "alegre", "liquida zoom luz"),
    "producto": ("Producto 3D", "Teléfono o pantalla en 3D real con luz de estudio, piezas flotando y tarjetas gruesas.",
                 "apps, software, lanzamientos (pon la captura en «imagen»)", 116, "energetica", "zoom latigo cubo luz"),
    "neon": ("Neón ciber", "Tubos de neón que prenden parpadeando sobre una carretera de retícula infinita.",
             "juegos, noche, tecnología, música electrónica", 124, "tecno", "glitch zoom latigo iris"),
    "editorial": ("Editorial / revista", "Serif elegante, mucho aire, filetes, folios y bloques de color.",
                  "moda, diseño, cultura, historias de marca", 100, "suave", "pagina luz liquida"),
    "cristal": ("Vidrio esmerilado", "Paneles de vidrio con refracción flotando en 3D frente a esferas de color.",
                "fintech, IA, interfaces, marcas limpias", 112, "tecno", "cristal cubo luz zoom"),
    "datos": ("Datos / infografía", "Contadores, anillos, barras y líneas vivas con precisión técnica.",
              "resultados, reportes, cifras, comparativos", 114, "tecno", "mosaico pagina barras zoom"),
    "vhs": ("Retro VHS", "Cinta de video de los 90: líneas, aberración, figuras y reloj de grabación.",
            "nostalgia, música, humor, eventos", 104, "tecno", "cinta glitch"),
    "papel": ("Papel recortado / collage", "Tiras de papel con sombra, textura real y movimiento cuadro por cuadro.",
              "educación, comunidad, artesanal, infantil", 112, "alegre", "papel iris"),
    "lujo": ("Lujo minimalista", "Seda oscura, letra fina metálica y barridos de luz dorada.",
             "joyería, inmobiliaria, hoteles, marcas premium", 92, "suave", "luz zoom"),
    "hype": ("Deportivo / hype", "Letra inclinada que cae con temblor de cámara, destellos y líneas de velocidad.",
             "deporte, retos, eventos, cuenta regresiva", 140, "energetica", "barras latigo corte zoom"),
    "comic": ("Cómic / pop", "Estallidos, trama de puntos, letra con volumen y globos.",
              "ofertas, promociones, público joven", 132, "juego", "trama iris barras"),
    "geometrico": ("Geométrico suizo", "Mosaicos que giran al compás y letra gruesa a la izquierda.",
                   "arte, conferencias, marcas de diseño", 118, "alegre", "mosaico iris pagina barras"),
    "ilustrado": ("Ilustrado (película)", "Escenarios y personajes dibujados con luz suave; cuenta una historia con voz.",
                  "anuncios con historia, marcas cálidas, comida, servicios, familias", 104, "alegre", "iris zoom latigo pagina"),
    "caricatura": ("Caricatura (película)", "Trazo grueso, color vivo y gags físicos; energía y humor.",
                   "apps, promos divertidas, público joven, humor", 120, "juego", "latigo iris trama barras"),
    "brutal": ("Neo-brutalista", "Ventanas con borde grueso, sombras duras, pegatinas y un cursor que hace clic.",
               "startups, cursos, creadores, humor digital", 122, "alegre", "iris barras pagina corte"),
}
TRANSICIONES = ("corte", "latigo", "zoom", "liquida", "barras", "glitch", "papel", "trama", "luz", "pagina", "mosaico",
                "iris", "cinta", "cristal", "cubo")
PARAMS = {
    "titulo": "texto; *palabra* la pinta con el color de acento", "sub": "frase de apoyo", "antetitulo": "etiqueta corta arriba",
    "items": "1 a 6 renglones (texto o {titulo, texto})", "valor": "número que cuenta hasta llegar", "prefijo": "p. ej. $",
    "sufijo": "p. ej. %", "etiqueta": "qué significa el número", "datos": "[[etiqueta, número]…] de 2 a 12",
    "grafica": "barras | linea", "imagen": "ruta o data: (PNG, JPG, WEBP, SVG)", "cita": "frase textual", "autor": "quién la dijo",
    "cta": "texto del botón en el cierre", "acento": "#color para esta escena", "energia": "0 calmado … 1.5 al máximo",
    "dur": "segundos (si no se da, se calcula por lo que hay que leer)", "transicion": " | ".join(TRANSICIONES),
}
CATALOGO = {k: {"id": k, "nombre": v[0], "descripcion": v[1], "cuando": v[2], "bpm": v[3], "musica": v[4],
                "transiciones": v[5].split(), "params": PARAMS, "defectos": {"energia": 1.0},
                "tipos": ["escena", "titulo", "lista", "numero", "grafica", "imagen", "cita", "cierre"]} for k, v in _E.items()}


def estilos() -> list[dict]:
    """Los estilos con su ficha y las rutas de su miniatura y su muestra de 4 s (si existen)."""
    out = []
    for k, v in CATALOGO.items():
        mini, prev = os.path.join(MUESTRAS, k + ".jpg"), os.path.join(MUESTRAS, k + ".mp4")
        out.append({**v, "miniatura": mini if os.path.isfile(mini) else None, "muestra": prev if os.path.isfile(prev) else None})
    return out
