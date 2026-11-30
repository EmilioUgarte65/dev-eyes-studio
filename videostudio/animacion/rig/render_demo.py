# -*- coding: utf-8 -*-
"""Render mínimo de escenas con Chrome/Edge headless, sin dependencias extra (sin CDP ni Playwright).

Levanta un servidor propio (FastAPI + uvicorn) en `puerto` con los estáticos de la app, el router /api/rig y un
/api/anim/recurso?ruta= para archivos locales; abre render.html en el navegador headless, recibe cada cuadro por
POST y arma el video con ffmpeg. Úsalo para demos y pruebas; el render de producción es videostudio/animacion/render.py.

    python -m videostudio.animacion.rig.render_demo escena.json --out salidas/demo_rig.mp4 --dur 10 --fps 30
    python -m videostudio.animacion.rig.render_demo escena.json --png carpeta --cuadros 0,60,120
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import tempfile
import threading
import time

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

NAVEGADORES = [r"C:\Program Files\Google\Chrome\Application\chrome.exe",
               r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
               r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"]
STATIC = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "app", "static"))


def navegador() -> str:
    for n in NAVEGADORES:
        if os.path.isfile(n):
            return n
    for n in ("chrome", "msedge", "chromium"):
        p = shutil.which(n)
        if p:
            return p
    raise RuntimeError("No se encontró Chrome ni Edge")


def _app(escena: dict, carpeta: str, fin: threading.Event, info: dict):
    from .api import router

    app = FastAPI()
    app.include_router(router)

    @app.get("/api/anim/recurso")
    def recurso(ruta: str):
        if not os.path.isfile(ruta):
            raise HTTPException(404, ruta)
        return FileResponse(ruta)

    @app.get("/_render/escena")
    def get_escena():
        return JSONResponse(escena)

    @app.post("/_render/cuadro/{i}")
    async def cuadro(i: int, request: Request):
        with open(os.path.join(carpeta, f"f_{i:05d}.png"), "wb") as f:
            f.write(await request.body())
        return {"ok": True}

    @app.post("/_render/fin")
    async def terminar(request: Request):
        try:
            info.update(json.loads(await request.body()))
            with open(os.path.join(carpeta, "fin.json"), "w", encoding="utf-8") as f:
                json.dump(info, f, ensure_ascii=False)
        except Exception:
            pass
        fin.set()
        return {"ok": True}

    app.mount("/", StaticFiles(directory=STATIC, html=True), name="static")
    return app


def render(escena: dict, carpeta_png: str, fps: int = 30, dur: float = 5, puerto: int = 8772,
           cuadros: list[int] | None = None, ancho: int | None = None, alto: int | None = None,
           tiempo_max: float = 900) -> dict:
    import uvicorn

    os.makedirs(carpeta_png, exist_ok=True)
    fin, info = threading.Event(), {}
    with socket.socket() as s:
        if s.connect_ex(("127.0.0.1", puerto)) == 0:
            raise RuntimeError(f"El puerto {puerto} está ocupado")
    srv = uvicorn.Server(uvicorn.Config(_app(escena, carpeta_png, fin, info), host="127.0.0.1", port=puerto,
                                        log_level="warning"))
    hilo = threading.Thread(target=srv.run, daemon=True)
    hilo.start()
    while not srv.started:
        time.sleep(0.05)
    q = f"escena=/_render/escena&fps={fps}&dur={dur}"
    if ancho:
        q += f"&w={ancho}&h={alto or ancho}"
    if cuadros:
        q += "&cuadros=" + ",".join(map(str, cuadros))
    perfil = tempfile.mkdtemp(prefix="deveyes_chrome_")
    w, h = ancho or escena.get("ancho", 1280), alto or escena.get("alto", 720)
    cmd = [navegador(), "--headless=new", "--no-first-run", "--no-default-browser-check", "--disable-extensions",
           "--hide-scrollbars", "--mute-audio", f"--user-data-dir={perfil}", "--enable-unsafe-swiftshader",
           "--ignore-gpu-blocklist", f"--window-size={w},{h}", f"http://127.0.0.1:{puerto}/anim/rig/render.html?{q}"]
    t0 = time.time()
    nav = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        if not fin.wait(tiempo_max):
            raise RuntimeError("tiempo agotado esperando los cuadros")
    finally:
        nav.kill()
        srv.should_exit = True
        hilo.join(5)
        shutil.rmtree(perfil, ignore_errors=True)
    info["segundos"] = round(time.time() - t0, 1)
    if info.get("error"):
        raise RuntimeError(info["error"])
    return info


def a_video(carpeta_png: str, salida: str, fps: int = 30) -> str:
    os.makedirs(os.path.dirname(os.path.abspath(salida)) or ".", exist_ok=True)
    entrada = ["-framerate", str(fps), "-i", os.path.join(carpeta_png, "f_%05d.png")]
    if salida.lower().endswith(".mp4"):  # sin alfa: la escena debería traer "fondo"
        cmd = ["ffmpeg", "-v", "error", "-y", *entrada, "-c:v", "libx264", "-crf", "18", "-preset", "medium",
               "-pix_fmt", "yuv420p", "-movflags", "+faststart", salida]
    else:  # .mov con alfa
        cmd = ["ffmpeg", "-v", "error", "-y", *entrada, "-c:v", "prores_ks", "-profile:v", "4444",
               "-pix_fmt", "yuva444p10le", salida]
    subprocess.run(cmd, check=True)
    return salida


if __name__ == "__main__":
    ap = argparse.ArgumentParser(prog="python -m videostudio.animacion.rig.render_demo")
    ap.add_argument("escena")
    ap.add_argument("--out", help=".mp4 o .mov")
    ap.add_argument("--png", help="carpeta de cuadros (por defecto temporal)")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--dur", type=float, default=5)
    ap.add_argument("--cuadros", help="lista de índices para capturas sueltas, p.ej. 0,60,120")
    ap.add_argument("--puerto", type=int, default=8772)
    ap.add_argument("--servir", action="store_true", help="solo levanta el servidor (depurar render.html / editor)")
    a = ap.parse_args()
    with open(a.escena, encoding="utf-8") as f:
        esc = json.load(f)
    if a.servir:
        import uvicorn
        uvicorn.run(_app(esc, tempfile.mkdtemp(prefix="deveyes_rig_png_"), threading.Event(), {}), host="127.0.0.1",
                    port=a.puerto, log_level="warning")
        raise SystemExit
    carpeta = a.png or tempfile.mkdtemp(prefix="deveyes_rig_png_")
    cu = [int(x) for x in a.cuadros.split(",")] if a.cuadros else None
    r = render(esc, carpeta, fps=a.fps, dur=a.dur, puerto=a.puerto, cuadros=cu)
    print(json.dumps(r, ensure_ascii=False))
    if a.out:
        print(a_video(carpeta, a.out, a.fps))
    print(carpeta)
