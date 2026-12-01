# -*- coding: utf-8 -*-
"""`capturar(url, carpeta_proyecto)`: de una LIGA (web app, PWA o repo de GitHub) a capturas, recorridos grabados,
marca y la ficha del programa. Todo queda en `<proyecto>\\programa\\` y las copias chicas para la IA en
`<proyecto>\\ia\\programa\\`. No agrega medios al proyecto: eso es `integrar.integrar()`.

    from videostudio.programa import capturar
    ficha = capturar("https://miapp.com", r"C:\\...\\proyectos\\Mi_video",
                     progreso=lambda f, d: print(f"{f:.0%} {d}"), opciones={"dur_recorrido": 8})

Opciones (todas opcionales): vistas ["movil","escritorio"], recorrido (True), dur_recorrido (8 s, máx. 20; un
recorrido con acciones puede alargarse hasta 30 s si su guion lo pide), usar (True: el recorrido USA el programa con
el guion automático de `heuristicas.py`; False = solo bajar y pasar el cursor), guion (None, una lista de pasos para
todas las vistas o {"movil": [...], "escritorio": [...]}: `guion.py`), dsf_movil (3, 2-3: 390 px → 1170 px),
dsf_escritorio (2, 1-3: 1440 px → 2880 px), paginas (4 internas, máx. 10), secciones (3 al bajar en celular),
acciones ([] ver acciones.py: entrar con una cuenta de demo ANTES de capturar), timeout_s (30 por página),
tiempo_max_s (420 en total; lo opcional se salta al pasarse), reloj_falso (True), cursor (True, escritorio),
ocultar_cookies (True), pagina_completa (True), gpu (True), idioma ("es-MX"), github_gh (True: usar `gh auth token`
para repos privados).
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import shutil
import time
import urllib.parse

from . import acciones as A
from . import capturas as C
from . import ficha as F
from . import guion as GU
from . import marca_web as M
from . import salud as SA
from .seguridad import Guardia, UrlNoPermitida, texto_seguro, validar_url

DEFECTOS = {"vistas": ["movil", "escritorio"], "recorrido": True, "dur_recorrido": 8.0, "paginas": 4,
            "secciones": 3, "acciones": [], "timeout_s": 30.0, "tiempo_max_s": 420.0, "reloj_falso": True,
            "cursor": True, "ocultar_cookies": True, "pagina_completa": True, "gpu": True, "idioma": "es-MX",
            "github_gh": True, "usar": True, "guion": None, "dsf_movil": 3.0, "dsf_escritorio": 2.0}
SUBCARPETAS = ("capturas", "recorridos", "logos", "github")
ANCHO_RECORRIDO = {"movil": 1170, "escritorio": 1920}       # con la densidad por defecto (3 y 2)


def ancho_recorrido(vista: str, dsf: float) -> int:
    """Ancho del video del recorrido: celular = 390 px × densidad (1170 a 3x); escritorio = 1920 (o menos si la
    densidad no alcanza: nunca más que la densidad real)."""
    from .navegador import VISTAS
    css = VISTAS[vista]["ancho"]
    return int(css * dsf) // 2 * 2 if vista == "movil" else min(1920, int(css * dsf) // 2 * 2)
AVISO_LOGIN = ("La página pide iniciar sesión (hay un campo de contraseña). Para capturar lo de adentro dame una "
               "cuenta de DEMOSTRACIÓN con «acciones» o súbeme capturas; nunca uses datos reales de clientes.")


class CapturaError(RuntimeError):
    """La captura no se pudo hacer (mensaje en español sencillo)."""


def opciones_de(opciones: dict | None) -> dict:
    op = dict(DEFECTOS)
    for k, v in (opciones or {}).items():
        if k in DEFECTOS and v is not None:
            op[k] = v
    vistas = [v for v in (op["vistas"] if isinstance(op["vistas"], (list, tuple)) else [op["vistas"]])
              if v in ("movil", "escritorio")]
    op["vistas"] = list(dict.fromkeys(vistas)) or ["movil", "escritorio"]
    op["dur_recorrido"] = max(2.0, min(20.0, float(op["dur_recorrido"])))
    op["paginas"] = max(0, min(10, int(op["paginas"])))
    op["secciones"] = max(0, min(6, int(op["secciones"])))
    op["timeout_s"] = max(5.0, min(120.0, float(op["timeout_s"])))
    op["tiempo_max_s"] = max(30.0, min(1800.0, float(op["tiempo_max_s"])))
    op["acciones"] = A.normalizar(op["acciones"])
    op["guion"] = GU.normalizar_por_vista(op["guion"])          # lanza GuionError (ValueError) si no sirve
    op["usar"] = bool(op["usar"])
    op["dsf_movil"] = max(2.0, min(3.0, float(op["dsf_movil"])))
    op["dsf_escritorio"] = max(1.0, min(3.0, float(op["dsf_escritorio"])))
    return op


def _limpiar_previa(carpeta: str):
    """Borra lo de una captura anterior que NO esté usado como medio del proyecto (no rompe proyectos)."""
    base = F.carpeta_programa(carpeta)
    shutil.rmtree(os.path.join(base, ".nav"), ignore_errors=True)
    usados = set()
    try:
        with open(os.path.join(carpeta, "proyecto.json"), encoding="utf-8-sig") as fh:
            for m in json.load(fh).get("medios") or []:
                r = os.path.abspath(m.get("ruta", ""))
                usados.add(os.path.normcase(r))
                usados.add(os.path.normcase(os.path.splitext(r)[0] + ".eventos.json"))   # sus marcas van con él
    except (OSError, ValueError):
        pass
    for sub in SUBCARPETAS:
        d = os.path.join(base, sub)
        if not os.path.isdir(d):
            continue
        for n in os.listdir(d):
            r = os.path.join(d, n)
            if os.path.isfile(r) and os.path.normcase(os.path.abspath(r)) not in usados:
                try:
                    os.remove(r)
                except OSError:
                    pass


def _titulo_cercano(anclas: list[dict], y: float, vh: float) -> str:
    vis = [a for a in anclas or [] if y - vh * 0.05 <= a.get("y", 0) <= y + vh * 0.6 and a.get("t")]
    return vis[0]["t"] if vis else ""


class _Captura:
    def __init__(self, url, carpeta, op, progreso, cancelar, log):
        self.url = url
        self.carpeta = carpeta
        self.op = op
        self._progreso = progreso
        self._cancelar = cancelar
        self.log = log or (lambda m: None)
        self.t0 = time.perf_counter()
        self.guardia = Guardia()
        self.ficha = F.vacia(url)
        self.avisos = self.ficha["avisos"]
        self.base = F.carpeta_programa(carpeta)
        self.doms: dict[str, dict] = {}
        self.manifest = None
        self.tarde = False

    # ---------------------------------------------------------------- utilidades
    def ruta(self, *partes) -> str:
        r = os.path.join(self.base, *partes)
        os.makedirs(os.path.dirname(r), exist_ok=True)
        return r

    def progreso(self, f: float, detalle: str):
        if self._progreso:
            try:
                self._progreso(max(0.0, min(1.0, f)), detalle)
            except Exception:  # noqa: BLE001  (un error al informar no detiene la captura)
                pass

    def cancelado(self) -> bool:
        from videostudio.engine import procesos
        return procesos.cancelada() or bool(self._cancelar and self._cancelar())

    def comprobar(self):
        if self.cancelado():
            from videostudio.engine import procesos
            raise procesos.Cancelado()

    def hay_tiempo(self, que: str) -> bool:
        if time.perf_counter() - self.t0 <= self.op["tiempo_max_s"]:
            return True
        if not self.tarde:
            self.tarde = True
            self.avisos.append(f"Se acabó el tiempo máximo de la captura ({self.op['tiempo_max_s']:.0f} s): "
                               f"me salté {que} y lo que seguía.")
        return False

    def agregar_captura(self, ruta: str, vista: str, tipo: str, pagina: str, titulo: str, que: str, med: dict,
                        salud: dict | None = None):
        self.ficha["capturas"].append({"ruta": F.rel(self.carpeta, ruta), "vista": vista, "tipo": tipo,
                                       "pagina": pagina, "titulo": texto_seguro(titulo, 100),
                                       "que_muestra": texto_seguro(que, 120, comillas=False), "ancho": med.get("ancho"),
                                       "alto": med.get("alto"), **({"recortada": True} if med.get("recortada") else {}),
                                       **({"salud": dict(salud)} if salud else {})})

    def anotar_salud(self, salud: dict, que: str):
        """La salud de la página principal va a la ficha; si no está sana, un aviso HONESTO (no se esconde)."""
        if self.ficha.get("salud") is None:
            self.ficha["salud"] = dict(salud)
        if salud.get("estado") != "ok":
            aviso = f"{que} parece no estar bien ({SA.resumen(salud)}): revisa las capturas antes de usarlas."
            if aviso not in self.avisos:
                self.avisos.append(aviso)

    # ---------------------------------------------------------------- flujo
    def correr(self) -> dict:
        from . import github as G
        self.progreso(0.01, "revisando la liga")
        os.makedirs(self.base, exist_ok=True)
        _limpiar_previa(self.carpeta)
        url_web, marca = self.url, True
        repo = G.es_repo(self.url)
        if repo:
            self.ficha["tipo"] = "github"
            self.progreso(0.03, "leyendo el repo de GitHub")
            try:
                info = G.leer_repo(repo[0], repo[1], os.path.join(self.base, "github"), guardia=self.guardia,
                                   cancelar=self.cancelado, log=self.log, permitir_gh=bool(self.op["github_gh"]))
            except G.GithubError as e:
                raise CapturaError(str(e)) from None
            for im in info.get("imagenes") or []:
                im["ruta"] = F.rel(self.carpeta, im["ruta"])
                if im.get("video"):
                    im["video"] = F.rel(self.carpeta, im["video"])
            if info.get("tarjeta"):
                info["tarjeta"]["ruta"] = F.rel(self.carpeta, info["tarjeta"]["ruta"])
            self.ficha["github"] = info
            url_web, marca = info["url"], False
            if info.get("homepage"):
                try:
                    url_web, marca = validar_url(info["homepage"], guardia=self.guardia), True
                except UrlNoPermitida as e:
                    self.avisos.append(f"La página del proyecto ({texto_seguro(info['homepage'], 80)}) no se puede "
                                       f"capturar: {e}")
        self.progreso(0.08, "abriendo el navegador")
        self._web(url_web, marca, obligatoria=not repo)
        self.comprobar()
        self.progreso(0.93, "armando la ficha")
        self._cerrar_ficha(marca)
        self.progreso(1.0, "listo")
        return self.ficha

    # ---------------------------------------------------------------- web
    def _web(self, url: str, marca: bool, obligatoria: bool):
        from . import navegador as N
        if not N.buscar() or not N.playwright_disponible():
            falta = "Edge o Chrome" if not N.buscar() else "Playwright (pip install -r requirements-captura.txt)"
            self.avisos.append(f"Sin navegador ({falta}): solo leí los datos de la página, sin capturas ni recorrido.")
            self._sin_navegador(url, marca, obligatoria)
            return
        perfil = os.path.join(self.base, ".nav")
        vistas = self.op["vistas"]
        # la marca se lee en escritorio (más completa); el celular va primero en las capturas
        orden = sorted(vistas, key=lambda v: 0 if v == "escritorio" else 1) if marca else list(vistas)
        tramo = 0.82 / len(orden)
        enlaces = None
        try:
            with N.Navegador(perfil, guardia=self.guardia, cancelar=self.cancelado, log=self.log,
                             timeout_s=self.op["timeout_s"], gpu=bool(self.op["gpu"]), idioma=self.op["idioma"],
                             reloj=bool(self.op["reloj_falso"])) as nav:
                for k, vista in enumerate(orden):
                    self.comprobar()
                    if k and not self.hay_tiempo(f"la vista de {N.VISTAS[vista]['nombre']}"):
                        break
                    p0 = 0.1 + k * tramo
                    enlaces = self._vista(nav, vista, url, marca, p0, tramo, enlaces, obligatoria and k == 0)
        except N.NavegadorError as e:
            if obligatoria:
                raise CapturaError(str(e)) from None
            self.avisos.append(str(e))

    def _abrir(self, pg, url: str, obligatoria: bool):
        try:
            resp = C.ir(pg, url, int(self.op["timeout_s"] * 1000))
        except Exception as e:  # noqa: BLE001
            from videostudio.engine import procesos
            if isinstance(e, procesos.Cancelado) or self.cancelado():
                raise procesos.Cancelado() from None
            msg = (str(e).splitlines() or [""])[0]
            if "ERR_BLOCKED_BY_CLIENT" in msg:
                msg = "la página quiso ir a un destino prohibido (API local o metadatos)"
            elif "ERR_NAME_NOT_RESOLVED" in msg:
                msg = "no existe ese sitio (revisa la liga)"
            elif "Timeout" in msg:
                msg = "tardó demasiado en cargar"
            self.ultimo_fallo = texto_seguro(msg, 140)
            if obligatoria:
                raise CapturaError(f"No pude abrir {texto_seguro(url, 100)}: {texto_seguro(msg, 140)}") from None
            self.avisos.append(f"No pude abrir {texto_seguro(url, 100)}: {texto_seguro(msg, 140)}")
            return None, False
        if resp is not None and resp.status >= 400:
            self.avisos.append(f"La página respondió {resp.status} ({'pide permiso' if resp.status in (401, 403) else 'error'}).")
            if resp.status in (401, 403):
                self.ficha["requiere_login"] = True
        return resp, True

    def _vista(self, nav, vista: str, url: str, marca: bool, p0: float, tramo: float, enlaces, obligatoria: bool):
        from . import navegador as N
        from . import recorrido as R
        nombre = N.VISTAS[vista]["nombre"]
        dsf = float(self.op.get(f"dsf_{vista}") or N.VISTAS[vista]["dsf"])
        ctx = nav.contexto(vista, dsf=dsf)
        try:
            pg = nav.pagina(ctx)
            errores = SA.escuchar(pg)
            self.progreso(p0, f"abriendo la página ({nombre})")
            resp, ok = self._abrir(pg, url, obligatoria)
            if not ok:
                self.anotar_salud(SA.evaluar({"fallo": getattr(self, "ultimo_fallo", "") or "no abrió"}),
                                  f"La página ({nombre})")
                return enlaces
            if not self.ficha.get("url_final") or self.ficha["url_final"] == self.url:
                self.ficha["url_final"] = pg.url
            if self.op["acciones"]:
                aviso = A.ejecutar(pg, self.op["acciones"], guardia=self.guardia,
                                   timeout_ms=int(self.op["timeout_s"] * 1000), log=self.log, cancelar=self.cancelado)
                self.ficha["acciones"] = A.redactar(self.op["acciones"])
                if aviso and aviso not in self.avisos:
                    self.avisos.append(aviso)
            if self.op["ocultar_cookies"]:
                C.limpiar(pg)
            C.precalentar(pg, cancelar=self.cancelado)
            if self.op["ocultar_cookies"]:
                C.limpiar(pg)
            dom = M.extraer_dom(pg)
            self.doms[vista] = dom
            if marca and self.manifest is None and dom.get("manifest"):
                self.manifest = M.leer_manifest(dom["manifest"], self.guardia, cancelar=self.cancelado) or {}
            if marca and not self.ficha["logos"] and (vista == "escritorio" or "escritorio" not in self.op["vistas"]):
                self._logos(dom, pg, ctx)
            self.comprobar()
            # ---- capturas fijas
            pagina = urllib.parse.urlsplit(pg.url).path or "/"
            med = R.medir(pg)
            titulo = med.get("titulo") or dom.get("titulo") or ""
            h1 = texto_seguro(med.get("h1") or titulo, 70)
            self.progreso(p0 + tramo * 0.08, f"capturas de {nombre}")
            r = self.ruta("capturas", f"{vista}_inicio.jpg")
            med_ini = C.pantalla(pg, r, 0)
            salud = SA.de_pagina(pg, http=getattr(resp, "status", None), errores=errores, captura=r)
            self.anotar_salud(salud, f"La página ({nombre})")
            self.agregar_captura(r, vista, "pantalla", pagina, titulo, f"inicio «{h1}»", med_ini, salud)
            vh, alto = float(med.get("vh") or 800), float(med.get("alto") or 0)
            if vista == "movil":
                for j in range(1, self.op["secciones"] + 1):
                    y = j * vh * 0.9
                    if y > alto - vh * 0.35:
                        break
                    r = self.ruta("capturas", f"{vista}_seccion_{j}.jpg")
                    t = texto_seguro(_titulo_cercano(med.get("anclas"), y, vh), 70)
                    self.agregar_captura(r, vista, "seccion", pagina, titulo,
                                         f"al bajar: «{t}»" if t else f"al bajar ({j})", C.pantalla(pg, r, y), salud)
            if self.op["pagina_completa"] and alto > vh * 1.3:
                r = self.ruta("capturas", f"{vista}_completa.jpg")
                self.agregar_captura(r, vista, "pagina_completa", pagina, titulo,
                                     "página completa (muy alta: sirve para un scroll con pan_y)",
                                     C.pagina_completa(pg, r, C.MAX_ALTO_CSS[vista]), salud)
            self.comprobar()
            # ---- recorrido (usa el programa: guion dado o automático; marcas en recorrido_<n>.eventos.json)
            if self.op["recorrido"] and self.hay_tiempo(f"el recorrido de {nombre}"):
                self.progreso(p0 + tramo * 0.18, f"grabando el recorrido ({nombre})")
                self.n_recorrido = getattr(self, "n_recorrido", 0) + 1
                salida = self.ruta("recorridos", f"recorrido_{self.n_recorrido}.mp4")
                try:
                    pg.evaluate("() => window.scrollTo({top: 0, behavior: 'instant'})")
                    pg.wait_for_timeout(200)
                    info = R.grabar(pg, salida, vista=vista, dur=self.op["dur_recorrido"],
                                    cursor=bool(self.op["cursor"]) and vista == "escritorio",
                                    ancho_salida=ancho_recorrido(vista, dsf), reloj=bool(self.op["reloj_falso"]),
                                    guion=(self.op["guion"] or {}).get(vista), usar=bool(self.op["usar"]),
                                    guardia=self.guardia, salud_pagina=salud, errores=errores,
                                    cancelar=self.cancelado, log=self.log,
                                    progreso=lambda f: self.progreso(p0 + tramo * (0.18 + 0.52 * f),
                                                                     f"grabando el recorrido ({nombre}) {int(f * 100)}%"))
                    info["ruta"] = F.rel(self.carpeta, info["ruta"])
                    info["eventos"] = F.rel(self.carpeta, info["eventos"])
                    self.ficha["recorridos"].append(info)
                    for a in (info.get("avisos") or [])[:2]:
                        self.avisos.append(f"Recorrido de {nombre}: {a}")
                    if info.get("salud", {}).get("estado") not in (None, "ok"):
                        self.avisos.append(f"El recorrido de {nombre} no se ve bien ({SA.resumen(info['salud'])}).")
                    self.log(f"   recorrido {nombre}: {info['ancho']}x{info['alto']} {info['dur']} s, "
                             f"{info['n_eventos']} marcas, guion {info['guion']} ({info['segundos']} s de trabajo)")
                except Exception as e:  # noqa: BLE001
                    from videostudio.engine import procesos
                    from .eventos import ruta_eventos
                    try:
                        os.remove(ruta_eventos(salida))         # marcas sin video no sirven
                    except OSError:
                        pass
                    if isinstance(e, procesos.Cancelado) or self.cancelado():
                        raise procesos.Cancelado() from None
                    self.avisos.append(f"No pude grabar el recorrido de {nombre}: "
                                       f"{texto_seguro((str(e).splitlines() or [''])[0], 140)}")
            # ---- páginas internas (mismo origen, nada de salir/borrar/pagar; nunca se envía un formulario)
            if enlaces is None:
                ligas = [{"href": n.get("href"), "t": n.get("t")} for n in dom.get("nav") or []] + (dom.get("ligas") or [])
                enlaces = C.filtrar_enlaces(ligas, pg.url, self.op["paginas"])
                self.ficha["paginas"] = [{"url": e["url"], "texto": texto_seguro(e["texto"], 40)} for e in enlaces]
            for n, e in enumerate(enlaces, 1):
                self.comprobar()
                if not self.hay_tiempo("las páginas internas"):
                    break
                self.progreso(p0 + tramo * (0.72 + 0.27 * n / max(1, len(enlaces))),
                              f"página interna {n} de {len(enlaces)} ({nombre})")
                p2 = nav.pagina(ctx)
                try:
                    err2 = SA.escuchar(p2)
                    resp2, ok = self._abrir(p2, e["url"], False)
                    if not ok:
                        continue
                    if self.op["ocultar_cookies"]:
                        C.limpiar(p2)
                    m2 = R.medir(p2)
                    r = self.ruta("capturas", f"{vista}_pagina_{n}.jpg")
                    ruta2 = urllib.parse.urlsplit(p2.url).path or "/"
                    t2 = texto_seguro(m2.get("h1") or m2.get("titulo") or e["texto"], 70)
                    med2 = C.pantalla(p2, r, 0)
                    sal2 = SA.de_pagina(p2, http=getattr(resp2, "status", None), errores=err2, captura=r)
                    self.agregar_captura(r, vista, "pagina", ruta2, m2.get("titulo") or "", f"página «{t2}» ({ruta2})",
                                         med2, sal2)
                    if p2.locator("input[type=password]").count():
                        self.ficha["requiere_login"] = True
                except Exception as ex:  # noqa: BLE001
                    from videostudio.engine import procesos
                    if isinstance(ex, procesos.Cancelado) or self.cancelado():
                        raise procesos.Cancelado() from None
                    self.avisos.append(f"Página interna {n} sin captura: {texto_seguro(type(ex).__name__, 40)}")
                finally:
                    try:
                        p2.close()
                    except Exception:  # noqa: BLE001
                        pass
            return enlaces
        finally:
            try:
                ctx.close()
            except Exception:  # noqa: BLE001
                pass

    def _logos(self, dom: dict, pg, ctx, extra=None, prefijo: str = "logo"):
        cands = M.candidatos_logo(dom, self.manifest if dom else None, extra)
        logos = M.procesar_logos(cands, os.path.join(self.base, "logos"), guardia=self.guardia, page=pg, ctx=ctx,
                                 cancelar=self.cancelado, log=self.log, prefijo=prefijo)
        self.ficha["logos"] = [{"ruta": F.rel(self.carpeta, l["archivo"]), "origen": l["origen"], "ancho": l["ancho"],
                                "alto": l["alto"], "puntos": l["puntos"], "tono": l.get("tono", ""),
                                "vector": bool(l.get("vector"))} for l in logos]
        self.ficha["logo"] = self.ficha["logos"][0]["ruta"] if self.ficha["logos"] else None

    def _sin_navegador(self, url: str, marca: bool, obligatoria: bool):
        from . import red
        try:
            r = red.obtener(url, guardia=self.guardia, max_bytes=3 * 1024 * 1024, timeout=self.op["timeout_s"],
                            cancelar=self.cancelado)
        except Exception as e:  # noqa: BLE001
            if obligatoria:
                raise CapturaError(f"No pude abrir {texto_seguro(url, 100)}: {texto_seguro(str(e), 120)}") from None
            self.avisos.append(f"No pude abrir {texto_seguro(url, 100)}.")
            return
        self.ficha["url_final"] = r.url
        dom = M.extraer_html(r.texto, r.url)
        self.doms["html"] = dom
        if marca:
            if dom.get("manifest"):
                self.manifest = M.leer_manifest(dom["manifest"], self.guardia, cancelar=self.cancelado) or {}
            self._logos(dom, None, None)

    # ---------------------------------------------------------------- ficha
    def _cerrar_ficha(self, marca: bool):
        f = self.ficha
        dom = self.doms.get("escritorio") or self.doms.get("movil") or self.doms.get("html") or {}
        gh = f.get("github")
        fuentes_color = [c for c in f["capturas"] if c["tipo"] == "pantalla"]
        fuentes_color.sort(key=lambda c: 0 if c["vista"] == "escritorio" else 1)
        dominantes = []
        imgs = [F.ruta_abs(self.carpeta, c["ruta"]) for c in fuentes_color[:2]]
        if gh and not marca:
            imgs = [F.ruta_abs(self.carpeta, i["ruta"]) for i in (gh.get("imagenes") or [])[:3]] or imgs
        for ruta in imgs[:2]:
            try:
                for d in M.colores_dominantes(ruta):
                    if all(M.distancia(M.parse_color(d["hex"]), M.parse_color(x["hex"])) > 22 for x in dominantes):
                        dominantes.append(d)
            except OSError:
                pass
        dominantes.sort(key=lambda d: -d["frac"])
        if marca:
            m = M.armar(dom, self.manifest, dominantes,
                        nombre_defecto=urllib.parse.urlsplit(f["url_final"] or f["url"]).hostname or "")
            ctas = list(m["textos"]["ctas"])
            for d in self.doms.values():          # botones que solo salen en celular (o solo en escritorio)
                for c in d.get("ctas") or []:
                    t = texto_seguro(c.get("t"), 50)
                    if t and t.lower() not in (x.lower() for x in ctas):
                        ctas.append(t)
            m["textos"]["ctas"] = ctas[:8]
            for k in ("nombre", "descripcion", "eslogan", "idioma", "es_pwa", "colores", "fuentes", "textos"):
                f[k] = m[k]
            f["requiere_login"] = f["requiere_login"] or any(d.get("password") for d in self.doms.values())
            if f["tipo"] == "web" and m["es_pwa"]:
                f["tipo"] = "pwa"
        else:
            f["colores"] = M.elegir_colores({}, None, dominantes)
            f["fuentes"] = {"titulos": "", "texto": "", "cta": "", "cargadas": []}
            f["idioma"] = M.idioma_de({"muestra": (gh or {}).get("readme", "")[:1500]})
        if gh:
            f["nombre"] = f["nombre"] if marca and f["nombre"] else gh["nombre"]
            f["descripcion"] = f["descripcion"] or gh.get("descripcion") or gh.get("readme_parrafo", "")
            f["eslogan"] = f["eslogan"] or gh.get("readme_titulo", "")
            if not marca:
                f["textos"] = {"titulares": [t for t in (gh.get("readme_titulo"),) if t], "ctas": [], "nav": []}
            extra = []
            for i, im in enumerate(gh.get("imagenes") or []):
                if any(w in (im.get("alt", "") + " " + im.get("url", "")).lower() for w in ("logo", "icon", "brand")):
                    try:
                        with open(F.ruta_abs(self.carpeta, im["ruta"]), "rb") as fh:
                            extra.append({"origen": "logo del README", "datos": fh.read(), "base": 85})
                    except OSError:
                        pass
            if gh.get("avatar"):
                sep = "&" if "?" in gh["avatar"] else "?"
                extra.append({"origen": "avatar del dueño en GitHub", "url": gh["avatar"] + sep + "s=460", "base": 58})
            if extra:
                previos = f["logos"]
                self._logos({}, None, None, extra, prefijo="logo_github")
                if marca and previos:
                    f["logos"] = (previos + f["logos"])[:M.MAX_LOGOS]
                    f["logo"] = f["logos"][0]["ruta"]
        if f["requiere_login"] and not self.op["acciones"]:
            f["avisos"].append(AVISO_LOGIN)
        if self.guardia.bloqueadas:
            f["avisos"].append(f"Bloqueé {self.guardia.bloqueadas} peticiones de la página a destinos prohibidos "
                               "(la API de Dev-eyes Studio o metadatos de la nube).")
        f["bloqueadas"] = self.guardia.bloqueadas
        f["capturado"] = _dt.datetime.now().isoformat(timespec="seconds")
        f["segundos"] = round(time.perf_counter() - self.t0, 1)
        F._escribir_json(os.path.join(self.base, "marca_detectada.json"), M.kit_detectado(f, self.carpeta))
        F.copiar_para_ia(self.carpeta, f)
        F.guardar(self.carpeta, f)


def capturar(url: str, carpeta_proyecto: str, *, progreso=None, cancelar=None, opciones: dict | None = None,
             log=None) -> dict:
    """Captura el programa de `url` en `<carpeta_proyecto>\\programa\\` y devuelve la ficha.

    progreso(fraccion 0-1, detalle) · cancelar() -> True para detener (también obedece «Cancelar» de la tarea del
    servidor) · log(mensaje). Lanza UrlNoPermitida (liga prohibida), CapturaError (no se pudo abrir) o
    engine.procesos.Cancelado."""
    guardia = Guardia()
    limpia = validar_url(url, guardia=guardia)
    op = opciones_de(opciones)
    carpeta = os.path.abspath(carpeta_proyecto)
    os.makedirs(carpeta, exist_ok=True)
    cap = _Captura(limpia, carpeta, op, progreso, cancelar, log)
    try:
        return cap.correr()
    except Exception:
        # al cancelar se mata el navegador y Playwright truena con «conexión cerrada»: se informa como cancelación
        from videostudio.engine import procesos
        if cap.cancelado():
            raise procesos.Cancelado() from None
        raise
    finally:
        for _ in range(12):             # en Windows el navegador tarda en soltar su carpeta
            shutil.rmtree(os.path.join(cap.base, ".nav"), ignore_errors=True)
            if not os.path.exists(os.path.join(cap.base, ".nav")):
                break
            time.sleep(0.5)
