# -*- coding: utf-8 -*-
"""Planes sintéticos con TODO lo que la IA puede escribir (bien, a medias o raro) para las pruebas de robustez
(test_robustez.py y el fuzz completo con render y exportación).

    carpeta = crear_proyecto_sintetico(tmp)          # medios chiquitos generados con ffmpeg/PIL + analisis.json
    for nombre, plan, formato in casos(carpeta): ...

Los planes duran ~3 s y son de 640x360 (o 360x640 / 480x480) para que el render sea rápido.
"""
from __future__ import annotations

import copy
import json
import os
import subprocess

_W = {"16:9": (640, 360), "9:16": (360, 640), "1:1": (480, 480)}


def _ff(*a):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *a], check=True)


def crear_proyecto_sintetico(carpeta: str, formato: str = "16:9", con_videos: bool = True) -> str:
    """Proyecto mínimo en `carpeta`: videos A y B (8 s), música M1 (12 s, 120 BPM), logo, img1, personaje M y un
    sfx propio (sfx.wav). Devuelve la carpeta."""
    from PIL import Image, ImageDraw
    from videostudio.pipeline.proyecto import Proyecto
    os.makedirs(carpeta, exist_ok=True)
    med = os.path.join(carpeta, "_medios")
    os.makedirs(med, exist_ok=True)
    va, vb, mus, sfx = (os.path.join(med, n) for n in ("a.mp4", "b.mp4", "m.wav", "sfx.wav"))
    if con_videos:
        for v, src in ((va, "testsrc2"), (vb, "smptebars")):
            if not os.path.isfile(v):
                _ff("-f", "lavfi", "-i", f"{src}=s=320x180:r=30:d=8", "-f", "lavfi", "-i", "sine=f=440:d=8",
                    "-shortest", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", v)
    if not os.path.isfile(mus):
        _ff("-f", "lavfi", "-i", "sine=f=220:d=12", "-ar", "44100", mus)
    if not os.path.isfile(sfx):
        _ff("-f", "lavfi", "-i", "sine=f=880:d=0.3", "-ar", "44100", sfx)
    logo, img1, pj = (os.path.join(med, n) for n in ("logo.png", "img1.png", "M.png"))
    if not os.path.isfile(logo):
        Image.new("RGBA", (400, 130), (255, 210, 63, 255)).save(logo)
        Image.new("RGB", (320, 180), (40, 90, 160)).save(img1)
        im = Image.new("RGBA", (120, 240), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.ellipse((30, 10, 90, 70), fill=(230, 200, 160, 255))
        d.rectangle((35, 70, 85, 180), fill=(200, 40, 40, 255))
        d.rectangle((35, 180, 55, 238), fill=(30, 30, 90, 255))
        d.rectangle((65, 180, 85, 238), fill=(30, 30, 90, 255))
        im.save(pj)
    if not os.path.isfile(os.path.join(carpeta, "proyecto.json")):
        p = Proyecto.crear("Fuzz", carpeta)
        if con_videos:
            p.agregar_medio(va, rol="video")
            p.agregar_medio(vb, rol="video")
        p.agregar_medio(mus, rol="musica")
        p.agregar_medio(logo, rol="logo")
        p.agregar_medio(img1, rol="imagen")
        p.agregar_medio(pj, rol="personaje", nota="M")
        p.guardar_cuestionario({"tipo_video": "epico", "formato": formato, "nombre": "Fuzz TV",
                                "texto_cierre": "PRONTO", "color_principal": "#FFD23F"})
        segs = lambda a: [{"id": f"{a}#{i:03d}", "t0": i * 2.0, "t1": i * 2.0 + 1.8, "punt": 0.9 - i * 0.05,
                           "mov": 0.5, "pico": i * 2.0 + 1.0} for i in range(4)]
        medios = []
        if con_videos:
            for a, r in (("A", va), ("B", vb)):
                medios.append({"id": a, "tipo": "video", "ruta": r, "nombre": os.path.basename(r), "dur": 8.0,
                               "meta": {"video": {"w": 320, "h": 180}},
                               "analisis": {"segmentos": segs(a), "muertos": [], "w": 320, "h": 180, "dur": 8.0,
                                            "crop": None}})
        medios.append({"id": "M1", "tipo": "audio", "ruta": mus, "nombre": "m.wav", "dur": 12.0,
                       "analisis": {"bpm": 120.0, "primer_beat": 0.0, "primer_downbeat": 0.0, "beats_por_compas": 4,
                                    "dur": 12.0, "compas_s": 2.0, "secciones": [], "golpes": [], "silencios": []}})
        with open(os.path.join(carpeta, "analisis.json"), "w", encoding="utf-8") as fh:
            json.dump({"version": "de-analisis/1.0", "carpeta_salida": carpeta, "medios": medios}, fh)
    return carpeta


def _base(formato="16:9") -> dict:
    W, H = _W[formato]
    return {"formato": "deveyes/plan@1", "proyecto": {"ancho": W, "alto": H, "fps": 30, "duracion": 3},
            "musica": {"fuente": "M1", "tramos": [{"compas_desde": 0, "compas_hasta": 2, "en_compas": 0}]},
            "timeline": [{"id": "g1", "tomas": [{"fuente": "A", "inicio": 1, "dur": 1.5},
                                                {"fuente": "B", "inicio": 2, "dur": 1.5}]}],
            "overlays": [{"texto": "HOLA", "t_in": 0.2, "t_out": 2.0, "pos": "centro"}],
            "sfx": [{"tipo": "boom", "t": 1.0}]}


def _con(**kw) -> dict:
    p = _base(kw.pop("_formato", "16:9"))
    for k, v in kw.items():
        if v is _QUITAR:
            p.pop(k, None)
        else:
            p[k] = v
    return p


_QUITAR = object()
GUION = {"preset": "dialogo", "fondo": "transparente", "estilo": "pixel", "musica": "ninguna", "camara": "fija",
         "personajes": [{"id": "M", "rig": "pj:M", "lado": 0.3, "voz": "grave"}, {"id": "N", "lado": "der"}],
         "dialogos": [["M", "HOLA"], {"quien": "N", "texto": "¿QUÉ?", "emocion": "grito", "t": 1.2}],
         "acciones": [{"t": 0, "quien": "M", "hace": "idle", "dur": 1}]}


def _escena(g: dict, **ov) -> dict:
    return {"id": "esc", "guion": g, "t_in": 0, "t_out": 3, "pista": 2, **ov}


def casos(carpeta: str | None = None) -> list[tuple[str, object, str]]:
    """[(nombre, plan, formato)]. `carpeta` = proyecto sintético (para rutas del sfx propio)."""
    sfx_wav = os.path.join(carpeta or ".", "_medios", "sfx.wav").replace("\\", "/")
    C = []

    def c(nombre, plan, formato="16:9"):
        C.append((nombre, plan, formato))
    c("base", _base())
    # ---------------------------------------------------------------- sfx
    c("sfx_archivo_y_sintetizados", _con(sfx=[{"tipo": "boom", "t": 1}, {"archivo": sfx_wav, "t": 0.5},
                                              {"archivo": sfx_wav, "t": 2, "volumen": 0.4}, {"tipo": "golpe", "t": 2.5}]))
    c("sfx_raros", _con(sfx=[{"t": 1}, {"tipo": "explosion", "t": 1}, {"tipo": "whoosh", "t": "1.5"},
                             {"tipo": "riser", "t": "beat:2"}, {"tipo": "hit"}, "boom", None, {"archivo": "", "t": 1},
                             {"tipo": "boom", "t": -3}, {"tipo": "hit", "t": 1, "volumen": "fuerte"}]))
    c("sfx_no_lista", _con(sfx={"tipo": "boom", "t": 1}))
    c("sfx_archivo_inexistente", _con(sfx=[{"archivo": "no/existe.wav", "t": 1}]))
    # ---------------------------------------------------------------- escenas (guion)
    c("escena_guion_pj", _con(overlays=[_escena(copy.deepcopy(GUION))]))
    g = copy.deepcopy(GUION)
    g.update(estilo="comic", dialogos=[{"quien": "M", "texto": "Pienso…", "tipo": "pensamiento"},
                                       ["N", "¡Hola!", "amor"]], camara=[{"t": 0, "zoom": 1}, {"t": 2, "zoom": 1.4, "a": "M"}])
    c("escena_globos_comic_camara", _con(overlays=[_escena(g)]))
    c("escena_3d", _con(overlays=[_escena({"preset": "presentacion", "fondo": "noche", "musica": "ninguna",
                                           "personajes": [{"id": "Z", "modelo": "3d:zorro"}],
                                           "acciones": [{"t": 0.2, "quien": "Z", "hace": "caminar", "dur": 1}]})]))
    c("escena_aparicion_firma", _con(overlays=[_escena({"preset": "presentacion", "fondo": "#123456", "musica": "ninguna",
                                                       "efectos": [{"tipo": "aparicion", "imagen": "logo", "descripcion": "sello", "t": 0.3},
                                                                   {"tipo": "firma", "texto": "Carlos", "descripcion": "elegante dorada", "t": 1},
                                                                   "confeti", {"t": 2}, {"tipo": "noexiste"}, {"tipo": "flash", "t": "beat:3"}],
                                                       "titulo": "TV"})]))
    c("escena_guion_raro_str", _con(overlays=[_escena("una escena romántica")]))
    c("escena_guion_lista", _con(overlays=[_escena([{"preset": "dialogo"}])]))
    c("escena_campos_raros", _con(overlays=[_escena({"preset": "noexiste", "fondo": "A@1.5", "personajes": ["M", None, 5, {"lado": "izq"}],
                                                    "dialogos": [["M"], {"quien": "M"}, {"texto": 3}, "hola", ["pj:M", "Hola", None]],
                                                    "acciones": [{"hace": "saltar"}, {"quien": "M", "t": "beat:4", "hace": "saltar", "a": "N"},
                                                                 {"quien": "M", "hacia": "xx", "dur": "2"}, "brincar", None],
                                                    "efectos": "corazones", "camara": 7, "musica": 3, "sonidos": ["boom", {"tipo": "moneda", "t": "x"}]})]))
    c("escena_copia_tinte", _con(overlays=[_escena({"preset": "romantica", "fondo": "atardecer", "musica": "romantica",
                                                   "personajes": [{"id": "M", "medio": "img1"}, {"id": "M2", "copia_de": "M", "tinte": "#ff0000"}],
                                                   "dialogos": [["M", "Hola"], ["M2", "Hola"]]})]))
    c("escena_sin_tiempos", _con(overlays=[{"guion": copy.deepcopy(GUION)}]))
    c("escena_escrita_a_mano", _con(overlays=[{"escena": {"formato": "deveyes/escena@1", "ancho": 640, "alto": 360,
                                                           "duracion": 2, "actores": [{"id": "t", "tipo": "texto", "x": 320, "y": 180,
                                                                                       "params": {"texto": "HOLA"}}]},
                                               "t_in": 0, "t_out": 2}]))
    # ---------------------------------------------------------------- clips libres, secuencias, máscaras
    c("clips_libres_v2_a2", _con(clips=[{"id": "v", "pista": 1, "fuente": "B", "inicio": 0, "en": 0.5, "dur": 1.5, "escala": 0.5},
                                        {"id": "i", "tipo": "imagen", "pista": 2, "fuente": "img1", "en": 1, "dur": 1},
                                        {"id": "au", "tipo": "audio", "pista": 2, "fuente": "M1", "inicio": 0, "en": 0, "dur": 2},
                                        {"id": "aj", "tipo": "ajuste", "pista": 3, "en": 2, "dur": 0.8, "ajuste": {"byn": True}}]))
    c("clips_raros", _con(clips=[{"fuente": "B"}, {"id": "x", "pista": "2", "fuente": "A", "en": "1", "dur": "1"},
                                 {"id": "y", "tipo": "raro", "pista": 0, "fuente": "Z", "en": 0, "dur": 0}, None, "clip"]))
    c("secuencia_anidada", _con(secuencias=[{"id": "s", "nombre": "Sub", "timeline": [{"tomas": [{"fuente": "B", "inicio": 0, "dur": 1}]}]}],
                                clips=[{"id": "n", "tipo": "secuencia", "secuencia": "s", "pista": 1, "inicio": 0, "en": 1, "dur": 1}]))
    c("secuencia_inexistente", _con(clips=[{"id": "n", "tipo": "secuencia", "secuencia": "nope", "pista": 1, "en": 1, "dur": 1}]))
    c("mascaras_y_fusion", _con(clips=[{"id": "g", "pista": 1, "fuente": "B", "inicio": 0, "en": 0.5, "dur": 2, "fusion": "multiplicar",
                                        "mascaras": [{"tipo": "rect", "x": 0, "y": 0, "w": 0.5, "h": 1},
                                                     {"tipo": "elipse", "x": 0.5, "y": 0.2, "w": 0.3, "h": 0.3, "feather": 5, "invertir": True},
                                                     {"tipo": "pluma", "puntos": [[0.1, 0.1], [0.9, 0.1], [0.5, 0.9]]}]},
                                       {"id": "h", "pista": 2, "fuente": "A", "inicio": 0, "en": 0, "dur": 1, "fusion": "pantalla"}]))
    c("mascaras_raras", _con(clips=[{"id": "g", "pista": 1, "fuente": "B", "en": 0, "dur": 1, "fusion": "noexiste",
                                     "mascaras": [{"tipo": "pluma"}, {"tipo": "rect"}, "x"]}]))
    # ---------------------------------------------------------------- efectos y plugins
    c("plugins_version", _con(efectos=[{"efecto": "de.lente_crt@1.0.0", "desde": 0.5, "hasta": 2}],
                              timeline=[{"id": "g1", "tomas": [{"fuente": "A", "inicio": 1, "dur": 1.5}]},
                                        {"id": "g2", "transicion": {"tipo": "gl.circulo@1.0.0", "dur": 0.4},
                                         "tomas": [{"fuente": "B", "inicio": 2, "dur": 1.5}]}]))
    c("plugin_inexistente", _con(efectos=[{"efecto": "usr.noexiste@9.9.9"}]))
    c("efectos_con_tipo_y_raros", _con(efectos=[{"tipo": "glitch", "t": 1}, {}, "noexiste", {"preset": "impacto", "t": 1},
                                                {"efecto": "flash", "t": "beat:2"}, None, {"efecto": "shake_impacto", "desde": "1", "hasta": "2"}]))
    c("efectos_toma", _con(timeline=[{"id": "g", "tomas": [{"fuente": "A", "inicio": 1, "dur": 1.5,
                                                            "efectos": [{"efecto": "impact_frame", "modo": "rojo"}, {"tipo": "zoom_golpe"}, "vhs"]},
                                                           {"fuente": "B", "inicio": 0, "dur": 1.5, "efectos": "glitch"}]}]))
    # ---------------------------------------------------------------- formatos y proyecto
    c("formato_9_16", _base("9:16"), "9:16")
    c("formato_1_1", _base("1:1"), "1:1")
    c("proyecto_sin_videos", {"formato": "deveyes/plan@1", "proyecto": {"ancho": 640, "alto": 360, "fps": 30},
                              "timeline": [{"id": "g", "tomas": [{"fuente": "img1", "inicio": 0, "dur": 3}]}],
                              "overlays": [_escena(copy.deepcopy(GUION))]}, "sin_videos")
    # ---------------------------------------------------------------- campos faltantes y tipos raros
    c("sin_proyecto", _con(proyecto=_QUITAR))
    c("sin_timeline", _con(timeline=_QUITAR))
    c("timeline_vacio", _con(timeline=[]))
    c("nulos", _con(overlays=None, sfx=None, efectos=None, clips=None, flashes=None, musica=None))
    c("tipos_raros", _con(timeline=[{"id": "g", "tomas": [{"fuente": "A", "inicio": "1.5", "dur": "1.5"},
                                                          {"fuente": "B", "inicio": 0, "dur": 1.5, "velocidad": "1"}]},
                                    {"tomas": {"fuente": "A", "inicio": 0, "dur": 1}}, "grupo", None],
                          overlays=[{"texto": 2026, "t_in": "0.5", "t_out": "2"}, {"texto": "SIN TIEMPOS"},
                                    {"t_in": 1, "t_out": 2}, {"texto": "AL REVÉS", "t_in": 2, "t_out": 1}, "texto suelto", None]))
    c("duraciones_cero", _con(timeline=[{"id": "g", "tomas": [{"fuente": "A", "inicio": 0, "dur": 0},
                                                              {"fuente": "B", "inicio": 0, "dur": -1},
                                                              {"fuente": "B", "inicio": 0, "beats": 0},
                                                              {"fuente": "A", "inicio": 0, "dur": 2}]}]))
    c("musica_rara", _con(musica={"fuente": "NOPE", "bpm": 0, "tramos": [{"compas_desde": "0"}]}))
    c("musica_sin_bpm_beats", _con(musica={"fuente": "M1", "bpm": None}, sfx=[{"tipo": "boom", "t": "beat:3"}]))
    c("transiciones_raras", _con(timeline=[{"id": "a", "tomas": [{"fuente": "A", "inicio": 0, "dur": 1.5}]},
                                           {"id": "b", "transicion": "noexiste", "tomas": [{"fuente": "B", "inicio": 0, "dur": 1.5}]},
                                           {"id": "c", "transicion": {"dur": 0.3}, "tomas": [{"fuente": "A", "inicio": 3, "dur": 1}]}]))
    c("overlays_imagen", _con(overlays=[{"imagen": "logo", "ancho": 200, "t_in": 0, "t_out": 2},
                                        {"imagen": "nope", "t_in": 0, "t_out": 1}, {"imagen": "img1", "t_in": 1}]))
    c("flashes_raros", _con(flashes=[{"t": 1}, {"desde": 0, "hasta": 2, "cada": 0.5}, {"desde": 0, "hasta": 2, "cada": 0},
                                     {"t": "beat:2"}, {}, "flash"]))
    c("series", _con(timeline=[{"id": "g", "tomas": [{"serie": [["A", 0], ["B", 1], {"fuente": "A", "inicio": 2}], "dur": 0.5},
                                                     {"serie": [], "dur": 0.5}, {"serie": [["A"]], "dur": 0.5}]}]))
    c("ya_con_gusto", {**_base(), "_gusto": True})
    c("plan_vacio", {})
    c("plan_lista", [1, 2, 3])
    c("plan_texto", "no es un plan")
    return C


def plan_real_regresion() -> str | None:
    """Ruta del plan real que falló el 30-sep-2026 (KeyError 'tipo' en gusto), si existe."""
    r = os.path.join(os.path.dirname(__file__), "..", "..", "..", "proyectos", "Video_nuevo_30_09_10_23_a_m")
    r = os.path.abspath(r)
    return r if os.path.isfile(os.path.join(r, "ia", "plan_nuevo.json")) else None
