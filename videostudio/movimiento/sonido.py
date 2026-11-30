# -*- coding: utf-8 -*-
"""Sonido de una pieza: música original amarrada a los cortes y un efecto por cada cosa que se ve.

Corre en un proceso aparte (`python -m videostudio.movimiento.sonido trabajo.json`) para no pelear con el dibujo, y la música se
guarda en caché: si solo cambian los textos, no se vuelve a sintetizar.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

from videostudio.engine import procesos

from .catalogo import CATALOGO
from .pieza import duracion

RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _cache(*p) -> str:
    return os.path.join(os.environ.get("DEVEYES_CACHE") or os.path.join(tempfile.gettempdir(), "deveyes_cache"), *p)


class Sonido:
    """Mezcla en segundo plano. `esperar()` → ruta del WAV (o None si no hay nada que sonar)."""

    def __init__(self, p: dict, carpeta: str):
        self.p, self.ev, self.dir, self.proc = p, None, carpeta, None
        self.ruta_ev = os.path.join(carpeta, "eventos.json")
        self.trabajo = os.path.join(carpeta, "sonido.json")
        self.res = os.path.join(carpeta, "sonido_listo.json")
        ligera = {**p, "dibujos": {}, "audio": None, "marca": {**p["marca"], "logo": None}, "escenas": [{k: v for k, v in s.items() if k in ("dur", "estilo", "tipo", "voz")} for s in p["escenas"]]}
        with open(self.trabajo, "w", encoding="utf-8") as fh:
            json.dump({"pieza": ligera, "eventos": self.ruta_ev, "carpeta": carpeta, "res": self.res}, fh)
        self.ligera = ligera
        try:
            env = {**os.environ, "PYTHONPATH": RAIZ + os.pathsep + os.environ.get("PYTHONPATH", "")}
            self.proc = procesos.popen([sys.executable, "-m", "videostudio.movimiento.sonido", self.trabajo], cwd=RAIZ, env=env,
                                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            self.proc = None

    def eventos(self, ev: list[dict]):
        """Los eventos de la pieza (los dice el navegador): la música ya va adelantada mientras tanto."""
        self.ev = ev
        with open(self.ruta_ev + ".tmp", "w", encoding="utf-8") as fh:
            json.dump(ev, fh)
        os.replace(self.ruta_ev + ".tmp", self.ruta_ev)

    def esperar(self) -> str | None:
        if self.proc is not None:
            while self.proc.poll() is None:
                procesos.comprobar()
                try:
                    self.proc.wait(0.15)
                except subprocess.TimeoutExpired:
                    pass
            procesos.quitar(self.proc)
            self.proc = None
            if os.path.isfile(self.res):
                with open(self.res, encoding="utf-8") as fh:
                    return json.load(fh)["wav"]
        procesos.comprobar()
        return hacer(self.ligera, self.ev, self.dir)       # sin proceso aparte (o falló): aquí mismo

    def cerrar(self):
        if self.proc is not None:
            try:
                self.proc.kill()
                self.proc.wait(5)
            except Exception:
                pass
            procesos.quitar(self.proc)
            self.proc = None


def hacer(p: dict, eventos: list[dict], carpeta: str) -> str | None:
    return mezclar(p, eventos, musica(p, carpeta), carpeta)


def cortes(p: dict) -> list[float]:
    t, out = 0.0, []
    for s in p["escenas"][:-1]:
        t += float(s["dur"])
        out.append(round(t, 4))
    return out


def musica(p: dict, carpeta: str) -> dict | None:
    """Música original con un impacto en cada corte y golpe principal en la última escena."""
    if not p["musica"]:
        return None
    if isinstance(p["musica"], dict) and p["musica"].get("archivo"):
        return {"ruta": _cancion(p["musica"], duracion(p), carpeta)}
    from videostudio import musica_original as mo
    from videostudio.musica_original import estilos as M
    nuevo = p["musica"] if isinstance(p["musica"], dict) or (isinstance(p["musica"], str) and p["musica"].lower() not in M.ESTILOS
                                                             and p["musica"].lower() not in M.ALIAS) else None
    est = p["musica"] if isinstance(p["musica"], str) else CATALOGO.get(p["escenas"][0]["estilo"], {}).get("musica", "energetica")
    cs, dur = cortes(p), duracion(p)
    golpes = [{"t": 0.0, "tipo": "corte", "fuerza": 0.9}] + [{"t": c, "tipo": "principal" if i == len(cs) - 1 else "corte",
                                                              "fuerza": 1.05 if i == len(cs) - 1 else 0.85} for i, c in enumerate(cs)]
    # con narrador: pegan el gancho, el golpe principal y (si hay) uno a la mitad; un impacto en cada corte cansa
    from . import voz as V
    tramos = [[round(v["t"], 2), round(v["t"] + v.get("dur", 0), 2)] for v in V.pistas(p)]
    if tramos and len(golpes) > 3:
        golpes = [golpes[0], golpes[len(golpes) // 2], golpes[-1]]
    if isinstance(p["musica"], dict) and isinstance(p["musica"].get("golpes"), list) and p["musica"]["golpes"]:
        golpes = p["musica"]["golpes"]
    sem = p["titulo"] or p["marca"]["nombre"] or "mov"
    clave = hashlib.sha1(json.dumps(["m3", _version_compositor() if nuevo is not None else 0, tramos, nuevo, est, round(dur, 4), golpes, sem, mo.__file__ and os.path.getmtime(mo.musica_en_carpeta.__code__.co_filename)]).encode()).hexdigest()[:20]
    ruta = _cache("movimiento_musica", clave + ".wav")
    if not os.path.isfile(ruta):
        os.makedirs(os.path.dirname(ruta), exist_ok=True)
        tmp = os.path.join(carpeta, "musica.wav")
        if nuevo is not None:
            from videostudio import compositor_musica as cm
            q = {k: nuevo[k] for k in ("genero", "partitura", "variante", "bpm") if nuevo.get(k)} if isinstance(nuevo, dict) else {"genero": nuevo}
            if "partitura" in q:
                q.pop("genero", None)
            cm.generar(tmp, duracion=dur, golpes=golpes, semilla=sem, final="corto", voz_tramos=tramos or None, **q)
        else:
            mo.generar_musica(tmp, duracion=dur, estilo=est, golpes=golpes, semilla=sem, final="corto", voz_tramos=tramos or None)
        shutil.copyfile(tmp, ruta + f".{os.getpid()}")
        os.replace(ruta + f".{os.getpid()}", ruta)
        _podar(os.path.dirname(ruta))
    return {"ruta": ruta}


def _version_compositor() -> list:
    d = os.path.join(RAIZ, "videostudio", "compositor_musica")
    return [os.path.getmtime(os.path.join(d, f)) for f in ("motor.py", "recetas.py", "compositor.py", "mezcla.py")]


# La música se oye: 6.5 dB bajo la voz, y al hablar solo se apartan los medios (donde vive la voz); el bajo y el brillo siguen
NIVELES_VOZ = {"musica": -22.0, "fx": -25.0, "voz": -15.5}
AGACHE = {"medios_db": -9.5, "extremos_db": -3.0, "fx_db": -7.0}


def _cancion(m: dict, dur: float, carpeta: str) -> str:
    """La canción del usuario: recortada (o repetida) al largo exacto, con entrada y salida suaves."""
    from videostudio.escenas.capa import ffmpeg_exe
    ruta = os.path.join(carpeta, "cancion.wav")
    pr = procesos.popen([ffmpeg_exe(), "-v", "error", "-y", "-stream_loop", "-1", "-ss", f"{m['desde']:.3f}", "-i", m["archivo"], "-t", f"{dur:.4f}", "-vn",
                         "-af", f"afade=t=in:d=0.03,afade=t=out:st={max(0.0, dur - 1.2):.3f}:d=1.2", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", ruta],
                        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    _, err = pr.communicate(timeout=120)
    procesos.quitar(pr)
    if pr.returncode != 0:
        raise ValueError("no pude leer la canción: " + (err or b"").decode("utf-8", "replace")[-160:])
    return ruta


def previa_b64(p: dict) -> str | None:
    """Música y voz de verdad (la misma mezcla del video, sin efectos: esos los toca la previa) en Opus para la página."""
    import base64
    from videostudio.escenas.capa import ffmpeg_exe
    from . import voz as V
    vs = V.pistas(p)
    if not p["musica"] and not vs:
        return None
    clave = hashlib.sha1(json.dumps(["p1", NIVELES_VOZ, AGACHE, p["musica"], cortes(p), duracion(p), p["escenas"][0]["estilo"], p["titulo"], p["marca"]["nombre"],
                                     [[x["ruta"], round(x["t"], 3), os.path.getmtime(x["ruta"])] for x in vs]]).encode()).hexdigest()[:20]
    f = _cache("movimiento_previa", clave + ".ogg")
    if not os.path.isfile(f):
        os.makedirs(os.path.dirname(f), exist_ok=True)
        with tempfile.TemporaryDirectory() as d:
            wav = mezclar({**p, "sfx": False}, [], musica(p, d), d)
            tmp = f"{f}.{os.getpid()}.ogg"
            pr = procesos.popen([ffmpeg_exe(), "-v", "error", "-y", "-i", wav, "-c:a", "libopus", "-b:a", "64k", "-f", "ogg", tmp],
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            pr.communicate(timeout=60)
            procesos.quitar(pr)
            if pr.returncode != 0:
                return None
            os.replace(tmp, f)
        _podar(os.path.dirname(f))
    with open(f, "rb") as fh:
        return base64.b64encode(fh.read()).decode("ascii")


def _podar(d: str, maximo: int = 24) -> None:
    fs = sorted((os.path.join(d, f) for f in os.listdir(d)), key=os.path.getmtime, reverse=True)
    for f in fs[maximo:]:
        try:
            os.remove(f)
        except OSError:
            pass


_VOL = {"golpe": -3, "impacto": -2, "boom": -2, "whoosh": -4, "swish": -8, "pop": -7, "clic_ui": -8, "glitch": -7, "riser": -11, "cristal": -11}
_PAR = {"riser": {"dur": 0.95}, "whoosh": {"dur": 0.55}, "glitch": {"dur": 0.32}}


def mezclar(p: dict, eventos: list[dict], mus: dict | None, carpeta: str) -> str | None:
    """Música + un efecto por cada cosa que se ve. −14 LUFS, pico real ≤ −1 dBTP."""
    from videostudio import musica_original as mo
    pistas = [{"ruta": mus["ruta"], "t": 0.0, "bus": "musica"}] if mus else []
    cache = _cache("movimiento_sfx")
    if p["sfx"]:
        ult: dict[str, float] = {}
        dur = duracion(p)
        for i, e in enumerate(eventos):
            k = mo.nombre_sfx(e["tipo"])
            if not k or e["t"] - ult.get(k, -9) < 0.07 or e["t"] > dur - 0.4:
                continue
            ult[k] = e["t"]
            r = mo.sfx_en_carpeta(k, cache, semilla=i % 3, **_PAR.get(k, {}))
            t = e["t"] - r["ancla"] if k != "riser" else e["t"]
            pistas.append({"ruta": r["ruta"], "t": t, "bus": "fx", "vol_db": _VOL.get(k, -6) + 1.5 * (e.get("fuerza", 1) - 1),
                           "pan": [0, -0.25, 0.25][i % 3] if k in ("pop", "swish", "clic_ui") else None})
    from . import voz as V
    vs = V.pistas(p)
    if not pistas and not vs:
        return None
    ruta = os.path.join(carpeta, "mezcla.wav")
    r = mo.mezclar(pistas, ruta, voz=vs or None, objetivo_lufs=-14.0, pico_dbfs=-2.1, duracion=duracion(p),
                   niveles=NIVELES_VOZ if vs else {"musica": -18.0, "fx": -21.0}, fundido_final=0.2, agache=AGACHE)
    if abs(r["lufs"] + 14.0) > 0.7:                   # el limitador se comió algo: segunda pasada compensada
        mo.mezclar([{"ruta": ruta, "t": 0.0, "bus": "musica"}], os.path.join(carpeta, "mezcla2.wav"), objetivo_lufs=-14.0 + min(1.5, -14.0 - r["lufs"]),
                   pico_dbfs=-2.1, duracion=duracion(p), niveles={"musica": -14.0}, fundido_final=0.0)
        return os.path.join(carpeta, "mezcla2.wav")
    return ruta


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8") as _fh:
        _t = json.load(_fh)
    _m = musica(_t["pieza"], _t["carpeta"])
    _fin = time.monotonic() + 120
    while not os.path.isfile(_t["eventos"]) and time.monotonic() < _fin:
        time.sleep(0.1)
    with open(_t["eventos"], encoding="utf-8") as _fh:
        _e = json.load(_fh)
    _w = mezclar(_t["pieza"], _e, _m, _t["carpeta"])
    with open(_t["res"] + ".tmp", "w", encoding="utf-8") as _fh:
        json.dump({"wav": _w}, _fh)
    os.replace(_t["res"] + ".tmp", _t["res"])
