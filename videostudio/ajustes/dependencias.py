# -*- coding: utf-8 -*-
"""Estado de las dependencias con semáforo (ok | aviso | falta | error) y la acción para instalar/reparar."""
from __future__ import annotations

import glob
import importlib.metadata as md
import json
import os
import re
import shutil
import sys

from . import sistema

RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GRUPOS = {"base": ("requirements.txt", "requirements-analisis.txt", "requirements-app.txt"),
          "voz": ("requirements-voz.txt",),
          "caras": ("requirements-caras.txt",)}   # mediapipe + absl-py, se instalan con --no-deps


def _dep(id_, nombre, semaforo, detalle="", version=None, ruta=None, accion=None, critico=False, ayuda=""):
    return {"id": id_, "nombre": nombre, "semaforo": semaforo, "detalle": detalle, "version": version,
            "ruta": ruta, "accion": accion, "critico": critico, "ayuda": ayuda}


# ----------------------------------------------------------------------------- pip
def leer_requisitos(grupo: str) -> list[dict]:
    """[{nombre, requisito, opcional}] de los requirements*.txt del grupo. Una línea de comentario con
    "opcional" marca como opcionales los paquetes siguientes; "obligatorio" o "# ---" sin "opcional" lo quita."""
    out, vistos = [], set()
    for f in GRUPOS[grupo]:
        opcional = grupo in ("voz", "caras")
        try:
            lineas = open(os.path.join(RAIZ, f), encoding="utf-8").read().splitlines()
        except OSError:
            continue
        for ln in lineas:
            s = ln.strip()
            if s.startswith("#"):
                t = s.lower()
                if "opcional" in t:
                    opcional = True
                elif "obligatorio" in t or t.startswith("# ---"):
                    opcional = grupo == "voz" and "obligatorio" not in t
                continue
            req = s.split("#")[0].strip()
            m = re.match(r"^([A-Za-z0-9_.\-]+)", req)
            if not m or m.group(1).lower() in vistos:
                continue
            vistos.add(m.group(1).lower())
            out.append({"nombre": m.group(1), "requisito": req, "opcional": opcional})
    return out


def _version_pip(nombre: str) -> str | None:
    try:
        return md.version(nombre)
    except md.PackageNotFoundError:
        return None


def paquetes_faltantes(grupo: str, incluir_opcionales: bool = False) -> list[dict]:
    return [r for r in leer_requisitos(grupo)
            if (incluir_opcionales or not r["opcional"] or grupo in ("voz", "caras")) and not _version_pip(r["nombre"])]


def estado_pip(grupo: str) -> dict:
    reqs = leer_requisitos(grupo)
    filas = [{**r, "version": _version_pip(r["nombre"])} for r in reqs]
    falt_ob = [f["nombre"] for f in filas if not f["version"] and not f["opcional"]]
    falt_op = [f["nombre"] for f in filas if not f["version"] and f["opcional"]]
    if grupo == "caras":
        falt = falt_ob + falt_op
        sem = "ok" if not falt else "aviso"
        det = "Todo instalado" if sem == "ok" else f"Faltan: {', '.join(falt)} (solo para las caras animadas)"
        return _dep("pip_caras", "Paquetes de caras: MediaPipe (opcional)", sem, det,
                    accion="pip_caras" if sem != "ok" else None,
                    ayuda="mediapipe==1.0.1 y absl-py se instalan con --no-deps para no meter opencv-contrib "
                          "encima de opencv-python.") | {"paquetes": filas}
    if grupo == "voz":
        sem = "ok" if not (falt_ob or falt_op) else "aviso"
        det = "Todo instalado" if sem == "ok" else f"Faltan: {', '.join(falt_ob + falt_op)} (solo para la voz del micrófono)"
        return _dep("pip_voz", "Paquetes de voz (opcional)", sem, det, accion="pip_voz" if sem != "ok" else None,
                    ayuda="Separar y subtitular la voz. Descarga grande (torch).") | {"paquetes": filas}
    sem = "falta" if falt_ob else ("aviso" if falt_op else "ok")
    det = (f"Faltan: {', '.join(falt_ob)}" if falt_ob else
           f"Opcionales sin instalar: {', '.join(falt_op)} (hay respaldo)" if falt_op else f"{len(filas)} paquetes al día")
    return _dep("pip_base", "Paquetes de Python", sem, det, accion="pip_base" if falt_ob else None, critico=True,
                ayuda="requirements.txt, requirements-analisis.txt y requirements-app.txt") | {"paquetes": filas}


# ----------------------------------------------------------------------------- programas
def _winget_bin(patron: str) -> str | None:
    loc = os.environ.get("LOCALAPPDATA", "")
    for base in (os.path.join(loc, "Microsoft", "WinGet", "Links"),):
        r = os.path.join(base, patron)
        if os.path.isfile(r):
            return r
    hits = glob.glob(os.path.join(loc, "Microsoft", "WinGet", "Packages", "Gyan.FFmpeg*", "*", "bin", patron))
    return sorted(hits)[-1] if hits else None


def buscar_ffmpeg(nombre: str = "ffmpeg") -> str | None:
    r = shutil.which(nombre)
    if r:
        return r
    r = _winget_bin(nombre + ".exe")
    if r:  # instalado con winget pero el PATH del proceso es viejo: se agrega para esta sesión
        os.environ["PATH"] = os.path.dirname(r) + os.pathsep + os.environ.get("PATH", "")
    return r


def estado_ffmpeg() -> list[dict]:
    out = []
    for n in ("ffmpeg", "ffprobe"):
        r = buscar_ffmpeg(n)
        if not r:
            out.append(_dep(n, n, "falta", "No está en el PATH", accion="ffmpeg", critico=True,
                            ayuda="Necesario para analizar y renderizar."))
            continue
        cod, txt = sistema.correr([r, "-hide_banner", "-version"])
        m = re.search(r"version\s+(\S+)", txt)
        ver = m.group(1) if m else None
        mayor = re.match(r"n?(\d+)", ver or "")
        sem = "ok" if cod == 0 and mayor and int(mayor.group(1)) >= 8 else ("aviso" if cod == 0 else "error")
        det = "Correcto" if sem == "ok" else ("Se recomienda la versión 8 o posterior" if sem == "aviso" else txt[:200])
        if n == "ffmpeg" and cod == 0:
            _, enc = sistema.correr([r, "-hide_banner", "-encoders"])
            det += " · NVENC disponible" if "h264_nvenc" in enc else " · sin NVENC (se usará la CPU)"
        out.append(_dep(n, n, sem, det, ver, r, accion="ffmpeg" if sem != "ok" else None, critico=True))
    return out


def estado_python() -> dict:
    v = sys.version_info
    sem = "ok" if (v.major, v.minor) >= (3, 11) else "error"
    return _dep("python", "Python", sem, "Correcto" if sem == "ok" else "Se necesita Python 3.11 o posterior (3.12 recomendado)",
                f"{v.major}.{v.minor}.{v.micro}", sys.executable, critico=True,
                ayuda="Se instala desde python.org o con: winget install Python.Python.3.12")


def estado_gpu() -> dict:
    cod, txt = sistema.correr(["nvidia-smi", "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader"])
    gpu = txt.splitlines()[0].strip() if cod == 0 and txt else None
    torch = None
    if _version_pip("torch"):
        cod2, t2 = sistema.correr([sys.executable, "-c",
                                   "import json,torch;print(json.dumps({'v':torch.__version__,'cuda':torch.cuda.is_available(),"
                                   "'cv':torch.version.cuda,'dev':torch.cuda.get_device_name(0) if torch.cuda.is_available() else None}))"],
                                  timeout=90)
        try:
            torch = json.loads(t2.strip().splitlines()[-1]) if cod2 == 0 else None
        except (ValueError, IndexError):
            torch = None
    if not gpu:
        return _dep("gpu", "GPU y CUDA", "aviso", "Sin GPU NVIDIA: todo funciona con la CPU (más lento).",
                    ayuda="Opcional.")
    if torch and torch.get("cuda"):
        return _dep("gpu", "GPU y CUDA", "ok", f"{gpu} · torch {torch['v']} con CUDA {torch['cv']}", ruta=None)
    det = f"{gpu} · " + ("torch sin CUDA (la voz irá por CPU)" if torch else "torch no instalado (solo lo usa la voz)")
    return _dep("gpu", "GPU y CUDA", "aviso", det, accion="torch_cuda" if torch else None,
                ayuda="Opcional: acelera la separación de voz.")


def estado_programa(id_, nombre, exe, accion, ayuda, arg="--version") -> dict:
    r = shutil.which(exe)
    if not r:
        return _dep(id_, nombre, "aviso", "No instalado", accion=accion, ayuda=ayuda)
    cod, txt = sistema.correr([r, arg])
    m = re.search(r"\d+\.\d+(\.\d+)?", txt or "")
    return _dep(id_, nombre, "ok" if cod == 0 else "error", "Correcto" if cod == 0 else txt[:200],
                m.group(0) if m else None, r, ayuda=ayuda)


def estado_claude() -> dict:
    from .claude_cli import estado
    e = estado()
    acc = "claude_nativo" if e["semaforo"] == "falta" else None
    return _dep("claude", "Claude Code CLI", e["semaforo"], e["resumen"], e["version"], e["ruta"], accion=acc,
                critico=True, ayuda="El cerebro que arma y ajusta los videos con tu licencia.") | {"claude": e}


def todas(rapido: bool = False) -> list[dict]:
    deps = [estado_python(), *estado_ffmpeg(), estado_pip("base"), estado_claude()]
    if not rapido:
        deps += [estado_programa("git", "Git for Windows", "git", "git",
                                 "Recomendado por Claude Code en Windows (da Git Bash); si falta usa PowerShell."),
                 estado_programa("node", "Node.js", "node", "node", "Solo si instalas Claude Code con npm (Node 22+)."),
                 estado_gpu(), estado_pip("voz"), estado_pip("caras"),
                 estado_programa("winget", "WinGet", "winget", None, "Lo usa la app para instalar ffmpeg, Git y Node.")]
    return deps


def criticos_faltantes() -> list[dict]:
    return [d for d in todas(rapido=True) if d["critico"] and d["semaforo"] in ("falta", "error")]
