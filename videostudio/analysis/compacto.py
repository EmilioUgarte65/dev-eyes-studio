"""Resumen COMPACTO del análisis para el LLM (arreglos en vez de objetos: ~12-15 tokens por segmento)."""
from __future__ import annotations

import json
import os

LEYENDA = ("seg=[id,t0,t1,punt,mov,pico(,desc)]: tiempos en s del archivo fuente; punt=calidad de toma 0-1; "
           "mov=movimiento 0-1; pico=segundo con más acción. Tramos estáticos/negros omitidos. "
           "musica.secciones=[tipo,t0,t1,energia]; beat0=primer beat; downbeat0=primer tiempo fuerte.")


def leyenda_mapa(perfil: str) -> str:
    from .perfiles import PERFILES
    p = PERFILES.get(perfil)
    return ("mapa=contenido por tramos 't0-t1 etiqueta conf «texto en pantalla»' (s de la fuente; conf 0-1, "
            "'?'=dudosa; EVITAR=no usar, sus segmentos ya no van en seg; punt ya pondera el contenido). Elige "
            "tomas por contenido: cubre los momentos clave y respeta la nota de cada medio."
            + (f" Perfil {p.id}: {p.descripcion}." if p else ""))


def _r(x, n=2):
    return round(float(x), n) if x is not None else None


def _medios_proyecto(analisis: dict) -> list[dict] | None:
    """medios_para_ia del proyecto dueño del análisis (carpeta_salida = carpeta del proyecto), si lo hay."""
    carpeta = analisis.get("carpeta_salida")
    if not carpeta or not os.path.isfile(os.path.join(carpeta, "proyecto.json")):
        return None
    try:
        from videostudio.pipeline.proyecto import Proyecto, medios_para_ia
        return medios_para_ia(Proyecto(carpeta))
    except Exception:
        return None


def compactar(analisis: dict, max_seg_por_video: int = 120, rutas_relativas_a: str | None = None,
              medios: list[dict] | None = None) -> dict:
    """Convierte el análisis completo en el resumen que se manda a Claude.

    Si un video tiene más de `max_seg_por_video` segmentos útiles, se quedan los de mayor
    puntuación (en orden cronológico).

    `medios` = pipeline.proyecto.medios_para_ia(proyecto); si no se pasa, se lee del proyecto de
    `analisis["carpeta_salida"]`. Con ellos cada video/música lleva su `rol` y la `nota` del usuario («¿cómo te
    gustaría usarlo?», solo si la escribió) y se agregan las imágenes (alias logo/img1…) y los audios de voz o
    efecto del proyecto, que el análisis no procesa.
    """
    base = rutas_relativas_a or analisis.get("carpeta_salida")
    videos, musica, imagenes = [], [], []
    con_voz = False
    perfil = None
    for m in analisis.get("medios", []):
        a = m.get("analisis") or {}
        if m["tipo"] == "video":
            utiles = [s for s in a.get("segmentos", []) if not s.get("muerto") and not s.get("evitar")]
            if len(utiles) > max_seg_por_video:
                top = sorted(utiles, key=lambda s: -s["punt"])[:max_seg_por_video]
                ids = {s["id"] for s in top}
                utiles = [s for s in utiles if s["id"] in ids]
            seg = []
            for s in utiles:
                fila = [s["id"], _r(s["t0"]), _r(s["t1"]), _r(s["punt"]), _r(s["mov"]), _r(s["pico"], 1)]
                if s.get("desc"):
                    fila.append(s["desc"])
                seg.append(fila)
            c = a.get("crop")
            mos = a.get("mosaicos") or []
            if base:
                mos = [os.path.relpath(p, base).replace("\\", "/") for p in mos]
            videos.append({
                "id": m["id"], "nombre": m["nombre"], "dur": _r(a.get("dur", m.get("dur"))),
                "res": f"{a.get('w')}x{a.get('h')}", "fps": a.get("fps"),
                "crop": f"{c['w']}x{c['h']}+{c['x']}+{c['y']}" if c else None,
                "escenas": a.get("n_escenas"),
                "muertos_s": _r(sum(x["t1"] - x["t0"] for x in a.get("muertos", [])), 1),
                "seg": seg, "mosaicos": mos,
            })
            cont = m.get("contenido") or {}
            if cont.get("lineas"):
                videos[-1]["mapa"] = cont["lineas"]
                perfil = cont.get("perfil") or perfil
            if m.get("voz"):   # voz del micro (videostudio/voz): sobrevive a un re-análisis
                from videostudio.voz.analisis import compactar_voz
                cv = compactar_voz({"dur": a.get("dur", m.get("dur")), **m["voz"]})
                if cv:
                    videos[-1].update(voz=cv["voz"], voz_s=cv["voz_s"])
                    if cv.get("dudosa"):
                        videos[-1]["voz_dudosa"] = True
                    con_voz = True
        elif m["tipo"] == "audio":
            if a.get("error"):
                musica.append({"id": m["id"], "nombre": m["nombre"], "error": a["error"]})
                continue
            musica.append({
                "id": m["id"], "nombre": m["nombre"], "dur": _r(a["dur"]), "bpm": a["bpm"],
                "beat0": _r(a["primer_beat"], 3), "downbeat0": _r(a.get("primer_downbeat"), 3),
                "compas_s": _r(a["compas_s"], 3),
                "secciones": [[s["tipo"], s["t0"], s["t1"], s["energia"]] for s in a.get("secciones", [])],
                "golpes": a.get("golpes", []),
                "silencios": [[s["t0"], s["t1"]] for s in a.get("silencios", [])],
            })
        elif m["tipo"] == "imagen":
            imagenes.append({"id": m["id"], "nombre": m["nombre"], "res": f"{m.get('w')}x{m.get('h')}"})
    extra_audio = []
    if medios is None:
        medios = _medios_proyecto(analisis)
    if medios:
        por_ruta = {os.path.normcase(str(m.get("ruta", "")).replace("/", os.sep)): m for m in medios}
        por_id = {m["id"]: os.path.normcase(str(m.get("ruta", "")).replace("/", os.sep))
                  for m in analisis.get("medios", []) if m.get("id")}
        vistos = set()
        for lista in (videos, musica, imagenes):
            for e in lista:
                mp = por_ruta.get(por_id.get(e["id"], ""))
                if mp:
                    vistos.add(id(mp))
                    e["rol"] = mp.get("rol")
                    if mp.get("nota"):
                        e["nota"] = mp["nota"]
        for mp in medios:
            if id(mp) in vistos or not mp.get("alias"):
                continue
            e = {"id": mp["alias"], "nombre": mp.get("nombre"), "rol": mp.get("rol")}
            if mp.get("nota"):
                e["nota"] = mp["nota"]
            if mp.get("tipo") == "imagen":
                if mp.get("res"):
                    e["res"] = mp["res"]
                imagenes.append(e)
            elif mp.get("tipo") == "audio":
                if mp.get("duracion"):
                    e["dur"] = mp["duracion"]
                extra_audio.append(e)
    leyenda = LEYENDA
    if medios:
        leyenda += (" rol=uso elegido por el usuario (logo, fondo, personaje, marca_agua, imagen; musica, voz, "
                    "efecto); nota=cómo quiere usarlo (respétala; sin nota decides tú). imagenes: alias en "
                    "fuentes, sirven como overlay o como toma fija con zoom (Ken Burns, inicio 0).")
    if con_voz:
        from videostudio.voz.analisis import LEYENDA_VOZ
        leyenda += " " + LEYENDA_VOZ
    if perfil:
        leyenda += " " + leyenda_mapa(perfil)
    out = {"v": "de-analisis-llm/1", "leyenda": leyenda, "videos": videos, "musica": musica}
    if perfil:
        out["perfil"] = perfil
    if imagenes:
        out["imagenes"] = imagenes
    if extra_audio:
        out["audios"] = extra_audio
    return out


def a_texto(compacto: dict) -> str:
    """JSON minificado (sin espacios) listo para incrustar en el prompt."""
    return json.dumps(compacto, ensure_ascii=False, separators=(",", ":"))


def tokens_aprox(texto: str) -> int:
    return len(texto) // 4
