# -*- coding: utf-8 -*-
"""Descargas chicas y seguras para la captura (manifest, íconos, logos, imágenes del README, API de GitHub).

Cada salto de redirección pasa por la `Guardia` (nada de API local ni metadatos), hay tope de bytes y de tiempo, y
el encabezado `Authorization` solo viaja al MISMO servidor al que se pidió (un token de GitHub nunca sale de
api.github.com). Las pruebas cambian el transporte con `usar_transporte(httpx.MockTransport(...))`.

    from videostudio.programa import red
    r = red.obtener("https://miapp.com/manifest.json", guardia=g, max_bytes=512_000)
    r.contenido, r.tipo, r.url
"""
from __future__ import annotations

import urllib.parse
from dataclasses import dataclass, field

from .seguridad import Guardia, UrlNoPermitida

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36 "
      "Dev-eyes-Studio-captura/1")
MAX_SALTOS = 5
_TRANSPORTE = None


class DescargaError(RuntimeError):
    pass


def usar_transporte(t) -> None:
    """Pruebas: todas las descargas del paquete usan este transporte de httpx (None = red real)."""
    global _TRANSPORTE
    _TRANSPORTE = t


@dataclass
class Respuesta:
    url: str
    estado: int
    tipo: str
    contenido: bytes
    encabezados: dict = field(default_factory=dict)

    def json(self):
        import json
        return json.loads(self.contenido.decode("utf-8", "replace"))

    @property
    def texto(self) -> str:
        return self.contenido.decode("utf-8", "replace")


def _cliente(timeout: float):
    import httpx
    return httpx.Client(transport=_TRANSPORTE, follow_redirects=False, headers={"User-Agent": UA},
                        timeout=httpx.Timeout(timeout, connect=min(10.0, timeout)))


def obtener(url: str, *, guardia: Guardia | None = None, max_bytes: int = 8 * 1024 * 1024, timeout: float = 20.0,
            encabezados: dict | None = None, cancelar=None, aceptar_error: bool = False) -> Respuesta:
    """GET con redirecciones revisadas. Lanza UrlNoPermitida (destino prohibido) o DescargaError (red, tamaño, HTTP
    >= 400 salvo `aceptar_error`)."""
    import httpx
    g = guardia or Guardia()
    origen = (urllib.parse.urlsplit(url).hostname or "").lower()
    u = url
    with _cliente(timeout) as cli:
        for _ in range(MAX_SALTOS + 1):
            if cancelar and cancelar():
                raise DescargaError("cancelado")
            motivo = g.motivo(u)
            if motivo:
                raise UrlNoPermitida(f"No descargo {u[:80]}: {motivo}.")
            host = (urllib.parse.urlsplit(u).hostname or "").lower()
            enc = dict(encabezados or {})
            if host != origen:      # otro servidor: sin credenciales
                enc = {k: v for k, v in enc.items() if k.lower() not in ("authorization", "cookie")}
            try:
                with cli.stream("GET", u, headers=enc) as r:
                    if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                        u = urllib.parse.urljoin(u, r.headers["location"])
                        continue
                    largo = r.headers.get("content-length")
                    if largo and largo.isdigit() and int(largo) > max_bytes:
                        raise DescargaError(f"archivo muy grande ({int(largo) // 1024} KB)")
                    partes, total = [], 0
                    for trozo in r.iter_bytes():
                        total += len(trozo)
                        if total > max_bytes:
                            raise DescargaError(f"archivo muy grande (más de {max_bytes // 1024} KB)")
                        partes.append(trozo)
                    if r.status_code >= 400 and not aceptar_error:
                        raise DescargaError(f"el servidor respondió {r.status_code}")
                    tipo = (r.headers.get("content-type") or "").split(";")[0].strip().lower()
                    return Respuesta(u, r.status_code, tipo, b"".join(partes), dict(r.headers))
            except httpx.HTTPError as e:
                raise DescargaError(f"no pude descargar ({type(e).__name__})") from None
    raise DescargaError("demasiadas redirecciones")
