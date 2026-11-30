# -*- coding: utf-8 -*-
"""Exportación desde el editor (bloque I) y advertencias tempranas (J3), 5-oct-2026.

- PLATAFORMAS y CALIDADES: presets de respaldo. Si el motor publica los suyos (`engine.calidad` o
  `exportar.cola`, ver `presets()`), se usan esos.
- Cola de render por proyecto (`<proyecto>/editor_cola.json`): cada trabajo congela el plan al encolarse (puedes
  seguir editando), se renderiza en un hilo «cola-<pid>» uno tras otro y se puede cancelar o reintentar.
- Derivados de un MP4 terminado: GIF, solo audio, fotogramas (ZIP) y portada automática.
- diagnostico(proy, plan): lo que haría fallar o verse mal la exportación, ANTES de exportar.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
import time
import uuid
import zipfile

from . import medios, modelo as M

_NO_VENTANA = getattr(subprocess, "CREATE_NO_WINDOW", 0)

PLATAFORMAS = {
    "youtube": {"nombre": "YouTube", "formato": "16:9", "lufs": -14, "nota": "1080p, alta calidad"},
    "shorts": {"nombre": "YouTube Shorts", "formato": "9:16", "lufs": -14, "nota": "vertical 1080x1920"},
    "tiktok": {"nombre": "TikTok", "formato": "9:16", "lufs": -14, "nota": "vertical, máx. 287 MB"},
    "reels": {"nombre": "Instagram Reels", "formato": "9:16", "lufs": -14, "nota": "vertical, zonas seguras de Meta"},
    "instagram_1x1": {"nombre": "Instagram cuadrado", "formato": "1:1", "lufs": -14, "nota": "1080x1080"},
    "linkedin": {"nombre": "LinkedIn", "formato": "1:1", "lufs": -14, "nota": "cuadrado, se ve mejor en el feed"},
    "whatsapp": {"nombre": "WhatsApp", "formato": None, "lufs": -14, "alto_max": 720, "mb_max": 16,
                 "nota": "720p ligero (≈16 MB)"},
    "evento": {"nombre": "Pantalla de evento", "formato": "16:9", "lufs": -16, "calidad_min": "maxima",
               "nota": "1080p máxima calidad, volumen más bajo para sala"},
    "original": {"nombre": "Como está", "formato": None, "lufs": None, "nota": "formato del proyecto"},
}
CALIDADES = {
    "rapida": {"nombre": "Rápida", "nota": "borrador: codificación veloz", "preview": True, "escala": 1.0},
    "normal": {"nombre": "Normal", "nota": "buena calidad y peso medio", "calidad": 20, "preset_x264": "medium"},
    "maxima": {"nombre": "Máxima", "nota": "la mejor imagen; tarda más", "calidad": 16, "preset_x264": "slow"},
}


def presets() -> dict:
    """{plataformas, calidades, motor}: los del motor si existen, si no los de respaldo."""
    for mod in ("videostudio.engine.calidad", "videostudio.exportar.cola"):
        try:
            m = __import__(mod, fromlist=["x"])
        except Exception:
            continue
        pl = getattr(m, "PLATAFORMAS", None) or getattr(m, "PRESETS_PLATAFORMA", None)
        ca = getattr(m, "CALIDADES", None)
        if pl or ca:
            return {"plataformas": {**PLATAFORMAS, **(pl or {})}, "calidades": {**CALIDADES, **(ca or {})},
                    "motor": mod}
    return {"plataformas": PLATAFORMAS, "calidades": CALIDADES, "motor": None}


# ====================================================================== plan para un trabajo
def _motor():
    """engine.calidad (contrato del motor, 5-oct-2026) si existe: aplicar_plataforma + render(calidad, plataforma)."""
    try:
        from videostudio.engine import calidad as Q
        import inspect
        from videostudio.engine.render import render
        if "plataforma" in inspect.signature(render).parameters and hasattr(Q, "aplicar_plataforma"):
            return Q
    except Exception:
        pass
    return None


ORDEN_CAL = ("rapida", "normal", "maxima")


def calidad_efectiva(plataforma: str, calidad: str) -> str:
    """Sube la calidad al mínimo que pide la plataforma (p. ej. pantalla de evento → Máxima)."""
    m = (presets()["plataformas"].get(plataforma) or {}).get("calidad_min")
    if m in ORDEN_CAL and calidad in ORDEN_CAL and ORDEN_CAL.index(m) > ORDEN_CAL.index(calidad):
        return m
    return calidad


def plan_para(plan: dict, plataforma: str, calidad: str) -> tuple[dict, list]:
    import copy
    Q = _motor()
    if Q:
        return Q.aplicar_plataforma(plan, plataforma)
    p = copy.deepcopy(plan)
    pre = presets()
    pl = pre["plataformas"].get(plataforma) or PLATAFORMAS["original"]
    ca = pre["calidades"].get(calidad) or CALIDADES["normal"]
    cambios = []
    fmt = pl.get("formato")
    if fmt:
        d = M.dimensiones(p)
        actual = "16:9" if d["W"] * 9 == d["H"] * 16 else ("9:16" if d["W"] * 16 == d["H"] * 9 else
                                                       ("1:1" if d["W"] == d["H"] else None))
        if actual != fmt:
            from videostudio.pipeline.formatos import crear_version
            p, cambios = crear_version(p, fmt, plataforma if plataforma in ("tiktok", "reels", "shorts") else None)
    if pl.get("lufs") is not None:
        p.setdefault("mezcla", {})["lufs"] = pl["lufs"]
    if "calidad" in ca:
        cod = p.setdefault("proyecto", {}).setdefault("codificacion", {})
        cod["calidad"] = ca["calidad"]
        if ca.get("preset_x264"):
            cod["preset_x264"] = ca["preset_x264"]
    return p, cambios


# ====================================================================== cola de render
_hilos: dict[str, threading.Thread] = {}
_cancelar: set = set()
_lock = threading.RLock()


def _ruta_cola(proy) -> str:
    return os.path.join(proy.carpeta, "editor_cola.json")


def leer_cola(proy) -> list:
    with _lock:      # en Windows, os.replace falla si otro hilo tiene el archivo abierto: lecturas y escrituras en serie
        try:
            with open(_ruta_cola(proy), encoding="utf-8") as fh:
                return json.load(fh)
        except (OSError, ValueError):
            return []


def _guardar_cola(proy, cola: list):
    with _lock:
        tmp = _ruta_cola(proy) + f".{threading.get_ident()}.tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(cola, fh, ensure_ascii=False, indent=1)
        for intento in range(20):        # antivirus o indexador con el archivo abierto: reintenta un momento
            try:
                os.replace(tmp, _ruta_cola(proy))
                return
            except PermissionError:
                time.sleep(0.05 * (intento + 1))
        os.replace(tmp, _ruta_cola(proy))


def _mutar(proy, jid: str, **cambios):
    with _lock:
        cola = leer_cola(proy)
        for j in cola:
            if j["id"] == jid:
                j.update(cambios)
        _guardar_cola(proy, cola)


def _nombre_archivo(proy, plataforma: str, calidad: str) -> str:
    base = "".join(c if c.isalnum() else "_" for c in (proy.meta.get("nombre") or "video"))[:40].strip("_") or "video"
    return f"{base}_{plataforma}_{calidad}_{time.strftime('%H%M%S')}.mp4"


def encolar(proy, plan: dict, trabajos: list) -> list:
    """trabajos: [{plataforma, calidad}]. Congela el plan de cada uno y arranca el hilo de la cola."""
    nuevos = []
    os.makedirs(os.path.join(proy.carpeta, "salidas"), exist_ok=True)
    with _lock:
        cola = leer_cola(proy)
        for t in trabajos:
            pl = t.get("plataforma") or "original"
            ca = calidad_efectiva(pl, t.get("calidad") or "normal")
            jid = uuid.uuid4().hex[:8]
            p, cambios = plan_para(plan, pl, ca)
            ruta_plan = os.path.join(proy.carpeta, f".cola_{jid}.plan.json")
            with open(ruta_plan, "w", encoding="utf-8") as fh:
                json.dump(p, fh, ensure_ascii=False)
            j = {"id": jid, "plataforma": pl, "calidad": ca, "estado": "en_cola", "pct": 0.0, "etapa": "",
                 "creado": time.time(), "salida": os.path.join(proy.carpeta, "salidas", _nombre_archivo(proy, pl, ca)),
                 "plan": ruta_plan, "cambios": cambios[:8], "error": None}
            cola.append(j)
            nuevos.append(j)
        _guardar_cola(proy, cola)
    arrancar(proy)
    return nuevos


def arrancar(proy):
    pid = os.path.basename(proy.carpeta)
    with _lock:      # el hilo se da de baja bajo el mismo candado: no se pierde un trabajo encolado justo al terminar
        h = _hilos.get(pid)
        if h and h.is_alive():
            return
        h = threading.Thread(target=_trabajar, args=(proy,), name=f"cola-{pid}", daemon=True)
        _hilos[pid] = h
        h.start()


def _ctx_tarea(tid: str):
    try:
        from videostudio.engine import procesos
        return procesos.tarea(tid)
    except Exception:
        import contextlib
        return contextlib.nullcontext()


def _post_plataforma(j: dict, log):
    """WhatsApp: 720p y tope de peso (re-codifica el MP4 terminado)."""
    pl = presets()["plataformas"].get(j["plataforma"]) or {}
    if not (pl.get("alto_max") or pl.get("mb_max")):
        return
    ruta = j["salida"]
    dur = medios.duracion(ruta) or 1.0
    kbps = int((pl.get("mb_max", 50) * 8192 / dur) * 0.92) - 128
    kbps = max(400, min(kbps, 6000))
    tmp = ruta[:-4] + ".tmp.mp4"
    alto = pl.get("alto_max", 1080)
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", ruta, "-vf",
                    f"scale=-2:'min({alto},ih)'", "-c:v", "libx264", "-preset", "medium", "-b:v", f"{kbps}k",
                    "-maxrate", f"{int(kbps * 1.2)}k", "-bufsize", f"{kbps * 2}k", "-c:a", "aac", "-b:a", "128k",
                    "-movflags", "+faststart", tmp], check=True, creationflags=_NO_VENTANA, timeout=3600)
    os.replace(tmp, ruta)


def _trabajar(proy):
    try:
        _trabajar_cola(proy)
    except Exception as e:  # noqa: BLE001  (el hilo no debe morir callado: deja el error en el trabajo en curso)
        try:
            with _lock:
                cola = leer_cola(proy)
                for j in cola:
                    if j["estado"] == "renderizando":
                        j.update(estado="error", error=f"La cola se detuvo: {e}"[:600])
                _guardar_cola(proy, cola)
        except Exception:  # noqa: BLE001
            pass


def _trabajar_cola(proy):
    from videostudio.engine.render import render
    pid = os.path.basename(proy.carpeta)
    while True:
        with _lock:
            cola = leer_cola(proy)
            j = next((x for x in cola if x["estado"] == "en_cola"), None)
            if j:
                j["estado"], j["inicio"] = "renderizando", time.time()
                _guardar_cola(proy, cola)
            else:
                _hilos.pop(pid, None)
        if not j:
            return
        jid = j["id"]
        ca = presets()["calidades"].get(j["calidad"]) or {}

        def prog(etapa, f, jid=jid):
            if jid in _cancelar:
                raise RuntimeError("Cancelado por el usuario")
            pesos = {"tomas": (0.0, 0.55), "union": (0.55, 0.65), "audio": (0.65, 0.7), "png": (0.7, 0.72),
                     "final": (0.72, 0.98)}
            a, b = pesos.get(etapa, (0, 1))
            _mutar(proy, jid, pct=round(a + (b - a) * float(f or 0), 3), etapa=etapa)
        try:
            with _ctx_tarea(f"cola_{pid}_{jid}"):
                if _motor():
                    kw = {"calidad": j["calidad"], "plataforma": j["plataforma"]}
                else:
                    kw = {"preview": True, "escala": ca.get("escala", 1.0)} if ca.get("preview") else {}
                render(j["plan"], j["salida"], log=lambda m: None, progreso=prog, **kw)
                if jid in _cancelar:
                    raise RuntimeError("Cancelado por el usuario")
                if not _motor():
                    _post_plataforma(j, None)
            _mutar(proy, jid, estado="listo", pct=1.0, etapa="listo", fin=time.time(),
                   mb=round(os.path.getsize(j["salida"]) / 1048576, 1))
            j["estado"] = "listo"
        except Exception as e:  # noqa: BLE001
            cancel = jid in _cancelar or "Cancelado" in str(e)
            _mutar(proy, jid, estado="cancelado" if cancel else "error", error=None if cancel else str(e)[-600:],
                   fin=time.time())
        finally:
            _cancelar.discard(jid)
            try:
                from videostudio.engine import procesos
                procesos.terminar(f"cola_{pid}_{jid}")
            except Exception:  # noqa: BLE001
                pass
            try:
                if j.get("estado") == "listo":
                    os.remove(j["plan"])
            except OSError:
                pass


def reparar(proy):
    """Trabajos «renderizando» sin hilo vivo (la app se cerró a medio render) → error con «Reintentar»."""
    pid = os.path.basename(proy.carpeta)
    with _lock:
        h = _hilos.get(pid)
        if h and h.is_alive():
            return
        cola = leer_cola(proy)
        rotos = [j for j in cola if j["estado"] == "renderizando"]
        for j in rotos:
            j.update(estado="error", error="Se interrumpió (la app se cerró a medio render). Reintenta.")
        if rotos:
            _guardar_cola(proy, cola)
        if any(j["estado"] == "en_cola" for j in cola):
            arrancar(proy)


def cancelar(proy, jid: str) -> bool:
    cola = leer_cola(proy)
    j = next((x for x in cola if x["id"] == jid), None)
    if not j:
        return False
    if j["estado"] == "en_cola":
        _mutar(proy, jid, estado="cancelado")
        return True
    if j["estado"] == "renderizando":
        _cancelar.add(jid)
        try:
            from videostudio.engine import procesos
            procesos.cancelar(f"cola_{os.path.basename(proy.carpeta)}_{jid}")
        except Exception:
            pass
        return True
    return False


def reintentar(proy, jid: str, plan_actual: dict | None = None) -> dict | None:
    """Vuelve a encolar el trabajo (con su plan congelado; si se borró, con el plan actual)."""
    j = next((x for x in leer_cola(proy) if x["id"] == jid), None)
    if not j:
        return None
    if not os.path.isfile(j.get("plan") or ""):
        if plan_actual is None:
            return None
        p, _ = plan_para(plan_actual, j["plataforma"], j["calidad"])
        with open(j["plan"], "w", encoding="utf-8") as fh:
            json.dump(p, fh, ensure_ascii=False)
    _mutar(proy, jid, estado="en_cola", pct=0.0, error=None, etapa="")
    arrancar(proy)
    return j


def limpiar_cola(proy):
    with _lock:
        _guardar_cola(proy, [j for j in leer_cola(proy) if j["estado"] in ("en_cola", "renderizando")])


# ====================================================================== derivados
def _ff(args, timeout=1800):
    p = subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", creationflags=_NO_VENTANA, timeout=timeout)
    if p.returncode:
        raise RuntimeError("ffmpeg: " + (p.stderr or "")[-400:])


def derivado(origen: str, tipo: str, carpeta: str, a: float = 0.0, b: float | None = None, cada: float = 1.0,
             formato_audio: str = "m4a") -> str:
    """GIF (≤ 15 s, 480 px, 12 fps, paleta propia), solo audio (m4a | mp3 | wav) o fotogramas PNG en un ZIP."""
    os.makedirs(carpeta, exist_ok=True)
    base = os.path.splitext(os.path.basename(origen))[0]
    dur = medios.duracion(origen) or 0
    b = dur if b is None or b <= a else min(b, dur or b)
    if tipo == "gif":
        b = min(b, a + 15)
        out = os.path.join(carpeta, f"{base}_{a:.0f}-{b:.0f}.gif")
        _ff(["-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", origen, "-vf",
             "fps=12,scale=480:-2:flags=lanczos,split[s0][s1];[s0]palettegen=max_colors=128[p];[s1][p]paletteuse=dither=bayer",
             "-loop", "0", out])
        return out
    if tipo == "audio":
        ext = formato_audio if formato_audio in ("m4a", "mp3", "wav") else "m4a"
        out = os.path.join(carpeta, f"{base}.{ext}")
        cod = {"m4a": ["-c:a", "aac", "-b:a", "256k"], "mp3": ["-c:a", "libmp3lame", "-q:a", "2"],
               "wav": ["-c:a", "pcm_s16le"]}[ext]
        _ff(["-i", origen, "-vn", *cod, out])
        return out
    if tipo == "fotogramas":
        tmp = os.path.join(carpeta, f"_{base}_cuadros")
        shutil.rmtree(tmp, ignore_errors=True)
        os.makedirs(tmp)
        _ff(["-ss", f"{a:.3f}", "-t", f"{max(0.04, b - a):.3f}", "-i", origen, "-vf", f"fps=1/{max(0.04, cada):g}",
             os.path.join(tmp, "cuadro_%04d.png")])
        out = os.path.join(carpeta, f"{base}_fotogramas.zip")
        with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
            for f in sorted(os.listdir(tmp)):
                z.write(os.path.join(tmp, f), f)
        shutil.rmtree(tmp, ignore_errors=True)
        return out
    raise ValueError(f"Tipo desconocido: {tipo}")


def portada(plan: dict, carpeta: str, salida: str, titulo: str | None = None, n: int = 12) -> dict:
    """Portada automática: elige el cuadro más nítido, luminoso y colorido de la línea de tiempo (uno por toma,
    hasta `n`) y le pone el título con contorno. Devuelve {ruta, t, candidatos: [{t, puntaje}]}."""
    import io

    import numpy as np
    from PIL import Image, ImageDraw, ImageFont
    mapa = [x for x in M.mapa_tiempo(plan) if not x["toma"].get("negro")]
    if not mapa:
        raise ValueError("El video no tiene tomas con imagen")
    paso = max(1, len(mapa) // n)
    cands = []
    for x in mapa[::paso][:n]:
        t = (x["t0"] + x["t1"]) / 2
        try:
            b, _ = medios.cuadro_timeline(plan, t, carpeta, 640)
        except Exception:
            continue
        im = Image.open(io.BytesIO(b)).convert("RGB")
        a = np.asarray(im, dtype=np.float32)
        g = a.mean(axis=2)
        nitidez = float(np.var(g[1:, :] - g[:-1, :]) + np.var(g[:, 1:] - g[:, :-1]))
        luz = 1.0 - abs(float(g.mean()) - 128) / 128
        rg, yb = a[..., 0] - a[..., 1], 0.5 * (a[..., 0] + a[..., 1]) - a[..., 2]
        color = float(np.sqrt(rg.std() ** 2 + yb.std() ** 2) + 0.3 * np.sqrt(rg.mean() ** 2 + yb.mean() ** 2))
        cands.append({"t": round(t, 3), "puntaje": round(min(nitidez, 900) / 900 * 0.45 + luz * 0.3 + min(color, 90) / 90 * 0.25, 3)})
    if not cands:
        raise ValueError("No pude leer cuadros del video")
    mejor = max(cands, key=lambda c: c["puntaje"])
    d = M.dimensiones(plan)
    W = 1280 if d["W"] >= d["H"] else 720
    b, _ = medios.cuadro_timeline(plan, mejor["t"], carpeta, W)
    im = Image.open(io.BytesIO(b)).convert("RGB")
    titulo = (titulo if titulo is not None else plan.get("titulo") or "").strip()
    if titulo:
        dr = ImageDraw.Draw(im)
        tam = max(28, int(im.width * (0.075 if im.width > im.height else 0.1)))
        fuente = None
        for f in ("C:/Windows/Fonts/seguibl.ttf", "C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/impact.ttf"):
            if os.path.isfile(f):
                fuente = ImageFont.truetype(f, tam)
                break
        fuente = fuente or ImageFont.load_default()
        # partir en renglones que quepan en el 88 % del ancho
        pal, lineas, ln = titulo.upper().split(), [], ""
        for w in pal:
            prueba = (ln + " " + w).strip()
            if dr.textlength(prueba, font=fuente) > im.width * 0.88 and ln:
                lineas.append(ln)
                ln = w
            else:
                ln = prueba
        lineas.append(ln)
        lineas = lineas[:3]
        alto = len(lineas) * int(tam * 1.15)
        y = int(im.height * 0.86) - alto
        # degradado oscuro abajo para contraste
        sombra = Image.new("L", (1, im.height), 0)
        for yy in range(im.height):
            sombra.putpixel((0, yy), int(190 * max(0.0, (yy - im.height * 0.45) / (im.height * 0.55))))
        negro = Image.new("RGB", im.size, (0, 0, 0))
        im = Image.composite(negro, im, sombra.resize(im.size))
        dr = ImageDraw.Draw(im)
        for k, l in enumerate(lineas):
            w = dr.textlength(l, font=fuente)
            dr.text(((im.width - w) / 2, y + k * int(tam * 1.15)), l, font=fuente, fill=(255, 255, 255),
                    stroke_width=max(2, tam // 14), stroke_fill=(0, 0, 0))
    os.makedirs(os.path.dirname(salida), exist_ok=True)
    im.save(salida, "JPEG", quality=92)
    return {"ruta": salida, "t": mejor["t"], "candidatos": cands}


# ====================================================================== advertencias tempranas (J3)
def diagnostico(proy, plan: dict) -> list:
    """[{nivel: error|aviso|info, texto, t?, sel?}]: lo que haría fallar o verse mal al exportar."""
    from . import guardado
    out = []
    errores, avisos = guardado.validar(proy, plan)
    for e in errores[:10]:
        out.append({"nivel": "error", "texto": str(e)})
    for alias, v in (plan.get("fuentes") or {}).items():
        ruta, _ = medios.resolver_fuente(plan, alias, proy.carpeta)
        if not ruta:
            r = v if isinstance(v, str) else (v or {}).get("ruta")
            out.append({"nivel": "error", "texto": f"Falta el archivo de la fuente {alias}: {os.path.basename(str(r))}",
                        "relinkear": alias})
    durs = medios.duraciones_fuentes(plan, proy.carpeta)
    for x in M.mapa_tiempo(plan):
        t = x["toma"]
        if t.get("negro") or not t.get("fuente"):
            continue
        d = durs.get(t["fuente"])
        fin = float(t.get("inicio", 0)) + M.consumo_fuente(t, x["t1"] - x["t0"])
        if d and fin > d + 0.05:
            out.append({"nivel": "aviso", "texto": f"El clip en {x['t0']:.1f} s pide {fin - d:.1f} s más de lo que dura "
                        f"su video: se verá congelado al final.", "t": round(x["t0"], 2),
                        "sel": {"tipo": "toma", "g": x["g"], "k": x["k"]}})
    for i, o in enumerate(plan.get("overlays") or []):
        img = o.get("imagen")
        if isinstance(img, str):
            r = os.path.expandvars(img if os.path.isabs(img) else os.path.join(proy.carpeta, img))
            if img in (plan.get("fuentes") or {}):
                r, _ = medios.resolver_fuente(plan, img, proy.carpeta)
            if not r or not os.path.exists(r):
                out.append({"nivel": "error", "texto": f"Falta la imagen del elemento {o.get('id') or i}.",
                            "sel": {"tipo": "overlays", "i": i}})
    for nombre, f in (plan.get("tipografias") or {}).items():
        r = f if isinstance(f, str) else (f or {}).get("archivo") or (f or {}).get("ruta")
        if isinstance(r, str) and (r.lower().endswith((".ttf", ".otf"))) and not os.path.exists(
                os.path.expandvars(r if os.path.isabs(r) else os.path.join(proy.carpeta, r))):
            out.append({"nivel": "aviso", "texto": f"No encuentro la tipografía «{nombre}»: se usará otra."})
    try:
        libre = shutil.disk_usage(proy.carpeta).free / 1e9
        if libre < 3:
            out.append({"nivel": "aviso", "texto": f"Quedan {libre:.1f} GB libres en el disco: puede no alcanzar."})
    except OSError:
        pass
    for a in avisos[:6]:
        out.append({"nivel": "info", "texto": str(a)})
    return out


# ====================================================================== render de fondo (J2)
_fondo: dict[str, dict] = {}      # pid -> {hash, pendientes: [(a, b)], hilo}


def _clave_fondo(h: str, a: float, b: float) -> str:
    import hashlib
    return hashlib.sha1(f"{h}|{a:.3f}|{b:.3f}".encode()).hexdigest()[:16]


def _ruta_fondo(proy, h: str, a: float, b: float) -> str:
    return os.path.join(proy.carpeta, "salidas", "fondo", _clave_fondo(h, a, b) + ".mp4")


def fondo_estado(proy, h: str, rangos: list) -> list:
    st = _fondo.get(os.path.basename(proy.carpeta)) or {}
    out = []
    for a, b in rangos:
        r = _ruta_fondo(proy, h, a, b)
        e = "listo" if os.path.isfile(r) else ("renderizando" if st.get("actual") == (h, a, b) else
                                               ("en_cola" if st.get("hash") == h and (a, b) in st.get("pendientes", []) else "falta"))
        out.append({"a": a, "b": b, "estado": e, "clave": _clave_fondo(h, a, b)})
    return out


def fondo_lanzar(proy, plan: dict, h: str, rangos: list) -> list:
    """Renderiza en segundo plano (vista previa con efectos) los tramos `rangos` del plan con hash `h`. Un pedido
    nuevo con otro hash reemplaza la cola (lo viejo ya no sirve)."""
    pid = os.path.basename(proy.carpeta)
    st = _fondo.setdefault(pid, {})
    faltan = [(round(a, 3), round(b, 3)) for a, b in rangos
              if b - a >= 0.2 and not os.path.isfile(_ruta_fondo(proy, h, a, b))]
    st["hash"], st["pendientes"] = h, faltan
    ruta_plan = os.path.join(proy.carpeta, ".fondo.plan.json")
    with open(ruta_plan, "w", encoding="utf-8") as fh:
        json.dump(plan, fh, ensure_ascii=False)
    os.makedirs(os.path.join(proy.carpeta, "salidas", "fondo"), exist_ok=True)
    hilo = st.get("hilo")
    if faltan and not (hilo and hilo.is_alive()):
        st["hilo"] = threading.Thread(target=_fondo_trabajar, args=(proy, pid, ruta_plan), name=f"fondo-{pid}",
                                      daemon=True)
        st["hilo"].start()
    return fondo_estado(proy, h, rangos)


def _fondo_trabajar(proy, pid: str, ruta_plan: str):
    from videostudio.engine.render import render
    st = _fondo[pid]
    while st.get("pendientes"):
        h = st["hash"]
        a, b = st["pendientes"].pop(0)
        out = _ruta_fondo(proy, h, a, b)
        st["actual"] = (h, a, b)
        tmp = out[:-4] + ".tmp.mp4"
        try:
            with _ctx_tarea(f"fondo_{pid}"):
                render(ruta_plan, tmp, preview=True, rango=(a, b), log=lambda m: None)
            if st.get("hash") == h:
                os.replace(tmp, out)
        except Exception:  # noqa: BLE001  (render de fondo: si falla, el visor sigue en vivo)
            pass
        finally:
            st["actual"] = None
            if os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass
    # limpieza: deja solo los renders del hash vigente (máx. 40 archivos)
    d = os.path.join(proy.carpeta, "salidas", "fondo")
    try:
        fs = sorted((os.path.join(d, f) for f in os.listdir(d)), key=os.path.getmtime, reverse=True)
        for f in fs[40:]:
            os.remove(f)
    except OSError:
        pass
