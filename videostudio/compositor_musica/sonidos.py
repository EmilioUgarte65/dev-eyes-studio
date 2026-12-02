# -*- coding: utf-8 -*-
"""El banco de instrumentos (SoundFont General MIDI con licencia MIT) que se guarda UNA vez fuera del repo.

Banco: MuseScore_General 0.2 (S. Christian Collins, sobre FluidR3Mono de Michael Cowgill y Fluid R3 de Frank Wen). Licencia MIT:
se puede usar, copiar, modificar, distribuir y vender; hay que conservar los avisos (se guarda `MuseScore_General_License.md` junto
al banco y los créditos están en `CREDITOS`). `preparar()` lo baja de su sitio oficial la primera vez y comprueba su sha256;
después todo funciona sin internet. Sin el banco se puede trabajar igual: `disponible()` es False y todo suena con sintetizadores.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
import urllib.request

NOMBRE = "MuseScore_General.sf3"
URL = "https://ftp.osuosl.org/pub/musescore/soundfont/MuseScore_General/MuseScore_General.sf3"
SHA256 = "5b85b6c2c61d10b2b91cddd41efcce7b25cd31c8271d511c73afafbef20b6fa3"
TAMANO = 39900972
NOMBRE_LIC = "MuseScore_General_License.md"
URL_LIC = "https://ftp.osuosl.org/pub/musescore/soundfont/MuseScore_General/MuseScore_General_License.md"
SHA256_LIC = "5ad8d737e13c7f01f5b9674872a82a92b4ba253603e8ed14b9db12293550b4b9"
ESPEJO = "https://github.com/EmilioUgarte65/dev-eyes-studio/releases/download/recursos-1/"      # la misma copia, por si una nube no deja llegar al sitio oficial
CREDITOS = ("Instrumentos: MuseScore_General (licencia MIT) - Fluid R3 (c) 2000-2002, 2008 Frank Wen; FluidR3Mono (c) 2014-2017 "
            "Michael Cowgill; MuseScore_General (c) 2018-2019 S. Christian Collins; Temple Blocks (c) 2002 Ethan Winer; Drumline "
            "Cymbals (c) 2016 Michael Schorsch.")


class SinBanco(RuntimeError):
    """No está el banco de instrumentos y no se pudo bajar."""


def carpeta() -> str:
    base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "DevEyesStudio", "sonidos")


def ruta_banco() -> str:
    """Ruta del SoundFont (exista o no). `DEVEYES_SOUNDFONT` permite apuntar a otro .sf2/.sf3."""
    return os.environ.get("DEVEYES_SOUNDFONT") or os.path.join(carpeta(), NOMBRE)


def disponible() -> bool:
    r = ruta_banco()
    if not os.path.isfile(r):
        return False
    return bool(os.environ.get("DEVEYES_SOUNDFONT")) or os.path.getsize(r) == TAMANO


def _sha(ruta: str) -> str:
    h = hashlib.sha256()
    with open(ruta, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _bajar(url: str, destino: str, sha: str, tope: int, progreso=None) -> None:
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(destino), suffix=".bajando")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "dev-eyes-studio"})
        with os.fdopen(fd, "wb") as fh, urllib.request.urlopen(req, timeout=30) as r:
            hecho = 0
            while True:
                b = r.read(1 << 18)
                if not b:
                    break
                hecho += len(b)
                if hecho > tope:
                    raise SinBanco("la descarga pesa más de lo esperado")
                fh.write(b)
                if progreso:
                    progreso(hecho, tope)
        if _sha(tmp) != sha:
            raise SinBanco("el archivo bajado no coincide con su sha256")
        os.replace(tmp, destino)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def preparar(*, verificar: bool = False, progreso=None) -> dict:
    """Deja listo el banco (lo baja una sola vez, 38 MB). Regresa {ruta, bajado, sha256_ok, creditos}."""
    if os.environ.get("DEVEYES_SOUNDFONT") and os.path.isfile(ruta_banco()):
        return {"ruta": ruta_banco(), "bajado": False, "sha256_ok": None, "creditos": CREDITOS}
    destino = os.path.join(carpeta(), NOMBRE)
    lic = os.path.join(carpeta(), NOMBRE_LIC)
    bajado, ok = False, None
    if not os.path.isfile(destino) or os.path.getsize(destino) != TAMANO or (verificar and _sha(destino) != SHA256):
        os.makedirs(carpeta(), exist_ok=True)
        if shutil.disk_usage(carpeta()).free < 200 * 1024 * 1024:
            raise SinBanco("no hay espacio en disco para el banco de instrumentos (38 MB)")
        try:
            _bajar(URL, destino, SHA256, TAMANO + 1024, progreso)
        except Exception as e1:
            try:
                _bajar(ESPEJO + NOMBRE, destino, SHA256, TAMANO + 1024, progreso)
            except Exception as e2:
                raise SinBanco(f"no pude bajar el banco de instrumentos: {e1}; {e2}") from e2
        bajado = ok = True
    elif verificar:
        ok = True
    r = {"ruta": destino, "bajado": bajado, "sha256_ok": ok, "creditos": CREDITOS}
    if not os.path.isfile(lic):
        try:
            try:
                _bajar(URL_LIC, lic, SHA256_LIC, 64 * 1024)
            except Exception:  # noqa: BLE001 - se intenta con la copia
                _bajar(ESPEJO + NOMBRE_LIC, lic, SHA256_LIC, 64 * 1024)
        except Exception as e:     # el aviso también va en CREDITOS: la música no se detiene por esto
            r["aviso"] = f"sin copia de la licencia: {e}"
    return r
