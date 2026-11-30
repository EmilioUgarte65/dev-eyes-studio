# -*- coding: utf-8 -*-
"""Servidor HTTP local (solo 127.0.0.1) de una sesión de render de escenas.

Sirve, y nada más:
    GET  /elemento/<id>/__motor/pagina.html?w=<k>   página de confianza del trabajador k (CSP + configuración)
    GET  /elemento/<id>/__motor/<archivo>           runtime (videostudio/escenas/web/)
    GET  /elemento/<id>/__recursos/<nombre>         recursos declarados (imágenes de parámetros), solo lectura
    GET  /elemento/<id>/<ruta>                      archivos de la carpeta del elemento, solo lectura
    GET  /vendor/three/<ruta>                       three.js de app/static/anim/vendor/three (sin editarlo)
    POST /elemento/<id>/__salida/<token>/cuadro/<k>/<n>   cuadro en binario (BGRA recto, W×H×4 bytes)
    POST /elemento/<id>/__salida/<token>/cuadroz/<k>/<n>/<x>/<y>/<w>/<h>  solo la caja con contenido, en deflate
                                                          crudo (lo normal: la subida deja de ser el cuello de botella)
    POST /elemento/<id>/__salida/<token>/vacio/<k>/<n>    cuadro totalmente transparente
    POST /elemento/<id>/__salida/<token>/{listo,fin}/<k>  JSON del trabajador
Todo lo demás es 404 y queda en el registro. Cada respuesta lleva la CSP del contrato (§4.4).

    from videostudio.escenas.servidor import Servidor
    srv = Servidor(sesion, puerto=8771); srv.iniciar(); ...; srv.cerrar()
"""
from __future__ import annotations

import json
import os
import secrets
import threading
import time
import urllib.parse
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import seguridad

WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
RAIZ_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
VENDOR_THREE = os.path.join(RAIZ_REPO, "videostudio", "app", "static", "anim", "vendor", "three")
PUERTO_PROHIBIDO = 8765          # el VideoStudio del usuario
PUERTO_DEFECTO = 8771
MAX_CUERPO_JSON = 16 * 1024 * 1024

MIME = {".js": "text/javascript", ".mjs": "text/javascript", ".html": "text/html; charset=utf-8",
        ".json": "application/json", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
        ".gif": "image/gif", ".webp": "image/webp", ".svg": "image/svg+xml", ".glb": "model/gltf-binary",
        ".gltf": "model/gltf+json", ".bin": "application/octet-stream", ".ttf": "font/ttf", ".otf": "font/otf",
        ".woff": "font/woff", ".woff2": "font/woff2", ".css": "text/css", ".txt": "text/plain; charset=utf-8",
        ".ktx2": "image/ktx2", ".hdr": "application/octet-stream"}


class Sesion:
    """Estado compartido entre el servidor y quien renderiza (callbacks de cuadros y mensajes)."""

    def __init__(self, *, id_url: str, carpeta: str, pagina_de, recursos: dict | None = None,
                 al_cuadro=None, al_mensaje=None, ancho: int = 0, alto: int = 0):
        self.id_url = id_url
        self.carpeta = os.path.realpath(carpeta)
        self.pagina_de = pagina_de                  # (k, puerto) -> str HTML de la página del trabajador k
        self.recursos = {k: os.path.realpath(v) for k, v in (recursos or {}).items()}
        self.al_cuadro = al_cuadro                  # (k, n, bytes) -> None (puede bloquear: contrapresión)
        self.al_mensaje = al_mensaje                # (tipo, k, dict) -> None
        self.ancho, self.alto = int(ancho), int(alto)
        self.bytes_cuadro = self.ancho * self.alto * 4
        self._vacio = None
        self.token = secrets.token_hex(12)
        self.rechazados: list[str] = []
        self.lock = threading.Lock()
        self.t_leer = 0.0                           # medidas (s): leer cuerpos, descomprimir, entregar a ffmpeg
        self.t_descomprimir = 0.0
        self.t_entregar = 0.0
        self.bytes_subidos = 0

    @property
    def prefijo(self) -> str:
        return f"/elemento/{self.id_url}/"

    @property
    def salida(self) -> str:
        return f"/elemento/{self.id_url}/__salida/{self.token}/"

    def vacio(self) -> bytes:
        if self._vacio is None:
            self._vacio = bytes(self.bytes_cuadro)
        return self._vacio

    def armar(self, x: int, y: int, w: int, h: int, caja: bytes):
        """Cuadro completo (memoryview BGRA) con `caja` pegada en (x, y) y transparente alrededor."""
        import numpy as np
        if w == self.ancho and h == self.alto:
            return caja
        full = np.zeros((self.alto, self.ancho, 4), np.uint8)
        full[y:y + h, x:x + w] = np.frombuffer(caja, np.uint8).reshape(h, w, 4)
        return full.reshape(-1).data

    def rechazar(self, metodo: str, ruta: str):
        with self.lock:
            if len(self.rechazados) < 100:
                self.rechazados.append(f"{metodo} {ruta[:300]}")


def _archivo_en(raiz: str, rel: str) -> str | None:
    """Ruta real de `rel` dentro de `raiz` (sin salir de ella, sin ocultos), o None."""
    rel = urllib.parse.unquote(rel)
    if not rel or "\x00" in rel or "\\" in rel:
        return None
    partes = rel.split("/")
    if any(p in ("", ".", "..") or p.startswith(".") for p in partes):
        return None
    p = os.path.realpath(os.path.join(raiz, *partes))
    raiz = os.path.realpath(raiz)
    if not (p == raiz or p.startswith(raiz + os.sep)) or not os.path.isfile(p):
        return None
    return p


def _handler(ses: Sesion, srv_ref: dict):
    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        disable_nagle_algorithm = True     # sin esto, Nagle + ACK diferido = ~200 ms por respuesta pequeña en Windows

        def log_message(self, *a):
            pass

        def _enviar(self, codigo: int, cuerpo: bytes, tipo: str = "application/octet-stream"):
            self.send_response(codigo)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(cuerpo)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", seguridad.csp(srv_ref["puerto"], ses))
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.end_headers()
            self.wfile.write(cuerpo)

        def _no(self, metodo: str):
            ses.rechazar(metodo, self.path)
            return self._enviar(404, b"no")

        def _archivo(self, p: str):
            ext = os.path.splitext(p)[1].lower()
            if ext not in MIME:
                return self._no("GET")
            with open(p, "rb") as fh:
                return self._enviar(200, fh.read(), MIME[ext])

        def do_GET(self):
            u = urllib.parse.urlparse(self.path)
            ruta = u.path
            if ruta.startswith("/vendor/three/"):
                p = _archivo_en(VENDOR_THREE, ruta[len("/vendor/three/"):])
                return self._archivo(p) if p else self._no("GET")
            if not ruta.startswith(ses.prefijo):
                return self._no("GET")
            resto = ruta[len(ses.prefijo):]
            if resto == "__motor/pagina.html":
                q = urllib.parse.parse_qs(u.query)
                try:
                    k = int(q.get("w", ["0"])[0])
                    html = ses.pagina_de(k, srv_ref["puerto"])
                except (ValueError, KeyError, IndexError):
                    return self._no("GET")
                return self._enviar(200, html.encode("utf-8"), MIME[".html"])
            if resto.startswith("__motor/"):
                p = _archivo_en(WEB, resto[len("__motor/"):])
                return self._archivo(p) if p else self._no("GET")
            if resto.startswith("__recursos/"):
                nombre = urllib.parse.unquote(resto[len("__recursos/"):])
                p = ses.recursos.get(nombre)
                return self._archivo(p) if p and os.path.isfile(p) else self._no("GET")
            if resto.startswith("__"):
                return self._no("GET")
            p = _archivo_en(ses.carpeta, resto)
            return self._archivo(p) if p else self._no("GET")

        def do_POST(self):
            u = urllib.parse.urlparse(self.path)
            n = int(self.headers.get("Content-Length", "0") or 0)
            if not u.path.startswith(ses.salida):
                if n:
                    self.rfile.read(min(n, MAX_CUERPO_JSON))
                return self._no("POST")
            partes = u.path[len(ses.salida):].split("/")
            try:
                if (partes[0] == "cuadro" and len(partes) == 3) or (partes[0] == "vacio" and len(partes) == 3) \
                        or (partes[0] == "cuadroz" and len(partes) == 7):
                    k, i = int(partes[1]), int(partes[2])
                    if partes[0] == "cuadro" and n != ses.bytes_cuadro:
                        self.rfile.read(n)
                        return self._enviar(400, b"cuadro de tamano incorrecto")
                    if n > max(ses.bytes_cuadro * 2, MAX_CUERPO_JSON):
                        return self._enviar(413, b"demasiado grande")
                    t0 = time.perf_counter()
                    cuerpo = self.rfile.read(n) if n else b""
                    t1 = time.perf_counter()
                    if partes[0] == "vacio":
                        cuerpo = ses.vacio()
                    elif partes[0] == "cuadroz":   # caja con contenido en deflate crudo (CompressionStream "deflate-raw")
                        x, y, w, h = (int(v) for v in partes[3:7])
                        if not (0 <= x and 0 <= y and w > 0 and h > 0 and x + w <= ses.ancho and y + h <= ses.alto):
                            return self._enviar(400, b"caja invalida")
                        d = zlib.decompressobj(-15)
                        caja = d.decompress(cuerpo, w * h * 4 + 1)
                        if len(caja) != w * h * 4 or not d.eof:
                            return self._enviar(400, b"cuadro comprimido invalido")
                        cuerpo = ses.armar(x, y, w, h, caja)
                    t2 = time.perf_counter()
                    if ses.al_cuadro:
                        ses.al_cuadro(k, i, cuerpo)
                    with ses.lock:
                        ses.t_leer += t1 - t0
                        ses.t_descomprimir += t2 - t1
                        ses.t_entregar += time.perf_counter() - t2
                        ses.bytes_subidos += n
                    return self._enviar(200, b"ok")
                if partes[0] in ("listo", "fin") and len(partes) == 2:
                    k = int(partes[1])
                    if n > MAX_CUERPO_JSON:
                        return self._enviar(413, b"demasiado grande")
                    cuerpo = self.rfile.read(n) if n else b"{}"
                    try:
                        dato = json.loads(cuerpo.decode("utf-8") or "{}")
                    except ValueError:
                        dato = {"fatal": "respuesta inválida del navegador"}
                    if not isinstance(dato, dict):
                        dato = {"fatal": "respuesta inválida del navegador"}
                    if ses.al_mensaje:
                        ses.al_mensaje(partes[0], k, dato)
                    return self._enviar(200, b"ok")
            except (ValueError, IndexError):
                pass
            except Exception as ex:          # error al escribir el cuadro (ffmpeg cayó): que el navegador se entere
                if ses.al_mensaje:
                    ses.al_mensaje("error", -1, {"fatal": f"{type(ex).__name__}: {ex}"})
                return self._enviar(500, b"error")
            return self._no("POST")

    return H


class _ServidorHTTP(ThreadingHTTPServer):
    request_queue_size = 64
    daemon_threads = True
    allow_reuse_address = False

    def handle_error(self, request, client_address):     # conexiones cortadas al cerrar el navegador: normal
        pass


class Servidor:
    """Servidor de una sesión. `puerto`: el pedido (8771 por defecto; si está ocupado, uno libre)."""

    def __init__(self, sesion: Sesion, puerto: int | None = None):
        self.sesion = sesion
        if puerto is None:
            env = os.environ.get("DEVEYES_ESCENAS_PUERTO", "").strip()
            puerto = int(env) if env.isdigit() else PUERTO_DEFECTO
        if int(puerto) == PUERTO_PROHIBIDO:
            raise ValueError("el puerto 8765 es del VideoStudio del usuario: el motor de escenas no lo usa")
        self._ref = {"puerto": 0}
        h = _handler(sesion, self._ref)
        try:
            self._srv = _ServidorHTTP(("127.0.0.1", int(puerto)), h)
        except OSError:
            self._srv = _ServidorHTTP(("127.0.0.1", 0), h)
        self.puerto = self._srv.server_address[1]
        if self.puerto == PUERTO_PROHIBIDO:          # improbable (puerto libre elegido por el sistema)
            self._srv.server_close()
            self._srv = _ServidorHTTP(("127.0.0.1", 0), h)
            self.puerto = self._srv.server_address[1]
        self._ref["puerto"] = self.puerto
        self._hilo = None

    @property
    def base(self) -> str:
        return f"http://127.0.0.1:{self.puerto}"

    def iniciar(self):
        self._hilo = threading.Thread(target=self._srv.serve_forever, name="escenas-servidor", daemon=True)
        self._hilo.start()
        return self

    def cerrar(self):
        try:
            self._srv.shutdown()
        finally:
            self._srv.server_close()
