# -*- coding: utf-8 -*-
"""Para una IA que trabaja en su propia computadora de la nube (Muse, Manus, ChatGPT, Claude…), sin nada instalado con el usuario.

    python3 nube.py                                 # prepara todo aquí dentro (carpeta .nube) y dice qué falta o qué está bloqueado
    python3 nube.py <orden> mi-video …              # las mismas órdenes de `videostudio.paso` (inicio, guia, guion, mockup, previa, final…)
    python3 nube.py --fondo                         # lo mismo en segundo plano (puede tardar 10 minutos); se revisa con `python3 nube.py estado`
    python3 nube.py previa mi-video --fondo         # una orden larga en segundo plano
    python3 nube.py estado mi-video                 # cómo va

No toca el sistema salvo que haga falta `apt-get` y ya seas administrador. Solo usa la biblioteca estándar.
"""
import base64
import hashlib
import io
import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.request

RAIZ = os.path.dirname(os.path.abspath(__file__))
NUBE = os.path.join(RAIZ, ".nube")
BIN = os.path.join(NUBE, "bin")
ENTORNO = os.path.join(NUBE, "entorno.json")
PY_MIN = (3, 11)
# Chromium suelto con sus bibliotecas (@sparticuz/chromium, MIT): último recurso si no hay apt ni la descarga de Playwright.
NPM_VER = "158.0.0"
NPM_URL = "https://registry.npmjs.org/@sparticuz/chromium/-/chromium-%s.tgz" % NPM_VER
NPM_SHA512 = "Rm/Jg2u7SVYAz/GTqAg4IqGoa1VDZEuqW8OPIe92T/vUa32r+Y5nIM7MnkFIXmjkBBEj/4OezoUnU+rsLxYz/g=="
SITIOS = (("pypi.org", "https://pypi.org/simple/pip/", "instalar las piezas de Python", True),
          ("files.pythonhosted.org", "https://files.pythonhosted.org/", "instalar las piezas de Python", True),
          ("deb.debian.org", "http://deb.debian.org/debian/", "instalar el navegador y ffmpeg (hay alternativas)", False),
          ("cdn.playwright.dev", "https://cdn.playwright.dev/", "bajar el navegador (hay alternativas)", False),
          ("registry.npmjs.org", "https://registry.npmjs.org/", "bajar el navegador (hay alternativas)", False),
          ("github.com", "https://github.com/", "bajar el banco de instrumentos", False),
          ("ftp.osuosl.org", "https://ftp.osuosl.org/pub/", "bajar el banco de instrumentos (alternativa)", False),
          ("api.fish.audio", "https://api.fish.audio/", "la voz", False))


def di(*a):
    print(*a, flush=True)


def correr(cmd, t=900, env=None, entrada=None):
    """(código, texto): nunca lanza; el texto trae lo último que dijo."""
    try:
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=t, env=env, input=entrada)
        return r.returncode, r.stdout.decode("utf-8", "replace")
    except (OSError, subprocess.TimeoutExpired) as ex:
        return 1, "%s: %s" % (type(ex).__name__, ex)


def baja(url, t=120, tope=200_000_000):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "dev-eyes-studio"}), timeout=t) as r:
        d = r.read(tope + 1)
    if len(d) > tope:
        raise ValueError("pesa más de lo esperado")
    return d


def llega(url):
    """¿La red deja llegar? Una respuesta 404 o 401 del sitio también cuenta; un rechazo del proxy (407 o 403 sin sitio) no."""
    try:
        urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "dev-eyes-studio"}), timeout=15).close()
        return True
    except urllib.error.HTTPError as ex:
        return ex.code != 407
    except Exception:  # noqa: BLE001 - cualquier otro fallo es «no llega»
        return False


# ------------------------------------------------------------------ Python
def py():
    v = os.path.join(NUBE, "venv", "Scripts" if os.name == "nt" else "bin", "python.exe" if os.name == "nt" else "python")
    return v if os.path.isfile(v) else ""


def python_base():
    if sys.version_info[:2] >= PY_MIN:
        return sys.executable
    for n in ("python3.13", "python3.12", "python3.11"):
        if shutil.which(n):
            return shutil.which(n)
    return ""


def hacer_python():
    base = python_base()
    if not base:
        return "hace falta Python %d.%d o más nuevo (aquí hay %s)" % (PY_MIN + (platform.python_version(),))
    if not py():
        cod, sal = correr([base, "-m", "venv", os.path.join(NUBE, "venv")])
        if cod or correr([py() or "no-hay", "-m", "pip", "--version"])[0]:           # Debian sin python3-venv: se arma sin pip y pip se baja aparte
            shutil.rmtree(os.path.join(NUBE, "venv"), ignore_errors=True)
            cod, sal = correr([base, "-m", "venv", "--without-pip", os.path.join(NUBE, "venv")])
            if cod or not py():
                return "no se pudo crear el entorno de Python: " + sal[-400:]
    if correr([py(), "-m", "pip", "--version"])[0]:
        try:
            u = next(x for x in json.loads(baja("https://pypi.org/pypi/pip/json"))["urls"] if x["filename"].endswith(".whl"))
            d = baja(u["url"])
            if hashlib.sha256(d).hexdigest() != u["digests"]["sha256"]:
                return "la descarga de pip llegó incompleta"
        except Exception as ex:  # noqa: BLE001
            return "no se pudo bajar pip de pypi.org (%s)" % ex
        w = os.path.join(NUBE, u["filename"])
        with open(w, "wb") as f:
            f.write(d)
        cod, sal = correr([py(), os.path.join(w, "pip"), "install", "-q", w])
        os.remove(w)
        if cod:
            return "no se pudo instalar pip: " + sal[-400:]
    req = os.path.join(RAIZ, "requirements-nube.txt")
    with open(req, "rb") as f, open(os.path.join(RAIZ, "requirements.txt"), "rb") as g:
        huella = hashlib.sha256(f.read() + g.read()).hexdigest()
    marca = os.path.join(NUBE, "piezas.txt")
    if os.path.isfile(marca) and open(marca).read() == huella:
        return ""
    for _ in range(3):
        cod, sal = correr([py(), "-m", "pip", "install", "-q", "--disable-pip-version-check", "--retries", "3", "-r", req], t=1800)
        if not cod:
            with open(marca, "w") as f:
                f.write(huella)
            return ""
    return "no se pudieron instalar las piezas de Python: " + sal[-600:]


# ------------------------------------------------------------------ apt (solo si ya eres administrador)
_apt = {}


def apt(*paquetes):
    if not shutil.which("apt-get") or os.name == "nt":
        return False
    pre = [] if os.geteuid() == 0 else ["sudo", "-n"]
    if pre and (not shutil.which("sudo") or correr(["sudo", "-n", "true"], t=20)[0]):
        return False
    env = dict(os.environ, DEBIAN_FRONTEND="noninteractive")
    if not _apt.get("listo"):
        _apt["listo"] = correr(pre + ["apt-get", "update", "-q"], t=300, env=env)[0] == 0
    return bool(_apt["listo"]) and correr(pre + ["apt-get", "install", "-y", "-q", "--no-install-recommends"] + list(paquetes), t=900, env=env)[0] == 0


# ------------------------------------------------------------------ ffmpeg
def ffmpeg_ok(exe):
    if not exe:
        return False
    cod, sal = correr([exe, "-hide_banner", "-encoders"], t=60)
    return cod == 0 and "libx264" in sal and " aac " in sal


def hacer_ffmpeg():
    p = os.path.join(BIN, "ffmpeg")
    for c in (shutil.which("ffmpeg"), p if os.path.exists(p) else ""):
        if ffmpeg_ok(c):
            return ""
    if not correr([py(), "-m", "pip", "install", "-q", "--disable-pip-version-check", "imageio-ffmpeg"], t=900)[0]:      # trae el programa dentro
        cod, sal = correr([py(), "-c", "import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())"])
        exe = sal.strip().splitlines()[-1] if sal.strip() else ""
        if not cod and ffmpeg_ok(exe):
            if os.path.lexists(p):
                os.remove(p)
            os.symlink(exe, p)
            return ""
    if apt("ffmpeg") and ffmpeg_ok(shutil.which("ffmpeg")):
        return ""
    return "no se pudo instalar ffmpeg (ni con pip ni con apt)"


# ------------------------------------------------------------------ lo que maneja el navegador (Playwright trae un Node que en equipos mínimos no arranca)
def _motor_ok(node):
    env = dict(os.environ)
    if node:
        env["PLAYWRIGHT_NODEJS_PATH"] = node
    return correr([py(), "-m", "playwright", "--version"], t=60, env=env)[0] == 0


def _node_de_pip():
    if correr([py(), "-m", "pip", "install", "-q", "--disable-pip-version-check", "nodejs-wheel-binaries>=22,<23"], t=600)[0]:
        return ""
    cod, sal = correr([py(), "-c", "import nodejs_wheel, os; print(os.path.join(os.path.dirname(nodejs_wheel.__file__), 'bin', 'node'))"])
    return sal.strip() if not cod else ""


def hacer_motor(ent):
    for f in (lambda: ent.get("node") or "", lambda: "", lambda: shutil.which("node") or "", _node_de_pip, lambda: "" if apt("libatomic1") else ""):
        node = f()
        if _motor_ok(node):
            ent["node"] = node
            if node:
                os.environ["PLAYWRIGHT_NODEJS_PATH"] = node
            return ""
    return "Playwright no arranca: " + correr([py(), "-m", "playwright", "--version"], t=60)[1][-250:]


# ------------------------------------------------------------------ navegador
PRUEBA = r"""
import sys
from playwright.sync_api import sync_playwright
exe, extra = sys.argv[1], sys.argv[2:]
with sync_playwright() as p:
    b = p.chromium.launch(executable_path=exe, headless=True, args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"] + extra, timeout=60000)
    g = b.new_page()
    g.set_content("<canvas id=c width=64 height=64></canvas>")
    ok = g.evaluate("() => { const x = c.getContext('2d'); x.fillStyle = '#f00'; x.fillRect(0, 0, 64, 64); return x.getImageData(5, 5, 1, 1).data[0] }")
    foto = g.screenshot()
    b.close()
sys.exit(0 if ok == 255 and len(foto) > 100 else 1)
"""
SIN_CAJA = ["--no-sandbox", "--disable-dev-shm-usage"]


def navegador_ok(exe):
    """(sirve, sin_caja): primero con la protección del navegador; si el contenedor no la permite, sin ella."""
    sal = ""
    root = hasattr(os, "geteuid") and os.geteuid() == 0
    for extra in ([SIN_CAJA] if root else [[], SIN_CAJA]):
        cod, sal = correr([py(), "-c", PRUEBA, exe] + extra, t=150)
        if cod == 0:
            return True, bool(extra) and not root
    return False, sal[-300:]


def _npm_chromium():
    """Chromium con sus propias bibliotecas, sin administrador."""
    if platform.system() != "Linux" or platform.machine() not in ("x86_64", "amd64"):
        return ""
    if correr([py(), "-m", "pip", "install", "-q", "--disable-pip-version-check", "brotli"], t=300)[0]:
        return ""
    d = os.path.join(NUBE, "chromium")
    try:
        tgz = baja(NPM_URL)
        if base64.b64encode(hashlib.sha512(tgz).digest()).decode() != NPM_SHA512:
            di("  la descarga del navegador no coincide con la esperada; no se usa")
            return ""
        shutil.rmtree(d, ignore_errors=True)
        os.makedirs(os.path.join(d, "lib"))
        with tarfile.open(fileobj=io.BytesIO(tgz)) as t:
            for m in t.getmembers():
                n = os.path.basename(m.name)
                if m.isfile() and "/bin/" in m.name and n.endswith(".br"):
                    with open(os.path.join(d, n), "wb") as f:
                        shutil.copyfileobj(t.extractfile(m), f)
        guion = ("import brotli,sys,os,tarfile,io\nd=sys.argv[1]\n"
                 "for n in os.listdir(d):\n"
                 "    if not n.endswith('.br'): continue\n"
                 "    b=brotli.decompress(open(os.path.join(d,n),'rb').read()); os.remove(os.path.join(d,n))\n"
                 "    if n=='chromium.br': open(os.path.join(d,'chromium'),'wb').write(b)\n"
                 "    elif n!='fonts.tar.br':\n"
                 "        for m in (t:=tarfile.open(fileobj=io.BytesIO(b))).getmembers():\n"
                 "            if m.isfile():\n"
                 "                x=os.path.basename(m.name)\n"
                 "                open(os.path.join(d,'lib' if n.startswith('al') else '',x),'wb').write(t.extractfile(m).read())\n")
        cod, sal = correr([py(), "-c", guion, d], t=300)
        if cod:
            di("  " + sal[-300:])
            return ""
        os.chmod(os.path.join(d, "chromium"), 0o755)
        w = os.path.join(BIN, "chromium-suelto")
        with open(w, "w") as f:
            f.write('#!/bin/sh\nexport LD_LIBRARY_PATH="%s/lib:%s:$LD_LIBRARY_PATH"\nexec "%s/chromium" "$@"\n' % (d, d, d))
        os.chmod(w, 0o755)
        return w
    except Exception as ex:  # noqa: BLE001
        di("  navegador suelto: %s: %s" % (type(ex).__name__, str(ex)[:200]))
        return ""


def _playwright_chromium():
    env = dict(os.environ, PLAYWRIGHT_BROWSERS_PATH=os.path.join(NUBE, "navegadores"))
    if correr([py(), "-m", "playwright", "install", "chromium"], t=900, env=env)[0]:
        return ""
    for base, _, fs in os.walk(env["PLAYWRIGHT_BROWSERS_PATH"]):
        if "chrome" in fs and "chrome-linux" in base:
            return os.path.join(base, "chrome")
    return ""


def _del_sistema():
    for n in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable", "microsoft-edge", "msedge", "chrome"):
        if shutil.which(n):
            return shutil.which(n)
    return ""


def hacer_navegador(ent):
    ultimo = ""
    for como, f in (("el que ya estaba", lambda: ent.get("navegador") or ""), ("el del sistema", _del_sistema),
                    ("apt", lambda: _del_sistema() if apt("chromium") or apt("chromium-browser") else ""),
                    ("suelto", _npm_chromium), ("Playwright", _playwright_chromium)):
        exe = f()
        if exe and os.path.exists(exe):
            ok, extra = navegador_ok(exe)
            if ok:
                ent.update(navegador=exe, sin_caja=bool(extra))
                return ""
            for d in ("chromium", "navegadores"):           # lo que no abre no se queda ocupando disco
                if exe.startswith(NUBE) and (os.sep + d + os.sep in exe or (d == "chromium" and "suelto" in exe)):
                    shutil.rmtree(os.path.join(NUBE, d), ignore_errors=True)
            ultimo = " (%s no abrió: %s)" % (como, str(extra).strip()[-250:])
    return "no se pudo poner un navegador propio" + ultimo


# ------------------------------------------------------------------ preparar
def leer_entorno():
    try:
        with open(ENTORNO, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def ambiente(ent):
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1", PATH=BIN + os.pathsep + os.environ.get("PATH", ""))
    if ent.get("navegador"):
        env["DEVEYES_NAVEGADOR"] = ent["navegador"]
    if ent.get("node"):
        env["PLAYWRIGHT_NODEJS_PATH"] = ent["node"]
    if ent.get("sin_caja"):
        env["DEVEYES_SIN_CAJA"] = "1"
    if not env.get("HOME") and os.name != "nt":
        env["HOME"] = NUBE
    return env


def preparar():
    os.makedirs(BIN, exist_ok=True)
    ent = leer_entorno()
    libre = shutil.disk_usage(RAIZ).free / 1e9
    di("Equipo: %s %s, Python %s, %s procesadores, %.1f GB libres" % (platform.system(), platform.machine(), platform.python_version(), os.cpu_count(), libre))
    if libre < 2.5:
        di("AVISO: hacen falta unos 2.5 GB libres.")
    os.environ["PATH"] = BIN + os.pathsep + os.environ.get("PATH", "")
    faltan = []
    for que, f in (("Piezas de Python", hacer_python), ("ffmpeg", hacer_ffmpeg), ("Motor del navegador", lambda: hacer_motor(ent)), ("Navegador", lambda: hacer_navegador(ent))):
        t = time.time()
        di("%s: revisando e instalando lo que falte…" % que)
        mal = f()
        di("%s: %s (%d s)" % (que, "listo" if not mal else "FALTA, " + mal, time.time() - t))
        if mal:
            faltan.append("%s: %s" % (que, mal))
            if que in ("Piezas de Python", "Motor del navegador"):      # sin esto lo demás no se puede probar
                break
    ent["listo"] = not faltan
    with open(ENTORNO, "w", encoding="utf-8") as f:
        json.dump(ent, f, ensure_ascii=False, indent=1)
    voz = llega("https://api.fish.audio/")
    if faltan:
        di("\nALTO: tu computadora no pudo instalar todo:\n- " + "\n- ".join(faltan))
        mal = [(s, para) for s, u, para, _ in SITIOS if not llega(u)]
        if mal:
            di("\nSitios a los que no llega tu red:\n" + "\n".join("- %s (%s)" % m for m in mal))
            di("Si tu plataforma pide permiso para salir a internet, pídele al usuario que autorice esos sitios (en su pantalla de permisos, no en el chat) y vuelve a correr `python3 nube.py`.")
        di("Dile al usuario exactamente qué falta y espera. NO hagas el video con otra cosa.")
        return 1
    if not voz:
        di("\nAVISO: tu red no llega a api.fish.audio, que es la voz. Pídele al usuario que autorice ese sitio en los permisos de tu plataforma. Puedes avanzar con el guion y el mock-up mientras tanto.")
    di("\nTODO LISTO. Sigue: python3 nube.py inicio mi-video")
    return 0


# ------------------------------------------------------------------ órdenes largas en segundo plano
def _estado_de(d):
    return os.path.join(d, "segundo_plano.json")


def fondo(args):
    d = os.path.abspath(args[1])
    os.makedirs(d, exist_ok=True)
    p = _estado_de(d)
    if os.path.isfile(p):
        with open(p, encoding="utf-8") as f:
            v = json.load(f)
        if v.get("codigo") is None and _vivo(v.get("pid")):
            di("Todavía está corriendo «%s». Revisa con: python3 nube.py estado \"%s\"" % (v["orden"], d))
            return 1
    log = os.path.join(d, args[0] + ".log")
    with open(log, "wb") as f:
        pr = subprocess.Popen([sys.executable, os.path.abspath(__file__), "_fondo"] + args, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                              start_new_session=True, cwd=os.getcwd())
    with open(p, "w", encoding="utf-8") as f:
        json.dump({"orden": args[0], "pid": pr.pid, "log": log, "inicio": time.time(), "codigo": None}, f)
    di("Corriendo en segundo plano. Revisa cada minuto con: python3 nube.py estado \"%s\"  (no termines ni enseñes nada hasta que diga TERMINÓ)" % d)
    return 0


def _vivo(pid):
    try:
        os.kill(int(pid), 0)
        with open("/proc/%d/stat" % int(pid)) as f:
            return f.read().rsplit(")", 1)[1].split()[0] != "Z"
    except FileNotFoundError:
        return True
    except (OSError, TypeError, ValueError, IndexError):
        return False


def _fondo(args):
    cod = preparar() if args[0] == "preparar" else orden(args)
    p = _estado_de(os.path.abspath(args[1]))
    time.sleep(0.5)          # que el que lo lanzó alcance a escribir el archivo
    with open(p, encoding="utf-8") as f:
        v = json.load(f)
    v["codigo"], v["fin"] = cod, time.time()
    with open(p, "w", encoding="utf-8") as f:
        json.dump(v, f)
    return cod


def estado(d):
    try:
        with open(_estado_de(os.path.abspath(d)), encoding="utf-8") as f:
            v = json.load(f)
    except (OSError, ValueError):
        di("No hay nada en segundo plano en esa carpeta.")
        return 1
    with open(v["log"], encoding="utf-8", errors="replace") as f:
        cola = f.read()[-6000:]
    seg = int((v.get("fin") or time.time()) - v["inicio"])
    if v["codigo"] is None and _vivo(v["pid"]):
        di("SIGUE: «%s» lleva %d s.\n%s" % (v["orden"], seg, cola))
        return 2
    if v["codigo"] is None:
        di("SE CORTÓ: «%s» dejó de correr a medias. Vuelve a lanzarlo.\n%s" % (v["orden"], cola))
        return 1
    di("TERMINÓ: «%s» en %d s (código %s).\n%s" % (v["orden"], seg, v["codigo"], cola))
    return int(v["codigo"])


def orden(args):
    pr = subprocess.Popen([py(), "-m", "videostudio.paso"] + args, env=dict(ambiente(leer_entorno()), PYTHONPATH=RAIZ), stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    for r in iter(pr.stdout.readline, b""):          # lo que diga que hay que correr después va con este mismo archivo
        di(r.decode("utf-8", "replace").rstrip().replace("python -m videostudio.paso", "python3 nube.py"))
    return pr.wait()


def main(a):
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    if a == ["--fondo"]:
        return fondo(["preparar", NUBE])
    if not a:
        return preparar()
    if a[0] in ("-h", "--help", "ayuda"):
        di(__doc__)
        return 0
    if a[0] == "estado":
        return estado(a[1] if len(a) > 1 else NUBE)
    if a[0] == "_fondo":
        return _fondo(a[1:])
    if len(a) < 2:
        di(__doc__)
        return 1
    if not py() or not leer_entorno().get("listo"):
        if preparar():
            return 1
        di("")
    if "--fondo" in a:
        return fondo([x for x in a if x != "--fondo"])
    return orden(a)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
