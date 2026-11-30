# -*- coding: utf-8 -*-
"""Trabajador de un tramo de toma por cuadro: compone los cuadros [k·T, (k+1)·T) y los codifica a `tramo_<k>.mp4`.

    python -m videostudio.cuadro.trabajador <carpeta>/tarea.json 3        # tramo 3
    python -m videostudio.cuadro.trabajador <carpeta>/tarea.json 0 1 2    # varios tramos seguidos, mismo proceso

Lo lanza `toma.TomaCuadro.render` con `engine.procesos.popen` (cancelable: «Cancelar» mata este proceso y sus ffmpeg).
Un tramo terminado se publica de forma atómica (`.tmp` + `os.replace`); si falla, deja `tramo_<k>.error.json` con el
número de cuadro y el error, y sale con código 2. `DEVEYES_CUADRO_CPU=1` fuerza libx264 (reintento sin NVENC).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import traceback

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def ruta_tramo(carpeta: str, k: int) -> str:
    return os.path.join(carpeta, f"tramo_{k:04d}.mp4")


def rango_tramo(tarea: dict, k: int) -> tuple[int, int]:
    T = int(tarea["tramo"])
    return k * T, min(int(tarea["n_cuadros"]), (k + 1) * T)


def args_codificar(tarea: dict, salida: str, cpu: bool = False) -> list:
    from videostudio.engine.ffmpeg import FFMPEG, a_cpu
    venc = list(tarea["venc"])
    if cpu:
        venc = a_cpu(venc)
    W, H, fps = int(tarea["W"]), int(tarea["H"]), int(tarea["fps"])
    return [FFMPEG, "-hide_banner", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
            "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
            "-vf", "scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_int,format=yuv420p,"
                   "setparams=range=tv:colorspace=bt709:color_primaries=bt709:color_trc=bt709",
            "-an"] + venc + ["-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709",
                             "-color_trc", "bt709", "-r", str(fps), salida]


def componer_tramo(tarea: dict, k: int, salida: str, *, cpu: bool = False, progreso=None, comp=None,
                   dec=None) -> dict:
    """Compone y codifica el tramo k. → {"cuadros", "s", "cps"}. Lanza RuntimeError con el número de cuadro.
    `comp`/`dec`: compositor y decodificador ya abiertos (tramos contiguos del mismo proceso: el decodificador sigue
    leyendo en orden, sin volver a saltar; da los mismos bytes que abrir uno nuevo con -ss)."""
    import cv2
    from videostudio.engine import procesos
    from .compositor import Compositor, Decodificador
    try:
        cv2.setNumThreads(int(os.environ.get("DEVEYES_CUADRO_HILOS_CV") or 2))
    except Exception:  # noqa: BLE001
        pass
    n0, n1 = rango_tramo(tarea, k)
    propios = comp is None
    if propios:
        comp = Compositor(tarea)
        dec = Decodificador(tarea["fuente"], comp.k_fuente(n0))
    tmp = salida + f".tmp{os.getpid()}.mp4"
    enc = procesos.popen(args_codificar(tarea, tmp, cpu), stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                         stderr=subprocess.PIPE, creationflags=_NO_WINDOW)
    t0 = time.perf_counter()
    n = n0
    err_enc = b""
    try:
        for n in range(n0, n1):
            img = comp.cuadro(n, dec)
            enc.stdin.write(img.tobytes())
            if progreso:
                progreso(n - n0 + 1, n1 - n0)
        enc.stdin.close()
        err_enc = enc.stderr.read() or b""
        rc = enc.wait()
        if rc != 0:
            raise RuntimeError(f"el codificador falló (código {rc}): {err_enc.decode('utf-8', 'replace')[-400:]}")
    except Exception as e:  # noqa: BLE001
        try:
            enc.kill()
        except Exception:  # noqa: BLE001
            pass
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
        raise RuntimeError(f"cuadro {n} de la toma (tramo {k}): {e}") from e
    finally:
        if propios:
            dec.cerrar()
            comp.cerrar()
        procesos.quitar(enc)
    os.replace(tmp, salida)
    s = time.perf_counter() - t0
    return {"cuadros": n1 - n0, "s": round(s, 3), "cps": round((n1 - n0) / max(s, 1e-6), 2),
            "avisos": comp.avisos[:20]}


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print(__doc__)
        return 1
    ruta = argv[0]
    with open(ruta, encoding="utf-8") as fh:
        tarea = json.load(fh)
    carpeta = os.path.dirname(os.path.abspath(ruta))
    ks = [int(x) for x in argv[1:]] or [0]
    cpu = os.environ.get("DEVEYES_CUADRO_CPU") == "1"
    ks = [k for k in ks if not os.path.exists(ruta_tramo(carpeta, k))]
    if not ks:
        return 0
    import cv2
    from .compositor import Compositor, Decodificador
    try:
        cv2.setNumThreads(int(os.environ.get("DEVEYES_CUADRO_HILOS_CV") or 2))
    except Exception:  # noqa: BLE001
        pass
    comp = Compositor(tarea)
    dec = Decodificador(tarea["fuente"], comp.k_fuente(rango_tramo(tarea, ks[0])[0]))
    try:
        return _correr_tramos(tarea, ks, carpeta, cpu, comp, dec)
    finally:
        dec.cerrar()
        comp.cerrar()


def _correr_tramos(tarea, ks, carpeta, cpu, comp, dec) -> int:
    for k in ks:
        out = ruta_tramo(carpeta, k)
        if os.path.exists(out):
            continue
        try:
            info = componer_tramo(tarea, k, out, cpu=cpu, comp=comp, dec=dec)
            with open(out + ".json", "w", encoding="utf-8") as fh:
                json.dump(info, fh, ensure_ascii=False)
        except BaseException as e:  # noqa: BLE001
            err = {"tramo": k, "error": str(e)[-1500:], "traza": traceback.format_exc()[-3000:]}
            try:
                with open(os.path.join(carpeta, f"tramo_{k:04d}.error.json"), "w", encoding="utf-8") as fh:
                    json.dump(err, fh, ensure_ascii=False, indent=1)
            except OSError:
                pass
            print(err["error"], file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
