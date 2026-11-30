# -*- coding: utf-8 -*-
"""Audio de producción (paquete M, ronda 2): lo que hizo el agente de sonido de la entrevista, para cualquier video.

- Voz: pasa-altos, reducción de ruido ligera, ecualizador, de-esser y compresor (ffmpeg); microfundidos de igual
  potencia (8–15 ms) en CADA corte; nivelación por hablante; −16 LUFS.
- Música editada al beat: entra en un tiempo fuerte y termina en el golpe final de la pista (o se compone para el
  video con `musica_original`, que cae exacto); de principio a fin.
- Ducking por envolvente de la voz + hueco de 1–4 kHz; swells en los remates; silencios dramáticos; pasa-bajos en freeze.
- Bus «evento visual → sonido»: cues, gráficos (`eventos_sonido` del Taller), luz, cámara (whips) y acciones de A2;
  desamontona (≤ 2 sonidos por 120 ms) y nada de campanitas, fanfarrias ni latidos en los últimos 3 s.
- Voz ≥ +10 dB sobre música+efectos en cada palabra (corrección iterativa en 300–4000 Hz); stems + mezcla.

Sin `audio_pro` en el plan, `activo()` es False y el motor usa el audio clásico (`engine/audio.py`): audio idéntico.

    from videostudio import audio_pro
    if audio_pro.activo(plan):
        wav, hit = audio_pro.render(plan, cache, log=print)     # stems en cache/audio_pro/<clave>/
        informe = audio_pro.verificar(audio_pro.carpeta_stems(wav))
"""
from __future__ import annotations

import os

from .esquema import DEFECTOS, PROHIBIDOS_SIEMPRE, normalizar
from .esquema import validar as _validar

FORMATO_EVENTOS = "deveyes-eventos-sonido/1"


def validar(spec, donde: str = "plan.audio_pro") -> list[str]:
    """Errores de la sección `audio_pro` del plan (lista vacía = válida)."""
    return _validar(spec, donde)


def activo(plan) -> bool:
    """True si el plan (Plan normalizado o dict crudo) trae `audio_pro` activo. `DEVEYES_AUDIO_PRO=0` lo apaga."""
    if str(os.environ.get("DEVEYES_AUDIO_PRO", "")).strip().lower() in ("0", "no", "false"):
        return False
    raw = plan if isinstance(plan, dict) else getattr(plan, "raw", None)
    if not isinstance(raw, dict):
        return False
    ap = raw.get("audio_pro")
    return isinstance(ap, dict) and ap.get("activo", True) is not False


def render(plan, cache, *, log=print) -> tuple[str, bool]:
    """WAV 48 kHz estéreo flotante de `plan.total` s ya a la sonoridad del plan (−14 LUFS por defecto, pico verdadero
    bajo el techo de `engine.audio.techo_nivel`). Stems e informe en `cache/audio_pro/<clave>/`. → (ruta, hit)."""
    from .mezcla import render as _render
    return _render(plan, cache, log=log)


def carpeta_stems(ruta_wav: str) -> str:
    """Carpeta de stems e informe de un WAV devuelto por `render`."""
    return os.path.dirname(os.path.abspath(ruta_wav))


def _como_plan(plan, ctx=None):
    """Plan normalizado a partir de un dict crudo (el crítico trabaja con `plan_raw`). `ctx` = {"base_dir": carpeta
    del proyecto}. Si el plan no carga (fuente que falta…), un plan mínimo: cues, gráficos y luz siguen sonando."""
    if not isinstance(plan, dict):
        return plan
    import copy
    import json
    import shutil
    import tempfile
    from types import SimpleNamespace
    base = (ctx.get("base_dir") if isinstance(ctx, dict) else getattr(ctx, "proyecto_dir", None)) or os.getcwd()
    d = copy.deepcopy(plan)
    for a, v in list((d.get("fuentes") or {}).items()):
        if isinstance(v, str) and not os.path.isabs(v):
            d["fuentes"][a] = os.path.join(base, v)
        elif isinstance(v, dict) and isinstance(v.get("ruta"), str) and not os.path.isabs(v["ruta"]):
            v["ruta"] = os.path.join(base, v["ruta"])
    tmp = tempfile.mkdtemp(prefix="deveyes_ap_")
    try:
        from ..engine.plan import cargar_plan
        ruta = os.path.join(tmp, "plan.json")
        with open(ruta, "w", encoding="utf-8") as fh:
            json.dump(d, fh, ensure_ascii=False)
        P, _ = cargar_plan(ruta)
        P.base_dir = base
        return P
    except Exception:  # noqa: BLE001 - plan a medias: lo mínimo para los eventos
        total = 0.0
        for g in plan.get("timeline") or []:
            for t in (g.get("tomas") or []) if isinstance(g, dict) else []:
                total += float(t.get("dur") or 0.0) if isinstance(t, dict) else 0.0
        pr = plan.get("proyecto") or {}
        return SimpleNamespace(raw=d, grupos=[], total=float(total), sfx=[], tramos=[], base_dir=base,
                               fps=int(pr.get("fps", 30)), VW=int(pr.get("ancho", 1080)), VH=int(pr.get("alto", 1920)),
                               mezcla={"lufs": -14, "tp": -1.5})
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def eventos_visuales(plan, ctx=None) -> list[dict]:
    """Lista final `deveyes-eventos-sonido/1` (desamontonada y sin prohibidos al final) que sonaría con este plan:
    [{t, tipo, fuerza, origen, sonido, gan_db, pan, prioridad, params?}]. `plan`: Plan normalizado o dict crudo (con
    `ctx={"base_dir": carpeta_del_proyecto}`). `ctx` puede traer también {"linea": ...}."""
    from .eventos import eventos_sonido
    P = _como_plan(plan, ctx)
    spec = normalizar((getattr(P, "raw", None) or {}).get("audio_pro"))
    son, _info = eventos_sonido(P, spec, ctx if isinstance(ctx, dict) and "linea" in ctx else None)
    return son


def informe(plan, cache) -> dict | None:
    """Informe de la última mezcla de este plan (None si aún no se mezcla): las claves de `verificar` arriba
    (`voz_sobre_resto_db_min`, `p05`, `palabras_bajo_umbral`, `lufs_i`, `tp`) + `musica`, `sfx`, `voz` y `carpeta`.
    Es lo que el crítico (P) lee como `extra["audio_pro"]` o desde `ia/revision/audio_pro.json`."""
    import json

    from . import eventos, mezcla
    P = _como_plan(plan)
    spec = normalizar(P.raw.get("audio_pro"))
    evs, info = eventos.recolectar(P)
    carpeta = os.path.join(cache.raiz, "audio_pro", mezcla.clave_render(P, spec, evs, info))
    ruta = os.path.join(carpeta, "informe.json")
    if not os.path.isfile(ruta):
        return None
    with open(ruta, encoding="utf-8") as fh:
        rep = json.load(fh)
    out = dict(rep.get("voz_sobre_resto") or {})
    out.update(lufs_i=rep.get("lufs_i"), tp=rep.get("tp"), musica=rep.get("musica"), sfx=rep.get("sfx"),
               voz=rep.get("voz"), avisos=rep.get("avisos"), carpeta=carpeta)
    return out


def verificar(ruta_stems: str) -> dict:
    """{voz_sobre_resto_db_min, p05, palabras_bajo_umbral [k], lufs_i, tp, ...} medido sobre los stems."""
    import json

    from .medidas import verificar as _v
    umbral = 10.0
    inf = os.path.join(ruta_stems, "informe.json")
    if os.path.isfile(inf):
        try:
            with open(inf, encoding="utf-8") as fh:
                umbral = float(((json.load(fh).get("voz_sobre_resto") or {}).get("umbral")) or 10.0)
        except (OSError, ValueError, TypeError):
            pass
    return _v(ruta_stems, umbral=umbral)


__all__ = ["validar", "activo", "render", "eventos_visuales", "verificar", "informe", "carpeta_stems", "normalizar",
           "DEFECTOS", "PROHIBIDOS_SIEMPRE", "FORMATO_EVENTOS"]
