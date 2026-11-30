# -*- coding: utf-8 -*-
"""Bibliotecas de plugins y resolución de `id@versión`.

Tres raíces (en este orden de búsqueda):
  personal   <carpeta del perfil>\\plugins            (videostudio.perfiles; hoy %APPDATA%\\DevEyesStudio\\perfiles\\principal)
  empresa    carpeta compartida configurable         (%APPDATA%\\DevEyesStudio\\plugins.json {"empresa": ...} o DEVEYES_PLUGINS_EMPRESA)
  incluida   <Dev-eyes Studio>\\assets\\plugins          (viene con la app; común a todos los perfiles)
Cada plugin vive en <raíz>/<id>/<versión>/. Una versión instalada es INMUTABLE: para cambiar el código hay que
subir la versión, así un plan que guardó `id@1.0.0` se sigue viendo igual para siempre."""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import threading
import zipfile
from dataclasses import dataclass

from .manifest import PluginError, RE_ID, RE_VERSION, hash_codigo, leer_carpeta, version_tupla
from videostudio import legado as _legado

RAIZ_PROYECTO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
INCLUIDA = os.path.join(RAIZ_PROYECTO, "assets", "plugins")
MUESTRAS = os.path.join(INCLUIDA, "_muestras")
ORIGENES = ("personal", "empresa", "incluida")
_LOCK = threading.Lock()
_CACHE: dict = {}


@dataclass
class Plugin:
    manifest: dict
    codigo: str
    carpeta: str
    origen: str
    huella: str

    @property
    def id(self) -> str:
        return self.manifest["id"]

    @property
    def version(self) -> str:
        return self.manifest["version"]

    @property
    def ref(self) -> str:
        return f"{self.id}@{self.version}"

    @property
    def tipo(self) -> str:
        return self.manifest["tipo"]

    @property
    def motor(self) -> str:
        return self.manifest["motor"]

    def resumen(self) -> dict:
        m = self.manifest
        prev = next((f for f in ("preview.mp4", "miniatura.png") if os.path.isfile(os.path.join(self.carpeta, f))), None)
        return {"id": self.id, "version": self.version, "ref": self.ref, "nombre": m.get("nombre"),
                "categoria": m.get("categoria"), "tipo": self.tipo, "motor": self.motor,
                "descripcion": m.get("descripcion"), "autor": m.get("autor"), "licencia": m.get("licencia"),
                "origen": self.origen, "parametros": m.get("parametros", []), "huella": self.huella,
                "duracion_sugerida": m.get("duracion_sugerida"), "preview": prev,
                "creado_con_ia": bool(m.get("creado_con_ia")), "formato": m.get("formato", "defx/1"),
                "plano": m.get("plano"), "critica": m.get("critica"), "costo": m.get("costo"),
                "eventos_sonido": m.get("eventos_sonido"), "ejemplos": m.get("ejemplos")}


# ---------------------------------------------------------------------------------------------- raíces
def _dir_app() -> str:
    from videostudio.perfiles import dir_app
    return dir_app()


def ruta_config() -> str:
    return os.environ.get("DEVEYES_PLUGINS_CONFIG") or os.path.join(_dir_app(), "plugins.json")


def config() -> dict:
    try:
        with open(ruta_config(), encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def guardar_config(cambios: dict) -> dict:
    d = config()
    for k, v in cambios.items():
        if k == "empresa":
            if v and not os.path.isdir(v):
                raise PluginError(f"la carpeta de empresa no existe: {v}")
            d["empresa"] = v or ""
    os.makedirs(os.path.dirname(ruta_config()), exist_ok=True)
    with open(ruta_config(), "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=2)
    return d


def dir_personal() -> str:
    d = os.environ.get("DEVEYES_PLUGINS_PERSONAL")
    if not d:
        from videostudio.perfiles import carpeta_perfil
        d = os.path.join(carpeta_perfil(), "plugins")
    os.makedirs(d, exist_ok=True)
    return d


def dir_empresa() -> str | None:
    d = os.environ.get("DEVEYES_PLUGINS_EMPRESA") or config().get("empresa") or ""
    return d if d and os.path.isdir(d) else None


def raices() -> list[tuple[str, str]]:
    out = [("personal", dir_personal())]
    e = dir_empresa()
    if e:
        out.append(("empresa", e))
    out.append(("incluida", os.environ.get("DEVEYES_PLUGINS_INCLUIDA") or INCLUIDA))
    return out


def dir_origen(origen: str) -> str:
    for o, r in raices():
        if o == origen:
            return r
    raise PluginError(f"biblioteca '{origen}' no disponible" + (" (configura la carpeta de empresa)" if origen == "empresa" else ""))


# ---------------------------------------------------------------------------------------------- lectura
def _leer(carpeta: str, origen: str) -> Plugin:
    mp = os.path.join(carpeta, "manifest.json")
    st = os.stat(mp).st_mtime_ns
    k = os.path.normcase(carpeta)
    c = _CACHE.get(k)
    if c and c[0] == st:
        return c[1]
    m, codigo = leer_carpeta(carpeta)
    p = Plugin(m, codigo, carpeta, origen, hash_codigo(m, codigo))
    _CACHE[k] = (st, p)
    return p


def versiones(pid: str) -> list[Plugin]:
    """Todas las versiones instaladas de un id (la más nueva primero; sin duplicar entre bibliotecas)."""
    vistos, out = set(), []
    # id nuevo y, si el usuario ya la tenía, su carpeta con el prefijo de antes (legado.ids_plugin)
    carpetas = [(origen, os.path.join(raiz, cid)) for origen, raiz in raices() for cid in _legado.ids_plugin(pid)]
    for origen, d in carpetas:
        if not os.path.isdir(d):
            continue
        for v in os.listdir(d):
            if v in vistos or not RE_VERSION.match(v) or not os.path.isfile(os.path.join(d, v, "manifest.json")):
                continue
            try:
                out.append(_leer(os.path.join(d, v), origen))
                vistos.add(v)
            except PluginError:
                continue
    return sorted(out, key=lambda p: version_tupla(p.version), reverse=True)


def separar_ref(ref: str) -> tuple[str, str | None]:
    ref = (ref or "").strip()
    if "@" in ref:
        pid, ver = ref.split("@", 1)
        return pid, ver
    return ref, None


def es_ref_plugin(nombre) -> bool:
    """¿Parece la referencia a un plugin? (tiene punto en el id: 'gl.crosswarp', 'usr.gameboy@1.0.0')."""
    if not isinstance(nombre, str):
        return False
    pid, ver = separar_ref(nombre.split("?", 1)[0])
    return "." in pid and bool(RE_ID.match(pid)) and (ver is None or bool(RE_VERSION.match(ver)))


def cargar(ref: str) -> Plugin:
    """Plugin por 'id' (versión más nueva) o 'id@x.y.z' (exacta). Lanza PluginError."""
    pid, ver = separar_ref(_legado.id_plugin(ref))
    vs = versiones(pid)
    if not vs:
        import difflib
        sug = difflib.get_close_matches(pid, [p["id"] for p in listar()], n=1, cutoff=0.6)
        raise PluginError(f"plugin '{pid}' no instalado" + (f" (¿quisiste decir '{sug[0]}'?)" if sug else ""))
    if ver is None:
        return vs[0]
    for p in vs:
        if p.version == ver:
            return p
    raise PluginError(f"plugin '{pid}' no tiene la versión {ver} (instaladas: {', '.join(p.version for p in vs)})")


def listar(tipo: str | None = None) -> list[dict]:
    """Resumen de la versión más nueva de cada plugin (con la lista de versiones)."""
    ids = set()
    for _, raiz in raices():
        if os.path.isdir(raiz):
            ids.update(d for d in os.listdir(raiz) if not d.startswith(("_", ".")) and RE_ID.match(d))
    out = []
    for pid in sorted(ids):
        vs = versiones(pid)
        if not vs or (tipo and vs[0].tipo != tipo):
            continue
        r = vs[0].resumen()
        r["versiones"] = [p.version for p in vs]
        out.append(r)
    return out


# ---------------------------------------------------------------------------------------------- escritura
def guardar(manifest: dict, codigo: str, origen: str = "personal", extras: dict | None = None,
            probar: bool = True, reemplazar_borrador: bool = False) -> Plugin:
    """Valida (compila + prueba de 1 s) y guarda el plugin en la biblioteca. `extras`: {nombre: bytes}.
    Si ya existe esa versión con otro código -> error (hay que subir la versión)."""
    from .manifest import normalizar, validar_manifest
    errs = validar_manifest(manifest)
    if errs:
        raise PluginError("manifest inválido: " + "; ".join(errs))
    m = normalizar(manifest)
    from . import motores
    motores.compilar_prueba(m, codigo)            # sandbox + compilación (lanza PluginError)
    raiz = dir_origen(origen)
    dst = os.path.join(raiz, m["id"], m["version"])
    huella = hash_codigo(m, codigo)
    with _LOCK:
        if os.path.isdir(dst) and not reemplazar_borrador:
            try:
                viejo = _leer(dst, origen)
                if viejo.huella == huella:
                    return viejo
            except PluginError:
                pass
            raise PluginError(f"{m['id']}@{m['version']} ya existe con otro código; sube la versión (p. ej. "
                              f"{_siguiente(m['version'])}) para no cambiar proyectos viejos")
        tmp = tempfile.mkdtemp(prefix="defx_", dir=raiz)
        try:
            m["sha256"] = huella
            with open(os.path.join(tmp, "manifest.json"), "w", encoding="utf-8") as fh:
                json.dump(m, fh, ensure_ascii=False, indent=2)
            with open(os.path.join(tmp, m["codigo"]), "w", encoding="utf-8", newline="\n") as fh:
                fh.write(codigo)
            for nombre, datos in (extras or {}).items():
                if os.path.basename(nombre) == nombre and nombre not in ("manifest.json", m["codigo"]):
                    with open(os.path.join(tmp, nombre), "wb") as fh:
                        fh.write(datos)
            if _legado.formato(m.get("formato")) == "defx/2":     # elementos del Taller: también sus archivos propios (svg, js...)
                from videostudio.taller.validar import validar as validar_taller
                errs = validar_taller(tmp)
                if errs:
                    raise PluginError("elemento inválido: " + "; ".join(errs[:5]))
            if probar:
                from .prueba import probar_carpeta
                probar_carpeta(tmp)                  # renderiza 1 s de muestra -> preview.mp4 / miniatura.png
            if os.path.isdir(dst):
                shutil.rmtree(dst)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            os.replace(tmp, dst)
        finally:
            if os.path.isdir(tmp):
                shutil.rmtree(tmp, ignore_errors=True)
    _CACHE.pop(os.path.normcase(dst), None)
    return _leer(dst, origen)


def _siguiente(v: str) -> str:
    a, b, c = version_tupla(v)
    return f"{a}.{b}.{c + 1}"


def siguiente_version(pid: str) -> str:
    vs = versiones(pid)
    return _siguiente(vs[0].version) if vs else "1.0.0"


def borrar(ref: str, origen: str = "personal") -> None:
    pid, ver = separar_ref(ref)
    raiz = dir_origen(origen)
    if origen == "incluida":
        raise PluginError("la biblioteca incluida no se puede modificar")
    d = os.path.join(raiz, pid, ver) if ver else os.path.join(raiz, pid)
    if not os.path.isdir(d) or not RE_ID.match(pid):
        raise PluginError(f"no existe {ref} en la biblioteca {origen}")
    shutil.rmtree(d)
    _CACHE.clear()


# ---------------------------------------------------------------------------------------------- .defx
MAX_DEFX = 30 * 1024 * 1024
EXT_EXTRAS = (".png", ".mp4", ".webp", ".gif", ".jpg")
# defx/2: archivos propios de un elemento del Taller (los revisa taller.validar al guardar)
EXT_EXTRAS_2 = EXT_EXTRAS + (".jpeg", ".svg", ".ttf", ".otf", ".woff2", ".html", ".css", ".json", ".glsl", ".js",
                             ".mjs", ".glb", ".txt")


def exportar(ref: str, salida: str) -> str:
    """Empaqueta un plugin (una versión) como .defx (zip con la carpeta)."""
    p = cargar(ref)
    if not salida.lower().endswith(".defx"):
        salida += ".defx"
    os.makedirs(os.path.dirname(os.path.abspath(salida)), exist_ok=True)
    with zipfile.ZipFile(salida, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(os.listdir(p.carpeta)):
            fp = os.path.join(p.carpeta, f)
            if os.path.isfile(fp):
                z.write(fp, f"{p.id}/{p.version}/{f}")
    return salida


def importar(ruta: str, origen: str = "personal", probar: bool = True) -> list[Plugin]:
    """Instala los plugins de un .defx (uno o varios). Valida rutas del zip, manifest, sandbox y prueba."""
    if os.path.getsize(ruta) > MAX_DEFX:
        raise PluginError("el .defx pesa demasiado (máx. 30 MB)")
    out = []
    with zipfile.ZipFile(ruta) as z, tempfile.TemporaryDirectory(prefix="defx_imp_") as tmp:
        total = 0
        for info in z.infolist():
            n = info.filename.replace("\\", "/")
            if info.is_dir():
                continue
            partes = n.split("/")
            if n.startswith("/") or ".." in partes or ":" in n or len(partes) != 3:
                raise PluginError(f"ruta no permitida dentro del .defx: {n}")
            total += info.file_size
            if total > 4 * MAX_DEFX:
                raise PluginError("el .defx descomprimido es demasiado grande")
            dst = os.path.join(tmp, *partes)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with z.open(info) as src, open(dst, "wb") as fh:
                shutil.copyfileobj(src, fh)
        for pid in sorted(os.listdir(tmp)):
            for ver in sorted(os.listdir(os.path.join(tmp, pid))):
                carpeta = os.path.join(tmp, pid, ver)
                m, codigo = leer_carpeta(carpeta)
                if m["id"] != _legado.id_plugin(pid) or m["version"] != ver:
                    raise PluginError(f"la carpeta {pid}/{ver} no coincide con su manifest ({m['id']}@{m['version']})")
                extras = {}
                exts = EXT_EXTRAS_2 if _legado.formato(m.get("formato")) == "defx/2" else EXT_EXTRAS
                for f in os.listdir(carpeta):
                    if f not in ("manifest.json", m["codigo"]) and f.lower().endswith(exts):
                        with open(os.path.join(carpeta, f), "rb") as fh:
                            extras[f] = fh.read()
                out.append(guardar(m, codigo, origen, extras=extras, probar=probar))
    return out
