# -*- coding: utf-8 -*-
"""Audio: reedición de la música por tramos, SFX sintetizados, voz sincronizada, ducking, mezcla y nivel final.

Nivel final (9-nov-2026, docs/calidad.md §3): `render_audio` deja la mezcla SIN nivelar en WAV flotante y
`nivelar()` (lo llama engine/render.py después de sumar las pistas A) la mide y la lleva exacta a `mezcla.lufs`
con pico verdadero <= `true_peak` (y nunca arriba de -1 dBTP). `mezcla._nivelado: "dinamico"` (o
DEVEYES_NIVELADO=dinamico) vuelve al loudnorm de una pasada de antes.
Sin sección `voz`, el filtro de la mezcla es el de F0 (salvo la cola de nivel).
Con `voz`, se agregan (ver docs/voz.md):
  - bus de voz: por cada toma, la voz de su fuente en [inicio, inicio + dur*vel] cae en la misma posición
    de la salida (a 1x; con velocidad distinta se silencia o se usa atempo según `voz.velocidad`);
    más los tramos de `voz.continua` (voz en off sobre otras tomas).
  - bus "original" opcional: el audio del juego sin la voz (`resto`) o el audio completo, igual de sincronizado.
  - ducking de música + SFX mientras hay voz (por tramos del VAD o con sidechaincompress).
"""
from __future__ import annotations

import os

from . import ffmpeg as ff
from .cache import Cache, clave, id_archivo
from .plan import Plan

# tipo: (expresión aevalsrc, duración, filtro)
SFX_EXPR = {
    "boom": ("0.95*sin(2*PI*(38+90*exp(-9*t))*t)*exp(-2.6*t)+0.3*(2*random(0)-1)*exp(-22*t)", 1.8, "lowpass=f=900"),
    "hit": ("0.7*sin(2*PI*(60+120*exp(-20*t))*t)*exp(-9*t)+0.25*(2*random(0)-1)*exp(-35*t)", 0.5, "lowpass=f=2500"),
    "riser": ("(0.35*(2*random(0)-1)+0.25*sin(2*PI*(150*t+220*t*t)*1))*pow(t/2,2.2)", 2.0, "highpass=f=400"),
    "whoosh": ("0.55*(2*random(0)-1)*pow(sin(PI*t/0.45),2)", 0.45, "bandpass=f=1400:width_type=h:w=1800"),
}

SR = 48000
FADE_VOZ = 0.012  # microfundido en cada corte de voz (evita clics)


# ====================================================================== voz
def _ruta_alias(plan: Plan, alias: str) -> str:
    fu = plan.raw.get("fuentes", {})
    v = fu.get(alias, alias)
    p = v if isinstance(v, str) else v["ruta"]
    p = os.path.expandvars(os.path.expanduser(p))
    if not os.path.isabs(p):
        p = os.path.join(plan.base_dir, p)
    return os.path.normcase(os.path.normpath(os.path.abspath(p)))


def _atempo(v: float) -> str:
    """Cadena atempo para cualquier factor (cada atempo admite 0.5..100)."""
    partes = []
    while v < 0.5:
        partes.append("atempo=0.5")
        v /= 0.5
    partes.append(f"atempo={v:.6g}")
    return ",".join(partes)


def _tramos_voz_plan(plan: Plan, log=print) -> dict | None:
    """Resuelve la sección `voz`: prepara las pistas de cada fuente y calcula las colocaciones.
    Devuelve None si el plan no tiene voz."""
    cfg = plan.raw.get("voz")
    if cfg is None or cfg.get("activa") is False:
        return None
    from ..voz.fuente import preparar_voz
    from ..voz.mapeo import colocaciones
    from ..voz.util import interseccion, restar, fusionar

    col = colocaciones(plan)
    sincronizada = cfg.get("sincronizada", True)
    modo_vel = cfg.get("velocidad", "silenciar")
    orig = cfg.get("original") or {}
    modo_orig = orig.get("modo", "ninguno")
    cfg_fu = {_ruta_alias(plan, a): dict(v or {}) for a, v in (cfg.get("fuentes") or {}).items()}
    for v in cfg_fu.values():
        if v.get("externo"):
            v["externo"] = _ruta_alias(plan, v["externo"])

    # fuentes que aportan voz o audio original
    usadas = []
    if sincronizada or modo_orig != "ninguno":
        for c in col:
            if c["src"] and (c["voz"] is not False or modo_orig != "ninguno") and c["src"] not in usadas:
                usadas.append(c["src"])
    for it in cfg.get("continua", []):
        r = _ruta_alias(plan, it["fuente"])
        if r not in usadas:
            usadas.append(r)
    if cfg.get("fuentes_solo_declaradas"):
        usadas = [u for u in usadas if u in cfg_fu]
    from .video import es_imagen
    usadas = [u for u in usadas if not es_imagen(u)]   # tomas de imagen fija: no tienen audio
    prep = {}
    for src in usadas:
        try:
            prep[src] = preparar_voz(src, cfg_fu.get(src), log=log)
        except Exception as e:  # una fuente sin audio no debe tumbar el render
            log(f"   aviso voz: {os.path.basename(src)}: {e}")

    continua = []
    for i, it in enumerate(cfg.get("continua", [])):
        r = _ruta_alias(plan, it["fuente"])
        if r in prep:
            a, b = float(it["desde"]), float(it["hasta"])
            continua.append(dict(src=r, a=a, b=b, t=float(it["en"]), vol=float(it.get("volumen", 1.0)),
                                 fade=float(it.get("fundido", 0.05))))
    ocupado = fusionar([[c["t"], c["t"] + c["b"] - c["a"]] for c in continua])

    piezas_voz, piezas_orig = [], []   # (src, ss_fuente, t_salida, dur_salida, vel)
    for c in col:
        if not c["src"] or c["src"] not in prep or c["congelar"]:
            continue
        silenciar = c["rampa"] or (abs(c["vel"] - 1) > 1e-6 and modo_vel == "silenciar")
        if silenciar:
            continue
        # la voz continua tapa la sincronizada donde se cruzan; "voz": false en la toma la calla
        if sincronizada and c["voz"] is not False:
            for x, y in restar([[c["t"], c["t"] + c["d"]]], ocupado):
                piezas_voz.append((c["src"], c["ss"] + (x - c["t"]) * c["vel"], x, y - x, c["vel"]))
        if modo_orig != "ninguno":  # el audio original sigue sonando también bajo la voz continua
            piezas_orig.append((c["src"], c["ss"], c["t"], c["d"], c["vel"]))
    # tramos de la salida con voz (para el ducking)
    con_voz = []
    for src, ss, t, d, vel in piezas_voz:
        for a, b in interseccion(prep[src]["tramos"], ss, ss + d * vel):
            con_voz.append([t + (a - ss) / vel, t + (b - ss) / vel])
    for c in continua:
        for a, b in interseccion(prep[c["src"]]["tramos"], c["a"], c["b"]):
            con_voz.append([c["t"] + a - c["a"], c["t"] + b - c["a"]])
    return dict(cfg=cfg, prep=prep, piezas_voz=piezas_voz, piezas_orig=piezas_orig, continua=continua,
                con_voz=fusionar(con_voz, 0.0), modo_orig=modo_orig)


def _ducking_expr(tramos: list, reduccion_db: float, rampa: float, margen: float, total: float) -> str:
    g = 10 ** (-abs(reduccion_db) / 20)
    from ..voz.util import fusionar
    tr = fusionar([[max(0.0, a - margen), min(total, b + margen)] for a, b in tramos], 2 * rampa + 0.25)
    if not tr:
        return ""
    w = "+".join(f"clip((t-{a - rampa:.3f})/{rampa:g},0,1)*clip(({b + rampa:.3f}-t)/{rampa:g},0,1)" for a, b in tr)
    return f"volume='1-{1 - g:.4f}*min(1,{w})':eval=frame"


def _volumen_musica(plan: Plan) -> str:
    """`_musica_volumen` del plan (acción «música» de las reglas o el editor): [{desde, hasta, db, rampa}] en segundos
    de salida. Devuelve el filtro `,volume=...` para la pista de música ('' si no hay)."""
    tramos = []
    for it in (plan.raw or {}).get("_musica_volumen") or []:
        try:
            a, b, db = float(it["desde"]), float(it["hasta"]), float(it.get("db", -10))
            r = max(0.02, float(it.get("rampa", 0.3)))
        except (KeyError, TypeError, ValueError):
            continue
        if b > a:
            tramos.append((a, b, db, r))
    if not tramos:
        return ""
    fac = []
    for a, b, db, r in tramos:   # cada tramo multiplica por 1 + (g-1)·w(t), con rampas de entrada y salida
        g = 10 ** (db / 20)
        w = f"clip((t-{a - r:.3f})/{r:g},0,1)*clip(({b + r:.3f}-t)/{r:g},0,1)"
        fac.append(f"(1+({g - 1:.5f})*{w})")
    return f",volume='{'*'.join(fac)}':eval=frame"


# ====================================================================== render
def render_audio(plan: Plan, cache: Cache, log=print) -> tuple[str, bool]:
    TOTAL = plan.total
    mz = plan.mezcla
    srcs = []
    for t in plan.tramos:
        if t.src not in srcs:
            srcs.append(t.src)
    voz = _tramos_voz_plan(plan, log=log)
    partes_clave = [[(t.__dict__) for t in plan.tramos], [id_archivo(s) for s in srcs], plan.sfx, mz, TOTAL]
    if any(tp.startswith("@") for tp, _, _ in plan.sfx):   # sfx con archivo propio: su contenido entra a la clave
        partes_clave.append([id_archivo(tp[1:]) for tp, _, _ in plan.sfx if tp.startswith("@")])
    if voz:
        partes_clave.append(["voz", voz["cfg"], voz["piezas_voz"], voz["piezas_orig"], voz["continua"],
                             {s: [id_archivo(p["voz"]), id_archivo(p.get("resto") or ""),
                                  id_archivo(p.get("completo") or "")] for s, p in voz["prep"].items()}])
    vol_mus = _volumen_musica(plan)
    if vol_mus:
        partes_clave.append(["vol_musica", vol_mus])
    if mz.get("nivelado", "medido") == "medido":
        partes_clave.append(["nivel", NIVEL_VERSION, "crudo_f32"])
    key = clave("audio", *partes_clave)
    out = cache.ruta("audio", key, ".wav")
    if os.path.exists(out):
        return out, True
    args, fc, labs = [], [], []
    for s in srcs:
        args += ["-i", s]
    for i, t in enumerate(plan.tramos):
        a, b, T = t.a, t.b, t.en
        L = b - a
        if L <= 0.01:   # tramo vacío (plan raro): no aporta audio
            continue
        fi, fo = min(t.fade_in, L / 2), min(t.fade_out, L / 2)   # fundidos más largos que el tramo: st negativo
        ms = int(round(T * 1000))
        vol = f"volume={t.vol:g}," if abs(t.vol - 1.0) > 1e-9 else ""
        fc.append(f"[{srcs.index(t.src)}:a]atrim={a}:{b},asetpts=PTS-STARTPTS,"
                  f"aformat=sample_rates=48000:channel_layouts=stereo,{vol}"
                  f"afade=t=in:d={fi:g},afade=t=out:st={max(0.0, L - fo):.3f}:d={fo:g},"
                  f"adelay={ms}:all=1{vol_mus}[m{i}]")
        labs.append(f"[m{i}]")
    for j, (tipo, T, vol) in enumerate(plan.sfx):
        if tipo.startswith("@"):   # archivo propio (blips/SFX 8-bit del compositor de escenas), en su tiempo exacto
            args += ["-i", tipo[1:]]
            fc.append(f"[{len(args) // 2 - 1}:a]aformat=sample_rates=48000:channel_layouts=stereo,"
                      f"volume={vol},adelay={int(round(T * 48000))}S:all=1[s{j}]")
            labs.append(f"[s{j}]")
            continue
        expr, d, filt = SFX_EXPR[tipo]
        ms = int(round(T * 1000))
        fc.append(f"aevalsrc='{expr}':s=48000:d={d},{filt},aformat=sample_rates=48000:channel_layouts=stereo,"
                  f"volume={vol},adelay={ms}:all=1[s{j}]")
        labs.append(f"[s{j}]")
    fout = mz["fout"] if TOTAL > mz["fout"] else round(TOTAL / 2, 3)   # video más corto que el fundido final
    medido = mz.get("nivelado", "medido") == "medido"
    if medido:
        # la mezcla sale SIN nivelar y en flotante (sin recortes); `nivelar()` la lleva al objetivo después de
        # sumar las pistas A de engine/capas.py (docs/calidad.md §3)
        cola = (f"apad,atrim=0:{TOTAL},afade=t=out:st={TOTAL - fout}:d={fout},"
                f"aresample=48000,atrim=0:{TOTAL}[a]")
    else:   # modo de antes: loudnorm de una pasada (dinámico) + ganancia final
        cola = (f"apad,atrim=0:{TOTAL},afade=t=out:st={TOTAL - fout}:d={fout},"
                f"loudnorm=I={mz['lufs']}:TP={mz['tp']}:LRA={mz['lra']},volume={mz['gan']}dB,"
                f"aresample=48000,atrim=0:{TOTAL}[a]")
    if not voz:
        if not labs:  # sin audio: silencio
            fc.append(f"anullsrc=r=48000:cl=stereo,atrim=0:{TOTAL}[a]")
        else:
            fc.append("".join(labs) + f"amix=inputs={len(labs)}:normalize=0:duration=longest," + cola)
    else:
        _grafo_voz(plan, voz, args, fc, labs, cola, TOTAL)
    fcf = os.path.join(cache.raiz, "tmp", f"fc_audio_{key}.txt")
    with open(fcf, "w", encoding="utf-8") as fh:
        fh.write(";\n".join(fc))
    tmp = Cache.tmp_de(out)
    ff.run(args + ["-/filter_complex", fcf, "-map", "[a]", "-c:a", "pcm_f32le" if medido else "pcm_s16le", tmp],
           desc="audio")
    Cache.publicar(tmp, out)
    return out, False


# ====================================================================== nivelado medido (9-nov-2026)
NIVEL_VERSION = "medido-1"
MARGEN_TP_DB = 0.5   # el AAC sube el pico verdadero hasta ~0.7 dB: el WAV se limita con este margen bajo el techo


def techo_nivel(mz: dict) -> float:
    """Techo de pico verdadero del WAV final: el `true_peak` del plan (nunca arriba de -1 dBTP) menos el margen
    del AAC. Con el plan por defecto (-1.5): -2.0 dBTP en el WAV → ≈ -1.3..-1.8 dBTP en el MP4."""
    try:
        tp = float(mz.get("tp", -1.5))
    except (TypeError, ValueError):
        tp = -1.5
    return min(tp, -1.0) - MARGEN_TP_DB


def nivelar(plan: Plan, audio: str, cache: Cache, log=print) -> tuple[str, dict]:
    """Lleva la mezcla (WAV) a `mezcla.lufs` EXACTO con pico verdadero <= techo: mide (EBU R128), aplica ganancia
    lineal + limitador x4 y vuelve a medir; si el limitador se comió volumen, repite con la diferencia (máx. 3).
    Sustituye al loudnorm de una pasada (modo dinámico), que con objetivo -14 daba -15.3/-15.5 medido.
    `ganancia_final_db` ya no baja el nivel final en este modo: el objetivo es `lufs`.
    Devuelve (wav_nivelado, medidas {antes, despues, ganancia_db, techo_dbtp, intentos}). Cacheado por contenido.
    En modo "dinamico" (o si la mezcla es silencio) devuelve el mismo `audio`."""
    import json as _json

    from .qa import filtro_nivel, sonoridad
    mz = plan.mezcla
    if mz.get("nivelado", "medido") != "medido":
        return audio, {"modo": "dinamico"}
    objetivo = float(mz.get("lufs", -14))
    techo = techo_nivel(mz)
    key = clave("nivel", id_archivo(audio), objetivo, techo, NIVEL_VERSION)
    out = cache.ruta("audio", key, ".wav")
    meta = cache.ruta("audio", key, ".json")
    if os.path.exists(out) and os.path.exists(meta):
        try:
            with open(meta, encoding="utf-8") as fh:
                return out, _json.load(fh)
        except (OSError, ValueError):
            pass
    antes = sonoridad(audio)
    med = {"modo": "medido", "objetivo_lufs": objetivo, "techo_dbtp": round(techo, 2),
           "antes": {k: antes.get(k) for k in ("lufs_i", "tp", "lra")}}
    if antes["lufs_i"] is None or antes["lufs_i"] < -70:   # silencio: no hay nada que nivelar
        med["nota"] = "silencio"
        return audio, med
    ganancia = max(-40.0, min(40.0, objetivo - antes["lufs_i"]))
    tmp = Cache.tmp_de(out)
    despues = None
    for intento in range(1, 4):
        ff.run(["-i", audio, "-af", filtro_nivel(ganancia, techo), "-c:a", "pcm_s16le", "-ar", str(SR), tmp],
               desc="nivel de audio")
        despues = sonoridad(tmp)
        med["intentos"] = intento
        if despues["lufs_i"] is None or abs(despues["lufs_i"] - objetivo) <= 0.3 or intento == 3:
            break
        # el limitador se comió volumen (picos muy altos): se sube la diferencia; material muy comprimido puede
        # quedarse un poco abajo, y la revisión del MP4 (engine/qa.py) lo reporta
        ganancia += max(-6.0, min(6.0, objetivo - despues["lufs_i"]))
    med.update(ganancia_db=round(ganancia, 2), despues={k: despues.get(k) for k in ("lufs_i", "tp", "lra")})
    Cache.publicar(tmp, out)
    with open(meta, "w", encoding="utf-8") as fh:
        _json.dump(med, fh, ensure_ascii=False)
    d = med["despues"]
    log(f"   audio nivelado: {antes['lufs_i']:.1f} -> {d['lufs_i'] if d['lufs_i'] is not None else '?'} LUFS "
        f"(objetivo {objetivo:g}), pico {d['tp'] if d['tp'] is not None else '?'} dBTP")
    return out, med


def _grafo_voz(plan: Plan, voz: dict, args: list, fc: list, labs_mus: list, cola: str, TOTAL: float):
    cfg = voz["cfg"]
    n_in = len(args) // 2
    entradas = {}

    def entrada(ruta):
        nonlocal n_in
        if ruta not in entradas:
            args.extend(["-i", ruta])
            entradas[ruta] = n_in
            n_in += 1
        return entradas[ruta]

    def pieza(ruta, ss, t, d, vel, vol, fade, lab):
        i = entrada(ruta)
        L = d * vel
        tempo = f"{_atempo(vel)}," if abs(vel - 1) > 1e-6 else ""
        fo = min(fade, d / 2)
        fc.append(f"[{i}:a]atrim=start={ss:.6f}:end={ss + L:.6f},asetpts=PTS-STARTPTS,"
                  f"aformat=sample_rates={SR}:channel_layouts=stereo,{tempo}"
                  f"volume={vol:g},afade=t=in:d={fo:.4f},afade=t=out:st={max(0.0, d - fo):.4f}:d={fo:.4f},"
                  f"adelay={int(round(t * SR))}S:all=1[{lab}]")

    vol_voz = float(cfg.get("volumen", 1.0))
    lv = []
    for n, (src, ss, t, d, vel) in enumerate(voz["piezas_voz"]):
        pieza(voz["prep"][src]["voz"], ss, t, d, vel, vol_voz, FADE_VOZ, f"v{n}")
        lv.append(f"[v{n}]")
    for n, c in enumerate(voz["continua"]):
        pieza(voz["prep"][c["src"]]["voz"], c["a"], c["t"], c["b"] - c["a"], 1.0, vol_voz * c["vol"],
              max(FADE_VOZ, c["fade"]), f"vc{n}")
        lv.append(f"[vc{n}]")
    lo = []
    orig = cfg.get("original") or {}
    if voz["modo_orig"] != "ninguno":
        clave_o = "resto" if voz["modo_orig"] == "resto" else "completo"
        vol_o = float(orig.get("volumen", 0.7))
        for n, (src, ss, t, d, vel) in enumerate(voz["piezas_orig"]):
            ruta = voz["prep"][src].get(clave_o) or voz["prep"][src].get("completo")
            if ruta:
                pieza(ruta, ss, t, d, vel, vol_o, FADE_VOZ, f"o{n}")
                lo.append(f"[o{n}]")

    finales = []
    duck = cfg.get("ducking") or {}
    modo_duck = duck.get("modo", "tramos")
    red = float(duck.get("reduccion_db", 12))
    if labs_mus:
        mus = "".join(labs_mus) + (f"amix=inputs={len(labs_mus)}:normalize=0:duration=longest" if len(labs_mus) > 1
                                   else "anull")
        if modo_duck == "tramos" and voz["con_voz"]:
            expr = _ducking_expr(voz["con_voz"], red, float(duck.get("rampa", 0.25)), float(duck.get("margen", 0.1)),
                                 TOTAL)
            fc.append(f"{mus},{expr}[mus]" if expr else f"{mus}[mus]")
        else:
            fc.append(f"{mus}[mus]")
        finales.append("[mus]")
    if lv:
        fc.append("".join(lv) + (f"amix=inputs={len(lv)}:normalize=0:duration=longest" if len(lv) > 1 else "anull")
                  + "[vbus]")
        if modo_duck == "sidechain" and labs_mus:
            fc.append("[vbus]asplit=2[vz][vsc]")
            umbral = 10 ** (float(duck.get("umbral_db", -30)) / 20)
            ratio = max(1.0, 10 ** (red / 20) * 2)
            fc.append(f"[mus][vsc]sidechaincompress=threshold={umbral:.4f}:ratio={min(ratio, 20):.1f}:"
                      f"attack={float(duck.get('ataque_ms', 20)):g}:release={float(duck.get('liberacion_ms', 350)):g}"
                      f"[musd]")
            finales[finales.index("[mus]")] = "[musd]"
            finales.append("[vz]")
        else:
            finales.append("[vbus]")
    if lo:
        fc.append("".join(lo) + (f"amix=inputs={len(lo)}:normalize=0:duration=longest" if len(lo) > 1 else "anull")
                  + "[obus]")
        if modo_duck != "ninguno" and voz["con_voz"] and orig.get("ducking", voz["modo_orig"] == "completo") is True:
            expr = _ducking_expr(voz["con_voz"], red, 0.25, 0.1, TOTAL)
            fc[-1] = fc[-1][:-len("[obus]")] + f",{expr}[obus]"
        finales.append("[obus]")
    if not finales:
        fc.append(f"anullsrc=r=48000:cl=stereo,atrim=0:{TOTAL}[a]")
        return
    fc.append(f"anullsrc=r={SR}:cl=stereo,atrim=0:{TOTAL}[base0]")  # asegura la duración total
    fc.append("[base0]" + "".join(finales) + f"amix=inputs={len(finales) + 1}:normalize=0:duration=longest,"
              + cola)
