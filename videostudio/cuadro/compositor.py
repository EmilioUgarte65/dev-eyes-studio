# -*- coding: utf-8 -*-
"""Compositor por cuadro: decodificador de la fuente + orden fijo de capas, puro por cuadro.

Lo usan el trabajador (`python -m videostudio.cuadro.trabajador`, un proceso por tramo) y las pruebas. Todo se
reconstruye desde la tarea (`deveyes-tarea-cuadro/1`, la escribe `toma.TomaCuadro`), así que componer el tramo k en un
proceso aparte da los mismos bytes que componer la toma de una vez.

Orden por cuadro (como `componer_v2.py` de la entrevista):
  fuente (decodificador ffmpeg: recorte, color de la toma, look por píxel con lut3d → RGB)
  → cámara (G: warpAffine Lanczos; desenfoque de movimiento por subcuadros o direccional/zoom; nitidez si amplía)
  → viñeta del look → capas «fondo» (si hay recorte de persona: reemplazo de fondo) → capas «detras_persona»
  (enmascaradas con la persona de H) → freeze tipo sticker → capas «delante» → capas «texto» → filtros Python del Taller
  → luz con zonas protegidas (caras de G + cajas de texto) → grano → desenfoque/oscurecer clásicos (si no hay 2.ª pasada)

    from videostudio.cuadro.compositor import Compositor, Decodificador
    comp = Compositor(tarea)                       # dict de tarea.json
    dec = Decodificador(tarea["fuente"], comp.k_fuente(0))
    img = comp.cuadro(0, dec)                      # uint8 H×W×3 RGB
"""
from __future__ import annotations

import math
import os
import subprocess

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


# ====================================================================== mapa de tiempo (salida → fuente)
def t_fuente_rel(t: float, fuente: dict) -> float:
    """Segundos de fuente (relativos a `ss`) que se ven en el segundo `t` de la toma (velocidad, rampa, congelar)."""
    if fuente.get("congelar"):
        return 0.0
    r = fuente.get("rampa")
    if r:
        v1, v2, tc = (float(x) for x in r)
        return v1 * t if t < tc else v1 * tc + v2 * (t - tc)
    return float(fuente.get("vel", 1.0) or 1.0) * t


def k_fuente(n: int, fuente: dict, fps: float) -> int:
    """Cuadro de la fuente (índice desde el inicio del archivo) para el cuadro n de la toma."""
    if fuente.get("tipo") != "video":
        return 0
    sf = float(fuente.get("fps") or fps)
    k0 = int(math.ceil(float(fuente.get("ss", 0.0)) * sf - 1e-6))
    k = k0 + int(math.floor(t_fuente_rel(n / float(fps), fuente) * sf + 1e-6))
    ntot = int(fuente.get("n_total") or 0)
    if ntot > 0:
        k = min(k, ntot - 1)
    return max(0, k)


# ====================================================================== decodificador
class Decodificador:
    """Lee cuadros de la fuente en orden con un ffmpeg (rawvideo rgb24) que arranca en el cuadro `k_inicio` con -ss
    exacto. `cuadro(k)` avanza hasta k (nunca retrocede: si se pide uno anterior, reabre). `unico(k)` decodifica un
    cuadro suelto (freeze); da los mismos bytes que el decodificado en orden."""

    def __init__(self, fuente: dict, k_inicio: int = 0):
        self.f = fuente
        self.tipo = fuente.get("tipo", "video")
        self.w, self.h = int(fuente.get("ancho_dec") or 0), int(fuente.get("alto_dec") or 0)
        self.fps = float(fuente.get("fps") or 30)
        self._p = None
        self._k = -1
        self._ult = None
        self._fijo = None
        self._unicos = {}
        self.k_inicio = int(k_inicio)
        if self.tipo == "negro":
            import numpy as np
            col = fuente.get("color") or [0, 0, 0]
            self._fijo = np.empty((self.h, self.w, 3), np.uint8)
            self._fijo[:] = np.array(col, np.uint8)
        elif self.tipo == "imagen":
            self._fijo = self._leer(0, imagen=True)

    def _cmd(self, k: int, frames: int | None = None, imagen: bool = False) -> list:
        from videostudio.engine.ffmpeg import FFMPEG
        cmd = [FFMPEG, "-hide_banner", "-nostdin", "-v", "error", "-filter_threads",
               os.environ.get("DEVEYES_CUADRO_HILOS_DEC") or "2"]
        if imagen:
            cmd += ["-i", self.f["ruta"]]
        else:
            ss = max(0.0, (k - 0.5) / self.fps + float(self.f.get("v_off", 0.0)))
            cmd += (["-ss", f"{ss:.6f}"] if k > 0 else []) + ["-i", self.f["ruta"]]
        cmd += ["-map", "0:v:0", "-vf", self.f["filtro"], "-fps_mode", "passthrough", "-an", "-sn"]
        if frames:
            cmd += ["-frames:v", str(frames)]
        return cmd + ["-f", "rawvideo", "-pix_fmt", "rgb24", "-"]

    def _leer(self, k: int, imagen: bool = False):
        import numpy as np
        from videostudio.engine import procesos
        p = procesos.correr(self._cmd(k, 1, imagen=imagen), timeout=120)
        tam = self.w * self.h * 3
        if p.returncode != 0 or len(p.stdout) < tam:
            raise RuntimeError(f"no se pudo decodificar el cuadro {k} de {os.path.basename(self.f.get('ruta', ''))}: "
                               f"{(p.stderr or b'').decode('utf-8', 'replace')[-300:]}")
        return np.frombuffer(p.stdout[:tam], np.uint8).reshape(self.h, self.w, 3)

    def _abrir(self, k: int):
        self.cerrar()
        from videostudio.engine import procesos
        self._p = procesos.popen(self._cmd(k), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                 creationflags=_NO_WINDOW, bufsize=self.w * self.h * 3 * 2)
        self._k = k - 1

    def cuadro(self, k: int):
        if self._fijo is not None:
            return self._fijo
        import numpy as np
        if k == self._k and self._ult is not None:
            return self._ult
        if self._p is None or k < self._k:
            self._abrir(max(k, self.k_inicio) if self._p is None else k)
        tam = self.w * self.h * 3
        while self._k < k:
            b = self._p.stdout.read(tam)
            if len(b) < tam:   # la fuente se acabó: se repite el último cuadro (rellenar)
                if self._ult is None:
                    self._ult = self._leer(max(0, k - 1))
                self._k = k
                return self._ult
            self._k += 1
            self._ult = np.frombuffer(b, np.uint8).reshape(self.h, self.w, 3)
        return self._ult

    def unico(self, k: int):
        if self._fijo is not None:
            return self._fijo
        if k not in self._unicos:
            self._unicos[k] = self._leer(k)
        return self._unicos[k]

    def cerrar(self):
        if self._p is not None:
            try:
                self._p.stdout.close()
            except Exception:  # noqa: BLE001
                pass
            try:
                self._p.kill()
                self._p.wait(timeout=5)
            except Exception:  # noqa: BLE001
                pass
            try:
                from videostudio.engine import procesos
                procesos.quitar(self._p)
            except Exception:  # noqa: BLE001
                pass
        self._p = None


# ====================================================================== cámara
def matriz_cubrir(tr: dict, src_wh, out_wh):
    """Igual que `camara.matriz` (G): cx, cy = centro de la ventana en la fuente (0..1); zoom relativo a «cubrir»;
    rot en grados (horario)."""
    import numpy as np
    Ws, Hs = float(src_wh[0]), float(src_wh[1])
    W, H = float(out_wh[0]), float(out_wh[1])
    s = max(W / Ws, H / Hs) * float(tr.get("zoom", 1.0) or 1.0)
    th = math.radians(float(tr.get("rot", 0.0) or 0.0))
    c, si = math.cos(th), math.sin(th)
    R = np.array([[c, -si], [si, c]], np.float64) * s
    C = np.array([float(tr.get("cx", 0.5)) * Ws, float(tr.get("cy", 0.5)) * Hs])
    t = R @ (np.array([0.5, 0.5]) - C) + np.array([W / 2 - 0.5, H / 2 - 0.5])
    M = np.zeros((2, 3), np.float64)
    M[:, :2] = R
    M[:, 2] = t
    return M


class _CamIdentidad:
    def en(self, n):
        return {"cx": 0.5, "cy": 0.5, "zoom": 1.0, "rot": 0.0, "mb": {"tipo": "ninguno", "fuerza": 0.0,
                                                                        "angulo": 0.0}, "caras": []}


def ctx_de_tarea(tarea: dict):
    """CtxToma (contexto para los proveedores) a partir de la tarea."""
    from . import CtxToma
    fu = tarea.get("fuente") or {}
    ctx = CtxToma(W=int(tarea["W"]), H=int(tarea["H"]), fps=int(tarea["fps"]), t0_salida=float(tarea["t0_salida"]),
                  dur=float(tarea["dur"]), n_cuadros=int(tarea["n_cuadros"]), escala=float(tarea.get("escala", 1.0)),
                  preview=bool(tarea.get("preview")), proyecto_dir=tarea.get("proyecto_dir", ""),
                  cache_dir=tarea.get("cache_dir", ""), plan_raw=tarea.get("plan_raw") or {},
                  linea=None, cues=list(tarea.get("cues") or []), semilla=int(tarea.get("semilla", 0)))
    ctx.fuente = {"ruta": fu.get("ruta"), "ss": fu.get("ss", 0.0), "vel": fu.get("vel", 1.0), "rampa": fu.get("rampa"),
                  "congelar": fu.get("congelar", False), "fps": fu.get("fps"), "ancho": fu.get("ancho"),
                  "alto": fu.get("alto"), "tipo": fu.get("tipo")}
    ctx.t_fuente = lambda n, _f=fu, _fps=float(tarea["fps"]): float(_f.get("ss", 0.0)) + t_fuente_rel(n / _fps, _f)
    return ctx


def resolver_camara(tarea: dict, ctx=None, avisos: list | None = None):
    """CamaraToma de G para la tarea (o identidad si G no está o la toma no tiene fuente de video)."""
    cam = tarea.get("camara") or {}
    if (tarea.get("fuente") or {}).get("tipo") == "negro" or cam.get("modo") == "identidad":
        return _CamIdentidad()
    try:
        from videostudio import camara as G
    except ImportError:
        return _CamIdentidad()
    try:
        return G.resolver(cam.get("spec") or {}, ctx or ctx_de_tarea(tarea), pista=cam.get("pista"),
                          eventos_accion=cam.get("eventos_accion"), recorte_px=cam.get("recorte_px"))
    except Exception as e:  # noqa: BLE001
        if avisos is not None:
            avisos.append(f"cámara: {e}; se usa la cámara fija")
        return _CamIdentidad()


def _matriz(tr, src_wh, out_wh):
    try:
        from videostudio import camara as G
        return G.matriz(tr, src_wh, out_wh)
    except Exception:  # noqa: BLE001
        return matriz_cubrir(tr, src_wh, out_wh)


# ====================================================================== compositor
class Compositor:
    """Compone los cuadros de UNA toma a partir de su tarea. `cuadro(n, dec)` es función pura de n (y de los cuadros
    de la fuente que entrega el decodificador)."""

    def __init__(self, tarea: dict):
        import numpy as np
        self.tarea = tarea
        self.W, self.H, self.fps = int(tarea["W"]), int(tarea["H"]), int(tarea["fps"])
        self.n_cuadros = int(tarea["n_cuadros"])
        self.t0 = float(tarea["t0_salida"])
        self.dur = float(tarea["dur"])
        self.preview = bool(tarea.get("preview"))
        self.s = min(self.W, self.H) / 1080.0
        self.fuente = tarea.get("fuente") or {"tipo": "negro"}
        self.avisos: list[str] = []
        self.ctx = ctx_de_tarea(tarea)
        self.cam = resolver_camara(tarea, self.ctx, self.avisos)
        self._tr_cache: dict = {}
        look = tarea.get("look") or {}
        self.vineta = float(look.get("vineta") or 0.0)
        self.nitidez = look.get("nitidez", "auto")
        self.mb = tarea.get("desenfoque_movimiento") or {}
        self.grano = tarea.get("grano")
        self.semilla = int(tarea.get("semilla", 0))
        lz = tarea.get("luz") or {}
        self.luz = None
        if lz.get("eventos"):
            from .luz import Luz
            pr = lz.get("proteger") or {}
            self.luz = Luz(lz["eventos"], self.W, self.H, self.fps, cap_caras=float(pr.get("caras", 0.35)),
                           cap_texto=float(pr.get("texto", 0.35)))
        self.capas = [c for c in (tarea.get("capas") or []) if c.get("manifiesto") or c.get("filtro_py")]
        for c in self.capas:
            if c.get("M") is not None:
                c["_M"] = np.asarray(c["M"], np.float64)
        self.persona = tarea.get("persona") or {}
        self._indice = self.persona.get("indice")
        self.freezes = list(self.persona.get("freeze") or [])
        fin = tarea.get("final") or {}
        self.blur = float(fin.get("blur") or 0.0)
        self.dark = float(fin.get("dark") or 0.0)
        self._ejecutores: dict = {}
        import cv2
        # el decodificador ya entrega la fuente a ~1:1 de la salida (Lanczos en ffmpeg): bilineal basta; "cubica" o
        # "lanczos" para casos especiales (3–10× más lentas en warpAffine)
        interp = str(look.get("interpolacion") or "lineal")
        self.interp = {"lineal": cv2.INTER_LINEAR, "cubica": cv2.INTER_CUBIC,
                       "lanczos": cv2.INTER_LANCZOS4}.get(interp, cv2.INTER_LINEAR)

    # ------------------------------------------------------------ tiempo
    def t(self, n) -> float:
        return self.t0 + n / float(self.fps)

    def k_fuente(self, n: int) -> int:
        return k_fuente(n, self.fuente, self.fps)

    def tr(self, n):
        """Transformación de cámara del cuadro n (entero o fraccionario: interpola linealmente)."""
        if isinstance(n, float) and abs(n - round(n)) > 1e-6:
            a, b = int(math.floor(n)), int(math.floor(n)) + 1
            ta, tb = self.tr(a), self.tr(min(b, self.n_cuadros - 1) if self.n_cuadros else b)
            f = n - a
            out = dict(ta)
            for k in ("cx", "cy", "zoom", "rot"):
                out[k] = float(ta.get(k, 0)) * (1 - f) + float(tb.get(k, 0)) * f
            return out
        n = int(round(n))
        if n not in self._tr_cache:
            if len(self._tr_cache) > 64:
                self._tr_cache.clear()
            try:
                self._tr_cache[n] = dict(self.cam.en(n))
            except Exception as e:  # noqa: BLE001
                self.avisos.append(f"cámara en el cuadro {n}: {e}")
                self._tr_cache[n] = _CamIdentidad().en(n)
        return self._tr_cache[n]

    # ------------------------------------------------------------ cámara
    def _warp(self, src, tr):
        import cv2
        import numpy as np
        hs, ws = src.shape[:2]
        M = _matriz(tr, (ws, hs), (self.W, self.H))
        if ws == self.W and hs == self.H and np.allclose(M, [[1, 0, 0], [0, 1, 0]], atol=1e-6):
            return src
        return cv2.warpAffine(src, M, (self.W, self.H), flags=self.interp, borderMode=cv2.BORDER_REFLECT)

    def _rapido(self, n) -> bool:
        a, b = self.tr(n), self.tr(min(n + 1, max(0, self.n_cuadros - 1)))
        hs = float(self.fuente.get("alto_dec") or self.H)
        ws = float(self.fuente.get("ancho_dec") or self.W)
        esc = max(self.W / ws, self.H / hs) * float(a.get("zoom", 1.0))
        dx = abs(float(b.get("cx", .5)) - float(a.get("cx", .5))) * ws * esc
        dy = abs(float(b.get("cy", .5)) - float(a.get("cy", .5))) * hs * esc
        dz = abs(float(b.get("zoom", 1)) / max(float(a.get("zoom", 1)), 1e-6) - 1.0)
        dr = abs(float(b.get("rot", 0)) - float(a.get("rot", 0)))
        return (dx * dx + dy * dy) ** 0.5 > 6.0 * self.s or dz > 0.012 or dr > 0.5

    def camara(self, n: int, src):
        """Fuente → salida con la cámara del cuadro n (desenfoque de movimiento y nitidez incluidos)."""
        import cv2
        from . import desenfoque
        tr = self.tr(n)
        mb = tr.get("mb") or {}
        tipo_mb = mb.get("tipo", "ninguno")
        k = int(self.mb.get("subcuadros", 1) or 1) if self.mb else 1
        if self.preview:
            k = 1
        if k > 1 and tipo_mb in (None, "ninguno") and (not self.mb.get("solo_rapidos", True) or self._rapido(n)):
            img = desenfoque.subcuadros(lambda nf: self._warp(src, self.tr(nf)), float(n), k)
        else:
            img = self._warp(src, tr)
        if tipo_mb == "direccional" and float(mb.get("fuerza", 0) or 0) > 0:
            img = desenfoque.direccional(img, float(mb.get("angulo", 0) or 0), float(mb["fuerza"]))
        elif tipo_mb == "zoom" and float(mb.get("fuerza", 0) or 0) > 0:
            img = desenfoque.zoom(img, mb.get("centro") or (0.5, 0.5), float(mb["fuerza"]))
        if self.nitidez and not self.preview and self.fuente.get("tipo") != "negro":
            # la fuente ya viene a ~1:1 (y pre-enfocada si se amplió): solo los golpes de zoom fuertes (> 1.15×)
            # recuperan nitidez aquí, como la v2
            mag = float(tr.get("zoom", 1.0)) * max(self.W / float(self.fuente.get("ancho_dec") or self.W),
                                                    self.H / float(self.fuente.get("alto_dec") or self.H))
            if mag > 1.15:
                a = min(0.35, (mag - 1.0) * 1.2)
                bl = cv2.GaussianBlur(img, (0, 0), 1.2)
                img = cv2.addWeighted(img, 1 + a, bl, -a, 0)
        return img

    # ------------------------------------------------------------ persona (H)
    def mascara(self, n: int, t_src: float | None = None, indice: dict | None = None):
        """Máscara de la persona en la SALIDA (float32 H×W 0..1) o None (sin H, sin recorte o sin máscara).
        `indice`: otro índice de H (p. ej. la máscara en alta de un freeze); por defecto el de video de la toma."""
        idx = indice or self._indice
        if not idx:
            return None
        try:
            from videostudio import recortes
        except ImportError:
            return None
        import cv2
        tf = t_src if t_src is not None else self.ctx.t_fuente(n)
        try:
            m = recortes.mascara(idx, tf)
        except Exception as e:  # noqa: BLE001
            self.avisos.append(f"recorte de persona: {e}")
            if indice is None:
                self._indice = None
            return None
        if m is None:
            return None
        hm, wm = m.shape[:2]
        M = _matriz(self.tr(n), (wm, hm), (self.W, self.H))
        return cv2.warpAffine(m.astype("float32"), M, (self.W, self.H), flags=cv2.INTER_LINEAR,
                              borderMode=cv2.BORDER_CONSTANT, borderValue=0)

    def _freeze_activo(self, n: int):
        t = self.t(n)
        for fz in self.freezes:
            if float(fz["t0"]) - 1e-6 <= t < float(fz["t1"]) - 1e-6:
                return fz
        return None

    def _aplicar_freeze(self, img, n: int, fz, persona_img):
        """Freeze tipo sticker (como la v2): fondo oscurecido y desaturado con un leve azul, recorte con contorno
        blanco y sombra, con un pequeño «pop». Sin máscara: el cuadro congelado con un leve empuje."""
        import cv2
        import numpy as np
        d = self.t(n) - float(fz["t0"])
        kin = min(1.0, d / 0.08)
        est = dict(fz.get("estilo") or {})
        modo = est.pop("estilo", "sticker")
        idx = fz.get("indice") or self._indice
        # la imagen congelada pasa por la cámara del cuadro n: la máscara se deforma con la misma cámara
        m = self.mascara(n, float(fz["t_src"]), indice=idx) if idx and modo != "sin_recorte" else None
        if m is None or float(m.max()) < 0.5:
            s = 1.0 + 0.04 * (1 - math.exp(-d * 8))
            M = cv2.getRotationMatrix2D((self.W / 2, self.H / 2), 0, s)
            return cv2.warpAffine(img, M, (self.W, self.H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        try:   # sticker de H (contorno medido 6–14 px@1080 sin halo, sombra que no gira, pop); si falla, el de abajo
            return self._freeze_h(img, m, est, modo, d, persona_img)
        except ImportError:
            pass
        except Exception as e:  # noqa: BLE001
            self.avisos.append(f"freeze: sticker de recortes falló ({e}); se usa el sencillo")
        f = img.astype(np.float32) / 255.0
        lum = cv2.cvtColor(f, cv2.COLOR_RGB2GRAY)[..., None]
        fondo = (f * 0.35 + lum * 0.65) * 0.55 + np.array([0.02, 0.05, 0.14], np.float32)
        fondo = f * (1 - kin) + fondo * kin
        est = fz.get("estilo") or {}
        ys, xs = np.nonzero(m > 0.5)
        pcx, pcy = float(xs.mean()), float(np.percentile(ys, 35))
        pop = 1 + 0.06 * (1 - math.exp(-d * 10) * math.cos(d * 26))
        giro = float(est.get("giro", -1.5) if est.get("giro") is not None else -1.5)
        Mp = cv2.getRotationMatrix2D((pcx, pcy + 200 * self.s), giro * (1 - math.exp(-d * 8)), pop)
        m2 = cv2.warpAffine(m, Mp, (self.W, self.H), flags=cv2.INTER_LINEAR)
        per = cv2.warpAffine(persona_img.astype(np.float32) / 255.0, Mp, (self.W, self.H), flags=cv2.INTER_LINEAR,
                             borderMode=cv2.BORDER_REFLECT)
        cont = max(3, int(round(float(est.get("contorno", 10) or 10) * self.s)))
        ker = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * cont + 1, 2 * cont + 1))
        dil = cv2.dilate((m2 > 0.5).astype(np.uint8), ker).astype(np.float32)
        dil = cv2.GaussianBlur(dil, (0, 0), 1.2)
        som = np.roll(cv2.GaussianBlur(dil, (0, 0), 16 * self.s), int(18 * self.s), axis=0)
        out = fondo * (1 - 0.55 * som[..., None] * kin)
        out = out * (1 - dil[..., None] * kin) + 1.0 * dil[..., None] * kin
        mm = cv2.GaussianBlur(m2, (0, 0), 0.8)[..., None]
        out = out * (1 - mm) + per * mm
        return (np.clip(out, 0, 1) * 255.0 + 0.5).astype(np.uint8)

    @staticmethod
    def _freeze_h(img, m, est: dict, modo: str, d: float, persona_img):
        """Freeze con el sticker de H (`recortes.componer_freeze`). Si ya hay capas de fondo debajo de la persona
        (rayos…), el fondo apagado sale de lo compuesto y el sticker de la persona va encima."""
        import importlib

        import numpy as np
        from videostudio import recortes
        if modo == "recorte":
            est = {**est, "contorno": 0, "sombra": 0}
        if img is persona_img:
            return recortes.componer_freeze(persona_img, m, est, t_local=d)
        stk = importlib.import_module("videostudio.recortes.sticker")
        e = dict(stk.DEFECTOS)
        e.update({k: stk.DEFECTOS_FREEZE[k] for k in ("escala", "giro")})
        e.update(est)
        pop = float(est.get("pop", stk.DEFECTOS_FREEZE["pop"]))
        if pop > 0:
            e["escala"] = float(e["escala"]) * stk.curva_pop(float(d), pop)
            e["giro"] = float(e["giro"]) * min(1.0, max(0.0, d / pop))
        capa = recortes.sticker(persona_img, m, e)
        base = recortes.fondo_freeze(img, est).astype(np.float32) / 255.0
        out = capa[..., :3] + base * (1.0 - capa[..., 3:4])
        return np.clip(out * 255.0 + 0.5, 0, 255).astype(np.uint8)

    # ------------------------------------------------------------ capas
    def _capa_en(self, c: dict, n: int):
        """RGBA uint8 de la capa c en el cuadro n de la toma (ya colocada en la salida) y si es premultiplicada."""
        from . import capas as CP
        t = self.t(n)
        if not (float(c["t_in"]) - 1e-6 <= t < float(c["t_out"]) - 1e-6):
            return None, False
        lc = CP.lector(c["manifiesto"])
        k = int(round((t - float(c["t_in"])) * lc.fps + 1e-6)) + int(c.get("n_desde", 0))
        rgba = lc.cuadro_u8(k)
        if rgba is None:
            return None, False
        M = c.get("_M")
        if M is None and rgba.shape[0] == self.H and rgba.shape[1] == self.W:
            return rgba, False
        import cv2
        import numpy as np
        if M is None:   # tamaño distinto sin colocación: se ajusta al cuadro
            M = np.float64([[self.W / rgba.shape[1], 0, 0], [0, self.H / rgba.shape[0], 0]])
        # solo la parte visible: se recorta la caja del alfa (con margen) y se deforma a su caja de salida
        bx, by, bw, bh = cv2.boundingRect(np.ascontiguousarray(rgba[..., 3]))
        if bw == 0 or bh == 0:
            return None, False
        bx0, by0 = max(0, bx - 2), max(0, by - 2)
        bx1, by1 = min(rgba.shape[1], bx + bw + 2), min(rgba.shape[0], by + bh + 2)
        sub = rgba[by0:by1, bx0:bx1].copy()      # la capa leída es de solo lectura
        M = np.asarray(M, np.float64)
        esq = M[:, :2] @ np.float64([[bx0, bx1, bx0, bx1], [by0, by0, by1, by1]]) + M[:, 2:3]
        ox, oy = max(0, int(np.floor(esq[0].min())) - 2), max(0, int(np.floor(esq[1].min())) - 2)
        fx, fy = min(self.W, int(np.ceil(esq[0].max())) + 2), min(self.H, int(np.ceil(esq[1].max())) + 2)
        if fx <= ox or fy <= oy:
            return None, False
        sub[..., :3] = cv2.multiply(sub[..., :3], cv2.merge([sub[..., 3]] * 3), scale=1.0 / 255.0)
        M2 = M.copy()
        M2[:, 2] = M[:, :2] @ np.float64([bx0, by0]) + M[:, 2] - np.float64([ox, oy])
        c["_xy"] = (ox, oy)
        return cv2.warpAffine(sub, M2, (fx - ox, fy - oy), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT,
                              borderValue=(0, 0, 0, 0)), True

    def _poner(self, img, c, n):
        from . import capas as CP
        if c.get("filtro_py"):
            return self._filtro_py(img, c, n)
        rgba, pm = self._capa_en(c, n)
        if rgba is None:
            return img
        x, y = c.get("_xy") if pm and c.get("_xy") else (0, 0)
        if img.flags.writeable is False or not img.flags.owndata:
            img = img.copy()
        return CP.componer_u8(img, rgba, x, y, c.get("modo", "normal"), float(c.get("opacidad", 1.0)), premult=pm)

    def _filtro_py(self, img, c, n):
        t = self.t(n)
        if not (float(c["t_in"]) - 1e-6 <= t < float(c["t_out"]) - 1e-6):
            return img
        try:
            from videostudio.taller import sandbox_py
        except ImportError:
            return img
        ej = self._ejecutores.get(c["id"])
        if ej is None:
            try:
                ej = self._ejecutores[c["id"]] = sandbox_py.Ejecutor(c["filtro_py"], self.W, self.H)
            except Exception as e:  # noqa: BLE001
                self.avisos.append(f"graficos '{c['id']}': {e}")
                c["filtro_py"] = None
                return img
        out = ej.cuadro(img, t - float(c["t_in"]), c.get("params") or {})
        return img if out is None else out

    def cajas_texto(self, n: int) -> list:
        """Cajas normalizadas de las capas de texto/logo activas en n (para la luz y el crítico)."""
        t = self.t(n)
        out = []
        for c in self.capas:
            if not (float(c["t_in"]) - 1e-6 <= t < float(c["t_out"]) - 1e-6):
                continue
            k = int(round((t - float(c["t_in"])) * self.fps))
            for b in c.get("cajas") or []:
                if int(b.get("n0", 0)) <= k <= int(b.get("n1", 1 << 30)) and b.get("tipo", "texto") in (
                        "texto", "logo"):
                    out.append([b["x"], b["y"], b["w"], b["h"]])
        return out

    # ------------------------------------------------------------ cuadro completo
    def cuadro(self, n: int, dec: Decodificador):
        """Cuadro n (0..n_cuadros-1) de la toma: uint8 H×W×3 RGB."""
        import cv2
        import numpy as np
        fz = self._freeze_activo(n)
        tipo = self.fuente.get("tipo", "video")
        if tipo == "negro":
            img = dec.cuadro(0)
            if img.shape[0] != self.H or img.shape[1] != self.W:
                img = cv2.resize(img, (self.W, self.H))
            img = img.copy()
        else:
            src = dec.unico(int(fz["k"])) if fz is not None else dec.cuadro(self.k_fuente(n))
            img = self.camara(n, src)
            if self.vineta:
                from .color import vineta
                img = vineta(img, self.vineta)
        persona_img = img
        planos = {"fondo": [], "detras_persona": [], "delante": [], "texto": []}
        for c in self.capas:
            planos.setdefault(c.get("plano", "delante"), []).append(c)
        hay_mascara = bool(self._indice)
        if planos["fondo"]:
            if tipo == "negro":
                for c in planos["fondo"]:
                    img = self._poner(img, c, n)
            elif hay_mascara:
                m = self.mascara(n)
                if m is not None:
                    bg = np.zeros_like(img)
                    for c in planos["fondo"]:
                        bg = self._poner(bg, c, n)
                    m8 = cv2.merge([(np.clip(m, 0, 1) * 255 + 0.5).astype(np.uint8)] * 3)
                    img = cv2.add(cv2.multiply(img, m8, scale=1 / 255.0),
                                  cv2.multiply(bg, cv2.bitwise_not(m8), scale=1 / 255.0))
        if fz is None and planos["detras_persona"]:
            antes = img
            img = img.copy()
            for c in planos["detras_persona"]:
                img = self._poner(img, c, n)
            m = self.mascara(n) if hay_mascara else None
            if m is not None:
                m = cv2.GaussianBlur(m, (0, 0), 1.0)
                m8 = cv2.merge([(np.clip(m, 0, 1) * 255 + 0.5).astype(np.uint8)] * 3)
                img = cv2.add(cv2.multiply(img, cv2.bitwise_not(m8), scale=1 / 255.0),
                              cv2.multiply(antes, m8, scale=1 / 255.0))
        if fz is not None:
            img = self._aplicar_freeze(img, n, fz, persona_img)
        for nombre in ("delante", "texto"):
            for c in planos[nombre]:
                img = self._poner(img, c, n)
        for nombre, lst in planos.items():
            if nombre not in ("fondo", "detras_persona", "delante", "texto"):
                for c in lst:
                    img = self._poner(img, c, n)
        t = self.t(n)
        if self.luz is not None:
            from .zonas import Zonas
            z = Zonas(caras=(self.tr(n).get("caras") or []) if tipo != "negro" else [],
                      cajas_texto=self.cajas_texto(n), cap_caras=self.luz.cap_caras, cap_texto=self.luz.cap_texto)
            img = self.luz.aplicar(img, t, z)
        if self.grano:
            from .grano import aplicar as aplicar_grano
            img = aplicar_grano(img, t, self.grano, self.semilla)
        if self.blur:
            r = max(1, int(round(self.blur)))
            img = cv2.blur(cv2.blur(img, (2 * r + 1, 2 * r + 1)), (2 * r + 1, 2 * r + 1))
            f = img.astype(np.float32)
            lum = f @ np.float32([0.299, 0.587, 0.114])
            f = lum[..., None] + (f - lum[..., None]) * 0.8 - 0.28 * 219.0
            img = np.clip(f + 0.5, 0, 255).astype(np.uint8)
        if self.dark:
            tl = n / float(self.fps)
            st = self.dur - self.dark
            if tl > st:
                g = max(0.0, 1.0 - (tl - st) / self.dark)
                img = cv2.convertScaleAbs(img, alpha=g)
        if not img.flags.c_contiguous:
            img = np.ascontiguousarray(img)
        return img

    def cerrar(self):
        from . import capas as CP
        CP.cerrar_todos()
        for ej in self._ejecutores.values():
            try:
                ej.cerrar()
            except Exception:  # noqa: BLE001
                pass
        self._ejecutores.clear()
