# -*- coding: utf-8 -*-
"""Biblioteca semilla del Taller (paquete S3): los elementos `de.*` que vienen con la app, listos para usar en un plan
y que además son los EJEMPLOS con los que aprende la IA cuando crea algo nuevo (por eso marcan la vara de calidad).

Viven en `assets/plugins/de.<id>/1.0.0/` (formato `defx/2`): GLSL (luz, glitch, movimiento, fondo), gráficos HTML
(títulos, karaoke, partículas, logo, teléfono, notificación, contador), sonidos (recetas de `musica_original`) y piezas
(recetas que combinan). Más el LUT `assets/luts/promos_epicas.cube`. Catálogo en docs/biblioteca-semilla.md.

    from videostudio import semilla
    semilla.ids()                       # ['de.fuga_luz', 'de.bloom', ...]  (28)
    semilla.carpeta("de.texto_slam")    # ...\\assets\\plugins\\de.texto_slam\\1.0.0
    r = semilla.verificar_todo(["de.flash"], W=540, H=960)
    r["elementos"]["de.flash"]["puntaje"], r["resumen"]

`verificar_todo` valida (`taller.validar`), prueba (`taller.probar`, sobre una COPIA de la carpeta para no ensuciar
el repo) y critica (`critico.revisar_elemento`) cada elemento; si el Taller o el crítico no están instalados, lo marca
como omitido en vez de fallar.
"""
from __future__ import annotations

import json
import os
import shutil
import time

RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PLUGINS = os.path.join(RAIZ, "assets", "plugins")
VERSION = "1.0.0"
PUNTAJE_MIN = 7.5

# ids fijos del contrato (§4.6), agrupados por tipo
GLSL = ("de.fuga_luz", "de.bloom", "de.grano_pelicula", "de.flash", "de.whip_direccional", "de.zoom_blur",
        "de.glitch_rgb", "de.fondo_rayos")
HTML = ("de.texto_slam", "de.texto_pop", "de.karaoke_pop", "de.titulo_pregunta", "de.confeti", "de.destellos",
        "de.monedas", "de.lineas_velocidad", "de.logo_aterriza", "de.telefono", "de.notificacion", "de.contador")
SONIDOS = ("de.sfx_whoosh", "de.sfx_golpe", "de.sfx_monedas", "de.sfx_brillo", "de.sfx_pop")
PIEZAS = ("de.pieza_sticker", "de.pieza_golpe_titulo", "de.pieza_logo_final")
IDS = GLSL + HTML + SONIDOS + PIEZAS


def ids() -> list[str]:
    """Ids de la biblioteca semilla (los 28 del contrato, en orden: GLSL, HTML, sonidos, piezas)."""
    return list(IDS)


def carpeta(id_: str) -> str:
    """Carpeta instalada de un elemento semilla (`assets/plugins/<id>/1.0.0`)."""
    return os.path.join(PLUGINS, id_.split("@")[0], VERSION)


def ref(id_: str) -> str:
    return f"{id_.split('@')[0]}@{VERSION}"


def manifest(id_: str) -> dict:
    with open(os.path.join(carpeta(id_), "manifest.json"), encoding="utf-8") as fh:
        return json.load(fh)


def ruta_lut() -> str:
    """LUT de color del look de los videos de referencia (blancos cálidos, curva S, vibrancia), 33³, para `cuadro.look.lut`."""
    return os.path.join(RAIZ, "assets", "luts", "promos_epicas.cube")


def catalogo() -> list[dict]:
    """Resumen de cada elemento (para docs, el panel o el prompt): id, ref, tipo, motor, nombre, descripción,
    plano, miniatura, preview, costo y crítica."""
    out = []
    for i in IDS:
        try:
            m = manifest(i)
        except (OSError, ValueError):
            out.append({"id": i, "ref": ref(i), "falta": True})
            continue
        c = carpeta(i)
        out.append({"id": i, "ref": ref(i), "tipo": m.get("tipo"), "motor": m.get("motor"), "nombre": m.get("nombre"),
                    "descripcion": m.get("descripcion"), "plano": m.get("plano"),
                    "miniatura": os.path.join(c, "miniatura.png"), "preview": os.path.join(c, "preview.mp4"),
                    "costo": (m.get("costo") or {}).get("ms_cuadro_1080x1920"),
                    "critica": (m.get("critica") or {}).get("puntaje"),
                    "parametros": [p.get("id") for p in m.get("parametros", []) if isinstance(p, dict)]})
    return out


# ---------------------------------------------------------------------------------------------- verificación
def _cache_dir() -> str:
    base = os.environ.get("DEVEYES_CACHE") or os.path.join(RAIZ, ".cache", "render")
    d = os.path.join(base, "semilla_verificar")
    os.makedirs(d, exist_ok=True)
    return d


def _copia(id_: str) -> str:
    """Copia la carpeta del elemento a la caché (probar escribe _prueba/ y tira.jpg: el repo no se ensucia)."""
    dst = os.path.join(_cache_dir(), id_)
    shutil.rmtree(dst, ignore_errors=True)
    shutil.copytree(carpeta(id_), dst, ignore=shutil.ignore_patterns("preview.mp4", "_prueba", "tira*.jpg"))
    return dst


def _costo_corregido(m: dict, medidas: dict) -> dict:
    """Costo que se le da al crítico (las medidas originales quedan con sufijo `_prueba`):
    - GLSL: `taller.probar` mide con la tubería por cuadro (subir/bajar 1080×1920 por tubería + las medidas en el mismo
      bucle) y le salen decenas de ms aun con un shader identidad. El manifest trae el costo medido por S3 como pasadas
      de GPU repetidas en un solo libplacebo, (T9 − T1)/(8·n).
    - HTML: `taller.probar` usa el tiempo de pared del render entero (con el arranque del navegador) entre los cuadros.
      El manifest trae el `ms_cuadro_p50` que mide la página del motor de escenas a 1080×1920 con supermuestreo 2 (la
      misma política p50 de `taller.prueba.problemas_de`)."""
    c = (m.get("costo") or {}).get("ms_cuadro_1080x1920")
    if m.get("motor") not in ("glsl", "html") or not isinstance(c, (int, float)):
        return medidas
    med = dict(medidas)
    for k in ("ms_cuadro_p50", "ms_cuadro_p95", "ms_extra_vs_identidad"):
        if k in med:
            med[k + "_prueba"] = med[k]
    if m.get("motor") == "html":           # el p95 real (cuadros con 6-8 subcuadros de desenfoque) queda aparte
        med["ms_cuadro_p95_real"] = (m.get("costo") or {}).get("ms_cuadro_p95")
    med["ms_cuadro_p95"] = c
    med["ms_cuadro_p50"] = c
    med["ms_cuadro_1080x1920"] = c
    if "ms_extra_vs_identidad" in med:
        med["ms_extra_vs_identidad"] = c
    med["costo_fuente"] = "manifest (pasadas GPU, S3)" if m.get("motor") == "glsl" else "manifest (p50 de la página, S1)"
    return med


def halo_local(capa: str, W: int, H: int, cada: int = 3, max_n: int = 90) -> float | None:
    """% de píxeles de borde (0.05 < a < 0.5) PEGADOS a lo opaco (vecinos de 1 px) que son mucho más oscuros que lo
    opaco de AL LADO (< 0.5×). Detecta el error real (color premultiplicado guardado como recto: borde oscuro junto a algo
    claro) sin castigar un contorno oscuro a propósito ni una sombra suave (el estilo del usuario: contorno grueso +
    sombra). None si no se pudo leer la capa."""
    import subprocess
    import numpy as np
    import cv2
    try:
        from videostudio.engine.ffmpeg import FFMPEG
        r = subprocess.run([FFMPEG, "-v", "error", "-i", capa, "-frames:v", str(max_n), "-f", "rawvideo", "-pix_fmt",
                            "rgba", "-"], capture_output=True, check=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.CalledProcessError):
        return None
    tam = W * H * 4
    n = len(r.stdout) // tam
    if n == 0:
        return None
    vals = []
    for i in range(0, n, cada):
        c = np.frombuffer(r.stdout, np.uint8, count=tam, offset=i * tam).reshape(H, W, 4)
        a = c[..., 3].astype(np.float32) / 255.0
        lum = (0.2126 * c[..., 0] + 0.7152 * c[..., 1] + 0.0722 * c[..., 2]).astype(np.float32)
        opaco = (a > 0.95).astype(np.float32)
        if opaco.sum() < 50:
            continue
        k = (3, 3)
        vecino = cv2.blur(opaco, k)
        lum_vec = cv2.blur(lum * opaco, k) / np.maximum(vecino, 1e-6)
        # solo la orilla EXTERIOR (a ≤ 3 px hay transparencia): dentro de una sombra suave el borde se mezcla con ella
        cerca_vacio = cv2.erode(a, np.ones((7, 7), np.uint8)) < 0.03
        borde = (a > 0.15) & (a < 0.5) & (vecino > 0.02) & cerca_vacio
        if borde.sum() < 50:
            continue
        le, lv, ab = lum[borde], lum_vec[borde], a[borde]
        # firma del error: el color «recto» del borde es el de al lado multiplicado por su alfa (premultiplicado
        # guardado como recto). Una sombra negra o un contorno oscuro tienen su propio color: no la cumplen.
        error = (le < 0.5 * lv) & (np.abs(le - ab * lv) < 0.2 * lv)
        vals.append(float(error.mean() * 100))
    return round(float(np.mean(vals)), 3) if vals else 0.0


def verificar(id_: str, *, W: int = 540, H: int = 960, dur: float = 2.0, llamar=None,
              escribir_critica: bool = False) -> dict:
    """Valida, prueba y critica UN elemento semilla. → {id, valido, errores, medidas, problemas, puntaje, decision,
    criterios, tira, segundos, omitido?}."""
    t0 = time.perf_counter()
    r = {"id": id_, "valido": False, "errores": [], "medidas": {}, "problemas": [], "puntaje": None,
         "decision": None, "criterios": {}, "tira": None}
    try:
        m = manifest(id_)
    except (OSError, ValueError) as e:
        r["errores"] = [f"manifest ilegible: {e}"]
        return r
    try:
        from videostudio import taller
    except ImportError:
        taller = None
    if taller is None:
        from videostudio.plugins.manifest import validar_manifest
        r["errores"] = validar_manifest(m)
        r["valido"] = not r["errores"]
        r["omitido"] = "Taller no instalado: solo se validó el manifest"
        return r
    copia = _copia(id_)
    r["errores"] = list(taller.validar(copia))
    r["valido"] = not r["errores"]
    if not r["valido"]:
        r["segundos"] = round(time.perf_counter() - t0, 1)
        return r
    prueba = taller.probar(copia, dur=dur, W=W, H=H)
    r["errores"] = list(prueba.get("errores") or [])
    med = _costo_corregido(m, prueba.get("medidas") or {})
    capa = os.path.join(copia, "_prueba", "capa", "capa.mkv")
    if m.get("motor") == "html" and os.path.isfile(capa):
        hl = halo_local(capa, W, H)
        if hl is not None:
            med["halo_pct_prueba"], med["halo_prueba"] = med.get("halo_pct"), med.get("halo")
            med["halo_pct"] = hl
            med["halo"] = None if hl < 5 else med.get("halo")
            med["halo_fuente"] = "halo_local (borde contra lo opaco de al lado, S3)"
    r["medidas"] = med
    problemas = list(prueba.get("problemas") or [])
    try:                                         # los problemas medibles se recalculan con las medidas corregidas
        from videostudio.taller.prueba import problemas_de
        problemas = problemas_de(m.get("tipo"), med, m)
    except ImportError:
        pass
    r["problemas"] = problemas
    r["tira"] = prueba.get("tira")
    prueba = {**prueba, "medidas": r["medidas"]}
    try:
        from videostudio import critico
        cr = critico.revisar_elemento(copia, prueba, llamar=llamar)
    except ImportError:
        cr = None
    if cr is None:
        cr = taller.puntaje_tecnico(prueba) if hasattr(taller, "puntaje_tecnico") else {}
        r["omitido"] = "crítico no instalado: puntaje técnico por medidas"
    r["puntaje"] = cr.get("puntaje")
    r["decision"] = cr.get("decision")
    r["criterios"] = {k: (v.get("puntaje") if isinstance(v, dict) else v) for k, v in (cr.get("criterios") or {}).items()}
    r["problemas"] += [p for p in cr.get("problemas") or [] if p not in r["problemas"]]
    r["visual"] = cr.get("visual")
    r["segundos"] = round(time.perf_counter() - t0, 1)
    if escribir_critica and isinstance(r["puntaje"], (int, float)):
        _escribir_critica(id_, r["puntaje"])
    return r


def _escribir_critica(id_: str, puntaje: float) -> None:
    """`critica` es un campo volátil del manifest (no cambia la huella): se puede actualizar sin subir versión."""
    mp = os.path.join(carpeta(id_), "manifest.json")
    m = manifest(id_)
    m["critica"] = {"puntaje": round(float(puntaje), 2), "ronda": 1, "fecha": time.strftime("%Y-%m-%d")}
    tmp = mp + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(m, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(tmp, mp)


def verificar_todo(lista=None, *, W: int = 540, H: int = 960, dur: float = 2.0, llamar=None,
                   escribir_critica: bool = False, progreso=None) -> dict:
    """Valida, prueba y critica cada elemento semilla (todos o `lista`). → {"elementos": {id: verificar(id)},
    "resumen": {n, validos, aprobados (puntaje ≥ 7.5 sin graves), puntaje_min, puntaje_medio, faltan}}.
    Tolerante a stubs: si el Taller o el crítico faltan, cada elemento queda con `omitido`."""
    elegidos = list(lista) if lista else ids()
    out = {}
    for k, i in enumerate(elegidos):
        if progreso:
            progreso(k, len(elegidos), i)
        try:
            out[i] = verificar(i, W=W, H=H, dur=dur, llamar=llamar, escribir_critica=escribir_critica)
        except Exception as e:  # noqa: BLE001  (un elemento roto no detiene la verificación del resto)
            out[i] = {"id": i, "valido": False, "errores": [f"la verificación falló: {e}"], "puntaje": None}
    pts = [r["puntaje"] for r in out.values() if isinstance(r.get("puntaje"), (int, float))]
    aprobados = [i for i, r in out.items() if isinstance(r.get("puntaje"), (int, float)) and r["puntaje"] >= PUNTAJE_MIN
                 and not any(p.get("gravedad") == "grave" for p in r.get("problemas") or [])]
    return {"elementos": out, "resumen": {
        "n": len(out), "validos": sum(1 for r in out.values() if r.get("valido")), "aprobados": len(aprobados),
        "puntaje_min": min(pts) if pts else None, "puntaje_medio": round(sum(pts) / len(pts), 2) if pts else None,
        "faltan": [i for i in elegidos if i not in aprobados]}}


__all__ = ["IDS", "GLSL", "HTML", "SONIDOS", "PIEZAS", "ids", "carpeta", "ref", "manifest", "ruta_lut", "catalogo",
           "verificar", "verificar_todo"]
