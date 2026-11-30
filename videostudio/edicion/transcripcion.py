# -*- coding: utf-8 -*-
"""Transcripción con tiempo y probabilidad por palabra -> `<proyecto>/ia/palabras/<alias>.json` (deveyes-palabras/1).

    from videostudio.edicion import transcribir
    doc = transcribir("media/entrevista.mp4", r"C:\\...\\proyectos\\X", "A", progreso=lambda f, d: print(f, d))
    doc["palabras"][0] -> {"i": 0, "p": "Ya", "a": 0.43, "b": 0.725, "prob": 0.75, "hablante": "h1"}

Receta (la de `alinear.py` de la entrevista, generalizada):
  1. ffmpeg decodifica a float32 mono 16 kHz alineado al contenedor (PyAV 19 choca con faster-whisper 1.2).
  2. Energía cada 10 ms; tramos de voz separados por silencios >= 0.12 s (umbral adaptativo; la entrevista: -40 dB).
  3. Cada tramo (±0.25 s) se transcribe aparte con faster-whisper (`word_timestamps=True`, beam 5, sin VAD, sin
     condicionar al texto anterior, `initial_prompt` con el vocabulario del proyecto). Los tramos muy cortos se juntan
     con el vecino para que whisper no invente.
  4. Se quedan solo las palabras cuyo centro cae en la zona propia del tramo (sin duplicados entre ventanas), se
     descartan las alucinaciones en silencio, se ordenan sin solapes y se ajustan a los bordes de la voz.
  5. Vocabulario (analysis/vocabulario.py), frases, silencios, muletillas, frases repetidas (mejor toma), hablantes
     (tono) y cambios de plano (scdet) para pegar los cortes.
Modelo: `modelo=` o `DEVEYES_WHISPER_EDICION` (por defecto `large-v3-turbo` en CUDA `int8_float16`); si no hay CUDA, hay
poca VRAM libre (< `DEVEYES_WHISPER_VRAM_MIN_MB`, 1100) o falla, `small` en CPU `int8` (`DEVEYES_WHISPER_EDICION_CPU`).
El modelo se queda cargado y se libera solo a los `DEVEYES_WHISPER_LIBERAR` s (90) sin uso (`liberar_modelo()` a mano).
"""
from __future__ import annotations

import os
import threading
import time

from . import analisis as an
from . import audio as au
from ._util import VERSION, clave, dir_cache, escribir_json, id_archivo, leer_json, r3, ruta_palabras

FORMATO = "deveyes-palabras/1"
MODELO_DEFECTO = "large-v3-turbo"
MODELO_CPU = "small"
RELLENO = 0.25            # s alrededor de cada tramo (alinear.py)
TRAMO_MIN = 0.6           # tramos más cortos se juntan con el vecino si el hueco es corto
JUNTAR_HUECO = 0.35
TROZO_MAX = 24.0

_lock = threading.RLock()
_cargados: dict = {}       # (nombre, dispositivo) -> modelo
_temporizador = None
_ULTIMO: dict = {}         # medidas de la última transcripción (para el HANDOFF / depuración)


# ---------------------------------------------------------------------------------------------- modelo
def _vram_libre_mb() -> float | None:
    try:
        import torch
        if torch.cuda.is_available():
            libre, _total = torch.cuda.mem_get_info()
            return libre / 2 ** 20
    except Exception:  # sin torch o sin CUDA: no se sabe
        return None
    return None


def _cuda_disponible() -> bool:
    if os.environ.get("DEVEYES_WHISPER_DISPOSITIVO", "auto").lower() == "cpu":
        return False
    try:
        import ctranslate2
        return ctranslate2.get_cuda_device_count() > 0
    except Exception:
        return False


def _cargar(nombre: str, dispositivo: str):
    if dispositivo == "cuda":
        from videostudio.voz.util import habilitar_dll_cuda, iniciar_cudnn_torch
        iniciar_cudnn_torch()       # cuDNN de torch antes que el de ctranslate2 (ver voz/util.py)
        habilitar_dll_cuda()
    from faster_whisper import WhisperModel
    ct = "int8_float16" if dispositivo == "cuda" else "int8"
    kw = {"device": dispositivo, "compute_type": ct}
    if dispositivo == "cpu":
        kw["cpu_threads"] = max(2, min(8, (os.cpu_count() or 4) - 1))
    try:
        return WhisperModel(nombre, local_files_only=True, **kw)
    except Exception:  # no está en la caché local: se intenta bajar (una vez)
        return WhisperModel(nombre, **kw)


def _programar_liberacion():
    global _temporizador
    seg = float(os.environ.get("DEVEYES_WHISPER_LIBERAR", "90") or 90)
    with _lock:
        if _temporizador is not None:
            _temporizador.cancel()
        if seg <= 0:
            _temporizador = None
            return
        _temporizador = threading.Timer(seg, liberar_modelo)
        _temporizador.daemon = True
        _temporizador.start()


def liberar_modelo() -> int:
    """Suelta los modelos cargados (libera la VRAM). Devuelve cuántos soltó."""
    global _temporizador
    with _lock:
        n = len(_cargados)
        _cargados.clear()
        if _temporizador is not None:
            _temporizador.cancel()
            _temporizador = None
    import gc
    gc.collect()
    return n


def _obtener_modelo(modelo: str | None = None) -> tuple:
    """(modelo, nombre, dispositivo, aviso|None). GPU con el modelo pedido; si no se puede, CPU con `small`."""
    nombre = modelo or os.environ.get("DEVEYES_WHISPER_EDICION") or MODELO_DEFECTO
    cpu = os.environ.get("DEVEYES_WHISPER_EDICION_CPU") or MODELO_CPU
    aviso = None
    with _lock:
        if _cuda_disponible():
            if (nombre, "cuda") in _cargados:
                return _cargados[(nombre, "cuda")], nombre, "cuda", None
            minimo = float(os.environ.get("DEVEYES_WHISPER_VRAM_MIN_MB", "1100") or 1100)
            libre = _vram_libre_mb()
            if libre is not None and libre < minimo:
                aviso = f"GPU con {libre:.0f} MB libres (< {minimo:.0f}): se transcribe con {cpu} en CPU"
            else:
                try:
                    m = _cargar(nombre, "cuda")
                    _cargados[(nombre, "cuda")] = m
                    return m, nombre, "cuda", None
                except Exception as e:  # DLL de cuBLAS/cuDNN, sin memoria...
                    aviso = f"whisper {nombre} no cargó en GPU ({str(e)[:120]}): se usa {cpu} en CPU"
        else:
            aviso = None if nombre == cpu else f"sin CUDA: se transcribe con {cpu} en CPU"
        if (cpu, "cpu") not in _cargados:
            _cargados[(cpu, "cpu")] = _cargar(cpu, "cpu")
        return _cargados[(cpu, "cpu")], cpu, "cpu", aviso


# ---------------------------------------------------------------------------------------------- tramos
def trozos_de(tramos: list, dur: float, *, relleno: float = RELLENO, tramo_min: float = TRAMO_MIN,
              juntar_hueco: float = JUNTAR_HUECO, maximo: float = TROZO_MAX) -> list:
    """Ventanas a transcribir: [(a_ventana, b_ventana, a_propia, b_propia)]. Cada tramo de voz con su relleno; los
    tramos cortos (< `tramo_min`) se juntan con el vecino si el hueco es < `juntar_hueco` s. La zona «propia» llega a
    la mitad del hueco con el vecino (una palabra se queda solo en la ventana donde cae su centro)."""
    grupos = []
    for a, b in tramos:
        if grupos:
            ga, gb = grupos[-1]
            corto = (gb - ga) < tramo_min or (b - a) < tramo_min
            if corto and a - gb < juntar_hueco and b - ga <= maximo:
                grupos[-1] = [ga, b]
                continue
        grupos.append([a, b])
    out = []
    for k, (a, b) in enumerate(grupos):
        pa = 0.0 if k == 0 else (grupos[k - 1][1] + a) / 2
        pb = dur if k == len(grupos) - 1 else (b + grupos[k + 1][0]) / 2
        out.append((max(0.0, a - relleno), min(dur, b + relleno) if dur else b + relleno, pa, pb))
    return out


def _filtrar_segmento(s) -> bool:
    """False = alucinación probable (sin voz, repetitiva)."""
    nsp = getattr(s, "no_speech_prob", 0.0) or 0.0
    lp = getattr(s, "avg_logprob", 0.0) or 0.0
    cr = getattr(s, "compression_ratio", 1.0) or 1.0
    return not ((nsp > 0.6 and lp < -1.0) or cr > 2.6)


def _transcribir_trozos(m, x, trozos: list, idioma: str | None, prompt: str | None, progreso=None) -> tuple:
    sr = au.SR
    pal, info_idioma = [], idioma
    t_ini = time.perf_counter()
    for k, (a, b, pa, pb) in enumerate(trozos):
        seg = x[int(a * sr):int(b * sr)]
        if len(seg) < int(0.1 * sr):
            continue
        segs, info = m.transcribe(seg, language=info_idioma, word_timestamps=True, beam_size=5,
                                  initial_prompt=prompt or None, vad_filter=False,
                                  condition_on_previous_text=False)
        for s in segs:              # la transcripción ocurre al iterar
            if not _filtrar_segmento(s):
                continue
            for w in (getattr(s, "words", None) or []):
                t0, t1 = a + float(w.start), a + float(w.end)
                c = (t0 + t1) / 2
                if not (pa <= c < pb):
                    continue
                txt = str(w.word).strip()
                if txt:
                    pal.append({"p": txt, "a": t0, "b": t1, "prob": round(float(getattr(w, "probability", 1.0)), 3)})
        if info_idioma is None:
            info_idioma = getattr(info, "language", None) or "es"
        if progreso:
            progreso(0.1 + 0.75 * (k + 1) / max(1, len(trozos)), f"transcribiendo {k + 1}/{len(trozos)}")
    return pal, info_idioma, time.perf_counter() - t_ini


def _ajustar_a_voz(pal: list, tramos: list, db, umbral: float) -> list:
    """Quita palabras sin voz debajo (alucinaciones en silencio) y pega inicio/fin a los bordes de la voz: whisper
    suele empezar la primera palabra de una ventana en el relleno y alargar la última hacia el silencio."""
    import numpy as np
    if not tramos:
        return pal
    ta = np.array([t[0] for t in tramos])
    tb = np.array([t[1] for t in tramos])
    out = []
    for w in pal:
        c = (w["a"] + w["b"]) / 2
        j = int(np.searchsorted(ta, c, side="right")) - 1
        dentro = j >= 0 and c <= tb[j] + 0.15
        if not dentro and j + 1 < len(ta) and ta[j + 1] - c <= 0.15:
            j, dentro = j + 1, True
        if not dentro:
            i0 = min(len(db), int(w["a"] / au.PASO))
            i1 = min(len(db), max(i0 + 1, int(w["b"] / au.PASO)))
            voz = i1 > i0 and float(np.max(db[i0:i1])) >= umbral
            if not voz or w.get("prob", 1.0) < 0.5:
                continue
            out.append(dict(w))
            continue
        w = dict(w)
        if w["a"] < ta[j] - 0.03:
            w["a"] = float(ta[j]) - 0.03
        if w["b"] > tb[j] + 0.06:
            w["b"] = float(tb[j]) + 0.06
        if w["b"] <= w["a"]:
            w["b"] = w["a"] + 0.05
        out.append(w)
    return out


def _vocabulario(pal: list, carpeta: str | None) -> tuple[list, str | None, int]:
    try:
        from videostudio.analysis import vocabulario as V
        terms = V.cargar(carpeta)
    except Exception:  # vocabulario opcional: sin él, sin prompt ni corrección
        return pal, None, 0
    prompt = V.prompt_inicial(terms) if terms else None
    if not pal or not terms:
        return pal, prompt, 0
    nuevas, cambios = V.corregir_palabras([[w["a"], w["b"], w["p"]] for w in pal], terms)
    if not cambios:
        return pal, prompt, 0
    out = []
    for a, b, p in nuevas:
        ps = [w.get("prob", 1.0) for w in pal if w["a"] >= a - 1e-6 and w["b"] <= b + 1e-6]
        out.append({"p": p, "a": a, "b": b, "prob": round(min(ps), 3) if ps else 1.0})
    return out, prompt, cambios


# ---------------------------------------------------------------------------------------------- pública
def transcribir(ruta: str, carpeta_proyecto: str, alias: str, *, modelo: str | None = None, progreso=None,
                idioma: str | None = None, forzar: bool = False) -> dict:
    """Transcribe `ruta` y escribe `<carpeta_proyecto>/ia/palabras/<alias>.json`. Devuelve el documento."""
    ruta = os.path.abspath(ruta)
    if not os.path.isfile(ruta):
        raise FileNotFoundError(f"no existe {ruta}")
    idioma = idioma or os.environ.get("DEVEYES_WHISPER_IDIOMA") or "es"
    idioma = None if idioma == "auto" else idioma
    nombre_pedido = modelo or os.environ.get("DEVEYES_WHISPER_EDICION") or MODELO_DEFECTO
    if not _cuda_disponible():          # sin CUDA (o CPU forzada) el modelo efectivo es el de CPU
        nombre_pedido = os.environ.get("DEVEYES_WHISPER_EDICION_CPU") or MODELO_CPU
    try:
        from videostudio.analysis import vocabulario as V
        voc = V.huella(V.cargar(carpeta_proyecto))
    except Exception:  # vocabulario opcional
        voc = ""
    k = clave("palabras", FORMATO, id_archivo(ruta), nombre_pedido, idioma, voc, RELLENO, TRAMO_MIN, JUNTAR_HUECO,
              TROZO_MAX)
    f_cache = os.path.join(dir_cache("palabras"), f"{k}.json")
    doc = None if forzar else leer_json(f_cache)
    if progreso:
        progreso(0.02, "audio")
    if doc is None:
        doc = _transcribir_nuevo(ruta, carpeta_proyecto, modelo, idioma, progreso)
        # un respaldo (p. ej. small en CPU porque la GPU estaba llena) no se guarda con la clave del modelo pedido:
        # la próxima vez se vuelve a intentar con el bueno
        if doc.get("modelo") in (None, nombre_pedido) or not doc.get("palabras"):
            escribir_json(f_cache, doc, indent=None)
    doc = dict(doc)
    doc["medio"] = alias
    try:
        rel = os.path.relpath(ruta, carpeta_proyecto)
        doc["ruta"] = rel.replace("\\", "/") if not rel.startswith("..") else ruta
    except ValueError:      # otra unidad
        doc["ruta"] = ruta
    escribir_json(ruta_palabras(carpeta_proyecto, alias), doc)
    if progreso:
        progreso(1.0, f"{len(doc.get('palabras', []))} palabras")
    return doc


def _transcribir_nuevo(ruta: str, carpeta: str, modelo: str | None, idioma: str | None, progreso) -> dict:
    t_total = time.perf_counter()
    info = au.info_medio(ruta)
    avisos = []
    planos = []
    if info.get("video"):
        try:
            planos = au.cambios_de_plano(ruta, info=info)
        except Exception as e:  # sin planos se corta igual (sin pegar a cambios de plano)
            avisos.append(f"no se pudieron detectar cambios de plano: {str(e)[:120]}")
    base = {"formato": FORMATO, "medio": "", "ruta": ruta, "version": VERSION, "dur": r3(info.get("dur") or 0.0),
            "fps": info.get("fps"), "planos": planos}
    if not info.get("audio"):
        return {**base, "modelo": None, "dispositivo": None, "idioma": idioma, "palabras": [], "frases": [],
                "silencios": [[0.0, r3(info.get("dur") or 0.0)]] if info.get("dur") else [], "muletillas": [],
                "repeticiones": [], "tramos_voz": [], "hablantes": {"n": 0}, "avisos": ["el medio no tiene audio"]}
    x = au.audio_16k(ruta, info=info)
    dur = len(x) / au.SR
    db = au.energia_db(x)
    umbral = au.umbral_voz(db)
    tramos = au.tramos_voz(db, umbral)
    trozos = trozos_de(tramos, dur, relleno=RELLENO, tramo_min=TRAMO_MIN, juntar_hueco=JUNTAR_HUECO, maximo=TROZO_MAX)
    pal, nombre, dispositivo, t_whisper, t_carga = [], None, None, 0.0, 0.0
    if trozos:
        if progreso:
            progreso(0.06, "cargando whisper")
        t_carga = time.perf_counter()
        m, nombre, dispositivo, aviso = _obtener_modelo(modelo)
        t_carga = time.perf_counter() - t_carga
        if aviso:
            avisos.append(aviso)
        _sin, prompt, _ = _vocabulario([], carpeta)
        try:
            pal, idioma, t_whisper = _transcribir_trozos(m, x, trozos, idioma, prompt, progreso)
        except RuntimeError as e:      # GPU sin memoria a media corrida -> CPU
            if dispositivo != "cuda":
                raise
            liberar_modelo()
            m = _cargar(os.environ.get("DEVEYES_WHISPER_EDICION_CPU") or MODELO_CPU, "cpu")
            nombre, dispositivo = os.environ.get("DEVEYES_WHISPER_EDICION_CPU") or MODELO_CPU, "cpu"
            avisos.append(f"whisper falló en GPU ({str(e)[:120]}): se transcribió con {nombre} en CPU")
            pal, idioma, t_whisper = _transcribir_trozos(m, x, trozos, idioma, prompt, progreso)
        _programar_liberacion()
        _ULTIMO.update({"carga_s": round(t_carga, 2), "whisper_s": round(t_whisper, 2), "dur_s": round(dur, 2),
                        "trozos": len(trozos), "modelo": nombre, "dispositivo": dispositivo})
    pal = _ajustar_a_voz(pal, tramos, db, umbral)
    pal, _prompt, cambios = _vocabulario(an.ordenar(pal), carpeta)
    pal = an.ordenar(pal)
    if progreso:
        progreso(0.9, "frases, muletillas y hablantes")
    fr = an.frases(pal)
    try:
        from . import hablantes
        hs, hinfo = hablantes.asignar(x, pal, fr)
    except Exception as e:  # la heurística de hablantes nunca tumba la transcripción
        hs, hinfo = ["h1"] * len(pal), {"n": 1, "metodo": "ninguno", "error": str(e)[:120]}
    for w, h in zip(pal, hs):
        w["hablante"] = h
    if hinfo.get("n") == 2:
        fr = an.frases(pal)
    mul = an.muletillas(pal)
    rep = an.repeticiones(pal, muletillas=mul, db=db)
    return {**base, "modelo": nombre, "dispositivo": dispositivo, "idioma": idioma,
            "palabras": [{"i": w["i"], "p": w["p"], "a": w["a"], "b": w["b"], "prob": w.get("prob", 1.0),
                          "hablante": w.get("hablante", "h1")} for w in pal],
            "frases": fr, "silencios": an.silencios(pal, dur, tramos), "muletillas": mul, "repeticiones": rep,
            "tramos_voz": tramos, "umbral_db": round(umbral, 1), "hablantes": hinfo,
            "vocabulario_cambios": cambios, "tiempo_s": round(time.perf_counter() - t_total, 2),
            "medidas": {"carga_modelo_s": round(t_carga, 2), "whisper_s": round(t_whisper, 2), "ventanas": len(trozos)},
            "avisos": avisos}


def ultima_medida() -> dict:
    """Tiempos de la última transcripción hecha en este proceso (carga del modelo, whisper, duración)."""
    return dict(_ULTIMO)
