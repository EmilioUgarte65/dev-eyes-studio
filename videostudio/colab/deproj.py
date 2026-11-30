# -*- coding: utf-8 -*-
"""Exportar e importar el proyecto completo (.deproj) para llevarlo a otra PC (H5).

Un .deproj es un zip:
    deproj.json      {formato: "deveyes-proyecto/1", nombre, exportado, perfil, carpeta_origen, externos {ruta: interna}}
    proyecto/…       la carpeta del proyecto (sin cachés, sin renders salvo que se pidan, sin versiones exportadas)
    externos/…       los medios que estaban fuera de la carpeta (videos agregados por ruta), si se incluyen

Al importar se revisan las rutas del zip (sin "..", absolutas ni unidades), se crea una carpeta nueva en los
proyectos del perfil activo y se reescriben en los JSON las rutas de la carpeta vieja y de los medios externos.
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import re
import shutil
import zipfile
from videostudio import legado as _legado

FORMATO = "deveyes-proyecto/1"
EXCLUIR_DIRS = {"autoguardado"}
MAX_TOTAL = 40 * 1024 ** 3   # 40 GB descomprimido


def _excluir(rel: str, con_renders: bool, con_versiones: bool) -> bool:
    partes = rel.replace("\\", "/").split("/")
    if any(p.startswith(".cache") or p in ("__pycache__",) for p in partes):
        return True
    if partes[0] in EXCLUIR_DIRS or partes[-1].endswith((".tmp", ".lock")) or partes[-1] in ("estado.json",):
        return True
    if partes[0] == "colab" and len(partes) > 1 and partes[1] in ("versiones", "sesion.json"):
        return not con_versiones or partes[1] == "sesion.json"
    if partes[0] == "salidas" and not con_renders:
        return True
    return False


def exportar(proy, destino: str, incluir_medios: bool = True, incluir_renders: bool = False,
             incluir_versiones: bool = False) -> dict:
    carpeta = proy.carpeta
    externos, n = {}, 0
    for m in proy.medios():
        r = os.path.abspath(m["ruta"])
        if not os.path.normcase(r).startswith(os.path.normcase(carpeta + os.sep)) and os.path.isfile(r) and r not in externos:
            n += 1
            externos[r] = f"externos/{n:03d}_{re.sub(r'[^\w.\- ]+', '_', os.path.basename(r))}"
    try:
        from videostudio import perfiles
        perfil = perfiles.leer()["nombre"]
    except Exception:
        perfil = None
    meta = {"formato": FORMATO, "nombre": proy.meta.get("nombre") or proy.id, "id": proy.id,
            "exportado": _dt.datetime.now().isoformat(timespec="seconds"), "perfil": perfil,
            "carpeta_origen": carpeta, "externos": externos if incluir_medios else {},
            "externos_no_incluidos": [] if incluir_medios else list(externos)}
    os.makedirs(os.path.dirname(os.path.abspath(destino)), exist_ok=True)
    tmp = destino + ".parcial"
    total = 0
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
        z.writestr("deproj.json", json.dumps(meta, ensure_ascii=False, indent=1))
        for base, dirs, archivos in os.walk(carpeta):
            dirs[:] = [d for d in dirs if not d.startswith(".cache")]
            for a in archivos:
                r = os.path.join(base, a)
                rel = os.path.relpath(r, carpeta)
                if _excluir(rel, incluir_renders, incluir_versiones):
                    continue
                comp = zipfile.ZIP_STORED if a.lower().endswith((".mp4", ".mov", ".mkv", ".webm", ".jpg", ".png", ".mp3", ".m4a", ".zip")) else zipfile.ZIP_DEFLATED
                z.write(r, "proyecto/" + rel.replace("\\", "/"), compress_type=comp)
                total += os.path.getsize(r)
        if incluir_medios:
            for r, interno in externos.items():
                z.write(r, interno, compress_type=zipfile.ZIP_STORED)
                total += os.path.getsize(r)
    os.replace(tmp, destino)
    return {"ruta": destino, "bytes": os.path.getsize(destino), "externos": len(meta["externos"]),
            "externos_no_incluidos": len(meta["externos_no_incluidos"])}


def _seguro(nombre: str) -> bool:
    n = nombre.replace("\\", "/")
    return not (n.startswith("/") or ":" in n or any(p == ".." for p in n.split("/")))


def leer_meta(ruta_zip: str) -> dict:
    with zipfile.ZipFile(ruta_zip) as z:
        nombres = set(z.namelist())
        interno = "deproj.json" if "deproj.json" in nombres else _legado.MANIFIESTO_PROYECTO_VIEJO   # exportados antes
        try:
            meta = json.loads(z.read(interno).decode("utf-8"))
        except KeyError:
            raise ValueError("El archivo no es un proyecto .deproj de Dev-eyes Studio")
    if _legado.formato(meta.get("formato")) != FORMATO:
        raise ValueError("Formato de .deproj no reconocido")
    return meta


def _variantes(ruta: str) -> list[str]:
    """Formas en que una ruta puede aparecer dentro de un JSON (barras invertidas escapadas o normales)."""
    r = os.path.normpath(ruta)
    out = {json.dumps(r)[1:-1], json.dumps(r.replace("\\", "/"))[1:-1]}
    return sorted(out, key=len, reverse=True)


def importar(ruta_zip: str, raiz: str, nombre: str | None = None) -> dict:
    """Importa el .deproj en `raiz` (carpeta de proyectos del perfil). Devuelve {carpeta, nombre, id}."""
    from videostudio.pipeline.proyecto import Proyecto, slug
    meta = leer_meta(ruta_zip)
    nombre = (nombre or meta.get("nombre") or "Proyecto importado").strip()[:120]
    base, n, nom = nombre, 2, nombre
    while os.path.exists(os.path.join(raiz, slug(nom))):
        nom, n = f"{base} {n}", n + 1
    dest = os.path.join(raiz, slug(nom))
    with zipfile.ZipFile(ruta_zip) as z:
        infos = z.infolist()
        if sum(i.file_size for i in infos) > MAX_TOTAL:
            raise ValueError("El proyecto es demasiado grande")
        for i in infos:
            if not _seguro(i.filename):
                raise ValueError(f"Ruta no permitida dentro del .deproj: {i.filename}")
        if not any(i.filename == "proyecto/proyecto.json" for i in infos):
            raise ValueError("El .deproj no trae proyecto.json")
        os.makedirs(dest)
        try:
            mapa_ext = {}
            for i in infos:
                if i.is_dir():
                    continue
                if i.filename.startswith("proyecto/"):
                    out = os.path.join(dest, *i.filename[len("proyecto/"):].split("/"))
                elif i.filename.startswith("externos/"):
                    out = os.path.join(dest, "media", "externos", i.filename.split("/", 1)[1])
                else:
                    continue
                os.makedirs(os.path.dirname(out), exist_ok=True)
                with z.open(i) as src, open(out, "wb") as dst:
                    shutil.copyfileobj(src, dst, 1024 * 1024)
            for orig, interno in (meta.get("externos") or {}).items():
                mapa_ext[orig] = os.path.join(dest, "media", "externos", interno.split("/", 1)[1])
            reemplazos = []
            for orig, nuevo in mapa_ext.items():
                for a, b in zip(_variantes(orig), _variantes(nuevo)):
                    reemplazos.append((a, b))
            if meta.get("carpeta_origen"):
                for a, b in zip(_variantes(meta["carpeta_origen"]), _variantes(dest)):
                    reemplazos.append((a, b))
            # una sola pasada (lo ya reemplazado no se vuelve a tocar: la carpeta nueva puede empezar como la vieja)
            mapa = {}
            for x, y in reemplazos:
                mapa.setdefault(x, y)
            patron = re.compile("|".join(re.escape(x) for x in sorted(mapa, key=len, reverse=True))) if mapa else None
            for base_, _d, archivos in os.walk(dest):
                for a in archivos:
                    if not a.endswith((".json", ".jsonl")) or patron is None:
                        continue
                    r = os.path.join(base_, a)
                    with open(r, encoding="utf-8", errors="replace") as fh:
                        t = fh.read()
                    t2 = patron.sub(lambda m: mapa[m.group(0)], t)
                    if t2 != t:
                        with open(r, "w", encoding="utf-8") as fh:
                            fh.write(t2)
            os.makedirs(os.path.join(dest, "salidas"), exist_ok=True)
            p = Proyecto(dest)
            m = p.meta
            m["nombre"] = nom
            m["importado"] = {"de": meta.get("perfil"), "exportado": meta.get("exportado"),
                              "ts": _dt.datetime.now().isoformat(timespec="seconds")}
            p._guardar_meta(m)
        except Exception:
            shutil.rmtree(dest, ignore_errors=True)
            raise
    faltan = [x for x in meta.get("externos_no_incluidos") or [] if not os.path.isfile(x)]
    return {"carpeta": dest, "id": os.path.basename(dest), "nombre": nom, "medios_faltantes": faltan}
