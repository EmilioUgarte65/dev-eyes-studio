# -*- coding: utf-8 -*-
"""Elección de tomas: pedir varias tomas de una frase y quedarse con la mejor (la técnica de los teasers TV).

    from videostudio.voces import tomas
    gen = tomas.generador("narrador_fish")                     # o cualquier callable (texto, velocidad) -> audio
    r = tomas.mejores_tomas("[excited] ¡Atrápalo en TV Foco!", gen, n=6, hueco_s=2.4,
                            marca_fonetica={"TV Foco": "te ve foco"})
    r["ruta"]            # WAV 48 kHz mono, sin silencios de sobra (−50 dB, 60–80 ms de aire) y a −16 LUFS
    r["palabras"]        # [[palabra, t0, t1], ...] tal como las oyó whisper (segundos del WAV final)
    r["palabras_guion"]  # [[palabra, t0, t1], ...] con las palabras del guion (para amarrar los textos en pantalla)
    r["validas"], r["total"], r["elegida"], r["tomas"], r["aviso"]

    r = tomas.voz_con_tomas("[shouting] ¡Aguas!", "narrador_fish", n=3, hueco_s=0.9)   # igual que voces.voz(): va
                                                                                      # a la caché tts y al plan

Cómo se elige (whisper `small`, CPU int8, español). Una toma es válida si cumple todo:
  1. se entiende: parecido >= 0.85 (difflib sobre palabras normalizadas) contra el guion literal Y contra su forma
     fonética (marca_fonetica, y las siglas deletreadas: "TV" ~ "te ve");
  2. whisper no oye ninguna etiqueta ([excited], [shouting]...): si la oye, la toma «leyó el cue»;
  3. cabe en su hueco del video (duración de la voz <= hueco_s);
  4. sin silencios internos de más de 0.42 s;
  5. no corta la última sílaba (los últimos 30 ms quedan 18 dB por debajo del pico);
  6. tono con vida y sano: desviación de 1.2 a 9 semitonos (librosa.pyin; si no hay librosa no se mide);
  7. entonación: whisper pone "?" solo si el guion es pregunta.
Entre las válidas gana nota = tono_st + 2·logprob − 0.6·max(0, hueco − 0.2). Si ninguna es válida se usa la que tenga
menos fallas (pesadas) y mejor parecido, con aviso. Sin faster-whisper se elige por duración y nivel, y se avisa.
Las tomas se guardan en `.cache/voces/tomas/<clave>/`: volver a pedir lo mismo no vuelve a gastar.
"""
from __future__ import annotations

import difflib
import functools
import json
import os
import re
import subprocess
import unicodedata

import numpy as np

from .util import FFMPEG, SR, VocesError, clave, dir_cache, escribir_json, escribir_wav, leer_wav, remuestrear

UMBRAL_PARECIDO = 0.85
HUECO_INTERNO_MAX = 0.42      # s
COLA_MAX_DB = -18.0           # los últimos 30 ms deben quedar por debajo de esto (relativo al pico)
TONO_MIN_ST, TONO_MAX_ST = 1.2, 9.0
LUFS, TP_DB = -16.0, -1.5
MAX_TOMAS = 12
ETIQUETAS_CONOCIDAS = ("excited", "shouting", "whispering", "curious", "proud", "confident", "happy", "sad", "angry",
                       "calm", "surprised", "determined", "break", "pause", "emphasis", "laughing")
# peso de cada falla al elegir la «menos mala» cuando ninguna toma es válida
PESO_FALLA = {"no_se_entiende": 4, "leyo_etiqueta": 4, "cola_cortada": 3, "no_cabe": 2, "entonacion": 2,
              "hueco_interno": 1, "tono_plano": 1, "tono_raro": 1}
LETRAS = {"A": "a", "B": "be", "C": "ce", "D": "de", "E": "e", "F": "efe", "G": "ge", "H": "hache", "I": "i",
          "J": "jota", "K": "ka", "L": "ele", "M": "eme", "N": "ene", "Ñ": "eñe", "O": "o", "P": "pe", "Q": "cu",
          "R": "erre", "S": "ese", "T": "te", "U": "u", "V": "uve", "W": "doble u", "X": "equis", "Y": "ye", "Z": "zeta"}
_RECORTE = ("silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.06,areverse,"
            "silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.08,areverse,"
            "afade=t=in:d=0.008,areverse,afade=t=in:d=0.012,areverse")
_RE_ETIQUETA = re.compile(r"\[([^\]]*)\]")
_RE_SIGLA = re.compile(r"\b[A-ZÑ]{2,4}\b")
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


# ------------------------------------------------------------------ texto
def limpiar_etiquetas(texto: str) -> str:
    """Quita las etiquetas [..] (lo que la voz NO debe decir)."""
    return " ".join(_RE_ETIQUETA.sub(" ", texto or "").split())


def normalizar(texto: str) -> list[str]:
    """Palabras en minúsculas, sin acentos ni puntuación ni etiquetas."""
    t = unicodedata.normalize("NFKD", limpiar_etiquetas(texto).lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", t).split()


def deletrear(sigla: str) -> str:
    return " ".join(LETRAS.get(c, c.lower()) for c in sigla.upper())


def formas_objetivo(texto: str, marca_fonetica=None) -> list[list[str]]:
    """Formas aceptables de lo que se debe oír: literal, con la forma fonética de la marca y con siglas deletreadas."""
    base = limpiar_etiquetas(texto)
    pares = list(marca_fonetica.items()) if isinstance(marca_fonetica, dict) else [tuple(p) for p in marca_fonetica or []]
    con_marca = base
    for marca, fon in pares:
        con_marca = re.sub(re.escape(str(marca)), str(fon), con_marca, flags=re.IGNORECASE)
    candidatas = [base, con_marca]
    for t in (base, con_marca):
        if _RE_SIGLA.search(t):
            candidatas.append(_RE_SIGLA.sub(lambda m: deletrear(m.group(0)), t))
    out, vistas = [], set()
    for c in candidatas:
        f = normalizar(c)
        if f and tuple(f) not in vistas:
            vistas.add(tuple(f))
            out.append(f)
    return out


def parecido(oido: str, formas: list[list[str]]) -> float:
    p = normalizar(oido)
    return max((difflib.SequenceMatcher(None, f, p, autojunk=False).ratio() for f in formas), default=0.0)


def _palabras_de_etiqueta(texto: str, formas: list[list[str]]) -> set[str]:
    """Palabras que, si whisper las oye, significan que la toma leyó una etiqueta (y que el guion no dice)."""
    en_guion = {w for f in formas for w in f}
    tags = {w for e in _RE_ETIQUETA.findall(texto or "") for w in normalizar(e) if len(w) >= 4}
    return (tags | set(ETIQUETAS_CONOCIDAS)) - en_guion


def alinear_guion(texto: str, oidas: list) -> list[list]:
    """Pone a las palabras del guion (sin etiquetas, con su puntuación) los tiempos de las palabras oídas.
    Una palabra del guion puede ocupar varias oídas ("TV" -> "te ve"); las que whisper no oyó se reparten en el hueco."""
    from .tiempos import palabras_texto
    guion = palabras_texto(limpiar_etiquetas(texto))
    if not guion or not oidas:
        return []
    g = ["".join(normalizar(w)) for w in guion]
    o = ["".join(normalizar(w[0])) for w in oidas]
    out: list = [None] * len(guion)
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, g, o, autojunk=False).get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                out[i1 + k] = (float(oidas[j1 + k][1]), float(oidas[j1 + k][2]))
        elif tag == "replace":
            t0, t1 = float(oidas[j1][1]), float(oidas[j2 - 1][2])
            pesos = [max(1, len(g[i])) for i in range(i1, i2)]
            acc = t0
            for i, p in zip(range(i1, i2), pesos):
                d = (t1 - t0) * p / sum(pesos)
                out[i] = (acc, acc + d)
                acc += d
    i = 0
    while i < len(out):              # palabras sin tiempo: se reparten entre la anterior y la siguiente
        if out[i] is not None:
            i += 1
            continue
        j = i
        while j < len(out) and out[j] is None:
            j += 1
        a = out[i - 1][1] if i > 0 else (out[j][0] if j < len(out) else 0.0)
        b = out[j][0] if j < len(out) else a
        b = max(a, b)
        paso = (b - a) / (j - i)
        for k in range(i, j):
            out[k] = (a + paso * (k - i), a + paso * (k - i + 1))
        i = j
    return [[w, round(a, 3), round(b, 3)] for w, (a, b) in zip(guion, out)]


# ------------------------------------------------------------------ audio
def medir(x: np.ndarray, sr: int) -> dict:
    """Cuadros de 10 ms: duración de la voz, silencio interno más largo, cola (dB bajo el pico) y nivel medio."""
    x = np.asarray(x, dtype=np.float32).reshape(-1)
    hop = max(1, int(round(sr * 0.01)))
    win = hop * 3
    if len(x) < win * 2:
        return {"dur": len(x) / sr, "dur_total": len(x) / sr, "hueco": 0.0, "cola_db": 0.0, "nivel_db": -120.0}
    n = 1 + (len(x) - win) // hop
    idx = np.arange(win)[None, :] + hop * np.arange(n)[:, None]
    db = 20 * np.log10(np.sqrt(np.mean(x[idx] ** 2, axis=1)) + 1e-9)
    pico = float(db.max())
    sobre = db > pico - 32
    voz = np.flatnonzero(sobre)
    ini, fin = int(voz[0]), int(voz[-1])
    bajo = ~sobre[ini:fin + 1]
    mx = run = 0
    for b in bajo:                       # silencio interno más largo
        run = run + 1 if b else 0
        mx = max(mx, run)
    nivel = float(10 * np.log10(np.mean(10 ** (db[voz] / 10)) + 1e-12))
    return {"dur": (fin - ini) * hop / sr + win / sr, "dur_total": len(x) / sr, "hueco": mx * hop / sr,
            "cola_db": float(db[-3:].max() - pico), "nivel_db": nivel}


def tono_st(x16: np.ndarray) -> float | None:
    """Desviación del tono en semitonos (librosa.pyin, 70–700 Hz). None si no hay librosa."""
    try:
        import librosa
    except ImportError:
        return None
    try:
        f0, vo, _ = librosa.pyin(np.asarray(x16, dtype=np.float32), fmin=70, fmax=700, sr=16000, frame_length=1024,
                                 hop_length=160)
    except Exception:  # noqa: BLE001 - audio raro o librosa incompatible: el tono es opcional
        return None
    f = f0[vo & ~np.isnan(f0)]
    if len(f) <= 20:
        return 0.0
    return float(np.std(12 * np.log2(f / np.median(f))))


def _ffmpeg(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run([FFMPEG, "-hide_banner", "-nostdin", "-nostats", *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", creationflags=_NO_WINDOW)


def _json_loudnorm(stderr: str) -> dict | None:
    i = stderr.rfind("{")
    j = stderr.rfind("}")
    if i < 0 or j < i:
        return None
    try:
        return json.loads(stderr[i:j + 1])
    except ValueError:
        return None


def _sonoridad(entrada: str, filtro_previo: str = "") -> tuple[float, float] | None:
    """(LUFS integrados, pico real dBTP) medidos con loudnorm; None si no se pudo (silencio, error)."""
    f = f"{filtro_previo + ',' if filtro_previo else ''}loudnorm=I={LUFS}:TP={TP_DB}:LRA=11:print_format=json"
    p = _ffmpeg(["-i", entrada, "-af", f, "-f", "null", "-"])
    m = _json_loudnorm(p.stderr) if p.returncode == 0 else None
    try:
        i, t = float(m["input_i"]), float(m["input_tp"])
    except (TypeError, KeyError, ValueError):
        return None
    return (i, t) if np.isfinite(i) and np.isfinite(t) else None


def limpiar_y_normalizar(entrada: str, salida: str, lufs: float = LUFS, tp: float = TP_DB) -> dict:
    """Recorta silencios a −50 dB (deja 60 ms de aire al inicio y 80 ms al final, con fundidos de 8–12 ms) y normaliza
    a `lufs`: mide, aplica la ganancia exacta y, si los picos pasarían de `tp`, un limitador rápido sin corrimiento
    (`alimiter latency=1`, para no mover los tiempos de las palabras). Se mide la salida y se corrige una vez si hace
    falta. Escribe WAV 48 kHz mono PCM16. (loudnorm solo no llega: en clips de < 3 s trabaja lineal y el pico real lo
    deja 1–2 LU abajo, p. ej. −17.9 en vez de −16.)"""
    os.makedirs(os.path.dirname(os.path.abspath(salida)) or ".", exist_ok=True)
    tmp = salida + ".tmp.wav"
    medida = _sonoridad(entrada, _RECORTE)
    limite_db = tp - 1.0                       # límite por muestra con margen para los picos entre muestras

    def escribir(ganancia: float | None) -> str:
        if ganancia is None:                   # sin medida (casi silencio): loudnorm de una pasada
            f = f"{_RECORTE},loudnorm=I={lufs}:TP={tp}:LRA=11"
        else:
            f = f"{_RECORTE},aresample={SR},aformat=sample_fmts=flt,volume={ganancia:.3f}dB"
            if medida[1] + ganancia > limite_db:
                f += f",alimiter=limit={10 ** (limite_db / 20):.5f}:attack=1:release=60:level=0:latency=1"
        p = _ffmpeg(["-y", "-i", entrada, "-af", f, "-ar", str(SR), "-ac", "1", "-c:a", "pcm_s16le", tmp])
        if p.returncode != 0 or not os.path.isfile(tmp):
            raise VocesError(f"ffmpeg no pudo limpiar la toma: {p.stderr.strip()[-300:]}")
        return "loudnorm" if ganancia is None else ("limitador" if medida[1] + ganancia > limite_db else "lineal")

    g = None if medida is None else lufs - medida[0]
    tipo = escribir(g)
    final = _sonoridad(tmp)
    if g is not None and final and abs(final[0] - lufs) > 0.4:     # el limitador bajó algo de sonoridad: se corrige
        g += lufs - final[0]
        tipo = escribir(g)
        final = _sonoridad(tmp)
    os.replace(tmp, salida)
    return {"lufs": round(final[0], 2) if final else None, "pico_dbtp": round(final[1], 2) if final else None,
            "tipo": tipo, "ganancia_db": None if g is None else round(g, 2)}


# ------------------------------------------------------------------ transcripción
def _cargar_whisper(modelo: str):
    try:   # el mismo cargador que los subtítulos (inicializa cuDNN de torch antes de ctranslate2; caché compartida)
        from videostudio.voz.subtitulos import _modelo
        return _modelo(modelo, "cpu")
    except ImportError:
        pass
    return _whisper_propio(modelo)


@functools.lru_cache(maxsize=2)
def _whisper_propio(modelo: str):
    from faster_whisper import WhisperModel
    return WhisperModel(modelo, device="cpu", compute_type="int8")


def transcriptor_whisper(modelo: str = "small"):
    """Callable (audio_16k, palabras) -> {texto, logprob, palabras[[w,t0,t1]]}, o None si falta faster-whisper."""
    try:
        import faster_whisper  # noqa: F401
    except ImportError:
        return None

    def oir(x16: np.ndarray, palabras: bool = False) -> dict:
        segs, _ = _cargar_whisper(modelo).transcribe(np.asarray(x16, dtype=np.float32), language="es", beam_size=5,
                                                     word_timestamps=palabras, condition_on_previous_text=False)
        segs = list(segs)
        ws = [[w.word.strip(), round(float(w.start), 3), round(float(w.end), 3)]
              for s in segs for w in (s.words or [])] if palabras else []
        return {"texto": " ".join(s.text.strip() for s in segs).strip(),
                "logprob": float(np.mean([s.avg_logprob for s in segs])) if segs else -9.0, "palabras": ws}
    oir.nombre = f"faster-whisper {modelo} (CPU int8)"
    return oir


def _resolver_transcriptor(t):
    if t == "auto":
        return transcriptor_whisper(os.environ.get("DEVEYES_TOMAS_WHISPER") or "small")
    return t or None


# ------------------------------------------------------------------ evaluar y elegir
def evaluar(x: np.ndarray, sr: int, texto: str, formas: list[list[str]], *, oir=None, hueco_s: float | None = None,
            umbral: float = UMBRAL_PARECIDO, tono: bool = True) -> dict:
    """Métricas y fallas de una toma (sin decidir entre varias)."""
    x16 = remuestrear(np.asarray(x, dtype=np.float32).reshape(-1), sr, 16000)
    m = medir(x16, 16000)
    st = tono_st(x16) if tono else None
    r = {"dur": round(m["dur"], 3), "dur_total": round(m["dur_total"], 3), "hueco": round(m["hueco"], 3),
         "cola_db": round(m["cola_db"], 1), "nivel_db": round(m["nivel_db"], 1),
         "tono_st": None if st is None else round(st, 2)}
    fallas = []
    if hueco_s is not None and m["dur"] > float(hueco_s):
        fallas.append("no_cabe")
    if m["hueco"] > HUECO_INTERNO_MAX:
        fallas.append("hueco_interno")
    if m["cola_db"] >= COLA_MAX_DB:
        fallas.append("cola_cortada")
    if st is not None and st < TONO_MIN_ST:
        fallas.append("tono_plano")
    elif st is not None and st > TONO_MAX_ST:
        fallas.append("tono_raro")
    castigo_hueco = 0.6 * max(0.0, m["hueco"] - 0.2)
    if oir:
        o = oir(x16, False)
        pal = normalizar(o.get("texto", ""))
        par = parecido(o.get("texto", ""), formas)
        leyo = sorted({w for w in pal if w in _palabras_de_etiqueta(texto, formas)})
        entona = ("?" in o.get("texto", "")) == ("?" in texto)
        lp = float(o.get("logprob", -9.0))
        r.update(oido=o.get("texto", ""), parecido=round(par, 3), logprob=round(lp, 3), leyo_etiqueta=leyo,
                 entona=entona)
        if par < umbral:
            fallas.append("no_se_entiende")
        if leyo:
            fallas.append("leyo_etiqueta")
        if not entona:
            fallas.append("entonacion")
        nota = (st or 0.0) + 2.0 * lp - castigo_hueco
    else:
        nota = (st or 0.0) + 0.1 * m["nivel_db"] - castigo_hueco
    r.update(fallas=fallas, valida=not fallas, nota=round(nota, 3))
    return r


def elegir(tomas: list[dict]) -> tuple[dict, bool]:
    """(mejor, era_valida). Entre válidas, la de mejor nota; si no hay, la de menos fallas pesadas y mejor parecido."""
    validas = [t for t in tomas if t.get("valida")]
    if validas:
        return max(validas, key=lambda t: t["nota"]), True
    return min(tomas, key=lambda t: (sum(PESO_FALLA.get(f, 1) for f in t.get("fallas", [])),
                                     -t.get("parecido", 0.0), -t["nota"])), False


def _a_audio(r) -> tuple[np.ndarray, int]:
    if isinstance(r, (str, os.PathLike)):
        return leer_wav(str(r))
    if isinstance(r, tuple) and len(r) == 2:
        return np.asarray(r[0], dtype=np.float32).reshape(-1), int(r[1])
    if hasattr(r, "audio") and hasattr(r, "sr"):
        return np.asarray(r.audio, dtype=np.float32).reshape(-1), int(r.sr)
    raise VocesError("generar() debe devolver una ruta, (audio, sr) o una Sintesis")


def mejores_tomas(texto: str, generar, *, n: int = 3, hueco_s: float | None = None, marca_fonetica=None,
                  redacciones: list[str] | None = None, velocidades=(1.0, 1.1), carpeta: str | None = None,
                  salida: str | None = None, transcriptor="auto", umbral: float = UMBRAL_PARECIDO, tono: bool = True,
                  progreso=None) -> dict:
    """Genera `n` tomas (1–12; se reparten entre redacciones × velocidades), las evalúa, elige la mejor, la limpia y
    la normaliza. `generar(texto, velocidad)` devuelve una ruta, (audio, sr) o una Sintesis; si tiene atributo
    `clave` (str), las tomas se guardan en caché con ella. `marca_fonetica`: {"TV Foco": "te ve foco"} o pares.
    `transcriptor`: "auto" (faster-whisper si está), None (sin whisper) o un callable (audio_16k, palabras) -> dict."""
    texto = " ".join((texto or "").split())
    if not limpiar_etiquetas(texto):
        raise VocesError("Texto vacío")
    n = max(1, min(MAX_TOMAS, int(n)))
    textos = [texto] + [" ".join(t.split()) for t in (redacciones or []) if t and t.strip() and t.strip() != texto]
    vels = [round(float(v), 3) for v in (velocidades or (1.0,))]
    variantes = [(t, v) for t in textos for v in vels]
    pedidos = [(variantes[i % len(variantes)], i // len(variantes)) for i in range(n)]
    ident = getattr(generar, "clave", None) or f"{getattr(generar, '__module__', '')}." \
                                               f"{getattr(generar, '__qualname__', '')}@{id(generar)}"
    carpeta = carpeta or dir_cache(os.path.join("tomas", clave("tomas", ident, textos, vels)))
    os.makedirs(carpeta, exist_ok=True)
    oir = _resolver_transcriptor(transcriptor)
    formas = {t: formas_objetivo(t, marca_fonetica) for t in textos}
    tomas, errores, seguidas = [], [], 0
    for i, ((t, v), copia) in enumerate(pedidos):
        nombre = f"toma_{clave(t, v)[:10]}_v{int(round(v * 100))}_{copia}.wav"
        ruta = os.path.join(carpeta, nombre)
        if progreso:
            progreso(i, n + 1, f"Toma {i + 1} de {n}")
        if not (os.path.isfile(ruta) and os.path.getsize(ruta) > 1000):
            try:
                x, sr = _a_audio(generar(t, v))
            except VocesError as e:
                errores.append(str(e))
                seguidas += 1
                if seguidas >= 2:      # llave, saldo o red: no se insiste
                    break
                continue
            escribir_wav(ruta, x, sr)
        seguidas = 0
        x, sr = leer_wav(ruta)
        tomas.append({"toma": nombre, "ruta": ruta, "texto": t, "velocidad": v,
                      **evaluar(x, sr, t, formas[t], oir=oir, hueco_s=hueco_s, umbral=umbral, tono=tono)})
    if not tomas:
        raise VocesError("No se pudo generar ninguna toma" + (f": {errores[-1]}" if errores else ""))
    mejor, valida = elegir(tomas)
    if progreso:
        progreso(n, n + 1, "Limpiando y normalizando la toma elegida")
    salida = salida or os.path.join(carpeta, "elegida.wav")
    norm = limpiar_y_normalizar(mejor["ruta"], salida)
    y, sr_y = leer_wav(salida)
    if oir:
        o = oir(remuestrear(y, sr_y, 16000), True)
        palabras, fuente = o.get("palabras") or [], "whisper"
        palabras_guion = alinear_guion(mejor["texto"], palabras)
    else:
        from .tiempos import estimar
        palabras = [[p["texto"], p["t0"], p["t1"]] for p in estimar(limpiar_etiquetas(mejor["texto"]), y, sr_y)]
        palabras_guion, fuente = [list(p) for p in palabras], "estimados"
    avisos = []
    if not oir:
        avisos.append("faster-whisper no está instalado: se eligió por duración y nivel, sin comprobar que se entienda "
                      "el texto ni que no lea las etiquetas. Escúchala antes de usarla.")
    if not valida:
        avisos.append(f"Ninguna toma pasó todas las pruebas ({', '.join(mejor.get('fallas', []))}): se usó la menos "
                      "mala; revísala a mano o pide más tomas.")
    if errores:
        avisos.append(f"{len(errores)} toma(s) no se pudieron generar: {errores[-1]}")
    res = {"ruta": salida, "dur": round(len(y) / sr_y, 3), "sr": sr_y, "lufs": norm.get("lufs"),
           "pico_dbtp": norm.get("pico_dbtp"), "normalizacion": norm.get("tipo"), "texto": limpiar_etiquetas(mejor["texto"]),
           "texto_motor": mejor["texto"],
           "guion": texto, "velocidad": mejor["velocidad"], "toma": mejor["toma"], "palabras": palabras,
           "palabras_guion": palabras_guion, "tiempos": fuente,
           "elegida": {k: v for k, v in mejor.items() if k != "ruta"},
           "tomas": [{k: v for k, v in t.items() if k != "ruta"} for t in tomas],
           "validas": sum(1 for t in tomas if t.get("valida")), "total": len(tomas), "pedidas": n,
           "criterio": "whisper" if oir else "duracion_y_nivel",
           "transcriptor": (getattr(oir, "nombre", "propio") if oir else None),
           "aviso": " ".join(avisos) or None, "errores": errores, "carpeta": carpeta}
    escribir_json(os.path.join(carpeta, "tomas.json"), {k: v for k, v in res.items() if k != "palabras"})
    return res


# ------------------------------------------------------------------ con las voces del perfil
def generador(voz=None, *, emocion: str | None = None, opciones: dict | None = None):
    """Callable (texto, velocidad) -> (audio, sr) con una voz del perfil (id, personaje o definición en línea).
    Sin voz usa el narrador predeterminado (Fish si está configurado). No aplica los efectos de la voz."""
    from . import motores, nucleo, perfil
    d = nucleo.resolver_voz(voz if voz not in (None, "") else perfil.narrador_defecto())
    if d.get("origen") == "clonada":
        raise VocesError("Las voces clonadas no pasan por la elección de tomas: usa voces.voz (revisa el consentimiento)")
    m = motores.motor(d.get("motor", "kokoro"))
    disp = m.disponible()
    if not disp.get("ok"):
        raise VocesError(f"{m.nombre}: {disp.get('motivo')}")
    voz_motor = d.get("voz") or m.voz_defecto()
    if m.id == "fish" and not voz_motor:
        raise VocesError("Falta elegir la voz de Fish Audio")
    emo = (emocion or d.get("emocion")) if m.capacidades.get("emocion") else None
    op = {**(d.get("opciones") or {}), **(opciones or {})}
    extra = None
    if m.id == "fish":
        from .motores.fish import config as _cfg_fish
        extra = op.get("modelo") or _cfg_fish()["modelo"]

    def gen(texto: str, velocidad: float):
        s = m.sintetizar(texto, voz_motor, velocidad=float(velocidad), emocion=emo, opciones=op)
        return np.asarray(s.audio, dtype=np.float32).reshape(-1), int(s.sr)
    gen.clave = clave("gen", m.id, voz_motor, emo, op, extra)
    gen.voz, gen.motor, gen.emocion = d, m.id, emo
    return gen


def voz_con_tomas(texto: str, voz=None, *, n: int = 3, hueco_s: float | None = None, marca_fonetica=None,
                  redacciones: list[str] | None = None, velocidades=None, emocion: str | None = None,
                  transcriptor="auto", progreso=None) -> dict:
    """Como voces.voz(), pero eligiendo la mejor de `n` tomas. Devuelve el mismo formato (id, ruta, url, dur,
    palabras[{t0,t1,texto}], visemas, subtitulos, srt, voz...) más `tomas` (resumen), y queda en la caché tts, así que
    sirve para /api/voces/audio/{id}.wav y para plan.agregar_a_plan. Velocidades por defecto: 1.0 y la de la voz."""
    from . import procedencia, tiempos
    from .nucleo import resultado
    gen = generador(voz, emocion=emocion)
    if velocidades is None:
        velocidades = sorted({1.0, round(float(gen.voz.get("velocidad") or 1.0), 3)})
    k = clave("tomas", gen.clave, " ".join((texto or "").split()), redacciones, list(velocidades), n, hueco_s,
              marca_fonetica, transcriptor if isinstance(transcriptor, str) or transcriptor is None else "propio")
    ruta = os.path.join(dir_cache("tts"), f"{k}.wav")
    previo = resultado(k)
    if previo and os.path.isfile(ruta):
        return {**previo, "desde_cache": True}
    t = mejores_tomas(texto, gen, n=n, hueco_s=hueco_s, marca_fonetica=marca_fonetica, redacciones=redacciones,
                      velocidades=velocidades, transcriptor=transcriptor, progreso=progreso,
                      salida=os.path.join(dir_cache("tomas"), f"elegida_{k}.wav"))
    y, sr = leer_wav(t["ruta"])
    escribir_wav(ruta, procedencia.marcar(y, sr), sr)
    try:
        os.remove(t["ruta"])
    except OSError:
        pass
    d = gen.voz
    pal = [{"t0": a, "t1": b, "texto": w} for w, a, b in t["palabras_guion"]]
    cues, srt = tiempos.a_srt(pal)
    info_voz = {"id": d.get("id"), "nombre": d.get("nombre"), "motor": gen.motor, "voz": d.get("voz"),
                "personaje": d.get("personaje"), "origen": d.get("origen", "predefinida")}
    procedencia.registrar(ruta, {"texto": t["texto"], "motor": gen.motor,
                                 "voz": d.get("voz") if isinstance(d.get("voz"), str) else "mezcla", "voz_id": d.get("id"),
                                 "origen": d.get("origen", "predefinida"), "consentimiento": None, "efectos": [],
                                 "marca_agua": True, "tomas": t["total"]})
    r = {"id": k, "ruta": ruta, "url": f"/api/voces/audio/{k}.wav", "texto": t["texto"], "dur": t["dur"], "sr": t["sr"],
         "palabras": pal, "visemas": tiempos.visemas(pal), "subtitulos": cues, "srt": srt, "tiempos": t["tiempos"],
         "voz": info_voz, "velocidad": t["velocidad"], "emocion": gen.emocion or "neutral", "efectos": [],
         "sintetica": True, "clonada": False, "consentimiento": None,
         "tomas": {k2: t[k2] for k2 in ("validas", "total", "criterio", "transcriptor", "aviso", "lufs", "toma",
                                        "texto_motor", "elegida")}}
    escribir_json(ruta + ".json", r)
    return {**r, "desde_cache": False}
