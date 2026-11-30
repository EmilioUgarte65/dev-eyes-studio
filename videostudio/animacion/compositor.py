# -*- coding: utf-8 -*-
"""Compositor de escenas: de un GUION de alto nivel (lo que Claude escribe fácil) a una escena
`deveyes/escena@1` completa + su pista de sonidos (blips de voz y SFX 8-bit).

Guion (clave `guion` de un overlay del plan; todo es opcional salvo lo que se quiera ver):

    {"preset": "romantica",                    # dialogo | romantica | celebracion | presentacion | tutorial
     "dur": 30,                                # si falta: t_out - t_in del overlay
     "fondo": "img2",                          # alias/nombre de imagen, "A@12.5" (cuadro de video desenfocado),
                                               #   "atardecer" | "noche" | "dia" | "amanecer" | "#123456" | "transparente"
     "estilo": "pixel",                        # globos: pixel | comic | elegante (auto: pixel si los sprites son pixel art)
     "personajes": [{"id": "M", "medio": "img1", "lado": "izq", "voz": "grave"},
                    {"id": "N", "lado": "der"}],        # sin medio: busca rol personaje con nota/nombre "N"
     "dialogos": [["M", "N... ¿tienes un minuto?"], ["N", "Para ti, siempre ❤", "amor"]],
     "acciones": [{"t": 12, "quien": "M", "hace": "caminar", "a": 0.42, "dur": 1.5}, {"t": 20, "quien": "N", "hace": "saltar"}],
     "efectos": [{"tipo": "corazones", "t": 18}, {"tipo": "confeti", "t": 26}],
     "camara": "romantica",                    # fija | zoom_lento | romantica | [{"t": 10, "zoom": 1.3, "a": "M"}]
     "titulo": {"texto": "M ❤ N", "t": 26},
     "musica": "auto",                         # auto | proyecto | ninguna | romantica | alegre | epica | tutorial
     "sonidos": [{"tipo": "moneda", "t": 3}]}

`componer(guion, ...)` devuelve {"escena", "sonidos", "informe", "dur"}; `expandir_plan(plan, carpeta, medios)`
convierte en el plan cada overlay con `guion` (escribe `escenas/g<hash>.escena.json` y agrega los sonidos a
`sfx` con `archivo`). Ver docs/escenas-ia.md.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import subprocess

from . import interacciones as I
from . import sonidos as S
from .escena import FORMATO

VERSION = "comp3"
FORMATO_GUION = "deveyes/guion@1"
RAIZ_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CARPETA_ESCENAS = "escenas"          # relativa a la carpeta del plan (proyecto)
CIELOS = ("atardecer", "noche", "dia", "amanecer")

# ------------------------------------------------------------------ presets de escena
PRESETS = {
    "dialogo": {"nombre": "Diálogo entre dos personajes",
                "descripcion": "Dos personajes entran, platican con globos que se escriben solos y blips de voz.",
                "fondo": "dia", "camara": "zoom_lento", "musica": "alegre", "entrada": True, "estilo": "auto"},
    "romantica": {"nombre": "Escena romántica",
                  "descripcion": "Atardecer, corazones, cámara lenta con acercamiento y blips suaves; al final se acercan.",
                  "fondo": "atardecer", "camara": "romantica", "musica": "romantica", "entrada": True,
                  "estilo": "auto_elegante", "velocidad": 0.75, "voz_suave": True, "vineta": "#FF7A8A",
                  "acercarse": 0.62, "corazones": 0.55},
    "celebracion": {"nombre": "Celebración o victoria",
                    "descripcion": "Confeti, monedas, saltos y fanfarria 8-bit; título que late.",
                    "fondo": "dia", "camara": "pulso", "musica": "alegre", "entrada": False, "estilo": "auto",
                    "celebrar": True},
    "presentacion": {"nombre": "Presentación de personaje",
                     "descripcion": "El personaje entra caminando, hace su pose y aparece su nombre con brillos.",
                     "fondo": "noche", "camara": "zoom_lento", "musica": "epica", "entrada": True, "estilo": "auto",
                     "presentar": True},
    "tutorial": {"nombre": "Tutorial con narrador",
                 "descripcion": "Un narrador en una esquina explica pasos en globos grandes, con música tranquila.",
                 "fondo": "degradado", "camara": "fija", "musica": "tutorial", "entrada": False, "estilo": "auto",
                 "narrador": True},
}

ANIM_PROCEDURALES = {"idle", "respirar", "caminar", "correr", "saltar", "saludar", "bailar", "ondear"}
ALIAS_ACCION = {"hablar": "asentir", "brincar": "saltar", "celebrar": "celebrar", "festejar": "celebrar",
                "pose": "victoria", "quieto": "respirar", "esperar": "respirar", "entrar": "caminar", "salir": "caminar",
                "apuntar": "senalar", "señalar": "senalar", "latido": "latir", "enamorado": "latir", "martillo": "golpear_martillo"}
COLORES_PERSONAJE = ["#E0245E", "#2F7DE1", "#2BAE66", "#F2A516", "#8E44AD", "#16A2B8"]


# ------------------------------------------------------------------ utilidades
def _hash(*x) -> str:
    return hashlib.sha1(json.dumps(x, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()[:10]


def _norm(s) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(s or "").lower()).strip()


def dir_animaciones() -> str:
    from .rig import construir
    return os.path.join(os.path.dirname(os.path.abspath(construir.DIR_RIGS)), "animaciones")


def clips_disponibles() -> set[str]:
    d = dir_animaciones()
    try:
        return {f[:-10] for f in os.listdir(d) if f.endswith(".anim.json")}
    except OSError:
        return set()


class _Medios:
    """Resuelve alias/nombres/rutas a archivos con los medios del proyecto (medios_para_ia) y `fuentes`."""

    def __init__(self, medios=None, fuentes=None):
        self.medios = [m for m in (medios or []) if isinstance(m, dict)]
        self.fuentes = {}
        for k, v in (fuentes or {}).items():
            r = v.get("ruta") if isinstance(v, dict) else v
            if isinstance(r, str):
                self.fuentes[k] = r

    def ruta(self, ref) -> str | None:
        if isinstance(ref, dict):
            ref = ref.get("ruta") or ref.get("medio")
        if not isinstance(ref, str) or not ref.strip():
            return None
        ref = ref.strip()
        for m in self.medios:
            if m.get("alias") == ref:
                return m.get("ruta")
        if ref in self.fuentes:
            return self.fuentes[ref]
        if os.path.isabs(ref) and os.path.exists(ref):
            return ref
        n = _norm(os.path.splitext(ref)[0])
        for m in self.medios:
            if n and n in (_norm(os.path.splitext(m.get("nombre", ""))[0]), _norm(m.get("nota"))):
                return m.get("ruta")
        return None

    def medio(self, ruta) -> dict | None:
        for m in self.medios:
            if m.get("ruta") and ruta and os.path.normcase(m["ruta"].replace("/", os.sep)) == os.path.normcase(ruta.replace("/", os.sep)):
                return m
        return None

    def por_rol(self, rol: str) -> list[dict]:
        return [m for m in self.medios if m.get("rol") == rol]

    def personaje(self, pid: str, usados: set) -> dict | None:
        """Imagen con rol personaje cuya nota o nombre menciona al personaje (palabra completa)."""
        pat = re.compile(rf"(^|[^a-z0-9]){re.escape(_norm(pid))}([^a-z0-9]|$)")
        cands = [m for m in self.por_rol("personaje") if m.get("ruta") not in usados]
        for campo in ("nota", "nombre"):
            for m in cands:
                txt = _norm(os.path.splitext(m.get(campo) or "")[0]) if campo == "nombre" else _norm(m.get(campo))
                if txt and pat.search(txt):
                    return m
        return None


def _es_pixel_art(ruta: str) -> bool:
    try:
        from PIL import Image
        import numpy as np
        with Image.open(ruta) as im:
            if im.mode not in ("RGBA", "LA", "P"):
                return False
            a = np.asarray(im.convert("RGBA"))[..., 3]
        a = a[::4, ::4]
        opacos = (a > 0).sum()
        return bool(opacos) and ((a > 0) & (a < 255)).sum() / opacos < 0.01
    except Exception:
        return False


# ------------------------------------------------------------------ imágenes (fondo, recolor)
def _cubrir(ruta: str, W: int, H: int, destino: str, desenfoque: float = 0, oscurecer: float = 0,
            foco_x: float = 0.5) -> str:
    from PIL import Image, ImageEnhance, ImageFilter
    clave = _hash("fondo", ruta, os.path.getmtime(ruta), W, H, desenfoque, oscurecer, foco_x)
    out = os.path.join(destino, f"fondo_{clave}.png")
    if os.path.isfile(out):
        return out
    os.makedirs(destino, exist_ok=True)
    with Image.open(ruta) as im:
        im = im.convert("RGB")
        k = max(W / im.width, H / im.height)
        nw, nh = max(W, round(im.width * k)), max(H, round(im.height * k))
        im = im.resize((nw, nh), Image.LANCZOS)
        x0 = int(round((nw - W) * foco_x))
        im = im.crop((x0, (nh - H) // 2, x0 + W, (nh - H) // 2 + H))
        if desenfoque:
            im = im.filter(ImageFilter.GaussianBlur(desenfoque))
        if oscurecer:
            im = ImageEnhance.Brightness(im).enhance(1 - oscurecer)
        im.save(out)
    return out


def _cuadro_video(ruta: str, t: float, destino: str) -> str | None:
    clave = _hash("cuadro", ruta, os.path.getmtime(ruta), round(t, 2))
    out = os.path.join(destino, f"cuadro_{clave}.png")
    if os.path.isfile(out):
        return out
    os.makedirs(destino, exist_ok=True)
    try:
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{max(0.0, t):.3f}", "-i", ruta, "-frames:v", "1", out],
                       check=True, capture_output=True, timeout=60)
        return out if os.path.isfile(out) else None
    except Exception:
        return None


def _recolorear(ruta: str, tinte: str, destino: str) -> str:
    """Copia de la imagen con el tono cambiado (para un personaje de relleno hecho a partir de otro)."""
    from PIL import Image
    import colorsys
    import numpy as np
    clave = _hash("tinte", ruta, os.path.getmtime(ruta), tinte)
    out = os.path.join(destino, f"tinte_{clave}.png")
    if os.path.isfile(out):
        return out
    os.makedirs(destino, exist_ok=True)
    h = tinte.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    hue = colorsys.rgb_to_hsv(r, g, b)[0]
    with Image.open(ruta) as im:
        rgba = im.convert("RGBA")
    alfa = rgba.getchannel("A")
    hsv = np.array(rgba.convert("RGB").convert("HSV"))
    sat = hsv[..., 1] > 60          # solo las zonas con color (ropa); piel/gris casi no cambian
    hsv[..., 0] = np.where(sat, (hsv[..., 0].astype(int) + int(hue * 255) - int(np.median(hsv[..., 0][sat]) if sat.any() else 0)) % 256, hsv[..., 0])
    img = Image.fromarray(hsv, "HSV").convert("RGB")
    img.putalpha(alfa)
    img.save(out)
    return out


# ------------------------------------------------------------------ rigs
def _rig_para(ruta: str, nombre: str, avisos: list) -> dict | None:
    """Rig 2D de la imagen (lo crea una vez; índice por contenido en la biblioteca de rigs)."""
    try:
        from .rig import construir, mascara
    except Exception as e:  # pragma: no cover
        avisos.append(f"{nombre}: no se pudo cargar el módulo de rigging ({e}); se usa la imagen sin huesos")
        return None
    base = os.environ.get("DEVEYES_RIGS") or construir.DIR_RIGS
    indice_ruta = os.path.join(base, "_compositor_indice.json")
    with open(ruta, "rb") as fh:
        sha = hashlib.sha1(fh.read()).hexdigest()[:16]
    try:
        with open(indice_ruta, encoding="utf-8") as fh:
            indice = json.load(fh)
    except (OSError, ValueError):
        indice = {}
    r = indice.get(sha)
    if r and not os.path.isfile(r):   # índice hecho en otra PC/carpeta: busca el mismo rig en esta biblioteca
        alt = os.path.join(base, os.path.basename(os.path.dirname(r.replace("\\", "/"))), "rig.json")
        r = alt if os.path.isfile(alt) else r
    if r and os.path.isfile(r):
        with open(r, encoding="utf-8") as fh:
            rig = json.load(fh)
        return {"ruta": r.replace("\\", "/"), "rig": rig}
    cuadro = None
    try:
        import numpy as np
        rgba = mascara.cargar_rgba(ruta)
        if len(mascara.celdas(np.asarray(rgba)[..., 3])) > 1:
            cuadro = 0          # hoja de sprites: el primer cuadro
    except Exception:
        pass
    try:
        res = construir.crear_rig(ruta, nombre=f"{nombre}-{sha[:6]}", carpeta_base=base, tipo="auto", cuadro=cuadro)
    except Exception as e:
        avisos.append(f"{nombre}: no se pudo ponerle huesos ({e}); se anima como imagen")
        return None
    indice[sha] = res["ruta"]
    os.makedirs(base, exist_ok=True)
    with open(indice_ruta, "w", encoding="utf-8") as fh:
        json.dump(indice, fh, ensure_ascii=False, indent=0)
    with open(res["ruta"], encoding="utf-8") as fh:
        rig = json.load(fh)
    return {"ruta": res["ruta"].replace("\\", "/"), "rig": rig}


# ------------------------------------------------------------------ normalización del guion
def _dialogos(g) -> list[dict]:
    out = []
    for d in g.get("dialogos") or []:
        if isinstance(d, (list, tuple)) and len(d) >= 2:
            d = {"quien": d[0], "texto": d[1], **({"emocion": d[2]} if len(d) > 2 and d[2] else {})}
        if isinstance(d, dict) and str(d.get("texto", "")).strip():
            out.append(dict(d))
    return out


def _efectos(g) -> list[dict]:
    out = []
    for e in g.get("efectos") or []:
        if isinstance(e, str):
            e = {"tipo": e}
        if isinstance(e, dict) and e.get("tipo"):
            out.append(dict(e))
    return out


def _lado_x(lado, i, n, W, vertical) -> float:
    if isinstance(lado, (int, float)):
        return float(lado) * W if lado <= 1.5 else float(lado)
    fr = {"izq": 0.27 if vertical else 0.3, "izquierda": 0.27 if vertical else 0.3, "der": 0.73 if vertical else 0.7,
          "derecha": 0.73 if vertical else 0.7, "centro": 0.5, "esquina_izq": 0.12, "esquina_der": 0.88,
          "fuera_izq": -0.15, "fuera_der": 1.15}.get(str(lado or ""))
    if fr is None:
        fr = 0.5 if n == 1 else (0.27 + 0.46 * i / (n - 1) if vertical else 0.3 + 0.4 * i / (n - 1))
    return fr * W


def _area_segura(W: int, H: int, plataforma: str | None) -> list[float]:
    """Área segura del formato (engine.formatos) para los globos; si no está disponible, 4 % de margen."""
    try:
        from videostudio.engine.formatos import area_segura
        return [float(v) for v in area_segura(W, H, plataforma)]
    except Exception:  # noqa: BLE001
        return [W * 0.04, H * 0.04, W * 0.96, H * 0.96]


def _tam_que_cabe(texto: str, tam: float, ancho_max: float, alto_max: float, tam_min: int = 22) -> int:
    """Reduce el tamaño de letra del globo hasta que el texto (con ajuste de línea) quepa en alto_max (aprox.)."""
    tam = float(tam)
    while tam > tam_min:
        cpl = max(4, ancho_max / (tam * 0.56))
        lineas = sum(max(1, -(-len(p) // int(cpl))) for p in str(texto).split(chr(10)))
        if lineas * tam * 1.3 <= alto_max:
            break
        tam -= 2
    return round(max(tam_min, tam))


# ------------------------------------------------------------------ componer
def componer(guion: dict, *, ancho: int = 1920, alto: int = 1080, dur: float | None = None, medios=None,
             fuentes=None, carpeta: str | None = None, hay_musica: bool = False, semilla: int | None = None,
             plataforma: str | None = None) -> dict:
    """Guion de alto nivel → {"escena", "sonidos": [{archivo, t, volumen, tipo}], "informe": {...}, "dur"}.

    `carpeta`: dónde se guardan fondos procesados y sonidos (defecto: temporal). `sonidos[].t` en s de la escena."""
    import tempfile
    g = copy.deepcopy(guion or {})
    pre = PRESETS.get(g.get("preset") or "", {})
    W, H = int(ancho), int(alto)
    vertical = H > W
    dur = _f(g.get("dur"), 0) or _f(dur, 0) or 12.0
    carpeta = carpeta or os.path.join(tempfile.gettempdir(), "deveyes_escenas")
    d_med = os.path.join(carpeta, "medios")
    d_snd = os.path.join(carpeta, "sonidos")
    M = _Medios(medios, fuentes)
    semilla = int(semilla if semilla is not None else int(_hash(g)[:6], 16) % 9973 + 1)
    faltantes, avisos, usados = [], [], {}
    # --- interacciones: las reglas que dependen de la escena (colisión, proximidad, fin, globo) se resuelven con
    # una primera pasada sin ellas; luego todo queda en tiempos (docs/interacciones.md)
    ints = I.normalizar(g.get("interacciones"))
    if ints and I.necesita_pasada(ints) and not g.get("_pase1"):
        g1 = {**g, "_pase1": True, "musica": "ninguna", "blips": False,
              "interacciones": [i for i in ints if not I.necesita_pasada([i])]}
        r1 = componer(g1, ancho=W, alto=H, dur=dur, medios=medios, fuentes=fuentes, carpeta=carpeta, semilla=semilla)
        ints = I.resolver_disparadores(ints, r1["escena"], r1["informe"], avisos)
    actores, sonidos = [], []
    suelo = H * (0.80 if vertical else 0.88)
    alto_pj = H * (0.30 if vertical else 0.52) * _f(g.get("escala_personajes"), 1)
    velocidad = _f(g.get("velocidad"), pre.get("velocidad", 1.0)) or 1.0
    clips = clips_disponibles()

    # --- fondo
    fondo_ref = g.get("fondo", "auto")
    fondo_actor = None
    if fondo_ref in (None, "auto"):
        f = M.por_rol("fondo")
        fondo_ref = f[0]["alias"] if f else pre.get("fondo", "atardecer")
        if not f and not pre:
            fondo_ref = "atardecer"
    if isinstance(fondo_ref, str) and fondo_ref.startswith(("fondo:", "bib:")):
        fondo_ref = {"biblioteca": fondo_ref.split(":", 1)[1]}
    if isinstance(fondo_ref, dict):
        fondo_actor, suelo_f = _fondo_ia(fondo_ref, W, H, avisos, usados)
        if suelo_f:
            suelo = H * suelo_f
        fondo_ref = "__ia__" if fondo_actor else pre.get("fondo", "atardecer")
    ref = str(fondo_ref)
    mv = re.fullmatch(r"\s*([A-Za-z]\w*)\s*@\s*([\d.]+)\s*", ref)
    if ref == "__ia__":
        pass
    elif ref in ("transparente", "ninguno", "video"):
        usados["fondo"] = "transparente (se ve el video de abajo)"
    elif mv and M.ruta(mv.group(1)) and os.path.splitext(M.ruta(mv.group(1)))[1].lower() not in (".png", ".jpg", ".jpeg", ".webp"):
        cuadro = _cuadro_video(M.ruta(mv.group(1)), float(mv.group(2)), d_med)
        if cuadro:
            img = _cubrir(cuadro, W, H, d_med, desenfoque=g.get("desenfoque", 14), oscurecer=0.15)
            fondo_actor = {"id": "fondo", "tipo": "imagen", "z": -100, "x": W / 2, "y": H / 2,
                           "params": {"src": img.replace("\\", "/"), "ancho": W * 1.12}}
            usados["fondo"] = f"cuadro {ref} desenfocado"
        else:
            avisos.append(f"no se pudo sacar el cuadro {ref}; uso un cielo")
            ref = pre.get("fondo", "atardecer")
    elif M.ruta(ref) and os.path.splitext(M.ruta(ref))[1].lower() in (".png", ".jpg", ".jpeg", ".webp", ".bmp"):
        img = _cubrir(M.ruta(ref), W, H, d_med, desenfoque=_f(g.get("desenfoque"), 0), foco_x=_f(g.get("foco_x"), 0.5))
        fondo_actor = {"id": "fondo", "tipo": "imagen", "z": -100, "x": W / 2, "y": H / 2,
                       "params": {"src": img.replace("\\", "/"), "ancho": W * 1.12},
                       "comportamientos": [{"tipo": "oscilar", "prop": "x", "amplitud": W * 0.01, "periodo": 14}]}
        usados["fondo"] = f"imagen {ref} ({os.path.basename(M.ruta(ref))})"
    elif ref not in CIELOS and ref != "degradado" and not ref.startswith("#"):
        avisos.append(f"no encontré el fondo '{ref}': uso un cielo de atardecer")
        ref = "atardecer"
    if not fondo_actor and ref not in ("transparente", "ninguno", "video", "__ia__"):
        if ref.startswith("#"):
            p = {"modo": "degradado", "colores": [ref, ref]}
        elif ref == "degradado":
            p = {"modo": "degradado", "colores": g.get("colores") or ["#14213D", "#3A506B"]}
        else:
            p = {"modo": "cielo", "cielo": ref}
        fondo_actor = {"id": "fondo", "tipo": "fondo", "z": -100, "x": W / 2, "y": H / 2, "params": p}
        usados.setdefault("fondo", f"{p['modo']} {p.get('cielo', '')}".strip() + " (dibujado)")
    if fondo_actor:
        actores.append(fondo_actor)
    if pre.get("vineta"):
        actores.append({"id": "luz", "tipo": "fondo", "z": 50, "x": W / 2, "y": H / 2,
                        "params": {"modo": "vineta", "tinte": pre["vineta"], "fuerza": 0.35}})

    # --- personajes
    pjs = [p if isinstance(p, dict) else {"id": str(p)} for p in (g.get("personajes") or [])]
    dlg = _dialogos(g)
    g["acciones"] = _normalizar_quien(pjs, dlg, g.get("acciones"), M, carpeta)
    for d in dlg:   # personajes que hablan pero no se declararon
        if d.get("quien") and d["quien"] not in [p.get("id") for p in pjs] and d["quien"] not in ("narrador", "texto"):
            pjs.append({"id": d["quien"]})
    if pre.get("narrador") and not pjs:
        pjs.append({"id": "narrador", "lado": 0.18})
    usados_rutas: set = set()
    info_pj = {}
    rutas_pj = {}
    for i, p in enumerate(pjs):
        pid = str(p.get("id") or f"p{i + 1}")
        ruta = M.ruta(p.get("medio")) if p.get("medio") else None
        if p.get("modelo"):          # personaje 3D (.glb/.gltf) por alias, ruta o "zorro"
            ruta = _modelo_3d(p["modelo"], M) or ruta
            if not ruta:
                avisos.append(f"{pid}: no encontré el modelo 3D '{p['modelo']}'")
        if p.get("rig"):             # rig 2D de la biblioteca tal cual (id, ruta de rig.json o "rig:<id>")
            rr = _rig_existente(p["rig"], carpeta)
            if rr:
                info_pj[pid] = {"ruta": rr["ruta"], "def": p, "i": i, "rig": rr}
                continue
            avisos.append(f"{pid}: no encontré el rig '{p['rig']}'")
        if p.get("medio") and not ruta:
            avisos.append(f"{pid}: no encontré el medio '{p.get('medio')}'")
        if not ruta and not p.get("copia_de") and not p.get("medio") and not p.get("rig"):
            rr = _rig_del_proyecto(pid, carpeta)
            if rr:
                info_pj[pid] = {"ruta": rr["ruta"], "def": p, "i": i, "rig": rr}
                continue
        if not ruta and not p.get("copia_de"):
            m = M.personaje(pid, usados_rutas)
            ruta = m.get("ruta") if m else None
        if not ruta and p.get("copia_de") and rutas_pj.get(p["copia_de"]):
            ruta = _recolorear(rutas_pj[p["copia_de"]], p.get("tinte", "#4A90E2"), d_med)
            avisos.append(f"{pid}: no hay imagen propia; usé una copia recoloreada de {p['copia_de']}")
        if ruta:
            usados_rutas.add(ruta)
            rutas_pj[pid] = ruta
        info_pj[pid] = {"ruta": ruta, "def": p, "i": i}
    estilo = g.get("estilo") or pre.get("estilo", "auto")
    if str(estilo).startswith("auto"):
        pix = any(v["ruta"] and _es_pixel_art(v["ruta"]) for v in info_pj.values())
        estilo = "pixel" if pix else ("elegante" if estilo == "auto_elegante" else "comic")
    n = len(pjs)
    for pid, v in info_pj.items():
        p, i, ruta = v["def"], v["i"], v["ruta"]
        x = _lado_x(p.get("lado"), i, n, W, vertical)
        y_pj = suelo
        pos = p.get("pos")
        if isinstance(pos, (list, tuple)) and len(pos) >= 2:
            x = _lado_x(pos[0], i, n, W, vertical)
            y_pj = _f(pos[1], 1.0) * H if _f(pos[1], 1.0) <= 1.5 else _f(pos[1], 1.0)
        if pre.get("narrador") and pid == "narrador":
            x = W * 0.2
        a_pj = alto_pj * _f(p.get("escala"), 1) * (0.8 if pid == "narrador" else 1)
        mira_der = x < W / 2 if n > 1 else True
        color = p.get("color") or COLORES_PERSONAJE[i % len(COLORES_PERSONAJE)]
        v.update(x=x, y=y_pj, alto=a_pj, color=color, mira_der=mira_der)
        act = {"id": pid, "z": 10 + i, "x": x, "y": y_pj, "keyframes": [], "comportamientos": []}
        if p.get("nombre") or v.get("rig"):
            act["nombre"] = p.get("nombre") or pid
        es3d = bool(ruta) and os.path.splitext(ruta)[1].lower() in (".glb", ".gltf")
        if es3d:
            caja = round(a_pj * 1.25)
            act.update(tipo="modelo3d", pivote=[0.5, PIE_3D], params={
                "src": ruta.replace("\\", "/"), "ancho": caja, "alto": caja, "sombra": False,
                "giro": [0, 90 if mira_der else -90, 0], "camara": {"elevacion": 6}, "luz": 1.1,
                "puntos": I.puntos_3d(mira_der)})
            v.update(tipo="modelo3d", humanoide=False, clips3d=clips_3d(ruta))
            usados[pid] = f"{os.path.basename(ruta)} (3D, clips: {', '.join(v['clips3d'][:6]) or 'ninguno'})"
        elif ruta:
            rig = v.get("rig") or (_rig_para(ruta, pid, avisos) if p.get("huesos", True) else None)
            if rig:
                v["rig"] = rig
                R = rig["rig"]
                frente = R.get("frente", 1)
                espejo = (frente == 1) != mira_der
                ax, ay = (R.get("ancla") or [R["ancho"] / 2, R["alto"]])[:2]
                act.update(tipo="rig2d", pivote=[round(ax / R["ancho"], 4), round(ay / R["alto"], 4)],
                           params={"rig": rig["ruta"], "alto": round(a_pj), "espejo": espejo})
                v.update(tipo="rig2d", humanoide=R.get("tipo") == "humanoide", espejo=espejo)
                usados[pid] = f"{R.get('nombre') if ruta.endswith('rig.json') else os.path.basename(ruta)} con huesos ({R.get('tipo')})"
            else:
                act.update(tipo="imagen", pivote=[0.5, 1.0], params={"src": ruta.replace("\\", "/"), "alto": round(a_pj),
                                                                     "espejo": not mira_der})
                v.update(tipo="imagen", humanoide=False)
                usados[pid] = f"{os.path.basename(ruta)} (imagen sin huesos)"
            if not es3d and _es_pixel_art(ruta):
                act["params"]["pixelado"] = False
        else:
            act.update(tipo="silueta", pivote=[0.5, 1.0], params={"alto": round(a_pj), "color": color, "nombre": pid[:2]})
            v.update(tipo="silueta", humanoide=False)
            faltantes.append(f"No tengo imagen de «{pid}»: lo dibujé como silueta. Sube una imagen con rol "
                             f"personaje y nota «{pid}» (o dime cuál usar) y lo cambio.")
        v["act"] = act
        actores.append(act)
        actores.append({"id": f"sombra_{pid}", "tipo": "forma", "z": 5, "x": x, "y": y_pj, "escala_y": 0.22,
                        "params": {"forma": "circulo", "radio": a_pj * 0.2, "relleno": "rgba(0,0,0,0.28)"},
                        "comportamientos": [{"tipo": "seguir", "objetivo": pid, "retardo": 0}]})

    # --- interacciones → acciones, IK, comportamientos, objetos, efectos, sonidos y cámara
    RI = I.expandir(ints, info_pj, W=W, H=H, suelo=suelo, dur=dur, t_de=lambda t: _t_accion(t, g), estilo=estilo,
                    medios=M) if ints else None
    if RI:
        avisos += RI["avisos"]
        g["acciones"] = list(g.get("acciones") or []) + RI["acciones"]
        dlg += [d for d in RI["dialogos"] if d.get("texto")]
        g["efectos"] = list(_efectos(g)) + RI["efectos"]
        g["sonidos"] = list(g.get("sonidos") or []) + RI["sonidos"]

    # --- diálogos: tiempos (secuenciales, sin encimarse)
    t_ini = _f(g.get("inicio_dialogos"), 1.9 if pre.get("entrada") else 0.8)
    fin_util = dur - (2.5 if pre.get("acercarse") or pre.get("celebrar") else 1.0)
    base_cps = {pid: _f(v["def"].get("cps"), 15) or 15.0 for pid, v in info_pj.items()}
    factor = 1.0
    for _ in range(8):
        cur, plan_d = t_ini, []
        for d in dlg:
            quien = d.get("quien")
            emo = d.get("emocion") or "normal"
            cps = base_cps.get(quien, 15.0) * S.velocidad_emocion(emo) * factor
            desde = _t_accion(d["t"], g) if d.get("t") is not None else cur
            txt_d = str(d.get("texto", ""))
            fin = S.fin_texto(txt_d, cps, desde)
            hold = max(1.0, min(2.6, 0.035 * len(txt_d))) / factor
            plan_d.append((d, desde, cps, fin, fin + hold))
            cur = fin + hold + 0.25
        if cur <= fin_util + 0.5 or factor >= 2.0:
            break
        factor = min(2.0, factor * max(1.08, (cur - t_ini) / max(1.0, fin_util - t_ini)))
    if factor > 1.0:
        avisos.append(f"los diálogos no cabían en {dur:.0f} s: se escriben {factor:.2f}× más rápido")
    if plan_d and plan_d[-1][4] > dur:
        avisos.append("los diálogos pasan del final de la escena: acórtalos o alarga la escena")
    hablar = {pid: [] for pid in info_pj}
    tam_globo = round((W if vertical else H) * (0.044 if vertical else 0.042))
    area = _area_segura(W, H, g.get("plataforma") or plataforma)
    for k, (d, desde, cps, fin, hasta) in enumerate(plan_d):
        if k + 1 < len(plan_d):
            hasta = min(hasta, plan_d[k + 1][1] - 0.1)
        quien = d.get("quien")
        emo = d.get("emocion") or "normal"
        v = info_pj.get(quien)
        texto = str(d.get("texto", ""))
        gid = f"globo{k + 1}"
        params = {"texto": texto, "desde": round(desde, 4), "hasta": round(max(hasta, fin + 0.3), 4), "cps": cps,
                  "estilo": d.get("estilo") or estilo, "tipo": d.get("tipo") or ("pensamiento" if emo == "pensamiento" else "dialogo"),
                  "emocion": "normal" if emo == "pensamiento" else emo, "tamano": tam_globo,
                  "ancho_max": round(min(W * (0.62 if vertical else 0.4), (area[2] - area[0]) * 0.92)),
                  "nombre": quien if (quien and n > 1) else None, "area_segura": [round(x_, 1) for x_ in area]}
        params["tamano"] = _tam_que_cabe(texto, params["tamano"], params["ancho_max"], (area[3] - area[1]) * 0.3)
        act = {"id": gid, "tipo": "globo", "z": 60 + k, "pivote": [0.5, 1.0], "t_in": round(desde - 0.2, 4),
               "t_out": round(params["hasta"] + 0.25, 4)}
        if v:
            params["objetivo"] = quien
            params["color_nombre"] = v["color"]
            act.update(x=v["x"], y=v.get("y", suelo) - v["alto"] - H * 0.06,
                       comportamientos=[{"tipo": "seguir", "objetivo": quien, "retardo": 0,
                                         "offset": [0, -(v["alto"] * 1.02 + H * 0.05)]}])
            hablar[quien].append((desde, fin))
        else:   # narrador sin personaje / texto en pantalla: globo arriba al centro
            act.update(x=W / 2, y=H * 0.3)
        act["params"] = {k2: v2 for k2, v2 in params.items() if v2 is not None}
        actores.append(act)
        if g.get("blips", True) is not False:
            tb = S.timbre(quien or "narrador", (v or {}).get("def", {}).get("voz") if v else "narrador")
            if pre.get("voz_suave"):
                tb.update(onda="triangular" if tb.get("onda") == "cuadrada" else tb.get("onda"), vol=tb.get("vol", 0.5) * 0.8)
            archivo, onsets = S.wav_blips(texto, cps, tb, d_snd, emocion=emo)
            sonidos.append({"archivo": archivo, "t": round(desde, 4), "volumen": 0.55, "tipo": "voz", "de": gid,
                            "letras": len(onsets)})

    # --- acciones y animaciones de cada personaje
    acciones = [a for a in (g.get("acciones") or []) if isinstance(a, dict) and a.get("quien") in info_pj]
    if pre.get("entrada") and not any(a.get("hace") in ("entrar", "caminar") and _t_accion(a.get("t", 0), g) < 1 for a in acciones):
        for pid, v in info_pj.items():
            if v["x"] != W / 2 or n == 1:
                acciones.append({"t": 0, "quien": pid, "hace": "entrar", "dur": 1.6})
    if pre.get("acercarse") and n >= 2:
        ta = round(dur * pre["acercarse"], 2)
        if plan_d:
            ta = max(ta, min(dur - 3.5, plan_d[-1][3] + 0.3)) if plan_d[-1][3] < dur - 3 else ta
        xs = sorted(info_pj.items(), key=lambda kv: kv[1]["x"])
        for j, (pid, v) in enumerate(xs[:2]):
            acciones.append({"t": ta, "quien": pid, "hace": "caminar", "a": (0.37 if j == 0 else 0.63), "dur": 1.6})
        acciones.append({"t": ta + 1.8, "quien": xs[0][0], "hace": "latir", "dur": 2.4})
        acciones.append({"t": ta + 1.8, "quien": xs[1][0], "hace": "latir", "dur": 2.4})
    if pre.get("celebrar"):
        for pid in info_pj:
            acciones.append({"t": max(0.5, dur * 0.35), "quien": pid, "hace": "celebrar", "dur": dur * 0.5})
    if pre.get("presentar") and info_pj:
        pid = next(iter(info_pj))
        acciones.append({"t": 1.8, "quien": pid, "hace": "victoria", "dur": 2.5})
    acciones.sort(key=lambda a: _t_accion(a.get("t", 0), g))
    segs_inf = []
    for pid, v in info_pj.items():
        act = v["act"]
        x_actual = v["x"]
        segs, kfs = [], [{"t": 0, "x": round(x_actual, 1)}]
        for a in [a for a in acciones if a.get("quien") == pid]:
            t0 = _t_accion(a.get("t", 0), g)
            mueve = any(a.get(k) is not None for k in MOVIMIENTOS)
            hace = a.get("hace") or (("caminar" if v.get("humanoide") else None) if a.get("hacia") is not None or
                                     a.get("a") is not None else (None if mueve else "respirar"))
            hace = ALIAS_ACCION.get(hace or "", hace)
            dd = _f(a.get("dur"), 1.6 if hace in ("caminar", "correr") or a.get("hacia") is not None else 1.2)
            if a.get("hace") == "entrar":
                desde_x = -W * 0.15 if v["x"] < W / 2 else W * 1.15
                kfs = [{"t": 0, "x": round(desde_x, 1), "ease": "lineal"}, {"t": round(t0 + dd, 3), "x": round(v["x"], 1)}]
                x_actual = v["x"]
            elif a.get("a") is not None and hace in ("caminar", "correr", "saltar"):
                ref_a = a["a"]
                xa = info_pj[ref_a]["x"] + (-W * 0.12 if info_pj[ref_a]["x"] > x_actual else W * 0.12) \
                    if isinstance(ref_a, str) and ref_a in info_pj else _lado_x(ref_a, 0, 1, W, vertical)
                kfs += [{"t": round(t0, 3), "x": round(x_actual, 1), "ease": "suave"}, {"t": round(t0 + dd, 3), "x": round(xa, 1)}]
                x_actual = xa
            elif a.get("hace") == "salir":
                xa = -W * 0.2 if x_actual < W / 2 else W * 1.2
                kfs += [{"t": round(t0, 3), "x": round(x_actual, 1), "ease": "entrada"}, {"t": round(t0 + dd, 3), "x": round(xa, 1)}]
                x_actual = xa
            if mueve:
                x_actual = _mover(a, t0, dd, kfs, v, x_actual, W, H, info_pj)
            if not hace:
                continue
            segs.append((t0, t0 + dd, hace))
            segs_inf.append({"quien": pid, "hace": hace, "desde": round(t0, 3), "hasta": round(t0 + dd, 3)})
            if hace == "saltar":
                sonidos_sfx = {"tipo": "salto", "t": round(t0 + 0.05, 3)}
                g.setdefault("sonidos", []).append(sonidos_sfx)
            if hace in ("caminar", "correr") and g.get("pasos", False):
                g.setdefault("sonidos", []).append({"tipo": "pasos", "t": round(t0, 3)})
        if len(kfs) > 1:
            kfs.sort(key=lambda k: k["t"])
            act["keyframes"] = kfs
        if v["tipo"] == "rig2d":
            _animar_rig(act, v, segs, hablar[pid], dur, velocidad, clips)
        elif v["tipo"] == "modelo3d":
            _animar_3d(act, v, segs, dur, velocidad)
        elif v["tipo"] == "imagen":
            comp = [{"tipo": "flotar", "amplitud": v["alto"] * 0.01, "periodo": 2.6}]
            for (a0, a1) in hablar[pid]:
                comp.append({"tipo": "oscilar", "prop": "escala_y", "amplitud": 0.02, "periodo": 0.28, "desde": a0, "hasta": a1})
            for (s0, s1, h) in segs:
                if h in ("saltar", "celebrar", "victoria"):
                    comp.append({"tipo": "disparador", "al_beat": False, "en": [round(s0 + k * 0.6, 2) for k in range(max(1, int((s1 - s0) / 0.6)))],
                                 "accion": "saltar", "altura": v["alto"] * 0.18, "dur": 0.5})
            act["comportamientos"] = comp
        elif v["tipo"] == "silueta":
            act["params"]["hablar"] = [[round(a, 3), round(b, 3)] for a, b in hablar[pid]]
            act["params"]["saltos"] = [round(s0 + k * 0.6, 2) for (s0, s1, h) in segs if h in ("saltar", "celebrar")
                                       for k in range(max(1, int((s1 - s0) / 0.6)))]

    if RI:   # comportamientos de interacción (después de los de animación) e IK con ventana
        for pid, cs in RI["comp"].items():
            if pid in info_pj:
                info_pj[pid]["act"].setdefault("comportamientos", []).extend(cs)
        for pid, iks in RI["ik"].items():
            if pid in info_pj and info_pj[pid].get("tipo") == "rig2d":
                info_pj[pid]["act"]["params"]["ik"] = iks
        actores.extend(RI["actores"])

    # --- efectos
    efectos = _efectos(g)
    cx = sum(v["x"] for v in info_pj.values()) / max(1, n) if info_pj else W / 2
    cabeza_y = suelo - alto_pj * 1.05
    if pre.get("corazones") and not any(e.get("tipo") == "corazones" for e in efectos):
        efectos.append({"tipo": "corazones", "t": round(dur * pre["corazones"], 2)})
    if pre.get("celebrar") and not any(e.get("tipo") == "confeti" for e in efectos):
        efectos.append({"tipo": "confeti", "t": round(dur * 0.35, 2)})
    if pre.get("presentar") and not any(e.get("tipo") == "brillos" for e in efectos):
        efectos.append({"tipo": "brillos", "t": 1.8})
    for k, e in enumerate(efectos):
        t0 = _t_accion(e.get("t", 0), g)
        t1 = _t_accion(e["hasta"], g) if e.get("hasta") is not None else dur
        tipo = str(e.get("tipo") or "")
        eid = f"fx{k + 1}_{tipo}"
        if tipo == "corazones":
            actores.append({"id": eid, "tipo": "corazones", "z": 55, "x": cx, "y": cabeza_y + alto_pj * 0.4,
                            "params": {"desde": t0, "hasta": t1, "tasa": e.get("tasa", 1.8), "area": [W * 0.5, alto_pj * 0.5],
                                       "pixel": estilo == "pixel", "tamano": round(W * 0.03),
                                       "rafagas": [{"t": round(t0, 3), "n": 14}], "vida": 3.4 / max(0.5, velocidad)}})
            sonidos.append({"tipo": "corazon", "t": t0})
        elif tipo in ("confeti", "chispas", "monedas", "estrellas", "brillos", "humo"):
            pre_p = "estrellas" if tipo == "brillos" else tipo
            p = {"preset": pre_p, "rafagas": [{"t": round(t0, 3), "n": 160 if tipo == "confeti" else 40}]}
            if tipo in ("brillos", "estrellas", "humo"):
                p = {"preset": pre_p, "tasa": 6, "desde": t0, "hasta": t1}
            y = H * 0.1 if tipo == "confeti" else (suelo - 20 if tipo in ("monedas", "humo") else cabeza_y)
            if tipo == "monedas":
                p["suelo"] = suelo
            actores.append({"id": eid, "tipo": "particulas", "z": 56, "x": cx, "y": y, "params": p})
            snd = {"confeti": "victoria", "monedas": "moneda", "brillos": "powerup", "estrellas": "powerup"}.get(tipo)
            if snd:
                sonidos.append({"tipo": snd, "t": t0})
        elif tipo in ("aparicion", "imagen"):   # una imagen que aparece animada (pizarrón, pixel, sello…)
            from . import aparicion as AP
            ruta = M.ruta(e.get("imagen") or e.get("medio") or "logo")
            if not ruta:
                avisos.append(f"aparición: no encontré la imagen '{e.get('imagen')}'")
                continue
            ancho_e = _f(e.get("ancho"), 0.55)
            ancho_i = ancho_e * (W if ancho_e <= 1.5 else 1)
            yy = _f(e.get("y"), 0.35)
            acts, snd, info = AP.actores(ruta, e.get("estilo"), e.get("descripcion"), x=W * _f(e.get("x"), 0.5),
                                         y=H * float(yy) if float(yy) <= 1.5 else float(yy), ancho_img=ancho_i,
                                         inicio=t0, dur=e.get("dur"), carpeta=d_med, id_=eid, color=e.get("color"),
                                         **({"mano": e["mano"]} if e.get("mano") else {}))
            for a_ in acts:
                a_["z"] = 70 + a_.get("z", 0)
            actores.extend(acts)
            sonidos.extend(AP.sonidos_a_archivos(snd, d_snd))
            usados[eid] = f"{os.path.basename(ruta)} aparece estilo {info['estilo']}"
        elif tipo == "firma":   # firma animada descrita en lenguaje natural
            from . import firma_estilo as FE
            try:
                r_f = FE.escena(texto=e.get("texto"), imagen=M.ruta(e.get("imagen")) if e.get("imagen") else None,
                                descripcion=e.get("descripcion"), ancho=W, alto=H, inicio=t0,
                                ancho_firma=W * _f(e.get("ancho"), 0.6), y=H * _f(e.get("y"), 0.5), carpeta=carpeta)
            except ValueError as ex:
                avisos.append(f"firma: {ex}")
                continue
            for a_ in r_f["escena"]["actores"]:
                a_["id"] = f"{eid}_{a_['id']}"
                a_["z"] = 75
            actores.extend(r_f["escena"]["actores"])
            sonidos.extend(r_f["sonidos"])
        elif tipo == "titulo":
            g.setdefault("titulo", {"texto": e.get("texto", ""), "t": t0})
        elif S.nombre_sfx(tipo):
            sonidos.append({"tipo": tipo, "t": t0})
        elif tipo == "flash":
            actores.append({"id": eid, "tipo": "forma", "z": 90, "x": W / 2, "y": H / 2, "t_in": t0, "t_out": t0 + 0.4,
                            "params": {"forma": "rect", "ancho": W * 1.6, "alto": H * 1.6, "relleno": "#FFFFFF"},
                            "keyframes": [{"t": t0, "opacidad": 0.9, "ease": "salida"}, {"t": t0 + 0.4, "opacidad": 0}]})
        else:
            avisos.append(f"efecto '{tipo}' no existe (hay corazones, confeti, chispas, monedas, estrellas, brillos, "
                          f"humo, flash, titulo y sonidos {', '.join(S.SFX)})")
    # título / nombre
    tit = g.get("titulo")
    if isinstance(tit, str):
        tit = {"texto": tit}
    if pre.get("presentar") and not tit and info_pj:
        tit = {"texto": next(iter(info_pj)), "t": 2.2}
    if isinstance(tit, dict) and tit.get("texto"):
        t0 = _t_accion(tit["t"], g) if tit.get("t") is not None else max(0.5, dur - 4)
        ty = H * (0.2 if vertical else 0.18)
        if g.get("camara", pre.get("camara")) == "romantica":   # con el acercamiento, arriba de las cabezas
            ty = max(ty, suelo - alto_pj * 1.55)
        actores.append({"id": "titulo", "tipo": "texto", "z": 80, "x": W / 2, "y": ty,
                        "t_in": t0, "t_out": tit.get("hasta"),
                        "params": {"texto": tit["texto"], "tamano": round(min(W, H) * 0.11), "color": tit.get("color", "#FFD23F"),
                                   "fuente": "Consolas" if estilo == "pixel" else "Segoe UI Black"},
                        "comportamientos": [{"tipo": "aparecer", "en": t0, "modo": "rebote"}, {"tipo": "flotar", "amplitud": 8}]})
        if tit.get("sub"):
            actores.append({"id": "subtitulo", "tipo": "texto", "z": 80, "x": W / 2, "y": ty + min(W, H) * 0.1,
                            "t_in": t0 + 0.4, "params": {"texto": tit["sub"], "tamano": round(min(W, H) * 0.045), "color": "#FFFFFF"},
                            "comportamientos": [{"tipo": "aparecer", "en": t0 + 0.4, "modo": "deslizar"}]})
        sonidos.append({"tipo": "powerup" if pre.get("presentar") else "moneda", "t": t0})
    # sonidos pedidos a mano
    for s in g.get("sonidos") or []:
        if isinstance(s, dict) and S.nombre_sfx(s.get("tipo", "")):
            sonidos.append({"tipo": s["tipo"], "t": _t_accion(s.get("t", 0), g),
                            **({"volumen": _f(s["volumen"], 0.7)} if "volumen" in s else {})})
        elif isinstance(s, dict):
            avisos.append(f"sonido '{s.get('tipo')}' no existe (hay {', '.join(S.SFX)})")

    # --- cámara
    cam = {"x": W / 2, "y": H / 2, "zoom": 1, "keyframes": [], "comportamientos": []}
    cm = g.get("camara", pre.get("camara", "fija"))
    if cm == "zoom_lento":
        cam["comportamientos"].append({"tipo": "zoom", "de": 1.0, "a": 1.08, "desde": 0, "dur": dur, "ease": "lineal"})
    elif cm == "romantica":
        t0 = dur * (pre.get("acercarse", 0.6) - 0.05)
        cy = suelo - alto_pj * 0.62
        cam["keyframes"] = [{"t": 0, "zoom": 1.0, "x": W / 2, "y": H / 2, "ease": "suave"},
                            {"t": round(t0, 2), "zoom": 1.04, "x": W / 2, "y": H / 2, "ease": "suave"},
                            {"t": round(min(dur, t0 + dur * 0.3), 2), "zoom": 1.3, "x": round(cx, 1),
                             "y": round(min(cy, H - H / 2 / 1.3), 1)}]
    elif cm == "pulso":
        cam["comportamientos"].append({"tipo": "pulso", "escala": 0.03})
    elif isinstance(cm, list):
        for c in cm:
            if not isinstance(c, dict):
                continue
            k = {"t": _t_accion(c.get("t", 0), g), "zoom": _f(c.get("zoom"), 1.0), "ease": c.get("ease", "suave")}
            obj = c.get("a")
            if isinstance(obj, str) and obj in info_pj:
                k.update(x=info_pj[obj]["x"], y=suelo - info_pj[obj]["alto"] * 0.6)
            elif obj == "pareja" or obj == "centro":
                k.update(x=cx, y=suelo - alto_pj * 0.6)
            cam["keyframes"].append(k)
        if cam["keyframes"] and cam["keyframes"][0]["t"] > 0:
            cam["keyframes"].insert(0, {"t": 0, "zoom": 1, "x": W / 2, "y": H / 2, "ease": "suave"})
    for s in sonidos:
        if s.get("tipo") == "golpe" and not RI:
            cam["comportamientos"].append({"tipo": "shake", "en": s["t"], "fuerza": 18})
    if RI:
        cam["comportamientos"] += RI["camara"]

    # --- música
    mus = g.get("musica", "auto")
    if mus == "auto":
        mus = "proyecto" if hay_musica else pre.get("musica", "alegre")
    if mus in S.ESTILOS_MUSICA:
        sonidos.append({"archivo": S.wav_musica(dur, d_snd, mus, semilla), "t": 0.0, "volumen": 0.5, "tipo": "musica"})
        usados["musica"] = f"chiptune {mus} (sintetizada)"
    # --- SFX a archivos
    for s in sonidos:
        if "archivo" not in s:
            s["archivo"], _ = S.wav_sfx(s.get("tipo") or "golpe", d_snd)
            s.setdefault("volumen", 0.7)
        s["archivo"] = s["archivo"].replace("\\", "/")
        s["t"] = round(float(s["t"]), 4)
    sonidos = [s for s in sonidos if 0 <= s["t"] < dur]
    sonidos.sort(key=lambda s: s["t"])

    esc = {"formato": FORMATO, "ancho": W, "alto": H, "duracion": dur, "semilla": semilla, "recursos": {},
           "camara": cam, "actores": actores}
    informe = {"faltantes": faltantes, "avisos": avisos, "usados": usados, "estilo": estilo,
               "dialogos": [{"quien": d.get("quien"), "desde": round(a, 2), "hasta": round(h, 2), "fin_texto": round(f, 2),
                             "texto": str(d.get("texto", ""))[:120]} for d, a, _, f, h in plan_d],
               "acciones": segs_inf, "interacciones": RI["marcas"] if RI else []}
    if RI:
        esc["interacciones"] = RI["marcas"]   # marcadores para la línea de tiempo del editor (docs/interacciones.md)
    if g.get("caras", True) is not False and not g.get("_pase1"):   # boca, emociones y mirada (docs/caras.md)
        try:
            from .caras.escena import agregar_caras, guion_a_caras
            voces = {pid: v["def"]["voz_audio"] for pid, v in info_pj.items()
                     if isinstance(v["def"].get("voz_audio"), dict) and v["def"]["voz_audio"].get("audio")}
            caras = agregar_caras(esc, emociones=guion_a_caras(g), voces=voces or None)
            if caras:
                usados["caras"] = ", ".join(caras)
        except Exception as e:  # noqa: BLE001 (sin caras la escena sigue igual)
            avisos.append(f"no se pudieron agregar las caras ({str(e)[:120]})")
    return {"escena": esc, "sonidos": sonidos, "informe": informe, "dur": dur}


# ------------------------------------------------------------------ acciones de alto nivel (mover y animar recursos)
MOVIMIENTOS = ("hacia", "entra", "sale", "escala", "rota", "voltea")


def _f(v, defecto) -> float:
    """float tolerante (el guion lo escribe la IA): None, bool o texto raro -> defecto."""
    if isinstance(v, bool) or v is None:
        return float(defecto)
    try:
        return float(v)
    except (TypeError, ValueError):
        return float(defecto)


def _t_accion(t, g) -> float:
    """Tiempo de una acción en s de la escena: número o "beat:N" (N-ésimo beat de la música del plan)."""
    if isinstance(t, (int, float)):
        return float(t)
    s_ = str(t or "0").strip().lower()
    r = g.get("_ritmo") or {}
    if s_.startswith("beat:") and r.get("bpm"):
        try:
            return max(0.0, float(r["primer_beat"]) + float(s_[5:]) * 60.0 / float(r["bpm"]) - float(r.get("t_in", 0)))
        except ValueError:
            return 0.0
    try:
        return float(s_)
    except ValueError:
        return 0.0


def _ref_personaje(ref, M, carpeta) -> tuple | None:
    """"pj:M" / "3d:zorro" / "rig:<id>" / alias de medio (logo, img1) → (id, definición del personaje)."""
    r = str(ref or "").strip()
    if not r:
        return None
    for pre, clave in (("pj:", "rig"), ("rig:", "rig"), ("3d:", "modelo")):
        if r.startswith(pre):
            return (r[len(pre):] or r), {clave: r}
    ruta = M.ruta(r)
    if ruta:
        m = M.medio(ruta) or {}
        sin_huesos = m.get("rol") in ("logo", "imagen", "fondo", "marca_agua")
        return r, {"medio": r, **({"huesos": False} if sin_huesos else {})}
    return None


def _normalizar_quien(pjs: list, dlg: list, acciones, M, carpeta) -> list:
    """Permite nombrar a quien actúa por su alias de recursos: "pj:M" → personaje "M" con ese rig; "logo" → la
    imagen del logo como actor; "3d:zorro" → modelo 3D. Declara lo que falte en `pjs` (en su lugar) y devuelve
    las acciones con "quien" = id del personaje."""
    ids = {}
    for p in pjs:
        pid = str(p.get("id") or "")
        if ":" in pid and not (p.get("rig") or p.get("medio") or p.get("modelo")):
            r = _ref_personaje(pid, M, carpeta)
            if r:
                ids[pid] = r[0]
                p.update(r[1], id=r[0])
    conocidos = {str(p.get("id")) for p in pjs}

    def resolver(q):
        if q in ids:
            return ids[q]
        if q in conocidos or q in ("narrador", "texto"):
            return q
        r = _ref_personaje(q, M, carpeta)
        nid, extra = r if r else (q, {})
        if nid not in conocidos:
            pjs.append({"id": nid, **extra})
            conocidos.add(nid)
        ids[q] = nid
        return nid
    out = []
    for a in acciones or []:
        if isinstance(a, dict) and a.get("quien"):
            out.append({**a, "quien": resolver(str(a["quien"]))})
    for d in dlg:
        if d.get("quien") and ":" in str(d["quien"]):
            d["quien"] = resolver(str(d["quien"]))
    return out


def _rig_del_proyecto(pid: str, carpeta: str | None) -> dict | None:
    """Personaje con huesos del proyecto con ese nombre (creado o insertado en Animar)."""
    try:
        from videostudio.pipeline.proyecto import resolver_rig
        rr = resolver_rig(str(pid), carpeta, solo_proyecto=True)
    except Exception:
        return None
    return {"ruta": rr["ruta"], "rig": rr["rig"]} if rr else None


def _mover(a: dict, t0: float, dd: float, kfs: list, v: dict, x_act: float, W: int, H: int, info_pj: dict) -> float:
    """Traduce "hacia", "entra", "sale", "escala", "rota" y "voltea" de una acción a keyframes del actor (editables
    después en el editor). Devuelve la x final."""
    ease = a.get("ease") or "suave"
    t0r, t1 = round(t0, 3), round(t0 + dd, 3)
    y_act = v.get("_y", v.get("y", H * 0.88))
    esc, rot, sx = v.get("_esc", 1.0), v.get("_rot", 0.0), v.get("_sx", 1.0)

    def par(prop, desde, hasta, e=None, quitar_previos=False):
        if quitar_previos:
            kfs[:] = [k for k in kfs if prop not in k or k["t"] > t0r]
        kfs.append({"t": t0r, prop: round(float(desde), 3), "ease": e or ease})
        kfs.append({"t": t1, prop: round(float(hasta), 3)})

    def fx(val):
        val = _f(val, 0.5)
        return val * W if val <= 1.5 else val

    def fy(val):
        val = _f(val, 0.5)
        return val * H if val <= 1.5 else val
    ent, sal = a.get("entra"), a.get("sale")
    if ent:
        e = str(ent).lower()
        if e in ("izq", "izquierda", "der", "derecha", "lado", "true", "1"):
            izq = e.startswith("izq") or (e not in ("der", "derecha") and x_act < W / 2)
            par("x", -W * 0.15 if izq else W * 1.15, x_act, a.get("ease") or "salida", quitar_previos=True)
        elif e in ("arriba", "cae", "cae_rebota", "caer"):
            par("y", -H * 0.05, y_act, a.get("ease") or ("rebote" if e == "cae_rebota" else "entrada"), True)
        elif e == "abajo":
            par("y", H + v.get("alto", H * 0.5), y_act, a.get("ease") or "salida", True)
        elif e in ("crece", "pop", "zoom"):
            par("escala", 0.01, esc, a.get("ease") or "atras", True)
        elif e in ("girando", "gira", "giro"):
            par("rot", -360, rot, a.get("ease") or "salida", True)
            par("escala", 0.01, esc, a.get("ease") or "salida", True)
        else:   # aparece / fade
            par("opacidad", 0, 1, a.get("ease") or "lineal", True)
    if a.get("hacia") is not None:
        h = a["hacia"]
        xa, ya = x_act, None
        if isinstance(h, (list, tuple)) and h:
            xa = fx(h[0])
            ya = fy(h[1]) if len(h) > 1 and h[1] is not None else None
        elif isinstance(h, (int, float)):
            xa = fx(h)
        elif isinstance(h, str) and h in info_pj:
            ox = info_pj[h].get("x", W / 2)
            xa = ox + (-W * 0.12 if ox > x_act else W * 0.12)
        par("x", x_act, xa)
        if ya is not None:
            par("y", y_act, ya)
            v["_y"] = ya
        x_act = xa
    if a.get("escala") is not None:
        par("escala", esc, _f(a["escala"], 1.0))
        v["_esc"] = _f(a["escala"], 1.0)
    if a.get("rota") is not None:
        par("rot", rot, rot + _f(a["rota"], 0.0))
        v["_rot"] = rot + _f(a["rota"], 0.0)
    if a.get("voltea"):
        kfs.append({"t": t0r, "escala_x": sx, "ease": "mantener"})
        kfs.append({"t": round(t0 + 0.02, 3), "escala_x": -sx})
        v["_sx"] = -sx
    if sal:
        e = str(sal).lower()
        if e in ("izq", "izquierda", "der", "derecha", "lado", "true", "1"):
            izq = e.startswith("izq") or (e not in ("der", "derecha") and x_act < W / 2)
            xa = -W * 0.2 if izq else W * 1.2
            par("x", x_act, xa, a.get("ease") or "entrada")
            x_act = xa
        elif e in ("arriba", "vuela"):
            par("y", y_act, -H * 0.1, a.get("ease") or "entrada")
        elif e in ("abajo", "cae"):
            par("y", y_act, H + v.get("alto", H * 0.5), a.get("ease") or "entrada")
        elif e in ("encoge", "pop", "zoom"):
            par("escala", esc, 0.01, a.get("ease") or "atras_entrada")
        elif e in ("girando", "gira", "giro"):
            par("rot", rot, rot + 360, a.get("ease") or "entrada")
            par("escala", esc, 0.01, a.get("ease") or "entrada")
        else:   # desaparece / fade
            par("opacidad", 1, 0, a.get("ease") or "lineal")
    return x_act


# ------------------------------------------------------------------ personajes 3D, rigs existentes y fondos por IA
PIE_3D = 0.82          # fracción del recuadro de modelo3d donde quedan los pies (encuadre automático del actor)
MODELOS_EJEMPLO = {"zorro": "Fox.glb", "fox": "Fox.glb"}
SINONIMOS_3D = {"caminar": ("walk", "caminar", "walking"), "correr": ("run", "correr", "running", "sprint"),
                "respirar": ("idle", "survey", "breathe", "stand", "respirar"), "saltar": ("jump", "saltar"),
                "saludar": ("wave", "hello", "saludar", "greet"), "bailar": ("dance", "bailar"),
                "celebrar": ("victory", "cheer", "celebrate", "dance", "jump"), "victoria": ("victory", "cheer", "pose"),
                "latir": ("idle", "survey", "breathe"), "asentir": ("yes", "nod", "idle", "survey")}


def _modelo_3d(ref, M) -> str | None:
    if isinstance(ref, str) and ref.startswith("3d:"):
        ref = ref[3:]
    if isinstance(ref, str) and ref.lower() in MODELOS_EJEMPLO:
        r = os.path.join(RAIZ_REPO, "videostudio", "app", "static", "anim", "rig", "modelos", MODELOS_EJEMPLO[ref.lower()])
        return r.replace("\\", "/") if os.path.isfile(r) else None
    r = M.ruta(ref)
    return r if r and os.path.splitext(r)[1].lower() in (".glb", ".gltf") else None


def clips_3d(ruta: str) -> list[str]:
    """Nombres de los clips de animación de un .glb/.gltf (lee solo el JSON del glTF)."""
    import struct
    try:
        with open(ruta, "rb") as fh:
            b = fh.read()
        if b[:4] == b"glTF":
            n = struct.unpack("<I", b[12:16])[0]
            j = json.loads(b[20:20 + n])
        else:
            j = json.loads(b.decode("utf-8"))
        return [a.get("name") or f"clip{i}" for i, a in enumerate(j.get("animations") or [])]
    except (OSError, ValueError, struct.error):
        return []


def clip_para(accion: str, disponibles: list[str]) -> str | None:
    """Clip 3D para una acción del guion (por nombre, con sinónimos en inglés); None si no hay."""
    low = {c.lower(): c for c in disponibles}
    for cand in (accion,) + SINONIMOS_3D.get(accion, ()):
        for k, c in low.items():
            if cand in k:
                return c
    return None


def _animar_3d(act: dict, v: dict, segs: list, dur: float, velocidad: float):
    cl = v.get("clips3d") or []
    base = clip_para("respirar", cl) or (cl[0] if cl else None)
    if not cl:
        act["params"]["clip"] = "ninguno"
        act["comportamientos"] = [{"tipo": "flotar", "amplitud": v["alto"] * 0.01, "periodo": 2.6}]
        return
    ent, cur = [], 0.0
    for (a, b, h) in sorted(segs):
        c = clip_para(h, cl)
        if not c:
            continue
        if a > cur + 0.05:
            ent.append({"clip": base, "desde": round(cur, 3), "hasta": round(a, 3)})
        ent.append({"clip": c, "desde": round(a, 3), "hasta": round(b, 3)})
        cur = max(cur, b)
    ent.append({"clip": base, "desde": round(cur, 3), "hasta": round(dur + 1, 3)})
    act["params"]["clips"] = ent
    act["params"]["velocidad"] = velocidad
    # acciones sin clip en el modelo (saltar, celebrar, saludar…): saltitos deterministas sobre el clip base
    brincos = [round(a + k * 0.6, 2) for (a, b, h) in segs if not clip_para(h, cl) and h in ("saltar", "celebrar", "victoria", "saludar", "bailar", "latir")
               for k in range(max(1, int((b - a) / 0.6)))]
    if brincos:
        act.setdefault("comportamientos", []).append({"tipo": "disparador", "accion": "saltar", "en": brincos,
                                                      "altura": round(v["alto"] * 0.16, 1), "dur": 0.5})


def _rig_existente(ref, carpeta: str | None = None) -> dict | None:
    """Rig ya creado (biblioteca de rigs): id, "rig:<id>" o ruta de rig.json → {"ruta", "rig"}."""
    from .rig import construir
    from videostudio.pipeline.proyecto import resolver_rig   # alias de recursos "pj:M" (personajes del proyecto)
    rr = resolver_rig(str(ref), carpeta)
    if rr:
        return {"ruta": rr["ruta"], "rig": rr["rig"]}
    r = str(ref)
    for pre in ("rig:", "pj:"):
        if r.startswith(pre):
            r = r[len(pre):]
    cands = [r] if r.lower().endswith(".json") else [os.path.join(os.environ.get("DEVEYES_RIGS") or construir.DIR_RIGS, r, "rig.json")]
    for c in cands:
        if os.path.isfile(c):
            with open(c, encoding="utf-8") as fh:
                return {"ruta": c.replace("\\", "/"), "rig": json.load(fh)}
    return None


def _fondo_ia(d: dict, W: int, H: int, avisos: list, usados: dict):
    """{"crear": descripción, "tipo": svg|pixel|shader|3d|imagen} o {"biblioteca": id} → (actor, suelo 0-1)."""
    from . import fondos as F
    try:
        fid = d.get("biblioteca") or d.get("id")
        if not fid and d.get("crear"):
            tipo = d.get("tipo", "svg")
            if tipo == "imagen":
                from .fondos import imagen as FI
                r = FI.generar(d["crear"], W, H, confirmar=bool(d.get("confirmar")))
                if r.get("ok"):
                    fid = r["id"]
                else:
                    avisos.append(f"fondo con imagen de IA: {r.get('motivo')}; lo hice en código (svg)")
                    tipo = "svg"
            if not fid:
                r = F.crear(d["crear"], tipo=tipo, ancho=W, alto=H)
                fid = r["id"]
                usados["fondo_ia"] = {"id": fid, "tipo": tipo, "reusado": r.get("reusado"), "uso": r.get("uso")}
        f = F.cargar(fid)
        usados["fondo"] = f"«{f.get('nombre')}» ({f.get('tipo')}, biblioteca de fondos: {fid})"
        # recurso del proyecto: pipeline.proyecto.recursos_para_ia lista la biblioteca de fondos del perfil como
        # "fondo:<id>" (la IA lo reusa sin volver a crearlo)
        return F.actor(fid, W, H), float(f.get("suelo") or 0) or None
    except Exception as e:  # noqa: BLE001
        avisos.append(f"no se pudo crear/usar el fondo por IA ({str(e)[:160]}); uso un cielo")
        return None, None


def _animar_rig(act: dict, v: dict, segs: list, hablar: list, dur: float, velocidad: float, clips: set):
    """Capas de animación de un rig: base (respirar) + acciones encadenadas + capa de "hablar" en la cabeza."""
    p = act["params"]
    humano = v.get("humanoide")
    usar_clips = humano and clips
    if not usar_clips:
        capas = [{"nombre": "respirar" if humano else "ondear", "amplitud": 1 if humano else 0.4, "velocidad": velocidad}]
        for (a, b, h) in segs:
            nom = h if h in ANIM_PROCEDURALES else ("saltar" if h in ("celebrar", "victoria") else "saludar" if h == "saludar" else None)
            if nom:
                capas.append({"nombre": nom, "desde": round(a, 3), "hasta": round(b, 3), "fundido": 0.25, "velocidad": velocidad})
        p["anim"] = capas
        if humano and hablar:
            poses = []
            for (a, b) in hablar:
                k = a
                while k < b:
                    poses += [{"t": round(k, 3), "huesos": {"cabeza": 0}}, {"t": round(k + 0.18, 3), "huesos": {"cabeza": -6}, "ease": "suave"}]
                    k += 0.36
                poses.append({"t": round(b + 0.1, 3), "huesos": {"cabeza": 0}})
            p["poses"] = poses
        return
    ent, cur = [], 0.0
    base = "respirar" if "respirar" in clips else "idle"
    for (a, b, h) in sorted(segs):
        nom = h if h in clips else ("caminar" if h in ("correr",) and "correr" not in clips else None)
        if not nom:
            continue
        if a > cur + 0.05:
            ent.append({"animacion": base, "desde": round(cur, 3), "hasta": round(a, 3), "velocidad": velocidad})
        ent.append({"animacion": nom, "desde": round(a, 3), "hasta": round(b, 3), "velocidad": velocidad,
                    **({"bucle": True} if nom in ("caminar", "correr", "latir", "celebrar", "bailar") else {})})
        cur = max(cur, b)
    if cur < dur:
        ent.append({"animacion": base, "desde": round(cur, 3), "hasta": round(dur, 3), "velocidad": velocidad})
    hab = "asentir" if "asentir" in clips else None
    if hab:
        for (a, b) in hablar:
            ent.append({"animacion": hab, "desde": round(a, 3), "hasta": round(b, 3), "mascara": ["cabeza+"],
                        "amplitud": 0.45, "bucle": True, "velocidad": 1.6})
    p["animacion"] = ent


# ------------------------------------------------------------------ integración con el plan
def _num(x, defecto=None):
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else defecto


def firma_medios(medios) -> list:
    out = []
    for m in medios or []:
        r = m.get("ruta")
        try:
            mt = os.path.getmtime(r) if r else None
        except OSError:
            mt = None
        out.append([m.get("alias"), m.get("rol"), m.get("nota"), r, mt])
    return out


def expandir_plan(plan: dict, carpeta: str, medios=None, registrar=None) -> list[str]:
    """Convierte (en su lugar) cada overlay con `guion` en una escena compuesta y agrega sus sonidos a `sfx`.

    - La escena se guarda en `<carpeta>/escenas/g<hash>.escena.json` y el overlay queda
      `{"guion": {...}, "escena": "escenas/g<hash>.escena.json", t_in, t_out, pista}`. Si el guion no cambió no se
      recompone; si el usuario editó la escena en el editor (objeto con el mismo `guion_hash`) se respeta.
    - Los sonidos (voz, SFX, música 8-bit) van a `sfx` como `{"archivo": "escenas/sonidos/…wav", "t", "volumen"}`
      (tiempos del plan). Los que generó antes el compositor se reemplazan en cada pasada.
    - Las escenas escritas a mano (objeto) se normalizan: alias de `fuentes` → ruta y rutas relativas → absolutas.
    Devuelve notas legibles (lo que se usó, lo que faltó)."""
    notas = []
    ovs = plan.get("overlays") or []
    pr = plan.get("proyecto") or {}
    W, H = int(pr.get("ancho", 1920)), int(pr.get("alto", 1080))
    total = _num(pr.get("duracion"))
    hay_musica = bool((plan.get("musica") or {}).get("tramos") or (plan.get("musica") or {}).get("fuente"))
    d_esc = os.path.join(carpeta, CARPETA_ESCENAS)
    nuevos_sfx = []
    fuentes = plan.get("fuentes") or {}
    for i, o in enumerate(ovs):
        if not isinstance(o, dict):
            continue
        if isinstance(o.get("escena"), dict) and "guion" not in o:
            normalizar_escena(o["escena"], fuentes, carpeta)
        g = o.get("guion")
        if not isinstance(g, dict):
            continue
        t_in = _num(o.get("t_in"), 0.0)
        dur = _num(g.get("dur")) or ((_num(o.get("t_out")) - t_in) if _num(o.get("t_out")) else None) \
            or ((total - t_in) if total else 12.0)
        if not dur or dur <= 0:   # t_out <= t_in o duración 0 escrita por la IA
            dur = 3.0
        o["t_out"] = round(t_in + dur, 4)
        o.setdefault("pista", 2)
        h = _hash(VERSION, g, W, H, round(dur, 3), hay_musica, firma_medios(medios), sorted(fuentes.items()) if not medios else None)
        rel = f"{CARPETA_ESCENAS}/g{h}.escena.json"
        ruta = os.path.join(carpeta, rel)
        esc_obj = o.get("escena")
        if isinstance(esc_obj, dict) and esc_obj.get("guion_hash") == h:
            res = {"sonidos": esc_obj.get("sonidos") or [], "informe": esc_obj.get("informe") or {}}
        elif os.path.isfile(ruta):
            with open(ruta, encoding="utf-8") as fh:
                e = json.load(fh)
            res = {"sonidos": e.get("sonidos") or [], "informe": e.get("informe") or {}}
            o["escena"] = rel
        else:
            mus = plan.get("musica") or {}
            g_r = {**g, "_ritmo": {"bpm": mus["bpm"], "primer_beat": float(mus.get("primer_beat") or 0), "t_in": t_in}} \
                if mus.get("bpm") else g
            res = componer(g_r, ancho=W, alto=H, dur=dur, medios=medios, fuentes=fuentes, carpeta=d_esc, hay_musica=hay_musica,
                           plataforma=pr.get("plataforma"))
            esc = res["escena"]
            esc.update(guion_hash=h, sonidos=[{**s, "archivo": os.path.relpath(s["archivo"], carpeta).replace("\\", "/")}
                                              for s in res["sonidos"]], informe=res["informe"])
            os.makedirs(d_esc, exist_ok=True)
            with open(ruta, "w", encoding="utf-8") as fh:
                json.dump(esc, fh, ensure_ascii=False, separators=(",", ":"))
            res["sonidos"] = esc["sonidos"]
            o["escena"] = rel
            inf = res["informe"]
            txt = (f"escena compuesta en overlay {i} ({dur:.0f} s, estilo {inf.get('estilo')}): "
                   + "; ".join(f"{k}: {v}" for k, v in (inf.get("usados") or {}).items()))
            notas.append(txt)
            notas += [f"escena {i}: FALTA: {f}" for f in inf.get("faltantes") or []]
            notas += [f"escena {i}: aviso: {a}" for a in inf.get("avisos") or []]
            if registrar and (inf.get("faltantes") or inf.get("avisos")):
                try:
                    registrar("La app compuso la escena del guion: " + "; ".join((inf.get("faltantes") or []) + (inf.get("avisos") or [])))
                except Exception:
                    pass
        for s in res["sonidos"]:
            t = round(t_in + _f(s.get("t"), 0.0), 4)
            if not s.get("archivo"):
                continue
            if total is None or t < total:
                nuevos_sfx.append({"archivo": s["archivo"], "t": t, "volumen": s.get("volumen", 0.7)})
    sfx = [s for s in (plan.get("sfx") or []) if not (isinstance(s, dict) and str(s.get("archivo", "")).replace("\\", "/")
                                                       .startswith(f"{CARPETA_ESCENAS}/"))]
    if nuevos_sfx or len(sfx) != len(plan.get("sfx") or []):
        plan["sfx"] = sfx + sorted(nuevos_sfx, key=lambda s: s["t"])
        if not plan["sfx"]:
            plan.pop("sfx")
    return notas


def normalizar_escena(esc: dict, fuentes: dict | None, base_dir: str | None) -> dict:
    """Alias de `fuentes` (logo, img1, A…) → ruta y rutas relativas → absolutas, en recursos y params de actores."""
    from .escena import CLAVES_RUTA, _parece_ruta
    fu = {}
    for k, v in (fuentes or {}).items():
        r = v.get("ruta") if isinstance(v, dict) else v
        if isinstance(r, str):
            fu[k] = r
    rec = esc.get("recursos") or {}

    def fix(v):
        if isinstance(v, str) and v in fu and v not in rec:
            v = fu[v]
        if _parece_ruta(v) and base_dir and not os.path.isabs(v):
            v = os.path.normpath(os.path.join(base_dir, v))
        return v.replace("\\", "/") if isinstance(v, str) and _parece_ruta(v) else v
    for k in list(rec):
        rec[k] = fix(rec[k])
    for a in esc.get("actores") or []:
        p = a.get("params") if isinstance(a, dict) else None
        if isinstance(p, dict):
            for k in CLAVES_RUTA:
                if k in p:
                    p[k] = fix(p[k])
    return esc


def lista_presets() -> list[dict]:
    return [{"id": k, "nombre": v["nombre"], "descripcion": v["descripcion"]} for k, v in PRESETS.items()]


def guion_ejemplo(preset: str = "dialogo") -> dict:
    """Guion de muestra por preset (sin medios: siluetas), para la demo y el panel del editor."""
    base = {"preset": preset, "personajes": [{"id": "M", "lado": "izq"}, {"id": "N", "lado": "der"}]}
    if preset == "romantica":
        base["dialogos"] = [["M", "N... ¿tienes un minuto?"], ["N", "Para ti, siempre."],
                            ["M", "Desde que construimos juntos, todo tiene sentido.", "amor"], ["N", "Yo también te quiero ❤", "amor"]]
    elif preset == "celebracion":
        base.update(dialogos=[["M", "¡Lo logramos!", "grito"], ["N", "¡Nivel completado!"]], titulo="¡VICTORIA!")
    elif preset == "presentacion":
        base.update(personajes=[{"id": "M", "lado": "centro"}], titulo={"texto": "M", "sub": "El maestro de obra", "t": 2.4})
    elif preset == "tutorial":
        base.update(personajes=[{"id": "narrador"}], dialogos=[["narrador", "Paso 1: toca la pantalla para saltar."],
                                                               ["narrador", "Paso 2: junta monedas para mejorar tu obra."]])
    else:
        base["dialogos"] = [["M", "¡Hola, N! ¿Listo para la obra?"], ["N", "¡Siempre! Tráete el martillo."]]
    return base
