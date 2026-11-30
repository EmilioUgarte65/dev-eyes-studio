# -*- coding: utf-8 -*-
"""Construye (y opcionalmente renderiza) los reels de demostración del catálogo de efectos.

    python -m videostudio.efectos.demos.construir            # escribe los planes JSON
    python -m videostudio.efectos.demos.construir --render   # y renderiza salidas/catalogo_efectos.mp4 y demo_presets.mp4

Mientras plan.schema.json no tenga fusionado el fragmento de efectos, se valida con una copia temporal fusionada.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(AQUI)))
# Medios de la demo (no están en el repo; ver README «Medios de los proyectos de ejemplo»).
# Se pueden cambiar con DEVEYES_DEMO_GAMEPLAY / DEVEYES_DEMO_MUSICA.
_INICIO = os.path.expanduser("~")
GAMEPLAY = os.environ.get("DEVEYES_DEMO_GAMEPLAY") or os.path.join(
    _INICIO, "Videos", "Grabaciones de pantalla", "Grabación de pantalla 2026-09-29 104051.mp4").replace("\\", "/")
MUSICA = os.environ.get("DEVEYES_DEMO_MUSICA") or os.path.join(
    _INICIO, "Downloads", "musica_ejemplo.wav").replace("\\", "/")
BUENOS = [176, 214, 280, 152, 238, 186, 66, 250, 128.5, 225, 100.3, 284, 170, 218, 276, 190, 230, 288, 196, 180]

BASE = {
    "formato": "deveyes/plan@1",
    "proyecto": {"ancho": 1920, "alto": 1080, "fps": 30, "letterbox": {"alto_imagen": 780},
                 "look": {"contraste": 1.06, "saturacion": 1.12, "vineta": "PI/5"},
                 "fundido_entrada": 0.3, "fundido_salida": 1.5, "posiciones": {"barra_inferior": 1008},
                 "codificacion": {"codec": "auto", "calidad": 18}},
    "fuentes": {"B": {"ruta": GAMEPLAY, "recorte": 4}, "musica": MUSICA},
    "colores": {"amarillo": "#FFD23F", "gris": "#9AA3B5"},
    "tipografias": {"titulo": "C:/Windows/Fonts/seguibl.ttf"},
    "estilos": {"rotulo": {"tipografia": "titulo", "tamano": 64, "color": "blanco", "borde": 4},
                "cat": {"tipografia": "titulo", "tamano": 40, "color": "amarillo", "borde": 3},
                "titulo": {"tipografia": "titulo", "tamano": 150, "color": "blanco"},
                "grande": {"tipografia": "titulo", "tamano": 120, "color": "amarillo"}},
}

# (nombre visible, categoría, efectos de la toma, beats, opciones)
C = "CÁMARA"
TI = "TIEMPO"
E = "ESTILO / GLITCH"
CO = "COLOR"
D = "DISTORSIÓN"
P = "PARTÍCULAS"
CATALOGO = [
    ("crash_zoom", C, [{"efecto": "crash_zoom", "t": 0.5, "fuerza": 0.4}]),
    ("crash_zoom (retorno)", C, [{"efecto": "crash_zoom", "al_beat": True, "cada": 2, "retorno": True, "fuerza": 0.25,
                                  "mantener": 0.1, "soltar": 0.3}]),
    ("snap_zoom", C, [{"efecto": "snap_zoom"}]),
    ("bounce", C, [{"efecto": "bounce", "fuerza": 0.07}]),
    ("dolly_zoom", C, [{"efecto": "dolly_zoom", "fuerza": 0.8}], 6),
    ("whip_pan", C, [{"efecto": "whip_pan", "modo": "ambos", "direccion": "izq", "dur": 0.35}]),
    ("roll", C, [{"efecto": "roll", "modo": "oscilar", "grados": 7}]),
    ("dutch", C, [{"efecto": "dutch", "grados": -7}]),
    ("camara_mano", C, [{"efecto": "camara_mano", "fuerza": 14}]),
    ("shake_impacto", C, [{"efecto": "shake_impacto", "al_beat": True, "cada": 2, "fuerza": 30, "angulo": 80}]),
    ("zoom_punto", C, [{"efecto": "zoom_punto", "x": 0.3, "y": 0.62, "zoom": 1.8}]),
    ("seguir", C, [{"efecto": "seguir", "zoom": 1.5}], 6),
    ("ken_burns (curva back)", C, [{"efecto": "ken_burns", "zoom_ini": 1.0, "zoom_fin": 1.3, "curva": "back"}]),
    ("ken_burns (elastico)", C, [{"efecto": "ken_burns", "zoom_ini": 1.3, "zoom_fin": 1.05, "x_ini": 0.6, "x_fin": -0.4,
                                  "curva": "elastico"}]),
    ("parallax / orbita", C, [{"efecto": "parallax", "fuerza": 55, "ciclos": 1}], 6),
    ("rack_focus", C, [{"efecto": "rack_focus", "modo": "entra", "dur": 1.0}]),
    ("tilt_shift", C, [{"efecto": "tilt_shift"}]),
    ("impact_frame", C, [{"efecto": "impact_frame", "al_beat": True, "cada": 2, "cuadros": 2}]),
    ("impact_frame (invertir)", C, [{"efecto": "impact_frame", "modo": "invertir", "al_beat": True, "cada": 2}]),
    ("reversa", TI, [{"efecto": "reversa"}]),
    ("boomerang", TI, [{"efecto": "boomerang", "ciclos": 1}]),
    ("stutter", TI, [{"efecto": "stutter", "cuadros": 4, "repeticiones": 2}]),
    ("eco (luz)", TI, [{"efecto": "eco", "modo": "luz", "decaimiento": 0.95}]),
    ("eco (fantasma)", TI, [{"efecto": "eco", "modo": "fantasma", "cuadros": 8}]),
    ("strobe", TI, [{"efecto": "strobe", "cada": 0.5}]),
    ("frame_skip", TI, [{"efecto": "frame_skip", "paso": 3}]),
    ("motion_blur", TI, [{"efecto": "motion_blur", "cuadros": 5}]),
    ("slowmo_suave", TI, [{"efecto": "slowmo_suave", "velocidad": 0.35}]),
    ("glitch", E, [{"efecto": "glitch", "al_beat": True, "cada": 1, "intensidad": 0.8}]),
    ("rgb_split", E, [{"efecto": "rgb_split", "fuerza": 18}]),
    ("aberracion", E, [{"efecto": "aberracion", "fuerza": 1.5}]),
    ("datamosh", E, [{"efecto": "datamosh", "fuerza": 0.5}]),
    ("vhs", E, [{"efecto": "vhs", "intensidad": 1.0}]),
    ("crt", E, [{"efecto": "crt"}]),
    ("pixelar", E, [{"efecto": "pixelar", "al_beat": True, "cada": 2, "tamano": 36, "dur": 0.3}]),
    ("posterizar", CO, [{"efecto": "posterizar", "niveles": 4}]),
    ("grano", E, [{"efecto": "grano", "fuerza": 16}]),
    ("bloom", E, [{"efecto": "bloom", "al_beat": True, "fuerza": 0.8, "umbral": 0.6}]),
    ("light_leak", E, [{"efecto": "light_leak", "opacidad": 0.8}]),
    ("lens_flare", E, [{"efecto": "lens_flare"}]),
    ("halation", E, [{"efecto": "halation", "fuerza": 0.8}]),
    ("duotono", CO, [{"efecto": "duotono"}]),
    ("duotono (neon cian)", CO, [{"efecto": "duotono", "sombras": "#10002B", "luces": "#00F0FF"}, {"efecto": "bloom", "fuerza": 0.6}]),
    ("invertir", E, [{"efecto": "invertir", "al_beat": True, "cada": 2, "cuadros": 4}]),
    ("flash", E, [{"efecto": "flash", "al_beat": True, "cada": 2}]),
    ("color_pop", CO, [{"efecto": "color_pop", "tono": 30, "ancho": 50}]),
    ("lut cine_teal_orange", CO, [{"efecto": "lut", "nombre": "cine_teal_orange"}]),
    ("lut neon_gamer", CO, [{"efecto": "lut", "nombre": "neon_gamer"}]),
    ("lut retro_8bit", CO, [{"efecto": "lut", "nombre": "retro_8bit"}]),
    ("lut epico_oscuro", CO, [{"efecto": "lut", "nombre": "epico_oscuro"}]),
    ("lut atardecer", CO, [{"efecto": "lut", "nombre": "atardecer"}]),
    ("lut noche_fria", CO, [{"efecto": "lut", "nombre": "noche_fria"}]),
    ("lut blanqueado", CO, [{"efecto": "lut", "nombre": "blanqueado"}]),
    ("lut vhs_desvaido", CO, [{"efecto": "lut", "nombre": "vhs_desvaido"}]),
    ("onda_expansiva", D, [{"efecto": "onda_expansiva", "al_beat": True, "cada": 2, "y": 0.6}]),
    ("ripple", D, [{"efecto": "ripple", "fuerza": 9}]),
    ("calor", D, [{"efecto": "calor", "fuerza": 5}]),
    ("zoom_radial", D, [{"efecto": "zoom_radial", "al_beat": True, "fuerza": 0.12, "dur": 0.3}]),
    ("espejo", D, [{"efecto": "espejo"}]),
    ("espejo (cuadruple)", D, [{"efecto": "espejo", "modo": "cuadruple"}]),
    ("caleidoscopio", D, [{"efecto": "caleidoscopio", "giro": 30}]),
    ("pantalla_dividida (3)", D, [{"efecto": "pantalla_dividida", "paneles": 3, "inicios": [214, 280]}]),
    ("pantalla_dividida (4)", D, [{"efecto": "pantalla_dividida", "paneles": 4, "inicios": [214, 280, 152]}]),
    ("pip", D, [{"efecto": "pip", "inicio": 100.3}]),
    ("chispas", P, [{"efecto": "chispas", "al_beat": True, "cada": 2, "y": 0.55}]),
    ("polvo", P, [{"efecto": "polvo", "cantidad": 1.5}]),
    ("confeti", P, [{"efecto": "confeti"}], 6),
    ("estrellas", P, [{"efecto": "estrellas", "tasa": 8}]),
    ("lluvia", P, [{"efecto": "lluvia", "cantidad": 1.3}]),
    ("humo", P, [{"efecto": "humo"}]),
    ("speed_lines", P, [{"efecto": "speed_lines"}]),
    ("marco_manga", P, [{"efecto": "marco_manga", "al_beat": True, "cada": 2}]),
    ("rafagas_luz", P, [{"efecto": "rafagas_luz", "al_beat": True}]),
]
TRANS = ["glitch", "zoom_blur", "spin", "whip", "destello_cromatico", "light_leak", "diamante", "estrella",
         "pixel_disolver", "tinta"]
TEXTOS = [("maquina", "ESCRIBIENDO..."), ("glitch_texto", "SISTEMA HACKEADO"), ("contador", "+2,500 PTS"),
          ("temblor", "¡CUIDADO!"), ("caida", "NIVEL 4-1"), ("subrayado", "OBRA MAESTRA"), ("marco", "RÉCORD")]


def _musica(total: float) -> dict:
    tramos, en, c0 = [], 0.0, 4
    while en < total - 1e-6:
        c1 = min(88, c0 + (total - en) / 2.0)
        tramos.append({"compas_desde": c0, "compas_hasta": c1, "en": en} | ({"crossfade": 1.0} if en > 0 else {}))
        en += (c1 - c0) * 2.0
        c0 = 24
    return {"fuente": "musica", "bpm": 120, "primer_beat": 0.05, "beats_por_compas": 4, "tramos": tramos}


def _rotulo(ovs, t0, t1, n, nombre, cat):
    # un solo PNG por rótulo (la pasada final recibe una entrada por overlay; así se mantienen ~100)
    ovs.append({"texto": f"{n:02d}   {nombre}   ·   {cat}", "estilo": "rotulo", "t_in": t0, "t_out": t1,
                "anim": "punch", "pos": "barra_inferior"})


def plan_catalogo() -> dict:
    tl, ovs, t, n = [], [], 0.0, 0
    tl.append({"id": "intro", "tomas": [{"fuente": "B", "inicio": 186.0, "beats": 6, "efectos": [
        {"efecto": "ken_burns", "zoom_ini": 1.0, "zoom_fin": 1.12}, {"efecto": "polvo"}]}]})
    ovs.append({"texto": "CATÁLOGO DE EFECTOS", "estilo": "titulo", "t_in": 0.3, "t_out": 3.0, "anim": "slam", "pos": "centro"})
    t = 3.0
    for k, item in enumerate(CATALOGO):
        nombre, cat, efs = item[:3]
        beats = item[3] if len(item) > 3 else 4
        n += 1
        d = beats * 0.5
        tl.append({"id": f"e{n:02d}", "tomas": [{"fuente": "B", "inicio": BUENOS[k % len(BUENOS)], "beats": beats,
                                                 "efectos": efs}]})
        _rotulo(ovs, t, t + d, n, nombre, cat)
        t += d
    for k, tr in enumerate(TRANS):
        n += 1
        a, b = BUENOS[(k * 3) % len(BUENOS)], BUENOS[(k * 3 + 7) % len(BUENOS)]
        tl.append({"id": f"t{n:02d}a", "tomas": [{"fuente": "B", "inicio": a, "beats": 2}]})
        tl.append({"id": f"t{n:02d}b", "transicion": {"tipo": tr, "dur": 0.5},
                   "tomas": [{"fuente": "B", "inicio": b, "beats": 4}]})
        _rotulo(ovs, t, t + 3.0, n, f"transición {tr}", "TRANSICIÓN")
        t += 3.0
    for k, (anim, txt) in enumerate(TEXTOS):
        n += 1
        tl.append({"id": f"x{n:02d}", "tomas": [{"fuente": "B", "inicio": BUENOS[(k + 5) % len(BUENOS)], "beats": 6,
                                                 "efectos": [{"efecto": "rack_focus", "modo": "sale", "dur": 0.4,
                                                              "radio": 6}]}]})
        ovs.append({"texto": txt, "estilo": "grande", "t_in": t + 0.25, "t_out": t + 3.0, "anim": anim, "pos": "centro"})
        _rotulo(ovs, t, t + 3.0, n, f"texto {anim}", "TEXTO")
        t += 3.0
    tl.append({"id": "fin", "tomas": [{"fuente": "B", "inicio": 280.0, "beats": 4}]})
    ovs.append({"texto": "ELIGE TUS FAVORITOS", "estilo": "titulo", "tamano": 110, "t_in": t + 0.1, "t_out": t + 2.0,
                "anim": "slam", "pos": "centro"})
    t += 2.0
    plan = dict(BASE, titulo="Catálogo de efectos Dev-eyes Studio", timeline=tl, overlays=ovs, musica=_musica(t))
    plan["proyecto"] = dict(BASE["proyecto"], duracion=round(t, 3))
    return plan


def plan_presets() -> dict:
    tl, ovs = [], []
    secs = [
        ("intro_cinematica", [("B", 176.0, 8)], None),
        ("impacto", [("B", 214, 2), ("B", 280, 2), ("B", 176, 2), ("B", 238, 2)], None),
        ("climax_gamer", [("B", 250, 4), ("B", 225, 4), ("B", 238, 4)], "zoom_blur"),
        ("golpe_manga", [("B", 152, 2), ("B", 186, 2)], "destello_cromatico"),
        ("retro_arcade", [("B", 128.5, 6)], "pixel_disolver"),
        ("velocidad", [("B", 284, 6)], "whip"),
        ("recuerdo_vhs", [("B", 66, 4)], "glitch"),
        ("cierre_epico", [("B", 100.3, 12)], "light_leak"),
    ]
    t = 0.0
    for k, (preset, tomas, trans) in enumerate(secs):
        lst = [{"fuente": f, "inicio": i, "beats": b} for f, i, b in tomas]
        g = {"id": preset, "tomas": lst, "efectos": [preset]}
        if trans and k > 0:
            g["transicion"] = {"tipo": trans, "dur": 0.5}
        tl.append(g)
        d = sum(b for _, _, b in tomas) * 0.5
        ovs.append({"texto": f"preset  {preset}", "estilo": "rotulo", "t_in": t, "t_out": t + d, "anim": "punch",
                    "pos": "barra_inferior"})
        t += d
    ovs.append({"texto": "OBRA MAESTRA", "estilo": "titulo", "t_in": t - 3.6, "t_out": t, "anim": "caida", "pos": "centro"})
    ovs.append({"texto": "+2,500 PTS", "estilo": "grande", "tamano": 90, "t_in": 8.2, "t_out": 11.9, "anim": "contador",
                "pos": "arriba"})
    plan = dict(BASE, titulo="Demo de presets", timeline=tl, overlays=ovs, musica={
        "fuente": "musica", "bpm": 120, "primer_beat": 0.05, "beats_por_compas": 4,
        "tramos": [{"compas_desde": 20, "compas_hasta": 20 + t / 2, "en": 0.0}]})
    plan["proyecto"] = dict(BASE["proyecto"], duracion=round(t, 3))
    return plan


def escribir(dest: str | None = None) -> list:
    dest = dest or os.path.join(AQUI)
    out = []
    for nombre, p in (("catalogo_efectos.plan.json", plan_catalogo()), ("demo_presets.plan.json", plan_presets())):
        r = os.path.join(dest, nombre)
        with open(r, "w", encoding="utf-8") as fh:
            json.dump(p, fh, ensure_ascii=False, indent=1)
        out.append(r)
    return out


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    rutas = escribir()
    for r in rutas:
        print(r)
    if "--render" in argv:
        from videostudio.efectos.esquema import usar_schema_temporal
        from videostudio.engine import render
        usar_schema_temporal(os.path.join(tempfile.gettempdir(), "deveyes_schema_fx.json"))
        cual = [a for a in argv if not a.startswith("--")]
        for r in rutas:
            base = os.path.basename(r).replace(".plan.json", "")
            if cual and base not in cual:
                continue
            render(r, os.path.join(RAIZ, "salidas", base + ".mp4"),
                   cache_dir=os.environ.get("DEVEYES_CACHE_FX"), jobs=int(os.environ.get("DEVEYES_JOBS", "4")))


if __name__ == "__main__":
    main()
