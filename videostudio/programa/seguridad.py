# -*- coding: utf-8 -*-
"""Qué ligas se pueden capturar y a dónde puede pedir cosas la página capturada (docs/programa.md §4).

Reglas:
- solo `http`/`https` (nada de `file:`, `javascript:`, `data:`, `about:`, `chrome:`…) y sin usuario:contraseña
  dentro de la liga (para entrar a una cuenta de DEMOSTRACIÓN están las «acciones»);
- nunca la API de la propia app (127.0.0.1 / localhost en el puerto de Dev-eyes Studio, 8765 por defecto o el de
  Ajustes) ni el puerto de depuración del navegador de la captura;
- nunca las direcciones de metadatos de nube (169.254.169.254 y toda la red 169.254.0.0/16, fd00:ec2::254,
  100.100.100.200, metadata.google.internal);
- los servidores de desarrollo locales en OTROS puertos sí se permiten (el usuario captura su propia app).

    from videostudio.programa.seguridad import validar_url, Guardia
    validar_url("miapp.com")                          # -> "https://miapp.com/"
    Guardia().motivo("http://127.0.0.1:8765/api/x")   # -> "es la API de Dev-eyes Studio"
"""
from __future__ import annotations

import ipaddress
import os
import re
import socket
import threading
import urllib.parse


class UrlNoPermitida(ValueError):
    """La liga no se puede capturar (el mensaje ya viene en español sencillo para el usuario)."""


PUERTO_APP = 8765
ESQUEMAS_WEB = ("http", "https")
ESQUEMAS_INTERNOS = ("data", "blob", "about")       # recursos que la página arma sola (no salen a la red)
HOSTS_METADATOS = {"metadata.google.internal", "metadata.goog", "metadata", "instance-data",
                   "instance-data.ec2.internal"}
IPS_METADATOS = {ipaddress.ip_address(x) for x in ("169.254.169.254", "169.254.170.2", "fd00:ec2::254",
                                                   "100.100.100.200")}
RED_LINK_LOCAL = ipaddress.ip_network("169.254.0.0/16")
MAX_LARGO = 2048
_ESQUEMA = re.compile(r"^([a-zA-Z][a-zA-Z0-9+.\-]*):")
_resolver = socket.getaddrinfo      # se sustituye en las pruebas (sin red)


def puertos_app() -> set[int]:
    """Puertos donde escucha (o escuchará) Dev-eyes Studio: 8765, el de Ajustes y $DEVEYES_PUERTO."""
    ps = {PUERTO_APP}
    try:
        if os.environ.get("DEVEYES_PUERTO"):
            ps.add(int(os.environ["DEVEYES_PUERTO"]))
    except ValueError:
        pass
    try:
        from videostudio.ajustes import config
        ps.add(int(config.valor("puerto") or PUERTO_APP))
    except Exception:  # noqa: BLE001  (sin configuración legible basta el puerto por defecto)
        pass
    return ps


def _ip(texto: str):
    try:
        ip = ipaddress.ip_address(texto.strip("[]").split("%")[0])
    except ValueError:
        return None
    if getattr(ip, "ipv4_mapped", None):
        ip = ip.ipv4_mapped
    return ip


def _es_local(ip) -> bool:
    return ip.is_loopback or ip.is_unspecified


def _es_metadatos(ip) -> bool:
    return ip in IPS_METADATOS or (ip.version == 4 and ip in RED_LINK_LOCAL)


def es_host_local(host: str) -> bool:
    """localhost, 127.x, ::1, 0.0.0.0 o una IP de red privada (para decidir http en vez de https)."""
    h = (host or "").lower().strip("[]")
    if h == "localhost" or h.endswith(".localhost"):
        return True
    ip = _ip(h)
    return bool(ip and (_es_local(ip) or ip.is_private))


class Guardia:
    """Decide si una petición de la página capturada sale o se bloquea. Resuelve cada nombre UNA vez (caché) para
    que un dominio que apunta a 127.0.0.1 tampoco llegue a la API local. Cuenta lo bloqueado para la ficha."""

    def __init__(self, puertos_extra=(), resolver: bool = True):
        self.prohibidos = puertos_app() | {int(p) for p in puertos_extra}
        self.resolver = resolver
        self._cache: dict[str, list] = {}
        self._lock = threading.Lock()
        self.bloqueadas = 0
        self.ejemplos: list[str] = []

    def agregar_puerto(self, puerto: int):
        self.prohibidos.add(int(puerto))

    def _ips(self, host: str) -> list:
        ip = _ip(host)
        if ip is not None:
            return [ip]
        h = host.lower().rstrip(".")
        if h == "localhost" or h.endswith(".localhost"):
            return [ipaddress.ip_address("127.0.0.1"), ipaddress.ip_address("::1")]
        if not self.resolver:
            return []
        with self._lock:
            if h in self._cache:
                return self._cache[h]
        try:
            ips = [x for x in (_ip(i[4][0]) for i in _resolver(h, None)) if x is not None]
        except (OSError, UnicodeError):
            ips = []            # no resuelve: el navegador tampoco llegará
        with self._lock:
            self._cache[h] = ips
        return ips

    def motivo(self, url: str) -> str | None:
        """None si la petición puede salir; si no, el motivo en palabras sencillas."""
        try:
            p = urllib.parse.urlsplit(url)
        except ValueError:
            return "liga mal escrita"
        esquema = (p.scheme or "").lower()
        if esquema in ESQUEMAS_INTERNOS:
            return None
        if esquema not in ESQUEMAS_WEB + ("ws", "wss"):
            return f"el esquema «{esquema or '?'}:» no está permitido"
        host = (p.hostname or "").lower()
        if not host:
            return "la liga no dice a qué servidor ir"
        try:
            puerto = p.port or (443 if esquema in ("https", "wss") else 80)
        except ValueError:
            return "puerto inválido"
        if host.rstrip(".") in HOSTS_METADATOS:
            return "son los metadatos de la nube"
        for ip in self._ips(host):
            if _es_metadatos(ip):
                return "son los metadatos de la nube"
            if _es_local(ip) and puerto in self.prohibidos:
                return "es la API de Dev-eyes Studio (o el navegador de la captura)"
        return None

    def anotar(self, url: str, motivo: str):
        self.bloqueadas += 1
        if len(self.ejemplos) < 5:
            p = urllib.parse.urlsplit(url)
            self.ejemplos.append(f"{p.scheme}://{p.netloc}{p.path[:40]} ({motivo})")


def validar_url(url: str, *, resolver: bool = True, guardia: Guardia | None = None) -> str:
    """Normaliza la liga que pegó el usuario o lanza UrlNoPermitida. Sin esquema: https (http para localhost y
    redes privadas). Devuelve la liga con esquema y servidor en minúsculas y ruta «/» como mínimo."""
    s = (url or "").strip().strip("\"'<>").strip()
    if not s:
        raise UrlNoPermitida("La liga está vacía.")
    if len(s) > MAX_LARGO:
        raise UrlNoPermitida("La liga es demasiado larga.")
    if any(c in s for c in "\r\n\t\x00"):
        raise UrlNoPermitida("La liga trae caracteres raros (saltos de línea o tabuladores).")
    m = _ESQUEMA.match(s)
    if m and not s.lower().startswith(("http://", "https://")):
        resto = s[m.end():]
        if re.match(r"^\d{1,5}(/|$|\?|#)", resto):        # «localhost:5173/...»: servidor:puerto sin esquema
            m = None
        else:
            raise UrlNoPermitida(f"Solo capturo ligas web (http o https), no «{m.group(1).lower()}:».")
    if not m:
        if s.startswith("//"):
            s = s[2:]
        host = re.split(r"[/:?#]", s, 1)[0]
        s = ("http://" if es_host_local(host) else "https://") + s
    try:
        p = urllib.parse.urlsplit(s)
        puerto = p.port
    except ValueError:
        raise UrlNoPermitida("La liga está mal escrita (revisa el puerto).") from None
    if p.scheme.lower() not in ESQUEMAS_WEB:
        raise UrlNoPermitida("Solo capturo ligas web (http o https).")
    if "@" in p.netloc:
        raise UrlNoPermitida("No pongas usuario ni contraseña dentro de la liga: si hace falta entrar, usa una "
                             "cuenta de DEMOSTRACIÓN con las «acciones».")
    host = (p.hostname or "").lower()
    if not host or any(c.isspace() for c in host) or not re.match(r"^[\w.\-\[\]:%]+$", host, re.UNICODE):
        raise UrlNoPermitida("La liga no dice a qué página ir.")
    try:
        host_idna = host if _ip(host) else host.encode("idna").decode("ascii")
    except UnicodeError:
        raise UrlNoPermitida("El nombre del sitio no es válido.") from None
    netloc = (f"[{host_idna}]" if ":" in host_idna else host_idna) + (f":{puerto}" if puerto else "")
    limpia = urllib.parse.urlunsplit((p.scheme.lower(), netloc, p.path or "/", p.query, ""))
    g = guardia or Guardia(resolver=resolver)
    motivo = g.motivo(limpia)
    if motivo:
        raise UrlNoPermitida(f"No capturo esa liga: {motivo}.")
    return limpia


_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f​-‏‪-‮⁦-⁩﻿]")


def texto_seguro(s, maximo: int = 140, comillas: bool = True) -> str:
    """Texto sacado de una página, listo para guardarlo o dárselo a la IA: una sola línea, sin caracteres de
    control ni invisibles, sin corchetes (el chat usa «[App]», «[Eventos…]» como marcas propias), sin comillas
    invertidas y cortado a `maximo` caracteres. `comillas=True` cambia «» por "" (así el texto de la página no
    cierra las comillas con que lo citamos); con False se respetan (para frases nuestras que ya citan texto
    limpio)."""
    if s is None:
        return ""
    t = _CONTROL.sub(" ", str(s))
    t = t.replace("[", "(").replace("]", ")").replace("`", "'")
    if comillas:
        t = t.replace("«", "\"").replace("»", "\"")
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) > maximo:
        t = t[:max(1, maximo - 1)].rstrip() + "…"
    return t


def mismo_origen(a: str, b: str) -> bool:
    pa, pb = urllib.parse.urlsplit(a), urllib.parse.urlsplit(b)

    def _o(p):
        try:
            return (p.scheme.lower(), (p.hostname or "").lower(), p.port or (443 if p.scheme == "https" else 80))
        except ValueError:
            return None
    return _o(pa) is not None and _o(pa) == _o(pb)
