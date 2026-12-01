# -*- coding: utf-8 -*-
"""Navegador, guion gráfico y render a MP4 (video en GPU → I420 por servidor local → H.264; sonido original aparte)."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import queue
import shutil
import subprocess
import tempfile
import threading
import time

from videostudio.engine import procesos
from videostudio.escenas import EscenaError
from videostudio.escenas.navegador import Navegador, disponible
from videostudio.escenas.servidor import Servidor, Sesion

from . import paquete
from .pieza import ASPECTOS, duracion, normalizar
from .sonido import Sonido

ESPERA_TIBIO = 150.0          # s que el navegador de vistas previas queda listo sin uso
MODOS = {"rapido": dict(corto=720, ss=1, subs=8, q=25, cq=23, crf=20, preset="veryfast"),
         "alta": dict(corto=1080, ss=2, subs=12, q=22, cq=20, crf=17, preset="veryfast"),
         "maxima": dict(corto=1080, ss=2, subs=24, q=18, cq=16, crf=14, preset="medium"),
         "4k": dict(corto=2160, ss=1, subs=10, q=23, cq=20, crf=17, preset="veryfast")}


def _avisa(progreso, f, t):
    try:
        progreso(f, t)
    except TypeError:
        progreso(f)


def _medidas(aspecto: str, corto: int) -> tuple[int, int]:
    W, H = ASPECTOS[aspecto]
    k = corto / 1080
    return int(round(W * k / 4)) * 4, int(round(H * k / 4)) * 4 if corto != 1080 or H % 2 else H


def _bajar_prioridad(nav) -> None:
    if os.name != "nt" or os.environ.get("DEVEYES_PRIORIDAD_BAJA", "1") == "0":
        return
    try:
        import psutil
        for pid in set(getattr(nav, "_pids_edge", ())) | {pr.pid for pr in getattr(nav, "_procs", ())}:
            try:
                pr = psutil.Process(pid)
                if not any(a.startswith(("--type=gpu-process", "--type=utility")) for a in pr.cmdline()):   # casi no usan CPU: si
                    pr.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)                                              # esperan, la GPU se queda sin trabajo
            except psutil.Error:
                pass
    except Exception:
        pass


class _Pagina:
    """Servidor local + navegador con el runtime cargado. Un hilo, un uso a la vez."""

    def __init__(self, pieza: dict | None = None, *, bytes_cuadro: int = 0, gpu: str = "auto"):
        if not disponible():
            raise EscenaError("No hay navegador para dibujar: instala Microsoft Edge (o Chrome) y Playwright.")
        self.dir = tempfile.mkdtemp(prefix="deveyes_mov_")
        paquete.escribir_taller(self.dir, pieza)
        self.registro: list[str] = []
        self.destino = None                       # (k, n, datos) -> None, quien recibe lo que sube la página
        self.ses = Sesion(id_url="mov", carpeta=self.dir, pagina_de=lambda k, p: paquete.html_taller().replace(
            'src="', f'src="{self.ses.prefijo}'), al_cuadro=lambda k, n, d: self.destino and self.destino(k, n, d))
        self.ses.bytes_cuadro = bytes_cuadro
        self.srv = Servidor(self.ses, 0).iniciar()
        self.nav = None
        try:
            self.nav = Navegador(gpu=gpu, permitir=[self.srv.base + self.ses.prefijo], registro=self.registro)
            self.nav.__enter__()
        except BaseException:
            self.cerrar()
            raise

    def pagina(self, k: int = 0):
        pg = self.nav.pagina(64, 64, excluir_de_ruta=self.srv.base + self.ses.salida)
        pg.goto(f"{self.srv.base}{self.ses.prefijo}__motor/pagina.html?w={k}", wait_until="load", timeout=60000)
        if not pg.evaluate("() => !!window.MOV"):
            raise EscenaError("No arrancó el motor de movimiento: " + "; ".join(self.registro[-4:]))
        # Ya cargó todo: se quita la intercepción de Playwright (cada POST viajaba entero en base64 por el driver: ~3 MB/s
        # contra ~80 MB/s). El encierro lo mantiene la CSP del servidor: `connect-src` solo admite la ruta de salida.
        pg.unroute_all()
        _bajar_prioridad(self.nav)
        return pg

    def cerrar(self):
        try:
            if self.nav is not None:
                self.nav.__exit__(None, None, None)
        finally:
            self.srv.cerrar()
            shutil.rmtree(self.dir, ignore_errors=True)


def _error_js(ex) -> str:
    return str(ex).replace("Page.evaluate: ", "").split("\n    at ")[0][:600]


# ---------------------------------------------------------------- navegador tibio (hojas de contacto casi instantáneas)
class _Tibio:
    def __init__(self):
        self.cola: queue.Queue = queue.Queue()
        self.hilo: threading.Thread | None = None
        self.trabajando = False
        self.lock = threading.Lock()

    @property
    def ocupado(self) -> bool:
        return self.trabajando

    def pedir(self, arg, timeout: float = 60.0, parar: threading.Event | None = None):
        """`arg`: datos para MOV.hoja, o una función `f(pagina, pg)` que corre en el hilo del navegador."""
        ev, caja = threading.Event(), {}
        with self.lock:
            self.cola.put((arg, ev, caja))
            if self.hilo is None or not self.hilo.is_alive():
                self.hilo = threading.Thread(target=self._correr, name="movimiento-tibio", daemon=True)
                self.hilo.start()
        fin = time.monotonic() + timeout
        while not ev.wait(0.05):
            try:
                procesos.comprobar()
            except procesos.Cancelado:
                if parar is not None:             # que la página suelte el trabajo antes de irnos
                    parar.set()
                    ev.wait(10)
                raise
            if time.monotonic() > fin:
                raise EscenaError("La vista previa tardó demasiado.")
        if "error" in caja:
            raise caja["error"]
        return caja["r"]

    def _correr(self):
        p = pg = None
        firma = None
        try:
            while True:
                try:
                    arg, ev, caja = self.cola.get(timeout=ESPERA_TIBIO)
                except queue.Empty:
                    with self.lock:
                        if self.cola.empty():
                            self.hilo = None
                            return
                    continue
                if arg is None:
                    ev.set()
                    return
                self.trabajando = True
                try:
                    for intento in (0, 1):
                        try:
                            f = paquete._firma()
                            if p is None or f != firma:
                                if p:
                                    p.cerrar()
                                p = _Pagina(bytes_cuadro=_Libre(1))
                                pg, firma = p.pagina(), f
                            caja["r"] = arg(p, pg) if callable(arg) else pg.evaluate("a => MOV[a._f || 'hoja'](a)", arg)
                            break
                        except (EscenaError, procesos.Cancelado, _SinWebCodecs):
                            raise
                        except Exception as ex:
                            muerta = "crash" in str(ex).lower() or "closed" in str(ex).lower()
                            if p and (muerta or intento == 0):
                                p.cerrar()
                                p = pg = None
                            if not muerta or intento:
                                raise EscenaError("No se pudo dibujar la vista previa: " + _error_js(ex))
                except BaseException as ex:
                    caja["error"] = ex
                finally:
                    self.trabajando = False
                    ev.set()
        finally:
            if p:
                p.cerrar()

    def cerrar(self):
        h = self.hilo
        if h and h.is_alive():
            ev = threading.Event()
            self.cola.put((None, ev, {}))
            h.join(8)


_tibio = _Tibio()


def calentar() -> None:
    """Deja el navegador listo en segundo plano (llámalo al abrir el chat): la primera hoja sale casi al instante."""
    p = normalizar({"escenas": [{"titulo": "Hola"}], "estilo": "cinetico"})
    threading.Thread(target=lambda: _tibio.pedir({"datos": p, "n": 1}), name="movimiento-calentar", daemon=True).start()


def cerrar() -> None:
    """Cierra el navegador tibio (también se cierra solo a los pocos minutos sin uso)."""
    _tibio.cerrar()


def hoja(pieza: dict, *, base_dir=None, **op) -> bytes:
    return hoja_revisada(pieza, base_dir=base_dir, **op)[0]


def hoja_revisada(pieza: dict, *, base_dir=None, **op) -> tuple[bytes, list[dict]]:
    """La hoja y lo que el lienzo midió al dibujarla ([{t, tipo, txt}], solo si la pieza se armó con `revisa`)."""
    p = normalizar(pieza, base_dir)
    arg = {"datos": paquete.sin_codigo(p), **op}
    if any(s.get("codigo") for s in p["escenas"]) or _tibio.ocupado:   # código propio (va como archivo) o render en curso: página aparte
        t = _Pagina(p)
        try:
            r = t.pagina().evaluate("a => MOV.hoja(a)", arg)
        except EscenaError:
            raise
        except Exception as ex:
            raise EscenaError("No se pudo dibujar la vista previa: " + _error_js(ex))
        finally:
            t.cerrar()
    else:
        r = _tibio.pedir(arg)
    return base64.b64decode(r["jpeg"]), r.get("avisos") or []


# ---------------------------------------------------------------- codificador
def _ffmpeg() -> str:
    from videostudio.escenas.capa import ffmpeg_exe
    return ffmpeg_exe()


def _codec(pedido: str = "auto") -> str:
    try:
        from videostudio.engine import ffmpeg as ff
        return ff.resolver_codec(pedido)
    except Exception:
        return "libx264"


class _SinWebCodecs(Exception):
    pass


class _Libre(int):
    """Tamaño de cuadro «cualquiera»: los paquetes H.264 no miden siempre lo mismo (el servidor compara con `!=`)."""

    def __ne__(self, otro):
        return False

    def __eq__(self, otro):
        return True

    __hash__ = int.__hash__


class _Paquetes:
    """Guarda en orden los paquetes H.264 que codifica la GPU dentro del navegador."""

    def __init__(self, ruta):
        self.ruta, self.sig, self.pend, self.lock = ruta, 0, {}, threading.Lock()
        self.fh = open(ruta, "wb")

    def escribir(self, n: int, datos: bytes):
        with self.lock:
            self.pend[n] = bytes(datos)
            while self.sig in self.pend:
                self.fh.write(self.pend.pop(self.sig))
                self.sig += 1

    def cerrar(self, ok: bool):
        self.fh.close()


class _Codif:
    """ffmpeg leyendo I420 por tubería; reordena los cuadros que llegan en paralelo."""

    def __init__(self, ruta, W, H, fps, n0, n1, modo, codec):
        self.sig, self.fin, self.pend, self.err = n0, n1, {}, None
        self.cv = threading.Condition()
        if codec == "h264_nvenc":
            v = ["-c:v", "h264_nvenc", "-preset", "p5", "-tune", "hq", "-rc", "vbr", "-cq", str(modo["cq"]), "-b:v", "0",
                 "-maxrate", f"{int(26 * max(1, modo['corto'] / 1080) ** 1.6)}M", "-bufsize", "60M", "-spatial-aq", "1", "-bf", "2"]
        else:
            v = ["-c:v", "libx264", "-preset", modo["preset"], "-crf", str(modo["crf"]), "-threads", "6"]
        self.log = tempfile.TemporaryFile()
        self.p = procesos.popen([_ffmpeg(), "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{W}x{H}",
                                 "-r", str(fps), "-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc",
                                 "bt709", "-i", "-", *v, "-profile:v", "high", "-pix_fmt", "yuv420p", "-g", str(int(fps * 2)), "-colorspace", "bt709",
                                 "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv", "-video_track_timescale", "90000", ruta],
                                stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=self.log)

    def escribir(self, n: int, datos: bytes):
        with self.cv:
            while n - self.sig > 24 and self.err is None:
                self.cv.wait(0.5)
            if self.err:
                raise RuntimeError(self.err)
            self.pend[n] = datos
            while self.sig in self.pend:
                try:
                    self.p.stdin.write(self.pend.pop(self.sig))
                except OSError as ex:
                    self.err = f"el codificador se cerró ({ex})"
                    self.cv.notify_all()
                    raise RuntimeError(self.err)
                self.sig += 1
            self.cv.notify_all()

    def cerrar(self, ok: bool):
        try:
            if ok:
                self.p.stdin.close()
                r = self.p.wait(timeout=180)
                if r != 0 or self.sig != self.fin:
                    self.log.seek(0)
                    raise RuntimeError(f"ffmpeg ({r}): " + self.log.read().decode("utf-8", "replace")[-600:])
            else:
                with self.cv:
                    self.err = self.err or "cancelado"
                    self.cv.notify_all()
                self.p.kill()
                self.p.wait(timeout=20)
        finally:
            procesos.quitar(self.p)
            self.log.close()


# ---------------------------------------------------------------- render
def _dibujar(pag, pgs, *, datos, son, cods, W, H, fps, M, tramos, wc, al_avanzar, parar):
    """Corre en el hilo dueño del navegador: lanza los tramos, vigila el avance y devuelve ([resultado por tramo], registro)."""
    pag.destino = lambda i, j, d: cods[i].escribir(j, d)
    try:
        if son:
            son.eventos(pgs[0].evaluate("d => MOV.eventos(d)", datos)["eventos"])
        for i, pg in enumerate(pgs):
            pg.evaluate("a => { window._r = null; MOV.exportar(a).then(r => window._r = r, e => window._r = {error: String(e && e.message || e)}); }",
                        {"datos": datos, "W": W, "H": H, "ss": M["ss"], "a": tramos[i][0], "b": tramos[i][1], "url": pag.ses.salida, "k": i, "subs": M["subs"],
                         "wc": {"bitrate": int(W * H * fps * 0.25), "modo": "quantizer", "q": M["q"]} if wc else None})
        res: list = [None] * len(pgs)
        ult, t_ult = -1, time.monotonic()
        while any(x is None for x in res):
            procesos.comprobar()
            if parar.is_set():
                for pg in pgs:
                    pg.evaluate("() => { MOV.alto = true; }")
                fin = time.monotonic() + 5
                while time.monotonic() < fin and any(pg.evaluate("() => !window._r") for pg in pgs):
                    pgs[0].wait_for_timeout(50)
                raise procesos.Cancelado()
            pgs[0].wait_for_timeout(50)
            for i, pg in enumerate(pgs):
                if res[i] is None:
                    res[i] = pg.evaluate("() => window._r")
                    if res[i] and "SIN_WEBCODECS" in str(res[i].get("error")):
                        raise _SinWebCodecs()
                    if res[i] and res[i].get("error"):
                        raise EscenaError("El render falló: " + res[i]["error"])
            h = sum(int(pg.evaluate("() => MOV.avance || 0")) for pg in pgs)
            if h != ult:
                ult, t_ult = h, time.monotonic()
                al_avanzar(h)
            elif time.monotonic() - t_ult > 90:
                raise EscenaError("El render dejó de avanzar (90 s sin cuadros nuevos).")
        return res, list(pag.registro)
    finally:
        pag.destino = None


def renderizar(pieza: dict, salida: str, modo: str = "alta", progreso=None, *, base_dir: str | None = None, trabajadores: int | None = None,
               desde: float = 0.0, hasta: float | None = None, codec: str = "auto", sonido: bool = True, gpu: str = "auto",
               navegador: bool | None = None, voz: str = "final") -> dict:
    """Pieza → MP4 H.264 High yuv420p bt709 limitado + AAC 48 kHz, faststart. `progreso(fraccion)` o `progreso(fraccion, texto)`.

    Por defecto la GPU codifica el H.264 dentro del navegador (WebCodecs) y no pasa video crudo por la red local; si esta
    PC no puede, los cuadros I420 van a ffmpeg (NVENC o x264). `navegador=False` obliga el camino de ffmpeg.
    modo: rapido (720) | alta (1080, por defecto) | maxima | 4k. Cancelable con `engine.procesos.cancelar(tarea)`."""
    if modo not in MODOS:
        raise ValueError(f"modo «{modo}» no válido (hay: {', '.join(MODOS)})")
    aviso_voz = None
    if sonido and voz:
        from . import voz as V
        rv = V.preparar(pieza, calidad="final" if voz == "final" else "rapida", progreso=(lambda f, t: progreso and _avisa(progreso, 0.1 * f, t)))
        aviso_voz = rv["aviso"]
    p = normalizar(pieza, base_dir)
    M = MODOS[modo]
    if all(e.get("codigo") for e in p["escenas"]):      # el lienzo ya sale con bordes suaves: dibujarlo al doble solo lo hace lento
        M = {**M, "ss": 1}
    W, H = _medidas(p["aspecto"], M["corto"])
    t0, dur, fps = time.perf_counter(), duracion(p), p["fps"]
    a, b = int(round(desde * fps)), int(round(min(dur, hasta if hasta is not None else dur) * fps))
    n = max(1, b - a)
    salida = os.path.abspath(salida)
    os.makedirs(os.path.dirname(salida), exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="deveyes_mov_r_")
    k = trabajadores or int(os.environ.get("DEVEYES_MOVIMIENTO_JOBS") or 1)
    k = max(1, min(2, k, n // 60 or 1))
    tramos = [(a + n * i // k, a + n * (i + 1) // k) for i in range(k)]
    cods: list[_Codif] = []

    def avisa(f, txt):
        if progreso:
            try:
                progreso(f, txt)
            except TypeError:
                progreso(f)

    son = None
    ok, pag = False, None
    wc = os.environ.get("DEVEYES_MOVIMIENTO_WEBCODECS", "1") != "0" if navegador is None else bool(navegador)
    try:
        avisa(0.01, "Preparando la escena")
        if sonido and (p["musica"] or p["sfx"] or any(s.get("voz") for s in p["escenas"])):      # el sonido se hace a la vez, en otro proceso
            son = Sonido(p, tmp)
        cdc = "h264_webcodecs" if wc else _codec(codec)
        ext = "h264" if wc else "mp4"
        for i, (x, y) in enumerate(tramos):
            v = os.path.join(tmp, f"v{i}.{ext}")
            cods.append(_Paquetes(v) if wc else _Codif(v, W, H, fps, x, y, M, cdc))
        datos = paquete.sin_codigo(p)
        parar = threading.Event()

        def al_avanzar(h):
            avisa(0.04 + 0.86 * h / n, f"Dibujando {h} de {n}")

        def dibuja(pagina, *pgs):
            return _dibujar(pagina, list(pgs), datos=datos, son=son, cods=cods, W=W, H=H, fps=fps, M=M, tramos=tramos, wc=wc,
                            al_avanzar=al_avanzar, parar=parar)

        tibia = wc and k == 1 and gpu == "auto" and not _tibio.ocupado and not any(s.get("codigo") for s in p["escenas"])
        if tibia:
            res, reg = _tibio.pedir(dibuja, timeout=120 + n * 2, parar=parar)
        else:
            pag = _Pagina(p, bytes_cuadro=_Libre(W * H * 3 // 2) if wc else W * H * 3 // 2, gpu=gpu)
            res, reg = dibuja(pag, *[pag.pagina(i) for i in range(k)])
            pag.cerrar()
            pag = None
        t_vid = time.perf_counter() - t0
        eventos = res[0]["eventos"]
        for c in cods:
            c.cerrar(True)
        cods_hechos, cods[:] = list(cods), []
        avisa(0.92, "Mezclando el sonido")
        wav = son.esperar() if son else None
        procesos.comprobar()
        _unir([os.path.join(tmp, f"v{i}.{ext}") for i in range(k)], wav, salida, tmp, desde=a / fps, dur=n / fps, fps=fps)
        ok = True
        seg = time.perf_counter() - t0
        avisa(1.0, "Listo")
        del cods_hechos
        return {"ruta": salida, "W": W, "H": H, "fps": fps, "n": n, "dur": round(n / fps, 3), "modo": modo, "codec": cdc, "eventos": eventos, "aviso_voz": aviso_voz, "voz": any(s.get("voz") and not s["voz"]["estimada"] for s in p["escenas"]),
                "medidas": {"segundos": round(seg, 2), "video_s": round(t_vid, 2), "cuadros_s": round(n / seg, 1),
                            "cuadros_s_dibujo": round(n / max(1e-6, max(r["total"] - r["carga"] for r in res) / 1000), 1),
                            "carga_s": round(max(r["carga"] for r in res) / 1000, 2), "subcuadros": round(sum(r["subcuadros"] for r in res) / k, 2),
                            "js_s": round(sum(r["js"] for r in res) / 1000, 2), "espera_subida_s": round(sum(r["espera_subida"] for r in res) / 1000, 2),
                            "primer_cuadro_s": round(max(r["primer"] for r in res) / 1000, 2),
                            "espera_gpu_s": round(sum(r["espera_gpu"] for r in res) / 1000, 2), "lectura_s": round(sum(r["lectura"] for r in res) / 1000, 2),
                            "trabajadores": k, "gpu": res[0]["gpu"], "mb": round(os.path.getsize(salida) / 1e6, 2)}, "registro": reg[:20]}
    except _SinWebCodecs:
        if pag is not None:
            pag.cerrar()
            pag = None
        for c in cods:
            c.cerrar(False)
        cods[:] = []
        if son:
            son.cerrar()
            son = None
        return renderizar(pieza, salida, modo, progreso, base_dir=base_dir, trabajadores=trabajadores, desde=desde, hasta=hasta, codec=codec,
                          sonido=sonido, gpu=gpu, navegador=False)
    except Exception as ex:
        procesos.comprobar()
        if "Target" in type(ex).__name__ or "TargetClosed" in str(ex):
            raise EscenaError("El navegador se cerró a la mitad del render.") from ex
        raise
    finally:
        for c in cods:
            try:
                c.cerrar(False)
            except Exception:
                pass
        if pag is not None:
            pag.cerrar()
        if son:
            son.cerrar()
        shutil.rmtree(tmp, ignore_errors=True)
        if not ok and os.path.isfile(salida + ".tmp.mp4"):
            os.remove(salida + ".tmp.mp4")


def _unir(videos, wav, salida, tmp, *, desde=0.0, dur=0.0, fps=30):
    bsf = []
    if videos[0].endswith(".h264"):                   # flujo H.264 puro: se concatena tal cual (cada tramo abre con cuadro clave)
        ent = ["-f", "h264", "-framerate", str(fps), "-i", videos[0]]
        for v in videos[1:]:
            with open(videos[0], "ab") as o, open(v, "rb") as fh:
                shutil.copyfileobj(fh, o)
        bsf = ["-bsf:v", "h264_metadata=video_full_range_flag=0:colour_primaries=1:transfer_characteristics=1:matrix_coefficients=1:"
               f"tick_rate={fps * 2},setts=ts=N/({fps}*TB)"]
    elif len(videos) > 1:
        lst = os.path.join(tmp, "lista.txt")
        with open(lst, "w", encoding="utf-8") as fh:
            fh.write("".join(f"file '{v.replace(os.sep, '/')}'\n" for v in videos))
        ent = ["-f", "concat", "-safe", "0", "-i", lst]
    else:
        ent = ["-i", videos[0]]
    cmd = [_ffmpeg(), "-v", "error", "-nostdin", "-y", *ent]
    if wav:
        cmd += ["-ss", f"{desde:.4f}", "-t", f"{dur:.4f}", "-i", wav, "-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "256k", "-ar", "48000"]
    cmd += ["-c:v", "copy", *bsf, "-video_track_timescale", "90000", "-movflags", "+faststart", "-f", "mp4", salida + ".tmp.mp4"]
    r = procesos.correr(cmd, timeout=180)
    if r.returncode != 0:
        raise EscenaError(f"No se pudo unir video y sonido ({r.returncode}): " + (r.stderr or b"").decode("utf-8", "replace")[-400:])
    os.replace(salida + ".tmp.mp4", salida)


def video_previo(pieza: dict, salida: str | None = None, *, base_dir=None, corto: int = 360, progreso=None, sonido: bool = False) -> str:
    """MP4 chico de borrador (360 de lado corto por defecto), sin sonido si no se pide."""
    if salida is None:
        clave = hashlib.sha1(json.dumps(pieza, sort_keys=True, default=str).encode()).hexdigest()[:16]
        salida = os.path.join(os.environ.get("DEVEYES_CACHE") or tempfile.gettempdir(), "movimiento_previas", clave + ".mp4")
    MODOS["_previa"] = dict(corto=corto, ss=1, subs=5, q=28, cq=28, crf=26, preset="ultrafast")
    renderizar(pieza, salida, "_previa", progreso, base_dir=base_dir, sonido=sonido)
    return salida
