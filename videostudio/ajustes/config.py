# -*- coding: utf-8 -*-
"""Configuración por usuario de Windows: %APPDATA%\\DevEyesStudio\\config.json (fuera del repo) + ajustes del PERFIL.

Las claves de `PERFIL_CLAVES` (IA: proveedor, modelo, esfuerzos, idioma; y la carpeta de proyectos) son por perfil
(videostudio.perfiles): el perfil "principal" las guarda en el config.json global (como siempre) y los demás en su
perfil.json, que manda sobre lo global. `cargar()` devuelve ya la mezcla del perfil activo.

El pipeline y el cerebro leen variables de entorno (DEVEYES_*). `aplicar_entorno()` traduce la configuración a
esas variables en el proceso del servidor, así no hace falta tocar cada módulo. $DEVEYES_CONFIG cambia la ruta
(la usan las pruebas).
"""
from __future__ import annotations

import json
import os
import tempfile

DEFECTOS = {
    "claude_cli": "",            # vacío = detección automática (PATH, instalación nativa, npm, VS Code)
    "proveedor": "claude",       # claude | chatgpt (chatgpt: reservado; hoy todo usa Claude Code)
    "modelo": "sonnet",          # sonnet | opus | haiku
    "esfuerzo_plan": "medium",   # low | medium | high
    "esfuerzo_ajuste": "low",
    "carpeta_proyectos": "",     # vacío = <app>\proyectos
    "encoder": "auto",           # auto (NVENC si hay) | nvenc | cpu
    "calidad_preview": "media",  # baja | media | alta
    "idioma": "es",              # idioma de los textos del video: es | en
    "puerto": 8765,
    "bienvenida_vista": False,
}
OPCIONES = {
    "proveedor": ("claude", "chatgpt"),
    "modelo": ("sonnet", "opus", "haiku"),
    "esfuerzo_plan": ("low", "medium", "high"),
    "esfuerzo_ajuste": ("low", "medium", "high"),
    "encoder": ("auto", "nvenc", "cpu"),
    "calidad_preview": ("baja", "media", "alta"),
    "idioma": ("es", "en"),
}
ESCALA_PREVIEW = {"baja": 0.33, "media": 0.5, "alta": 0.75}
# clave de config -> variable de entorno que leen los módulos
ENTORNO = {
    "claude_cli": "DEVEYES_CLAUDE_CLI", "modelo": "DEVEYES_MODELO", "esfuerzo_plan": "DEVEYES_ESFUERZO_PLAN",
    "esfuerzo_ajuste": "DEVEYES_ESFUERZO_AJUSTE", "carpeta_proyectos": "DEVEYES_PROYECTOS",
    "encoder": "DEVEYES_ENCODER", "idioma": "DEVEYES_IDIOMA",
}
# se aplican al reiniciar la app (los módulos las leen al importarse)
REQUIEREN_REINICIO = ("puerto",)
# por perfil (los perfiles distintos de "principal" las guardan en su perfil.json)
PERFIL_CLAVES = ("proveedor", "modelo", "esfuerzo_plan", "esfuerzo_ajuste", "idioma", "carpeta_proyectos")
# variables tal como estaban al arrancar: al cambiar a un perfil sin ese ajuste se restauran
_ENV_INICIAL = {v: os.environ.get(v) for v in ENTORNO.values()}


def dir_config() -> str:
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "DevEyesStudio")


def ruta() -> str:
    return os.environ.get("DEVEYES_CONFIG") or os.path.join(dir_config(), "config.json")


def _perfil_propio() -> str | None:
    """Id del perfil activo si NO es el principal (el principal usa el config.json global)."""
    try:
        from videostudio import perfiles
        pid = perfiles.id_actual()
        return None if pid == perfiles.PERFIL_DEFECTO else pid
    except Exception:
        return None


def guardados() -> dict:
    """Solo lo que el usuario guardó (sin defectos): config.json global + ajustes del perfil activo."""
    d = guardados_globales()
    pid = _perfil_propio()
    if pid:
        from videostudio import perfiles
        d.pop("carpeta_proyectos", None)
        d.update({k: v for k, v in perfiles.ajustes(pid).items() if k in PERFIL_CLAVES})
    return d


def guardados_globales() -> dict:
    """Solo lo guardado en el config.json global."""
    try:
        with open(ruta(), encoding="utf-8") as fh:
            d = json.load(fh)
        return {k: v for k, v in d.items() if k in DEFECTOS} if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def cargar() -> dict:
    cfg = dict(DEFECTOS)
    cfg.update(guardados())
    return cfg


def validar(cambios: dict) -> dict:
    """Devuelve los cambios normalizados o lanza ValueError con un mensaje en español."""
    out = {}
    for k, v in cambios.items():
        if k not in DEFECTOS:
            raise ValueError(f"Ajuste desconocido: {k}")
        if k in OPCIONES:
            if v not in OPCIONES[k]:
                raise ValueError(f"Valor no válido para {k}: {v!r} (opciones: {', '.join(OPCIONES[k])})")
        elif k == "puerto":
            try:
                v = int(v)
            except (TypeError, ValueError):
                raise ValueError("El puerto debe ser un número") from None
            if not 1024 <= v <= 65535:
                raise ValueError("El puerto debe estar entre 1024 y 65535")
        elif k == "claude_cli":
            v = (v or "").strip().strip('"')
            if v and not os.path.isfile(v):
                raise ValueError(f"No existe el archivo {v}")
        elif k == "carpeta_proyectos":
            v = (v or "").strip().strip('"')
            if v and not os.path.isabs(v):
                raise ValueError("La carpeta de proyectos debe ser una ruta completa (p. ej. D:\\Videos\\Proyectos)")
        elif k == "bienvenida_vista":
            v = bool(v)
        out[k] = v
    return out


def guardar(cambios: dict) -> dict:
    val = validar(cambios)
    pid = _perfil_propio()
    if pid:   # lo del perfil va a su perfil.json; el resto, al global
        from videostudio import perfiles
        perfiles.guardar_ajustes({k: v for k, v in val.items() if k in PERFIL_CLAVES}, pid)
        val = {k: v for k, v in val.items() if k not in PERFIL_CLAVES}
    cfg = dict(DEFECTOS)
    cfg.update(guardados_globales())
    cfg.update(val)
    os.makedirs(os.path.dirname(ruta()), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(ruta()), suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, ruta())
    cfg = cargar()
    aplicar_entorno(guardados())
    if "claude_cli" in cambios and not cfg["claude_cli"]:
        os.environ.pop("DEVEYES_CLAUDE_CLI", None)
    if "carpeta_proyectos" in cambios:   # se aplica al momento (perfiles propaga la carpeta a los módulos)
        try:
            from videostudio import perfiles
            perfiles._propagar_proyectos()
        except Exception:
            pass
    return cfg


def aplicar_entorno(cfg: dict | None = None, entorno: dict | None = None) -> dict:
    """Pone las variables DEVEYES_* según la configuración. Lo guardado en config.json gana; si un ajuste no se
    guardó, se respeta la variable que el usuario ya tuviera definida."""
    explicitos = guardados() if cfg is None else cfg
    cfg = cargar() if cfg is None else {**DEFECTOS, **cfg}
    env = os.environ if entorno is None else entorno
    for k, var in ENTORNO.items():
        v = explicitos.get(k)
        if v in ("", None):
            if entorno is None and var != "DEVEYES_PROYECTOS" and _ENV_INICIAL.get(var) != env.get(var):
                if _ENV_INICIAL.get(var) is None:   # cambio de perfil: vuelve lo que había al arrancar
                    env.pop(var, None)
                else:
                    env[var] = _ENV_INICIAL[var]
            continue
        env[var] = str(v)
    env["DEVEYES_ESCALA_PREVIEW"] = str(ESCALA_PREVIEW.get(cfg.get("calidad_preview"), 0.5))
    return cfg


def valor(clave: str):
    return cargar().get(clave, DEFECTOS.get(clave))
