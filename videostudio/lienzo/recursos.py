# -*- coding: utf-8 -*-
"""Lo que el usuario le da a una película: fotos, SVG, modelos 3D, videos y letras, o solo la ruta de dónde están.

    nuevos = agregar_del_texto(proy, "usa C:\\\\cosas\\\\carro.glb y las fotos de C:\\\\cosas\\\\fotos")
    r = de_proyecto(proy)        # {"imgs", "modelos", "videos", "letras", "notas"} para lienzo.pieza_de / maqueta / crear

Cada archivo queda con un alias corto (foto1, modelo1, clip1, letra1) que es como lo nombra el código de la película. Un modelo
3D se convierte una vez (trimesh, o Blender aparte para FBX/BLEND/USD…) a geometría y materiales simples: lo que viaja son datos,
nunca código del archivo.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import subprocess
import tempfile

IMAGEN = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tif", ".tiff", ".avif"}
SVG = {".svg"}
MODELO = {".glb", ".gltf", ".obj", ".stl", ".ply", ".3mf", ".off"}
MODELO_BLENDER = {".fbx", ".blend", ".usd", ".usda", ".usdc", ".usdz", ".dae", ".3ds", ".abc", ".x3d"}
VIDEO = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v"}
LETRA = {".ttf", ".otf", ".woff2", ".woff"}
AUDIO = {".wav", ".mp3", ".m4a", ".flac", ".ogg", ".aac"}
MAX_TRI, MAX_MB, MAX_POR_TIPO, MAX_CARPETA = 120_000, 600, 8, 40
_RUTA = re.compile(r'"([A-Za-z]:[\\/][^"\n]+)"|«([A-Za-z]:[\\/][^»\n]+)»|\'([A-Za-z]:[\\/][^\'\n]+)\'|((?<![\w])[A-Za-z]:[\\/][^\n"«»|<>*?]+)')


class RecursoError(ValueError):
    """El archivo no se puede usar; el motivo va en español sencillo."""


def tipo_de(ruta: str) -> str | None:
    e = os.path.splitext(ruta)[1].lower()
    for t, s in (("imagen", IMAGEN | SVG), ("modelo", MODELO | MODELO_BLENDER), ("video", VIDEO), ("letra", LETRA), ("audio", AUDIO)):
        if e in s:
            return t
    return None


def _cache(*p) -> str:
    d = os.path.join(os.environ.get("DEVEYES_CACHE") or os.path.join(tempfile.gettempdir(), "deveyes_cache"), "recursos")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, *p)


def _huella(ruta: str, *extra) -> str:
    st = os.stat(ruta)
    return hashlib.sha1(json.dumps([os.path.normcase(os.path.abspath(ruta)), st.st_size, st.st_mtime_ns, *extra]).encode()).hexdigest()[:20]


# ------------------------------------------------------------------ dónde están
def rutas_en(texto: str) -> list[str]:
    """Archivos que existen y que el usuario nombró por su ruta (una carpeta = lo que trae dentro, sin subcarpetas)."""
    out: list[str] = []
    for m in _RUTA.finditer(texto or ""):
        r = next(g for g in m.groups() if g).strip()
        suelta = m.group(4) is not None
        while r and not os.path.exists(r.rstrip(" .,;:)")):
            if not suelta or " " not in r:
                r = ""
                break
            r = r.rsplit(" ", 1)[0]               # sin comillas: «C:\\cosas\\carro.glb en el final» se recorta hasta que exista
        r = r.rstrip(" .,;:)")
        if not r:
            continue
        if os.path.isdir(r):
            if os.path.dirname(os.path.abspath(r)) == os.path.abspath(r):
                continue                          # una unidad completa no
            out += [os.path.join(r, f) for f in sorted(os.listdir(r))[:400] if tipo_de(f) and os.path.isfile(os.path.join(r, f))][:MAX_CARPETA]
        elif tipo_de(r):
            out.append(os.path.abspath(r))
    return list(dict.fromkeys(out))


def _archivo(proy) -> str:
    return proy.ruta("ia", "recursos.json")


def lista(proy) -> list[dict]:
    try:
        with open(_archivo(proy), encoding="utf-8") as fh:
            return [x for x in json.load(fh) if isinstance(x, dict) and os.path.isfile(str(x.get("ruta")))]
    except (OSError, ValueError):
        return []


def agregar(proy, ruta: str, nota: str = "") -> dict:
    """Guarda el archivo como recurso del proyecto. Fotos, videos y audios también quedan como medios normales."""
    ruta = os.path.abspath(ruta)
    t = tipo_de(ruta)
    if not os.path.isfile(ruta):
        raise RecursoError(f"no encontré «{os.path.basename(ruta)}»")
    if t is None:
        raise RecursoError(f"todavía no sé usar «{os.path.basename(ruta)}»")
    if os.path.getsize(ruta) > MAX_MB * 1e6:
        raise RecursoError(f"«{os.path.basename(ruta)}» pesa más de {MAX_MB} MB")
    if t == "modelo" and os.path.splitext(ruta)[1].lower() in MODELO_BLENDER and not blender():
        raise RecursoError(f"para abrir {os.path.splitext(ruta)[1]} hace falta Blender en esta PC; también sirve exportarlo como GLB")
    if t in ("video", "audio") or os.path.splitext(ruta)[1].lower() in (".png", ".jpg", ".jpeg", ".webp"):
        try:
            proy.agregar_medio(ruta)
        except (ValueError, OSError):
            pass
    ls = lista(proy)
    ya = next((x for x in ls if os.path.normcase(x["ruta"]) == os.path.normcase(ruta)), None)
    if ya is None:
        ya = {"ruta": ruta, "tipo": t, "nombre": os.path.basename(ruta), "nota": nota[:200]}
        ls.append(ya)
    elif nota:
        ya["nota"] = nota[:200]
    os.makedirs(os.path.dirname(_archivo(proy)), exist_ok=True)
    with open(_archivo(proy) + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(ls, fh, ensure_ascii=False, indent=1)
    os.replace(_archivo(proy) + ".tmp", _archivo(proy))
    return ya


def agregar_del_texto(proy, texto: str) -> dict:
    """Los archivos que el usuario nombró en su mensaje. → {"nuevos": [...], "errores": [...]}"""
    nuevos, errores = [], []
    for r in rutas_en(texto):
        try:
            nuevos.append(agregar(proy, r))
        except RecursoError as e:
            errores.append(str(e))
    return {"nuevos": nuevos, "errores": errores}


# ------------------------------------------------------------------ preparación
def imagen_b64(ruta: str, lado: int = 3840) -> str:
    """Foto o SVG como data: (los formatos raros se pasan a PNG/JPG).

    Se guarda hasta 4K y las capturas (PNG, GIF, BMP…) siguen en PNG, sin pérdida: con el tope viejo de 1200 px
    en JPEG las capturas de pantalla salían borrosas al verse completas o con acercamiento en un video 1080p."""
    from PIL import Image, ImageOps
    if os.path.splitext(ruta)[1].lower() in SVG:
        with open(ruta, encoding="utf-8", errors="replace") as fh:
            s = fh.read(3_000_000)
        s = re.sub(r"<script[\s\S]*?</script>|\son\w+\s*=\s*(\"[^\"]*\"|'[^']*')|<!DOCTYPE[^>]*>|<\?xml[^>]*\?>|<foreignObject[\s\S]*?</foreignObject>", "", s, flags=re.I)
        s = re.sub(r"(href|src)\s*=\s*([\"'])(?!data:image|#)[^\"']*\2", "", s, flags=re.I)
        if "<svg" not in s:
            raise RecursoError(f"«{os.path.basename(ruta)}» no es un SVG válido")
        return "data:image/svg+xml;base64," + base64.b64encode(s[s.index("<svg"):].encode("utf-8")).decode("ascii")
    with Image.open(ruta) as im:
        foto = (im.format or "").upper() in ("JPEG", "MPO")
        im = ImageOps.exif_transpose(im)
        im.thumbnail((lado, lado), Image.LANCZOS)
        b = io.BytesIO()
        alfa = im.mode in ("RGBA", "LA", "P", "PA")
        if alfa or not foto:
            im.convert("RGBA" if alfa else "RGB").save(b, "PNG", compress_level=6)
            return "data:image/png;base64," + base64.b64encode(b.getvalue()).decode("ascii")
        im.convert("RGB").save(b, "JPEG", quality=95, subsampling=0)
        return "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode("ascii")


def blender() -> str | None:
    c = [os.environ.get("DEVEYES_BLENDER", "")]
    for base in (os.environ.get("ProgramFiles", r"C:\Program Files"), os.path.join(os.path.expanduser("~"), "Herramientas")):
        raiz = os.path.join(base, "Blender Foundation") if "Program" in base else base
        if os.path.isdir(raiz):
            c += [os.path.join(raiz, d, "blender.exe") for d in sorted(os.listdir(raiz), reverse=True) if d.lower().startswith("blender")]
    return next((x for x in c if x and os.path.isfile(x)), None)


_BL = """import bpy,sys,os
a=sys.argv[sys.argv.index('--')+1:];e=os.path.splitext(a[0])[1].lower()
if e=='.blend': bpy.ops.wm.open_mainfile(filepath=a[0],load_ui=False,use_scripts=False)
else:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    if e=='.fbx': bpy.ops.import_scene.fbx(filepath=a[0])
    elif e in('.usd','.usda','.usdc','.usdz'): bpy.ops.wm.usd_import(filepath=a[0])
    elif e=='.abc': bpy.ops.wm.alembic_import(filepath=a[0],as_background_job=False)
    elif e=='.dae': bpy.ops.wm.collada_import(filepath=a[0])
    elif e=='.x3d': bpy.ops.import_scene.x3d(filepath=a[0])
    elif e=='.3ds': bpy.ops.import_scene.max3ds(filepath=a[0])
bpy.ops.export_scene.gltf(filepath=a[1],export_format='GLB',export_apply=True,export_animations=False)
"""


def _con_blender(ruta: str) -> str:
    """FBX, BLEND, USD… → GLB con un Blender aparte (sin abrir el del usuario, sin scripts del archivo y sin red)."""
    from videostudio.engine import procesos
    sal = _cache(_huella(ruta, "glb") + ".glb")
    if os.path.isfile(sal):
        return sal
    exe = blender()
    if not exe:
        raise RecursoError("para abrir ese modelo hace falta Blender; también sirve exportarlo como GLB")
    with tempfile.TemporaryDirectory() as d:
        g = os.path.join(d, "convierte.py")
        with open(g, "w", encoding="utf-8") as fh:
            fh.write(_BL)
        tmp = os.path.join(d, "m.glb")
        p = procesos.popen([exe, "-b", "--factory-startup", "--disable-autoexec", "--offline-mode", "--python", g, "--", os.path.abspath(ruta), tmp],
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=0x08004000 if os.name == "nt" else 0)
        try:
            p.communicate(timeout=300)
        except subprocess.TimeoutExpired:
            procesos.matar_arbol(p.pid)
            p.communicate()
            raise RecursoError("el modelo tardó demasiado en abrirse")
        finally:
            procesos.quitar(p)
        if not os.path.isfile(tmp):
            raise RecursoError(f"Blender no pudo abrir «{os.path.basename(ruta)}»; prueba exportarlo como GLB")
        os.replace(tmp, sal)
    return sal


def _b64(a) -> str:
    return base64.b64encode(a.tobytes()).decode("ascii")


def modelo(ruta: str) -> dict:
    """{partes: [{pos, nor, uv?, idx, color, metal, rugo, alfa, emis, tex?}], tri, caja}: centrado, lado mayor = 2, Y arriba."""
    sal = _cache(_huella(ruta, "m2") + ".json")
    if os.path.isfile(sal):
        with open(sal, encoding="utf-8") as fh:
            return json.load(fh)
    import numpy as np
    import trimesh
    glb = _con_blender(ruta) if os.path.splitext(ruta)[1].lower() in MODELO_BLENDER else ruta
    try:
        esc = trimesh.load(glb, force="scene")
        geos = [g for g in esc.dump(concatenate=False) if isinstance(g, trimesh.Trimesh) and len(g.faces)]
    except Exception as e:
        raise RecursoError(f"no pude abrir «{os.path.basename(ruta)}»: {str(e)[:120]}")
    if not geos:
        raise RecursoError(f"«{os.path.basename(ruta)}» no trae geometría")
    total = sum(len(g.faces) for g in geos)
    lo = np.min([g.vertices.min(0) for g in geos], axis=0)
    hi = np.max([g.vertices.max(0) for g in geos], axis=0)
    k, c = 2.0 / max(1e-9, float((hi - lo).max())), (lo + hi) / 2
    z_arriba = os.path.splitext(ruta)[1].lower() in (".stl", ".3mf", ".ply", ".off")
    partes = []
    for g in geos[:200]:
        mat = getattr(g.visual, "material", None)
        uv = getattr(g.visual, "uv", None)
        if total > MAX_TRI and len(g.faces) > 200:
            try:
                n = max(100, int(len(g.faces) * MAX_TRI / total))
                g2 = g.simplify_quadric_decimation(face_count=n)
                if len(g2.faces) and uv is not None and len(uv) == len(g.vertices):
                    from scipy.spatial import cKDTree
                    uv = np.asarray(uv)[cKDTree(g.vertices).query(g2.vertices)[1]]
                elif len(g2.faces):
                    uv = None
                if len(g2.faces):
                    g = g2
            except Exception:  # sin simplificador se usa completo
                pass
        pos, nor = (np.asarray(g.vertices, float) - c) * k, np.asarray(g.vertex_normals, float)
        if z_arriba:
            pos, nor = pos[:, [0, 2, 1]] * [1, 1, -1], nor[:, [0, 2, 1]] * [1, 1, -1]
        col, metal, rugo, alfa, emis, tex = [0.8, 0.8, 0.8], 0.0, 0.6, 1.0, None, None
        if mat is not None:
            bc = getattr(mat, "baseColorFactor", None)
            bc = getattr(mat, "main_color", None) if bc is None else bc
            if bc is not None and len(np.atleast_1d(bc)) >= 3:
                v = np.asarray(bc, float).ravel()
                v = v / 255.0 if v.max() > 1.001 else v
                col, alfa = [float(x) for x in v[:3]], float(v[3]) if len(v) > 3 else 1.0
            metal = float(getattr(mat, "metallicFactor", None) or 0.0) if getattr(mat, "metallicFactor", None) is not None else 0.0
            rugo = float(mat.roughnessFactor) if getattr(mat, "roughnessFactor", None) is not None else 0.6
            e = getattr(mat, "emissiveFactor", None)
            emis = [float(x) for x in np.asarray(e, float)[:3]] if e is not None and float(np.max(e)) > 0 else None
            im = getattr(mat, "baseColorTexture", None)
            im = getattr(mat, "image", None) if im is None else im
            if im is not None and uv is not None:
                im = im.copy()
                im.thumbnail((1024, 1024))
                b = io.BytesIO()
                con_alfa = im.mode in ("RGBA", "LA") and im.convert("RGBA").getextrema()[3][0] < 250
                im.convert("RGBA" if con_alfa else "RGB").save(b, "PNG" if con_alfa else "JPEG", **({} if con_alfa else {"quality": 86}))
                tex = f"data:image/{'png' if con_alfa else 'jpeg'};base64," + base64.b64encode(b.getvalue()).decode("ascii")
        elif getattr(g.visual, "kind", None) in ("vertex", "face"):
            try:
                col = [float(x) / 255 for x in np.asarray(g.visual.main_color)[:3]]
            except Exception:  # sin color legible: gris
                pass
        p = {"pos": _b64(pos.astype("<f4")), "nor": _b64(np.clip(np.nan_to_num(nor) * 127, -127, 127).astype("i1")), "idx": _b64(np.asarray(g.faces, "<u4")),
             "color": [round(min(1, max(0, x)), 4) for x in col], "metal": round(min(1, max(0, metal)), 3), "rugo": round(min(1, max(.04, rugo)), 3), "alfa": round(alfa, 3)}
        if emis:
            p["emis"] = emis
        if tex and len(uv) == len(pos):
            p.update(uv=_b64(np.asarray(uv, "<f4")), tex=tex)
        partes.append(p)
    if not np.isfinite(k):
        raise RecursoError(f"«{os.path.basename(ruta)}» viene dañado")
    m = {"partes": partes, "tri": int(sum(len(base64.b64decode(p["idx"])) // 12 for p in partes)), "caja": [round(float(x), 3) for x in (hi - lo) * k]}
    with open(sal + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(m, fh)
    os.replace(sal + ".tmp", sal)
    return m


def clip(ruta: str, desde: float = 0.0, seg: float = 8.0, fps: int = 24, alto: int = 1080) -> dict:
    """Cuadros de un video para usarlo dentro de la película: {fps, cuadros: [data:…]}.

    1080p a 24 cuadros y JPEG fino (-q:v 2): con 720p/12 cuadros los clips se veían borrosos y a saltos."""
    from videostudio.escenas.capa import ffmpeg_exe
    from videostudio.engine import procesos
    sal = _cache(_huella(ruta, "c2", desde, seg, fps, alto) + ".json")
    if os.path.isfile(sal):
        with open(sal, encoding="utf-8") as fh:
            return json.load(fh)
    with tempfile.TemporaryDirectory() as d:
        r = procesos.correr([ffmpeg_exe(), "-v", "error", "-y", "-ss", f"{desde:.2f}", "-t", f"{seg:.2f}", "-i", ruta, "-vf", f"fps={fps},scale=-2:'min({alto},ih)':flags=lanczos", "-q:v", "2",
                             os.path.join(d, "%04d.jpg")], timeout=180)
        fs = sorted(os.listdir(d))
        if r.returncode != 0 or not fs:
            raise RecursoError(f"no pude leer el video «{os.path.basename(ruta)}»")
        cs = []
        for f in fs:
            with open(os.path.join(d, f), "rb") as fh:
                cs.append("data:image/jpeg;base64," + base64.b64encode(fh.read()).decode("ascii"))
    m = {"fps": fps, "cuadros": cs}
    with open(sal + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(m, fh)
    os.replace(sal + ".tmp", sal)
    return m


def preparar(archivos: dict[str, str], notas: dict[str, str] | None = None) -> dict:
    """{alias: ruta} → lo que consume el lienzo. Lo que no se pueda abrir se dice en `errores` y no detiene lo demás."""
    out: dict = {"imgs": {}, "modelos": {}, "videos": {}, "letras": {}, "fichas": [], "errores": []}
    for alias, ruta in (archivos or {}).items():
        alias = re.sub(r"\W", "", str(alias))[:24] or "archivo"
        t, ficha = tipo_de(str(ruta)), {"alias": alias, "archivo": os.path.basename(str(ruta)), **({"nota": notas[alias]} if notas and notas.get(alias) else {})}
        try:
            if not os.path.isfile(str(ruta)):
                raise RecursoError(f"no encontré «{os.path.basename(str(ruta))}»")
            if t == "imagen":
                out["imgs"][alias] = imagen_b64(ruta)
                ficha["uso"] = f'U.foto("{alias}", x, y, ancho)'
            elif t == "modelo":
                m = out["modelos"][alias] = modelo(ruta)
                ficha.update(uso=f'U.modelo("{alias}", {{x, y, tam, giro:[rx,ry,rz], luz}})', medidas_xyz=m["caja"])
            elif t == "video":
                v = out["videos"][alias] = clip(ruta)
                ficha["uso"] = f'U.video("{alias}", segundo, x, y, ancho) — {len(v["cuadros"]) / v["fps"]:.1f} s'
            elif t == "letra":
                with open(ruta, "rb") as fh:
                    b = fh.read(6_000_000)
                out["letras"][alias] = base64.b64encode(b).decode("ascii")
                ficha["uso"] = f'fuente:"{alias}" en U.texto'
            else:
                continue
            out["fichas"].append(ficha)
        except RecursoError as e:
            out["errores"].append(str(e))
        except Exception as e:  # un archivo dañado no detiene la película
            out["errores"].append(f"no pude usar «{os.path.basename(str(ruta))}»: {str(e)[:100]}")
    return out


def de_proyecto(proy) -> dict:
    """Alias → ruta de todo lo que hay en el proyecto: los medios (imágenes) y los recursos que nombró el usuario."""
    arch, notas, cont, vistos = {}, {}, {"imagen": 0, "modelo": 0, "video": 0, "letra": 0}, set()
    pre = {"imagen": "foto", "modelo": "modelo", "video": "clip", "letra": "letra"}
    logo = cancion = None
    fuentes = [{"ruta": m.get("ruta"), "nota": m.get("nota") or "", "rol": m.get("rol"), "medio": True} for m in proy.medios()] + lista(proy)
    for m in fuentes:
        r = str(m.get("ruta") or "")
        t = tipo_de(r)
        if not os.path.isfile(r) or os.path.normcase(r) in vistos:
            continue
        if m.get("rol") == "logo" and t == "imagen" and logo is None:
            logo = r
            vistos.add(os.path.normcase(r))
            continue
        if t == "audio":
            cancion = cancion or (r if m.get("rol") in (None, "musica") else None)
        if t not in pre or (t == "video" and m.get("medio")):      # un video del proyecto es metraje; como clip entra si el usuario lo nombró
            continue
        vistos.add(os.path.normcase(r))
        cont[t] += 1
        if cont[t] <= MAX_POR_TIPO:
            a = f"{pre[t]}{cont[t]}"
            arch[a] = r
            notas[a] = " ".join(x for x in (os.path.splitext(os.path.basename(r))[0], str(m.get("nota") or "")) if x)[:120]
    return {"archivos": arch, "notas": notas, "logo": logo, "cancion": cancion}


def hoja(rec: dict) -> bytes | None:
    """Una imagen con lo que hay (fotos y modelos con su alias) para que la IA vea con qué cuenta."""
    from . import pieza_de
    al = [("foto", a) for a in rec.get("imgs") or {}] + [("modelo", a) for a in rec.get("modelos") or {}]
    if not al:
        return None
    from videostudio.movimiento import salida
    g = {"concepto": "recursos del usuario", "aspecto": "1:1", "musica": False, "voz": False, "direccion": {"paleta": ["#E9E6DF", "#555555", "#999999", "#111111"]},
         "escenas": [{"dur": 3.2} for _ in al[:12]]}
    cod = ("const L=" + json.dumps(al[:12]) + ";\nfunction cuadro(x,T,U){const [t,a]=L[U.cl(Math.floor(T/3.2),0,L.length-1)];U.fondo('#E9E6DF');"
           "if(t==='foto')U.foto(a,540,500,820);else U.modelo(a,{x:540,y:500,tam:760,giro:[.25,-.6,0]});U.rect(0,960,1080,120,'#111');U.texto(a,540,1042,{tam:80,color:'#fff'});}")
    n = len(al[:12])
    return salida.hoja(pieza_de(g, cod, recursos=rec), n=n, tiempos=[3.2 * i + 1.6 for i in range(n)], sinTiempo=True, max_kb=500, cols=min(n, 4))
