# -*- coding: utf-8 -*-
"""Orquestador: plan -> tomas (caché) -> unión por racimos (caché) -> audio (caché) -> PNG (caché) -> pasada final.

Novedades F1:
  * `preview=True`: todo a la mitad de la resolución (960x540 para 1920x1080), codificación rápida y caché
    propia (`<caché>/preview`), para iterar en segundos.
  * Unión con caché por pieza: antes había un solo `base.mp4` que se rehacía completo (~42 s) al cambiar
    cualquier toma. Ahora las tomas se agrupan en "racimos" unidos por transiciones xfade: un racimo de una
    sola toma se usa tal cual (sin recodificar) y uno con transición se renderiza aparte (1-3 s) y se cachea.
    La base es una lista de concat que la pasada final lee directamente.
"""
from __future__ import annotations

import copy
import json
import os
import time

from . import ffmpeg as ff
from .audio import nivelar, render_audio
from .cache import Cache, clave
from .final import entrada_base, filtro_final, render_final
from .plan import cargar_plan, cuadro
from .texto import png_overlay
from .video import cuadros_transicion, preparar_tomas, render_tomas

ESCALA_PREVIEW = 0.5


def escala_preview() -> float:
    """Escala de la vista previa: DEVEYES_ESCALA_PREVIEW (Ajustes > Calidad de la vista previa) o 0.5."""
    try:
        v = float(os.environ.get("DEVEYES_ESCALA_PREVIEW") or ESCALA_PREVIEW)
    except ValueError:
        return ESCALA_PREVIEW
    return min(1.0, max(0.2, v))


# ====================================================================== vista previa
def _par(x: float) -> int:
    return max(2, int(round(x / 2.0)) * 2)


def escalar_plan(plan, s: float):
    """Escala en sitio un Plan ya normalizado (resolución, posiciones, tamaños de texto e imagen, shake)."""
    if abs(s - 1.0) < 1e-9:
        return plan
    letterbox = plan.VH != plan.H
    plan.W, plan.H = _par(plan.W * s), _par(plan.H * s)
    plan.VW = plan.W
    plan.VH = min(_par(plan.VH * s), plan.H) if letterbox else plan.H
    plan.pad_y = (plan.H - plan.VH) // 2
    for g in plan.grupos:
        for t in g.tomas:
            if t.sh:
                t.sh = round(t.sh * s, 3)
            if t.blur:
                t.blur = max(1, round(t.blur * s))
    for ov in plan.overlays:
        ov.y = ov.y * s
        if ov.x is not None:
            ov.x = ov.x * s
        ov.margen = ov.margen * s
        ov.separacion = ov.separacion * s
        sp = dict(ov.spec)
        if ov.tipo == "texto":
            sp["tamano"] = max(8, int(round(sp["tamano"] * s)))
            sp["borde"] = max(1, int(round(sp["borde"] * s)))
            if "espaciado" in sp:
                sp["espaciado"] = sp["espaciado"] * s
            if "resplandor" in sp:
                sp["resplandor"] = dict(sp["resplandor"], radio=sp["resplandor"]["radio"] * s)
            if "caja" in sp:
                sp["caja"] = dict(sp["caja"], relleno=sp["caja"]["relleno"] * s, radio=sp["caja"]["radio"] * s)
        elif ov.tipo == "imagen":
            ancho = sp.get("ancho")
            if not ancho:
                try:
                    from PIL import Image
                    with Image.open(sp["imagen"]) as im:
                        ancho = im.width
                except Exception:
                    ancho = None
            if ancho:
                sp["ancho"] = max(2, int(round(ancho * s)))
        elif ov.tipo == "escena":   # escena animada: se dibuja directo al tamaño de la vista previa
            sp["salida"] = [plan.W, plan.H]
        else:
            for k in ("ancho", "alto", "margen_x", "margen_y", "desenfoque"):
                sp[k] = max(1, int(round(sp[k] * s)))
        if "kf" in sp:   # keyframes: centro, lienzo, desplazamientos y recuadro (png_overlay lo recalcula exacto)
            k = dict(sp["kf"])
            k["lienzo"] = [plan.W, plan.H]
            k["centro"] = [c * s for c in k["centro"]]
            k["keyframes"] = [{**e, **{p: e[p] * s for p in ("dx", "dy") if p in e}} for e in k["keyframes"]]
            k["recuadro"] = [int(round(v * s)) for v in k["recuadro"]]
            sp["kf"] = k
        ov.spec = sp
    return plan


# ====================================================================== unión por racimos
def racimos_de(plan, grupos: list) -> tuple[list, list, list]:
    """(seq, enlaces, racimos): seq = TomaTrabajo en orden; enlaces[k] = transición entre seq[k] y seq[k+1] (o
    None); racimos = listas de índices de seq unidos por xfade."""
    seq, enlaces = [], []
    for gi, g in enumerate(grupos):
        for ti, t in enumerate(g):
            if seq:
                enlaces.append(plan.grupos[gi].transicion if ti == 0 else None)
            seq.append(t)
    racimos, actual = [], [0]
    for k, tr in enumerate(enlaces):
        if tr:
            actual.append(k + 1)
        else:
            racimos.append(actual)
            actual = [k + 1]
    if seq:
        racimos.append(actual)
    return seq, enlaces, racimos


def _largo_racimo(seq, enlaces, r, fps) -> int:
    """Cuadros de un racimo ya unido (suma de tomas menos los cuadros de cada transición)."""
    return sum(seq[i].frames for i in r) - sum(cuadros_transicion(enlaces[i - 1][1], fps) for i in r[1:])


def planificar_racimos(plan, grupos: list, cache: Cache, venc: list, solo: list | None = None) -> dict:
    """Racimos (tomas unidas por xfade) a usar y cuáles faltan en la caché, sin renderizar nada.
    → {seq, enlaces, racimos, piezas (ruta por racimo), pendientes [(ri, r, out, key, trs)], hacer(item), reusadas,
    directas}."""
    fps = plan.fps
    seq, enlaces, racimos = racimos_de(plan, grupos)
    idx = list(range(len(racimos))) if solo is None else list(solo)
    piezas, pendientes, reusadas, directas = [], [], 0, 0
    for ri in idx:
        r = racimos[ri]
        if len(r) == 1:
            piezas.append(seq[r[0]].out)
            directas += 1
            continue
        trs = [enlaces[i - 1] for i in r[1:]]
        from videostudio.plugins import fijar_transiciones   # plugins 'id@versión' (docs/plugins.md)
        trs = fijar_transiciones(trs)
        partes = [[seq[i].key for i in r], trs, venc, fps]
        # si el número de cuadros de alguna transición cambió respecto del redondeo anterior (media rejilla), la
        # clave lo refleja; en planes en la rejilla la clave es idéntica a la de siempre
        if any(cuadros_transicion(tr[1], fps) != max(1, int(round(tr[1] * fps))) for tr in trs):
            partes.append(["n_tr", [cuadros_transicion(tr[1], fps) for tr in trs]])
        key = clave("racimo", *partes)
        out = cache.ruta("base", key, ".mp4")
        piezas.append(out)
        if os.path.exists(out):
            reusadas += 1
        elif out not in [p[2] for p in pendientes]:
            pendientes.append((ri, r, out, key, trs))

    def hacer(item):
        _, r, out, key, trs = item
        args, fc = [], []
        for i in r:
            args += ["-i", seq[i].out]
        cur, largo = "0:v", seq[r[0]].frames
        for j, (i, tr) in enumerate(zip(r[1:], trs), 1):
            n_tr = cuadros_transicion(tr[1], fps)
            off = (largo - n_tr) / fps
            from videostudio.plugins import filtro_transicion   # plugin GLSL: A | shader(A,B) | B (docs/plugins.md)
            fc.append(filtro_transicion(cur, f"{j}:v", (tr[0], n_tr / fps), off, fps, plan.VW, plan.VH, f"x{j}",
                                        cache.raiz)
                      or f"[{cur}][{j}:v]xfade=transition={tr[0]}:duration={n_tr / fps:.6f}:offset={off:.6f}[x{j}]")
            cur = f"x{j}"
            largo = largo - n_tr + seq[i].frames
        fcf = os.path.join(cache.raiz, "tmp", f"fc_racimo_{key}.txt")
        with open(fcf, "w", encoding="utf-8") as fh:
            fh.write(";\n".join(fc))
        tmp = Cache.tmp_de(out)
        from videostudio.plugins import args_vulkan   # plugins GLSL: un solo dispositivo Vulkan (docs/plugins.md)
        ff.run(args_vulkan(";".join(fc)) + args + ["-/filter_complex", fcf, "-map", f"[{cur}]", "-an", "-frames:v",
                                                    str(largo)] + venc + ["-r", str(fps), tmp],
               desc=f"racimo de {len(r)} tomas")
        Cache.publicar(tmp, out)

    return dict(seq=seq, enlaces=enlaces, racimos=racimos, piezas=piezas, pendientes=pendientes, hacer=hacer,
                reusadas=reusadas, directas=directas)


def _escribir_lista(cache: Cache, nombre: str, piezas: list) -> str:
    lista = cache.ruta("base", clave(nombre, piezas), ".txt")
    if not os.path.exists(lista):
        tmp = Cache.tmp_de(lista)
        with open(tmp, "w", encoding="utf-8") as fh:
            for p in piezas:
                q = p.replace("\\", "/").replace("'", "'\\''")
                fh.write(f"file '{q}'\n")
        Cache.publicar(tmp, lista)
    return lista


def unir_por_grupos(plan, grupos: list, cache: Cache, venc: list, jobs: int = 3, solo: list | None = None,
                    nombre_lista: str = "lista") -> tuple[str, dict]:
    """Devuelve (lista_concat, estadísticas). Cada racimo de tomas unidas por xfade se cachea aparte.
    `solo`: índices de los racimos a incluir (render por rango); por defecto, todos."""
    pr = planificar_racimos(plan, grupos, cache, venc, solo)
    if pr["pendientes"]:
        from .procesos import Ejecutor   # hereda la tarea (cancelación)
        with Ejecutor(max_workers=max(1, min(jobs, len(pr["pendientes"])))) as ex:
            list(ex.map(pr["hacer"], pr["pendientes"]))
    lista = _escribir_lista(cache, nombre_lista, pr["piezas"])
    return lista, dict(racimos_nuevos=len(pr["pendientes"]), racimos_cache=pr["reusadas"],
                       tomas_directas=pr["directas"], piezas=len(pr["piezas"]))


# ====================================================================== pasada final de un rango
def _final_rango(plan, base, audio, args, fc, cache, salida, key, venc, codec, a, b, t_base, progreso=None) -> str:
    """Como final.render_final, pero con la base desplazada a t_base y la salida recortada a [a, b)."""
    fcf = os.path.join(cache.raiz, "tmp", f"fc_final_{key}.txt")
    with open(fcf, "w", encoding="utf-8") as fh:
        fh.write(";\n".join(fc))
    os.makedirs(os.path.dirname(os.path.abspath(salida)), exist_ok=True)
    tmp = Cache.tmp_de(salida)
    ff.run(["-itsoffset", f"{t_base:.6f}"] + entrada_base(base) + ["-i", audio] + args +
           ["-/filter_complex", fcf, "-map", "[v]", "-map", "1:a", "-ss", f"{a:.6f}", "-t", f"{b - a:.6f}"] + venc +
           ["-r", str(plan.fps), "-c:a", "aac", "-b:a", f"{plan.cod['audio_kbps']}k", "-ar", "48000",
            "-movflags", "+faststart", tmp],
           desc="pasada final (rango)", total_s=b - a, progreso=progreso)
    os.replace(tmp, salida)
    return codec or venc[1]


# ====================================================================== pasada final por segmentos
SEGMENTO_S = 8.0   # duración objetivo de cada segmento de la pasada final (DEVEYES_SEGMENTO_S)


def _segmento_s() -> float:
    try:
        return max(2.0, float(os.environ.get("DEVEYES_SEGMENTO_S") or SEGMENTO_S))
    except ValueError:
        return SEGMENTO_S


def segmentos_de(plan, seq, enlaces, racimos, seg_s: float | None = None) -> list:
    """Corta la salida en segmentos de ~seg_s segundos, SIEMPRE en el borde entre racimos (un corte sin
    transición): [(fa, fb, [índices de racimos])] en cuadros. El último termina en el total del plan."""
    fps = plan.fps
    total_f = cuadro(plan.total, fps)
    obj = max(1, int(round((seg_s or _segmento_s()) * fps)))
    segs, ini, fa, actual = [], 0, 0, []
    for ri, r in enumerate(racimos):
        L = _largo_racimo(seq, enlaces, r, fps)
        if ini >= total_f:
            break
        actual.append(ri)
        ini += L
        if ini - fa >= obj and ini < total_f - obj // 3:
            segs.append((fa, ini, actual))
            fa, actual = ini, []
    if actual:
        segs.append((fa, total_f, actual))
    elif segs:
        a, _, rs = segs[-1]
        segs[-1] = (a, total_f, rs)
    return [s for s in segs if s[1] > s[0]]


def _plan_tramo(plan, pngs: list, a: float, b: float):
    """Copia ligera del plan con solo los overlays (y sus compañeros de 'linea') y flashes que tocan [a, b)."""
    dentro = [i for i, ov in enumerate(plan.overlays) if ov.t_out > a and ov.t_in < b]
    lineas = {plan.overlays[i].linea for i in dentro if plan.overlays[i].linea}
    idx = [i for i, ov in enumerate(plan.overlays) if i in dentro or (ov.linea and ov.linea in lineas)]
    pf = copy.copy(plan)
    pf.overlays = [plan.overlays[i] for i in idx]
    pf.flashes = [f for f in plan.flashes if f[0] < b and f[0] + f[2] > a - 1e-6]
    return pf, [pngs[i] for i in idx]


def _despues(pool, deps: list, fn):
    """Future que corre fn() en `pool` cuando terminan todas las `deps` (sin bloquear hilos del pool)."""
    import threading
    from concurrent.futures import Future
    out = Future()
    faltan = [len(deps)]
    lock = threading.Lock()

    def lanzar():
        err = next((d.exception() for d in deps if d.exception() is not None), None)
        if err is not None:
            out.set_exception(err)
            return
        try:
            f2 = pool.submit(fn)
        except BaseException as e:  # noqa: BLE001  (cancelado o pool cerrado)
            out.set_exception(e)
            return
        f2.add_done_callback(lambda g: out.set_exception(g.exception()) if g.exception() is not None
                             else out.set_result(g.result()))

    def listo(_):
        with lock:
            faltan[0] -= 1
            ultimo = faltan[0] == 0
        if ultimo:
            lanzar()
    if not deps:
        lanzar()
    for d in deps:
        d.add_done_callback(listo)
    return out


def _hecho(valor=None):
    from concurrent.futures import Future
    f = Future()
    f.set_result(valor)
    return f


def _canal(plan, grupos, cache, pf, ruta_plan, png_listo, res_png, forzar, preview, escala, jobs, log, prog,
           tiempos) -> dict:
    """Tomas → racimos → segmentos de la pasada final EN CANAL: cada racimo arranca en cuanto están sus tomas y
    cada segmento en cuanto están sus racimos y los overlays (no se espera a que acabe toda una etapa). Un solo
    pool de `jobs` hilos (tareas pesadas: ffmpeg). Devuelve estadísticas y las claves de los segmentos."""
    import threading

    from .capas import componer_capas
    from .procesos import Ejecutor
    fps = plan.fps
    t0 = time.perf_counter()
    unicas = {}
    for g in grupos:
        for t in g:
            unicas.setdefault(t.key, t)
    faltan = [t for t in unicas.values() if not os.path.exists(t.out)]
    pr = planificar_racimos(plan, grupos, cache, pf["venc_int"])
    seq, racs = pr["seq"], pr["racimos"]
    segs = segmentos_de(plan, seq, pr["enlaces"], racs)
    venc = pf["venc"]
    d_seg = os.path.join(cache.raiz, "final")
    os.makedirs(d_seg, exist_ok=True)
    marcas = {"tomas": t0, "union": t0}
    lock = threading.Lock()
    n_tomas = [0]
    n_seg = [0]
    seg_info = [None] * len(segs)
    with Ejecutor(max_workers=max(1, jobs)) as pool:
        fut_toma = {}
        # las tomas largas primero (menos cola al final); los segmentos entran a la cola en cuanto tienen lo suyo
        for t in sorted(unicas.values(), key=lambda x: -x.frames):
            if t in faltan:
                f = pool.submit(t.render)

                def fin_toma(_f):
                    with lock:
                        n_tomas[0] += 1
                        marcas["tomas"] = time.perf_counter()
                        k = n_tomas[0]
                    prog("tomas", k / max(1, len(faltan)))
                    if k == len(faltan) or k % 10 == 0:
                        log(f"   tomas {k}/{len(faltan)}")
                f.add_done_callback(fin_toma)
                fut_toma[t.key] = f
            else:
                fut_toma[t.key] = _hecho()
        pend = {item[0]: item for item in pr["pendientes"]}
        fut_rac = {}
        for ri, r in enumerate(racs):
            deps = [fut_toma[seq[i].key] for i in r]
            if ri in pend:
                item = pend[ri]

                def hacer_rac(item=item):
                    pr["hacer"](item)
                    with lock:
                        marcas["union"] = time.perf_counter()
                fut_rac[ri] = _despues(pool, deps, hacer_rac)
            else:
                fut_rac[ri] = _despues(pool, deps, lambda: None) if len(r) > 1 else deps[0]
        fut_seg = []
        for k, (fa, fb, rs) in enumerate(segs):
            def hacer_seg(k=k, fa=fa, fb=fb, rs=rs):
                a, b = fa / fps, fb / fps
                base = _escribir_lista(cache, "lista_seg", [pr["piezas"][ri] for ri in rs])
                base = componer_capas(ruta_plan, plan, base, cache, pf["venc_int"], t_base=a, rango=(a, b),
                                      preview=preview, escala=escala, log=lambda *x: None)
                plan_s, pngs_s = _plan_tramo(plan, res_png["pngs"], a, b)
                args, fc = filtro_final(plan_s, pngs_s, desde=a)
                key = clave("segmento", base, round(a, 6), round(b, 6), args, fc, venc, fps, plan.W, plan.H)
                out = os.path.join(d_seg, f"{key}.ts")
                nuevo = forzar or not os.path.exists(out)
                if nuevo:
                    fcf = os.path.join(cache.raiz, "tmp", f"fc_seg_{key}.txt")
                    with open(fcf, "w", encoding="utf-8") as fh:
                        fh.write(";\n".join(fc))
                    tmp = Cache.tmp_de(out)
                    ff.run(["-itsoffset", f"{a:.6f}"] + entrada_base(base) + ["-f", "lavfi", "-t", "0.1", "-i", "anullsrc"]
                           + args + ["-/filter_complex", fcf, "-map", "[v]", "-ss", f"{a:.6f}", "-frames:v", str(fb - fa)]
                           + venc + ["-r", str(fps), "-an", "-f", "mpegts", tmp],
                           desc=f"segmento {k + 1}/{len(segs)} ({a:.1f}-{b:.1f} s)")
                    Cache.publicar(tmp, out)
                seg_info[k] = (key, nuevo, (fb - fa) / fps)
                with lock:
                    n_seg[0] += 1
                prog("final", 0.9 * n_seg[0] / len(segs))
            fut_seg.append(_despues(pool, [fut_rac[ri] for ri in rs] + [png_listo], hacer_seg))
        errores = []
        for f in fut_seg:
            try:
                f.result()
            except BaseException as e:  # noqa: BLE001
                errores.append(e)
        if errores:
            pool.shutdown(wait=True, cancel_futures=True)
            raise errores[0]
    t_fin = time.perf_counter()
    tiempos["tomas"] = (marcas["tomas"] - t0) if faltan else 0.0
    tiempos["base"] = max(0.0, marcas["union"] - marcas["tomas"]) if pr["pendientes"] else 0.0
    nuevos = [s for s in seg_info if s[1]]
    return dict(hechas=len(faltan), reusadas=len(unicas) - len(faltan),
                union=dict(racimos_nuevos=len(pr["pendientes"]), racimos_cache=pr["reusadas"],
                           tomas_directas=pr["directas"], piezas=len(pr["piezas"])),
                claves=[s[0] for s in seg_info], segmentos=len(segs), segmentos_nuevos=len(nuevos),
                segundos_nuevos=round(sum(s[2] for s in nuevos), 2), t_canal=t_fin - t0,
                seg_tomas_nuevas=sum(t.frames for t in faltan) / fps)


def _unir_final(plan, cache, claves: list, aac: str, salida: str) -> str:
    """Une los segmentos (concat, stream copy) con el audio AAC → salida. Devuelve la clave final."""
    d_seg = os.path.join(cache.raiz, "final")
    lista = os.path.join(d_seg, clave("lista_final", claves) + ".txt")
    with open(lista, "w", encoding="utf-8") as fh:
        for key in claves:
            fh.write(f"file '{os.path.join(d_seg, key + '.ts').replace(chr(92), '/')}'\n")
    os.makedirs(os.path.dirname(os.path.abspath(salida)), exist_ok=True)
    tmp = Cache.tmp_de(salida)
    ff.run(["-f", "concat", "-safe", "0", "-i", lista, "-i", aac, "-map", "0:v", "-map", "1:a", "-c", "copy",
            "-t", f"{plan.total:.6f}", "-movflags", "+faststart", tmp], desc="unión de segmentos y audio")
    os.replace(tmp, salida)
    return clave("final_seg", claves, aac, plan.cod["audio_kbps"])


def jobs_final(codec: str) -> int:
    """Segmentos de la pasada final en paralelo: cada uno es un ffmpeg con su grafo de overlays (1-2 núcleos) más
    el codificador. NVENC: hasta las sesiones permitidas (máx. 4); libx264 ya usa varios hilos: 3."""
    n = os.cpu_count() or 8
    try:
        env = int(os.environ.get("DEVEYES_JOBS_FINAL") or 0)
    except ValueError:
        env = 0
    if env > 0:
        return env
    if codec == "h264_nvenc":
        return max(1, min(4, ff.SESIONES_NVENC, n // 3))
    return max(1, min(3, n // 4))


def jobs_tomas(codec: str) -> int:
    """Tomas en paralelo. i5-12450H (8 núcleos/12 hilos): con NVENC el cuello es el zoompan (1 hilo por toma), así
    que conviene ~n_hilos*2/3 (8); con libx264 la CPU codifica también: 6."""
    n = os.cpu_count() or 8
    try:
        env = int(os.environ.get("DEVEYES_JOBS") or 0)
    except ValueError:
        env = 0
    if env > 0:
        return env
    return max(1, min(8, (n * 2) // 3)) if codec == "h264_nvenc" else max(1, min(6, n // 2))


# ====================================================================== medición del audio final
def verificar_audio(plan, salida: str, log=print) -> dict | None:
    """Mide el MP4 terminado (EBU R128) y, si quedó a más de 0.5 LU del objetivo o con pico verdadero arriba del
    techo (`true_peak` del plan, nunca arriba de -1 dBTP), lo corrige con engine.qa.corregir_audio (solo remux del
    audio; el video no se recodifica). DEVEYES_QA_AUDIO=0 lo apaga; en modo `_nivelado: dinamico` solo mide.
    → {lufs_i, tp, objetivo_lufs, pico_dbtp, corregido} o {error}."""
    if os.environ.get("DEVEYES_QA_AUDIO", "1").strip() == "0":
        return None
    from . import qa
    try:
        m = qa.sonoridad(salida)
        if not m["hay_audio"]:
            return {"nota": "sin audio"}
        obj = float(plan.mezcla.get("lufs", -14))
        pico = min(float(plan.mezcla.get("tp", -1.5)), qa.PICO_DBTP)
        res = {"lufs_i": m["lufs_i"], "tp": m["tp"], "lra": m["lra"], "objetivo_lufs": obj, "pico_dbtp": pico,
               "corregido": False}
        if m["lufs_i"] is None or m["lufs_i"] < -70:
            res["nota"] = "silencio"
            return res
        fuera = abs(m["lufs_i"] - obj) > 0.5 or (m["tp"] is not None and m["tp"] > pico)
        if fuera and plan.mezcla.get("nivelado", "medido") == "medido":
            c = qa.corregir_audio(salida, obj, pico, tolerancia_lu=0.5, kbps=int(plan.cod.get("audio_kbps", 256)))
            d = c.get("despues") or {}
            res.update(lufs_i=d.get("lufs_i", m["lufs_i"]), tp=d.get("tp", m["tp"]), corregido=bool(c.get("cambio")),
                       antes={"lufs_i": m["lufs_i"], "tp": m["tp"]})
            if c.get("error"):
                res["aviso"] = c["error"]
        log(f"   audio final: {res['lufs_i']} LUFS (objetivo {obj:g}), pico {res['tp']} dBTP"
            + (" (corregido sin recodificar el video)" if res["corregido"] else ""))
        return res
    except Exception as e:  # noqa: BLE001  (medir nunca tumba un render ya terminado)
        return {"error": str(e)[-200:]}


# ====================================================================== orquestador
def _revision_tomas(grupos) -> dict | None:
    """Junta los `.revision.json` de las tomas por cuadro (cuadro/toma.py): cajas de texto/gráficos y caras de G,
    en segundos de salida. None si ninguna toma los tiene (plan clásico)."""
    cajas, caras = [], []
    for g in grupos or []:
        for tm in g or []:
            r = getattr(tm, "ruta_revision", None)
            if not r or not os.path.exists(r):
                continue
            try:
                with open(r, encoding="utf-8") as fh:
                    d = json.load(fh) or {}
            except (OSError, ValueError):
                continue
            cajas += [c for c in d.get("cajas") or [] if isinstance(c, dict)]
            caras += [c for c in d.get("caras") or [] if isinstance(c, dict)]
    if not cajas and not caras:
        return None
    return {"cajas": sorted(cajas, key=lambda c: c.get("t0", 0)), "caras": sorted(caras, key=lambda c: c.get("t", 0))}


def render(ruta_plan: str, salida: str, cache_dir: str | None = None, jobs: int | None = None,
           forzar: bool = False, log=print, preview: bool = False, escala: float | None = None,
           progreso=None, rango: tuple | None = None, calidad: str | None = None,
           plataforma: str | None = None) -> dict:
    """Renderiza `ruta_plan` a `salida`.

    calidad: "rapida" | "normal" | "maxima" (engine/calidad.py; por defecto DEVEYES_CALIDAD_RENDER o "normal").
    plataforma: id de engine.calidad.PLATAFORMAS (tope de bitrate/peso de la salida; el formato y el volumen se
    aplican antes al plan con calidad.aplicar_plataforma).

    Etapas (5-oct-2026): las tomas, el audio y los PNG/escenas corren A LA VEZ (audio y overlays en hilos aparte);
    la pasada final va por SEGMENTOS de ~8 s en paralelo, cada uno cacheado por su contenido, y se une sin
    recodificar (concat + stream copy) con el audio en AAC. Si solo cambió un texto, solo se rehace su segmento.

    rango=(a, b): solo el tramo [a, b) de la salida (s). Usa las mismas tomas y racimos (misma caché) que el
    render completo, pero solo los racimos que tocan [a, b]; la pasada final lee esa base desplazada al segundo
    donde empieza su primer racimo (-itsoffset), con el audio completo y los overlays con tiempos absolutos, y
    recorta la salida con -ss a -t (b - a). Las transiciones de los bordes quedan exactas.

    preview: mitad de resolución (o `escala`), codificación rápida y caché aparte (`<caché>/preview`).
    progreso(etapa, fraccion): callback opcional para la interfaz (etapa = tomas|union|audio|png|final).
    """
    import threading

    from . import calidad as Q
    from .procesos import Ejecutor, comprobar
    t0 = time.perf_counter()
    tiempos = {}
    prog = progreso or (lambda *a: None)
    plan, avisos = cargar_plan(ruta_plan)
    for a in avisos:
        log(f"   aviso: {a}")
    raiz = os.path.abspath(cache_dir) if cache_dir else Cache().raiz
    try:   # metraje crudo (HDR, VFR, girado, 10 bits): proxy SDR/CFR por archivo, para las dos rutas (docs/cuadro.md)
        from videostudio.cuadro import ingesta
    except ImportError:
        ingesta = None
    if ingesta is not None:
        n_proxy = ingesta.preparar_plan(plan, log, cache_dir=raiz, progreso=prog)
        if n_proxy:
            log(f"   ingesta: {n_proxy} fuente(s) con proxy SDR/CFR")
    cache = Cache(os.path.join(raiz, "preview") if preview else raiz)
    if preview:
        escalar_plan(plan, escala or escala_preview())
    alto_max = (Q.PLATAFORMAS.get(plataforma or "") or {}).get("alto_max")
    lado_corto = min(plan.W, plan.H)
    # p. ej. WhatsApp: «720p» = lado corto de 720 (1280x720 o 720x1280; antes el vertical bajaba a 404x720)
    if alto_max and not preview and lado_corto > alto_max:
        escalar_plan(plan, alto_max / lado_corto)
        cache = Cache(os.path.join(raiz, f"alto{alto_max}"))
    pf = Q.perfil(plan, calidad, preview=preview, plataforma=plataforma)
    cint, venc_int = pf["codec_int"], pf["venc_int"]
    jobs = jobs or jobs_tomas(cint)
    ff.avisos_encoder.clear()
    log(f"{'VISTA PREVIA | ' if preview else ''}Plan: {plan.titulo} | {plan.W}x{plan.H}@{plan.fps} | "
        f"{plan.total:.2f} s | {len(plan.grupos)} grupos, {sum(len(g.tomas) for g in plan.grupos)} tomas, "
        f"{len(plan.overlays)} overlays | calidad {pf['modo']} ({cint} / {pf['codec']})")
    log(f"Caché: {cache.raiz}")

    # ---------------------------------------------------------------- audio y overlays en paralelo con las tomas
    from concurrent.futures import Future

    from .capas import componer_capas, mezclar_audio_capas
    res_audio, res_png = {}, {}
    png_listo = Future()
    try:
        from videostudio import audio_pro
    except ImportError:
        audio_pro = None
    ctx_tarea = __import__("videostudio.engine.procesos", fromlist=["actual"]).actual()

    def hilo_audio():
        from . import procesos
        tok = procesos._actual.set(ctx_tarea)
        try:
            ta = time.perf_counter()
            prog("audio", 0.0)
            con_pro = audio_pro is not None and audio_pro.activo(plan)
            au, hit = audio_pro.render(plan, cache, log=log) if con_pro \
                else render_audio(plan, cache)   # audio de producción (docs/audio-pro.md) si el plan lo pide
            if con_pro:   # informe de M (voz ≥ +10 dB por palabra, LUFS, SFX): lo lee el crítico (P)
                try:
                    res_audio["audio_pro"] = audio_pro.informe(plan, cache)
                except Exception as e:  # noqa: BLE001
                    log(f"   aviso: sin informe de audio_pro ({e})")
            au = mezclar_audio_capas(ruta_plan, plan, au, cache, preview=preview, escala=escala, log=log)
            au, nivel = nivelar(plan, au, cache, log=log)   # objetivo LUFS exacto, pico verdadero bajo el techo
            aac = au
            if rango is None:   # AAC listo para la unión final (stream copy), cacheado aparte del WAV
                aac = cache.ruta("audio", clave("aac", au, plan.cod["audio_kbps"], plan.total), ".m4a")
                if not os.path.exists(aac):
                    tmp_a = Cache.tmp_de(aac)
                    ff.run(["-i", au, "-c:a", "aac", "-b:a", f"{plan.cod['audio_kbps']}k", "-ar", "48000",
                            "-t", f"{plan.total:.6f}", tmp_a], desc="audio AAC")
                    Cache.publicar(tmp_a, aac)
            res_audio.update(audio=au, aac=aac, hit=hit, nivel=nivel, t=time.perf_counter() - ta)
            prog("audio", 1.0)
        except BaseException as e:  # noqa: BLE001
            res_audio["error"] = e
        finally:
            procesos._actual.reset(tok)

    plan_f = plan
    a_r = b_r = None
    if rango is not None:
        a_r, b_r = float(rango[0]), float(rango[1])
        a_r = max(0.0, cuadro(a_r, plan.fps) / plan.fps)
        b_r = min(plan.total, cuadro(b_r, plan.fps) / plan.fps)
        if b_r <= a_r:
            raise ValueError(f"rango vacío: [{rango[0]}, {rango[1]}) con duración total {plan.total:.3f} s")
        dentro = [ov for ov in plan.overlays if ov.t_out > a_r and ov.t_in < b_r]
        lineas = {ov.linea for ov in dentro if ov.linea}
        plan_f = copy.copy(plan)
        plan_f.overlays = [ov for ov in plan.overlays if ov in dentro or (ov.linea and ov.linea in lineas)]

    def hilo_png():
        from . import procesos
        tok = procesos._actual.set(ctx_tarea)
        try:
            tp = time.perf_counter()
            prog("png", 0.0)
            ovs = plan_f.overlays
            escenas = [i for i, ov in enumerate(ovs) if ov.tipo == "escena"]
            resto = [i for i in range(len(ovs)) if i not in escenas]
            salida_png = [None] * len(ovs)
            hits = [0]

            def uno(i):
                if res_png.get("parar"):   # otra etapa ya falló: no se siguen generando overlays
                    return
                p, h = png_overlay(ovs[i], cache, plan.fps)
                salida_png[i] = p
                hits[0] += h
            # escenas (navegador headless): 2 a la vez, cada una con sus navegadores; el resto (Pillow) en 4 hilos
            with Ejecutor(max_workers=2) as ex_e, Ejecutor(max_workers=4) as ex_r:
                fe = [ex_e.submit(uno, i) for i in escenas]
                fr = [ex_r.submit(uno, i) for i in resto]
                for f in fe + fr:
                    f.result()
            res_png.update(pngs=salida_png, hits=hits[0], t=time.perf_counter() - tp)
            png_listo.set_result(True)
            prog("png", 1.0)
        except BaseException as e:  # noqa: BLE001
            res_png["error"] = e
            png_listo.set_exception(e)
        finally:
            procesos._actual.reset(tok)

    th_a = threading.Thread(target=hilo_audio, name="render-audio", daemon=True)
    th_p = threading.Thread(target=hilo_png, name="render-png", daemon=True)
    th_a.start()
    th_p.start()

    # ---------------------------------------------------------------- tomas
    t = time.perf_counter()
    prog("tomas", 0.0)
    grupos = preparar_tomas(plan, cache, venc_int)
    sel, t_base, grupos_render = None, 0.0, grupos
    if rango is not None:
        seq, enl, racs = racimos_de(plan, grupos)
        fa, fb = cuadro(a_r, plan.fps), cuadro(b_r, plan.fps)
        sel, ini, f_base = [], 0, None
        for ri, r in enumerate(racs):
            L = _largo_racimo(seq, enl, r, plan.fps)
            if ini < fb and ini + L > fa:
                sel.append(ri)
                f_base = ini if f_base is None else f_base
            ini += L
        t_base = (f_base or 0) / plan.fps
        grupos_render = [[seq[i] for ri in sel for i in racs[ri]]]
        log(f"Rango [{a_r:.3f}, {b_r:.3f}) s: {len(sel)} racimos, {len(grupos_render[0])} tomas, base desde {t_base:.3f} s")

    def prog_tomas(k, n, tt):
        prog("tomas", k / max(1, n))
        if k == n or k % 10 == 0:
            log(f"   tomas {k}/{n}")
    canal = None
    try:
        if rango is None:   # tomas, racimos y segmentos de la pasada final en canal (ver _canal)
            canal = _canal(plan, grupos, cache, pf, ruta_plan, png_listo, res_png, forzar, preview, escala, jobs,
                           log, prog, tiempos)
            hechas, reusadas, est_union = canal["hechas"], canal["reusadas"], canal["union"]
            log(f"[1/5] tomas: {hechas} renderizadas, {reusadas} desde caché ({tiempos['tomas']:.1f} s, "
                f"{jobs} en paralelo)")
            log(f"[2/5] unión: {est_union['racimos_nuevos']} racimos con transición renderizados, "
                f"{est_union['racimos_cache']} desde caché, {est_union['tomas_directas']} tomas directas "
                f"(+{tiempos['base']:.1f} s tras la última toma)")
        else:
            hechas, reusadas = render_tomas(grupos_render, jobs, prog_tomas)
            tiempos["tomas"] = time.perf_counter() - t
            log(f"[1/5] tomas: {hechas} renderizadas, {reusadas} desde caché ({tiempos['tomas']:.1f} s, {jobs} en paralelo)")

            # -------------------------------------------------------- unión (racimos con transición)
            t = time.perf_counter()
            prog("union", 0.0)
            comprobar()
            base, est_union = unir_por_grupos(plan, grupos, cache, venc_int, jobs, solo=sel)
            tiempos["base"] = time.perf_counter() - t
            log(f"[2/5] unión: {est_union['racimos_nuevos']} racimos con transición renderizados, "
                f"{est_union['racimos_cache']} desde caché, {est_union['tomas_directas']} tomas directas "
                f"({tiempos['base']:.1f} s)")
    except BaseException:
        res_png["parar"] = True
        raise
    finally:
        th_a.join()
        th_p.join()
    for r in (res_audio, res_png):
        if "error" in r:
            raise r["error"]
    audio, hit_audio = res_audio["audio"], res_audio["hit"]
    tiempos["audio"] = res_audio["t"]
    log(f"[3/5] audio: {'caché' if hit_audio else 'renderizado'} ({tiempos['audio']:.1f} s, en paralelo)")
    pngs, png_hits = res_png["pngs"], res_png["hits"]
    tiempos["png"] = res_png["t"]
    log(f"[4/5] overlays PNG: {len(pngs) - png_hits} generados, {png_hits} desde caché ({tiempos['png']:.1f} s, "
        "en paralelo)")
    comprobar()

    # ---------------------------------------------------------------- final
    t = time.perf_counter()
    prog("final", 0.0)
    codec, venc = pf["codec"], pf["venc"]
    sidecar = os.path.splitext(salida)[0] + ".render.json"
    previo, previo_info = None, {}
    if os.path.exists(sidecar) and os.path.exists(salida):
        try:
            with open(sidecar, encoding="utf-8") as fh:
                previo_info = json.load(fh) or {}
            previo = previo_info.get("clave_final")
        except Exception:
            previo, previo_info = None, {}
    est_final = {}
    if rango is not None:
        # pistas libres V2+ (clips, máscaras, fusión, mates, ajuste, secuencias anidadas): engine/capas.py
        base = componer_capas(ruta_plan, plan, base, cache, venc_int, t_base=t_base, rango=(a_r, b_r),
                              preview=preview, escala=escala, log=log)
        args, fc = filtro_final(plan_f, pngs)
        kfinal = clave("final_rango", clave("final", base, audio, args, fc, plan.cod, plan.total, venc), a_r, b_r,
                       t_base)
        if previo == kfinal and not forzar:
            codec_usado, hit_final = "(sin cambios)", True
        else:
            codec_usado = _final_rango(plan, base, audio, args, fc, cache, salida, kfinal, venc, codec, a_r, b_r,
                                       t_base, progreso=lambda f: prog("final", f))
            hit_final = False
    else:
        kfinal = clave("final_seg", canal["claves"], res_audio["aac"], plan.cod["audio_kbps"])
        est_final = dict(segmentos=canal["segmentos"], segmentos_nuevos=canal["segmentos_nuevos"],
                         segundos_nuevos=canal["segundos_nuevos"],
                         paralelo=jobs)
        hit_final = est_final["segmentos_nuevos"] == 0 and previo == kfinal and not forzar
        if not hit_final:
            _unir_final(plan, cache, canal["claves"], res_audio["aac"], salida)
        codec_usado = codec
    tiempos["final"] = time.perf_counter() - t
    if canal is not None:   # la pasada final corrió en canal con las tomas: su tiempo propio es lo que siguió a ellas
        tiempos["final"] += max(0.0, canal["t_canal"] - tiempos["tomas"] - tiempos["base"])
    prog("final", 1.0)
    if est_final:
        log(f"[5/5] pasada final: {est_final['segmentos_nuevos']}/{est_final['segmentos']} segmentos con {codec} "
            f"(en canal con las tomas), el resto desde caché; unión sin recodificar (+{tiempos['final']:.1f} s)")
    else:
        log(f"[5/5] pasada final: {'sin cambios, se conserva' if hit_final else 'hecha con ' + codec_usado} "
            f"({tiempos['final']:.1f} s)")
    for av in ff.avisos_encoder:
        log(f"   aviso: {av}")
    # medición del MP4 terminado (el AAC mueve el pico): si se sale del objetivo, se corrige sin tocar el video
    audio_medido = None
    if not preview and rango is None and os.path.exists(salida):
        if hit_final and previo_info.get("audio_medido"):
            audio_medido = previo_info["audio_medido"]
        else:
            audio_medido = verificar_audio(plan, salida, log=log)
    tiempos["total"] = time.perf_counter() - t0
    tam = os.path.getsize(salida) if os.path.exists(salida) else 0
    info = dict(plan=plan.ruta, salida=os.path.abspath(salida), preview=preview, resolucion=f"{plan.W}x{plan.H}",
                duracion=plan.total, clave_final=kfinal, bytes=tam, calidad=pf["modo"], codec_intermedio=cint,
                tomas_renderizadas=hechas, tomas_cache=reusadas, union=est_union, audio_cache=hit_audio,
                png_cache=png_hits, png_total=len(pngs), final_sin_cambios=hit_final, codec_final=codec_usado,
                final=est_final, tiempos_s={k: round(v, 2) for k, v in tiempos.items()}, avisos=avisos,
                avisos_encoder=list(ff.avisos_encoder), audio_nivel=res_audio.get("nivel"))
    if audio_medido is not None:
        info["audio_medido"] = audio_medido
    if rango is not None:
        info["rango"] = [a_r, b_r]
    if res_audio.get("audio_pro"):
        info["audio_pro"] = res_audio["audio_pro"]
    rev = _revision_tomas(grupos)
    if rev:   # cajas/caras de las tomas por cuadro (pipeline/pasos.py las deja en ia/revision/ para el crítico)
        info["revision"] = rev
    av_cuadro = list(dict.fromkeys(a for g in grupos for tm in g if hasattr(tm, "ruta_revision")
                                   for a in (getattr(tm, "avisos", None) or [])))
    if av_cuadro:   # avisos de las tomas por cuadro (cue fuera del corte, elemento no instalado…) al registro
        for a in av_cuadro[:40]:
            log(f"   aviso: {a}")
        info["avisos_cuadro"] = av_cuadro[:200]
    with open(sidecar, "w", encoding="utf-8") as fh:
        json.dump(info, fh, ensure_ascii=False, indent=2)
    if not preview and rango is None:
        seg_tomas_nuevas = canal["seg_tomas_nuevas"]
        Q.calibrar(pf["modo"], {"tomas": tiempos["tomas"], "union": tiempos["base"], "final": tiempos["final"]},
                   {"tomas": seg_tomas_nuevas, "union": seg_tomas_nuevas if est_union["racimos_nuevos"] else 0,
                    "final": est_final.get("segundos_nuevos", 0)})
    log(f"OK -> {salida}  ({tam / 1e6:.1f} MB, total {tiempos['total']:.1f} s)")
    return info
