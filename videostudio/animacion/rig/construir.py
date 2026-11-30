# -*- coding: utf-8 -*-
"""Imagen -> rig.json (+ textura.png y vista.png) listo para el actor `rig2d`.

    from videostudio.animacion.rig import crear_rig
    info = crear_rig("personaje.png", tipo="auto", cuadro=0)      # hoja de sprites: cuadro 0
    info = crear_rig("logo.png", tipo="objeto", n_huesos=8)

Formato rig.json (versión 1), coordenadas en píxeles de la textura, y hacia abajo:
  formato "de-rig2d", version 1, id, nombre, tipo (humanoide | cuadrupedo | objeto),
  textura "textura.png", ancho, alto, ancla [x, y] (punto que el actor coloca en su posición: pies o raíz),
  frente (1 mira a la derecha, -1 a la izquierda),
  huesos [{nombre, padre, inicio [x, y], fin [x, y]}] (padres antes que hijos),
  malla {vertices [x0, y0, x1, y1, ...], triangulos [i, j, k, ...]},
  pesos {k: 4, indices [...N*4], valores [...N*4]},
  animaciones [nombres sugeridos], fuente {archivo, cuadro, recorte, escala, fondo}, pose {...} (si hubo IA).
Personajes "por piezas" (piezas.py, por defecto en humanoide/cuadrúpedo): textura = ATLAS con una capa por grupo
  (núcleo con relleno detrás + una por extremidad), malla.uv [u0, v0, ...] en px del atlas, textura_tam [w, h],
  original "original.png" (la imagen limpia), piezas {grupos, cobertura_min, relleno_px, capas}, estilo
  (dibujo | foto | pixel), vista (perfil | tres_cuartos | frente), pixelado (bool) y z por hueso.
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import re
import tempfile

import numpy as np
from PIL import Image, ImageDraw

from . import cortes, esqueleto, malla, mascara, pesos, piezas, pose
from videostudio import legado as _legado

RAIZ_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
DIR_RIGS = os.environ.get("DEVEYES_RIGS") or os.path.join(RAIZ_REPO, "assets", "rigs")

NITIDEZ = 3.0  # exponente de los pesos en personajes (transiciones cortas entre huesos)

ANIMS = {
    "humanoide": ["idle", "respirar", "caminar", "correr", "saltar", "saludar", "bailar", "ik"],
    "cuadrupedo": ["idle", "respirar", "caminar", "correr", "saltar", "ondear"],
    "objeto": ["ondear", "respirar", "bailar", "idle", "ik"],
}


def slug(txt: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", str(txt).lower()).strip("-")
    return s[:48] or "rig"


def _redondear(a, nd=2):
    return [round(float(v), nd) for v in np.asarray(a).ravel()]


def detectar_vista(huesos: list, pose_info: dict | None = None) -> str:
    """'frente' | 'tres_cuartos' | 'perfil' según el ancho de hombros y dónde queda la nariz."""
    por = {b["nombre"]: b for b in huesos}
    if not all(k in por for k in ("torso", "brazo_i", "brazo_d")):
        return "perfil"
    torso = float(np.linalg.norm(np.subtract(por["torso"]["fin"], por["torso"]["inicio"]))) or 1.0
    r = abs(por["brazo_i"]["inicio"][0] - por["brazo_d"]["inicio"][0]) / torso
    nariz_centrada = False
    if pose_info and "puntos" in pose_info:
        P = pose_info["puntos"]
        if all(k in P for k in ("nariz", "hombro_i", "hombro_d")):
            mid = (P["hombro_i"][0] + P["hombro_d"][0]) / 2
            nariz_centrada = abs(P["nariz"][0] - mid) < 0.18 * max(1.0, abs(P["hombro_i"][0] - P["hombro_d"][0]))
    if r < 0.3:
        return "perfil"
    if r > 0.55 and nariz_centrada:
        return "frente"
    return "tres_cuartos"


def aplicar_piezas(rig: dict, original: np.ndarray) -> tuple[dict, np.ndarray]:
    """Rehace malla, pesos y textura (atlas) por piezas con los huesos actuales. Devuelve (rig, atlas)."""
    bloque = piezas.es_pixel_art(original)
    rig.setdefault("estilo", piezas.estilo_imagen(original))
    if bloque:
        rig["pixelado"], rig["bloque_px"] = True, bloque
    rig.setdefault("vista", detectar_vista(rig["huesos"], rig.get("pose")))
    from .clips import info_reposo
    rig["reposo"] = info_reposo(rig)
    P = piezas.construir(original, rig["huesos"], rig.get("tipo", "humanoide"), rig.get("frente", 1.0),
                         rig.get("vista", "perfil"), pixel=bool(rig.get("pixelado")),
                         recortado=rig.get("modo", "recortado" if rig.get("estilo") == "foto" else "piezas") == "recortado")
    for b, zz in zip(rig["huesos"], P["z"]):
        if not b.get("z_manual"):
            b["z"] = zz
    rig["malla"] = {"vertices": _redondear(P["vertices"]), "triangulos": [int(v) for v in P["triangulos"].ravel()],
                    "uv": _redondear(P["uv"])}
    rig["pesos"] = {"k": 4, "indices": [int(v) for v in P["indices"].ravel()],
                    "valores": [round(float(v), 4) for v in P["valores"].ravel()], "metodo": "piezas"}
    rig["textura_tam"] = [int(P["atlas"].shape[1]), int(P["atlas"].shape[0])]
    rig["original"] = "original.png"
    rig["piezas"] = P["meta"]
    rig["_original"] = P["textura_limpia"]
    try:  # prueba de calidad: amplitud máxima por animación para no romper la imagen
        from . import calidad
        ev = calidad.evaluar(rig, None, alfa=P["textura_limpia"][..., 3] > 0)
        rig["amplitud_segura"] = ev["amplitud_segura"]
        rig["calidad"] = {"estado": ev["estado"], "mensaje": ev["mensaje"]}
    except Exception:
        pass
    return rig, P["atlas"]


def armar(rgba: np.ndarray, tipo: str = "auto", cuadro: int | None = None, n_huesos: int = 6,
          raiz: str = "auto", eje: str = "auto", metodo_pesos: str = "auto", max_lado: int = 1024,
          fondo: str = "auto", usar_ia: bool = True) -> tuple[dict, np.ndarray]:
    """Arma el rig en memoria. Devuelve (rig sin id/nombre, textura RGBA)."""
    prep = mascara.preparar(rgba, cuadro=cuadro, max_lado=max_lado, metodo_fondo=fondo)
    tex, m = prep["textura"], prep["mascara"]
    ys, xs = np.nonzero(m)
    caja = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
    info_pose = None
    extra: dict = {}
    tipo_final = tipo
    if tipo in ("auto", "humanoide", "cuadrupedo") and usar_ia and pose.disponible():
        modelo = "cuadrupedo" if tipo == "cuadrupedo" else "humanoide"
        r = pose.estimar(mascara.sobre_blanco(tex), caja, modelo)
        if r is not None:
            k, s = r
            ok = pose.parece_humanoide(k, s, caja) if modelo == "humanoide" else float(np.mean(s)) >= 0.3
            if tipo == "auto":
                tipo_final = "humanoide" if ok else "objeto"
            elif not ok:
                extra["aviso"] = f"la pose de {modelo} salió con baja confianza (media {float(np.mean(s)):.2f})"
            if tipo_final == modelo:
                nombres = pose.COCO if modelo == "humanoide" else pose.AP10K
                info_pose = {"modelo": "rtmpose-m body7" if modelo == "humanoide" else "vitpose-s apt36k",
                             "puntos": {n: _redondear(p) for n, p in zip(nombres, k)},
                             "puntajes": {n: round(float(v), 3) for n, v in zip(nombres, s)}}
    elif tipo in ("auto", "humanoide", "cuadrupedo"):
        extra["aviso"] = "sin rtmlib/onnxruntime: se usó la cadena por eje medial"
        tipo_final = "objeto"
    if tipo_final in ("humanoide", "cuadrupedo") and info_pose is None:
        tipo_final = "objeto"
    if tipo_final == "humanoide":
        huesos, meta = esqueleto.humanoide(np.array(list(info_pose["puntos"].values())), m)
    elif tipo_final == "cuadrupedo":
        huesos, meta = esqueleto.cuadrupedo(np.array(list(info_pose["puntos"].values())), m)
    else:
        huesos, meta = esqueleto.cadena(m, n_huesos=n_huesos, raiz=raiz, metodo=eje)
    if tipo_final in ("humanoide", "cuadrupedo") and metodo_pesos in ("auto", "piezas"):
        rig = {"formato": "de-rig2d", "version": 1, "tipo": tipo_final, "textura": "textura.png",
               "ancho": int(tex.shape[1]), "alto": int(tex.shape[0]),
               "ancla": _redondear(meta.get("ancla", [tex.shape[1] / 2, tex.shape[0] / 2])),
               "frente": meta.get("frente", 1.0), "huesos": huesos, "animaciones": ANIMS[tipo_final],
               "fuente": {"cuadro": prep["cuadro"], "cuadros": prep["cuadros"], "recorte": prep["recorte"],
                          "escala": round(prep["escala"], 5), "fondo": prep["fondo"]},
               "meta": {k2: v for k2, v in meta.items() if k2 not in ("ancla", "frente")} | extra}
        if info_pose:
            rig["pose"] = info_pose
        return aplicar_piezas(rig, tex)
    if metodo_pesos in ("auto", "piezas"):
        metodo_pesos = "calor"
    M, _ = piezas._triangular_cubriendo(m > 0, huesos, None)  # 100 % de los píxeles visibles dentro de la malla
    idx, val = pesos.calcular(M["vertices"], M["triangulos"], huesos, M["paso"], metodo=metodo_pesos,
                              radio=pesos.radios(m, huesos) if tipo_final != "objeto" else None,
                              nitidez=NITIDEZ if tipo_final != "objeto" else 1.0)
    k = idx.shape[1]
    if k < 4:  # siempre 4 influencias por vértice en el archivo
        idx = np.hstack([idx, np.zeros((len(idx), 4 - k), int)])
        val = np.hstack([val, np.zeros((len(val), 4 - k))])
    if tipo_final in ("humanoide", "cuadrupedo"):
        V2, T2, idx, val, dups = cortes.cortar(M["vertices"], M["triangulos"], idx, val, huesos)
        M = {**M, "vertices": V2, "triangulos": T2}
        extra["cortes"] = int(dups)
    rig = {
        "formato": "de-rig2d", "version": 1, "tipo": tipo_final,
        "textura": "textura.png", "ancho": int(tex.shape[1]), "alto": int(tex.shape[0]),
        "ancla": _redondear(meta.get("ancla", [tex.shape[1] / 2, tex.shape[0] / 2])),
        "frente": meta.get("frente", 1.0),
        "huesos": huesos,
        "malla": {"vertices": _redondear(M["vertices"]), "triangulos": [int(v) for v in M["triangulos"].ravel()]},
        "pesos": {"k": 4, "indices": [int(v) for v in idx.ravel()], "valores": [float(v) for v in val.ravel()],
                  "metodo": metodo_pesos},
        "animaciones": ANIMS[tipo_final],
        "fuente": {"cuadro": prep["cuadro"], "cuadros": prep["cuadros"], "recorte": prep["recorte"],
                   "escala": round(prep["escala"], 5), "fondo": prep["fondo"]},
        "meta": {k2: v for k2, v in meta.items() if k2 not in ("ancla", "frente")} | extra,
    }
    if info_pose:
        rig["pose"] = info_pose
    bloque = piezas.es_pixel_art(tex)
    if bloque:
        rig["pixelado"], rig["bloque_px"] = True, bloque
    rig["estilo"] = "pixel" if bloque else piezas.estilo_imagen(tex)
    return rig, tex


def vista_previa(rig: dict, tex: np.ndarray, escala: float = 1.0) -> Image.Image:
    """Textura + malla (gris) + huesos (naranja) + articulaciones, para capturas y revisión rápida."""
    im = Image.new("RGBA", (tex.shape[1], tex.shape[0]), (32, 34, 40, 255))
    im.alpha_composite(Image.fromarray(tex))
    d = ImageDraw.Draw(im, "RGBA")
    V = np.array(rig["malla"]["vertices"]).reshape(-1, 2)
    T = np.array(rig["malla"]["triangulos"]).reshape(-1, 3)
    for a, b, c in T:
        d.polygon([tuple(V[a]), tuple(V[b]), tuple(V[c])], outline=(255, 255, 255, 60))
    g = max(2, int(tex.shape[0] / 250))
    for b in rig["huesos"]:
        (x0, y0), (x1, y1) = b["inicio"], b["fin"]
        d.line([(x0, y0), (x1, y1)], fill=(255, 140, 0, 255), width=g * 2)
        d.ellipse([x0 - g * 2, y0 - g * 2, x0 + g * 2, y0 + g * 2], fill=(255, 220, 0, 255))
    ax, ay = rig["ancla"]
    d.rectangle([ax - g * 2, ay - g * 2, ax + g * 2, ay + g * 2], outline=(0, 220, 255, 255), width=g)
    if escala != 1.0:
        im = im.resize((max(1, int(im.width * escala)), max(1, int(im.height * escala))), Image.LANCZOS)
    return im


def guardar(rig: dict, tex: np.ndarray | None, carpeta: str) -> str:
    os.makedirs(carpeta, exist_ok=True)
    original = rig.pop("_original", None)
    if original is not None:
        Image.fromarray(original).save(os.path.join(carpeta, "original.png"), optimize=True)
    if tex is not None:
        Image.fromarray(tex).save(os.path.join(carpeta, rig.get("textura", "textura.png")), optimize=True)
    ruta = os.path.join(carpeta, "rig.json")
    fd, tmp = tempfile.mkstemp(dir=carpeta, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(rig, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, ruta)
    return ruta


def crear_rig(imagen, nombre: str | None = None, carpeta_base: str | None = None, **opciones) -> dict:
    """Crea el rig y lo guarda en <carpeta_base>/<id>/. `imagen`: ruta, bytes o PIL. Devuelve el resumen."""
    rgba = mascara.cargar_rgba(imagen)
    rig, tex = armar(rgba, **opciones)
    if nombre is None:
        nombre = os.path.splitext(os.path.basename(imagen))[0] if isinstance(imagen, str) else "rig"
    base = carpeta_base or DIR_RIGS
    rid = slug(nombre)
    n = 2
    while os.path.exists(os.path.join(base, rid)):
        rid = f"{slug(nombre)}-{n}"
        n += 1
    rig["id"], rig["nombre"] = rid, nombre
    rig["creado"] = _dt.datetime.now().isoformat(timespec="seconds")
    if isinstance(imagen, str):
        rig["fuente"]["archivo"] = os.path.abspath(imagen)
    carpeta = os.path.join(base, rid)
    original = rig.get("_original")
    ruta = guardar(rig, tex, carpeta)
    vista_previa(rig, original if original is not None else tex).convert("RGB").save(os.path.join(carpeta, "vista.png"))
    return resumen(rig, carpeta) | {"ruta": ruta}


def resumen(rig: dict, carpeta: str | None = None) -> dict:
    return {"id": rig.get("id"), "nombre": rig.get("nombre"), "tipo": rig.get("tipo"),
            "huesos": len(rig.get("huesos", [])), "vertices": len(rig["malla"]["vertices"]) // 2,
            "triangulos": len(rig["malla"]["triangulos"]) // 3, "ancho": rig.get("ancho"), "alto": rig.get("alto"),
            "animaciones": rig.get("animaciones", []), "meta": rig.get("meta", {}), "carpeta": carpeta}


def validar(rig: dict) -> list[str]:
    """Errores de estructura (lista vacía = válido). Lo usa el PUT del editor."""
    e = []
    if _legado.formato(rig.get("formato")) != "de-rig2d":
        e.append("formato debe ser 'de-rig2d'")
    H = rig.get("huesos") or []
    if not H:
        e.append("sin huesos")
    vistos = set()
    for b in H:
        if b.get("padre") is not None and b["padre"] not in vistos:
            e.append(f"el padre de '{b.get('nombre')}' no está antes en la lista")
        if b.get("nombre") in vistos:
            e.append(f"hueso repetido '{b.get('nombre')}'")
        vistos.add(b.get("nombre"))
        for c in ("inicio", "fin"):
            if not (isinstance(b.get(c), list) and len(b[c]) == 2):
                e.append(f"'{b.get('nombre')}'.{c} debe ser [x, y]")
    M = rig.get("malla") or {}
    nv = len(M.get("vertices", [])) // 2
    T = M.get("triangulos", [])
    if len(T) % 3 or (T and (max(T) >= nv or min(T) < 0)):
        e.append("triángulos inválidos")
    P = rig.get("pesos") or {}
    if len(P.get("indices", [])) != nv * 4 or len(P.get("valores", [])) != nv * 4:
        e.append("pesos: se esperan 4 índices y 4 valores por vértice")
    elif P["indices"] and max(P["indices"]) >= len(H):
        e.append("pesos: índice de hueso fuera de rango")
    return e


def _mascara_de(carpeta: str | None, rig: dict):
    ruta = os.path.join(carpeta, rig.get("textura", "textura.png")) if carpeta else ""
    return np.array(Image.open(ruta).convert("RGBA"))[..., 3] > 127 if ruta and os.path.isfile(ruta) else None


def recalcular_pesos(rig: dict, metodo: str = "calor", carpeta: str | None = None) -> dict:
    """Recalcula los pesos con los huesos actuales (tras moverlos en el editor). Con `carpeta` (donde está la
    textura) normaliza por el grosor de cada hueso, igual que al crear el rig. En rigs por piezas rehace las piezas."""
    if carpeta and _usa_piezas(rig, metodo):
        return rehacer_piezas(rig, carpeta)
    V = np.array(rig["malla"]["vertices"], float).reshape(-1, 2)
    T = np.array(rig["malla"]["triangulos"], int).reshape(-1, 3)
    paso = float(np.median(np.linalg.norm(V[T[:, 0]] - V[T[:, 1]], axis=1))) if len(T) else 10.0
    m = _mascara_de(carpeta, rig)
    rad = pesos.radios(m, rig["huesos"]) if m is not None and rig.get("tipo") != "objeto" else None
    idx, val = pesos.calcular(V, T, rig["huesos"], paso, metodo=metodo, radio=rad,
                              nitidez=NITIDEZ if rig.get("tipo") != "objeto" else 1.0)
    k = idx.shape[1]
    if k < 4:
        idx = np.hstack([idx, np.zeros((len(idx), 4 - k), int)])
        val = np.hstack([val, np.zeros((len(val), 4 - k))])
    rig["pesos"] = {"k": 4, "indices": [int(v) for v in idx.ravel()], "valores": [float(v) for v in val.ravel()],
                    "metodo": metodo}
    return rig


def original_de(rig: dict, carpeta: str) -> np.ndarray:
    """Imagen limpia del personaje (original.png en rigs por piezas; si no, la textura)."""
    f = os.path.join(carpeta, "original.png")
    if not os.path.isfile(f):
        f = os.path.join(carpeta, rig.get("textura", "textura.png"))
    return np.array(Image.open(f).convert("RGBA"))


def rehacer_piezas(rig: dict, carpeta: str) -> dict:
    """Rehace malla/pesos/atlas por piezas y guarda el atlas con un nombre nuevo (textura_<n>.png) para no pisar la
    textura del rig guardado hasta que el usuario guarde. Devuelve el rig (sin guardar el rig.json)."""
    orig = original_de(rig, carpeta)
    if not os.path.isfile(os.path.join(carpeta, "original.png")):
        Image.fromarray(orig).save(os.path.join(carpeta, "original.png"), optimize=True)
    rig, atlas = aplicar_piezas(rig, orig)
    rig.pop("_original", None)
    nombre = "textura_" + _dt.datetime.now().strftime("%H%M%S%f")[:10] + ".png"
    Image.fromarray(atlas).save(os.path.join(carpeta, nombre), optimize=True)
    rig["textura"] = nombre
    return rig


def limpiar_texturas(rig: dict, carpeta: str) -> None:
    """Borra atlas temporales que el rig guardado ya no usa."""
    for f in os.listdir(carpeta):
        if re.fullmatch(r"textura_[0-9]+[.]png", f) and f != rig.get("textura"):
            try:
                os.remove(os.path.join(carpeta, f))
            except OSError:
                pass


def _usa_piezas(rig: dict, metodo: str) -> bool:
    return metodo == "piezas" or (rig.get("pesos", {}).get("metodo") == "piezas" and metodo in ("calor", "auto"))


def remallar(rig: dict, carpeta: str, metodo: str = "calor") -> dict:
    """Rehace la malla desde el alfa de la textura (tras agregar huesos que salen de la malla) y los pesos."""
    if _usa_piezas(rig, metodo):
        return rehacer_piezas(rig, carpeta)
    tex = np.array(Image.open(os.path.join(carpeta, rig.get("textura", "textura.png"))).convert("RGBA"))
    M, _ = piezas._triangular_cubriendo(tex[..., 3] > 0, rig["huesos"], None)
    rig["malla"] = {"vertices": _redondear(M["vertices"]), "triangulos": [int(v) for v in M["triangulos"].ravel()]}
    rig = recalcular_pesos(rig, metodo, carpeta)
    if rig.get("tipo") in ("humanoide", "cuadrupedo"):
        idx = np.array(rig["pesos"]["indices"]).reshape(-1, 4)
        val = np.array(rig["pesos"]["valores"]).reshape(-1, 4)
        V2, T2, idx, val, _ = cortes.cortar(M["vertices"], M["triangulos"], idx, val, rig["huesos"])
        rig["malla"] = {"vertices": _redondear(V2), "triangulos": [int(v) for v in T2.ravel()]}
        rig["pesos"].update(indices=[int(v) for v in idx.ravel()], valores=[float(v) for v in val.ravel()])
    return rig


def es_viejo(rig: dict) -> bool:
    """Rig de personaje hecho antes del método por piezas (malla única con pesos por calor)."""
    return rig.get("tipo") in ("humanoide", "cuadrupedo") and rig.get("pesos", {}).get("metodo") != "piezas"


def regenerar(carpeta: str) -> dict:
    """Rehace un rig con la versión nueva (pose, esqueleto, piezas, calidad). Si la imagen de origen existe se
    parte de ella; si no, de la textura con los huesos actuales. Respaldo: rig.v1.json y textura.v1.png."""
    import shutil
    ruta = os.path.join(carpeta, "rig.json")
    with open(ruta, encoding="utf-8") as fh:
        viejo = json.load(fh)
    for a, b in (("rig.json", "rig.v1.json"), (viejo.get("textura", "textura.png"), "textura.v1.png")):
        if os.path.isfile(os.path.join(carpeta, a)) and not os.path.isfile(os.path.join(carpeta, b)):
            shutil.copy(os.path.join(carpeta, a), os.path.join(carpeta, b))
    fuente = (viejo.get("fuente") or {}).get("archivo")
    if fuente and os.path.isfile(fuente):
        f = viejo["fuente"]
        rig, tex = armar(mascara.cargar_rgba(fuente), tipo=viejo.get("tipo", "auto"),
                         cuadro=f.get("cuadro") if (f.get("cuadros") or 1) > 1 else None)
        for k in ("id", "nombre", "creado"):
            if k in viejo:
                rig[k] = viejo[k]
        rig["fuente"]["archivo"] = fuente
        original = rig.get("_original")
        guardar(rig, tex, carpeta)
    else:
        orig = np.array(Image.open(os.path.join(carpeta, "textura.v1.png")).convert("RGBA"))
        rig = dict(viejo)
        for k in ("estilo", "vista", "calidad", "amplitud_segura"):
            rig.pop(k, None)
        rig, tex = aplicar_piezas(rig, orig)
        rig["textura"] = "textura.png"
        original = rig.get("_original")
        guardar(rig, tex, carpeta)
    limpiar_texturas(rig, carpeta)
    if original is not None:
        vista_previa(rig, original).convert("RGB").save(os.path.join(carpeta, "vista.png"))
    rig["regenerado"] = _dt.datetime.now().isoformat(timespec="seconds")
    rig.pop("_original", None)
    guardar(rig, None, carpeta)
    return rig
