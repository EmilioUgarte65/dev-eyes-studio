# -*- coding: utf-8 -*-
"""Proceso hijo del sandbox de Python del Taller. NO importa nada de videostudio: corre con `python -I -B` en un
proceso aparte (Job Object con tope de memoria y de procesos, entorno mínimo, cwd vacío). Protocolo binario por
stdin/stdout:

    mensaje = b"DEYE" + uint32 (largo del JSON) + JSON utf-8 [+ bytes crudos del cuadro, largo en JSON["n"]]
    padre -> hijo: {"tipo": "init", "codigo": "...", "W", "H"} y luego {"tipo": "cuadro", "t", "p", "ctx", "h",
                   "w", "n"} + RGB uint8 h*w*3
    hijo -> padre: {"ok": true, "h", "w", "n"} + RGB uint8, o {"ok": false, "error": "..."}

Antes de ejecutar código ajeno: importa numpy/cv2/math, compila el código, instala un audit hook que bloquea
archivos, red, procesos, ctypes, importaciones nuevas, exec/compile ajenos e introspección de marcos, y deja
builtins mínimos. El módulo del filtro se vuelve a ejecutar en cada cuadro (globals nuevos): el filtro no puede
guardar estado entre cuadros (por tramos == de una vez).

    python -I -B _hijo_py.py <carpeta site-packages> ...
"""
import sys


def main() -> int:
    for p in sys.argv[1:]:
        if p not in sys.path:
            sys.path.append(p)
    import json
    import math
    import struct
    entrada = sys.stdin.buffer
    salida = sys.stdout.buffer
    sys.stdout = sys.stderr                     # nada más puede escribir en el canal binario
    import numpy as np
    import numpy.fft  # noqa: F401
    import numpy.linalg  # noqa: F401
    import numpy.random  # noqa: F401
    import cv2
    try:
        cv2.setNumThreads(2)
    except Exception:  # noqa: BLE001
        pass
    # calentar: numpy/cv2 cargan submódulos la primera vez que se usan (después del audit hook ya no podrían)
    _a = np.zeros((4, 4, 3), np.uint8)
    _f = _a.astype(np.float32)
    for _x in (_f.mean(axis=2), _f.std(), _f.var(), _f.sum(), _f.max(), _f.min(), np.median(_f), np.percentile(_f, 50),
               np.clip(_f, 0, 1), np.linalg.norm(_f), np.fft.fft2(_f[..., 0]), np.random.default_rng(1).random(2),
               np.histogram(_f, 4), np.unique(_a), np.interp(0.5, [0, 1], [0, 1]), np.sort(_f, axis=0),
               cv2.GaussianBlur(_a, (3, 3), 0), cv2.resize(_a, (2, 2)), cv2.cvtColor(_a, cv2.COLOR_RGB2HSV),
               cv2.addWeighted(_a, 0.5, _a, 0.5, 0), cv2.warpAffine(_a, np.eye(2, 3, dtype=np.float32), (4, 4))):
        pass
    del _a, _f, _x

    def leer_exacto(n):
        partes, falta = [], n
        while falta > 0:
            b = entrada.read(falta)
            if not b:
                raise EOFError("el padre cerró el canal")
            partes.append(b)
            falta -= len(b)
        return b"".join(partes)

    def leer():
        cab = leer_exacto(8)
        if cab[:4] != b"DEYE":
            raise ValueError("protocolo inválido")
        (n,) = struct.unpack("<I", cab[4:])
        if n > 4 * 1024 * 1024:
            raise ValueError("mensaje demasiado grande")
        d = json.loads(leer_exacto(n).decode("utf-8"))
        crudo = leer_exacto(int(d["n"])) if d.get("n") else b""
        return d, crudo

    def escribir(d, crudo=b""):
        if crudo:
            d["n"] = len(crudo)
        j = json.dumps(d, ensure_ascii=False).encode("utf-8")
        salida.write(b"DEYE" + struct.pack("<I", len(j)) + j)
        if crudo:
            salida.write(crudo)
        salida.flush()

    init, _ = leer()
    W, H = int(init["W"]), int(init["H"])
    # memoria compartida (la crea el padre): se mapea ANTES del audit hook; luego por la tubería solo van cabeceras
    mm_in = mm_out = None
    tam = int(init.get("tam") or 0)
    if init.get("shm_in") and init.get("shm_out") and tam > 0:
        import mmap
        mm_in = mmap.mmap(-1, tam, tagname=str(init["shm_in"]))
        mm_out = mmap.mmap(-1, tam, tagname=str(init["shm_out"]))
    try:
        codigo = compile(init["codigo"], "filtro.py", "exec")
    except SyntaxError as e:
        escribir({"ok": False, "error": f"error de sintaxis en la línea {e.lineno}: {e.msg}"})
        return 2
    modulos = {"numpy": np, "cv2": cv2, "math": math}

    import builtins as _b
    _import_real = _b.__import__

    def importar(nombre, globals=None, locals=None, fromlist=(), level=0):
        if not level and nombre in modulos and not fromlist:
            return modulos[nombre]
        # numpy/cv2 (código C) importan sus submódulos con el __import__ del marco que los llama (el del filtro):
        # solo pasa lo YA cargado de numpy/cv2/math; el AST impide que el filtro importe otra cosa y el audit hook
        # bloquea cargar cualquier módulo nuevo.
        if not level and nombre in sys.modules and nombre.split(".")[0] in ("numpy", "cv2", "math"):
            return _import_real(nombre, globals, locals, fromlist, level)
        raise ImportError(f"sandbox: solo se puede importar numpy, cv2 y math (no '{nombre}')")

    seguros = {k: getattr(_b, k) for k in ("abs", "min", "max", "round", "int", "float", "bool", "len", "range",
                                           "sum", "pow", "divmod", "list", "tuple", "dict", "str", "zip",
                                           "enumerate", "isinstance", "any", "all", "sorted", "reversed",
                                           "ValueError", "Exception")}
    seguros["__import__"] = importar
    seguros["True"], seguros["False"], seguros["None"] = True, False, None
    cargados = set(sys.modules)
    BLOQUEO_EXACTO = {"open", "compile", "sys._getframe", "sys._current_frames", "sys.settrace", "sys.setprofile",
                      "builtins.input", "builtins.breakpoint", "code.__new__", "function.__new__",
                      "object.__getattr__", "object.__setattr__", "object.__delattr__", "gc.get_objects",
                      "gc.get_referrers", "gc.get_referents", "pickle.find_class", "marshal.loads", "marshal.load",
                      "mmap.__new__", "sys.unraisablehook", "sys.excepthook", "cpython.run_command",
                      "cpython.run_file", "cpython.run_module", "cpython.run_startup", "cpython.remote_debugger_script"}
    BLOQUEO_PREFIJO = ("os.", "shutil.", "socket.", "subprocess.", "ctypes.", "winreg.", "_winapi.", "msvcrt.",
                       "urllib.", "http.", "ftplib.", "smtplib.", "poplib.", "imaplib.", "nntplib.", "telnetlib.",
                       "webbrowser.", "sqlite3.", "glob.", "tempfile.", "_posixsubprocess.", "signal.",
                       "sys.remote_exec", "resource.", "syslog.", "fcntl.", "pty.")
    mio = {"codigo": codigo, "interno": False}

    def hook(evento, args):
        if mio["interno"] and evento == "object.__getattr__":      # solo el manejador de errores de este archivo
            return
        if evento == "exec":
            if args and args[0] is mio["codigo"]:
                return
            raise RuntimeError("sandbox: exec no permitido")
        if evento == "import":
            if args and args[0] not in cargados:
                raise RuntimeError(f"sandbox: importar '{args[0]}' no está permitido")
            return
        if evento in BLOQUEO_EXACTO or evento.startswith(BLOQUEO_PREFIJO):
            raise RuntimeError(f"sandbox: '{evento}' no está permitido")

    sys.addaudithook(hook)
    sys.setrecursionlimit(400)
    escribir({"ok": True, "listo": True})
    while True:
        try:
            d, crudo = leer()
        except EOFError:
            return 0
        if d.get("tipo") == "fin":
            return 0
        try:
            h, w = int(d["h"]), int(d["w"])
            usa_shm = bool(d.get("shm")) and mm_in is not None and h * w * 3 <= tam
            if usa_shm:          # vista escribible del búfer de entrada (el padre lo reescribe en cada cuadro)
                img = np.frombuffer(mm_in, dtype=np.uint8, count=h * w * 3).reshape(h, w, 3)
            else:
                img = np.frombuffer(crudo, dtype=np.uint8).reshape(h, w, 3).copy()
            g = {"__builtins__": seguros, "__name__": "filtro_deveyes"}
            exec(codigo, g)
            fn = g.get("filtro")
            if not callable(fn):
                raise ValueError("el código no define filtro(img, t, p, ctx)")
            out = fn(img, float(d["t"]), dict(d.get("p") or {}), dict(d.get("ctx") or {}))
            if not isinstance(out, np.ndarray):
                raise ValueError(f"filtro debe devolver un arreglo numpy (devolvió {type(out).__name__})")
            if out.dtype != np.uint8:
                if out.dtype.kind == "f" and not np.isfinite(out).all():
                    raise ValueError("filtro devolvió NaN/Inf: limpia con np.nan_to_num y np.clip")
                raise ValueError(f"filtro debe devolver uint8 (devolvió {out.dtype}): usa "
                                 "np.clip(x, 0, 255).astype(np.uint8)")
            if out.shape != (h, w, 3):
                raise ValueError(f"filtro debe devolver {h}x{w}x3 (devolvió {'x'.join(map(str, out.shape))})")
            if usa_shm:
                np.frombuffer(mm_out, dtype=np.uint8, count=h * w * 3).reshape(h, w, 3)[...] = out
                escribir({"ok": True, "h": h, "w": w, "shm": True})
            else:
                escribir({"ok": True, "h": h, "w": w}, np.ascontiguousarray(out).tobytes())
        except MemoryError:
            escribir({"ok": False, "error": "MemoryError: el filtro pidió más memoria de la permitida (1.5 GB)"})
            return 3
        except RecursionError:
            escribir({"ok": False, "error": "RecursionError: recursión demasiado profunda"})
        except Exception as e:  # noqa: BLE001  (el error del código ajeno se devuelve al padre como texto)
            linea = ""
            mio["interno"] = True
            try:
                tb = e.__traceback__
                while tb is not None:
                    if tb.tb_frame.f_code.co_filename == "filtro.py":
                        linea = f" (línea {tb.tb_lineno})"
                    tb = tb.tb_next
            except Exception:  # noqa: BLE001  (sin número de línea si la introspección falla)
                linea = ""
            finally:
                mio["interno"] = False
            escribir({"ok": False, "error": f"{type(e).__name__}: {str(e)[:400]}{linea}"})


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (BrokenPipeError, EOFError):
        raise SystemExit(0)
