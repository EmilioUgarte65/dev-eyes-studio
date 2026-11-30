# -*- coding: utf-8 -*-
"""Navegador headless para capturar programas: el Edge/Chrome DEL SISTEMA (`animacion.render.buscar_navegador`)
manejado con Playwright por CDP. No hace falta `playwright install`.

Cómo se lanza (y por qué):
- el proceso del navegador se abre con `engine.procesos.popen` (queda registrado en la tarea: «Cancelar» lo cierra)
  con `--remote-debugging-port=0` y un perfil limpio en `<proyecto>\\programa\\.nav` (el respaldo de /cancelar
  encuentra la carpeta del proyecto en su línea de comandos); Playwright se conecta con `connect_over_cdp`;
- si eso falla, `chromium.launch(executable_path=...)` (no queda registrado; se avisa en el log);
- cada contexto: vista de celular (390x844 @3x, táctil, agente de Android) o de escritorio (1440x900 @2x),
  sin service workers ni descargas, ventanas emergentes cerradas, diálogos descartados, y TODAS las peticiones
  pasan por la `Guardia` (nada de la API local, el puerto de depuración ni metadatos de nube).

    from videostudio.programa.navegador import Navegador
    with Navegador(perfil, guardia=g) as nav:
        ctx = nav.contexto("movil")
        pg = nav.pagina(ctx)
        pg.goto("https://ejemplo.com")
"""
from __future__ import annotations

import os
import shutil
import subprocess
import time

VISTAS = {
    "movil": {"ancho": 390, "alto": 844, "dsf": 3, "movil": True, "nombre": "celular"},
    "escritorio": {"ancho": 1440, "alto": 900, "dsf": 2, "movil": False, "nombre": "escritorio"},
}
FLAGS = ["--no-first-run", "--no-default-browser-check", "--disable-extensions", "--mute-audio", "--hide-scrollbars",
         "--force-color-profile=srgb", "--disable-sync", "--no-pings", "--disable-component-update",
         "--disable-default-apps", "--password-store=basic", "--disable-breakpad", "--disable-crash-reporter",
         "--disable-background-timer-throttling",
         "--disable-renderer-backgrounding", "--disable-backgrounding-occluded-windows",
         "--disable-features=Translate,msEdgeSidebarV2,EdgeCollections,msShowCopilot,CalculateNativeWinOcclusion,"
         "msEdgeShopping,msSmartScreenProtection,AutofillServerCommunication,MediaRouter",
         "--window-size=1440,900"]
# GPU (tecnica_teasers §3.1): sin --disable-gpu-sandbox, porque aquí la página es AJENA
FLAGS_GPU = ["--use-angle=d3d11", "--enable-gpu-rasterization", "--ignore-gpu-blocklist", "--force-high-performance-gpu"]
# antes de que corra la página: sin ventanas nuevas y azar con semilla (el recorrido sale igual cada vez)
INIT = """
(() => {
  try { window.open = () => null; } catch (e) {}
  if (window.__deveyesSemilla) return; window.__deveyesSemilla = true;
  let s = 20261109;
  Math.random = () => { s = (s + 0x6D2B79F5) >>> 0; let t = Math.imul(s ^ (s >>> 15), 1 | s);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
})();
"""
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class NavegadorError(RuntimeError):
    pass


def fijar_emulacion(page, cdp) -> dict:
    """Antes de capturar con una sesión CDP propia: vuelve a fijar en ESA sesión la emulación de la página (tamaño,
    densidad, celular). Medido el 9-nov-2026 (Edge 157): un `Page.captureScreenshot` desde otra sesión borra la
    emulación que puso Playwright (la página queda a densidad 1 y sin modo celular, y `set_viewport_size` no la
    regresa); fijada en la misma sesión, se conserva. Devuelve {ancho, alto, dsf, movil}."""
    vp = page.viewport_size or {}
    d = page.evaluate("() => ({dsf: devicePixelRatio, movil: /Mobile|Android/.test(navigator.userAgent)})") or {}
    em = {"ancho": int(vp.get("width") or 0), "alto": int(vp.get("height") or 0), "dsf": float(d.get("dsf") or 1),
          "movil": bool(d.get("movil"))}
    if em["ancho"] and em["alto"]:
        cdp.send("Emulation.setDeviceMetricsOverride", {"width": em["ancho"], "height": em["alto"],
                                                        "deviceScaleFactor": em["dsf"], "mobile": em["movil"],
                                                        "screenWidth": em["ancho"], "screenHeight": em["alto"]})
    return em


def sesion_cdp(page):
    """La sesión CDP propia de la página: UNA sola, con la emulación fijada (`fijar_emulacion`), que se queda abierta
    mientras viva la página. No se suelta (`detach`): al soltarla la página también pierde la emulación (medido: queda
    en 1416x808 a densidad 1 hasta la siguiente captura de Playwright)."""
    cdp = getattr(page, "_deveyes_cdp", None)
    if cdp is None:
        cdp = page.context.new_cdp_session(page)
        fijar_emulacion(page, cdp)
        try:
            page._deveyes_cdp = cdp
            page._deveyes_factor = _medir_factor(cdp)
        except (AttributeError, TypeError):
            pass
    return cdp


def _medir_factor(cdp) -> float:
    """Cuántos px salen por px CSS con `clip.scale` = 1. Con la emulación fijada sale la densidad (2 en escritorio,
    3 en celular: px = CSS × scale × densidad); sin ella salía 1. Se mide en vez de suponerlo."""
    import base64
    import struct
    try:
        r = cdp.send("Page.captureScreenshot", {"format": "png", "clip": {"x": 0, "y": 0, "width": 10, "height": 10,
                                                                          "scale": 1}})
        png = base64.b64decode(r["data"])
        return max(0.25, struct.unpack(">I", png[16:20])[0] / 10.0)
    except Exception:  # noqa: BLE001
        return 1.0


def factor_clip(page) -> float:
    """El factor medido por `sesion_cdp` (px de salida por px CSS con scale 1). Para sacar N px por px CSS se pide
    `clip.scale = N / factor_clip(page)`."""
    sesion_cdp(page)
    return float(getattr(page, "_deveyes_factor", 1.0) or 1.0)


def buscar() -> str | None:
    try:
        from videostudio.animacion.render import buscar_navegador
        return buscar_navegador()
    except Exception:  # noqa: BLE001  (sin el módulo de animación no hay navegador que usar)
        return None


def playwright_disponible() -> bool:
    try:
        import playwright.sync_api  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


def ua_movil(version: str) -> str:
    mayor = (version or "140").split(".")[0]
    return (f"Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/{mayor}.0.0.0 "
            "Mobile Safari/537.36")


def _matar(pid: int):
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=15,
                           creationflags=_NO_WINDOW)
        else:
            os.kill(pid, 9)
    except (OSError, subprocess.SubprocessError):
        pass


def _arbol(pid: int) -> list[int]:
    """Descendientes vivos de `pid` (psutil); [] si no hay psutil."""
    try:
        import psutil
        return [c.pid for c in psutil.Process(pid).children(recursive=True)]
    except Exception:  # noqa: BLE001
        return []


def _matar_psutil(pids) -> None:
    """TerminateProcess a cada pid sin esperar (solo procesos de ESTE navegador)."""
    try:
        import psutil
    except Exception:  # noqa: BLE001
        return
    for pid in set(pids or []):
        try:
            psutil.Process(pid).kill()
        except Exception:  # noqa: BLE001
            pass
    try:
        vivos = []
        for pid in set(pids or []):
            try:
                vivos.append(psutil.Process(pid))
            except Exception:  # noqa: BLE001
                pass
        psutil.wait_procs(vivos, timeout=3)
    except Exception:  # noqa: BLE001
        pass


def _usan_perfil(perfil: str) -> list[int]:
    """Procesos de navegador cuya línea de comando trae ESTE perfil (nunca toca otros navegadores)."""
    try:
        import psutil
    except Exception:  # noqa: BLE001
        return []
    clave = os.path.normcase(os.path.abspath(perfil))
    out = []
    for p in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            nombre = (p.info["name"] or "").lower()
            if not nombre.startswith(("msedge", "chrome")):
                continue
            cl = os.path.normcase(" ".join(p.info["cmdline"] or []))
            if clave in cl:
                out.append(p.info["pid"])
        except Exception:  # noqa: BLE001
            pass
    return out


class Navegador:
    def __init__(self, perfil: str, *, guardia, cancelar=None, log=None, timeout_s: float = 25.0,
                 gpu: bool = True, idioma: str = "es-MX", reloj: bool = True):
        self.perfil = perfil
        self.guardia = guardia
        self.cancelar = cancelar
        self.log = log or (lambda m: None)
        self.timeout_ms = int(max(5.0, timeout_s) * 1000)
        self.gpu = gpu
        self.idioma = idioma
        self.reloj = reloj
        self.exe = None
        self.proc = None
        self._pw = None
        self.browser = None
        self.registrado = False
        self.version = ""

    # ------------------------------------------------------------------ ciclo de vida
    def __enter__(self):
        self.abrir()
        return self

    def __exit__(self, *a):
        self.cerrar()

    def _comprobar(self):
        from videostudio.engine import procesos
        procesos.comprobar()
        if self.cancelar and self.cancelar():
            raise procesos.Cancelado()

    def abrir(self):
        self.exe = buscar()
        if not self.exe:
            raise NavegadorError("No encontré Edge ni Chrome en esta PC (o define DEVEYES_NAVEGADOR).")
        if not playwright_disponible():
            raise NavegadorError("Falta Playwright: python -m pip install -r requirements-captura.txt")
        from playwright.sync_api import sync_playwright
        shutil.rmtree(self.perfil, ignore_errors=True)
        os.makedirs(self.perfil, exist_ok=True)
        self._pw = sync_playwright().start()
        try:
            self._abrir_cdp()
        except Exception as e:  # noqa: BLE001  (respaldo: Playwright lanza el mismo ejecutable)
            from videostudio.engine import procesos
            if isinstance(e, procesos.Cancelado):
                self.cerrar()
                raise
            self.log(f"   CDP no respondió ({type(e).__name__}); lanzo el navegador con Playwright")
            self._cerrar_proceso()
            args = FLAGS + (FLAGS_GPU if self.gpu else [])
            self.browser = self._pw.chromium.launch(executable_path=self.exe, headless=True, args=args,
                                                    timeout=self.timeout_ms)
        self.version = self.browser.version
        self.log(f"   navegador {os.path.basename(self.exe)} {self.version}"
                 f"{' (registrado para Cancelar)' if self.registrado else ''}")

    def _abrir_cdp(self):
        from videostudio.engine import procesos
        args = [self.exe, "--headless=new", "--remote-debugging-port=0", "--remote-debugging-address=127.0.0.1",
                f"--user-data-dir={self.perfil}"] + FLAGS + (FLAGS_GPU if self.gpu else []) + ["about:blank"]
        self.proc = procesos.popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   creationflags=_NO_WINDOW)
        self.registrado = procesos.actual() is not None
        archivo = os.path.join(self.perfil, "DevToolsActivePort")
        t0 = time.perf_counter()
        puerto = None
        while time.perf_counter() - t0 < 20:
            self._comprobar()
            if self.proc.poll() is not None:
                raise NavegadorError("el navegador se cerró al arrancar")
            try:
                with open(archivo, encoding="utf-8") as fh:
                    linea = fh.readline().strip()
                if linea.isdigit():
                    puerto = int(linea)
                    break
            except OSError:
                pass
            time.sleep(0.05)
        if not puerto:
            raise NavegadorError("el navegador no abrió su puerto de control")
        self.guardia.agregar_puerto(puerto)      # la página no puede hablarle al navegador
        self.browser = self._pw.chromium.connect_over_cdp(f"http://127.0.0.1:{puerto}", timeout=self.timeout_ms)

    def _cerrar_proceso(self):
        if self.proc is None:
            return
        # como el motor de escenas (escenas/navegador.py): el árbol se junta ANTES de matar (al morir el padre los
        # hijos pierden la relación) y se mata con TerminateProcess (psutil, ~0.5 s); taskkill /T queda de respaldo
        hijos = _arbol(self.proc.pid)
        _matar_psutil([self.proc.pid] + hijos)
        _matar(self.proc.pid)
        try:
            self.proc.wait(5)
        except Exception:  # noqa: BLE001
            pass
        try:
            from videostudio.engine import procesos
            procesos.quitar(self.proc)
        except Exception:  # noqa: BLE001
            pass
        self.proc = None

    def cerrar(self):
        try:
            if self.browser is not None:
                self.browser.close()
        except Exception:  # noqa: BLE001  (ya cerrado o cancelado: igual se mata el proceso abajo)
            pass
        self.browser = None
        try:
            if self._pw is not None:
                self._pw.stop()
        except Exception:  # noqa: BLE001
            pass
        self._pw = None
        self._cerrar_proceso()
        fin = time.time() + 20.0
        while True:                 # el navegador suelta sus archivos un momento después de morir
            shutil.rmtree(self.perfil, ignore_errors=True)
            if not os.path.exists(self.perfil):
                break
            # algún proceso de Edge que no era hijo directo (crashpad, utilidades) aún usa el perfil: se mata
            _matar_psutil(_usan_perfil(self.perfil))
            if time.time() > fin:
                self.log("   no pude borrar el perfil temporal del navegador (se borra en la próxima captura)")
                break
            time.sleep(0.25)

    # ------------------------------------------------------------------ contextos y páginas
    def _ruta(self, route):
        try:
            url = route.request.url
            motivo = self.guardia.motivo(url)
            if motivo:
                self.guardia.anotar(url, motivo)
                route.abort("blockedbyclient")
            else:
                route.continue_()
        except Exception:  # noqa: BLE001  (página cerrada a media petición: nada que hacer)
            pass

    def _ruta_ws(self, ws):
        try:
            motivo = self.guardia.motivo(ws.url)
            if motivo:
                self.guardia.anotar(ws.url, motivo)
                ws.close()
            else:
                ws.connect_to_server()
        except Exception:  # noqa: BLE001
            pass

    def contexto(self, vista: str, dsf: float | None = None):
        v = VISTAS[vista]
        kw = dict(viewport={"width": v["ancho"], "height": v["alto"]}, device_scale_factor=dsf or v["dsf"],
                  is_mobile=v["movil"], has_touch=v["movil"], locale=self.idioma,
                  timezone_id="America/Mexico_City", service_workers="block", accept_downloads=False,
                  color_scheme="light")
        if v["movil"]:
            kw["user_agent"] = ua_movil(self.version)
        ctx = self.browser.new_context(**kw)
        ctx.set_default_timeout(self.timeout_ms)
        ctx.set_default_navigation_timeout(self.timeout_ms)
        ctx.route("**/*", self._ruta)
        if hasattr(ctx, "route_web_socket"):
            try:
                ctx.route_web_socket("**/*", self._ruta_ws)
            except Exception:  # noqa: BLE001  (versión de Playwright sin websockets interceptables)
                pass
        ctx.add_init_script(INIT)

        def _emergente(p):
            try:
                if p.opener() is not None:
                    p.close()
            except Exception:  # noqa: BLE001
                pass
        ctx.on("page", _emergente)
        return ctx

    def pagina(self, ctx):
        pg = ctx.new_page()

        def _dialogo(d):
            try:
                d.dismiss()
            except Exception:  # noqa: BLE001
                pass
        pg.on("dialog", _dialogo)
        if self.reloj:
            try:
                pg.clock.install()      # el tiempo corre normal hasta que el recorrido lo pausa
            except Exception as e:  # noqa: BLE001  (sin reloj falso el recorrido va en tiempo real)
                self.log(f"   sin reloj falso ({type(e).__name__})")
        return pg
