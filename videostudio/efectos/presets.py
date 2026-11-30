# -*- coding: utf-8 -*-
"""Presets: combinaciones de efectos listas para usar por nombre.

En el plan: `"efectos": ["impacto"]` o `{"preset": "climax_gamer", "desde": 30, "hasta": 52}`.
Un preset acepta desde/hasta/t/al_beat/cada (se pasan a sus componentes) e `intensidad`, que escala
fuerza/intensidad/cantidad/opacidad de todos sus componentes.
"""
from __future__ import annotations

PRESETS = {
    "impacto": {
        "desc": "Golpe de corte: crash zoom + sacudón + flash + chispas + aberración cromática",
        "efectos": [
            ("crash_zoom", {"fuerza": 0.22, "retorno": True, "mantener": 0.12, "soltar": 0.45}),
            ("shake_impacto", {"fuerza": 26, "angulo": 70}),
            ("flash", {"intensidad": 0.75, "caida": 0.2}),
            ("chispas", {"y": 0.6, "cantidad": 1.4}),
            ("aberracion", {"fuerza": 0.9}),
            ("impact_frame", {"modo": "bn", "cuadros": 1}),
        ],
    },
    "climax_gamer": {
        "desc": "Clímax al beat: zoom pulsado, RGB split, LUT neón, bloom, estrellas y glitch cada compás",
        "efectos": [
            ("lut", {"nombre": "neon_gamer", "intensidad": 0.8}),
            ("bounce", {"fuerza": 0.05, "al_beat": True, "cada": 1}),
            ("rgb_split", {"fuerza": 10, "al_beat": True, "cada": 1}),
            ("bloom", {"umbral": 0.6, "fuerza": 0.55, "al_beat": True}),
            ("estrellas", {"tasa": 4, "al_beat": True, "cada": 2}),
            ("glitch", {"intensidad": 0.45, "al_beat": True, "cada": 4, "dur": 0.15}),
        ],
    },
    "intro_cinematica": {
        "desc": "Apertura de cine: LUT teal-orange, rack focus de entrada, paneo lento, grano, polvo y light leak",
        "efectos": [
            ("lut", {"nombre": "cine_teal_orange", "intensidad": 0.9}),
            ("ken_burns", {"zoom_ini": 1.02, "zoom_fin": 1.18, "x_ini": -0.4, "x_fin": 0.3, "curva": "ease_in_out"}),
            ("rack_focus", {"modo": "entra", "dur": 1.0, "radio": 16}),
            ("grano", {"fuerza": 7}),
            ("polvo", {"cantidad": 0.8}),
            ("light_leak", {"opacidad": 0.45, "paleta": "calida", "velocidad": 0.7}),
        ],
    },
    "cierre_epico": {
        "desc": "Final épico: LUT épico oscuro, dolly zoom, ráfagas de luz, halation, bloom y polvo dorado",
        "efectos": [
            ("lut", {"nombre": "epico_oscuro", "intensidad": 0.85}),
            ("dolly_zoom", {"fuerza": 0.45}),
            ("rafagas_luz", {"opacidad": 0.5}),
            ("halation", {"fuerza": 0.45}),
            ("bloom", {"fuerza": 0.45, "umbral": 0.65}),
            ("polvo", {"cantidad": 1.2, "color": "#FFD99A"}),
        ],
    },
    "retro_arcade": {
        "desc": "Máquina arcade: CRT con curvatura + LUT 8-bit + pixelado al beat",
        "efectos": [
            ("lut", {"nombre": "retro_8bit", "intensidad": 0.7}),
            ("crt", {"curvatura": 0.1}),
            ("pixelar", {"tamano": 20, "al_beat": True, "cada": 4, "dur": 0.15}),
        ],
    },
    "golpe_manga": {
        "desc": "Golpe estilo anime: impact frame + marco manga + speed lines + sacudón",
        "efectos": [
            ("impact_frame", {"modo": "bn", "cuadros": 2}),
            ("marco_manga", {"cuadros": 5}),
            ("speed_lines", {"hueco": 0.5, "opacidad": 0.7}),
            ("shake_impacto", {"fuerza": 22, "angulo": 0}),
            ("crash_zoom", {"fuerza": 0.15, "retorno": True, "blur": False}),
        ],
    },
    "recuerdo_vhs": {
        "desc": "Flashback VHS: VHS + LUT desvaído + frame skip",
        "efectos": [
            ("lut", {"nombre": "vhs_desvaido", "intensidad": 0.8}),
            ("vhs", {"intensidad": 0.8}),
            ("frame_skip", {"paso": 2}),
        ],
    },
    "velocidad": {
        "desc": "Sensación de velocidad: speed lines + zoom radial + motion blur + cámara en mano",
        "efectos": [
            ("speed_lines", {"hueco": 0.45, "opacidad": 0.6}),
            ("zoom_radial", {"fuerza": 0.07, "al_beat": True, "cada": 2, "dur": 0.2}),
            ("motion_blur", {"cuadros": 3}),
            ("camara_mano", {"fuerza": 8, "velocidad": 2.0}),
        ],
    },
}
