# -*- coding: utf-8 -*-
"""Edge headless para las escenas, vía Playwright con `executable_path` (perfil temporal, red bloqueada).

Modos de WebGL (`gpu`):
    "gpu"          ANGLE sobre Direct3D 11 (`--use-angle=d3d11 --ignore-gpu-blocklist --enable-gpu-rasterization`)
    "swiftshader"  WebGL por CPU (`--use-angle=swiftshader --enable-unsafe-swiftshader`): igual en cualquier PC
    "auto"         `DEVEYES_ESCENAS_GPU` o, si no, el defecto medido (ver docs/escenas.md, «Rendimiento»)

Los procesos (driver de Playwright y navegador) se registran en la tarea (`engine.procesos`) para que «Cancelar» los
mate, y se cierran siempre al salir del `with`.

    from videostudio.escenas.navegador import Navegador
    with Navegador(gpu="gpu", permitir=["http://127.0.0.1:8771/elemento/x/"]) as nav:
        pg = nav.pagina(256, 256)
        pg.goto("http://127.0.0.1:8771/elemento/x/__motor/pagina.html?w=0")
        nav.esperar(lambda: listo.is_set(), timeout=60)
"""
from __future__ import annotations

import atexit
import glob
import os
import re
import shutil
import tempfile
import threading
import time

GPU_DEFECTO = "gpu"          # se fija con la medida de docs/escenas.md («Rendimiento»)
MODOS = ("auto", "gpu", "swiftshader")
_FLAGS_COMUNES = ["--disable-background-timer-throttling", "--disable-renderer-backgrounding",
                  "--disable-backgrounding-occluded-windows", "--no-pings", "--mute-audio", "--hide-scrollbars",
                  "--disable-features=Translate,msEdgeSidebarV2,EdgeCollections,msShowCopilot,"
                  "CalculateNativeWinOcclusion,MediaRouter,OptimizationHints",
                  "--force-color-profile=srgb", "--disable-lcd-text", "--font-render-hinting=none",
                  *(["--no-sandbox", "--disable-dev-shm-usage"] if os.environ.get("DEVEYES_SIN_CAJA") or (hasattr(os, "geteuid") and os.geteuid() == 0) else []),      # contenedor sin otro usuario
                  "--disable-gpu-shader-disk-cache", "--deny-permission-prompts", "--no-default-browser-check"]
_FLAGS = {
    "gpu": ["--use-angle=d3d11", "--ignore-gpu-blocklist", "--enable-gpu-rasterization", "--enable-webgl",
            "--force_high_performance_gpu"],
    "swiftshader": ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--disable-gpu-rasterization"],
}


def buscar_navegador() -> str | None:
    """Edge (preferido) o Chrome instalados; `DEVEYES_NAVEGADOR` manda."""
    cand = [os.environ.get("DEVEYES_NAVEGADOR", "")]
    for base in (os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                 os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("LOCALAPPDATA", "")):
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
    for n in ("msedge", "chrome", "chromium", "google-chrome", "google-chrome-stable", "chromium-browser", "microsoft-edge"):
        p = shutil.which(n)
        if p:
            return p
    return None


def hay_playwright() -> bool:
    try:
        import playwright.sync_api  # noqa: F401
        return True
    except Exception:
        return False


def disponible() -> bool:
    return buscar_navegador() is not None and hay_playwright()


def modo_gpu(gpu: str | None) -> str:
    g = (gpu or "auto").strip().lower()
    if g not in MODOS:
        raise ValueError(f"gpu {gpu!r} no válido ({', '.join(MODOS)})")
    if g == "auto":
        g = os.environ.get("DEVEYES_ESCENAS_GPU", "").strip().lower() or GPU_DEFECTO
        if g not in ("gpu", "swiftshader"):
            g = GPU_DEFECTO
    return g


def flags(gpu: str) -> list[str]:
    return _FLAGS_COMUNES + _FLAGS[modo_gpu(gpu)]


class _ProcPs:
    """Adaptador psutil -> lo que usa `engine.procesos` (`pid`, `poll()`) para registrar procesos ajenos."""

    def __init__(self, pid: int):
        self.pid = pid

    def poll(self):
        try:
            import psutil
            p = psutil.Process(self.pid)
            return None if p.is_running() and p.status() != psutil.STATUS_ZOMBIE else 0
        except Exception:
            return 0


def _hijos() -> set[int]:
    try:
        import psutil
        return {c.pid for c in psutil.Process(os.getpid()).children(recursive=False)}
    except Exception:
        return set()


def _descendientes(pids) -> set[int]:
    try:
        import psutil
    except Exception:
        return set()
    out = set()
    for pid in pids:
        try:
            out |= {c.pid for c in psutil.Process(pid).children(recursive=True)}
        except Exception:
            pass
    return out


def _matar(pids) -> None:
    """TerminateProcess a cada pid (y a sus hijos vivos), sin esperar."""
    try:
        import psutil
    except Exception:
        from videostudio.engine import procesos
        for pid in pids:
            procesos.matar_arbol(pid)
        return
    vistos = set(pids) | _descendientes(pids)
    for pid in vistos:
        try:
            psutil.Process(pid).kill()
        except Exception:
            pass


_pendientes: list = []
_lock_pend = threading.Lock()


def _limpiar(tmp: str, pids, espera: float):
    try:
        import psutil
        vivos = []
        for pid in pids:
            try:
                vivos.append(psutil.Process(pid))
            except Exception:
                pass
        _, quedan = psutil.wait_procs(vivos, timeout=espera)
        for p in quedan:
            try:
                p.kill()
            except Exception:
                pass
    except Exception:
        pass
    fin = time.time() + espera
    while True:
        shutil.rmtree(tmp, ignore_errors=True)
        if not os.path.exists(tmp) or time.time() > fin:
            break
        time.sleep(0.5)


def _limpieza_diferida(tmp: str, pids) -> None:
    h = threading.Thread(target=_limpiar, args=(tmp, set(pids), 30.0), name="escenas-limpieza", daemon=True)
    with _lock_pend:
        _pendientes.append((h, tmp, set(pids)))
    h.start()


@atexit.register
def _al_salir():
    with _lock_pend:
        pend = list(_pendientes)
    for h, tmp, pids in pend:
        h.join(timeout=10)
        if h.is_alive() or os.path.exists(tmp):
            _matar(pids)
            fin = time.time() + 5
            while os.path.exists(tmp) and time.time() < fin:
                shutil.rmtree(tmp, ignore_errors=True)
                time.sleep(0.25)


PREFIJO = "deveyes_escena_"
DUENO = "dueno.txt"


def barrer_huerfanos(raiz: str | None = None, *, horas_sin_dueno: float = 6.0) -> int:
    """Borra perfiles `deveyes_escena_*` cuyo proceso dueño ya murió (y mata los Edge que aún los usen).

    Cada sesión escribe su pid en `<perfil>/dueno.txt`; una carpeta sin ese archivo solo se borra si tiene más de
    `horas_sin_dueno` horas. Nunca toca perfiles de procesos vivos (otros agentes o renders en curso)."""
    try:
        import psutil
    except Exception:
        return 0
    raiz = raiz or tempfile.gettempdir()
    muertos = []
    for d in glob.glob(os.path.join(raiz, PREFIJO + "*")):
        try:
            with open(os.path.join(d, DUENO), encoding="utf-8") as fh:
                pid = int(fh.read().strip() or "0")
            if pid and psutil.pid_exists(pid):
                continue
        except (OSError, ValueError):
            try:
                if time.time() - os.path.getmtime(d) < horas_sin_dueno * 3600:
                    continue
            except OSError:
                continue
        muertos.append(d)
    if not muertos:
        return 0
    restos = []
    for d in muertos:
        shutil.rmtree(d, ignore_errors=True)
        if os.path.exists(d):
            restos.append(d)
    if restos:                                       # algún Edge huérfano aún los usa: se mata y se reintenta
        for p in psutil.process_iter(["pid", "name", "cmdline"]):
            try:
                cl = " ".join(p.info["cmdline"] or [])
                if (p.info["name"] or "").lower().startswith("msedge") and any(d in cl for d in restos):
                    p.kill()
            except Exception:
                pass
        time.sleep(0.5)
        for d in restos:
            shutil.rmtree(d, ignore_errors=True)
    return sum(1 for d in muertos if not os.path.exists(d))


_ARRANQUE = threading.Lock()


def _es_driver(pid: int) -> bool:
    import psutil
    try:
        return psutil.Process(pid).name().lower().startswith("node")
    except psutil.Error:
        return False


class Navegador:
    """Sesión de Playwright con 1..2 navegadores Edge (uno por página). Úsalo con `with`."""

    def __init__(self, *, gpu: str = "auto", permitir: list[str] | tuple = (), registro: list | None = None,
                 max_registro: int = 300):
        self.gpu = modo_gpu(gpu)
        self.permitir = tuple(permitir)
        self.registro = registro if registro is not None else []
        self.max_registro = max_registro
        self.bloqueados: list[str] = []
        self._pw = None
        self._navs: list = []
        self._paginas: list = []
        self._procs: list[_ProcPs] = []
        self._pids_edge: set[int] = set()
        self._tmp = tempfile.mkdtemp(prefix=PREFIJO)
        with open(os.path.join(self._tmp, DUENO), "w", encoding="utf-8") as fh:
            fh.write(str(os.getpid()))

    # ---------------------------------------------------------------- ciclo de vida
    def __enter__(self):
        exe = buscar_navegador()
        if not exe:
            raise RuntimeError("no se encontró Edge ni Chrome (define DEVEYES_NAVEGADOR)")
        from playwright.sync_api import sync_playwright
        from videostudio.engine import procesos
        procesos.comprobar()
        self._exe = exe
        try:
            barrer_huerfanos()
        except Exception:
            pass
        # Un arranque a la vez: los procesos nuevos se reconocen por diferencia, y si dos hilos arrancan juntos (o un ffmpeg
        # nace en medio) cada quien se adueñaba de lo del otro y, al cerrar, lo mataba a media escena.
        with _ARRANQUE:
            antes = _hijos()
            self._pw = sync_playwright().start()
            nuevos = [pid for pid in _hijos() - antes if _es_driver(pid)]
        for pid in nuevos:                           # el driver (node) de Playwright: su árbol incluye los navegadores
            pr = _ProcPs(pid)
            self._procs.append(pr)
            try:
                procesos.registrar(pr)
            except procesos.Cancelado:
                self.__exit__(None, None, None)
                raise
        return self

    def __exit__(self, *exc):
        # Cerrar «con educación» (browser.close) tardó 24 s en la PC cargada y `taskkill /T` 3.4 s. Aquí: se mata al
        # driver y a los Edge con TerminateProcess (psutil, instantáneo), y la espera de los rezagados + el borrado
        # del perfil (carpeta nuestra) van en un hilo aparte; al salir del intérprete `atexit` los termina.
        from videostudio.engine import procesos
        pids = set(self._pids_edge) | {pr.pid for pr in self._procs}
        _matar(pids)
        try:
            if self._pw is not None:
                self._pw.stop()
        except Exception:
            pass
        for pr in self._procs:
            procesos.quitar(pr)
        self._navs, self._paginas, self._procs, self._pw = [], [], [], None
        _limpieza_diferida(self._tmp, pids)
        return False

    # ---------------------------------------------------------------- páginas
    def anotar(self, tipo: str, msg: str):
        if len(self.registro) < self.max_registro:
            self.registro.append(f"[{tipo}] {str(msg)[:600]}")

    def _consola(self, m):
        if m.type in ("error", "warning") and "GPU stall due to ReadPixels" not in m.text:
            self.anotar(f"consola:{m.type}", m.text)

    def _ruta(self, route):
        url = route.request.url
        if url.startswith(self.permitir):
            return route.continue_()
        if len(self.bloqueados) < 100:
            self.bloqueados.append(url[:300])
        self.anotar("bloqueado", f"{route.request.method} {url[:300]}")
        return route.abort("blockedbyclient")

    def pagina(self, ancho: int, alto: int, *, escala_dispositivo: float = 1.0, excluir_de_ruta: str | None = None):
        """Navegador nuevo (proceso propio) con una página con la red bloqueada fuera de `permitir`.

        `excluir_de_ruta`: prefijo de URL que no sube a Python (los POST de cuadros van directo al servidor local, que
        valida su token y su tamaño); todo lo demás lo revisa `_ruta`."""
        from videostudio.engine import procesos
        procesos.comprobar()
        perfil = os.path.join(self._tmp, f"perfil_{len(self._navs)}")
        ctx = self._pw.chromium.launch_persistent_context(
            perfil, executable_path=self._exe, headless=True, args=flags(self.gpu), timeout=60000,
            downloads_path=os.path.join(self._tmp, "descargas"), accept_downloads=False,
            viewport={"width": int(ancho), "height": int(alto)}, device_scale_factor=escala_dispositivo,
            service_workers="block", java_script_enabled=True, bypass_csp=False, locale="es-MX",
            timezone_id="America/Mexico_City", color_scheme="light")
        self._navs.append(ctx)
        self._pids_edge |= _descendientes([pr.pid for pr in self._procs])
        pg = ctx.pages[0] if ctx.pages else ctx.new_page()
        self._paginas.append(pg)
        pg.on("popup", lambda p: (self.anotar("bloqueado", "ventana emergente cerrada"), p.close()))
        patron = re.compile("^(?!" + re.escape(excluir_de_ruta) + ")") if excluir_de_ruta else "**/*"
        pg.route(patron, self._ruta)
        pg.on("console", self._consola)
        pg.on("pageerror", lambda e: self.anotar("error", str(e)))
        pg.on("requestfailed", lambda r: self.anotar("red", f"falló {r.method} {r.url[:200]}: {r.failure}"))
        pg.on("crash", lambda p: self.anotar("fatal", "la página se cayó (memoria o GPU)"))
        return pg

    def _vivo(self) -> bool:
        """¿Sigue corriendo el driver de Playwright? (si no se reconoció ninguno, se supone que sí)"""
        import psutil
        return not self._procs or any(psutil.pid_exists(pr.pid) for pr in self._procs)

    def esperar(self, listo, *, timeout: float, progreso=None, cada: float = 0.05, sin_avance: float | None = None,
                avance=None):
        """Bombea los eventos de Playwright hasta `listo()`; comprueba «Cancelar» y los topes de tiempo.

        `avance()` (opcional) devuelve un contador; si no cambia en `sin_avance` s, se aborta."""
        from videostudio.engine import procesos
        t0 = time.perf_counter()
        ultimo, t_ult = None, t0
        pg = self._paginas[0] if self._paginas else None
        while not listo():
            procesos.comprobar()
            if pg is not None:
                try:
                    pg.wait_for_timeout(cada * 1000)
                except Exception:
                    if pg.is_closed() or not self._vivo():
                        if listo():
                            break
                        raise RuntimeError("el navegador de la escena se cerró antes de terminar")
                    time.sleep(cada)
            else:
                time.sleep(cada)
            ahora = time.perf_counter()
            if progreso:
                progreso()
            if avance is not None:
                a = avance()
                if a != ultimo:
                    ultimo, t_ult = a, ahora
                elif sin_avance and ahora - t_ult > sin_avance:
                    raise TimeoutError(f"la escena dejó de avanzar ({sin_avance:.0f} s sin cuadros nuevos)")
            if ahora - t0 > timeout:
                raise TimeoutError(f"la escena tardó más de {timeout:.0f} s")
