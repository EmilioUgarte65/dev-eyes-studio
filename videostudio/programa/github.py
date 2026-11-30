# -*- coding: utf-8 -*-
"""Repos de GitHub: SOLO LECTURA por la API REST pública (nada de clonar ni ejecutar código).

Lee nombre, descripción, temas, estrellas, lenguajes, licencia, página del proyecto (`homepage`) y el README
(recortado); baja hasta 8 imágenes del README (sin insignias/«badges»; un GIF animado también se pasa a MP4) y la
tarjeta social. Si el repo tiene `homepage`, quien llama la captura además como web app.

Token: primero se pide sin token (repos públicos). Solo si responde 404 y hay `$GITHUB_TOKEN`/`$GH_TOKEN` (o
`gh auth token`, si se permite) se reintenta con él; el token viaja únicamente a api.github.com y nunca se registra.

    from videostudio.programa import github
    github.es_repo("https://github.com/dueno/repo")            # -> ("dueno", "repo")
    info = github.leer_repo("dueno", "repo", "<proyecto>/programa/readme", guardia=g)
"""
from __future__ import annotations

import base64
import os
import re
import shutil
import subprocess
import urllib.parse

from .seguridad import texto_seguro

API = "https://api.github.com"
RAW = "https://raw.githubusercontent.com"
MAX_README = 6000
MAX_IMAGENES = 8
_RE_REPO = re.compile(r"^https?://(?:www\.)?github\.com/([A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))/([A-Za-z0-9._-]{1,100}?)"
                      r"(?:\.git)?(?:[/?#].*)?$", re.I)
_RESERVADOS = {"orgs", "settings", "marketplace", "explore", "topics", "features", "sponsors", "about", "pricing",
               "login", "join", "search", "notifications", "collections", "trending", "enterprise", "apps", "users"}
_INSIGNIAS = re.compile(r"(shields\.io|badge|badgen\.net|travis-ci|circleci|codecov|coveralls|appveyor|codacy|"
                        r"snyk\.io|sonarcloud|readthedocs\.org/projects/.+/badge|/workflows/.+\.svg|actions/workflow|"
                        r"img\.shields|forthebadge|herokucdn\.com/deploy|deploy-button|buymeacoffee|ko-fi|"
                        r"star-history|contrib\.rocks|visitor|hits\.|komarev|github-readme-stats|wakatime|"
                        r"api\.netlify\.com/api/v1/badges)", re.I)
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class GithubError(RuntimeError):
    pass


def es_repo(url: str) -> tuple[str, str] | None:
    m = _RE_REPO.match((url or "").strip())
    if not m or m.group(1).lower() in _RESERVADOS:
        return None
    repo = m.group(2)
    if repo.lower().endswith(".git"):
        repo = repo[:-4]
    return m.group(1), repo


def _token(permitir_gh: bool) -> str | None:
    t = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if t:
        return t.strip()
    if not permitir_gh or not shutil.which("gh"):
        return None
    try:
        r = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=6, creationflags=_NO_WINDOW)
        t = (r.stdout or "").strip()
        return t if r.returncode == 0 and t and " " not in t else None
    except (OSError, subprocess.SubprocessError):
        return None


def _api(ruta: str, *, guardia, token: str | None, aceptar: str = "application/vnd.github+json", cancelar=None):
    from . import red
    enc = {"Accept": aceptar, "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        enc["Authorization"] = f"Bearer {token}"
    return red.obtener(API + ruta, guardia=guardia, max_bytes=3 * 1024 * 1024, timeout=20, encabezados=enc,
                       cancelar=cancelar, aceptar_error=True)


# ====================================================================== README
def imagenes_readme(md: str, dueno: str, repo: str, rama: str, ruta_readme: str = "README.md") -> list[dict]:
    """URLs absolutas de las imágenes del README (markdown y <img>), sin insignias. [{url, alt, svg}]"""
    base_dir = os.path.dirname(ruta_readme or "").replace("\\", "/")
    base_raw = f"{RAW}/{dueno}/{repo}/{rama}/" + (base_dir + "/" if base_dir else "")
    encontrados = []      # (posición, src, alt): en el orden del README
    for m in re.finditer(r"!\[([^\]]*)\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)", md or ""):
        encontrados.append((m.start(), m.group(2), m.group(1)))
    for m in re.finditer(r"<img\b[^>]*?\bsrc\s*=\s*[\"']([^\"']+)[\"'][^>]*>", md or "", re.I):
        alt = re.search(r"\balt\s*=\s*[\"']([^\"']*)[\"']", m.group(0), re.I)
        encontrados.append((m.start(), m.group(1), alt.group(1) if alt else ""))
    for m in re.finditer(r"^\s*\[[^\]]+\]:\s*(\S+\.(?:png|jpe?g|gif|webp|svg))\s*$", md or "", re.I | re.M):
        encontrados.append((m.start(), m.group(1), ""))
    encontrados.sort(key=lambda e: e[0])
    out, vistos = [], set()
    for _, src, alt in encontrados:
        src = src.strip()
        if not src or src.startswith(("data:", "#", "javascript:")):
            continue
        if src.startswith("//"):
            src = "https:" + src
        if not re.match(r"^https?://", src, re.I):
            if src.startswith("/"):                    # relativa a la raíz del repo
                src = f"{RAW}/{dueno}/{repo}/{rama}{src}"
            else:
                src = urllib.parse.urljoin(base_raw, src[2:] if src.startswith("./") else src)
        mm = re.match(r"^https?://github\.com/([^/]+)/([^/]+)/(?:blob|raw)/(.+)$", src, re.I)
        if mm:
            src = f"{RAW}/{mm.group(1)}/{mm.group(2)}/{mm.group(3)}"
        src = src.replace("?raw=true", "")
        if _INSIGNIAS.search(src):
            continue
        es_svg = src.lower().split("?")[0].endswith(".svg")
        if es_svg and not re.search(r"logo|banner|hero|icon|brand", src + " " + alt, re.I):
            continue                                  # los SVG de README casi siempre son insignias
        if src in vistos:
            continue
        vistos.add(src)
        out.append({"url": src, "alt": texto_seguro(alt, 80), "svg": es_svg})
    return out


def resumen_readme(md: str) -> dict:
    """Primer título y primer párrafo de texto del README (sin markdown)."""
    titulo, parrafo = "", ""
    sin_codigo = re.sub(r"```.*?```", " ", md or "", flags=re.S)
    for linea in sin_codigo.splitlines():
        s = linea.strip()
        if not titulo:
            m = re.match(r"^#{1,2}\s+(.+)$", s) or re.match(r"^<h1[^>]*>(.*?)</h1>", s, re.I)
            if m:
                titulo = re.sub(r"<[^>]+>|[*_`]", "", m.group(1)).strip()
                continue
        if not parrafo and s and not s.startswith(("#", "!", "<", "[", "|", "-", "*", ">", "```")):
            limpio = re.sub(r"!\[[^\]]*\]\([^)]*\)|\[([^\]]+)\]\([^)]*\)|<[^>]+>|[*_`]", r"\1", s).strip()
            if len(limpio) > 25:
                parrafo = limpio
        if titulo and parrafo:
            break
    return {"titulo": texto_seguro(titulo, 100), "parrafo": texto_seguro(parrafo, 300)}


# ====================================================================== imágenes
def _guardar_imagen(datos: bytes, destino_base: str, *, log=None) -> dict | None:
    """Valida con PIL y guarda como PNG/JPG (medidas pares). GIF animado: primer cuadro + MP4."""
    import io

    from PIL import Image

    from .capturas import guardar_jpg, recortar_par
    try:
        img = Image.open(io.BytesIO(datos))
        img.load()
    except Exception:  # noqa: BLE001  (no es imagen)
        return None
    animado = getattr(img, "n_frames", 1) > 1 and (img.format or "").upper() in ("GIF", "PNG", "WEBP")
    img.seek(0)
    if min(img.size) < 40:
        return None
    if img.mode in ("RGBA", "LA", "P") and (img.format or "").upper() != "JPEG":
        ruta = destino_base + ".png"
        im = recortar_par(img.convert("RGBA"))
        if max(im.size) > 2400:
            im.thumbnail((2400, 2400), Image.LANCZOS)
            im = recortar_par(im)
        im.save(ruta, "PNG", optimize=True)
        w, h = im.size
    else:
        ruta = destino_base + ".jpg"
        w, h = guardar_jpg(img, ruta, max_lado=2400)
    out = {"ruta": ruta, "ancho": w, "alto": h, "animado": animado}
    if animado and (img.format or "").upper() == "GIF":
        mp4 = destino_base + ".mp4"
        try:
            from .recorrido import _ffmpeg
            from videostudio.engine import procesos
            tmp = destino_base + ".gif"
            with open(tmp, "wb") as fh:
                fh.write(datos)
            r = procesos.correr([_ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-i", tmp, "-movflags",
                                 "+faststart", "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2:flags=lanczos,fps=30,"
                                 "format=yuv420p", "-c:v", "libx264", "-crf", "18", "-t", "30", "-an", mp4], timeout=120)
            os.remove(tmp)
            if r.returncode == 0 and os.path.isfile(mp4):
                out["video"] = mp4
        except Exception as e:  # noqa: BLE001  (sin video del GIF: queda su primer cuadro)
            if log:
                log(f"   GIF a MP4 no se pudo ({type(e).__name__})")
    return out


# ====================================================================== todo junto
def leer_repo(dueno: str, repo: str, destino: str, *, guardia, cancelar=None, log=None, permitir_gh: bool = True,
              max_imagenes: int = MAX_IMAGENES, rasterizar=None) -> dict:
    """Datos del repo + README + imágenes descargadas en `destino`. `rasterizar(bytes) -> png|None` (opcional)
    convierte un SVG de logo con el navegador."""
    from . import red
    log = log or (lambda m: None)
    token = None
    r = _api(f"/repos/{dueno}/{repo}", guardia=guardia, token=None, cancelar=cancelar)
    if r.estado == 404:
        token = _token(permitir_gh)
        if token:
            r = _api(f"/repos/{dueno}/{repo}", guardia=guardia, token=token, cancelar=cancelar)
    if r.estado == 404:
        raise GithubError(f"No encontré el repo {dueno}/{repo} (¿es privado? define GITHUB_TOKEN o entra con gh).")
    if r.estado == 403:
        raise GithubError("GitHub no me dejó leer el repo ahora (límite de consultas); intenta en un rato.")
    if r.estado >= 400:
        raise GithubError(f"GitHub respondió {r.estado} al leer el repo.")
    d = r.json()
    rama = d.get("default_branch") or "main"
    info = {
        "repo": f"{dueno}/{repo}", "url": d.get("html_url") or f"https://github.com/{dueno}/{repo}",
        "nombre": texto_seguro(d.get("name") or repo, 80), "descripcion": texto_seguro(d.get("description"), 300),
        "temas": [texto_seguro(t, 30) for t in (d.get("topics") or [])][:12],
        "estrellas": int(d.get("stargazers_count") or 0), "forks": int(d.get("forks_count") or 0),
        "lenguaje": texto_seguro(d.get("language"), 30), "licencia": texto_seguro((d.get("license") or {}).get("spdx_id"), 30),
        "homepage": (d.get("homepage") or "").strip(), "rama": rama, "privado": bool(d.get("private")),
        "archivado": bool(d.get("archived")), "avatar": (d.get("owner") or {}).get("avatar_url") or "",
        "lenguajes": [], "readme": "", "readme_titulo": "", "readme_parrafo": "", "imagenes": [], "con_token": bool(token),
    }
    try:
        rl = _api(f"/repos/{dueno}/{repo}/languages", guardia=guardia, token=token, cancelar=cancelar)
        if rl.estado == 200:
            langs = rl.json()
            tot = sum(langs.values()) or 1
            info["lenguajes"] = [{"nombre": texto_seguro(k, 30), "frac": round(v / tot, 3)}
                                 for k, v in sorted(langs.items(), key=lambda kv: -kv[1])[:6]]
    except Exception:  # noqa: BLE001  (los lenguajes son un extra)
        pass
    md, ruta_readme = "", "README.md"
    try:
        rr = _api(f"/repos/{dueno}/{repo}/readme", guardia=guardia, token=token, cancelar=cancelar)
        if rr.estado == 200:
            j = rr.json()
            ruta_readme = j.get("path") or "README.md"
            if j.get("encoding") == "base64" and j.get("content"):
                md = base64.b64decode(j["content"]).decode("utf-8", "replace")
    except Exception as e:  # noqa: BLE001
        log(f"   README no disponible ({type(e).__name__})")
    info["readme"] = md[:MAX_README]
    info.update({("readme_" + k): v for k, v in resumen_readme(md).items()})
    os.makedirs(destino, exist_ok=True)
    n = 0
    for im in imagenes_readme(md, dueno, repo, rama, ruta_readme):
        if n >= max_imagenes or (cancelar and cancelar()):
            break
        try:
            rr = red.obtener(im["url"], guardia=guardia, max_bytes=15 * 1024 * 1024, timeout=25, cancelar=cancelar)
        except Exception as e:  # noqa: BLE001  (una imagen rota no detiene a las demás)
            log(f"   imagen del README no se pudo ({type(e).__name__})")
            continue
        datos = rr.contenido
        if im["svg"] or "svg" in rr.tipo:
            datos = rasterizar(datos) if rasterizar else None
            if not datos:
                continue
        g = _guardar_imagen(datos, os.path.join(destino, f"readme_{n + 1}"), log=log)
        if g:
            n += 1
            g.update(alt=im["alt"], url=im["url"])
            info["imagenes"].append(g)
    try:     # tarjeta social que arma GitHub (título, descripción y estrellas)
        ro = red.obtener(f"https://opengraph.githubassets.com/1/{dueno}/{repo}", guardia=guardia,
                         max_bytes=4 * 1024 * 1024, timeout=20, cancelar=cancelar)
        g = _guardar_imagen(ro.contenido, os.path.join(destino, "tarjeta_github"), log=log)
        if g:
            info["tarjeta"] = g
    except Exception:  # noqa: BLE001  (extra)
        pass
    return info
