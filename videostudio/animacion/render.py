# -*- coding: utf-8 -*-
"""Render de escenas cuadro a cuadro con un navegador headless (Edge/Chrome, sin dependencias de Python).

Cómo funciona: un servidor HTTP local (127.0.0.1, puerto libre) sirve `app/static/anim`, la configuración y los
recursos; el navegador abre `anim/render.html`, dibuja con el MISMO runtime que el editor y sube cada cuadro como
PNG con alfa (POST). Con varios `trabajadores` se lanzan varios navegadores, cada uno con un tramo de cuadros (el
runtime es determinista, así que el resultado es idéntico). Salidas: carpeta con `f_%05d.png`, `.mov` (ProRes
4444 con alfa), `.webm` (VP9 con alfa) o `.png` (un solo cuadro).

    from videostudio.animacion.render import renderizar
    info = renderizar(escena, "salidas/escena.mov", fps=30)
"""
from __future__ import annotations

import glob
import json
import math
import os
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import escena as E

MIME = {".js": "text/javascript", ".mjs": "text/javascript", ".html": "text/html", ".json": "application/json",
        ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp",
        ".svg": "image/svg+xml", ".glb": "model/gltf-binary", ".gltf": "model/gltf+json", ".bin": "application/octet-stream",
        ".ttf": "font/ttf", ".otf": "font/otf", ".woff": "font/woff", ".woff2": "font/woff2", ".bmp": "image/bmp",
        ".ktx2": "image/ktx2", ".wasm": "application/wasm", ".css": "text/css", ".mp4": "video/mp4", ".webm": "video/webm"}


class RenderError(Exception):
    pass


def buscar_navegador() -> str | None:
    cand = [os.environ.get("DEVEYES_NAVEGADOR", "")]
    for base in (os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"), os.environ.get("ProgramFiles", r"C:\Program Files"),
                 os.environ.get("LOCALAPPDATA", "")):
        cand += [os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe"),
                 os.path.join(base, "Google", "Chrome", "Application", "chrome.exe")]
    pw = os.path.join(os.environ.get("LOCALAPPDATA", ""), "ms-playwright")
    cand += sorted(glob.glob(os.path.join(pw, "chromium-*", "chrome-win*", "chrome.exe")), reverse=True)
    if os.name != "nt":
        base = os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or os.path.expanduser("~/.cache/ms-playwright")
        cand += sorted(glob.glob(os.path.join(base, "chromium-*", "chrome-linux*", "chrome")), reverse=True)
    for c in cand:
        if c and os.path.isfile(c):
            return c
    for n in ("msedge", "chrome", "chromium", "google-chrome"):
        p = shutil.which(n)
        if p:
            return p
    return None


def disponible() -> bool:
    return buscar_navegador() is not None


# ------------------------------------------------------------------ servidor local
class _Estado:
    def __init__(self, cfgs, carpeta):
        self.cfgs = cfgs
        self.carpeta = carpeta
        self.fin = {}
        self.cuadros = 0
        self.evento = threading.Event()
        self.lock = threading.Lock()


def _handler(est: _Estado):
    raiz = os.path.realpath(E.RAIZ_ANIM)

    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"     # conexiones persistentes: menos sockets por cuadro

        def log_message(self, *a):
            pass

        def _enviar(self, codigo, cuerpo: bytes, tipo="application/octet-stream"):
            self.send_response(codigo)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(cuerpo)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(cuerpo)

        def do_GET(self):
            u = urllib.parse.urlparse(self.path)
            q = urllib.parse.parse_qs(u.query)
            if u.path == "/cfg":
                w = int(q.get("w", ["0"])[0])
                return self._enviar(200, json.dumps(est.cfgs[w]).encode("utf-8"), "application/json")
            if u.path == "/r":
                ruta = q.get("ruta", [""])[0]
                ext = os.path.splitext(ruta)[1].lower()
                if ext not in MIME or not os.path.isfile(ruta):
                    return self._enviar(404, b"no")
                with open(ruta, "rb") as fh:
                    return self._enviar(200, fh.read(), MIME[ext])
            if u.path.startswith("/anim/"):
                p = os.path.realpath(os.path.join(raiz, urllib.parse.unquote(u.path[len("/anim/"):])))
                if not p.startswith(raiz) or not os.path.isfile(p):
                    return self._enviar(404, b"no")
                with open(p, "rb") as fh:
                    return self._enviar(200, fh.read(), MIME.get(os.path.splitext(p)[1].lower(), "application/octet-stream"))
            if u.path == "/favicon.ico":
                return self._enviar(204, b"")
            self._enviar(404, b"no")

        def do_POST(self):
            u = urllib.parse.urlparse(self.path)
            n = int(self.headers.get("Content-Length", "0") or 0)
            cuerpo = self.rfile.read(n) if n else b""
            if u.path.startswith("/cuadro/"):
                i = int(u.path.rsplit("/", 1)[1])
                with open(os.path.join(est.carpeta, f"f_{i:05d}.png"), "wb") as fh:
                    fh.write(cuerpo)
                with est.lock:
                    est.cuadros += 1
                return self._enviar(200, b"ok")
            if u.path == "/fin":
                w = int(urllib.parse.parse_qs(u.query).get("w", ["0"])[0])
                try:
                    est.fin[w] = json.loads(cuerpo.decode("utf-8") or "{}")
                except ValueError:
                    est.fin[w] = {"fatal": "respuesta inválida"}
                if len(est.fin) >= len(est.cfgs):
                    est.evento.set()
                return self._enviar(200, b"ok")
            self._enviar(404, b"no")

    return H


class _Servidor(ThreadingHTTPServer):
    request_queue_size = 256     # varios navegadores con cuadros en vuelo: la cola por defecto (5) se atoraba

    def handle_error(self, request, client_address):   # conexiones cortadas al cerrar el navegador: normal
        pass


def _lanzar(nav: str, url: str, perfil: str, ancho: int, alto: int) -> subprocess.Popen:
    args = [nav, "--headless=new", f"--user-data-dir={perfil}", "--no-first-run", "--no-default-browser-check",
            "--disable-extensions", "--mute-audio", "--hide-scrollbars", "--disable-background-timer-throttling",
            "--disable-renderer-backgrounding", "--disable-backgrounding-occluded-windows", "--disable-sync",
            "--disable-features=Translate,msEdgeSidebarV2,EdgeCollections,msShowCopilot,CalculateNativeWinOcclusion",
            "--no-pings", "--disable-ipc-flooding-protection",
            "--enable-unsafe-swiftshader", f"--window-size={min(ancho, 1920)},{min(alto, 1080)}",
            "--force-device-scale-factor=1", url]
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    from videostudio.engine import procesos   # registrado en la tarea: «Cancelar» lo cierra (árbol completo)
    return procesos.popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)


def _cuadros_de(esc: dict, fps: float, dur: float | None) -> int:
    d = dur if dur is not None else esc.get("duracion") or 5.0
    return max(1, int(math.ceil(d * fps - 1e-6)))


def render_png(esc: dict, carpeta: str, *, fps: float = 30, dur: float | None = None, desde: float = 0.0,
               ancho: int | None = None, alto: int | None = None, escala: float = 1.0, cuadros: list | None = None,
               trabajadores: int | None = None, timeout: float = 900, progreso=None) -> dict:
    """Renderiza la escena a `carpeta/f_%05d.png` (f_00000 = t `desde`). Devuelve medidas."""
    nav = buscar_navegador()
    if not nav:
        raise RenderError("no se encontró Edge ni Chrome para renderizar la escena (define DEVEYES_NAVEGADOR)")
    errs = E.validar(esc)
    if errs:
        raise RenderError("escena inválida:\n" + "\n".join(errs))
    W = int(ancho or round(esc.get("ancho", 1920) * escala))
    H = int(alto or round(esc.get("alto", 1080) * escala))
    lista = list(cuadros) if cuadros is not None else list(range(_cuadros_de(esc, fps, dur)))
    if trabajadores is None:
        # medido (1080p, i5-12450H): arrancar un navegador cuesta ~1 s, así que en escenas cortas conviene uno
        # solo (~26 cuadros/s); desde ~8 s, 2 navegadores (~43 cuadros/s) y desde 20 s, 3 (~47 cuadros/s).
        n = len(lista)
        # 5-oct-2026: escenas largas (>= 40 s) con 4; y la pasada del motor renderiza 2 escenas a la vez
        trabajadores = 1 if n < 240 else 2 if n < 600 else 3 if n < 1200 else 4
        trabajadores = max(1, min(trabajadores, (os.cpu_count() or 4) // 3))
    trabajadores = max(1, min(trabajadores, len(lista)))
    os.makedirs(carpeta, exist_ok=True)
    tam = math.ceil(len(lista) / trabajadores)
    cfgs = [dict(escena=esc, ancho=W, alto=H, fps=fps, desde=desde, cuadros=lista[k * tam:(k + 1) * tam])
            for k in range(trabajadores)]
    est = _Estado(cfgs, carpeta)
    srv = _Servidor(("127.0.0.1", 0), _handler(est))
    srv.daemon_threads = True
    hilo = threading.Thread(target=srv.serve_forever, daemon=True)
    hilo.start()
    puerto = srv.server_address[1]
    perfiles, procs = [], []
    t0 = time.perf_counter()
    try:
        for k in range(trabajadores):
            perfil = tempfile.mkdtemp(prefix="deveyes_anim_")
            perfiles.append(perfil)
            procs.append(_lanzar(nav, f"http://127.0.0.1:{puerto}/anim/render.html?w={k}", perfil, W, H))
        ultimo = -1
        from videostudio.engine import procesos
        while not est.evento.wait(0.25):
            procesos.comprobar()   # cancelado: el finally cierra los navegadores
            if progreso and est.cuadros != ultimo:
                ultimo = est.cuadros
                progreso(est.cuadros / len(lista))
            if time.perf_counter() - t0 > timeout:
                raise RenderError(f"el render de la escena tardó más de {timeout:.0f} s ({est.cuadros}/{len(lista)} cuadros)")
            if all(p.poll() is not None for p in procs) and not est.evento.is_set():
                time.sleep(0.5)
                if not est.evento.is_set():
                    raise RenderError("el navegador se cerró antes de terminar la escena")
    finally:
        for p in procs:     # el árbol completo: matar solo el proceso principal deja vivos los hijos (GPU, renderer)
            try:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True,
                                   creationflags=subprocess.CREATE_NO_WINDOW, timeout=15)
                else:
                    p.kill()
            except (OSError, subprocess.SubprocessError):
                pass
        for p in procs:
            try:
                p.wait(5)
            except Exception:
                pass
            try:
                from videostudio.engine import procesos
                procesos.quitar(p)
            except Exception:
                pass
        srv.shutdown()
        srv.server_close()
        for perfil in perfiles:
            shutil.rmtree(perfil, ignore_errors=True)
    seg = time.perf_counter() - t0
    fatales = [f["fatal"] for f in est.fin.values() if f.get("fatal")]
    if fatales:
        raise RenderError("error del runtime de animación:\n" + fatales[0])
    errores = sorted({e for f in est.fin.values() for e in f.get("errores", [])})
    faltan = [i for i in lista if not os.path.isfile(os.path.join(carpeta, f"f_{i:05d}.png"))]
    if faltan:
        raise RenderError(f"faltan {len(faltan)} cuadros (p. ej. {faltan[:3]})")
    carga = max((f.get("ms_carga", 0) for f in est.fin.values()), default=0) / 1000
    return dict(cuadros=len(lista), segundos=round(seg, 3), cuadros_s=round(len(lista) / seg, 2), ancho=W, alto=H,
                fps=fps, trabajadores=trabajadores, carga_s=round(carga, 3), errores=errores, carpeta=carpeta)


def _ffmpeg() -> str:
    return shutil.which("ffmpeg") or "ffmpeg"


def codificar(carpeta: str, salida: str, fps: float) -> str:
    ext = os.path.splitext(salida)[1].lower()
    entrada = ["-framerate", str(fps), "-i", os.path.join(carpeta, "f_%05d.png")]
    if ext == ".mov":
        venc = ["-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt", "yuva444p10le", "-vendor", "apl0"]
    elif ext == ".webm":
        venc = ["-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p", "-b:v", "0", "-crf", "28", "-row-mt", "1",
                "-auto-alt-ref", "0", "-deadline", "good", "-cpu-used", "4"]
    elif ext == ".mp4":
        venc = ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-preset", "fast"]
    else:
        raise RenderError(f"formato de salida no soportado: {ext} (usa una carpeta, .mov, .webm, .mp4 o .png)")
    os.makedirs(os.path.dirname(os.path.abspath(salida)) or ".", exist_ok=True)
    from videostudio.engine import procesos
    r = procesos.correr([_ffmpeg(), "-y", "-hide_banner", "-loglevel", "error"] + entrada + venc + [salida],
                        text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise RenderError("ffmpeg falló al codificar la escena: " + r.stderr[-800:])
    return salida


def renderizar(esc, salida: str, *, fps: float = 30, dur: float | None = None, desde: float = 0.0,
               escala: float = 1.0, ancho: int | None = None, alto: int | None = None, trabajadores: int | None = None,
               base_dir: str | None = None, progreso=None) -> dict:
    """Escena (dict o ruta) → carpeta PNG, .mov ProRes 4444, .webm VP9 alfa, .mp4 o .png (un cuadro en `desde`)."""
    esc = E.resolver_rutas(E.cargar(esc, base_dir), base_dir)
    ext = os.path.splitext(salida)[1].lower()
    if ext == ".png":
        tmp = tempfile.mkdtemp(prefix="deveyes_cuadro_")
        try:
            info = render_png(esc, tmp, fps=fps, desde=desde, escala=escala, ancho=ancho, alto=alto, cuadros=[0],
                              trabajadores=1)
            os.makedirs(os.path.dirname(os.path.abspath(salida)) or ".", exist_ok=True)
            shutil.move(os.path.join(tmp, "f_00000.png"), salida)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        info["archivo"] = salida
        return info
    if not ext:
        info = render_png(esc, salida, fps=fps, dur=dur, desde=desde, escala=escala, ancho=ancho, alto=alto,
                          trabajadores=trabajadores, progreso=progreso)
        info["archivo"] = os.path.join(salida, "f_%05d.png")
        return info
    tmp = tempfile.mkdtemp(prefix="deveyes_seq_")
    try:
        info = render_png(esc, tmp, fps=fps, dur=dur, desde=desde, escala=escala, ancho=ancho, alto=alto,
                          trabajadores=trabajadores, progreso=progreso)
        t = time.perf_counter()
        codificar(tmp, salida, fps)
        info["codificar_s"] = round(time.perf_counter() - t, 3)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    info["archivo"] = salida
    return info


# ------------------------------------------------------------------ integración con el motor (overlay "escena")
def secuencia_overlay(spec: dict, cache_raiz: str) -> tuple[str, bool]:
    """Secuencia PNG (con alfa, tamaño de salida) de un overlay `escena`, cacheada por hash. → (patrón, reusado)."""
    W, H = spec["salida"]
    fps, dur = spec["fps"], spec["dur"]
    esc = spec["escena"]
    k = E.clave(esc, W, H, fps, dur)
    carpeta = os.path.join(cache_raiz, "png", f"{k}_escena")
    patron = os.path.join(carpeta, "f_%05d.png")
    if os.path.isfile(os.path.join(carpeta, "listo.txt")):
        return patron, True
    tmp = carpeta + f".tmp{os.getpid()}"
    shutil.rmtree(tmp, ignore_errors=True)
    n = int(math.ceil(dur * fps - 1e-6)) + 1          # un cuadro de sobra: la pasada final lee -t dur
    info = render_png(esc, tmp, fps=fps, ancho=W, alto=H, cuadros=list(range(n)))
    with open(os.path.join(tmp, "listo.txt"), "w", encoding="utf-8") as fh:
        json.dump(info, fh)
    shutil.rmtree(carpeta, ignore_errors=True)
    try:
        os.replace(tmp, carpeta)
    except OSError:          # otro proceso ganó la carrera
        shutil.rmtree(tmp, ignore_errors=True)
    return patron, False
