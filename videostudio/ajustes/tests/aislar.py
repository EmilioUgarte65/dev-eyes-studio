# -*- coding: utf-8 -*-
"""Entorno aislado para pruebas de perfiles, marca y colab: todo en una carpeta temporal y, al terminar, se
restauran las variables, el estado de `perfiles` y `PROYECTOS_DEFECTO` de los módulos ya importados."""
from __future__ import annotations

import os
import shutil
import sys
import tempfile

VARS = ("DEVEYES_PERFIL", "DEVEYES_PERFILES_DIR", "DEVEYES_EMPRESA_DIR", "DEVEYES_CONFIG", "DEVEYES_PROYECTOS", "DEVEYES_LOG_DIR",
        "DEVEYES_MODELO", "DEVEYES_ESFUERZO_PLAN", "DEVEYES_ESFUERZO_AJUSTE", "DEVEYES_IDIOMA", "DEVEYES_ESTILO")


class Aislado:
    def __enter__(self):
        self.tmp = tempfile.mkdtemp(prefix="deveyes_perf_")
        self.env = {k: os.environ.get(k) for k in VARS}
        self.mods = {n: m.PROYECTOS_DEFECTO for n, m in list(sys.modules.items())
                     if n.startswith("videostudio") and m is not None and isinstance(getattr(m, "PROYECTOS_DEFECTO", None), str)}
        for k in VARS:
            os.environ.pop(k, None)
        os.environ["DEVEYES_PERFILES_DIR"] = os.path.join(self.tmp, "appdata", "perfiles")
        os.environ["DEVEYES_EMPRESA_DIR"] = os.path.join(self.tmp, "appdata", "empresa")
        os.environ["DEVEYES_CONFIG"] = os.path.join(self.tmp, "appdata", "config.json")
        os.environ["DEVEYES_PROYECTOS"] = os.path.join(self.tmp, "proyectos")
        os.environ["DEVEYES_LOG_DIR"] = os.path.join(self.tmp, "logs")
        os.makedirs(os.environ["DEVEYES_PROYECTOS"])
        from videostudio import perfiles
        self._estado = dict(perfiles._estado)
        perfiles._estado.update(capturado=False, env_proyectos_orig=None, puesto=None)
        for n in self.mods:
            setattr(sys.modules[n], "PROYECTOS_DEFECTO", os.environ["DEVEYES_PROYECTOS"])
        return self

    def __exit__(self, *a):
        from videostudio import perfiles
        perfiles._estado.clear()
        perfiles._estado.update(self._estado)
        for k, v in self.env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        for n, v in self.mods.items():
            if n in sys.modules:
                setattr(sys.modules[n], "PROYECTOS_DEFECTO", v)
        for n, m in list(sys.modules.items()):   # módulos importados durante la prueba
            if n.startswith("videostudio") and n not in self.mods and m is not None and \
                    isinstance(getattr(m, "PROYECTOS_DEFECTO", None), str) and m.PROYECTOS_DEFECTO.startswith(self.tmp):
                m.PROYECTOS_DEFECTO = os.environ.get("DEVEYES_PROYECTOS") or os.path.join(perfiles.RAIZ_APP, "proyectos")
        shutil.rmtree(self.tmp, ignore_errors=True)
