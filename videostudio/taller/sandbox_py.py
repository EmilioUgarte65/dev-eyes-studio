# -*- coding: utf-8 -*-
"""Sandbox de los filtros Python del Taller (`filtro_py`): `def filtro(img, t, p, ctx) -> img` (uint8 RGB H×W×3).

Dos candados independientes (§4.4 del contrato):
  1. `validar(codigo)`: lista BLANCA de AST. Solo `import numpy as np`, `import cv2`, `import math`; sin nombres ni
     atributos que empiecen con `_`; sin eval/exec/compile/open/getattr/setattr/globals/locals/vars/__import__/
     input/print; llamadas solo a funciones permitidas de np.*, cv2.* y math.* (sin load/save/fromfile/tofile/
     memmap/imread/imwrite/VideoCapture/VideoWriter/dnn/FileStorage/utils); sin while/try/with/class/global;
     `for` solo sobre range(...) con límites literales (≤ 1024 vueltas).
  2. `Ejecutor`: corre el filtro en `python -I -B` en un proceso aparte, con entorno mínimo y cwd vacío, dentro de un
     Job Object de Windows (1.5 GB, 1 proceso, se mata al cerrar), con `sys.addaudithook` que bloquea archivos, red,
     procesos y ctypes; cabeceras por stdin/stdout en binario y los píxeles por dos búferes de memoria compartida
     que el hijo mapea ANTES del audit hook (18 ms por cuadro a 1080x1920 contra 47 ms por tubería; si no se pueden
     crear, los píxeles van por la tubería); tope de 2 s por cuadro y 300 s por render.

    errs = sandbox_py.validar(codigo)                 # [] si pasa la lista blanca
    with sandbox_py.Ejecutor(carpeta, 1080, 1920) as ej:
        out = ej.cuadro(img_u8, 0.5, {"fuerza": 0.7}, ctx={"golpe": 1.0})
"""
from __future__ import annotations

import ast
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time

import numpy as np

MAX_CODIGO = 32 * 1024
MAX_NODOS = 6000
MAX_RANGE = 1024
LIMITE_CUADRO_S = 2.0
LIMITE_TOTAL_S = 300.0
MEMORIA_MB = 1536

MODULOS = {"numpy": "np", "cv2": "cv2", "math": "math"}
BUILTINS = {"abs", "min", "max", "round", "int", "float", "bool", "len", "range", "sum", "pow", "divmod", "list",
            "tuple", "dict", "str", "zip", "enumerate", "isinstance", "any", "all", "sorted", "reversed",
            "True", "False", "None"}
PROHIBIDOS = {"eval", "exec", "compile", "open", "getattr", "setattr", "delattr", "hasattr", "globals", "locals",
              "vars", "dir", "input", "print", "breakpoint", "help", "type", "object", "super", "memoryview",
              "bytearray", "bytes", "exit", "quit", "id", "classmethod", "staticmethod", "property", "iter", "next",
              "callable", "format", "repr", "ascii", "chr", "ord", "hash", "issubclass", "__import__", "__builtins__",
              "__loader__", "__spec__", "sys", "os", "subprocess", "socket", "ctypes", "builtins", "importlib"}
# funciones/atributos de numpy permitidos (np.<x>); submódulos: linalg, fft y random.default_rng(semilla)
NP_OK = set("""
array asarray asanyarray ascontiguousarray zeros ones full zeros_like ones_like full_like arange linspace logspace
meshgrid mgrid ogrid indices identity eye diag tril triu clip where select piecewise
sin cos tan arcsin arccos arctan arctan2 sinh cosh tanh exp exp2 log log2 log10 log1p expm1 sqrt cbrt square power
abs absolute fabs sign floor ceil round rint trunc fix fmod mod remainder modf minimum maximum fmin fmax hypot
deg2rad rad2deg radians degrees sum mean std var min max amin amax ptp median percentile quantile average cumsum
cumprod prod dot vdot matmul einsum outer inner cross tensordot stack vstack hstack dstack column_stack concatenate
split array_split tile repeat roll flip fliplr flipud rot90 transpose swapaxes moveaxis reshape ravel expand_dims
squeeze broadcast_to broadcast_arrays atleast_1d atleast_2d atleast_3d pad take take_along_axis put_along_axis
argmax argmin argsort sort partition argpartition unique nonzero flatnonzero count_nonzero any all isnan isinf
isfinite nan_to_num interp polyval polyfit convolve correlate digitize histogram bincount searchsorted floor_divide
true_divide divide multiply add subtract negative positive reciprocal logical_and logical_or logical_not logical_xor
bitwise_and bitwise_or bitwise_xor invert left_shift right_shift greater greater_equal less less_equal equal
not_equal allclose isclose array_equal copy copysign heaviside sinc diff gradient trapezoid ediff1d unwrap angle
real imag conj conjugate fromfunction vectorize apply_along_axis lexsort maximum_accumulate
pi e inf nan newaxis euler_gamma float16 float32 float64 uint8 uint16 uint32 int8 int16 int32 int64 bool_ intp
complex64 complex128 dtype finfo iinfo linalg fft random
""".split())
NP_SUB = {"linalg": {"norm", "inv", "solve", "det", "eig", "eigh", "svd", "pinv", "qr", "cholesky", "lstsq",
                     "matrix_power"},
          "fft": {"fft", "ifft", "fft2", "ifft2", "fftn", "ifftn", "rfft", "irfft", "rfft2", "irfft2", "fftshift",
                  "ifftshift", "fftfreq", "rfftfreq"},
          "random": {"default_rng"}}
CV2_OK = set("""
GaussianBlur blur boxFilter medianBlur bilateralFilter filter2D sepFilter2D Sobel Scharr Laplacian Canny resize
warpAffine warpPerspective remap getRotationMatrix2D getAffineTransform getPerspectiveTransform invertAffineTransform
cvtColor addWeighted add subtract multiply divide absdiff bitwise_and bitwise_or bitwise_not bitwise_xor threshold
adaptiveThreshold dilate erode morphologyEx getStructuringElement circle line arrowedLine rectangle ellipse
polylines fillPoly fillConvexPoly putText getTextSize LUT applyColorMap split merge flip rotate copyMakeBorder
pyrDown pyrUp magnitude phase cartToPolar polarToCart normalize convertScaleAbs inRange distanceTransform
drawContours findContours minMaxLoc mean meanStdDev integral warpPolar linearPolar logPolar equalizeHist createCLAHE
transform perspectiveTransform getGaussianKernel getDerivKernels stylization detailEnhance edgePreservingFilter
pencilSketch boxPoints contourArea boundingRect convexHull moments HoughLines max min pow sqrt exp log
""".split())
# métodos/atributos de objetos (arreglos, rng, CLAHE...) que NO se permiten aunque no empiecen con _
ATRIBUTOS_PROHIBIDOS = {"tofile", "dump", "dumps", "save", "savez", "load", "loads", "fromfile", "memmap", "ctypes",
                        "format", "format_map", "mro", "f_globals", "f_locals", "f_back", "f_builtins", "f_code",
                        "gi_frame", "gi_code", "cr_frame", "cr_code", "ag_frame", "tb_frame", "tb_next",
                        "func_globals", "func_code", "im_func", "im_self", "co_code", "write", "read", "open",
                        "system", "popen", "spawn", "exec", "eval", "imread", "imwrite", "VideoCapture",
                        "VideoWriter", "dnn", "FileStorage", "utils", "lib", "ctypeslib", "f2py", "testing",
                        "distutils", "seterr", "setbufsize", "set_printoptions", "show_config", "info", "source",
                        "loadtxt", "savetxt", "genfromtxt", "fromregex", "frombuffer", "fromstring", "DataSource",
                        "empty", "empty_like", "seed", "set_state", "get_state", "register", "setNumThreads",
                        "setUseOptimized", "setRNGSeed", "samples", "haarcascades", "data", "base"}
NODOS_OK = (ast.Module, ast.FunctionDef, ast.arguments, ast.arg, ast.Return, ast.Assign, ast.AugAssign, ast.Expr,
            ast.If, ast.For, ast.Break, ast.Continue, ast.Pass, ast.Name, ast.Load, ast.Store, ast.Constant,
            ast.BinOp, ast.UnaryOp, ast.BoolOp, ast.Compare, ast.Call, ast.keyword, ast.Attribute, ast.Subscript,
            ast.Slice, ast.Tuple, ast.List, ast.Dict, ast.Set, ast.IfExp, ast.Lambda, ast.ListComp,
            ast.GeneratorExp, ast.comprehension, ast.Import, ast.alias, ast.JoinedStr, ast.FormattedValue,
            ast.operator, ast.unaryop, ast.boolop, ast.cmpop, ast.expr_context)


class SandboxError(RuntimeError):
    """El filtro falló o rompió un límite del sandbox (mensaje en español)."""


# ============================================================================================== validación (AST)
def _raiz(nodo):
    """Nombre raíz de una cadena de atributos (np.linalg.norm -> 'np') o None."""
    while isinstance(nodo, ast.Attribute):
        nodo = nodo.value
    return nodo.id if isinstance(nodo, ast.Name) else None


def _cadena(nodo) -> list[str]:
    partes = []
    while isinstance(nodo, ast.Attribute):
        partes.append(nodo.attr)
        nodo = nodo.value
    if isinstance(nodo, ast.Name):
        partes.append(nodo.id)
    return list(reversed(partes))


def _range_literal(call) -> str | None:
    """None si `call` es range(...) con argumentos enteros literales y ≤ MAX_RANGE vueltas; si no, el problema."""
    if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id == "range"):
        return "solo se puede iterar sobre range(...)"
    if call.keywords or not 1 <= len(call.args) <= 3:
        return "range(...) con 1 a 3 enteros"
    vals = []
    for a in call.args:
        v = a
        neg = False
        if isinstance(v, ast.UnaryOp) and isinstance(v.op, ast.USub):
            neg, v = True, v.operand
        if not (isinstance(v, ast.Constant) and isinstance(v.value, int) and not isinstance(v.value, bool)):
            return "los límites de range(...) deben ser enteros literales (p. ej. range(8))"
        vals.append(-v.value if neg else v.value)
    try:
        n = len(range(*vals))
    except ValueError:
        return "range(...) inválido"
    if n > MAX_RANGE:
        return f"range(...) de {n} vueltas: máximo {MAX_RANGE} (usa operaciones de numpy en vez de bucles)"
    return None


def validar(codigo: str) -> list[str]:
    """Errores de la lista blanca de AST (lista vacía = el código se puede ejecutar en el sandbox)."""
    if not isinstance(codigo, str) or not codigo.strip():
        return ["el filtro está vacío"]
    if len(codigo) > MAX_CODIGO:
        return [f"el filtro pesa más de {MAX_CODIGO // 1024} KB"]
    if "\x00" in codigo:
        return ["el filtro tiene caracteres nulos"]
    try:
        arbol = ast.parse(codigo, "filtro.py")
    except SyntaxError as e:
        return [f"error de sintaxis en la línea {e.lineno}: {e.msg}"]
    errs: list[str] = []
    nodos = list(ast.walk(arbol))
    if len(nodos) > MAX_NODOS:
        return [f"el filtro es demasiado grande ({len(nodos)} nodos; máximo {MAX_NODOS})"]

    def err(n, msg):
        errs.append(f"línea {getattr(n, 'lineno', '?')}: {msg}")

    alias = {}          # nombre local -> módulo
    definidos = set()   # nombres que el código asigna, parámetros, funciones
    for n in nodos:
        if isinstance(n, ast.Import):
            for a in n.names:
                if a.name not in MODULOS:
                    err(n, f"no se puede importar '{a.name}' (solo numpy as np, cv2 y math)")
                    continue
                local = a.asname or a.name
                if a.name == "numpy" and local != "np":
                    err(n, "importa numpy como 'import numpy as np'")
                alias[local] = a.name
                definidos.add(local)
        elif isinstance(n, ast.FunctionDef):
            definidos.add(n.name)
        elif isinstance(n, ast.arg):
            definidos.add(n.arg)
        elif isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
            definidos.add(n.id)
    # sentencias de nivel de módulo: importaciones, funciones, constantes y el docstring
    for st in arbol.body:
        if isinstance(st, (ast.Import, ast.FunctionDef)):
            continue
        if isinstance(st, ast.Assign) and all(isinstance(t, ast.Name) for t in st.targets):
            continue
        if isinstance(st, ast.Expr) and isinstance(st.value, ast.Constant) and isinstance(st.value.value, str):
            continue
        err(st, f"en el nivel del módulo solo van import, def y constantes (no {type(st).__name__})")
    fn = next((s for s in arbol.body if isinstance(s, ast.FunctionDef) and s.name == "filtro"), None)
    if fn is None:
        errs.append("falta def filtro(img, t, p, ctx)")
    elif len(fn.args.args) != 4 or fn.args.vararg or fn.args.kwarg or fn.args.kwonlyargs:
        err(fn, "la firma debe ser def filtro(img, t, p, ctx)")
    for n in nodos:
        if not isinstance(n, NODOS_OK):
            nombre = type(n).__name__
            pista = {"While": "sin while (usa operaciones de numpy)", "Try": "sin try/except",
                     "With": "sin with", "ClassDef": "sin clases", "Global": "sin global",
                     "Nonlocal": "sin nonlocal", "ImportFrom": "usa import numpy as np / import cv2 / import math",
                     "Delete": "sin del", "Raise": "sin raise", "Starred": "sin *args",
                     "NamedExpr": "sin :=", "Await": "sin async", "Yield": "sin yield"}.get(nombre, "")
            err(n, f"'{nombre}' no está permitido en el sandbox" + (f" ({pista})" if pista else ""))
            continue
        if isinstance(n, ast.Name):
            if n.id.startswith("_"):
                err(n, f"nombre '{n.id}' no permitido (empieza con _)")
            elif n.id in PROHIBIDOS:
                err(n, f"'{n.id}' no está permitido")
            elif isinstance(n.ctx, ast.Load) and n.id not in definidos and n.id not in BUILTINS:
                err(n, f"'{n.id}' no está definido o no está permitido")
        elif isinstance(n, ast.arg) and (n.arg.startswith("_") or n.arg in PROHIBIDOS):
            err(n, f"parámetro '{n.arg}' no permitido")
        elif isinstance(n, ast.FunctionDef):
            if n.name.startswith("_") or n.name in PROHIBIDOS or n.name in BUILTINS:
                err(n, f"función '{n.name}' no permitida (nombre reservado o con _)")
            if n.decorator_list:
                err(n, "sin decoradores")
            if n.returns is not None or any(a.annotation is not None for a in n.args.args):
                err(n, "sin anotaciones de tipo")
        elif isinstance(n, ast.Attribute):
            if n.attr.startswith("_"):
                err(n, f"atributo '{n.attr}' no permitido (empieza con _)")
                continue
            if n.attr in ATRIBUTOS_PROHIBIDOS:
                err(n, f"'.{n.attr}' no está permitido en el sandbox")
                continue
            cad = _cadena(n)
            raiz = cad[0] if cad else None
            mod = alias.get(raiz) if raiz else None
            if mod and len(cad) >= 2:
                if mod == "numpy":
                    if cad[1] not in NP_OK:
                        err(n, f"np.{cad[1]} no está en la lista de funciones permitidas")
                    elif cad[1] in NP_SUB and len(cad) >= 3 and cad[2] not in NP_SUB[cad[1]]:
                        err(n, f"np.{cad[1]}.{cad[2]} no está permitido")
                elif mod == "cv2":
                    if not (cad[1] in CV2_OK or (cad[1].isupper() and cad[1].replace("_", "").isalnum())):
                        err(n, f"cv2.{cad[1]} no está en la lista de funciones permitidas")
                    elif len(cad) >= 3:
                        err(n, f"cv2.{'.'.join(cad[1:])}: submódulos de cv2 no permitidos")
        elif isinstance(n, ast.Constant):
            if isinstance(n.value, bytes):
                err(n, "sin literales bytes")
            elif isinstance(n.value, str) and len(n.value) > 300:
                err(n, "texto literal demasiado largo (máx. 300)")
            elif isinstance(n.value, int) and not isinstance(n.value, bool) and abs(n.value) > 2 ** 40:
                err(n, "entero literal demasiado grande")
        elif isinstance(n, ast.For):
            if not isinstance(n.target, ast.Name):
                err(n, "for con una sola variable: for i in range(8)")
            p = _range_literal(n.iter)
            if p:
                err(n, p)
            if n.orelse:
                err(n, "sin for ... else")
        elif isinstance(n, ast.comprehension):
            p = _range_literal(n.iter)
            if p:
                err(n.iter, p + " (también en comprensiones)")
            if n.is_async:
                err(n.iter, "sin async")
        elif isinstance(n, ast.Call):
            for k in n.keywords:
                if k.arg is None:
                    err(n, "sin **kwargs")
            f = n.func
            if isinstance(f, ast.Attribute):
                cad = _cadena(f)
                if cad and alias.get(cad[0]) == "numpy" and cad[1:3] == ["random", "default_rng"] and not n.args:
                    err(n, "np.random.default_rng(semilla) necesita una semilla (usa ctx['semilla'])")
            elif isinstance(f, ast.Name):
                if f.id in alias:
                    err(n, f"no se puede llamar al módulo '{f.id}'")
            elif not isinstance(f, (ast.Subscript, ast.Call, ast.Lambda)):
                err(n, "llamada no permitida")
        elif isinstance(n, ast.Subscript):
            if isinstance(n.value, ast.Name) and n.value.id in alias:
                err(n, "no se puede indexar un módulo")
    # los módulos no se pueden reasignar ni pasar como valor fuera de np.x / cv2.x / math.x
    padres = {}
    for p_ in nodos:
        for h in ast.iter_child_nodes(p_):
            padres[h] = p_
    for n in nodos:
        if isinstance(n, ast.Name) and n.id in alias and isinstance(n.ctx, ast.Load):
            if not isinstance(padres.get(n), ast.Attribute):
                err(n, f"'{n.id}' solo se usa como {n.id}.funcion(...)")
        if isinstance(n, ast.Name) and n.id in alias and isinstance(n.ctx, ast.Store):
            err(n, f"no se puede reasignar '{n.id}'")
    vistos, out = set(), []
    for e in errs:
        if e not in vistos:
            vistos.add(e)
            out.append(e)
    return out[:30]


# ============================================================================================== ejecución
_HIJO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_hijo_py.py")


def _python() -> str:
    base = getattr(sys, "_base_executable", None)
    return base if base and os.path.isfile(base) else sys.executable


def _sitios() -> list[str]:
    import cv2
    out = []
    for m in (np, cv2):
        d = os.path.dirname(os.path.dirname(os.path.abspath(m.__file__)))
        if d not in out:
            out.append(d)
    return out


def _entorno(cwd: str) -> dict:
    sr = os.environ.get("SYSTEMROOT") or os.environ.get("SystemRoot") or r"C:\Windows"
    return {"SYSTEMROOT": sr, "PATH": os.pathsep.join([os.path.dirname(_python()), os.path.join(sr, "System32")]),
            "TEMP": cwd, "TMP": cwd, "OPENCV_LOG_LEVEL": "ERROR", "OMP_NUM_THREADS": "2", "OPENBLAS_NUM_THREADS": "2",
            "MKL_NUM_THREADS": "2", "PYTHONIOENCODING": "utf-8", "PYTHONHASHSEED": "0"}


def _limpiar(v):
    """Parámetros/contexto a JSON simple (números, textos, listas, dicts)."""
    if isinstance(v, dict):
        return {str(k): _limpiar(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_limpiar(x) for x in v]
    if isinstance(v, (np.floating, np.integer)):
        return v.item()
    if isinstance(v, (bool, int, float, str)) or v is None:
        return v
    return str(v)


class Ejecutor:
    """Proceso aislado que aplica `filtro(img, t, p, ctx)` cuadro a cuadro.

    `carpeta` = carpeta del elemento (lee `filtro.py`, o el archivo que diga su manifest) o `codigo=` directo.
    `cuadro(img, t, params, ctx=None)` → nuevo arreglo uint8 H×W×3 (img no se modifica). `ctx` es un dict simple
    que el filtro recibe tal cual (W, H, fps, n, golpe, progreso, semilla, caras...). Lanza SandboxError si el
    filtro falla, tarda > 2 s en un cuadro, pasa de 300 s en total o de 1.5 GB (el proceso muere y el Ejecutor
    queda inutilizable: cada error es definitivo)."""

    def __init__(self, carpeta: str | None, W: int, H: int, *, codigo: str | None = None,
                 limite_cuadro: float = LIMITE_CUADRO_S, limite_total: float = LIMITE_TOTAL_S,
                 memoria_mb: int = MEMORIA_MB):
        self.carpeta, self.W, self.H = carpeta, int(W), int(H)
        if codigo is None:
            nombre = "filtro.py"
            try:
                with open(os.path.join(carpeta, "manifest.json"), encoding="utf-8") as fh:
                    nombre = json.load(fh).get("codigo") or nombre
            except (OSError, ValueError, TypeError):
                pass
            with open(os.path.join(carpeta, os.path.basename(nombre)), encoding="utf-8") as fh:
                codigo = fh.read()
        errs = validar(codigo)
        if errs:
            raise SandboxError("el filtro no pasa el sandbox: " + "; ".join(errs[:5]))
        self.codigo = codigo
        self.limite_cuadro, self.limite_total, self.memoria_mb = limite_cuadro, limite_total, memoria_mb
        self._proc = None
        self._job = None
        self._cwd = None
        self._error = None
        self._usado = 0.0
        self._err_buf = []
        self._matado = None
        self._mm_in = self._mm_out = None
        self._tam = 0
        self.job_activo = False
        self.cuadros = 0

    # ------------------------------------------------------------------ proceso
    def _arrancar(self) -> None:
        from videostudio.engine import procesos
        from .job_windows import Job
        self._cwd = tempfile.mkdtemp(prefix="deveyes_py_")
        cmd = [_python(), "-I", "-B", _HIJO] + _sitios()
        self._job = Job(memoria_mb=self.memoria_mb, cpu_s=self.limite_total + 30)
        self._proc = procesos.popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    cwd=self._cwd, env=_entorno(self._cwd),
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), bufsize=0)
        self.job_activo = self._job.asignar(self._proc)
        if os.name == "nt" and not self.job_activo:
            self._matar("no se pudo crear el Job Object de Windows")
            raise SandboxError(f"sandbox: no se pudo aislar el proceso ({self._job.error})")
        threading.Thread(target=self._drenar_err, daemon=True).start()
        init = {"tipo": "init", "codigo": self.codigo, "W": self.W, "H": self.H}
        try:                         # memoria compartida para los cuadros (sin copiar 6 MB por la tubería)
            import mmap
            import uuid
            tam = self.W * self.H * 3
            nin, nout = f"deveyes_taller_{uuid.uuid4().hex}", f"deveyes_taller_{uuid.uuid4().hex}"
            self._mm_in = mmap.mmap(-1, tam, tagname=nin)
            self._mm_out = mmap.mmap(-1, tam, tagname=nout)
            self._tam = tam
            init.update(shm_in=nin, shm_out=nout, tam=tam)
        except (OSError, TypeError, ValueError):
            self._mm_in = self._mm_out = None
        self._enviar(init)
        d, _ = self._recibir(30.0, "arranque")
        if not d.get("ok"):
            self._fallar(d.get("error") or "el filtro no arrancó")

    def _drenar_err(self) -> None:
        try:
            for linea in iter(self._proc.stderr.readline, b""):
                self._err_buf.append(linea.decode("utf-8", "replace"))
                if len(self._err_buf) > 60:
                    del self._err_buf[:20]
        except (OSError, ValueError):
            pass

    def _enviar(self, d: dict, crudo: bytes = b"") -> None:
        if crudo:
            d["n"] = len(crudo)
        j = json.dumps(d, ensure_ascii=False).encode("utf-8")
        try:
            self._proc.stdin.write(b"DEYE" + struct.pack("<I", len(j)) + j)
            if crudo:
                self._proc.stdin.write(crudo)
            self._proc.stdin.flush()
        except (OSError, ValueError):
            self._fallar("el proceso del filtro se cerró")

    def _leer_exacto(self, n: int) -> bytes:
        partes, falta = [], n
        while falta > 0:
            b = self._proc.stdout.read(falta)
            if not b:
                raise EOFError
            partes.append(b)
            falta -= len(b)
        return b"".join(partes)

    def _recibir(self, limite: float, que: str):
        temporizador = threading.Timer(limite, self._matar, args=(f"el filtro tardó más de {limite:g} s en {que} "
                                                                    "(se detuvo)",))
        temporizador.daemon = True
        temporizador.start()
        try:
            cab = self._leer_exacto(8)
            if cab[:4] != b"DEYE":
                self._fallar("el filtro escribió basura en el canal")
            (n,) = struct.unpack("<I", cab[4:])
            d = json.loads(self._leer_exacto(n).decode("utf-8"))
            crudo = self._leer_exacto(int(d["n"])) if d.get("n") else b""
            return d, crudo
        except (EOFError, OSError, ValueError):
            self._proc.poll()
            motivo = self._matado or self._motivo_muerte()
            self._fallar(motivo)
        finally:
            temporizador.cancel()

    def _motivo_muerte(self) -> str:
        try:
            self._proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            pass
        rc = self._proc.returncode
        err = "".join(self._err_buf)[-600:].strip()
        if rc is not None and rc in (1816, -1073741571, 3221225725, 0xC0000017, 3221225495):
            return "el filtro excedió la memoria permitida (1.5 GB) y se detuvo"
        if "MemoryError" in err:
            return "el filtro excedió la memoria permitida (1.5 GB) y se detuvo"
        return f"el proceso del filtro terminó (código {rc})" + (f": {err[-300:]}" if err else "")

    def _matar(self, motivo: str = "") -> None:
        self._matado = self._matado or motivo or "el filtro se detuvo"
        try:
            if self._job is not None:
                self._job.matar()
        except OSError:
            pass
        try:
            if self._proc is not None and self._proc.poll() is None:
                self._proc.kill()
        except OSError:
            pass

    def _fallar(self, motivo: str):
        self._error = motivo
        self.cerrar()
        raise SandboxError(motivo)

    # ------------------------------------------------------------------ API
    def cuadro(self, img, t: float, params: dict | None = None, ctx: dict | None = None):
        """Aplica el filtro a un cuadro uint8 H×W×3 RGB. Devuelve un arreglo nuevo del mismo tamaño."""
        if self._error:
            raise SandboxError(self._error)
        img = np.ascontiguousarray(img)
        if img.dtype != np.uint8 or img.ndim != 3 or img.shape[2] != 3:
            raise SandboxError("el cuadro de entrada debe ser uint8 H×W×3 RGB")
        if self._proc is None:
            self._arrancar()
        h, w = img.shape[:2]
        c = {"W": w, "H": h}
        c.update(_limpiar(ctx or {}))
        t0 = time.perf_counter()
        msg = {"tipo": "cuadro", "t": float(t), "p": _limpiar(params or {}), "ctx": c, "h": h, "w": w}
        n = h * w * 3
        if self._mm_in is not None and n <= self._tam:
            np.frombuffer(self._mm_in, dtype=np.uint8, count=n)[:] = img.reshape(-1)
            msg["shm"] = True
            self._enviar(msg)
        else:
            self._enviar(msg, img.tobytes())
        restante = self.limite_total - self._usado
        if restante <= 0:
            self._fallar(f"el filtro pasó de {self.limite_total:g} s en total (se detuvo)")
        d, crudo = self._recibir(min(self.limite_cuadro, restante), "un cuadro")
        self._usado += time.perf_counter() - t0
        if not d.get("ok"):
            self._fallar("el filtro falló: " + str(d.get("error") or "error desconocido"))
        self.cuadros += 1
        if d.get("shm"):
            return np.frombuffer(self._mm_out, dtype=np.uint8, count=n).reshape(h, w, 3).copy()
        return np.frombuffer(crudo, dtype=np.uint8).reshape(h, w, 3).copy()

    def cerrar(self) -> None:
        p, self._proc = self._proc, None
        if p is not None:
            try:
                if p.poll() is None:
                    try:
                        j = json.dumps({"tipo": "fin"}).encode()
                        p.stdin.write(b"DEYE" + struct.pack("<I", len(j)) + j)
                        p.stdin.flush()
                    except (OSError, ValueError):
                        pass
                    try:
                        p.wait(timeout=1.0)
                    except subprocess.TimeoutExpired:
                        p.kill()
            finally:
                for s in (p.stdin, p.stdout, p.stderr):
                    try:
                        s.close()
                    except (OSError, ValueError, AttributeError):
                        pass
                try:
                    from videostudio.engine import procesos
                    procesos.quitar(p)
                except Exception:  # noqa: BLE001  (quitar del registro nunca debe tumbar el cierre)
                    pass
        if self._job is not None:
            self._job.cerrar()
            self._job = None
        for k in ("_mm_in", "_mm_out"):
            mm = getattr(self, k, None)
            if mm is not None:
                try:
                    mm.close()
                except (OSError, BufferError, ValueError):
                    pass
                setattr(self, k, None)
        if self._cwd:
            shutil.rmtree(self._cwd, ignore_errors=True)
            self._cwd = None

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.cerrar()

    def __del__(self):
        try:
            self.cerrar()
        except Exception:  # noqa: BLE001
            pass
