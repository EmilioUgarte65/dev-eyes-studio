# -*- coding: utf-8 -*-
"""Prueba de un elemento del Taller: tira sobre cuadros de referencia con medidas (§4.3 paso 3).

    r = probar("proyectos/X/ia/taller/glitch_arcoiris", dur=2.0, ronda=1)
    r["ok"], r["medidas"]["ms_cuadro_p95"], r["problemas"], r["tira"]

Referencias: 2 cuadros aprobados (`docs/aprendizajes/referencias/*.png`), 1 cuadro de `assets/plugins/_muestras/a.mp4`
y 1 cuadro con cara sintética, cubiertos a la salida (1080×1920 por defecto). La línea de tiempo se parte en un
tramo por referencia (entrada fija dentro del tramo) con un golpe en los tramos impares: así se mide el parpadeo
en reposo (entrada fija, sin golpe) y la respuesta al golpe por separado.

Medidas (escala 0..255 en diferencias): ms_cuadro_p50/p95 (y ms_extra_vs_identidad en GLSL), parpadeo_reposo,
parpadeo2, respuesta_golpe, cambio_vs_entrada, recorte_extra_pct, nan_pct, cambio_en_cara; en gráficos: alfa_max,
fuera_zona_segura_pct, sobre_caras_pct, halo; en transiciones: inicio_vs_A, fin_vs_B; en sonidos: dur, pico_dbfs,
rms_dbfs. `puntaje_tecnico(prueba)` las convierte en un puntaje 0-10 con problemas (lo usa el autor si el crítico
P no está instalado o no puntúa)."""
from __future__ import annotations

import glob
import json
import os
import shutil
import subprocess
import time

import numpy as np

from . import medidas as M
from .tipos import TIPOS

RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
REFS_DIR = os.path.join(RAIZ, "docs", "aprendizajes", "referencias")
MUESTRAS = os.path.join(RAIZ, "assets", "plugins", "_muestras")
CELDA = (180, 320)        # ancho×alto de una celda de la tira (9:16)


# ============================================================================================== referencias
def _leer_img(ruta: str) -> np.ndarray | None:
    import cv2
    im = cv2.imread(ruta, cv2.IMREAD_COLOR)
    return None if im is None else cv2.cvtColor(im, cv2.COLOR_BGR2RGB)


def _cuadro_de_video(ruta: str, t: float) -> np.ndarray | None:
    import cv2
    cap = cv2.VideoCapture(ruta)
    try:
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ok, im = cap.read()
        return cv2.cvtColor(im, cv2.COLOR_BGR2RGB) if ok else None
    finally:
        cap.release()


def referencias_defecto(W: int, H: int, referencias=None) -> list[dict]:
    """[{nombre, img (uint8 W×H×3), caras: [[x,y,w,h]] normalizadas}]."""
    out = []
    rutas = list(referencias or [])
    if not rutas:
        pngs = sorted(glob.glob(os.path.join(REFS_DIR, "*.png")))
        rutas = pngs[:1] + pngs[3:4] if len(pngs) >= 4 else pngs[:2]
    for r in rutas:
        im = _leer_img(r) if isinstance(r, str) else (r if isinstance(r, np.ndarray) else None)
        if im is not None:
            out.append({"nombre": os.path.splitext(os.path.basename(r))[0] if isinstance(r, str) else "ref",
                        "img": M.cubrir(im, W, H), "caras": []})
    if referencias is None:
        a = os.path.join(MUESTRAS, "a.mp4")
        im = _cuadro_de_video(a, 1.0) if os.path.isfile(a) else None
        if im is not None:
            out.append({"nombre": "muestra_a", "img": M.cubrir(im, W, H), "caras": []})
        cara, cajas = M.cara_sintetica(W, H)
        out.append({"nombre": "cara_sintetica", "img": cara, "caras": cajas})
    if not out:
        cara, cajas = M.cara_sintetica(W, H)
        out.append({"nombre": "cara_sintetica", "img": cara, "caras": cajas})
    return out[:4]


def linea_tiempo(n: int, k: int, fps: int) -> dict:
    """Tramos (uno por referencia) y golpes (en los tramos impares, o a la mitad si hay un solo tramo)."""
    k = max(1, min(k, n))
    largo = n // k
    tramos = [(i * largo, n if i == k - 1 else (i + 1) * largo) for i in range(k)]
    golpes_n = [a + min(3, (b - a) // 3) for i, (a, b) in enumerate(tramos) if i % 2 == 1] if k > 1 else [n // 2]
    return {"tramos": tramos, "golpes_n": golpes_n, "golpes": [g / fps for g in golpes_n]}


def _valor_golpe(t: float, golpes: list) -> float:
    return float(min(1.0, sum(np.exp(-(t - g) * 8.0) for g in golpes if t >= g)))


def _tramo_de(nn: int, tramos: list) -> int:
    for i, (a, b) in enumerate(tramos):
        if a <= nn < b:
            return i
    return len(tramos) - 1


# ============================================================================================== tira / preview
def _celda(img: np.ndarray, texto: str = "") -> np.ndarray:
    import cv2
    c = cv2.resize(img, CELDA, interpolation=cv2.INTER_AREA)
    if texto:
        cv2.rectangle(c, (0, 0), (CELDA[0], 18), (0, 0, 0), -1)
        cv2.putText(c, texto[:28], (4, 13), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (255, 255, 255), 1, cv2.LINE_AA)
    return c


def armar_tira(filas: list[list[tuple[np.ndarray, str]]], salida: str, titulo: str = "") -> str:
    """Hoja JPEG: filas de celdas (imagen, rótulo). La lee el crítico (P) con Read."""
    import cv2
    if not filas:
        return ""
    ncol = max(len(f) for f in filas)
    hoja = np.full((24 + len(filas) * (CELDA[1] + 4), ncol * (CELDA[0] + 4), 3), 24, np.uint8)
    if titulo:
        cv2.putText(hoja, titulo[:120], (6, 17), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (240, 240, 240), 1, cv2.LINE_AA)
    for i, fila in enumerate(filas):
        for j, (img, txt) in enumerate(fila):
            y, x = 24 + i * (CELDA[1] + 4), j * (CELDA[0] + 4)
            hoja[y:y + CELDA[1], x:x + CELDA[0]] = _celda(img, txt)
    os.makedirs(os.path.dirname(os.path.abspath(salida)), exist_ok=True)
    cv2.imwrite(salida, cv2.cvtColor(hoja, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 86])
    return salida


def escribir_preview(cuadros: list[np.ndarray], salida: str, fps: int) -> str | None:
    """MP4 chico (360 px de ancho) de los cuadros de la prueba + miniatura.png junto."""
    from videostudio.engine import procesos
    from videostudio.engine.ffmpeg import FFMPEG
    if not cuadros:
        return None
    h, w = cuadros[0].shape[:2]
    os.makedirs(os.path.dirname(os.path.abspath(salida)), exist_ok=True)
    cmd = [FFMPEG, "-hide_banner", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}",
           "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p",
           "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2", salida]
    datos = b"".join(np.ascontiguousarray(c).tobytes() for c in cuadros)
    p = procesos.popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        p.communicate(datos, timeout=120)
    except subprocess.TimeoutExpired:
        procesos.matar_arbol(p.pid)
        p.communicate()
    finally:
        procesos.quitar(p)
    if not os.path.isfile(salida):
        return None
    import cv2
    mid = cuadros[len(cuadros) // 2]
    cv2.imwrite(os.path.join(os.path.dirname(salida), "miniatura.png"), cv2.cvtColor(mid, cv2.COLOR_RGB2BGR))
    return salida


# ============================================================================================== medición común
class _Acum:
    """Junta medidas cuadro a cuadro de un elemento que transforma una entrada (efecto, filtro, fondo)."""

    def __init__(self, refs, lt, fps, entrada_fija=True):
        self.refs, self.lt, self.fps = refs, lt, fps
        self.chicos, self.chicos_in, self.prev = [], [], []
        self.rec, self.nans, self.tiempos = [], [], []
        self.entrada_fija = entrada_fija
        self._ent = {}          # la entrada es fija por tramo: sus medidas se calculan una vez

    def _de_entrada(self, entrada: np.ndarray):
        k = id(entrada)
        if k not in self._ent:
            sub = entrada[::2, ::2]
            self._ent[k] = (M.reducir(entrada), M.recorte(sub), sub)
        return self._ent[k]

    def agregar(self, nn: int, out: np.ndarray, entrada: np.ndarray | None, dt: float | None):
        self.chicos.append(M.reducir(out))
        sub = out[::2, ::2]                  # recorte y NaN sobre 1 de cada 4 píxeles (misma estadística, 4× menos)
        a, b = M.recorte(sub)
        if entrada is not None:
            chico_in, (ai, bi), sub_in = self._de_entrada(entrada)
            self.chicos_in.append(chico_in)
            self.rec.append(max(0.0, a - ai) + max(0.0, b - bi))
            self.nans.append(M.nan_pct(sub, sub_in))
        else:
            self.chicos_in.append(None)
            self.rec.append(a + b)
            self.nans.append(M.nan_pct(sub))
        if dt is not None:
            self.tiempos.append(dt)
        if nn % 3 == 0 or nn in self.lt["golpes_n"] or nn + 1 in self.lt["golpes_n"]:
            self.prev.append(M.reducir(out, 360))

    def resultado(self) -> dict:
        lt, fps = self.lt, self.fps
        reposo, resp = [], []
        for nn in range(1, len(self.chicos)):
            t = nn / fps
            if _tramo_de(nn, lt["tramos"]) == _tramo_de(nn - 1, lt["tramos"]) and \
                    _valor_golpe(t, lt["golpes"]) < 0.05 and _valor_golpe((nn - 1) / fps, lt["golpes"]) < 0.05:
                reposo.append(M.diferencia(self.chicos[nn], self.chicos[nn - 1]))
        for g in lt["golpes_n"]:
            if 0 < g < len(self.chicos):
                resp.append(M.diferencia(self.chicos[g], self.chicos[g - 1]))
        med = {"cuadros": len(self.chicos),
               "parpadeo_reposo": round(float(np.mean(reposo)), 3) if reposo else None,
               "parpadeo2": round(M.parpadeo2(self.chicos), 3),
               "respuesta_golpe": round(float(np.mean(resp)), 3) if resp else None,
               "recorte_extra_pct": round(float(np.mean(self.rec)), 3) if self.rec else 0.0,
               "nan_pct": round(float(max(self.nans)), 4) if self.nans else 0.0}
        if any(x is not None for x in self.chicos_in):
            ds = [M.diferencia(o, i) for o, i in zip(self.chicos, self.chicos_in) if i is not None]
            med["cambio_vs_entrada"] = round(float(np.mean(ds)), 3)
            k = next((i for i, r in enumerate(self.refs) if r["caras"]), None)
            if k is not None and k < len(lt["tramos"]):
                a, b = lt["tramos"][k]
                x, y, w, h = self.refs[k]["caras"][0]
                dc, dt_ = [], []
                for nn in range(a, min(b, len(self.chicos))):
                    o, i = self.chicos[nn].astype(np.float32), self.chicos_in[nn].astype(np.float32)
                    hh, ww = o.shape[:2]
                    d = np.abs(o - i).mean(axis=-1)
                    dc.append(float(d[int(y * hh):int((y + h) * hh), int(x * ww):int((x + w) * ww)].mean()))
                    dt_.append(float(d.mean()))
                med["cambio_en_cara"] = round(float(np.mean(dc)) / (float(np.mean(dt_)) + 1e-3), 3) if dc else None
        if self.tiempos:
            ts = np.array(self.tiempos[2:] or self.tiempos) * 1000
            med["ms_cuadro_p50"] = round(float(np.percentile(ts, 50)), 2)
            med["ms_cuadro_p95"] = round(float(np.percentile(ts, 95)), 2)
        return med

    def tira(self, refs_img, etiqueta_golpe=True) -> list:
        filas = []
        lt = self.lt
        for i, (a, b) in enumerate(lt["tramos"]):
            g = next((x for x in lt["golpes_n"] if a <= x < b), None)
            idx = [a, g - 1, g, g + 2, g + 6, b - 1] if g is not None else list(np.linspace(a, b - 1, 5).astype(int))
            idx = [min(max(a, int(x)), min(b, len(self.chicos)) - 1) for x in idx]
            fila = []
            if refs_img is not None:
                fila.append((refs_img[i] if i < len(refs_img) else refs_img[-1], "entrada"))
            for x in idx:
                t = x / self.fps
                gv = _valor_golpe(t, lt["golpes"])
                fila.append((self.chicos[x], f"t={t:.2f}" + (f" golpe={gv:.2f}" if etiqueta_golpe and gv > 0.02
                                                              else "")))
            filas.append(fila)
        return filas


def _params_prueba(m: dict, params: dict | None) -> dict:
    from videostudio.plugins import params as P
    base = {}
    ej = m.get("ejemplos") or []
    if ej and isinstance(ej[0], dict):
        base.update(ej[0].get("params") or {})
    base.update(params or {})
    return P.resolver(m, base, f"prueba {m.get('id')}")


# ============================================================================================== por tipo
def _probar_glsl(m, codigo, vals, refs, lt, W, H, fps, n) -> tuple[dict, list, list]:
    from . import glsl
    if not glsl.disponible():
        raise RuntimeError("este equipo no tiene libplacebo/Vulkan para probar shaders")
    ruta = glsl.shader_de(m, codigo, vals, W=W, H=H, fps=fps, golpes=lt["golpes"], centinela_nan=True)
    fondo = m["tipo"] == "fondo"
    entradas = None if fondo else [refs[_tramo_de(nn, lt["tramos"])]["img"] for nn in range(n)]
    acum = _Acum(refs, lt, fps)
    for nn, (img, _t) in enumerate(glsl.correr(ruta, W, H, fps, n, entradas=entradas)):
        acum.agregar(nn, img, None if fondo else entradas[nn], None)
    med = acum.resultado()
    # costo en una pasada APARTE que solo lee y descarta (medir mientras se procesa frena la tubería):
    # ms_tuberia_* = tal cual; ms_cuadro_* = lo que agrega EL SHADER sobre la misma tubería con un shader identidad
    ruta_t = glsl.shader_de(m, codigo, vals, W=W, H=H, fps=fps, golpes=lt["golpes"])
    p50, p95 = glsl.medir(ruta_t, W, H, fps, None if fondo else [r["img"] for r in refs])
    med["ms_tuberia_p50"], med["ms_tuberia_p95"] = round(p50, 2), round(p95, 2)
    base = glsl.costo_base(W, H, fps)
    med["ms_base_tuberia"] = round(base, 2)
    med["ms_extra_vs_identidad"] = round(max(0.0, p50 - base), 2)
    med["ms_cuadro_p50"] = med["ms_extra_vs_identidad"]
    med["ms_cuadro_p95"] = round(max(0.0, p95 - base), 2)
    return med, acum.tira(None if fondo else [M.reducir(r["img"]) for r in refs]), acum.prev


def _probar_py(carpeta, m, vals, refs, lt, W, H, fps, n):
    from .sandbox_py import Ejecutor
    acum = _Acum(refs, lt, fps)
    det = None
    with Ejecutor(carpeta, W, H) as ej:
        for nn in range(n):
            t = nn / fps
            ent = refs[_tramo_de(nn, lt["tramos"])]["img"]
            ctx = {"fps": fps, "n": nn, "golpe": _valor_golpe(t, lt["golpes"]), "progreso": nn / max(1, n - 1),
                   "semilla": 7, "caras": refs[_tramo_de(nn, lt["tramos"])]["caras"], "dur": n / fps}
            t0 = time.perf_counter()
            out = ej.cuadro(ent, t, vals, ctx=ctx)
            acum.agregar(nn, out, ent, time.perf_counter() - t0)
            if nn == lt["golpes_n"][0]:
                det = (ent, t, ctx, out)
        if det is not None:                  # mismo (cuadro, t, params) -> mismos bytes
            otra = ej.cuadro(det[0], det[1], vals, ctx=det[2])
            determinista = bool(np.array_equal(otra, det[3]))
        else:
            determinista = True
    med = acum.resultado()
    med["determinista"] = determinista
    return med, acum.tira([M.reducir(r["img"]) for r in refs]), acum.prev


def _probar_ffmpeg_efecto(m, codigo, vals, refs, lt, W, H, fps, n, dir_p):
    """Efecto con plantilla de ffmpeg: se prueba con el motor real (prueba.render_muestra) sobre la muestra."""
    from videostudio.plugins.prueba import render_muestra
    out = os.path.join(dir_p, "muestra.mp4")
    t0 = time.perf_counter()
    info = render_muestra(m, codigo, out, vals={k: v for k, v in vals.items()}, dur=n / fps, W=540, H=960, fps=fps)
    seg = time.perf_counter() - t0
    cuadros = _decodificar(out, 540, 960)
    acum = _Acum(refs, lt, fps, entrada_fija=False)
    for nn, c in enumerate(cuadros):
        acum.agregar(nn, c, None, None)
    med = acum.resultado()
    med["ms_cuadro_p50"] = med["ms_cuadro_p95"] = round(seg * 1000 / max(1, len(cuadros)), 2)
    med["nota"] = "plantilla ffmpeg: medido sobre la muestra a 540×960 (incluye decodificar y codificar)"
    del info
    return med, acum.tira(None), acum.prev


def _decodificar(ruta: str, W: int, H: int, pix: str = "rgb24", max_n: int = 400) -> list[np.ndarray]:
    from videostudio.engine import procesos
    from videostudio.engine.ffmpeg import FFMPEG
    c = 4 if pix == "rgba" else 3
    r = procesos.correr([FFMPEG, "-hide_banner", "-v", "error", "-i", ruta, "-vf", f"scale={W}:{H}",
                         "-frames:v", str(max_n), "-f", "rawvideo", "-pix_fmt", pix, "-"], timeout=180)
    b = r.stdout or b""
    tam = W * H * c
    return [np.frombuffer(b[i:i + tam], np.uint8).reshape(H, W, c) for i in range(0, len(b) - tam + 1, tam)]


def _probar_transicion(m, codigo, vals, refs, W, H, fps):
    from videostudio.plugins import motores
    from . import glsl
    w2, h2 = W // 2, H // 2
    d = float(m.get("duracion_sugerida") or 0.6)
    nd = max(4, int(round(min(max(d, 0.2), 1.5) * fps)))
    A, B = (M.cubrir(refs[0]["img"], w2, h2), M.cubrir(refs[min(1, len(refs) - 1)]["img"], w2, h2))
    if m["motor"] != "glsl":
        raise RuntimeError("el Taller prueba transiciones GLSL (las de ffmpeg con plugins.prueba)")
    sh = motores.glsl_libplacebo_transicion(m, codigo, vals, nd, fps, w2 / h2)
    sh = sh.replace("    vec4 c = transition(vec2(pos.x, 1.0 - pos.y * 2.0));\n",
                    "    vec4 c = transition(vec2(pos.x, 1.0 - pos.y * 2.0));\n"
                    "    if (any(isnan(c)) || any(isinf(c))) c = vec4(1.0, 0.0, 1.0, 1.0);\n")
    ruta = motores.ruta_shader(glsl._cache(), sh)
    pila = np.ascontiguousarray(np.vstack([A, B]))
    outs, ts = [], []
    for img, t in glsl.correr(ruta, w2, h2 * 2, fps, nd + 1, entradas=(pila for _ in range(nd + 1))):
        outs.append(img[:h2].copy())
        ts.append(t)
    chicos = [M.reducir(o) for o in outs]
    med = {"cuadros": len(outs), "inicio_vs_A": round(M.diferencia(chicos[0], M.reducir(A)), 3),
           "fin_vs_B": round(M.diferencia(chicos[-1], M.reducir(B)), 3), "parpadeo2": round(M.parpadeo2(chicos), 3),
           "nan_pct": round(max(M.nan_pct(o) for o in outs), 4), "dur": round(nd / fps, 3)}
    if len(ts) > 3:
        dl = np.diff(ts[1:]) * 1000
        med["ms_cuadro_p50"] = round(float(np.percentile(dl, 50)), 2)
        med["ms_cuadro_p95"] = round(float(np.percentile(dl, 95)), 2)
    idx = np.linspace(0, len(outs) - 1, 6).astype(int)
    fila = [(M.reducir(A), "A")] + [(chicos[i], f"p={i / nd:.2f}") for i in idx] + [(M.reducir(B), "B")]
    return med, [fila], [M.reducir(o, 360) for o in outs]


def _probar_html(carpeta, m, vals, refs, lt, W, H, fps, n, dir_p):
    try:
        from videostudio import escenas
    except ImportError:
        raise RuntimeError("el motor de escenas HTML (S1) no está instalado")
    if hasattr(escenas, "disponible") and not escenas.disponible():
        raise RuntimeError("no hay navegador para renderizar escenas HTML")
    t0 = time.perf_counter()
    capa = escenas.render(carpeta, vals, W=W, H=H, fps=fps, dur=n / fps, salida=os.path.join(dir_p, "capa"),
                          trabajadores=1)
    seg = time.perf_counter() - t0
    archivo = capa.get("archivo") or ""
    if not os.path.isabs(archivo):
        archivo = os.path.join(dir_p, "capa", archivo)
    rgba = _decodificar(archivo, W, H, "rgba", max_n=n)
    if not rgba:
        raise RuntimeError("la escena no produjo cuadros")
    from videostudio.engine.formatos import area_segura
    zona = area_segura(W, H, "reels")
    alfas, chicos, fuera, caras, halos, prev, comp_chicos = [], [], [], [], [], [], []
    sucios, halos_pct = [], []
    for nn, c in enumerate(rgba):
        a = c[..., 3].astype(np.float32) / 255.0
        rgb = c[..., :3]
        fuera.append(M.fuera_zona(a, zona))
        r = refs[_tramo_de(nn, lt["tramos"])]
        caras.append(M.sobre_caras(a, r["caras"]) if r["caras"] else 0.0)
        hv = M.halo(rgb, a)
        if hv is not None:
            halos.append(hv)
        sucios.append(M.alfa_sucio_pct(a))
        halos_pct.append(M.halo_pct(rgb, a))
        comp = (r["img"].astype(np.float32) * (1 - a[..., None]) + rgb.astype(np.float32) * a[..., None])
        comp = np.clip(comp + 0.5, 0, 255).astype(np.uint8)
        comp_chicos.append(M.reducir(comp))
        alfas.append(float(a.max()))
        chicos.append(M.reducir(c[..., 3:4].repeat(3, axis=2)))
        if nn % 3 == 0:
            prev.append(M.reducir(comp, 360))
    a_chicos = [x[..., 0] for x in chicos]
    med = {"cuadros": len(rgba), "alfa_max": round(max(alfas), 3),
           "cuadros_vacios_pct": round(100 * float(np.mean([x < 0.02 for x in alfas])), 2),
           "fuera_zona_segura_pct": round(float(np.mean(fuera)), 3),
           "sobre_caras_pct": round(100 * float(max(caras) if caras else 0.0), 2),
           "halo": round(float(np.median(halos)), 3) if halos else None,
           "halo_pct": round(float(np.mean(halos_pct)), 3), "alfa_sucio_pct": round(float(np.mean(sucios)), 3),
           "parpadeo2": round(M.parpadeo2(a_chicos), 3),
           "ms_cuadro_p50": round(float(capa.get("ms_cuadro") or seg * 1000 / max(1, len(rgba))), 2),
           "eventos": len(capa.get("eventos") or []), "cajas": len(capa.get("cajas") or [])}
    med["ms_cuadro_p95"] = med["ms_cuadro_p50"]
    acum = _Acum(refs, lt, fps)
    acum.chicos = comp_chicos
    return med, acum.tira([M.reducir(r["img"]) for r in refs]), prev


def _probar_sonido(carpeta, m, dir_p):
    from . import sonido
    with open(os.path.join(carpeta, m["codigo"]), encoding="utf-8") as fh:
        r = json.load(fh)
    if r.get("motor") == "voz":
        return {"voz": True, "nota": "receta de voz: no se renderiza en la prueba (cuesta dinero)"}, [], []
    out = sonido.render(carpeta, os.path.join(dir_p, "sonido.wav"))
    import cv2
    from videostudio.musica_original import dsp
    y = dsp.leer_audio(out["ruta"])
    mono = y.mean(axis=1) if y.ndim == 2 else y
    Wd, Hd = 720, 200
    img = np.full((Hd, Wd, 3), 24, np.uint8)
    if mono.size:
        bloques = np.array_split(np.abs(mono), Wd)
        for x, b in enumerate(bloques):
            v = float(b.max()) if b.size else 0.0
            h = int(v * (Hd // 2 - 4))
            cv2.line(img, (x, Hd // 2 - h), (x, Hd // 2 + h), (90, 200, 255), 1)
        xa = int(out["ancla"] / max(out["dur"], 1e-6) * Wd)
        cv2.line(img, (xa, 0), (xa, Hd), (255, 80, 80), 1)
    cv2.imwrite(os.path.join(dir_p, "miniatura.png"), cv2.cvtColor(img, cv2.COLOR_RGB2BGR))
    med = {"dur": out["dur"], "ancla": out["ancla"], "pico_dbfs": out["pico_dbfs"], "rms_dbfs": out["rms_dbfs"]}
    return med, [[(cv2.resize(img, CELDA), "forma de onda")]], []


def _probar_pieza(carpeta, m, vals):
    from .pieza import _expandir, refs as refs_pieza
    with open(os.path.join(carpeta, m["codigo"]), encoding="utf-8") as fh:
        p = json.load(fh)
    item = {"id": "prueba", "t_in": 1.0, "dur": float(m.get("duracion_sugerida") or 2.0)}
    exp = _expandir(m, p, vals, item, None)
    costo, crit = 0.0, []
    from videostudio.plugins.biblioteca import cargar
    for r in refs_pieza(p):
        try:
            mm = cargar(r).manifest
            costo += float((mm.get("costo") or {}).get("ms_cuadro_1080x1920") or 0)
            c = (mm.get("critica") or {}).get("puntaje")
            if isinstance(c, (int, float)):
                crit.append(c)
        except Exception:  # noqa: BLE001  (la validación ya revisó que existan)
            pass
    ts = [g.get("t_in", 1.0) for g in exp["graficos"]] + [e.get("t", 1.0) for e in exp["luz"] + exp["sonidos"]]
    med = {"graficos": len(exp["graficos"]), "luz": len(exp["luz"]), "sonidos": len(exp["sonidos"]),
           "ms_cuadro_p50": round(costo, 2), "ms_cuadro_p95": round(costo, 2),
           "critica_min_partes": min(crit) if crit else None,
           "extension_s": round(max(ts) - min(ts), 3) if ts else 0.0}
    return med, [], []


# ============================================================================================== problemas y puntaje
def problemas_de(tipo: str, med: dict, m: dict) -> list[dict]:
    P = []
    pres = TIPOS.get(tipo, {}).get("presupuesto_ms")
    # p50 (no p95): con la máquina ocupada el p95 sube por ruido ajeno al elemento; el p95 queda en el informe
    costo = med.get("ms_extra_vs_identidad", med.get("ms_cuadro_p50"))
    if pres and isinstance(costo, (int, float)):
        if costo > 4 * pres:
            P.append({"tipo": "costo", "gravedad": "grave", "detalle": f"{costo:.0f} ms por cuadro (presupuesto {pres:.0f})"})
        elif costo > pres:
            P.append({"tipo": "costo", "gravedad": "media", "detalle": f"{costo:.0f} ms por cuadro (presupuesto {pres:.0f})"})
    if med.get("nan_pct", 0) > 0:
        P.append({"tipo": "nan", "gravedad": "grave", "detalle": f"{med['nan_pct']:.3f} % de píxeles NaN/Inf"})
    pr = med.get("parpadeo_reposo")
    if isinstance(pr, (int, float)):
        if pr > 25:
            P.append({"tipo": "parpadeo", "gravedad": "grave", "detalle": f"parpadeo en reposo {pr:.1f}/255"})
        elif pr > 10:
            P.append({"tipo": "parpadeo", "gravedad": "media", "detalle": f"parpadeo en reposo {pr:.1f}/255"})
    rc = med.get("recorte_extra_pct", 0) or 0
    if tipo in ("efecto", "filtro_py") and rc > 15:
        P.append({"tipo": "recorte", "gravedad": "media", "detalle": f"{rc:.1f} % de píxeles quemados de más"})
    elif tipo in ("efecto", "filtro_py") and rc > 4:
        P.append({"tipo": "recorte", "gravedad": "leve", "detalle": f"{rc:.1f} % de píxeles quemados de más"})
    if tipo in ("efecto", "filtro_py"):
        cv, rg = med.get("cambio_vs_entrada"), med.get("respuesta_golpe")
        if isinstance(cv, (int, float)) and cv < 0.3 and (rg is None or rg < 0.3):
            P.append({"tipo": "no_hace_nada", "gravedad": "grave", "detalle": "el efecto casi no cambia la imagen"})
    if med.get("determinista") is False:
        P.append({"tipo": "determinismo", "gravedad": "grave",
                  "detalle": "mismo cuadro, t y parámetros dieron resultados distintos (debe ser pura)"})
    if tipo == "fondo" and isinstance(med.get("parpadeo2"), (int, float)) and med["parpadeo2"] > 20:
        P.append({"tipo": "parpadeo", "gravedad": "media", "detalle": f"fondo con parpadeo {med['parpadeo2']:.1f}"})
    if tipo == "grafico":
        if (med.get("alfa_max") or 0) < 0.05:
            P.append({"tipo": "vacio", "gravedad": "grave", "detalle": "el gráfico no dibuja nada visible"})
        fz = med.get("fuera_zona_segura_pct") or 0
        if fz > 20:
            P.append({"tipo": "zona_segura", "gravedad": "grave", "detalle": f"{fz:.0f} % fuera del área segura"})
        elif fz > 5:
            P.append({"tipo": "zona_segura", "gravedad": "media", "detalle": f"{fz:.0f} % fuera del área segura"})
        sc = med.get("sobre_caras_pct") or 0
        if (m.get("zonas") or {}).get("respeta_caras", True) and sc > 35:
            P.append({"tipo": "sobre_cara", "gravedad": "grave", "detalle": f"tapa {sc:.0f} % de la cara"})
        hv = med.get("halo")
        if isinstance(hv, (int, float)) and hv < 0.6:
            P.append({"tipo": "halo", "gravedad": "media", "detalle": f"bordes oscuros (halo {hv:.2f})"})
        if isinstance(med.get("parpadeo2"), (int, float)) and med["parpadeo2"] > 18:
            P.append({"tipo": "parpadeo", "gravedad": "media", "detalle": f"el alfa parpadea ({med['parpadeo2']:.1f})"})
    if tipo == "transicion":
        if (med.get("inicio_vs_A") or 0) > 12:
            P.append({"tipo": "extremos", "gravedad": "grave", "detalle": "con progress=0 no se ve la toma A"})
        if (med.get("fin_vs_B") or 0) > 12:
            P.append({"tipo": "extremos", "gravedad": "grave", "detalle": "con progress=1 no se ve la toma B"})
    if tipo == "sonido" and not med.get("voz"):
        if (med.get("rms_dbfs") or -99) < -50:
            P.append({"tipo": "silencio", "gravedad": "grave", "detalle": "el sonido está casi mudo"})
        if (med.get("dur") or 0) > 5:
            P.append({"tipo": "duracion", "gravedad": "leve", "detalle": f"dura {med['dur']:.1f} s"})
    if tipo == "pieza" and (med.get("graficos", 0) + med.get("luz", 0) + med.get("sonidos", 0)) == 0:
        P.append({"tipo": "vacio", "gravedad": "grave", "detalle": "la pieza no produce nada"})
    return P


def puntaje_tecnico(prueba: dict) -> dict:
    """Crítica por MEDIDAS (cuando el crítico P no está o no puntúa): 9.0 menos penalizaciones por problema."""
    probs = list(prueba.get("problemas") or [])
    resta = {"grave": 3.0, "media": 1.0, "leve": 0.4}
    p = 9.0 - sum(resta.get(x.get("gravedad"), 0.5) for x in probs)
    if not prueba.get("ok"):
        p = 0.0
    return {"puntaje": round(max(0.0, min(10.0, p)), 2), "criterios": {"medidas": round(max(0.0, p), 2)},
            "problemas": probs, "fuente": "medidas"}


# ============================================================================================== API
def probar(carpeta: str, *, dur: float = 2.0, referencias=None, ronda: int | None = None, W: int = 1080,
           H: int = 1920, fps: int = 30, params: dict | None = None) -> dict:
    """Valida y prueba el elemento de `carpeta`. → {"ok", "tipo", "motor", "medidas", "problemas", "tira",
    "preview", "miniatura", "errores", "segundos", "referencias", "golpes"}. Nunca lanza por culpa del elemento."""
    from videostudio.plugins.manifest import PluginError, leer_carpeta
    from .validar import validar
    t0 = time.perf_counter()
    base = {"ok": False, "medidas": {}, "problemas": [], "tira": None, "preview": None, "miniatura": None,
            "errores": [], "segundos": 0.0}
    errs = validar(carpeta)
    if errs:
        return {**base, "errores": errs, "segundos": round(time.perf_counter() - t0, 2)}
    try:
        m, codigo = leer_carpeta(carpeta)
        vals = _params_prueba(m, params)
    except (PluginError, ValueError) as e:
        return {**base, "errores": [str(e)]}
    tipo = m["tipo"]
    dir_p = os.path.join(carpeta, "_prueba")
    shutil.rmtree(dir_p, ignore_errors=True)
    os.makedirs(dir_p, exist_ok=True)
    n = max(8, int(round(dur * fps)))
    refs = referencias_defecto(W, H, referencias)
    lt = linea_tiempo(n, len(refs), fps)
    tira_filas, prev = [], []
    try:
        if tipo in ("efecto", "fondo") and m["motor"] == "glsl":
            med, tira_filas, prev = _probar_glsl(m, codigo, vals, refs, lt, W, H, fps, n)
        elif tipo == "efecto" and m["motor"] == "ffmpeg":
            med, tira_filas, prev = _probar_ffmpeg_efecto(m, codigo, vals, refs, lt, W, H, fps, n, dir_p)
        elif tipo == "filtro_py":
            med, tira_filas, prev = _probar_py(carpeta, m, vals, refs, lt, W, H, fps, n)
        elif tipo == "transicion":
            med, tira_filas, prev = _probar_transicion(m, codigo, vals, refs, W, H, fps)
        elif tipo == "grafico":
            med, tira_filas, prev = _probar_html(carpeta, m, vals, refs, lt, W, H, fps, n, dir_p)
        elif tipo == "sonido":
            med, tira_filas, prev = _probar_sonido(carpeta, m, dir_p)
        elif tipo == "pieza":
            med, tira_filas, prev = _probar_pieza(carpeta, m, vals)
        else:
            return {**base, "errores": [f"el Taller no sabe probar '{tipo}' con motor {m['motor']}"]}
    except Exception as e:  # noqa: BLE001  (el fallo del elemento va al informe para que el autor lo corrija)
        msg = str(e)[-900:] or type(e).__name__
        return {**base, "tipo": tipo, "motor": m["motor"], "errores": [f"la prueba falló: {msg}"],
                "segundos": round(time.perf_counter() - t0, 2)}
    # nombres canónicos del contrato (§4.3) además de los detallados
    if "parpadeo" not in med:
        med["parpadeo"] = med.get("parpadeo_reposo") if med.get("parpadeo_reposo") is not None else med.get("parpadeo2")
    if "recorte_pct" not in med and "recorte_extra_pct" in med:
        med["recorte_pct"] = med["recorte_extra_pct"]
    if "halo" in med:
        med["alfa_sucio"] = med["halo"] is not None and med["halo"] < 0.6
    med["hay_nan"] = bool((med.get("nan_pct") or 0) > 0)
    # costo a la resolución final: solo si se midió ahí (escalar por área inventa números: domina lo fijo)
    if isinstance(med.get("ms_cuadro_p50"), (int, float)) and tipo != "sonido" and \
            (tipo == "pieza" or W * H >= 1080 * 1920):
        med["ms_cuadro_1080x1920"] = round(med["ms_cuadro_p50"], 2)
    sufijo = f"_r{ronda}" if ronda else ""
    tira = armar_tira(tira_filas, os.path.join(carpeta, f"tira{sufijo}.jpg"),
                      f"{m['id']} ({tipo}/{m['motor']}) golpes en t={', '.join(f'{g:.2f}' for g in lt['golpes'])}") \
        if tira_filas else None
    preview = escribir_preview(prev, os.path.join(dir_p, "preview.mp4"), fps) if prev else None
    mini = os.path.join(dir_p, "miniatura.png")
    problemas = problemas_de(tipo, med, m)
    return {"ok": True, "tipo": tipo, "motor": m["motor"], "medidas": med, "problemas": problemas, "tira": tira,
            "preview": preview, "miniatura": mini if os.path.isfile(mini) else None, "errores": [],
            "segundos": round(time.perf_counter() - t0, 2), "referencias": [r["nombre"] for r in refs],
            "golpes": lt["golpes"], "params": {k: v for k, v in vals.items() if not isinstance(v, (list, dict))}}


def probar_instalacion(carpeta: str) -> dict:
    """Prueba al instalar (plugins.guardar con probar=True / importar .defx) un elemento del Taller: prueba corta
    a 540×960; deja preview.mp4 y miniatura.png en la carpeta. Lanza PluginError si no pasa."""
    from videostudio.plugins.manifest import PluginError
    r = probar(carpeta, dur=1.0, W=540, H=960)
    if not r["ok"]:
        raise PluginError("la prueba del elemento falló: " + "; ".join(r["errores"][:3]))
    for f in ("preview.mp4", "miniatura.png"):
        p = os.path.join(carpeta, "_prueba", f)
        if os.path.isfile(p):
            shutil.copyfile(p, os.path.join(carpeta, f))
    shutil.rmtree(os.path.join(carpeta, "_prueba"), ignore_errors=True)
    for f in glob.glob(os.path.join(carpeta, "tira*.jpg")):
        os.remove(f)
    return {"salida": os.path.join(carpeta, "preview.mp4"), "medidas": r["medidas"]}
