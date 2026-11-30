# -*- coding: utf-8 -*-
"""Prepara las pistas de voz de una fuente de video, alineadas con su reloj (t=0 = primer cuadro).

    preparar_voz(ruta_video, cfg) -> {voz, resto, completo, tramos, origen, desfase_s, ...}

cfg (todas opcionales; es la entrada `voz.fuentes.<alias>` del plan):
    pista      índice de la pista de audio con la voz (0 = primera). null = elegir sola.
    separar    true = aislar la voz con Demucs; false = la pista ya es solo voz; null = decidir solo.
    externo    ruta de un audio grabado aparte (celular, grabadora); se sincroniza por correlación.
    desfase    segundo del video donde empieza el externo (si falta, se calcula).
    limpiar    "afftdn" (defecto) | "noisereduce" | false.
    normalizar true (defecto): voz a -16 LUFS.
    compuerta  true (defecto si se separó): atenúa -40 dB lo que queda fuera de los tramos con voz.
"""
from __future__ import annotations

import json
import os
import threading

from .util import VozError, clave, decodificar, dir_cache, ff, id_archivo

CLAVES_CFG = ("pista", "separar", "externo", "desfase", "limpiar", "normalizar", "modelo", "dispositivo",
              "pista_externo", "compuerta")


def _tramos_de(ruta_wav: str, metodo: str = "auto") -> list:
    from .vad import detectar_voz
    x = decodificar(ruta_wav, sr=16000, alinear=False)
    return detectar_voz(x, 16000, metodo=metodo)


def _alinear_externo(ruta_ext: str, desfase: float, pista: int, cache_dir) -> str:
    k = clave("externo", id_archivo(ruta_ext), round(desfase, 6), pista)
    out = os.path.join(dir_cache("externo", cache_dir), f"{k}.wav")
    if os.path.exists(out):
        return out
    if desfase >= 0:
        af = f"adelay={desfase * 1000:.3f}:all=1"
    else:
        af = f"atrim=start={-desfase:.6f},asetpts=PTS-STARTPTS"
    tmp = out[:-4] + f".tmp{os.getpid()}_{threading.get_ident()}.wav"
    ff(["-i", ruta_ext, "-map", f"0:a:{pista}", "-vn", "-af", af, "-ac", 1, "-ar", 48000, "-c:a", "pcm_s16le", tmp],
       desc="alinear micrófono externo")
    os.replace(tmp, out)
    return out


def preparar_voz(ruta: str, cfg: dict | None = None, cache_dir: str | None = None, log=None) -> dict:
    from .limpiar import limpiar_voz
    from .pistas import elegir_pista_voz, extraer_pista, listar_pistas, perfil_pistas
    cfg = dict(cfg or {})
    k = clave("preparar3", id_archivo(ruta), {c: cfg.get(c) for c in CLAVES_CFG},
              id_archivo(cfg["externo"]) if cfg.get("externo") else None)
    f_info = os.path.join(dir_cache("preparado", cache_dir), f"{k}.json")
    if os.path.exists(f_info):
        with open(f_info, encoding="utf-8") as fh:
            info = json.load(fh)
        if all(os.path.exists(info[c]) for c in ("voz", "completo") if info.get(c)) and \
                (not info.get("resto") or os.path.exists(info["resto"])):
            info["desde_cache"] = True
            return info

    pistas = listar_pistas(ruta)
    info = dict(fuente=ruta, pistas=len(pistas))
    completo = extraer_pista(ruta, 0, cache_dir=cache_dir) if pistas else None
    info["completo"] = completo
    reduccion = cfg.get("limpiar", "afftdn")
    normalizar = cfg.get("normalizar", True)

    if cfg.get("externo"):
        ext = cfg["externo"]
        pe = int(cfg.get("pista_externo", 0))
        des = cfg.get("desfase")
        if des is None:
            if not pistas:
                raise VozError(f"{os.path.basename(ruta)} no tiene audio: da 'desfase' a mano para el externo")
            from .sincro import sincronizar
            s = sincronizar(ruta, ext, pista_video=int(cfg.get("pista") or 0), pista_externo=pe)
            des = s["desfase_s"]
            info["sincro"] = s
            if log:
                log(f"   micro externo {os.path.basename(ext)}: desfase {s['desfase_ms']:+.1f} ms "
                    f"(confianza {s['confianza']})")
        alineado = _alinear_externo(ext, float(des), pe, cache_dir)
        voz_cruda = alineado
        info.update(origen="externo", desfase_s=float(des), resto=completo)
        if cfg.get("separar"):
            from .separar import separar
            sep = separar(alineado, 0, modelo=cfg.get("modelo", "htdemucs"),
                          dispositivo=cfg.get("dispositivo", "auto"), cache_dir=cache_dir)
            voz_cruda = sep["voz"]
            info["separacion"] = {c: sep[c] for c in ("tiempo_s", "dur_s", "s_por_min", "dispositivo", "desde_cache")}
    else:
        if not pistas:
            raise VozError(f"{os.path.basename(ruta)} no tiene pistas de audio")
        pista, separar_ = cfg.get("pista"), cfg.get("separar")
        if pista is None or separar_ is None:
            if len(pistas) == 1:
                eleccion = dict(pista=0, separar=True, motivo="una sola pista")
            else:
                eleccion = elegir_pista_voz(perfil_pistas(ruta))
            info["eleccion"] = eleccion
            pista = eleccion["pista"] if pista is None else pista
            separar_ = eleccion["separar"] if separar_ is None else separar_
        if pista is None:
            raise VozError(f"{os.path.basename(ruta)}: no encontré audio con voz")
        pista = int(pista)
        info["pista"] = pista
        if separar_:
            from .separar import separar
            sep = separar(ruta, pista, modelo=cfg.get("modelo", "htdemucs"),
                          dispositivo=cfg.get("dispositivo", "auto"), cache_dir=cache_dir, log=log)
            voz_cruda, info["resto"] = sep["voz"], sep["resto"]
            info["origen"] = f"separada p{pista}"
            info["separacion"] = {c: sep[c] for c in ("tiempo_s", "dur_s", "s_por_min", "dispositivo", "desde_cache")}
        else:
            voz_cruda = extraer_pista(ruta, pista, canales=1, cache_dir=cache_dir)
            otras = [p["pista"] for p in pistas if p["pista"] != pista]
            info["resto"] = extraer_pista(ruta, otras[0], cache_dir=cache_dir) if otras else None
            info["origen"] = f"pista {pista}"

    if info.get("separacion"):
        from .vad import detectar_voz_separada
        mezcla = alineado if info.get("origen") == "externo" else ruta
        tramos_crudos = detectar_voz_separada(decodificar(voz_cruda, sr=16000, alinear=False),
                                              decodificar(mezcla, sr=16000, pista=0 if mezcla != ruta else pista,
                                                          alinear=mezcla == ruta))
    else:
        tramos_crudos = _tramos_de(voz_cruda)
    compuerta = cfg.get("compuerta", bool(info.get("separacion")))
    info["voz"] = limpiar_voz(voz_cruda, reduccion=reduccion, normalizar=normalizar, tramos_voz=tramos_crudos,
                              cache_dir=cache_dir, usar_compuerta=compuerta,
                              pasa_altos=not info.get("separacion"))
    info["tramos"] = tramos_crudos
    info["voz_s"] = round(sum(b - a for a, b in tramos_crudos), 2)
    with open(f_info, "w", encoding="utf-8") as fh:
        json.dump(info, fh, ensure_ascii=False)
    info["desde_cache"] = False
    return info
