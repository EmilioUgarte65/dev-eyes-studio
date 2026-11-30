# -*- coding: utf-8 -*-
"""Motor JS de plugins: `function dibujar(ctx, t, p, info)` sobre un canvas 2D con alfa, ejecutado en un Worker
aislado (sin DOM, red ni archivos) de un navegador headless (el mismo Edge/Chrome del motor de animación).

Sandbox, en capas: (1) validación estática (sandbox.validar_js), (2) el código del usuario se define dentro de
una función cuyos parámetros SOMBREAN self, globalThis, postMessage, fetch, importScripts, XMLHttpRequest,
WebSocket, etc. (quedan `undefined` en su ámbito), (3) el runtime borra esas APIs del Worker antes de dibujar y
(4) el worker se sirve con `Content-Security-Policy: default-src 'none'` (sin red aunque algo se escape).

    ctx   CanvasRenderingContext2D de un OffscreenCanvas W×H (transparente; se limpia en cada cuadro)
    t     segundos desde el inicio del efecto
    p     parámetros ya evaluados en ese cuadro (keyframes y al_beat resueltos)
    info  {W, H, fps, dur, progreso, golpe, cuadro, escala}  (escala = W/1920)
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import tempfile
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import params as P
from .manifest import PluginError

SOMBRAS = ("self", "globalThis", "window", "document", "postMessage", "onmessage", "fetch", "importScripts",
           "XMLHttpRequest", "WebSocket", "EventSource", "indexedDB", "caches", "navigator", "location", "Worker",
           "SharedWorker", "BroadcastChannel", "WebAssembly", "close", "setTimeout", "setInterval",
           "Function", "require", "process", "localStorage", "sessionStorage", "Blob", "URL", "Request",
           "Response", "OffscreenCanvas", "createImageBitmap", "queueMicrotask", "reportError")


def worker_js(codigo: str) -> str:
    """Script completo del Worker (sandbox + código del plugin + runtime). Lo usan el render headless y el
    visor del editor (GET /api/plugins/{ref}/worker.js)."""
    params = ", ".join(SOMBRAS)
    return f""""use strict";
const __mn_dibujar = (function({params}) {{
"use strict";
{codigo}
;return dibujar;
}})();
(function () {{
  const G = self, post = self.postMessage.bind(self), OC = self.OffscreenCanvas;
  let canvas = null, ctx = null;
  for (const k of {json.dumps([s for s in SOMBRAS if s not in ("self", "globalThis", "onmessage", "OffscreenCanvas", "Blob", "close", "postMessage")])}) {{
    try {{ Object.defineProperty(G, k, {{ value: undefined, writable: false, configurable: false }}); }} catch (e) {{}}
  }}
  G.onmessage = async (e) => {{
    const d = e.data || {{}};
    try {{
      if (d.init) {{ canvas = new OC(d.init.W, d.init.H); ctx = canvas.getContext("2d"); post({{ listo: true }}); return; }}
      ctx.save(); ctx.setTransform(1, 0, 0, 1, 0, 0); ctx.clearRect(0, 0, canvas.width, canvas.height);
      ctx.globalAlpha = 1; ctx.globalCompositeOperation = "source-over";
      __mn_dibujar(ctx, d.t, d.p, d.info);
      ctx.restore();
      if (d.bitmap) {{ const bm = canvas.transferToImageBitmap(); post({{ i: d.i, bitmap: bm }}, [bm]); }}
      else {{ const blob = await canvas.convertToBlob({{ type: "image/png" }}); post({{ i: d.i, blob }}); }}
    }} catch (err) {{ post({{ i: d.i, error: String(err && err.message || err) }}); }}
  }};
}})();
"""


_PAGINA = """<!doctype html><meta charset="utf-8"><title>defx</title><script>
(async () => {
  const cfg = await (await fetch('/cfg')).json();
  const w = new Worker('/worker.js');
  let hechos = 0, fallo = null;
  const fin = (o) => fetch('/fin', {method: 'POST', body: JSON.stringify(o)});
  w.onerror = (e) => fin({error: 'worker: ' + (e.message || 'error')});
  w.onmessage = async (e) => {
    const d = e.data;
    if (d.listo) { for (let i = 0; i < cfg.n; i++) w.postMessage({i, t: cfg.ts[i], p: cfg.ps[i], info: cfg.infos[i]}); return; }
    if (d.error) { if (!fallo) { fallo = d.error; fin({error: d.error}); } return; }
    await fetch('/cuadro/' + d.i, {method: 'POST', body: d.blob});
    hechos++; if (hechos === cfg.n && !fallo) fin({ok: true});
  };
  w.postMessage({init: {W: cfg.W, H: cfg.H}});
})();
</script>"""


def valores_por_cuadro(manifest: dict, vals: dict, n: int, fps: int, golpes_rel: list, beats_rel: dict) -> list:
    out = []
    for i in range(n):
        t = i / fps
        out.append({k: P.evaluar(v, t, beats_rel.get(k, [])) for k, v in vals.items()})
    return out


def render_frames(codigo: str, carpeta: str, W: int, H: int, fps: int, dur: float, pcuadro: list,
                  golpes_rel: list, timeout: float = 300) -> int:
    """Dibuja n cuadros en carpeta/f_%05d.png. Devuelve n."""
    from videostudio.animacion.render import _lanzar, buscar_navegador
    nav = buscar_navegador()
    if not nav:
        raise PluginError("no hay Edge/Chrome para el motor JS de plugins")
    n = len(pcuadro)
    infos = []
    for i in range(n):
        t = i / fps
        g = min(1.0, sum(math.exp(-(t - x) * 8.0) for x in golpes_rel if t >= x))
        infos.append({"W": W, "H": H, "fps": fps, "dur": dur, "progreso": min(1.0, t / max(dur, 1e-6)),
                      "golpe": round(g, 5), "cuadro": i, "escala": max(W, H) / 1920.0})
    cfg = {"n": n, "W": W, "H": H, "ts": [round(i / fps, 5) for i in range(n)], "ps": pcuadro, "infos": infos}
    worker = worker_js(codigo).encode("utf-8")
    estado = {"fin": None, "hechos": 0}
    ev = threading.Event()
    os.makedirs(carpeta, exist_ok=True)

    class _Manejador(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def _env(self, cod, cuerpo: bytes, tipo, csp=None):
            self.send_response(cod)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(cuerpo)))
            self.send_header("Cache-Control", "no-store")
            if csp:
                self.send_header("Content-Security-Policy", csp)
            self.end_headers()
            self.wfile.write(cuerpo)

        def do_GET(self):
            u = urllib.parse.urlparse(self.path).path
            if u == "/":
                return self._env(200, _PAGINA.encode("utf-8"), "text/html; charset=utf-8",
                                 "default-src 'none'; script-src 'unsafe-inline' 'self'; connect-src 'self'; worker-src 'self'")
            if u == "/cfg":
                return self._env(200, json.dumps(cfg).encode("utf-8"), "application/json")
            if u == "/worker.js":
                return self._env(200, worker, "text/javascript", "default-src 'none'")
            self._env(404, b"no", "text/plain")

        def do_POST(self):
            u = urllib.parse.urlparse(self.path).path
            ln = int(self.headers.get("Content-Length", "0") or 0)
            cuerpo = self.rfile.read(ln) if ln else b""
            if u.startswith("/cuadro/"):
                i = int(u.rsplit("/", 1)[1])
                with open(os.path.join(carpeta, f"f_{i:05d}.png"), "wb") as fh:
                    fh.write(cuerpo)
                estado["hechos"] += 1
                return self._env(200, b"ok", "text/plain")
            if u == "/fin":
                try:
                    estado["fin"] = json.loads(cuerpo.decode("utf-8") or "{}")
                except ValueError:
                    estado["fin"] = {"error": "respuesta inválida"}
                ev.set()
                return self._env(200, b"ok", "text/plain")
            self._env(404, b"no", "text/plain")

    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Manejador)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    perfil = tempfile.mkdtemp(prefix="defx_nav_")
    proc = None
    try:
        proc = _lanzar(nav, f"http://127.0.0.1:{srv.server_address[1]}/", perfil, min(W, 1920), min(H, 1080))
        if not ev.wait(timeout):
            raise PluginError("el plugin JS tardó demasiado en dibujar (¿bucle infinito?)")
        if estado["fin"].get("error"):
            raise PluginError("error en el código JS del plugin: " + str(estado["fin"]["error"])[:300])
    finally:
        if proc:
            proc.kill()
            try:
                proc.wait(timeout=10)
            except Exception:
                pass
        srv.shutdown()
        shutil.rmtree(perfil, ignore_errors=True)
    return n


def capa(pl, vals: dict, ctx, a: float, b: float, golpes: list, bpp: dict):
    """(ruta .mov con alfa en la caché, función que la genera) para una toma."""
    fps, W, H = ctx.fps, ctx.VW, ctx.VH
    dur = max(b - a, 1.0 / fps)
    n = max(1, int(round(dur * fps)))
    golpes_rel = [x - a for x in golpes]
    beats_rel = {k: [x - a for x in v] for k, v in bpp.items()}
    pc = valores_por_cuadro(pl.manifest, vals, n, fps, golpes_rel, beats_rel)
    h = hashlib.sha256(json.dumps([pl.huella, W, H, fps, n, pc, golpes_rel], sort_keys=True).encode()).hexdigest()[:20]
    d = os.path.join(ctx.cache_dir or tempfile.gettempdir(), "plugins", "capas_js")
    ruta = os.path.join(d, f"{h}.mov")

    def generar():
        os.makedirs(d, exist_ok=True)
        tmp = tempfile.mkdtemp(prefix="defx_js_", dir=d)
        try:
            render_frames(pl.codigo, tmp, W, H, fps, dur, pc, golpes_rel)
            from videostudio.engine import ffmpeg as ff
            salida_tmp = ruta + f".tmp{os.getpid()}.mov"
            ff.run(["-framerate", str(fps), "-i", os.path.join(tmp, "f_%05d.png"), "-c:v", "qtrle", "-pix_fmt", "argb",
                    salida_tmp], desc=f"capa JS {pl.ref}")
            os.replace(salida_tmp, ruta)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    return ruta, generar
