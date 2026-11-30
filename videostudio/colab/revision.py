# -*- coding: utf-8 -*-
"""Revisión en la red local (H1-H3, docs/colaboracion.md).

- **Versiones exportadas**: copias del render (`<proyecto>\\colab\\versiones\\V001.mp4` + `versiones.json`) para
  comparar lado a lado aunque después se vuelva a renderizar.
- **Enlaces de revisión**: un token por enlace (`colab\\revisiones.json`), ligado a una versión; quien lo abre ve el
  video y deja comentarios con su tiempo, y puede aprobar o pedir cambios.
- **Aprobación del proyecto** (`colab\\aprobacion.json`): la última decisión (aprobado = "listo para publicar").
- **Servidor de revisión**: un segundo servidor, apagado por defecto, que escucha en 0.0.0.0:<puerto> y SOLO sirve
  la página de revisión y su API (`/r/<token>`). Lo enciende y apaga el usuario a mano (expone la red local).
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import re
import secrets
import shutil
import socket
import threading

_LOCK = threading.RLock()
PUERTO_DEFECTO = 8790
MAX_COMENTARIOS = 500
DIAS_ENLACE = 14
ESTADOS = ("aprobado", "cambios", "pendiente")
_RE_VID = re.compile(r"V\d{3,4}")
_RE_TOKEN = re.compile(r"[A-Za-z0-9_-]{16,64}")


def _ahora() -> str:
    return _dt.datetime.now().isoformat(timespec="seconds")


def _leer(ruta: str, defecto):
    try:
        with open(ruta, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return defecto


def _escribir(ruta: str, d) -> None:
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    tmp = ruta + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, ruta)


def _perfil() -> dict:
    try:
        from videostudio import perfiles
        p = perfiles.leer()
        return {"id": p["id"], "nombre": p["nombre"], "color": p["color"]}
    except Exception:
        return {"id": None, "nombre": "?"}


# ====================================================================== versiones exportadas
def versiones(proy) -> list[dict]:
    vs = _leer(proy.ruta("colab", "versiones.json"), [])
    out = [dict(v, url_id=v["id"]) for v in vs if os.path.isfile(proy.ruta("colab", "versiones", v["id"] + ".mp4"))]
    for cual, prev in (("final", False), ("preview", True)):
        r = proy.salida(prev)
        if os.path.isfile(r):
            out.append({"id": cual, "url_id": cual, "nombre": "Render final actual" if cual == "final" else "Vista previa actual",
                        "ts": _dt.datetime.fromtimestamp(os.path.getmtime(r)).isoformat(timespec="seconds"),
                        "bytes": os.path.getsize(r), "vivo": True})
    return out


def ruta_version(proy, vid: str) -> str:
    if vid in ("final", "preview"):
        r = proy.salida(vid == "preview")
    elif _RE_VID.fullmatch(vid or ""):
        r = proy.ruta("colab", "versiones", vid + ".mp4")
    else:
        raise KeyError(vid)
    if not os.path.isfile(r):
        raise FileNotFoundError(f"No existe la versión {vid}")
    return r


def guardar_version(proy, fuente: str = "auto", nota: str = "") -> dict:
    """Copia el render (final si existe; si no, la vista previa) como versión fija V00N."""
    if fuente == "auto":
        fuente = "final" if os.path.isfile(proy.salida(False)) else "preview"
    origen = proy.salida(fuente == "preview")
    if not os.path.isfile(origen):
        raise FileNotFoundError("Todavía no hay video renderizado: haz la vista previa o el render final")
    with _LOCK:
        vs = _leer(proy.ruta("colab", "versiones.json"), [])
        n = max([int(v["id"][1:]) for v in vs] or [0]) + 1
        vid = f"V{n:03d}"
        os.makedirs(proy.ruta("colab", "versiones"), exist_ok=True)
        shutil.copy2(origen, proy.ruta("colab", "versiones", vid + ".mp4"))
        info = {}
        try:
            with open(os.path.splitext(origen)[0] + ".render.json", encoding="utf-8") as fh:
                info = json.load(fh)
        except (OSError, ValueError):
            pass
        act = next((v for v in proy.historial() if v.get("actual")), {})
        p = _perfil()
        v = {"id": vid, "nombre": f"Versión {n}", "ts": _ahora(), "fuente": fuente, "nota": str(nota)[:200],
             "perfil": p["id"], "perfil_nombre": p["nombre"], "plan_version": act.get("n"),
             "duracion": info.get("duracion"), "resolucion": info.get("resolucion"),
             "bytes": os.path.getsize(origen)}
        vs.append(v)
        _escribir(proy.ruta("colab", "versiones.json"), vs)
        return v


# ====================================================================== enlaces de revisión
def _registro() -> str:
    from videostudio import perfiles
    return os.path.join(os.path.dirname(perfiles.dir_perfiles()), "colab_enlaces.json")


def _revisiones(proy) -> dict:
    return _leer(proy.ruta("colab", "revisiones.json"), {})


def crear_enlace(proy, version: str | None = None, nota: str = "") -> dict:
    """Crea un enlace de revisión para una versión (si no se da, se fija una nueva con el render actual)."""
    v = version or guardar_version(proy, nota=nota)["id"]
    ruta_version(proy, v)
    tok = secrets.token_urlsafe(18)
    p = _perfil()
    with _LOCK:
        rv = _revisiones(proy)
        rv[tok] = {"creado": _ahora(), "perfil": p["id"], "perfil_nombre": p["nombre"], "version": v, "activo": True,
                   "expira": (_dt.datetime.now() + _dt.timedelta(days=DIAS_ENLACE)).isoformat(timespec="seconds"),
                   "nota": str(nota)[:200], "comentarios": [], "aprobaciones": []}
        _escribir(proy.ruta("colab", "revisiones.json"), rv)
        reg = _leer(_registro(), {})
        reg[tok] = proy.carpeta
        _escribir(_registro(), reg)
    return enlace_info(proy, tok)


def enlaces(proy) -> list[dict]:
    return [enlace_info(proy, t) for t in _revisiones(proy)]


def enlace_info(proy, tok: str) -> dict:
    r = _revisiones(proy).get(tok)
    if not r:
        raise KeyError(tok)
    vigente = r.get("activo") and (r.get("expira") or "9") > _ahora()
    return {"token": tok, **{k: v for k, v in r.items() if k not in ("comentarios", "aprobaciones")},
            "vigente": bool(vigente), "n_comentarios": len(r.get("comentarios", [])),
            "pendientes": sum(1 for c in r.get("comentarios", []) if not c.get("resuelto")),
            "aprobaciones": r.get("aprobaciones", [])[-5:], "url": url_lan(tok)}


def desactivar_enlace(proy, tok: str) -> dict:
    with _LOCK:
        rv = _revisiones(proy)
        if tok not in rv:
            raise KeyError(tok)
        rv[tok]["activo"] = False
        _escribir(proy.ruta("colab", "revisiones.json"), rv)
    return enlace_info(proy, tok)


def proyecto_de_token(tok: str):
    """(Proyecto, datos) de un token vigente o KeyError."""
    from videostudio.pipeline.proyecto import Proyecto
    if not _RE_TOKEN.fullmatch(tok or ""):
        raise KeyError("token")
    carpeta = _leer(_registro(), {}).get(tok)
    if not carpeta or not os.path.isfile(os.path.join(carpeta, "proyecto.json")):
        raise KeyError("token")
    proy = Proyecto(carpeta)
    r = _revisiones(proy).get(tok)
    if not r or not r.get("activo") or (r.get("expira") or "9") <= _ahora():
        raise KeyError("token")
    return proy, r


def info_publica(tok: str) -> dict:
    """Lo que ve el revisor: nombre, versión, comentarios y aprobaciones (sin rutas)."""
    proy, r = proyecto_de_token(tok)
    vs = {v["id"]: v for v in versiones(proy)}
    v = vs.get(r["version"], {"id": r["version"]})
    otras = [{"id": x["id"], "nombre": x.get("nombre"), "ts": x.get("ts")} for x in vs.values() if not x.get("vivo")]
    return {"proyecto": proy.meta.get("nombre") or proy.id, "version": {"id": v["id"], "nombre": v.get("nombre"),
            "ts": v.get("ts"), "duracion": v.get("duracion")}, "otras_versiones": otras, "nota": r.get("nota"),
            "de": r.get("perfil_nombre"), "comentarios": r.get("comentarios", []),
            "aprobaciones": r.get("aprobaciones", []), "aprobacion": aprobacion(proy)}


def comentar(proy, tok: str, t: float, texto: str, autor: str, perfil: str | None = None, version: str | None = None) -> dict:
    texto = (texto or "").strip()
    if not texto:
        raise ValueError("Escribe el comentario")
    with _LOCK:
        rv = _revisiones(proy)
        r = rv.get(tok)
        if not r:
            raise KeyError(tok)
        if len(r["comentarios"]) >= MAX_COMENTARIOS:
            raise ValueError("Este enlace ya tiene demasiados comentarios")
        c = {"id": secrets.token_hex(4), "t": round(max(0.0, float(t or 0)), 2), "texto": texto[:1000],
             "autor": (autor or "Anónimo").strip()[:40] or "Anónimo", "perfil": perfil, "ts": _ahora(),
             "version": version or r["version"], "resuelto": False}
        r["comentarios"].append(c)
        _escribir(proy.ruta("colab", "revisiones.json"), rv)
    try:
        from videostudio.colab import historial
        historial.registrar(proy.carpeta, "comentó en la revisión", f"{c['autor']} @ {c['t']:.1f} s: {texto[:80]}",
                            perfil={"id": perfil, "nombre": c["autor"]} if not perfil else None)
    except Exception:
        pass
    return c


def resolver_comentario(proy, tok: str, cid: str, resuelto: bool = True) -> dict:
    with _LOCK:
        rv = _revisiones(proy)
        c = next((x for x in rv.get(tok, {}).get("comentarios", []) if x["id"] == cid), None)
        if not c:
            raise KeyError(cid)
        c["resuelto"] = bool(resuelto)
        _escribir(proy.ruta("colab", "revisiones.json"), rv)
        return c


def comentarios(proy) -> list[dict]:
    """Todos los comentarios del proyecto (de todos los enlaces), ordenados por versión y tiempo."""
    out = []
    for tok, r in _revisiones(proy).items():
        for c in r.get("comentarios", []):
            out.append({**c, "token": tok})
    return sorted(out, key=lambda c: (c.get("version") or "", c["t"]))


# ====================================================================== aprobaciones
def aprobacion(proy) -> dict:
    return _leer(proy.ruta("colab", "aprobacion.json"), {"estado": "pendiente"})


def aprobar(proy, estado: str, autor: str | None = None, nota: str = "", tok: str | None = None,
            perfil: str | None = None) -> dict:
    if estado not in ESTADOS:
        raise ValueError(f"Estado no válido: {estado}")
    with _LOCK:
        if tok:
            rv = _revisiones(proy)
            if tok not in rv:
                raise KeyError(tok)
            version = rv[tok]["version"]
        else:
            version = next((v["id"] for v in reversed(versiones(proy)) if not v.get("vivo")), None)
        a = {"estado": estado, "por": (autor or "?").strip()[:40], "perfil": perfil, "nota": str(nota)[:300],
             "ts": _ahora(), "version": version, "via": "enlace" if tok else "app"}
        if tok:
            rv[tok]["aprobaciones"].append(a)
            _escribir(proy.ruta("colab", "revisiones.json"), rv)
        hist = aprobacion(proy).get("historial", [])
        _escribir(proy.ruta("colab", "aprobacion.json"), {**a, "historial": (hist + [a])[-50:]})
    try:
        from videostudio.colab import historial
        txt = {"aprobado": "aprobó el video (listo para publicar)", "cambios": "pidió cambios", "pendiente": "quitó la aprobación"}[estado]
        historial.registrar(proy.carpeta, txt, nota, perfil={"id": perfil, "nombre": a["por"]} if not perfil else None)
    except Exception:
        pass
    return a


# ====================================================================== servidor en la red local
def ip_local() -> str:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))   # no envía nada: solo elige la interfaz de salida
        return s.getsockname()[0]
    except OSError:
        try:
            return socket.gethostbyname(socket.gethostname())
        except OSError:
            return "127.0.0.1"
    finally:
        s.close()


class _Servidor:
    def __init__(self):
        self.server = None
        self.hilo = None
        self.puerto = None
        self.desde = None
        self.error = None

    def activo(self) -> bool:
        return bool(self.hilo and self.hilo.is_alive() and self.server and not self.server.should_exit)

    def iniciar(self, puerto: int = PUERTO_DEFECTO, host: str = "0.0.0.0") -> dict:
        import time
        import uvicorn
        with _LOCK:
            if self.activo():
                return self.estado()
            from .lan import app_lan
            cfg = uvicorn.Config(app_lan(), host=host, port=int(puerto), log_level="warning", access_log=False)
            self.server = uvicorn.Server(cfg)
            self.server.install_signal_handlers = lambda: None   # en un hilo: sin manejar señales
            self.error = None

            def correr():
                try:
                    self.server.run()
                except BaseException as e:  # noqa: BLE001 (p. ej. puerto ocupado: SystemExit)
                    self.error = str(e) or e.__class__.__name__
            self.hilo = threading.Thread(target=correr, name="revision-lan", daemon=True)
            self.hilo.start()
            self.puerto, self.desde = int(puerto), _ahora()
            for _ in range(50):
                if self.server.started or not self.hilo.is_alive():
                    break
                time.sleep(0.1)
            if not self.server.started:
                self.server.should_exit = True
                raise RuntimeError(f"No se pudo abrir el puerto {puerto}: {self.error or 'ocupado'}")
            return self.estado()

    def detener(self) -> dict:
        with _LOCK:
            if self.server:
                self.server.should_exit = True
            if self.hilo:
                self.hilo.join(timeout=5)
            self.server = self.hilo = None
            return self.estado()

    def estado(self) -> dict:
        act = self.activo()
        return {"activo": act, "puerto": self.puerto if act else None, "ip": ip_local() if act else None,
                "desde": self.desde if act else None, "base": f"http://{ip_local()}:{self.puerto}" if act else None,
                "error": self.error}


SERVIDOR = _Servidor()


def url_lan(tok: str) -> str | None:
    e = SERVIDOR.estado()
    return f"{e['base']}/r/{tok}" if e["activo"] else None
