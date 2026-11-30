# -*- coding: utf-8 -*-
"""Motor Remotion para Dev-eyes Studio: composiciones programáticas en React/TSX renderizadas a MP4.

Diseño sin basura en disco y amigable con la PC:
- **Instalación diferida (lazy):** NO preinstala `node_modules` en el repositorio ni en cada proyecto. Cuando se usa
  por primera vez (`preparar_runtime()` o `instalar_si_falta=True`), instala un único runtime compartido en
  `%LOCALAPPDATA%\\DevEyesStudio\\runtimes\\remotion` tras verificar espacio libre en disco.
- **Reutiliza Microsoft Edge / Chrome del sistema** (`--browser-executable`), evitando descargar otros ~250 MB de
  Chromium Headless Shell en `C:`.
- **Recursos acotados:** proceso en `BELOW_NORMAL_PRIORITY_CLASS`, `--concurrency=1..2`, `NODE_OPTIONS=--max-old-space-size=2048`
  y modo `ligero` con `--scale=0.5` (540p rápido) para vistas previas instantáneas.
- **Licencia de Remotion:** gratuita para individuos, organizaciones sin fines de lucro y empresas de ≤ 3 empleados;
  empresas de 4 o más empleados requieren licencia comercial de Remotion (https://www.remotion.dev/license).
"""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import time
import uuid

from videostudio.engine import procesos
from videostudio.escenas.navegador import buscar_navegador

from .recursos import (LICENCIAS, dir_runtimes, entorno_node, espacio_libre_mb, perfil_render,
                       verificar_espacio_instalacion)

VERSION_REMOTION = "4.0.286"
VERSION_REACT = "18.3.1"


class RemotionError(RuntimeError):
    """Error al preparar o renderizar una composición Remotion."""


def dir_runtime() -> str:
    return os.path.join(dir_runtimes(), "remotion")


def instalado() -> bool:
    d = dir_runtime()
    return (
        os.path.isdir(os.path.join(d, "node_modules", "remotion"))
        and os.path.isdir(os.path.join(d, "node_modules", "@remotion", "cli"))
    )


def disponible() -> dict:
    """Estado del motor Remotion (sin instalar nada al consultar)."""
    node_ok = bool(shutil.which("node") and shutil.which("npm") and shutil.which("npx"))
    inst = instalado()
    return {
        "disponible": node_ok,
        "instalado": inst,
        "listo_para_render": node_ok and inst,
        "requiere_instalacion_bajo_demanda": node_ok and not inst,
        "dir_runtime": dir_runtime(),
        "disco_libre_mb": espacio_libre_mb(dir_runtime()),
        "navegador_reutilizado": buscar_navegador(),
        "licencia": LICENCIAS["remotion"],
    }


def package_json_runtime() -> dict:
    return {
        "name": "deveyes-remotion-runtime",
        "private": True,
        "version": "1.0.0",
        "description": "Runtime compartido bajo demanda de Remotion para Dev-eyes Studio",
        "dependencies": {
            "remotion": VERSION_REMOTION,
            "@remotion/cli": VERSION_REMOTION,
            "react": VERSION_REACT,
            "react-dom": VERSION_REACT,
        },
    }


def preparar_runtime(*, reinstalar: bool = False, timeout: float = 600.0) -> dict:
    """Instala el runtime compartido de Remotion en `%LOCALAPPDATA%\\DevEyesStudio\\runtimes\\remotion` bajo demanda."""
    npm = shutil.which("npm")
    if not npm:
        raise RemotionError("Node.js / npm no está instalado en esta PC.")
    d = dir_runtime()
    if instalado() and not reinstalar:
        return {
            "ok": True,
            "instalado": True,
            "recien_instalado": False,
            "carpeta": d,
            "licencia": LICENCIAS["remotion"],
        }
    verificar_espacio_instalacion(d)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "package.json"), "w", encoding="utf-8") as fh:
        json.dump(package_json_runtime(), fh, indent=2)

    r = procesos.correr(
        [npm, "install", "--no-audit", "--no-fund", "--prefer-offline"],
        cwd=d,
        env=entorno_node(),
        timeout=timeout,
    )
    if r.returncode != 0:
        err = (r.stderr or r.stdout or b"").decode("utf-8", errors="replace")[-700:]
        raise RemotionError(f"No se pudo instalar el runtime de Remotion: {err.strip()}")
    return {
        "ok": True,
        "instalado": instalado(),
        "recien_instalado": True,
        "carpeta": d,
        "licencia": LICENCIAS["remotion"],
    }


def plantilla_tsx(titulo: str = "Dev-eyes Studio", subtitulo: str = "Video programático con Remotion",
                  color_acento: str = "#FFD23F") -> str:
    """Componente TSX de ejemplo listo para renderizar en Remotion."""
    return f"""import React from 'react';
import {{AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig}} from 'remotion';

export const ComposicionPrincipal: React.FC<{{
  titulo?: string;
  subtitulo?: string;
  colorAcento?: string;
}}> = ({{
  titulo = {json.dumps(titulo, ensure_ascii=False)},
  subtitulo = {json.dumps(subtitulo, ensure_ascii=False)},
  colorAcento = {json.dumps(color_acento, ensure_ascii=False)},
}}) => {{
  const frame = useCurrentFrame();
  const {{fps}} = useVideoConfig();
  const escala = spring({{frame, fps, config: {{damping: 12, stiffness: 140}}}});
  const opacidadSub = interpolate(frame, [10, 26], [0, 1], {{extrapolateLeft: 'clamp', extrapolateRight: 'clamp'}});

  return (
    <AbsoluteFill
      style={{{{
        background: 'radial-gradient(circle at 50% 35%, #1E293B 0%, #090D16 78%)',
        justifyContent: 'center',
        alignItems: 'center',
        padding: 72,
        fontFamily: 'Segoe UI, system-ui, sans-serif',
        textAlign: 'center',
      }}}}
    >
      <div
        style={{{{
          transform: `scale(${{escala}})`,
          color: '#FFFFFF',
          fontSize: 84,
          fontWeight: 900,
          lineHeight: 1.08,
          borderBottom: `6px solid ${{colorAcento}}`,
          paddingBottom: 18,
        }}}}
      >
        {{titulo}}
      </div>
      <div
        style={{{{
          opacity: opacidadSub,
          marginTop: 28,
          color: '#CBD5E1',
          fontSize: 40,
          fontWeight: 600,
        }}}}
      >
        {{subtitulo}}
      </div>
    </AbsoluteFill>
  );
}};

export default ComposicionPrincipal;
"""


def _entry_wrapper_tsx(composicion_id: str, cuadros: int, fps: int, ancho: int, alto: int,
                       tiene_default: bool, nombre_export: str | None) -> str:
    imp = (
        "import Comp from './EscenaUsuario';"
        if tiene_default
        else f"import {{ {nombre_export} as Comp }} from './EscenaUsuario';"
    )
    return f"""import React from 'react';
import {{Composition, registerRoot}} from 'remotion';
{imp}

export const RemotionRoot: React.FC = () => {{
  return (
    <Composition
      id={json.dumps(composicion_id)}
      component={{Comp as React.ComponentType<Record<string, unknown>>}}
      durationInFrames={{{cuadros}}}
      fps={{{fps}}}
      width={{{ancho}}}
      height={{{alto}}}
      defaultProps={{{{}}}}
    />
  );
}};

registerRoot(RemotionRoot);
"""


def _detectar_export(codigo_tsx: str) -> tuple[bool, str | None]:
    tiene_def = bool(re.search(r"\bexport\s+default\b", codigo_tsx))
    m = re.search(r"\bexport\s+(?:const|function)\s+([A-Za-z_]\w*)", codigo_tsx)
    return tiene_def, (m.group(1) if m else None)


def construir_comando_render(
    *,
    punto_entrada: str,
    composicion_id: str,
    salida: str,
    modo: str = "ligero",
    ancho: int = 1080,
    alto: int = 1920,
    fps: int = 30,
    concurrencia: int | None = None,
    props_archivo: str | None = None,
    navegador_exe: str | None = None,
) -> tuple[list[str], object]:
    """Construye la línea de comando exacta de `npx remotion render` respetando límites de CPU/RAM/GPU."""
    npx = shutil.which("npx") or "npx"
    perfil = perfil_render(modo, ancho=ancho, alto=alto, fps=fps, concurrencia=concurrencia)
    cmd = [
        npx,
        "remotion",
        "render",
        punto_entrada,
        composicion_id,
        os.path.abspath(salida),
        f"--concurrency={perfil.concurrencia}",
        "--codec=h264",
        "--pixel-format=yuv420p",
        f"--crf={perfil.crf_x264}",
        "--gl=angle",
        "--log=error",
    ]
    if perfil.escala < 0.999:
        cmd.append(f"--scale={perfil.escala}")
    nav = navegador_exe if navegador_exe is not None else buscar_navegador()
    if nav:
        cmd.append(f"--browser-executable={nav}")
    if props_archivo:
        cmd.append(f"--props={props_archivo}")
    return cmd, perfil


def renderizar(
    *,
    salida: str,
    codigo_tsx: str | None = None,
    carpeta_proyecto: str | None = None,
    punto_entrada: str = "src/index.ts",
    composicion_id: str = "Principal",
    props: dict | None = None,
    duracion_s: float = 4.0,
    ancho: int = 1080,
    alto: int = 1920,
    fps: int = 30,
    modo: str = "ligero",
    concurrencia: int | None = None,
    instalar_si_falta: bool = False,
    timeout: float = 600.0,
) -> dict:
    """Renderiza una composición TSX en línea o un proyecto Remotion existente a MP4."""
    if not shutil.which("node") or not shutil.which("npx"):
        raise RemotionError("Node.js (`node`/`npx`) no está disponible en esta PC.")

    duracion_s = max(0.2, min(180.0, float(duracion_s or 4.0)))
    ancho_diseno = max(64, int(ancho or 1080))
    alto_diseno = max(64, int(alto or 1920))
    fps_diseno = max(12, min(60, int(fps or 30)))
    cuadros = max(1, int(math.ceil(duracion_s * fps_diseno)))

    trabajo_tmp = None
    props_tmp = None
    try:
        if carpeta_proyecto:
            cwd = os.path.abspath(carpeta_proyecto)
            if not os.path.isdir(cwd):
                raise RemotionError(f"No existe la carpeta del proyecto Remotion: {carpeta_proyecto}")
            entrada_rel = punto_entrada
        else:
            if not (codigo_tsx or "").strip():
                raise RemotionError("Pasa `codigo_tsx` con el componente React/Remotion o `carpeta_proyecto`.")
            tiene_def, nom_exp = _detectar_export(codigo_tsx)
            if not tiene_def and not nom_exp:
                raise RemotionError(
                    "El componente TSX debe exportar un componente (`export default ...` o `export const MiEscena = ...`)."
                )
            if not instalado():
                if not instalar_si_falta:
                    raise RemotionError(
                        "El runtime compartido de Remotion aún no está instalado (instalación bajo demanda para no "
                        "ocupar espacio en C:). Pasa `instalar_si_falta=True` o ejecuta `preparar_runtime()`."
                    )
                preparar_runtime()
            cwd = dir_runtime()
            trabajo_id = f"_trabajo_{uuid.uuid4().hex[:10]}"
            trabajo_tmp = os.path.join(cwd, trabajo_id)
            os.makedirs(trabajo_tmp, exist_ok=True)
            with open(os.path.join(trabajo_tmp, "EscenaUsuario.tsx"), "w", encoding="utf-8") as fh:
                fh.write(codigo_tsx)
            with open(os.path.join(trabajo_tmp, "index.tsx"), "w", encoding="utf-8") as fh:
                fh.write(_entry_wrapper_tsx(composicion_id, cuadros, fps_diseno, ancho_diseno, alto_diseno,
                                            tiene_def, nom_exp))
            entrada_rel = f"{trabajo_id}/index.tsx"

        if props:
            base_props = trabajo_tmp or os.path.dirname(os.path.abspath(salida))
            os.makedirs(base_props, exist_ok=True)
            props_tmp = os.path.join(base_props, f"_props_{uuid.uuid4().hex[:8]}.json")
            with open(props_tmp, "w", encoding="utf-8") as fh:
                json.dump(props, fh, ensure_ascii=False)

        os.makedirs(os.path.dirname(os.path.abspath(salida)), exist_ok=True)
        cmd, perfil = construir_comando_render(
            punto_entrada=entrada_rel,
            composicion_id=composicion_id,
            salida=salida,
            modo=modo,
            ancho=ancho_diseno,
            alto=alto_diseno,
            fps=fps_diseno,
            concurrencia=concurrencia,
            props_archivo=props_tmp,
        )
        t0 = time.perf_counter()
        r = procesos.correr(cmd, cwd=cwd, env=entorno_node(max_mb=perfil.node_max_mb), timeout=timeout)
        if r.returncode != 0:
            err = (r.stderr or r.stdout or b"").decode("utf-8", errors="replace")[-700:]
            raise RemotionError(f"Remotion falló al renderizar: {err.strip()}")

        tam = os.path.getsize(salida) if os.path.isfile(salida) else 0
        return {
            "ok": True,
            "motor": "remotion",
            "modo": perfil.modo,
            "salida": os.path.abspath(salida),
            "ancho": perfil.ancho,
            "alto": perfil.alto,
            "fps": fps_diseno,
            "cuadros": cuadros,
            "duracion_s": round(cuadros / float(fps_diseno), 3),
            "bytes": tam,
            "segundos_render": round(time.perf_counter() - t0, 2),
            "licencia": LICENCIAS["remotion"],
        }
    finally:
        if props_tmp and os.path.isfile(props_tmp):
            try:
                os.remove(props_tmp)
            except OSError:
                pass
        if trabajo_tmp and os.path.isdir(trabajo_tmp):
            shutil.rmtree(trabajo_tmp, ignore_errors=True)
