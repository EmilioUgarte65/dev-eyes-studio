# -*- coding: utf-8 -*-
"""Motor HyperFrames (Apache 2.0) para Dev-eyes Studio: HTML/CSS/JS/Canvas/GSAP determinista a MP4.

Soporta dos modos de ejecución:
1. `motor="nativo"` (predeterminado, CERO instalación extra):
   Renderiza composiciones compatibles con el estándar HyperFrames (`data-composition-id`, `.clip` con `data-start`,
   `data-duration`, `data-track-index`, animaciones CSS/WAAPI, GSAP o `window.__hyperframes.seek(t, cuadro, fps)`)
   cuadro por cuadro usando el navegador headless ya instalado (Edge/Chrome vía Playwright) y enviando los cuadros en
   memoria por tubería directa (`image2pipe`) a FFmpeg en prioridad baja (`BELOW_NORMAL_PRIORITY_CLASS`), sin escribir
   miles de PNG temporales en disco.
2. `motor="cli"` (opcional, bajo demanda en `%LOCALAPPDATA%\\DevEyesStudio\\runtimes\\hyperframes`):
   Ejecuta `npx hyperframes render` con límite de RAM (`--max-old-space-size=2048`) y `--workers 1..2`.
"""
from __future__ import annotations

import functools
import http.server
import json
import math
import os
import re
import shutil
import socketserver
import subprocess
import tempfile
import threading
import time

from videostudio.engine import ffmpeg as ff
from videostudio.engine import procesos
from videostudio.escenas import navegador as nav_mod

from .recursos import (LICENCIAS, PerfilRender, dir_runtimes, entorno_node, perfil_render,
                       verificar_espacio_instalacion)

RUNTIME_RUNTIME_JS = r"""
(() => {
  if (window.__deveyes_hf_listo) return;
  window.__deveyes_hf_listo = true;

  const clips = () => Array.from(document.querySelectorAll('.clip, [data-start], [data-duration]'));

  function aplicarClips(t) {
    for (const el of clips()) {
      const ds = el.getAttribute('data-start');
      const dd = el.getAttribute('data-duration');
      if (ds === null && dd === null) continue;
      const start = parseFloat(ds || '0') || 0;
      const dur = dd !== null ? parseFloat(dd) : Infinity;
      const activo = t >= start - 1e-6 && t < start + dur - 1e-6;
      const ti = el.getAttribute('data-track-index');
      if (ti !== null && !el.style.zIndex) el.style.zIndex = String(parseInt(ti, 10) || 0);
      el.style.visibility = activo ? 'visible' : 'hidden';
      el.dataset.localTime = activo ? (t - start).toFixed(4) : '0';
      if (el.tagName === 'VIDEO' && activo) {
        try { el.pause(); el.currentTime = Math.max(0, t - start); } catch (_) {}
      }
    }
  }

  function aplicarAnimacionesCSS(t) {
    if (typeof document.getAnimations !== 'function') return;
    for (const anim of document.getAnimations({ subtree: true })) {
      try {
        anim.pause();
        const el = anim.effect && anim.effect.target ? anim.effect.target.closest('[data-start]') : null;
        const offset = el ? (parseFloat(el.getAttribute('data-start') || '0') || 0) : 0;
        anim.currentTime = Math.max(0, (t - offset) * 1000);
      } catch (_) {}
    }
  }

  function aplicarGSAP(t) {
    const g = window.gsap;
    if (g && g.globalTimeline) {
      try { g.globalTimeline.pause(); g.globalTimeline.time(t, false); } catch (_) {}
    }
  }

  window.__deveyes_seek = async function(t, frame, fps, dur) {
    window.__hf_time = t;
    window.__hf_frame = frame;
    window.__hf_fps = fps;
    window.__hf_duration = dur;
    aplicarClips(t);
    aplicarAnimacionesCSS(t);
    aplicarGSAP(t);
    const hf = window.__hyperframes || window.hyperframes;
    if (hf && typeof hf.seek === 'function') {
      await hf.seek(t, frame, fps);
    } else if (typeof window.seek === 'function') {
      await window.seek(t, frame, fps);
    } else if (typeof window.dibujarCuadro === 'function') {
      await window.dibujarCuadro(t, frame, fps, dur);
    }
    window.dispatchEvent(new CustomEvent('hyperframes:seek', { detail: { time: t, frame, fps, duration: dur } }));
  };
})();
"""


VERSION_HYPERFRAMES = "0.9.55"   # fija: no se instala «latest» a ciegas


class HyperFramesError(RuntimeError):
    """Error al preparar o renderizar una composición HyperFrames."""


def dir_runtime_cli() -> str:
    return os.path.join(dir_runtimes(), "hyperframes")


def cli_instalado() -> bool:
    d = dir_runtime_cli()
    return os.path.isdir(os.path.join(d, "node_modules", "hyperframes"))


def disponible() -> dict:
    """Disponibilidad de los dos modos de HyperFrames."""
    nativo = nav_mod.disponible() and bool(shutil.which(ff.FFMPEG) or os.path.isfile(ff.FFMPEG))
    return {
        "disponible": nativo or cli_instalado(),
        "modo_nativo": nativo,
        "cli_instalado": cli_instalado(),
        "dir_runtime": dir_runtime_cli(),
        "licencia": LICENCIAS["hyperframes"],
    }


def preparar_cli(*, reinstalar: bool = False, timeout: float = 420.0) -> dict:
    """Instala el CLI oficial de HyperFrames bajo demanda en LOCALAPPDATA (solo si el usuario lo pide)."""
    npm = shutil.which("npm")
    if not npm:
        raise HyperFramesError("Node.js / npm no está instalado en esta PC.")
    d = dir_runtime_cli()
    if cli_instalado() and not reinstalar:
        return {"ok": True, "instalado": True, "recien_instalado": False, "carpeta": d}
    verificar_espacio_instalacion(d)
    os.makedirs(d, exist_ok=True)
    pkg = {
        "name": "deveyes-hyperframes-runtime",
        "private": True,
        "version": "1.0.0",
        "description": "Runtime compartido bajo demanda de HyperFrames para Dev-eyes Studio",
        "dependencies": {"hyperframes": VERSION_HYPERFRAMES},
    }
    with open(os.path.join(d, "package.json"), "w", encoding="utf-8") as fh:
        json.dump(pkg, fh, indent=2)
    r = procesos.correr(
        [npm, "install", "--no-audit", "--no-fund", "--prefer-offline"],
        cwd=d,
        env=entorno_node(),
        timeout=timeout,
    )
    if r.returncode != 0:
        err = (r.stderr or r.stdout or b"").decode("utf-8", errors="replace")[-600:]
        raise HyperFramesError(f"No se pudo instalar el CLI de HyperFrames: {err.strip()}")
    return {"ok": True, "instalado": cli_instalado(), "recien_instalado": True, "carpeta": d}


def envolver_html(html: str, *, css: str = "", js: str = "", ancho: int = 1080, alto: int = 1920) -> str:
    """Convierte un fragmento HTML (+ CSS/JS opcionales) o un documento completo en un `index.html` listo."""
    texto = (html or "").strip()
    if not texto:
        raise HyperFramesError("El código HTML de la composición HyperFrames está vacío.")
    estilo_base = (
        f"html,body{{margin:0;padding:0;width:{ancho}px;height:{alto}px;overflow:hidden;"
        "background:#0B0E14;font-family:'Segoe UI',system-ui,sans-serif;box-sizing:border-box;}}"
        "*,*::before,*::after{box-sizing:inherit;}"
    )
    if "<html" in texto.lower():
        if css:
            texto = re.sub(r"(</head>)", f"<style>{css}</style>\\1", texto, count=1, flags=re.I)
        if js:
            texto = re.sub(r"(</body>)", f"<script>{js}</script>\\1", texto, count=1, flags=re.I)
        return texto
    tiene_root = "data-composition-id" in texto
    cuerpo = texto if tiene_root else (
        f'<div id="root" data-composition-id="principal" data-width="{ancho}" data-height="{alto}" '
        f'style="position:relative;width:{ancho}px;height:{alto}px;overflow:hidden;">\n{texto}\n</div>'
    )
    bloque_js = f"\n<script>\n{js}\n</script>" if js.strip() else ""
    return (
        "<!doctype html>\n<html lang=\"es\">\n<head>\n<meta charset=\"utf-8\">\n"
        f"<meta name=\"viewport\" content=\"width={ancho},height={alto},initial-scale=1\">\n"
        f"<style>{estilo_base}\n{css}</style>\n</head>\n<body>\n{cuerpo}{bloque_js}\n</body>\n</html>\n"
    )


def plantilla_titulo_hf(titulo: str, subtitulo: str = "", *, color_acento: str = "#FFD23F",
                        color_fondo: str = "#0D1321", duracion_s: float = 4.0,
                        ancho: int = 1080, alto: int = 1920) -> str:
    """Plantilla HTML HyperFrames lista para usar (sin dependencias externas, animada deterministamente)."""
    tit_esc = (titulo or "Dev-eyes Studio").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    sub_esc = (subtitulo or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    tam_tit = max(42, int(min(ancho, alto) * 0.085))
    tam_sub = max(24, int(min(ancho, alto) * 0.042))
    return envolver_html(
        f"""
<div id="root" data-composition-id="titulo-hf" data-width="{ancho}" data-height="{alto}"
     style="position:relative;width:100%;height:100%;display:flex;flex-direction:column;align-items:center;
            justify-content:center;padding:8%;text-align:center;background:radial-gradient(circle at 50% 35%, #1D2D44 0%, {color_fondo} 75%);">
  <canvas id="particulas" width="{ancho}" height="{alto}" style="position:absolute;inset:0;pointer-events:none;"></canvas>
  <div id="insignia" class="clip" data-start="0" data-duration="{duracion_s}" data-track-index="1"
       style="padding:10px 26px;border-radius:999px;background:rgba(255,210,63,0.14);border:2px solid {color_acento};
              color:{color_acento};font-weight:800;letter-spacing:0.12em;text-transform:uppercase;font-size:{int(tam_sub*0.68)}px;margin-bottom:28px;">
    DEV-EYES STUDIO
  </div>
  <h1 id="titulo" class="clip" data-start="0.12" data-duration="{max(0.2, duracion_s - 0.12):.2f}" data-track-index="2"
      style="margin:0;color:#FFFFFF;font-size:{tam_tit}px;font-weight:900;line-height:1.06;text-shadow:0 12px 34px rgba(0,0,0,0.45);">
    {tit_esc}
  </h1>
  <p id="subtitulo" class="clip" data-start="0.45" data-duration="{max(0.2, duracion_s - 0.45):.2f}" data-track-index="3"
     style="margin:26px 0 0;color:#CBD5E1;font-size:{tam_sub}px;font-weight:600;max-width:85%;">
    {sub_esc}
  </p>
</div>
""",
        js=r"""
const cv = document.getElementById('particulas');
const ctx = cv.getContext('2d');
const titulo = document.getElementById('titulo');
const sub = document.getElementById('subtitulo');
const ins = document.getElementById('insignia');

function easeOutBack(x) {
  const c1 = 1.70158, c3 = c1 + 1;
  return 1 + c3 * Math.pow(x - 1, 3) + c1 * Math.pow(x - 1, 2);
}

window.__hyperframes = {
  seek(t, frame, fps) {
    const W = cv.width, H = cv.height;
    ctx.clearRect(0, 0, W, H);
    for (let i = 0; i < 28; i++) {
      const ang = i * 2.39996 + t * 0.45;
      const rad = ((i * 47 + t * 90) % (Math.min(W, H) * 0.48));
      const x = W * 0.5 + Math.cos(ang) * rad;
      const y = H * 0.45 + Math.sin(ang) * rad;
      const r = 2 + (i % 4) * 1.5;
      ctx.fillStyle = i % 3 === 0 ? 'rgba(255,210,63,0.45)' : 'rgba(148,163,184,0.25)';
      ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2); ctx.fill();
    }
    const pIns = Math.min(1, Math.max(0, t / 0.35));
    ins.style.transform = `scale(${0.6 + 0.4 * easeOutBack(pIns)})`;
    ins.style.opacity = String(pIns);

    const pTit = Math.min(1, Math.max(0, (t - 0.12) / 0.45));
    const sTit = easeOutBack(pTit);
    titulo.style.transform = `translateY(${(1 - pTit) * 42}px) scale(${0.82 + 0.18 * sTit})`;
    titulo.style.opacity = String(pTit);

    const pSub = Math.min(1, Math.max(0, (t - 0.45) / 0.4));
    sub.style.transform = `translateY(${(1 - pSub) * 24}px)`;
    sub.style.opacity = String(pSub);
  }
};
""",
        ancho=ancho,
        alto=alto,
    )


class _ServidorSilencioso(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def _servir_carpeta(carpeta: str):
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=carpeta)
    handler.log_message = lambda *a, **k: None  # type: ignore[attr-defined]
    srv = _ServidorSilencioso(("127.0.0.1", 0), handler)
    puerto = srv.server_address[1]
    hilo = threading.Thread(target=srv.serve_forever, name="hf-http", daemon=True)
    hilo.start()
    return srv, f"http://127.0.0.1:{puerto}"


def _extraer_pistas_audio(carpeta: str, html_texto: str) -> list[dict]:
    """Detecta etiquetas `<audio src="..." data-start="..." data-duration="..." data-volume="...">` locales."""
    pistas = []
    for m in re.finditer(r"<audio\b([^>]*)>", html_texto, flags=re.I):
        atrs = m.group(1)
        src_m = re.search(r'src=["\']([^"\']+)["\']', atrs, flags=re.I)
        if not src_m:
            continue
        ruta = os.path.realpath(os.path.join(carpeta, src_m.group(1)))
        if not ruta.startswith(os.path.realpath(carpeta)) or not os.path.isfile(ruta):
            continue
        ini_m = re.search(r'data-start=["\']([^"\']+)["\']', atrs, flags=re.I)
        dur_m = re.search(r'data-duration=["\']([^"\']+)["\']', atrs, flags=re.I)
        vol_m = re.search(r'data-volume=["\']([^"\']+)["\']', atrs, flags=re.I)
        pistas.append({
            "ruta": ruta,
            "inicio": max(0.0, float(ini_m.group(1)) if ini_m else 0.0),
            "duracion": float(dur_m.group(1)) if dur_m else None,
            "volumen": max(0.0, min(2.0, float(vol_m.group(1)) if vol_m else 1.0)),
        })
    return pistas


def _mezclar_audio(video_mudo: str, salida_mp4: str, pistas: list[dict], duracion_s: float, perfil: PerfilRender):
    """Añade pistas `<audio>` locales o una pista de silencio AAC limpia para compatibilidad total."""
    cmd = [ff.FFMPEG, "-y", "-v", "error", "-threads", str(perfil.hilos_ffmpeg), "-i", video_mudo]
    if not pistas:
        cmd += [
            "-f", "lavfi", "-t", f"{duracion_s:.3f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart", salida_mp4,
        ]
    else:
        filtros = []
        salidas = []
        for idx, p in enumerate(pistas, start=1):
            cmd += ["-i", p["ruta"]]
            retraso_ms = int(round(p["inicio"] * 1000))
            recorte = f"atrim=0:{p['duracion']:.3f}," if p["duracion"] else ""
            filtros.append(
                f"[{idx}:a]{recorte}asetpts=PTS-STARTPTS,volume={p['volumen']:.3f},"
                f"adelay={retraso_ms}|{retraso_ms}[a{idx}]"
            )
            salidas.append(f"[a{idx}]")
        mezcla = "".join(salidas) + f"amix=inputs={len(salidas)}:normalize=0,apad=whole_dur={duracion_s:.3f}[aout]"
        cmd += [
            "-filter_complex", ";".join(filtros + [mezcla]),
            "-map", "0:v:0", "-map", "[aout]",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            "-t", f"{duracion_s:.3f}", "-movflags", "+faststart", salida_mp4,
        ]
    r = procesos.correr(cmd, timeout=120)
    if r.returncode != 0:
        err = (r.stderr or b"").decode("utf-8", errors="replace")[-500:]
        raise HyperFramesError(f"Error al empaquetar audio del render HyperFrames: {err.strip()}")


def _render_nativo(carpeta: str, entrada: str, salida: str, *, duracion_s: float, perfil: PerfilRender,
                   ancho_diseno: int, alto_diseno: int, transparente: bool = False, progreso=None) -> dict:
    if not nav_mod.disponible():
        raise HyperFramesError("Falta Microsoft Edge/Chrome o Playwright para renderizar HyperFrames.")
    ruta_html = os.path.join(carpeta, entrada)
    if not os.path.isfile(ruta_html):
        raise HyperFramesError(f"No existe el archivo de entrada '{entrada}' en {carpeta}.")

    with open(ruta_html, encoding="utf-8", errors="replace") as fh:
        html_txt = fh.read()

    total_cuadros = max(1, int(round(duracion_s * perfil.fps)))
    escala_vp = round(perfil.ancho / float(ancho_diseno), 6)
    os.makedirs(os.path.dirname(os.path.abspath(salida)), exist_ok=True)

    es_mkv_alfa = transparente or salida.lower().endswith(".mkv")
    tmp_video = salida if es_mkv_alfa else (salida + f".video_tmp_{os.getpid()}.mp4")
    codec_img = "png" if es_mkv_alfa else "mjpeg"

    if es_mkv_alfa:
        args_video = ["-c:v", "ffv1", "-level", "3", "-pix_fmt", "bgra"]
    else:
        args_video = [
            "-c:v", "libx264", "-preset", perfil.preset_x264, "-crf", str(perfil.crf_x264),
            "-vf", "scale=in_range=full:out_range=tv:out_color_matrix=bt709,format=yuv420p",
            "-pix_fmt", "yuv420p", "-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709",
            "-color_trc", "bt709", "-profile:v", "high",
        ]

    cmd_ff = [
        ff.FFMPEG, "-y", "-v", "error", "-threads", str(perfil.hilos_ffmpeg),
        "-f", "image2pipe", "-vcodec", codec_img, "-framerate", str(perfil.fps), "-i", "-",
        *args_video, tmp_video,
    ]

    t0 = time.perf_counter()
    srv, url_base = _servir_carpeta(carpeta)
    proc_ff = None
    err_ff = b""
    try:
        proc_ff = procesos.popen(cmd_ff, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        with nav_mod.Navegador(gpu="auto", permitir=[url_base + "/"]) as nav:
            pg = nav.pagina(ancho_diseno, alto_diseno, escala_dispositivo=escala_vp)
            if es_mkv_alfa:
                pg.add_init_script("document.addEventListener('DOMContentLoaded',()=>{document.documentElement.style.background='transparent';document.body.style.background='transparent';});")
            pg.goto(f"{url_base}/{entrada}", wait_until="load", timeout=30000)
            pg.evaluate(RUNTIME_RUNTIME_JS)

            calidad_jpg = 82 if perfil.modo == "ligero" else 93
            for i in range(total_cuadros):
                procesos.comprobar()
                t = i / float(perfil.fps)
                pg.evaluate("([t, i, fps, dur]) => window.__deveyes_seek(t, i, fps, dur)",
                            [t, i, perfil.fps, duracion_s])
                if es_mkv_alfa:
                    buf = pg.screenshot(type="png", omit_background=True)
                else:
                    buf = pg.screenshot(type="jpeg", quality=calidad_jpg)
                assert proc_ff.stdin is not None
                proc_ff.stdin.write(buf)
                if progreso and (i % max(1, total_cuadros // 10) == 0 or i == total_cuadros - 1):
                    progreso((i + 1) / total_cuadros, f"cuadro {i + 1}/{total_cuadros}")

        if proc_ff.stdin:
            proc_ff.stdin.close()
            proc_ff.stdin = None
        _, err_ff = proc_ff.communicate(timeout=120)
        rc = proc_ff.returncode
    finally:
        srv.shutdown()
        srv.server_close()
        if proc_ff is not None:
            procesos.quitar(proc_ff)
            if proc_ff.poll() is None:
                procesos.matar_arbol(proc_ff.pid)

    if rc != 0:
        if tmp_video != salida:
            try:
                os.remove(tmp_video)
            except OSError:
                pass
        raise HyperFramesError(
            "FFmpeg falló al codificar HyperFrames: " + (err_ff or b"").decode("utf-8", errors="replace")[-500:].strip()
        )

    if not es_mkv_alfa:
        try:
            pistas = _extraer_pistas_audio(carpeta, html_txt)
            _mezclar_audio(tmp_video, salida, pistas, duracion_s, perfil)
        finally:
            try:
                os.remove(tmp_video)
            except OSError:
                pass

    seg = round(time.perf_counter() - t0, 2)
    tam = os.path.getsize(salida) if os.path.isfile(salida) else 0
    return {
        "ok": True,
        "motor": "hyperframes",
        "variante": "nativo",
        "modo": perfil.modo,
        "salida": os.path.abspath(salida),
        "ancho": perfil.ancho,
        "alto": perfil.alto,
        "fps": perfil.fps,
        "cuadros": total_cuadros,
        "duracion_s": round(total_cuadros / float(perfil.fps), 3),
        "bytes": tam,
        "segundos_render": seg,
        "licencia": LICENCIAS["hyperframes"]["licencia"],
    }


def _render_cli(carpeta: str, salida: str, *, duracion_s: float, perfil: PerfilRender,
                instalar_si_falta: bool = False, timeout: float = 600.0) -> dict:
    if not cli_instalado():
        if not instalar_si_falta:
            raise HyperFramesError(
                "El CLI de HyperFrames no está instalado aún. Usa motor='nativo' (no requiere instalar nada) "
                "o pasa instalar_si_falta=True."
            )
        preparar_cli()
    npx = shutil.which("npx")
    if not npx:
        raise HyperFramesError("No se encontró `npx` en el sistema.")
    os.makedirs(os.path.dirname(os.path.abspath(salida)), exist_ok=True)
    cmd = [
        npx, "--prefix", dir_runtime_cli(), "hyperframes", "render",
        "--output", os.path.abspath(salida),
        "--workers", str(perfil.concurrencia),
    ]
    if perfil.modo == "ligero":
        cmd += ["--quality", "draft"]
    t0 = time.perf_counter()
    r = procesos.correr(cmd, cwd=carpeta, env=entorno_node(max_mb=perfil.node_max_mb), timeout=timeout)
    if r.returncode != 0:
        err = (r.stderr or r.stdout or b"").decode("utf-8", errors="replace")[-600:]
        raise HyperFramesError(f"El CLI de HyperFrames terminó con error: {err.strip()}")
    tam = os.path.getsize(salida) if os.path.isfile(salida) else 0
    return {
        "ok": True,
        "motor": "hyperframes",
        "variante": "cli",
        "modo": perfil.modo,
        "salida": os.path.abspath(salida),
        "ancho": perfil.ancho,
        "alto": perfil.alto,
        "fps": perfil.fps,
        "duracion_s": duracion_s,
        "bytes": tam,
        "segundos_render": round(time.perf_counter() - t0, 2),
        "licencia": LICENCIAS["hyperframes"]["licencia"],
    }


def renderizar(
    *,
    salida: str,
    html: str | None = None,
    css: str = "",
    js: str = "",
    carpeta: str | None = None,
    entrada: str = "index.html",
    duracion_s: float = 4.0,
    ancho: int = 1080,
    alto: int = 1920,
    fps: int = 30,
    modo: str = "ligero",
    motor: str = "nativo",
    transparente: bool = False,
    concurrencia: int | None = None,
    instalar_si_falta: bool = False,
    progreso=None,
) -> dict:
    """Renderiza una composición HTML/CSS/JS HyperFrames a MP4 (o MKV con alfa si `transparente=True`)."""
    duracion_s = max(0.2, min(180.0, float(duracion_s or 4.0)))
    ancho_diseno = max(64, int(ancho or 1080))
    alto_diseno = max(64, int(alto or 1920))
    perfil = perfil_render(modo, ancho=ancho_diseno, alto=alto_diseno, fps=fps, concurrencia=concurrencia)

    tmp_dir = None
    try:
        if carpeta:
            dir_trabajo = os.path.abspath(carpeta)
            if not os.path.isdir(dir_trabajo):
                raise HyperFramesError(f"No existe la carpeta de composición: {carpeta}")
        else:
            if not (html or "").strip():
                raise HyperFramesError("Pasa `html` con la composición o `carpeta` con un index.html.")
            tmp_dir = tempfile.mkdtemp(prefix="deveyes_hf_")
            dir_trabajo = tmp_dir
            doc = envolver_html(html, css=css, js=js, ancho=ancho_diseno, alto=alto_diseno)
            with open(os.path.join(dir_trabajo, entrada), "w", encoding="utf-8") as fh:
                fh.write(doc)

        if motor == "cli":
            return _render_cli(dir_trabajo, salida, duracion_s=duracion_s, perfil=perfil,
                               instalar_si_falta=instalar_si_falta)
        return _render_nativo(
            dir_trabajo, entrada, salida, duracion_s=duracion_s, perfil=perfil,
            ancho_diseno=ancho_diseno, alto_diseno=alto_diseno,
            transparente=transparente, progreso=progreso,
        )
    finally:
        if tmp_dir:
            shutil.rmtree(tmp_dir, ignore_errors=True)
