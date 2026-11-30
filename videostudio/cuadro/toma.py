# -*- coding: utf-8 -*-
"""TomaCuadro: una toma resuelta por el compositor por cuadro, con el MISMO contrato de pato que
`engine.video.TomaTrabajo` (atributos `sh, dur, fx, fps, frames, key, out, venc` y `render()` que publica `out` con
`Cache.tmp_de` + `Cache.publicar`). Así racimos, transiciones, segmentos, overlays, mezcla, rango, exportación y QA
no cambian.

    from videostudio.cuadro.toma import TomaCuadro
    t = TomaCuadro(plan, sh, d, venc, cache, fx, t0_salida=t0, gi=i, k=k, n_tomas=n, pf=pf)
    if not os.path.exists(t.out):
        t.render()          # cache/tomas/<clave>.mp4

`render()`: prepara los proveedores (pista de cámara de G, máscaras de H, capas del Taller/escenas, LUT horneada) en
este proceso; escribe `<caché>/cuadro/<clave>/tarea.json`; reparte los tramos de `DEVEYES_CUADRO_TRAMO` cuadros (60)
entre `DEVEYES_CUADRO_JOBS` procesos (`min(3, cpu//4)`) lanzados con `engine.procesos.popen` (cancelables); cada tramo
se reintenta 2 veces (el 2.º intento con libx264 por si NVENC no dio sesión); los tramos hechos se quedan en la
carpeta, así que si se cancela o falla, al reintentar solo se rehace lo que falta. Al final: concat sin recodificar
→ (2.ª pasada de ffmpeg con los efectos del catálogo / GLSL «post», si hay) → `tomas/<clave>.mp4`.
"""
from __future__ import annotations

import copy
import dataclasses
import json
import math
import os
import shutil
import subprocess
import sys
import threading
import time

from . import VERSION_CUADRO

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_SEM = None
_SEM_LOCK = threading.Lock()
_CAPA_LOCKS: dict = {}
TRAMO = 60


def jobs_cuadro() -> int:
    """Procesos de composición a la vez (para TODO el render): DEVEYES_CUADRO_JOBS o min(3, cpu//4)."""
    try:
        v = int(os.environ.get("DEVEYES_CUADRO_JOBS") or 0)
    except ValueError:
        v = 0
    return v if v > 0 else max(1, min(3, (os.cpu_count() or 8) // 4))


def _semaforo():
    global _SEM
    with _SEM_LOCK:
        if _SEM is None:
            _SEM = threading.BoundedSemaphore(jobs_cuadro())
        return _SEM


def tramo_cuadros(plan=None) -> int:
    try:
        v = int(os.environ.get("DEVEYES_CUADRO_TRAMO") or 0)
    except ValueError:
        v = 0
    if v <= 0 and plan is not None:
        c = (getattr(plan, "raw", None) or {}).get("cuadro")
        if isinstance(c, dict) and isinstance(c.get("tramo"), int):
            v = c["tramo"]
    return max(8, v or TRAMO)


def _version(modulo: str, *nombres) -> str | None:
    try:
        import importlib
        m = importlib.import_module(modulo)
    except ImportError:
        return None
    for n in nombres:
        v = getattr(m, n, None)
        if v:
            return str(v)
    return "?"


def _limpio(d: dict) -> dict:
    return {k: v for k, v in d.items() if not str(k).startswith("_") or k == "_huella"}


def _color_hex(c) -> list:
    if isinstance(c, str) and len(c) == 7 and c.startswith("#"):
        return [int(c[i:i + 2], 16) for i in (1, 3, 5)]
    return {"blanco": [255, 255, 255]}.get(c, [0, 0, 0])


def _par(x: float) -> int:
    return max(2, int(round(x / 2.0)) * 2)


class TomaCuadro:
    """Toma por cuadro (ver el docstring del módulo)."""

    def __init__(self, plan, sh, dur, venc, cache, fx, *, t0_salida, gi, k, n_tomas, pf):
        from videostudio.engine.cache import clave, id_archivo
        from videostudio.engine.video import _f, es_imagen
        from . import contexto, ingesta
        from .luz import ventana as ventana_luz
        self.plan, self.sh, self.dur, self.venc, self.cache = plan, sh, float(dur), list(venc), cache
        self.fx_clasico, self.pf = fx, pf
        self.fx = None
        self.sh2 = None
        self.gi, self.k, self.n_tomas = gi, k, n_tomas
        self.t0 = float(t0_salida)
        self.fps = int(plan.fps)
        self.frames = _f(self.dur, self.fps)
        self.W, self.H = int(plan.VW), int(plan.VH)
        self.avisos: list[str] = []
        self.pc = contexto.de_plan(plan, self.avisos)
        self.spec = copy.deepcopy(sh.cuadro or {})
        ancho0 = ((plan.raw or {}).get("proyecto") or {}).get("ancho") or plan.W
        self.escala = round(plan.VW / float(ancho0), 6) if ancho0 else 1.0
        self.preview = os.path.basename(os.path.normpath(cache.raiz)) == "preview"
        self.tramo = tramo_cuadros(plan)
        a, b = self.t0, self.t0 + self.dur
        self.items = [it for it in self.pc.graficos_en(a, b)]
        self.luz_ev = [] if self.spec.get("luz") is False else ventana_luz(self.pc.luz_eventos, a, b)
        self.cues = self.pc.cues_en(a, b)
        self.tipo = "negro" if sh.negro or not sh.src else ("imagen" if es_imagen(sh.src) else "video")
        self.info = ingesta.analizar(sh.src) if self.tipo == "video" else {}
        self.cam_spec = self._spec_camara()
        self._motores = {it["id"]: self._motor(it) for it in self.items}
        self._preparar_fx2()
        trozos = [self.pc.trozos_de(it) for it in self.items if it.get("fuente_texto") == "linea"]
        prov = [["camara", _version("videostudio.camara", "VERSION_CAMARA", "VERSION")] if self.tipo == "video"
                else None,
                ["recortes", _version("videostudio.recortes", "VERSION_RECORTES", "VERSION")] if self._usa_persona()
                else None,
                ["escenas", _version("videostudio.escenas", "VERSION_ESCENAS", "VERSION")]
                if any(m == "html" for m in self._motores.values()) else None,
                ["taller", _version("videostudio.taller", "VERSION")] if self.items else None,
                ["edicion", _version("videostudio.edicion", "VERSION_EDICION", "VERSION")] if trozos else None]
        self.key = clave("toma_cuadro", VERSION_CUADRO, self.fps, self.W, self.H, self.venc,
                         None if self.tipo == "negro" else id_archivo(sh.src), sh.ss, round(self.dur, 6), sh.vel,
                         sh.ramp, sh.freeze, sh.recorte, sh.color, sh.blur, sh.dark, sh.rellenar,
                         ingesta.huella(sh.src), self.spec, self.cam_spec,
                         [_limpio(it) for it in self.items], self.luz_ev, self.cues, trozos, self.pc.proteger,
                         [p for p in prov if p], self.fx.claves if self.fx is not None else None,
                         self.fx.ids_entradas if self.fx is not None else None, self.preview, self.escala, self.tramo)
        self.out = cache.ruta("tomas", self.key, ".mp4")

    # ------------------------------------------------------------ partes del spec
    def _spec_camara(self) -> dict:
        if self.tipo != "video" and self.tipo != "imagen":
            return {}
        c = self.spec.get("camara")
        if isinstance(c, dict):
            return copy.deepcopy(c)
        try:
            from videostudio import camara
            return dict(camara.desde_toma_clasica(self.sh) or {})
        except ImportError:
            return {}
        except Exception as e:  # noqa: BLE001
            self.avisos.append(f"{self.sh.ref}: la cámara clásica no se pudo traducir ({e})")
            return {}

    def _usa_persona(self) -> bool:
        if self.tipo != "video":
            return False
        p = self.spec.get("persona") or {}
        return bool(p.get("recorte") or p.get("freeze")) or any(
            it.get("plano") in ("detras_persona", "fondo") for it in self.items)

    def _motor(self, it) -> str:
        try:
            from videostudio import taller
            el = taller.resolver(it["elemento"], self.plan.base_dir)
        except Exception:  # noqa: BLE001
            try:
                from videostudio.efectos.nucleo import buscar
                buscar(it["elemento"])
                return "ffmpeg"
            except Exception:  # noqa: BLE001
                return "ninguno"
        tipo, motor = str(getattr(el, "tipo", "")), str(getattr(el, "motor", ""))
        if tipo == "sonido" or motor == "audio":
            return "sonido"
        if tipo == "filtro_py" or motor == "py":
            return "py"
        return motor or "ninguno"

    def _sh_identidad(self):
        return dataclasses.replace(self.sh, ss=0.0, vel=1.0, ramp=None, z=(1.0, 1.0), px=(0, 0), py=(0, 0), sh=0,
                                   freeze=False, kf=None, recorte=0, color=None, rellenar=False, negro=False)

    def _preparar_fx2(self):
        """2.ª pasada: efectos del catálogo de la toma/grupo/globales (sin los de categoría cámara) + GLSL «post»."""
        post = [it for it in self.items if self._motores.get(it["id"]) in ("glsl", "ffmpeg", "js")
                and it.get("plano") != "fondo"]
        if self.pf is None and not post:
            return
        try:
            from videostudio.efectos.compilar import Compilacion
            from videostudio.efectos.integracion import PlanFx
            from videostudio.efectos.nucleo import Inst, buscar, resolver_params
        except ImportError:
            return
        sh2 = self._sh_identidad()
        insts = []
        if self.pf is not None:
            for inst in self.pf.insts_toma(self.gi, self.k, self.n_tomas, sh2, self.dur, self.t0):
                if str(getattr(inst.ef, "categoria", "")) == "camara":
                    self.avisos.append(f"{self.sh.ref}: el efecto '{inst.ef.nombre}' es de cámara y la toma usa la "
                                       "cámara del compositor; se ignora")
                    continue
                insts.append(inst)
        for it in post:
            d = f"plan.graficos[{it.get('_i', '?')}]"
            try:
                ef = buscar(it["elemento"])
                a, b = max(0.0, it["t_in"] - self.t0), min(self.dur, it["t_out"] - self.t0)
                ps = dict(it.get("params") or {})
                ps["desde"], ps["hasta"] = round(a, 6), round(b, 6)
                p = resolver_params(ef, ps, d)
                insts.append(Inst(ef, p, a, b, "post", d, t_global0=self.t0, ventana_global=(it["t_in"], it["t_out"])))
            except Exception as e:  # noqa: BLE001
                self.avisos.append(f"{d}: '{it['elemento']}' no se pudo aplicar como efecto ({e}); se omite")
        if not insts:
            return
        pf = self.pf
        if pf is None:
            try:
                pf = PlanFx(self.plan, self.cache.raiz)
            except Exception as e:  # noqa: BLE001
                self.avisos.append(f"{self.sh.ref}: efectos sin contexto ({e})")
                return
        for i, it in enumerate(insts):
            it.idx = i
        comp = Compilacion(pf.contexto(sh2, self.dur, self.t0), insts).aplicar()
        if not comp.vacio:
            self.fx, self.sh2 = comp, sh2

    # ------------------------------------------------------------ fuente
    def _fuente(self, cache_dir: str) -> dict:
        from . import color
        from .compositor import t_fuente_rel
        sh = self.sh
        if self.tipo == "negro":
            return {"tipo": "negro", "ancho_dec": self.W, "alto_dec": self.H,
                    "color": _color_hex(self.spec.get("fondo") or "#000000")}
        from videostudio.engine.recorte import filtro as filtro_recorte, tamano
        if self.tipo == "imagen":
            import cv2
            im = cv2.imread(sh.src, cv2.IMREAD_UNCHANGED)
            w0, h0 = (im.shape[1], im.shape[0]) if im is not None else (self.W, self.H)
            fps_src, ntot, voff = float(self.fps), 1, 0.0
        else:
            w0, h0 = int(self.info.get("ancho") or self.W), int(self.info.get("alto") or self.H)
            fps_src = float(self.info.get("fps_medio") or self.info.get("fps") or self.fps)
            ntot = int(round(float(self.info.get("duracion") or 0) * fps_src)) or 0
            voff = 0.0
        wc, hc = tamano(w0, h0, sh.recorte)
        # el decodificador (ffmpeg, en C y en paralelo) sube o baja la fuente con Lanczos hasta ~«cubrir» la salida:
        # así Python remuestrea casi 1:1 (bilineal, ~4× más barato que bicúbica desde 720p). Fuentes grandes: se
        # conserva 25 % de margen para los golpes de zoom; lado largo ≤ 4096.
        cubrir = max(self.W / max(wc, 1), self.H / max(hc, 1))
        f = cubrir if (cubrir >= 1.0 or self.preview) else min(1.0, cubrir * 1.25)
        # tope: ≤ 1.5× los píxeles de la salida (un 16:9 en salida 9:16 solo muestra un tercio; subirlo entero a
        # 3414×1920 costaba 60–150 ms por cuadro en ffmpeg); lo que falte lo amplía la cámara (bilineal)
        f = min(f, max(1.0, math.sqrt(1.5 * self.W * self.H / float(max(1, wc * hc)))), 4096.0 / max(wc, hc))
        wd, hd = _par(wc * f), _par(hc * f)
        vf = []
        if sh.recorte:
            vf.append(filtro_recorte(sh.recorte))
        if sh.color:
            from videostudio.engine.color_correccion import filtro as filtro_color
            fc = filtro_color(sh.color)
            if fc:
                vf.append(fc)
        nit = self.spec.get("nitidez", "auto")
        if nit is not False and f > 1.06 and not self.preview:   # pre-enfoque en la fuente (como la v2 al ampliar)
            a = 0.6 if nit is True else min(0.6, (f - 1.0) * 0.5)
            vf.append(f"format=yuv420p,unsharp=5:5:{a:.3f}:3:3:0")
        rgb = "in_color_matrix=auto:in_range=auto:out_range=pc:flags=accurate_rnd+full_chroma_int"
        look = self.spec.get("look") or {}
        lut, g = "", None
        if not color.neutro(look):
            fu0 = {"tipo": self.tipo, "ruta": sh.src, "ss": float(sh.ss), "vel": float(sh.vel or 1.0),
                   "rampa": list(sh.ramp) if sh.ramp else None, "congelar": bool(sh.freeze), "fps": fps_src,
                   "ancho_dec": wc, "alto_dec": hc, "n_total": ntot, "v_off": voff,
                   "filtro": ",".join(vf + [f"scale={wc}:{hc}:{rgb}", "format=rgb24"])}
            g = self._balance_auto(fu0, t_fuente_rel) if look.get("balance") == "auto" else \
                color.ganancias_balance(look.get("balance"))
            lut = color.filtro_ffmpeg(look, cache_dir, self.plan.base_dir, g)
        if lut and wd * hd > wc * hc:   # look por píxel a resolución de FUENTE (antes de subirla), luego Lanczos
            vf += [f"scale={wc}:{hc}:{rgb}", "format=gbrp", lut, f"scale={wd}:{hd}:flags=lanczos+accurate_rnd"]
        elif lut:                       # se baja (vista previa, fuentes grandes): primero bajar, luego el look
            vf += [f"scale={wd}:{hd}:{rgb.replace('flags=', 'flags=lanczos+')}", "format=gbrp", lut]
        else:
            vf.append(f"scale={wd}:{hd}:{rgb.replace('flags=', 'flags=lanczos+')}")
        vf.append("format=rgb24")
        fu = {"tipo": self.tipo, "ruta": sh.src, "ss": float(sh.ss), "vel": float(sh.vel or 1.0),
              "rampa": list(sh.ramp) if sh.ramp else None, "congelar": bool(sh.freeze), "fps": fps_src,
              "ancho": wc, "alto": hc, "ancho_dec": wd, "alto_dec": hd, "n_total": ntot, "v_off": voff,
              "filtro": ",".join(vf)}
        if g is not None:
            fu["ganancias"] = list(g)
        return fu

    def _balance_auto(self, fu: dict, t_fuente_rel) -> tuple:
        from . import color
        from .compositor import Decodificador, k_fuente
        muestras = []
        dec = Decodificador(fu, 0)
        try:
            for n in sorted({0, self.frames // 2, max(0, self.frames - 1)}):
                try:
                    muestras.append(dec.unico(k_fuente(n, fu, self.fps)))
                except Exception:  # noqa: BLE001
                    pass
        finally:
            dec.cerrar()
        return color.ganancias_balance("auto", muestras)

    def _dur_src(self) -> float:
        from .compositor import t_fuente_rel
        return t_fuente_rel(self.dur, {"vel": self.sh.vel, "rampa": self.sh.ramp, "congelar": self.sh.freeze}) + 0.5

    def _original(self) -> str:
        """Ruta original (antes del proxy de ingesta) para buscar `<video>.eventos.json` de A2."""
        src = self.sh.src or ""
        meta = os.path.splitext(src)[0] + ".json"
        if os.path.basename(os.path.dirname(src)) == "ingesta" and os.path.exists(meta):
            try:
                with open(meta, encoding="utf-8") as fh:
                    return json.load(fh).get("fuente") or src
            except (OSError, ValueError):
                return src
        return src

    # ------------------------------------------------------------ proveedores
    def _camara(self, fu: dict) -> dict:
        if self.tipo != "video" and self.tipo != "imagen":
            return {"modo": "identidad"}
        cam = {"modo": "g", "spec": self.cam_spec, "pista": None, "eventos_accion": None}
        if self.tipo != "video":
            return cam
        try:
            from videostudio import camara
        except ImportError:
            return cam
        try:
            cam["pista"] = camara.pista(self.sh.src, float(self.sh.ss), self._dur_src(), float(self.fps),
                                        self.cache.raiz, sujeto=str(self.cam_spec.get("sujeto") or "cara"))
        except Exception as e:  # noqa: BLE001
            self.avisos.append(f"{self.sh.ref}: no se pudo seguir al sujeto ({e}); cámara sin seguimiento")
        if self.sh.recorte and cam.get("pista"):   # recorte asimétrico: G necesita la ventana real (px de fuente)
            try:
                from videostudio.engine.recorte import bordes
                w0, h0 = int(cam["pista"]["ancho"]), int(cam["pista"]["alto"])
                l, t, r, b = bordes(self.sh.recorte, w0, h0)
                cam["recorte_px"] = [l, t, w0 - l - r, h0 - t - b]
            except Exception as e:  # noqa: BLE001
                self.avisos.append(f"{self.sh.ref}: recorte sin medidas para la cámara ({e})")
        ev = os.path.splitext(self._original())[0] + ".eventos.json"
        if os.path.exists(ev):
            try:
                with open(ev, encoding="utf-8") as fh:
                    cam["eventos_accion"] = json.load(fh)
            except (OSError, ValueError):
                pass
        return cam

    def _persona(self, fu: dict) -> dict:
        from .compositor import k_fuente, t_fuente_rel
        out = {"indice": None, "freeze": []}
        if not self._usa_persona():
            return out
        p = self.spec.get("persona") or {}
        try:
            from videostudio import recortes
            out["indice"] = recortes.preparar(self.sh.src, float(self.sh.ss), self._dur_src(), float(self.fps),
                                              self.cache.raiz, calidad="video")
        except ImportError:
            out["indice"] = None
        except Exception as e:  # noqa: BLE001
            self.avisos.append(f"{self.sh.ref}: no se pudo recortar a la persona ({e})")
            out["indice"] = None
        for i, fz in enumerate(p.get("freeze") or []):
            if not isinstance(fz, dict):
                continue
            if fz.get("cue") is not None:
                c = self.pc.cues_por_id.get(fz["cue"])
                if not c or c.get("t") is None:
                    self.avisos.append(f"{self.sh.ref}.cuadro.persona.freeze[{i}]: cue '{fz['cue']}' sin resolver")
                    continue
                ta = float(c["t"]) + float(fz.get("desfase", 0.0) or 0.0)
            elif "t" in fz:            # t = s de SALIDA (absoluto), como los demás anclajes del plan (H)
                ta = float(fz["t"] or 0.0) + float(fz.get("desfase", 0.0) or 0.0)
            else:                      # en = s desde el inicio de la toma
                ta = self.t0 + float(fz.get("en", 0.0) or 0.0)
            tb = ta + float(fz.get("dur", 0.5) or 0.5)
            if tb <= self.t0 or ta >= self.t0 + self.dur:
                continue
            nf = max(0, min(self.frames - 1, int(round((ta - self.t0) * self.fps))))
            t_src = float(self.sh.ss) + t_fuente_rel(nf / self.fps, fu)
            idx_fz = None
            if fz.get("estilo", "sticker") != "sin_recorte":
                try:   # máscara en ALTA del cuadro congelado (contorno limpio, sin halo), cacheada por H
                    from videostudio import recortes
                    idx_fz = recortes.freeze(self.sh.src, t_src, self.cache.raiz)
                except ImportError:
                    idx_fz = None
                except Exception as e:  # noqa: BLE001
                    self.avisos.append(f"{self.sh.ref}.cuadro.persona.freeze[{i}]: sin recorte en alta ({e})")
                    idx_fz = None
            out["freeze"].append({"t0": round(max(ta, self.t0), 6), "t1": round(tb, 6), "n0": nf,
                                  "k": k_fuente(nf, fu, self.fps), "t_src": t_src,
                                  "indice": idx_fz if idx_fz and idx_fz.get("n") else None,
                                  "estilo": {k: v for k, v in fz.items()
                                             if k not in ("cue", "t", "en", "dur", "desfase", "nota", "id")}})
        return out

    def _golpes(self, it: dict) -> list:
        """Golpes (cues tipo golpe/remate/logo) dentro del ítem, en segundos LOCALES al ítem."""
        out = []
        for c in self.pc.cues:
            t = c.get("t")
            if t is not None and it["t_in"] <= float(t) < it["t_out"] and str(c.get("tipo", "golpe")) in (
                    "golpe", "remate", "logo", "titulo", "whip"):
                out.append(round(float(t) - it["t_in"], 4))
        return out

    def _capa_html(self, it: dict, el) -> dict | None:
        """Capa de un elemento `grafico` (html, S1) vía `taller.render_capa` (resuelve los defectos de sus
        parámetros), cacheada por ítem completo en `<caché>/cuadro/capas/<hash>/` (la comparten las tomas que toca)."""
        from videostudio.engine.cache import clave
        from videostudio import taller
        params = dict(it.get("params") or {})
        if it.get("fuente_texto") == "linea":
            params["trozos"] = self.pc.trozos_de(it)
        dur = round(it["t_out"] - it["t_in"], 6)
        sm = 1 if self.preview else 2
        hk = clave("capa_html", getattr(el, "huella", "") or it.get("_huella"), getattr(el, "ref", it["elemento"]),
                   params, self.W, self.H, self.fps, dur, sm, self.preview)
        d = os.path.join(self.cache.raiz, "cuadro", "capas", hk)
        man = os.path.join(d, "capa.json")
        with _CAPA_LOCKS.setdefault(hk, threading.Lock()):
            if not os.path.exists(man):
                os.makedirs(d, exist_ok=True)
                r = taller.render_capa(el, params, W=self.W, H=self.H, fps=self.fps, dur=dur, salida=d,
                                       supermuestreo=sm, vista_previa=self.preview, base_dir=self.plan.base_dir,
                                       semilla=int(hk[:8], 16))
                if isinstance(r, dict) and not os.path.exists(man):
                    rr = dict(r)
                    rr.setdefault("_dir", d)
                    return rr
        return {"_ruta": man} if os.path.exists(man) else None

    def _capa_fondo_fx(self, it: dict) -> dict | None:
        """GLSL/ffmpeg de tipo fondo: se dibuja sobre negro con la maquinaria de efectos → capa opaca (mp4)."""
        from videostudio.engine import ffmpeg as ff
        from videostudio.engine.cache import Cache, clave
        try:
            from videostudio.efectos.compilar import Compilacion
            from videostudio.efectos.integracion import PlanFx
            from videostudio.efectos.nucleo import Inst, buscar, resolver_params
            from videostudio.engine.plan import Toma
        except ImportError:
            return None
        dur = round(it["t_out"] - it["t_in"], 6)
        golpes = self._golpes(it)
        hk = clave("capa_fondo", it["elemento"], it.get("_huella"), it.get("params"), self.W, self.H, self.fps, dur,
                   self.venc, golpes)
        d = os.path.join(self.cache.raiz, "cuadro", "capas")
        os.makedirs(d, exist_ok=True)
        out = os.path.join(d, hk + ".mp4")
        n = int(round(dur * self.fps))
        el = None
        try:
            from videostudio import taller
            el = taller.resolver(it["elemento"], self.plan.base_dir)
        except Exception:  # noqa: BLE001
            el = None
        with _CAPA_LOCKS.setdefault(hk, threading.Lock()):
            if not os.path.exists(out) and el is not None and str(getattr(el, "tipo", "")) == "fondo":
                r = taller.render_capa(el, it.get("params") or {}, W=self.W, H=self.H, fps=self.fps, dur=dur,
                                       salida=out, golpes=golpes, venc=self.venc)
                n = int((r or {}).get("n") or n)
            elif not os.path.exists(out):   # efecto defx/1 usado como fondo: maquinaria de efectos sobre negro
                ef = buscar(it["elemento"])
                ps = dict(it.get("params") or {})
                ps["desde"], ps["hasta"] = 0.0, dur
                p = resolver_params(ef, ps, f"plan.graficos[{it.get('_i', '?')}]")
                sh_n = Toma(d=dur, negro=True, ref=f"graficos.{it['id']}")
                pf = self.pf or PlanFx(self.plan, self.cache.raiz)
                comp = Compilacion(pf.contexto(sh_n, dur, it["t_in"]), [Inst(ef, p, 0.0, dur, "fondo", "",
                                                                               t_global0=it["t_in"])]).aplicar()
                from videostudio.efectos.nucleo import preparar_archivo
                for ruta, gen in comp.preparar:
                    preparar_archivo(ruta, gen)
                fc = comp.filtro(sh_n, dur, self.W, self.H, self.fps)
                from videostudio.plugins import args_vulkan
                tmp = Cache.tmp_de(out)
                ff.run(args_vulkan(fc) + ["-f", "lavfi", "-i", "anullsrc"] +
                       [a for e in comp.entradas for a in e] + ["-filter_complex", fc, "-map", "[p0]", "-an"] +
                       self.venc + ["-r", str(self.fps), "-frames:v", str(n), tmp],
                       desc=f"fondo {it['id']}")
                Cache.publicar(tmp, out)
        return {"archivo": out, "W": self.W, "H": self.H, "fps": self.fps, "n": n, "alfa": "opaco"}

    def _capas(self, persona: dict) -> list:
        out = []
        hay_mascara = bool(persona.get("indice"))
        for it in self.items:
            m = self._motores.get(it["id"])
            plano = it.get("plano", "delante")
            if m in ("glsl", "ffmpeg", "js") and plano != "fondo":
                continue   # 2.ª pasada
            if m in ("sonido",):
                continue
            if plano == "post" and m not in ("py",):
                continue
            if plano == "detras_persona" and not hay_mascara:
                self.avisos.append(f"graficos '{it['id']}': sin recorte de persona, 'detras_persona' se dibuja "
                                   "delante")
                plano = "delante"
            if plano == "fondo" and self.tipo != "negro" and not hay_mascara:
                self.avisos.append(f"graficos '{it['id']}': un fondo solo se ve en tomas negras o con recorte de "
                                   "persona; se omite")
                continue
            base = {"id": it["id"], "plano": plano, "t_in": it["t_in"], "t_out": it["t_out"],
                    "modo": it.get("modo", "normal"), "opacidad": float(it.get("opacidad", 1.0)),
                    "params": it.get("params") or {}}
            if m == "py":
                try:
                    from videostudio import taller
                    el = taller.resolver(it["elemento"], self.plan.base_dir)
                    out.append({**base, "filtro_py": el.carpeta})
                except Exception as e:  # noqa: BLE001
                    self.avisos.append(f"graficos '{it['id']}': {e}")
                continue
            if m in ("glsl", "ffmpeg", "js"):
                try:
                    man = self._capa_fondo_fx(it)
                except Exception as e:  # noqa: BLE001
                    self.avisos.append(f"graficos '{it['id']}': el fondo no se pudo dibujar ({e})")
                    man = None
                if man:
                    out.append({**base, "manifiesto": man})
                continue
            if m != "html":
                self.avisos.append(f"graficos '{it['id']}': '{it['elemento']}' no está instalado o no es un "
                                   "gráfico; se omite")
                continue
            try:
                from videostudio import taller
                el = taller.resolver(it["elemento"], self.plan.base_dir)
                man = self._capa_html(it, el)
            except Exception as e:  # noqa: BLE001
                self.avisos.append(f"graficos '{it['id']}': no se pudo dibujar ({e})")
                man = None
            if not man:
                continue
            man = man.get("_ruta") or man
            out.append({**base, "manifiesto": man, "_item": it})
        return out

    def _colocar(self, capas: list, cam) -> None:
        """Matriz de colocación (zona / escala / lejos de las caras) por capa; cajas de texto en coordenadas de salida."""
        from . import capas as CP
        from . import zonas as Z
        ocupados = []      # (t_in, t_out, caja): el karaoke aparta su lugar y los títulos no se le enciman
        for c in sorted(capas, key=lambda x: 0 if (x.get("_item") or {}).get("fuente_texto") == "linea" else 1):
            it = c.pop("_item", None)
            if not c.get("manifiesto") or it is None:
                continue
            lc = CP.lector(c["manifiesto"])
            m = lc.m
            n_capa = max(1, int(lc.n or 1))
            # caja del contenido: la del manifiesto (unión) o la del alfa en 3 cuadros
            cajas = [b for b in (m.get("cajas") or []) if isinstance(b, dict)]
            if cajas:
                x0 = min(b["x"] for b in cajas)
                y0 = min(b["y"] for b in cajas)
                x1 = max(b["x"] + b["w"] for b in cajas)
                y1 = max(b["y"] + b["h"] for b in cajas)
                caja = [x0, y0, x1 - x0, y1 - y0]
            else:
                caja = None
                for k in sorted({0, n_capa // 2, max(0, n_capa - 1)}):
                    im = lc.cuadro_u8(k)
                    bb = CP.caja_alfa(im) if im is not None else None
                    if bb:
                        bn = [bb[0] / lc.W, bb[1] / lc.H, bb[2] / lc.W, bb[3] / lc.H]
                        if caja is None:
                            caja = bn
                        else:
                            xa, ya = min(caja[0], bn[0]), min(caja[1], bn[1])
                            xb = max(caja[0] + caja[2], bn[0] + bn[2])
                            yb = max(caja[1] + caja[3], bn[1] + bn[3])
                            caja = [xa, ya, xb - xa, yb - ya]
            c["cajas"] = [{**b} for b in cajas]
            esc = float(it.get("escala", 1.0) or 1.0)
            zona = it.get("zona")
            evitar = bool(it.get("evitar_caras", False))
            ta, tb = float(it["t_in"]), float(it["t_out"])
            textos_ocupados = [b for a, f, b in ocupados if a < tb - 0.05 and f > ta + 0.05]
            con_texto = c["plano"] in ("texto", "delante") and any(b.get("tipo", "texto") == "texto" for b in cajas)
            choca = caja is not None and c["plano"] in ("texto", "delante") and (con_texto or c["plano"] == "texto") and any(
                Z._inter(caja, b) > 0.08 * min(caja[2] * caja[3], b[2] * b[3]) for b in textos_ocupados)
            # un adorno chico delante de la persona tampoco le tapa la cara
            adorno = (caja is not None and c["plano"] == "delante" and not con_texto and caja[2] * caja[3] < 0.5
                      and zona in (None, "auto", "centro"))
            if caja is None or (zona in (None, "auto") and abs(esc - 1) < 1e-6 and not evitar and not choca and not adorno):
                if caja is not None and (c["plano"] == "texto" or con_texto):
                    ocupados.append((ta, tb, caja))
                continue
            caras = []
            if (evitar or choca or adorno) and cam is not None:
                na = max(0, int((it["t_in"] - self.t0) * self.fps))
                nb = min(self.frames, int(math.ceil((it["t_out"] - self.t0) * self.fps)))
                for n in range(na, max(na + 1, nb), 3):
                    try:
                        caras += list(cam.en(n).get("caras") or [])
                    except Exception:  # noqa: BLE001
                        break
            w, h = caja[2] * esc, caja[3] * esc
            if adorno and not choca and Z.sobre_caras(caja, caras) < 0.15 and zona in (None, "auto") and abs(esc - 1) < 1e-6:
                continue
            z = Z.Zonas(caras=caras, cajas_texto=textos_ocupados, segura=Z.segura_de(self.W, self.H, (
                (self.plan.raw or {}).get("proyecto") or {}).get("plataforma")))
            if zona in (None, "auto"):
                cy = caja[1] + caja[3] / 2
                pref = "arriba" if cy < 0.36 else ("abajo" if cy > 0.62 else "centro")
                if not choca and Z.sobre_caras([caja[0] + (caja[2] - w) / 2, caja[1] + (caja[3] - h) / 2, w, h], caras) < 0.02:
                    x, y = caja[0] + (caja[2] - w) / 2, caja[1] + (caja[3] - h) / 2
                else:
                    x, y = Z.colocar((w, h), pref, z, self.W, self.H)
            else:
                x, y = Z.colocar((w, h), zona, z, self.W, self.H)
            if con_texto or c["plano"] == "texto":      # si aun así roza otro texto o la cara, un poco más chico
                def _mal(bx):
                    return (max((Z._inter(bx, b) for b in textos_ocupados), default=0.0) / max(bx[2] * bx[3], 1e-6) > 0.03
                            or Z.sobre_caras(bx, caras) > 0.06)
                for f in (0.88, 0.76, 0.66):
                    if not _mal((x, y, w, h)) or isinstance(zona, (list, tuple)) or it.get("fuente_texto") == "linea":
                        break
                    w, h = caja[2] * esc * f, caja[3] * esc * f
                    x, y = Z.colocar((w, h), zona if zona not in (None, "auto") else pref, z, self.W, self.H)
                esc *= w / max(caja[2] * esc, 1e-9)
            # M lleva la caja del contenido (px de la capa) a (x, y, w, h) normalizados de la salida
            sx, sy = esc * self.W / lc.W * (lc.W / self.W), esc * self.H / lc.H * (lc.H / self.H)
            ax, ay = esc * self.W / lc.W, esc * self.H / lc.H
            tx = x * self.W - caja[0] * lc.W * ax
            ty = y * self.H - caja[1] * lc.H * ay
            c["M"] = [[ax, 0.0, tx], [0.0, ay, ty]]
            dx, dy = x - caja[0] * sx, y - caja[1] * sy
            c["cajas"] = [{**b, "x": b["x"] * sx + dx, "y": b["y"] * sy + dy, "w": b["w"] * sx, "h": b["h"] * sy}
                          for b in cajas]
            if not c["cajas"] and c["plano"] == "texto":
                c["cajas"] = [{"n0": 0, "n1": 1 << 30, "x": x, "y": y, "w": w, "h": h, "tipo": "texto"}]
            if c["plano"] == "texto" or con_texto:
                ocupados.append((ta, tb, [x, y, w, h]))

    def tarea(self, carpeta: str) -> dict:
        """Prepara los proveedores y arma la tarea (`deveyes-tarea-cuadro/1`) que leen los trabajadores."""
        from .compositor import resolver_camara
        cache_dir = self.cache.raiz
        fu = self._fuente(cache_dir)
        cam = self._camara(fu)
        persona = self._persona(fu)
        look = self.spec.get("look") or {}
        # semilla estable de la toma (grano, ruido de la luz): NO depende del tamaño de tramo ni de los trabajadores
        from videostudio.engine.cache import clave
        semilla = int(clave("semilla", self.gi, self.k, round(self.t0, 6), self.sh.ss,
                            os.path.basename(self.sh.src or ""))[:8], 16) & 0x7FFFFFFF
        t = {"formato": "deveyes-tarea-cuadro/1", "clave": self.key, "W": self.W, "H": self.H, "fps": self.fps,
             "n_cuadros": self.frames, "t0_salida": self.t0, "dur": self.dur, "preview": self.preview,
             "escala": self.escala, "semilla": semilla, "tramo": self.tramo, "venc": self.venc,
             "proyecto_dir": self.plan.base_dir, "cache_dir": cache_dir, "fuente": fu, "camara": cam,
             "persona": persona, "look": {"vineta": look.get("vineta"), "nitidez": self.spec.get("nitidez", "auto"),
                                             "interpolacion": self.spec.get("interpolacion")},
             "desenfoque_movimiento": self.spec.get("desenfoque_movimiento") or {},
             "grano": self.spec.get("grano"), "cues": self.cues,
             "luz": {"eventos": self.luz_ev, "proteger": self.pc.proteger},
             "final": {} if self.fx is not None else {"blur": self.sh.blur, "dark": self.sh.dark},
             "plan_raw": {k: v for k, v in (self.plan.raw or {}).items() if k not in ("secuencias",)}}
        capas = self._capas(persona)
        if capas:
            cam_obj = resolver_camara(t, None, self.avisos) if any(
                c.get("_item", {}).get("evitar_caras") for c in capas) else None
            self._colocar(capas, cam_obj)
        t["capas"] = capas
        return t

    # ------------------------------------------------------------ render
    def render(self):
        from videostudio.engine import procesos
        from videostudio.engine.cache import Cache
        procesos.comprobar()
        carpeta = os.path.join(self.cache.raiz, "cuadro", self.key)
        os.makedirs(carpeta, exist_ok=True)
        ruta_t = os.path.join(carpeta, "tarea.json")
        tarea = self.tarea(carpeta)
        tmp_t = ruta_t + f".tmp{os.getpid()}"
        with open(tmp_t, "w", encoding="utf-8") as fh:
            json.dump(tarea, fh, ensure_ascii=False, default=_json_default)
        os.replace(tmp_t, ruta_t)
        from .trabajador import ruta_tramo
        K = max(1, int(math.ceil(self.frames / float(self.tramo))))
        self._correr(ruta_t, carpeta, K)
        tramos = [ruta_tramo(carpeta, k) for k in range(K)]
        tmp = Cache.tmp_de(self.out)
        inter = tramos[0] if K == 1 else self._concat(tramos, carpeta)
        if self.fx is not None:
            self._segunda_pasada(inter, tmp)
        else:
            shutil.copyfile(inter, tmp)
        Cache.publicar(tmp, self.out)
        try:   # cajas de texto/gráficos y caras en tiempo de SALIDA, junto a la toma en caché (para el crítico, P)
            self._escribir_revision(tarea)
        except Exception as e:  # noqa: BLE001  (nunca tumba la toma)
            self.avisos.append(f"{self.sh.ref}: no se pudo exportar cajas/caras para el crítico ({e})")
        self._guardar_avisos(carpeta)
        for a in self.avisos:   # como engine/video.py: los avisos de la toma salen en el registro del render
            print(f"   aviso: {a}")
        if os.environ.get("DEVEYES_CUADRO_CONSERVAR") != "1":
            shutil.rmtree(carpeta, ignore_errors=True)

    @property
    def ruta_revision(self) -> str:
        """`<caché>/tomas/<clave>.revision.json` (deveyes-revision-toma/1): cajas y caras de esta toma, en s de salida.
        engine/render.py las junta de todas las tomas y pipeline/pasos.py escribe ia/revision/{cajas,caras}.json."""
        return os.path.splitext(self.out)[0] + ".revision.json"

    def _escribir_revision(self, tarea: dict) -> None:
        a, b = self.t0, self.t0 + self.dur
        cajas = []
        for c in tarea.get("capas") or []:
            ti, to = float(c.get("t_in", a)), float(c.get("t_out", b))
            for bx in c.get("cajas") or []:
                t0 = max(a, ti + int(bx.get("n0", 0)) / float(self.fps))
                t1 = min(b, to, ti + (int(min(bx.get("n1", 1 << 30), 1 << 20)) + 1) / float(self.fps))
                if t1 <= t0 + 1e-6:
                    continue
                it = next((x for x in self.items if x.get("id") == c.get("id")), {})
                fila = {"t0": round(t0, 4), "t1": round(t1, 4),
                        "caja": [round(float(bx[k]), 4) for k in ("x", "y", "w", "h")],
                        "tipo": str(bx.get("tipo") or "grafico"), "plano": c.get("plano"),
                        "ref": f"/graficos/{it.get('_i')}" if it.get("_i") is not None else str(c.get("id")),
                        "id": c.get("id"), "elemento": it.get("elemento")}
                cajas.append(fila)
        caras = []
        if self.tipo == "video":
            from .compositor import resolver_camara
            cam = resolver_camara(tarea, None, [])
            paso = max(1, int(round(self.fps / 4.0)))
            for n in range(0, self.frames, paso):
                try:
                    cc = [[round(float(v), 4) for v in x] for x in (cam.en(n).get("caras") or [])]
                except Exception:  # noqa: BLE001
                    break
                caras.append({"t": round(self.t0 + n / float(self.fps), 4), "cajas": cc})
        d = {"formato": "deveyes-revision-toma/1", "t0": round(a, 4), "t1": round(b, 4), "cajas": cajas, "caras": caras}
        tmp = self.ruta_revision + f".tmp{os.getpid()}"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(d, fh, ensure_ascii=False)
        os.replace(tmp, self.ruta_revision)

    def _guardar_avisos(self, carpeta):
        avisos = list(self.avisos)
        for f in sorted(os.listdir(carpeta)) if os.path.isdir(carpeta) else []:
            if f.endswith(".mp4.json"):
                try:
                    with open(os.path.join(carpeta, f), encoding="utf-8") as fh:
                        avisos += json.load(fh).get("avisos") or []
                except (OSError, ValueError):
                    pass
        self.avisos = list(dict.fromkeys(avisos))

    def _correr(self, ruta_t: str, carpeta: str, K: int):
        """Reparte los tramos que faltan entre trabajadores (contiguos), con reintento y cancelación."""
        from videostudio.engine import procesos
        from .trabajador import ruta_tramo
        faltan = [k for k in range(K) if not os.path.exists(ruta_tramo(carpeta, k))]
        if not faltan:
            return
        J = min(jobs_cuadro(), len(faltan))
        corridas = [faltan[i * len(faltan) // J:(i + 1) * len(faltan) // J] for i in range(J)]
        corridas = [c for c in corridas if c]
        intentos = {k: 0 for k in faltan}
        sem = _semaforo()
        vivos = []   # (proc, corrida, log)
        env = dict(os.environ)
        env["PYTHONPATH"] = _RAIZ + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        pend = list(corridas)
        try:
            while pend or vivos:
                procesos.comprobar()
                while pend and sem.acquire(timeout=0.05):
                    run = [k for k in pend.pop(0) if not os.path.exists(ruta_tramo(carpeta, k))]
                    if not run:
                        sem.release()
                        continue
                    e = dict(env)
                    if any(intentos[k] > 0 for k in run):
                        e["DEVEYES_CUADRO_CPU"] = "1"
                    log = os.path.join(carpeta, f"trabajador_{run[0]:04d}_{intentos[run[0]]}.log")
                    fh = open(log, "wb")
                    try:
                        p = procesos.popen([sys.executable, "-m", "videostudio.cuadro.trabajador", ruta_t] +
                                           [str(k) for k in run], cwd=_RAIZ, env=e, stdout=fh, stderr=fh,
                                           stdin=subprocess.DEVNULL, creationflags=_NO_WINDOW)
                    except BaseException:
                        fh.close()
                        sem.release()
                        raise
                    vivos.append((p, run, fh, log))
                    procesos.comprobar()
                for item in list(vivos):
                    p, run, fh, log = item
                    if p.poll() is None:
                        continue
                    vivos.remove(item)      # antes de soltar el semáforo: si algo truena después, no se suelta dos veces
                    fh.close()
                    procesos.quitar(p)
                    sem.release()
                    resto = [k for k in run if not os.path.exists(ruta_tramo(carpeta, k))]
                    if not resto:
                        continue
                    procesos.comprobar()
                    k0 = resto[0]
                    intentos[k0] += 1
                    if intentos[k0] > 2:
                        raise RuntimeError(self._error_tramo(carpeta, k0, log))
                    pend.append(resto)
                if vivos and not pend:
                    time.sleep(0.05)
        except BaseException:
            _matar_rapido([p for p, _, _, _ in vivos])
            for p, run, fh, log in vivos:
                try:
                    fh.close()
                except Exception:  # noqa: BLE001
                    pass
                procesos.quitar(p)
                sem.release()
            raise

    def _error_tramo(self, carpeta: str, k: int, log: str) -> str:
        ej = os.path.join(carpeta, f"tramo_{k:04d}.error.json")
        msg = ""
        if os.path.exists(ej):
            try:
                with open(ej, encoding="utf-8") as fh:
                    msg = json.load(fh).get("error", "")
            except (OSError, ValueError):
                pass
        if not msg and os.path.exists(log):
            try:
                with open(log, "rb") as fh:
                    msg = fh.read()[-800:].decode("utf-8", "replace")
            except OSError:
                pass
        n0 = k * self.tramo
        return (f"{self.sh.ref}: la toma por cuadro falló en el tramo {k} (cuadros {n0}–"
                f"{min(self.frames, n0 + self.tramo) - 1}) tras 3 intentos: {msg.strip()[-600:]}")

    def _concat(self, tramos: list, carpeta: str) -> str:
        from videostudio.engine import ffmpeg as ff
        lista = os.path.join(carpeta, "tramos.txt")
        with open(lista, "w", encoding="utf-8") as fh:
            for p in tramos:
                fh.write("file '" + p.replace("\\", "/").replace("'", "'\\''") + "'\n")
        out = os.path.join(carpeta, "intermedio.mp4")
        ff.run(["-f", "concat", "-safe", "0", "-i", lista, "-c", "copy", "-an", "-movflags", "+faststart", out],
               desc=f"unión de tramos ({self.sh.ref})")
        return out

    def _segunda_pasada(self, entrada: str, salida: str):
        from videostudio.engine import ffmpeg as ff
        fx = self.fx
        from videostudio.efectos.nucleo import preparar_archivo
        for ruta, gen in fx.preparar:
            preparar_archivo(ruta, gen)
        fc = fx.filtro(self.sh2, self.dur, self.W, self.H, self.fps)
        if not fx.cam.activa:   # cámara identidad: sin el zoompan (evita un remuestreo doble)
            zp, _, _ = fx._zoompan(self.sh2, int(round(self.dur * self.fps)), self.W, self.H, self.fps)
            fc = fc.replace(f"scale={self.W * 2}:{self.H * 2}:flags=lanczos,{zp},", "")
        from videostudio.plugins import args_vulkan
        fcf = salida + ".fc.txt"
        with open(fcf, "w", encoding="utf-8") as fh:
            fh.write(fc)
        try:
            ff.run(args_vulkan(fc) + ["-i", entrada] + [a for e in fx.entradas for a in e] +
                   ["-/filter_complex", fcf, "-map", "[p0]", "-an"] + self.venc +
                   ["-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                    "-r", str(self.fps), "-frames:v", str(self.frames), salida], desc=f"efectos de {self.sh.ref}")
        finally:
            if os.path.exists(fcf):
                os.remove(fcf)


def _matar_rapido(procs: list) -> None:
    """Mata los trabajadores al instante (TerminateProcess). Sus ffmpeg terminan solos en milisegundos: el
    decodificador al escribir en una tubería sin lector y el codificador al recibir fin de entrada. (`taskkill /T`, que
    usa `engine.procesos.cancelar`, tarda ~1 s por proceso en una máquina cargada; buscar los hijos con psutil, otro
    tanto.)"""
    from videostudio.engine import procesos
    for p in procs:
        if p.poll() is not None:
            continue
        try:
            p.kill()
        except OSError:
            procesos.matar_arbol(p.pid)


def _json_default(o):
    try:
        import numpy as np
        if isinstance(o, np.ndarray):
            return o.tolist()
        if isinstance(o, (np.floating, np.integer)):
            return o.item()
    except ImportError:
        pass
    if dataclasses.is_dataclass(o):
        return dataclasses.asdict(o)
    if hasattr(o, "a_dict"):
        return o.a_dict()
    return str(o)
