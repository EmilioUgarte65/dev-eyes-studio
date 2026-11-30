# -*- coding: utf-8 -*-
"""Render de un elemento `html` del Taller a una capa `deveyes-capa/1` (FFV1 `bgra` alfa recto + manifiesto).

Flujo: chequeo estático → huella (¿ya está en caché?) → servidor local (127.0.0.1, puerto 8771 o uno libre) →
Edge headless (Playwright, perfil temporal, red bloqueada) → la página dibuja cada cuadro a supermuestreo, lo baja
premultiplicado en un shader, promedia subcuadros si `rapidos(t) > 0` y lo sube en binario → ffmpeg FFV1 → manifiesto.
En modo `dom` (el elemento mueve DOM/CSS/SVG) Python captura la pantalla por CDP y hace la bajada en numpy.

    from videostudio.escenas.motor import render, eventos
    man = render("assets/plugins/de.texto_slam/1.0.0", {"texto": "HOLA"}, W=1080, H=1920, fps=30, dur=2.2,
                 salida="cache/escenas/slam")
    man["archivo"], man["n"], man["cajas"], man["eventos"], man["medidas"]["cuadros_s"]
"""
from __future__ import annotations

import base64
import hashlib
import json
import math
import os
import re
import shutil
import threading
import time

from . import EscenaError, FORMATO_CAPA
from . import capa as C
from . import seguridad

VERSION_MOTOR = "s1-1.0"
MAX_SUPERMUESTREO = 4
OBTURADOR = 0.8              # fracción de cuadro del desenfoque de movimiento (como capas_v2.py de la entrevista)
MAX_SUBCUADROS = 8
EN_VUELO = 3                 # POSTs de cuadros simultáneos por página
TIPOS_RECURSO = ("imagen", "fuentes")
EXT_RECURSO = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".ttf", ".otf", ".woff", ".woff2", ".glb", ".gltf",
               ".bin", ".ktx2", ".hdr", ".json", ".txt"}
_RE_DOM = re.compile(r"""\bmodo\s*:\s*['"]dom['"]""")
_WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")


# ---------------------------------------------------------------- utilidades
def _leer_manifest(carpeta: str) -> dict:
    try:
        with open(os.path.join(carpeta, "manifest.json"), encoding="utf-8") as fh:
            m = json.load(fh)
        return m if isinstance(m, dict) else {}
    except (OSError, ValueError):
        return {}


def _id_url(carpeta: str, man: dict) -> str:
    base = man.get("id") or os.path.basename(os.path.normpath(carpeta)) or "elemento"
    s = re.sub(r"[^a-z0-9._-]", "_", str(base).lower())[:64].strip("._-")
    return s or "elemento"


def _params(man: dict, params: dict | None) -> dict:
    """Parámetros con los defectos del manifest debajo (los del plan mandan). Solo datos JSON."""
    out = {}
    for p in man.get("parametros", []) or []:
        if isinstance(p, dict) and isinstance(p.get("id"), str) and "defecto" in p:
            out[p["id"]] = p["defecto"]
    for k, v in (params or {}).items():
        if isinstance(k, str) and not k.startswith("_"):
            out[k] = v
    try:
        return json.loads(json.dumps(out, ensure_ascii=False, default=str))
    except (TypeError, ValueError) as ex:
        raise EscenaError(f"parámetros no serializables: {ex}")


def _sha_archivo(p: str) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _archivos(carpeta: str) -> list[str]:
    out = []
    for dirpath, dirnames, files in os.walk(carpeta):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith((".", "__")))
        for f in sorted(files):
            if not f.startswith((".", "__")):
                out.append(os.path.relpath(os.path.join(dirpath, f), carpeta).replace("\\", "/"))
    return out


def _huella_elemento(carpeta: str) -> list:
    return [[rel, _sha_archivo(os.path.join(carpeta, rel))] for rel in _archivos(carpeta)
            if os.path.splitext(rel)[1].lower() not in (".mp4", ".webm")]   # preview.mp4 no cambia el dibujo


def _huella_motor() -> str:
    h = hashlib.sha256(VERSION_MOTOR.encode())
    for f in sorted(os.listdir(_WEB)):
        h.update(f.encode())
        h.update(_sha_archivo(os.path.join(_WEB, f)).encode())
    return h.hexdigest()


def _recursos(carpeta: str, man: dict, params: dict, recursos: dict | None, base_dir: str | None):
    """-> (servidos {nombre: ruta}, urls {nombre: url | [urls]}) para parámetros `imagen`/`fuentes` y `recursos`."""
    servidos, urls = {}, {}

    def ruta_de(v: str) -> str | None:
        if not isinstance(v, str) or not v.strip():
            return None
        p = v if os.path.isabs(v) else os.path.join(base_dir or os.getcwd(), v)
        p = os.path.realpath(p)
        if os.path.splitext(p)[1].lower() not in EXT_RECURSO or not os.path.isfile(p):
            raise EscenaError(f"recurso no encontrado o de tipo no permitido: {v}")
        return p

    tipos = {p.get("id"): p.get("tipo") for p in man.get("parametros", []) or [] if isinstance(p, dict)}
    pedidos = {k: v for k, v in params.items() if tipos.get(k) in TIPOS_RECURSO and v}
    pedidos.update(recursos or {})
    for nombre, v in pedidos.items():
        nombre = re.sub(r"[^A-Za-z0-9_.-]", "_", str(nombre))[:64]
        if isinstance(v, (list, tuple)):
            lista = []
            for i, x in enumerate(v[:50]):
                p = ruta_de(x)
                if p:
                    servidos[f"{nombre}~{i}"] = p
                    lista.append(f"__recursos/{nombre}~{i}")
            urls[nombre] = lista
        else:
            p = ruta_de(v)
            if p:
                servidos[nombre] = p
                urls[nombre] = f"__recursos/{nombre}"
    return servidos, urls


def _medidas_css(W: int, H: int) -> tuple[int, int]:
    """Tamaño CSS de la página: lado corto = 1080 px (los px del autor son siempre «px@1080»)."""
    k = 1080.0 / min(W, H)
    return int(round(W * k)), int(round(H * k))


def _modo_declarado(carpeta: str, man: dict, archivo: str) -> str:
    if man.get("modo") in ("dom", "lienzo"):
        return man["modo"]
    try:
        with open(os.path.join(carpeta, archivo), encoding="utf-8") as fh:
            return "dom" if _RE_DOM.search(seguridad._sin_comentarios_js(fh.read())) else "lienzo"
    except OSError:
        return "lienzo"


def _json_en_html(d) -> str:
    return (json.dumps(d, ensure_ascii=False, separators=(",", ":"))
            .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))


def _pagina(ses, cfg: dict, k: int, fragmento: str) -> str:
    vw, vh = cfg["vw"], cfg["vh"]
    c = dict(cfg, w=k, cuadros=cfg["tramos"][k])
    c.pop("tramos", None)
    return ("<!doctype html><html lang=\"es\"><head><meta charset=\"utf-8\"><title>escena</title>"
            f"<script type=\"importmap\">{seguridad.IMPORTMAP}</script>"
            f"<style>html,body{{margin:0;padding:0;background:transparent;overflow:hidden;width:{vw}px;height:{vh}px}}"
            f"#deveyes-escena{{position:absolute;left:0;top:0;width:{vw}px;height:{vh}px;overflow:hidden}}"
            f"#deveyes-escena>canvas.deveyes-capa{{position:absolute;left:0;top:0;width:{vw}px;height:{vh}px}}</style>"
            f"</head><body><div id=\"deveyes-escena\">{fragmento}</div>"
            f"<script type=\"application/json\" id=\"deveyes-cfg\">{_json_en_html(c)}</script>"
            f"<script type=\"module\" src=\"{ses.prefijo}__motor/motor.js\"></script></body></html>")


def _rutas_salida(salida: str) -> tuple[str, str, str]:
    """(carpeta, archivo .mkv, ruta del manifiesto)."""
    if salida.lower().endswith(".mkv"):
        d = os.path.dirname(os.path.abspath(salida))
        a = os.path.basename(salida)
        return d, a, os.path.join(d, os.path.splitext(a)[0] + ".json")
    d = os.path.abspath(salida)
    return d, "capa.mkv", os.path.join(d, "capa.json")


def _trabajadores(n: int, pedido: int | None, modo: str) -> int:
    if modo == "dom":
        return 1
    if pedido is None:
        env = os.environ.get("DEVEYES_ESCENAS_JOBS", "").strip()
        # medido (docs/escenas.md): arrancar Edge cuesta ~1.5 s; dos navegadores convienen desde ~8 s de escena
        pedido = int(env) if env.isdigit() else (1 if n < 240 else 2)
    return max(1, min(int(pedido), 2, n))


def _percentil(xs: list[float], p: float) -> float:
    if not xs:
        return 0.0
    s = sorted(xs)
    return float(s[min(len(s) - 1, int(round(p * (len(s) - 1))))])


def _unicos(xs: list[str], tope: int = 300) -> list[str]:
    vistos, out = set(), []
    for x in xs:
        if x not in vistos:
            vistos.add(x)
            out.append(x)
            if len(out) >= tope:
                break
    return out


# ---------------------------------------------------------------- bajada premultiplicada en numpy (modo dom)
def _bajar_premult(bgra, W: int, H: int):
    """BGRA recto uint8 (supermuestreado) -> lista [B,G,R,A] float32 premultiplicados en 0..255 a W×H (caja exacta)."""
    import cv2
    import numpy as np
    b, g, r, a = cv2.split(bgra)
    af = a.astype(np.float32) * (1.0 / 255.0)
    canales = [cv2.multiply(c.astype(np.float32), af) for c in (b, g, r)] + [a.astype(np.float32)]
    if bgra.shape[1] == W and bgra.shape[0] == H:
        return canales
    return [cv2.resize(c, (W, H), interpolation=cv2.INTER_AREA) for c in canales]


def _a_recto_bgra(pm) -> bytes:
    """[B,G,R,A] premultiplicados 0..255 -> bytes BGRA recto (con el alfa ya cuantizado, como el shader)."""
    import cv2
    import numpy as np
    aq = np.clip(np.floor(pm[3] + 0.5), 0, 255)
    inv = np.where(aq > 0, 255.0 / np.maximum(aq, 1.0), 0.0).astype(np.float32)
    out = [np.clip(np.floor(c * inv + 0.5), 0, 255).astype(np.uint8) for c in pm[:3]] + [aq.astype(np.uint8)]
    return cv2.merge(out).tobytes()


def _captura(cdp, W2: int, H2: int):
    import cv2
    import numpy as np
    r = cdp.send("Page.captureScreenshot", {"format": "png", "optimizeForSpeed": True, "fromSurface": True,
                                            "captureBeyondViewport": False})
    im = cv2.imdecode(np.frombuffer(base64.b64decode(r["data"]), np.uint8), cv2.IMREAD_UNCHANGED)
    if im is None:
        raise EscenaError("no se pudo decodificar la captura del navegador")
    if im.ndim == 2 or im.shape[2] == 3:
        im = cv2.cvtColor(im, cv2.COLOR_GRAY2BGRA if im.ndim == 2 else cv2.COLOR_BGR2BGRA)
    if im.shape[1] != W2 or im.shape[0] != H2:
        im = cv2.resize(im, (W2, H2), interpolation=cv2.INTER_AREA)
    return im


# ---------------------------------------------------------------- sesión de render
class _Render:
    def __init__(self, carpeta, params, *, W, H, fps, dur, desde, hasta, salida, supermuestreo, trabajadores,
                 progreso, semilla, vista_previa, recursos, base_dir, gpu, desenfoque, obturador, max_subcuadros,
                 timeout, puerto, modo, solo_eventos=False):
        self.carpeta = os.path.abspath(carpeta)
        self.man_el = _leer_manifest(self.carpeta)
        self.archivo = seguridad.archivo_codigo(self.carpeta)
        self.W, self.H = int(W), int(H)
        if self.W < 2 or self.H < 2 or self.W > 8192 or self.H > 8192:
            raise EscenaError(f"medidas inválidas {W}×{H}")
        self.fps = float(fps)
        self.dur = float(dur)
        self.desde = float(desde or 0.0)
        self.hasta = float(self.dur if hasta is None else hasta)
        if self.fps <= 0 or self.dur <= 0 or not (0 <= self.desde < self.hasta <= self.dur + 1e-9):
            raise EscenaError(f"tiempos inválidos: fps={fps}, dur={dur}, desde={desde}, hasta={hasta}")
        ss = 1 if vista_previa else int(supermuestreo or 1)
        self.ss = max(1, min(MAX_SUPERMUESTREO, ss))
        self.desenfoque = bool(desenfoque) and not vista_previa
        self.obturador = float(obturador)
        self.max_sub = max(2, min(16, int(max_subcuadros)))
        self.semilla = int(semilla) & 0x7FFFFFFF
        self.vista_previa = bool(vista_previa)
        self.gpu = gpu
        self.puerto = puerto
        self.progreso = progreso
        self.solo_eventos = solo_eventos
        self.params = _params(self.man_el, params)
        self.servidos, self.urls_recursos = _recursos(self.carpeta, self.man_el, self.params, recursos, base_dir)
        self.id = _id_url(self.carpeta, self.man_el)
        self.modo = modo if modo in ("dom", "lienzo") else _modo_declarado(self.carpeta, self.man_el, self.archivo)
        self.n = 1 if solo_eventos else max(1, int(math.ceil((self.hasta - self.desde) * self.fps - 1e-6)))
        self.cuadros = list(range(self.n))
        self.nt = 1 if solo_eventos else _trabajadores(self.n, trabajadores, self.modo)
        tam = math.ceil(self.n / self.nt)
        self.tramos = [self.cuadros[k * tam:(k + 1) * tam] for k in range(self.nt)]
        self.timeout = float(timeout) if timeout else 120.0 + self.n * 2.0
        self.salida = salida
        self.comprimir = os.environ.get("DEVEYES_ESCENAS_COMPRIMIR", "1") != "0"
        # estado
        self.listos: dict[int, dict] = {}
        self.fines: dict[int, dict] = {}
        self.fatal: str | None = None
        self.cods: list[C.Codificador] = []
        self.evento = threading.Event()
        self.lock = threading.Lock()

    # -- huella: todo lo que define los píxeles y los datos de la capa
    def huella(self) -> str:
        datos = [FORMATO_CAPA, _huella_motor(), _huella_elemento(self.carpeta), self.params,
                 sorted([k, _sha_archivo(p)] for k, p in self.servidos.items()), self.W, self.H, self.fps,
                 round(self.dur, 6), round(self.desde, 6), round(self.hasta, 6), self.ss, self.desenfoque,
                 self.obturador, self.max_sub, self.semilla, self.vista_previa, self.modo]
        s = json.dumps(datos, sort_keys=True, ensure_ascii=False, default=str)
        return hashlib.sha256(s.encode("utf-8")).hexdigest()

    def _cfg(self, ses) -> dict:
        vw, vh = _medidas_css(self.W, self.H)
        recursos = {rel: ses.prefijo + rel for rel in _archivos(self.carpeta)
                    if os.path.splitext(rel)[1].lower() in EXT_RECURSO}
        for k, v in self.urls_recursos.items():
            recursos[k] = [ses.prefijo + x for x in v] if isinstance(v, list) else ses.prefijo + v
        return {"W": self.W, "H": self.H, "fps": self.fps, "dur": self.dur, "desde": self.desde,
                "supermuestreo": self.ss, "desenfoque": self.desenfoque, "obturador": self.obturador,
                "max_subcuadros": self.max_sub, "semilla": self.semilla, "params": self.params, "recursos": recursos,
                "url_escena": ses.prefijo + self.archivo, "salida_url": ses.salida, "modo": self.modo, "vw": vw,
                "vh": vh, "vista_previa": self.vista_previa, "solo_eventos": self.solo_eventos, "en_vuelo": EN_VUELO,
                "comprimir": self.comprimir, "tramos": self.tramos}

    def _fragmento(self) -> str:
        p = os.path.join(self.carpeta, seguridad.ARCHIVO_HTML)
        if not os.path.isfile(p):
            return ""
        with open(p, encoding="utf-8") as fh:
            return seguridad.fragmento_html(fh.read())

    # -- callbacks del servidor (hilos del servidor)
    def _al_cuadro(self, k: int, n: int, datos: bytes):
        if not (0 <= k < len(self.cods)):
            raise ValueError("trabajador desconocido")
        self.cods[k].escribir(n, datos)

    def _al_mensaje(self, tipo: str, k: int, d: dict):
        with self.lock:
            if d.get("fatal") and not self.fatal:
                self.fatal = str(d["fatal"])[:4000]
                self.registro_pagina = d.get("registro") or []
            if tipo == "listo":
                self.listos[k] = d
            elif tipo == "fin":
                self.fines[k] = d
        self.evento.set()

    def reiniciar(self, *, gpu: str):
        """Deja la sesión lista para correr de nuevo (otro modo de GPU)."""
        self.gpu = gpu
        self.listos, self.fines, self.fatal, self.cods = {}, {}, None, []
        self.evento.clear()

    def _msg_fatal(self, registro: list[str]) -> str:
        lineas = [str(x) for x in (self.registro_pagina or [])][-6:] + registro[-4:]
        sep = chr(10)
        return "error en la escena: " + (self.fatal or "?") + (sep + "registro:" + sep + sep.join(lineas) if lineas else "")

    def _avance(self) -> int:
        return sum(c.escritos for c in self.cods) + len(self.listos) + len(self.fines)

    def _progreso(self):
        if self.progreso and self.n:
            try:
                self.progreso(min(1.0, sum(c.escritos for c in self.cods) / self.n))
            except Exception:
                pass

    # -- ejecución
    def correr(self, rutas_tmp: list[str] | None) -> dict:
        from .navegador import Navegador, disponible
        from .servidor import Servidor, Sesion
        if not disponible():
            raise EscenaError("no hay navegador para las escenas: instala Microsoft Edge (o define DEVEYES_NAVEGADOR) "
                              "y Playwright")
        self.registro_pagina = []
        ses = Sesion(id_url=self.id, carpeta=self.carpeta, pagina_de=None, recursos=self.servidos,
                     al_cuadro=self._al_cuadro, al_mensaje=self._al_mensaje, ancho=self.W, alto=self.H)
        cfg = self._cfg(ses)
        fragmento = self._fragmento()
        ses.pagina_de = lambda k, puerto: _pagina(ses, cfg, k, fragmento)
        srv = Servidor(ses, self.puerto).iniciar()
        registro: list[str] = []
        t0 = time.perf_counter()
        ok = False
        try:
            if rutas_tmp:
                for k, tramo in enumerate(self.tramos):
                    self.cods.append(C.Codificador(rutas_tmp[k], self.W, self.H, self.fps, tramo))
            permitir = [srv.base + ses.prefijo, srv.base + "/vendor/three/"]
            with Navegador(gpu=self.gpu, permitir=permitir, registro=registro) as nav:
                vw, vh = cfg["vw"], cfg["vh"]
                dsf = self.W * self.ss / vw
                paginas = []
                for k in range(self.nt):
                    pg = nav.pagina(vw, vh, escala_dispositivo=dsf, excluir_de_ruta=srv.base + ses.salida)
                    pg.goto(f"{srv.base}{ses.prefijo}__motor/pagina.html?w={k}", wait_until="commit", timeout=60000)
                    paginas.append(pg)
                # 1) carga: todos «listo» (dom) o «fin» (lienzo / eventos) o avanzando
                nav.esperar(lambda: bool(self.fatal) or all(k in self.fines or k in self.listos
                                                            for k in range(self.nt)),
                            timeout=self.timeout, progreso=self._progreso, sin_avance=90.0, avance=self._avance)
                if self.fatal:
                    raise EscenaError(self._msg_fatal(registro))
                # 2) modo dom: Python maneja los cuadros de cada página que dijo «listo»
                for k in sorted(self.listos):
                    self._correr_dom(nav, paginas[k], k)
                    if self.fatal:
                        raise EscenaError(self._msg_fatal(registro))
                bloqueados = list(nav.bloqueados)
            for c in self.cods:
                c.cerrar(ok=True)
            ok = True
        except TimeoutError as ex:
            raise EscenaError(f"{ex} ({self._avance()} pasos; registro: {'; '.join(registro[-5:])})")
        finally:
            if not ok:
                for c in self.cods:
                    try:
                        c.cerrar(ok=False)
                    except Exception:
                        pass
            srv.cerrar()
        seg = time.perf_counter() - t0
        fin = {}
        for k in sorted(set(self.fines) | set(self.listos)):
            fin.setdefault("eventos", (self.fines.get(k) or self.listos.get(k) or {}).get("eventos"))
        regs = []
        cajas, ms = {}, []
        gl = None
        carga = bucle = 0.0
        for d in list(self.listos.values()) + list(self.fines.values()):
            bucle = max(bucle, float(d.get("ms_total") or 0) / 1000)
            regs += d.get("registro") or []
            for n, cs in (d.get("cajas") or {}).items():
                cajas[int(n)] = cs
            ms += [float(x) for x in d.get("ms_cuadro") or [] if isinstance(x, (int, float))]
            gl = gl or d.get("gl")
            carga = max(carga, float(d.get("ms_carga") or 0) / 1000)
        return {"eventos_crudos": fin.get("eventos") or [], "cajas_por_cuadro": cajas, "ms": ms, "gl": gl,
                "carga_s": carga, "segundos": seg, "bucle_s": bucle,
                "registro": _unicos([str(x) for x in regs] + registro + [f"[rechazado] {r}" for r in ses.rechazados]),
                "bloqueados": _unicos(bloqueados + ses.rechazados, 100)}

    def _correr_dom(self, nav, pg, k: int):
        from videostudio.engine import procesos
        cdp = pg.context.new_cdp_session(pg)
        cdp.send("Emulation.setDefaultBackgroundColorOverride", {"color": {"r": 0, "g": 0, "b": 0, "a": 0}})
        W2, H2 = self.W * self.ss, self.H * self.ss
        ms = []
        for n in self.tramos[k]:
            procesos.comprobar()
            ti = time.perf_counter()
            t = self.desde + n / self.fps
            subs = pg.evaluate("([n, t]) => __deveyes.cuadroDom(n, t)", [n, t])   # cajas + subcuadros + 1.er dibujo
            acc = None
            for i, ts in enumerate(subs):
                if i:
                    pg.evaluate("(t) => __deveyes.dom(t)", ts)
                pm = _bajar_premult(_captura(cdp, W2, H2), self.W, self.H)
                acc = pm if acc is None else [a + b for a, b in zip(acc, pm)]
            if len(subs) > 1:
                acc = [a * (1.0 / len(subs)) for a in acc]
            self.cods[k].escribir(n, _a_recto_bgra(acc))
            ms.append((time.perf_counter() - ti) * 1000)
            self._progreso()
        cierre = pg.evaluate("() => __deveyes.cierre()") or {}
        d = self.listos[k]
        d["cajas"] = cierre.get("cajas") or {}
        d["registro"] = (d.get("registro") or []) + (cierre.get("registro") or [])
        d["ms_cuadro"] = ms
        d["ms_total"] = sum(ms)
        try:
            cdp.detach()
        except Exception:
            pass


# ---------------------------------------------------------------- API pública
def render(carpeta: str, params: dict | None, *, W: int, H: int, fps: float, dur: float, desde: float = 0.0,
           salida: str, supermuestreo: int = 2, trabajadores: int | None = None, progreso=None,
           hasta: float | None = None, semilla: int = 0, vista_previa: bool = False, recursos: dict | None = None,
           base_dir: str | None = None, gpu: str = "auto", desenfoque: bool = True, obturador: float = OBTURADOR,
           max_subcuadros: int = MAX_SUBCUADROS, timeout: float | None = None, cache: bool = True,
           puerto: int | None = None, modo: str | None = None) -> dict:
    """Elemento `html` -> capa `deveyes-capa/1`. Devuelve el manifiesto (con `ruta` absoluta al .mkv).

    Ventana: cuadros n = 0..N-1 en t = desde + n/fps (t local del elemento), N = ceil((hasta - desde)·fps),
    `hasta` = `dur` si no se da; el elemento siempre ve `ctx.dur = dur` completo."""
    errs = seguridad.validar_elemento(carpeta)
    if errs:
        raise EscenaError("el elemento no pasa el chequeo de seguridad:\n" + "\n".join(errs[:20]))
    r = _Render(carpeta, params, W=W, H=H, fps=fps, dur=dur, desde=desde, hasta=hasta, salida=salida,
                supermuestreo=supermuestreo, trabajadores=trabajadores, progreso=progreso, semilla=semilla,
                vista_previa=vista_previa, recursos=recursos, base_dir=base_dir, gpu=gpu, desenfoque=desenfoque,
                obturador=obturador, max_subcuadros=max_subcuadros, timeout=timeout, puerto=puerto, modo=modo)
    carpeta_sal, archivo, ruta_man = _rutas_salida(salida)
    huella = r.huella()
    final = os.path.join(carpeta_sal, archivo)
    if cache and os.path.isfile(ruta_man) and os.path.isfile(final):
        try:
            man = C.cargar(ruta_man)
            if man.get("huella") == huella and os.path.getsize(final) > 0:
                man["ruta"] = final
                man["reusado"] = True
                return man
        except (OSError, ValueError):
            pass
    os.makedirs(carpeta_sal, exist_ok=True)
    pid = os.getpid()
    tmps = [os.path.join(carpeta_sal, f"{archivo}.tmp{pid}_{k}.mkv") for k in range(r.nt)]
    unido = os.path.join(carpeta_sal, f"{archivo}.tmp{pid}.mkv")
    try:
        try:
            res = r.correr(tmps)
        except EscenaError as ex:
            # «auto» sin GPU usable (PC sin tarjeta, controlador roto, escritorio remoto): otra vez por SwiftShader
            if str(gpu or "auto").lower() != "auto" or _modo_gpu_txt(r.gpu) != "gpu" or "WebGL" not in str(ex):
                raise
            r.reiniciar(gpu="swiftshader")
            res = r.correr(tmps)
        C.unir(tmps, unido)
        os.replace(unido, final)
    finally:
        for p in tmps + [unido]:
            try:
                os.remove(p)
            except OSError:
                pass
    tam = os.path.getsize(final)
    seg = res["segundos"]
    ms = res["ms"]
    man = {
        "formato": FORMATO_CAPA, "id": r.man_el.get("id") or r.id, "version": r.man_el.get("version"),
        "archivo": archivo, "codec": "ffv1", "pix_fmt": "bgra", "alfa": "recto", "W": r.W, "H": r.H, "fps": r.fps,
        "n": r.n, "t0": r.desde, "dur": round(r.hasta - r.desde, 6), "dur_elemento": r.dur,
        "cajas": C.cajas_rle(res["cajas_por_cuadro"], r.cuadros),
        "eventos": C.limpiar_eventos(res["eventos_crudos"], r.dur),
        "huella": huella, "modo": r.modo, "supermuestreo": r.ss, "desenfoque": r.desenfoque, "semilla": r.semilla,
        "gpu": {"modo": _modo_gpu_txt(r.gpu), "renderer": (res["gl"] or {}).get("renderer")},
        "medidas": {"segundos": round(seg, 3), "cuadros_s": round(r.n / seg, 2) if seg else None,
                    "cuadros_s_bucle": round(r.n / res["bucle_s"], 2) if res["bucle_s"] else None,
                    "carga_s": round(res["carga_s"], 3), "ms_cuadro_p50": round(_percentil(ms, 0.5), 2),
                    "ms_cuadro_p95": round(_percentil(ms, 0.95), 2), "mb": round(tam / 1e6, 3),
                    "mb_s": round(tam / 1e6 / max(1e-9, r.n / r.fps), 3), "trabajadores": r.nt},
        "registro": res["registro"], "bloqueados": res["bloqueados"], "version_motor": VERSION_MOTOR,
    }
    C.guardar(man, ruta_man)
    man["ruta"] = final
    return man


def _modo_gpu_txt(gpu) -> str:
    from .navegador import modo_gpu
    return modo_gpu(gpu)


def eventos(carpeta: str, params: dict | None, *, W: int, H: int, dur: float, fps: float = 30.0,
            semilla: int = 0, recursos: dict | None = None, base_dir: str | None = None, gpu: str = "auto",
            puerto: int | None = None, cache_dir: str | None = None, registro: list | None = None) -> list[dict]:
    """`eventos()` del elemento ([{t, tipo, fuerza, caja?}], t local) sin dibujar cuadros. Cacheado por huella."""
    errs = seguridad.validar_elemento(carpeta)
    if errs:
        raise EscenaError("el elemento no pasa el chequeo de seguridad:\n" + "\n".join(errs[:20]))
    r = _Render(carpeta, params, W=W, H=H, fps=fps, dur=dur, desde=0.0, hasta=None, salida="", supermuestreo=1,
                trabajadores=1, progreso=None, semilla=semilla, vista_previa=True, recursos=recursos,
                base_dir=base_dir, gpu=gpu, desenfoque=False, obturador=OBTURADOR, max_subcuadros=MAX_SUBCUADROS,
                timeout=None, puerto=puerto, modo=None, solo_eventos=True)
    raiz = cache_dir or os.environ.get("DEVEYES_CACHE")
    ruta = None
    if raiz:
        h = hashlib.sha256((r.huella() + "|eventos").encode()).hexdigest()[:24]
        ruta = os.path.join(raiz, "escenas_eventos", f"{h}.json")
        try:
            with open(ruta, encoding="utf-8") as fh:
                return json.load(fh)
        except (OSError, ValueError):
            pass
    res = r.correr(None)
    if registro is not None:
        registro.extend(res["registro"])
    evs = C.limpiar_eventos(res["eventos_crudos"], r.dur)
    if ruta:
        os.makedirs(os.path.dirname(ruta), exist_ok=True)
        tmp = f"{ruta}.tmp{os.getpid()}"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(evs, fh, ensure_ascii=False)
        os.replace(tmp, ruta)
    return evs


def limpiar(carpeta_sal: str) -> None:
    """Borra una capa (carpeta de salida) completa."""
    shutil.rmtree(carpeta_sal, ignore_errors=True)


def huella(carpeta: str, params: dict | None, *, W: int, H: int, fps: float, dur: float, desde: float = 0.0,
           supermuestreo: int = 2, hasta: float | None = None, semilla: int = 0, vista_previa: bool = False,
           recursos: dict | None = None, base_dir: str | None = None, desenfoque: bool = True,
           obturador: float = OBTURADOR, max_subcuadros: int = MAX_SUBCUADROS, modo: str | None = None,
           **_ignorados) -> str:
    """La `huella` del manifiesto que daría `render` con estos argumentos, sin abrir el navegador."""
    r = _Render(carpeta, params, W=W, H=H, fps=fps, dur=dur, desde=desde, hasta=hasta, salida="",
                supermuestreo=supermuestreo, trabajadores=1, progreso=None, semilla=semilla, vista_previa=vista_previa,
                recursos=recursos, base_dir=base_dir, gpu="auto", desenfoque=desenfoque, obturador=obturador,
                max_subcuadros=max_subcuadros, timeout=None, puerto=None, modo=modo)
    return r.huella()
