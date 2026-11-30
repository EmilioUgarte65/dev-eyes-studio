# -*- coding: utf-8 -*-
"""Formato `deveyes-dibujo/1`: qué se puede declarar, con errores que dicen exactamente qué corregir."""
from __future__ import annotations

import copy
import difflib
import json
import math
import os
import re

from . import ElementoError

FORMATO = "deveyes-dibujo/1"
MAX_BYTES, MAX_PARTES, MAX_FIGS, MAX_PARTICULAS, MAX_COPIAS = 48_000, 90, 320, 700, 400
COLORES = ("marca marca2 tinta papel blanco negro crema rojo naranja amarillo verde azul celeste morado rosa cafe madera gris acero oro "
           "piel1 piel2 piel3 piel4 piel5 piel6 hoja pasto ladrillo noche espuma latte").split()
FIGURAS = {"rect": 4, "elipse": 4, "circulo": 3, "poligono": 1, "ruta": 1, "linea": 2, "curva": 1, "texto": 4, "estrella": 3, "arco": 6, "raya": 5}
EJEMPLO_FIG = {"rect": '["rect",cx,cy,ancho,alto,{"r":8,"c":"marca"}]', "elipse": '["elipse",cx,cy,rx,ry,{…}]', "circulo": '["circulo",cx,cy,r,{…}]',
               "poligono": '["poligono",[x,y,x,y,…],{…}]', "ruta": '["ruta","M0 0C…Z",{…}]', "linea": '["linea",[x,y,x,y],grosor,{…}]',
               "curva": '["curva",[x,y,x,y,…],grosor,{…}]', "texto": '["texto","Hola",cx,cy,tam,{…}]', "estrella": '["estrella",cx,cy,r,puntas,hundido,{…}]',
               "raya": '["raya",x0,y0,x1,y1,grosor,{…}]', "arco": '["arco",cx,cy,r,ang0,ang1,grosor,{…}]'}
OPC_FIG = {"c", "c2", "ang", "radial", "b", "g", "r", "s", "o", "blur", "rot", "sinlinea", "solido", "regla", "f", "w", "cerrada", "mat", "agujeros", "recorta"}
CANALES = {"x", "y", "rot", "s", "sx", "sy", "a", "rx", "ry", "nivel", "k", "corre"}
OPS = {"osc": (1, 3), "viento": (1, 2), "lin": (1, 1), "fijo": (1, 1), "resorte": (1, 4), "golpe": (1, 4), "pulso": (1, 2), "voz": (1, 1), "clave": (1, 1),
       "sigue": (0, 4), "parpadea": (0, 2), "escalon": (1, 1), "gira": (0, 3)}
EXTRA = {"repite": {"n", "en", "dx", "dy", "de", "a", "r", "desde", "abarca", "gira", "columnas", "curva", "desfase", "letras", "colores", "azar", "azar_rot", "escala"},
         "tela": {"w", "h", "c", "sujeta", "viento"}, "cuerda": {"de", "a", "comba", "grosor", "c", "cadena", "eslabon", "cae", "retraso", "viento", "cuelga", "invisible"},
         "cuelga": {"n", "fig", "letras", "colores", "desde", "hasta", "paso", "viento", "recto", "rigido", "brilla", "c_luz"},
         "brazo": {"de", "a", "largo", "mitad", "codo", "grosor", "c", "recto"}, "liquido": {"forma", "nivel", "c", "c2", "ola", "espuma"},
         "vapor": {"n", "alto", "ancho", "c", "v", "o"}, "emisor": {"forma", "fig", "n", "vida", "c", "desde", "de", "vel", "disp", "g", "roce", "s", "crece", "giro", "rota",
                                                                  "orienta", "luz", "o", "vaiven", "continuo", "rafaga", "en", "hacia", "llega"},
         "cara": {"sep", "r", "y", "estilo", "iris", "c", "cejas", "ceja", "mejillas", "mejilla", "boca", "emocion"}, "morfo": {"de", "a", "c", "c2"},
         "imagen": {"src", "param", "x", "y", "w", "h", "r"}}
FORMAS = {"confeti", "papel", "gota", "chispa", "estrella", "corazon", "circulo", "billete", "hoja", "nota", "astilla", "moneda", "burbuja", "humo"}
PARTE = {"id", "de", "pos", "piv", "rot", "s", "z", "o", "oculta", "fig", "anim", "en_brazo", "ventana", "grueso", "brilla", "nota"} | set(EXTRA) - {"cuelga"}
ARRIBA = {"formato", "id", "descripcion", "etiquetas", "caja", "params", "materiales", "partes", "estados", "sonidos", "anim", "sombra", "ref", "version", "nota"}
ESTADO = {"dur", "todo", "partes", "emite", "rompe", "rompe_en", "trozos", "fuerza", "gravedad", "queda"}
SFX = {"whoosh", "swish", "golpe", "impacto", "boom", "riser", "pop", "clic_ui", "glitch", "cristal", "confeti", "caida"}
_HEX = re.compile(r"^#[0-9a-fA-F]{3}([0-9a-fA-F]{3})?$")
_COLOR = re.compile(r"^(#[0-9a-fA-F]{3,8}|\{c\}|\$?[a-z_]\w*?)([+-]\d+)?(/(0|1|0?\.\d+))?$", re.I)
_ANCLA = re.compile(r"^@([\w-]+)(:-?[\d.]+,-?[\d.]+)?$")


def _parecido(v, op) -> str:
    m = difflib.get_close_matches(str(v), list(op), 1, 0.5)
    return f" ¿Quisiste decir «{m[0]}»?" if m else ""


def _n(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and abs(v) <= 6000


def _num_o_param(v) -> bool:
    return _n(v) or (isinstance(v, str) and v.startswith("$"))


class _V:
    def __init__(self, d):
        self.d, self.e, self.figs, self.part, self.copias = d, [], 0, 0, 0
        self.params = d.get("params") if isinstance(d.get("params"), dict) else {}
        self.ids = {p.get("id") for p in (d.get("partes") if isinstance(d.get("partes"), list) else []) if isinstance(p, dict) and isinstance(p.get("id"), str) and p.get("id")}

    def seguro(self, q, f, *a):
        """Corre una revisión; un tipo inesperado se vuelve error en español, nunca excepción."""
        try:
            f(*a)
        except (TypeError, ValueError, AttributeError, KeyError, IndexError, RecursionError):
            self.mal(q, "hay un valor del tipo equivocado (lista, objeto, número o texto donde no va); revisa esta parte contra la guía")

    def mal(self, q, m):
        if len(self.e) < 30:
            self.e.append(f"{q}: {m}")

    def claves(self, q, d, ok):
        for k in d:
            if k not in ok and not str(k).startswith("_"):
                self.mal(q, f"no conozco «{k}».{_parecido(k, ok)}")

    def color(self, q, v, libre=False):
        if not isinstance(v, str) or not _COLOR.match(v):
            return self.mal(q, f"«{v}» no es un color. Los colores son texto: {', '.join(COLORES)}; con «+2» más claro, «-2» más oscuro, «/0.5» transparente, «#RRGGBB» o «$parametro»")
        m = _COLOR.match(v).group(1)
        if m.startswith("$"):
            if m[1:] not in self.params:
                self.mal(q, f"el parámetro «{m}» no está en «params»")
        elif not m.startswith("#") and m not in COLORES and m != "{c}":
            self.mal(q, f"no existe el color «{m}».{_parecido(m, COLORES)} Hay: {', '.join(COLORES)}")

    def fig(self, q, f, i):
        q = f"{q}, figura {i + 1}"
        self.figs += 1
        if not isinstance(f, list) or not f or f[0] not in FIGURAS:
            t = f[0] if isinstance(f, list) and f else f
            return self.mal(q, f"tipo «{t}» desconocido; hay: {', '.join(FIGURAS)}.{_parecido(t, FIGURAS)}")
        t = f[0]
        a = f[1:]
        o = a[-1] if a and isinstance(a[-1], dict) else {}
        a = a[:-1] if a and isinstance(a[-1], dict) else a
        min_ = {"estrella": 3, "texto": 3, "curva": 1}.get(t, FIGURAS[t])
        if len(a) < min_:
            return self.mal(q, f"le faltan números a «{t}»: {EJEMPLO_FIG[t]}")
        if t in ("poligono", "linea", "curva"):
            if not isinstance(a[0], list) or len(a[0]) < 4 or len(a[0]) % 2 or not all(_n(x) for x in a[0]):
                self.mal(q, f"«{t}» lleva una lista plana de puntos [x,y,x,y,…]: {EJEMPLO_FIG[t]}")
            if len(a) > 1 and not _n(a[1]):
                self.mal(q, "el grosor debe ser número")
        elif t == "ruta":
            if not isinstance(a[0], str) or not re.match(r"^\s*M", a[0]) or re.search(r"[a-y]", a[0].replace("e", "")) or re.search(r"[^MLHVCSQTAZz\d\s,.eE+-]", a[0]):
                self.mal(q, "la ruta usa SOLO comandos SVG en MAYÚSCULAS (M L C Q Z) con coordenadas absolutas, p. ej. \"M-40 0C-40 -60 40 -60 40 0Z\"")
            elif re.search(r"[HVAST]", a[0]):
                self.mal(q, "en la ruta usa solo M, L, C, Q y Z (sin H, V, A, S, T)")
            elif len(re.findall(r"-?\d*\.?\d+", a[0])) % 2:
                self.mal(q, "la ruta tiene un número suelto (van en pares x y)")
        elif t == "texto":
            if not isinstance(a[0], str) or len(a[0]) > 60:
                self.mal(q, "el texto va primero y mide hasta 60 letras: " + EJEMPLO_FIG[t])
            if not all(_num_o_param(x) for x in a[1:4]):
                self.mal(q, "posición y tamaño del texto deben ser números")
        elif not all(_num_o_param(x) for x in a):
            self.mal(q, f"todos los valores de «{t}» son números: {EJEMPLO_FIG[t]}")
        self.claves(q, o, OPC_FIG)
        for k in ("c", "c2", "b"):
            if o.get(k) is not None:
                self.color(q, o[k])
        if o.get("mat") and o["mat"] not in (self.d.get("materiales") or {}):
            self.mal(q, f"no existe el material «{o['mat']}» en «materiales»")
        for k in ("agujeros",):
            for j, h in enumerate(o.get(k) or []):
                self.fig(q + " agujero", h, j)

    def lista_fig(self, q, F):
        if F is None:
            return
        if not isinstance(F, list):
            return self.mal(q, "«fig» es una lista de figuras")
        if F and isinstance(F[0], str):
            return self.mal(q, "«fig» es una lista DE figuras: [[\"circulo\",0,0,50,{…}], …]")
        for i, f in enumerate(F):
            self.fig(q, f, i)

    def canal(self, q, ops):
        if _n(ops):
            return
        if not isinstance(ops, list) or not ops:
            return self.mal(q, "un canal es una operación o lista de operaciones, p. ej. [\"osc\",0.1,0.8]")
        for o in (ops if isinstance(ops[0], list) else [ops]):
            if not isinstance(o, list) or not o or o[0] not in OPS:
                n = o[0] if isinstance(o, list) and o else o
                self.mal(q, f"operación «{n}» desconocida; hay: {', '.join(OPS)}.{_parecido(n, OPS)}")
                continue
            lo, hi = OPS[o[0]]
            if not lo <= len(o) - 1 <= hi:
                self.mal(q, f"«{o[0]}» lleva de {lo} a {hi} valores")
            if o[0] in ("clave", "escalon"):
                K = o[1] if len(o) > 1 else None
                if not isinstance(K, list) or len(K) < 1 or not all(isinstance(x, list) and len(x) == 2 and _n(x[1]) for x in K):
                    self.mal(q, f"«{o[0]}» lleva pares [[tiempo,valor],…]")
                elif any(_n(x[0]) and _n(y[0]) and y[0] < x[0] for x, y in zip(K, K[1:])):
                    self.mal(q, f"los tiempos de «{o[0]}» deben ir en orden")
            elif not all(_n(x) or isinstance(x, str) for x in o[1:]):
                self.mal(q, f"los valores de «{o[0]}» son números")

    def canales(self, q, d, extra=()):
        if not isinstance(d, dict):
            return self.mal(q, "debe ser {canal: operación}")
        for k, v in d.items():
            if k not in CANALES:
                self.mal(q, f"no existe el canal «{k}»; hay: {', '.join(sorted(CANALES))}")
            else:
                self.canal(f"{q}.{k}", v)

    def punto(self, q, v):
        if isinstance(v, list) and len(v) == 2 and all(_n(x) for x in v):
            return
        if isinstance(v, str) and _ANCLA.match(v):
            if _ANCLA.match(v).group(1) not in self.ids:
                self.mal(q, f"el ancla «{v}» no existe (no hay parte con ese id)")
            return
        self.mal(q, "debe ser [x,y] o un ancla como \"@mano\" o \"@mano:10,-20\"")

    def extra(self, q, k, d):
        if k == "imagen" and isinstance(d, str):
            return
        if not isinstance(d, dict):
            return self.mal(q, f"«{k}» debe ser un objeto")
        self.claves(f"{q}.{k}", d, EXTRA[k])
        q = f"{q}.{k}"
        for c in ("c", "c2", "iris", "ceja", "mejilla", "c_luz"):
            if d.get(c) is not None:
                for x in (d[c] if isinstance(d[c], list) else [d[c]]):
                    self.color(q, x)
        for x in d.get("colores") or []:
            self.color(q, x)
        if k == "repite":
            n = d.get("n", len(str(d.get("letras", ""))) or 1)
            if _n(n):
                self.copias += n
                if not 1 <= n <= 80:
                    self.mal(q, "«n» va de 1 a 80")
            if d.get("en") not in (None, "linea", "circulo", "rejilla", "curva", "cilindro"):
                self.mal(q, "«en» puede ser linea, circulo, rejilla, curva o cilindro")
            if d.get("en") == "curva" and not isinstance(d.get("curva"), list):
                self.mal(q, "con en:\"curva\" falta «curva»: [x,y,x,y,…]")
        elif k in ("cuerda", "brazo"):
            for c in ("de", "a"):
                if c not in d:
                    self.mal(q, f"falta «{c}»")
                else:
                    self.punto(f"{q}.{c}", d[c])
            if k == "cuerda" and d.get("cuelga"):
                self.claves(q + ".cuelga", d["cuelga"], EXTRA["cuelga"])
                self.lista_fig(q + ".cuelga", d["cuelga"].get("fig"))
                if not d["cuelga"].get("fig"):
                    self.mal(q + ".cuelga", "falta «fig» (lo que cuelga; su origen 0,0 es donde se amarra)")
                self.copias += d["cuelga"].get("n") or 8 if _n(d["cuelga"].get("n") or 8) else 8
            if k == "brazo" and not _n(d.get("largo", 200)):
                self.mal(q, "«largo» debe ser número")
        elif k == "emisor":
            n = d.get("n", 40)
            if not _n(n) or not 1 <= n <= 240:
                self.mal(q, "«n» va de 1 a 240 partículas")
            else:
                self.part += n
            for fo in (d["forma"] if isinstance(d.get("forma"), list) else [d["forma"]] if d.get("forma") is not None else []):
                if not isinstance(fo, str) or fo not in FORMAS:
                    self.mal(q, f"forma «{fo}» desconocida; hay: {', '.join(sorted(FORMAS))}")
            for k2 in ("desde", "vel"):
                if d.get(k2) is not None and not (isinstance(d[k2], list) and 2 <= len(d[k2]) <= 4 and all(_num_o_param(x) for x in d[k2])):
                    self.mal(q, f"«{k2}» es una lista de números")
            for k2 in ("vida", "disp", "g", "roce", "s", "crece", "giro", "rota", "o", "vaiven", "rafaga", "en", "llega"):
                if d.get(k2) is not None and not _num_o_param(d[k2]):
                    self.mal(q, f"«{k2}» debe ser número")
            if d.get("hacia") is not None and not isinstance(d["hacia"], dict):
                self.mal(q, "«hacia» es {texto, w}")
            self.lista_fig(q, d.get("fig"))
        elif k == "liquido":
            if not isinstance(d.get("forma"), list):
                self.mal(q, "falta «forma»: la figura del recipiente, p. ej. [\"rect\",0,0,120,160,{\"r\":20}]")
            else:
                self.fig(q, d["forma"], 0)
        elif k == "morfo":
            for c in ("de", "a"):
                if not isinstance(d.get(c), list):
                    self.mal(q, f"falta «{c}» (una figura cerrada)")
                else:
                    self.fig(q, d[c], 0)
        elif k == "tela":
            if d.get("sujeta") not in (None, "arriba", "izquierda", "esquinas"):
                self.mal(q, "«sujeta» puede ser arriba, izquierda o esquinas")
        elif k == "cara" and d.get("estilo") not in (None, "puntos", "grandes"):
            self.mal(q, "«estilo» puede ser puntos o grandes")

    def numeros(self):
        """Los campos numéricos de las partes y generadores deben ser números (o $parametro)."""
        NUM = {"rot", "s", "z", "o", "grueso", "comba", "grosor", "eslabon", "retraso", "viento", "largo", "mitad", "codo", "nivel", "ola", "espuma", "alto", "ancho", "v", "dx", "dy", "r",
               "abarca", "columnas", "desfase", "azar", "azar_rot", "escala", "sep", "y", "w", "h", "x", "paso", "hasta"}
        for p in self.d.get("partes") or []:
            if not isinstance(p, dict):
                continue
            q = f"parte «{p.get('id')}»"
            for k in ("rot", "s", "z", "o", "grueso"):
                if p.get(k) is not None and not _num_o_param(p[k]):
                    self.mal(q, f"«{k}» debe ser número")
            for g in EXTRA:
                d = p.get(g)
                if not isinstance(d, dict) or g == "emisor":
                    continue
                for k, v in d.items():
                    if k in NUM and v is not None and not _num_o_param(v) and not (g == "brazo" and k == "grosor" and isinstance(v, list) and len(v) == 2 and all(_n(x) for x in v)):
                        self.mal(f"{q}.{g}", f"«{k}» debe ser número")
                for k in ("n", "letras"):
                    if d.get(k) is not None and not isinstance(d[k], (str, int, float)):
                        self.mal(f"{q}.{g}", f"«{k}» tiene un tipo equivocado")
                if d.get("colores") is not None and not isinstance(d["colores"], list):
                    self.mal(f"{q}.{g}", "«colores» es una lista de colores")
                if g == "repite" and d.get("curva") is not None and not (isinstance(d["curva"], list) and len(d["curva"]) >= 4):
                    self.mal(f"{q}.{g}", "«curva» es [x,y,x,y,…]")
            if p.get("brilla") is not None and not isinstance(p["brilla"], (bool, dict)):
                self.mal(q, "«brilla» es true o {k, halo, c}")
            if p.get("id") is not None and not isinstance(p["id"], str):
                self.mal(q, "«id» debe ser texto")
        for k, t in (("etiquetas", list), ("params", dict), ("materiales", dict), ("estados", dict), ("sonidos", dict), ("anim", dict)):
            if self.d.get(k) is not None and not isinstance(self.d[k], t):
                self.mal(k, "debe ser una lista" if t is list else "debe ser un objeto")
        for k, v in (self.d.get("estados") or {}).items() if isinstance(self.d.get("estados"), dict) else []:
            for c in ("dur", "rompe_en", "trozos", "fuerza", "gravedad"):
                if isinstance(v, dict) and v.get(c) is not None and not _n(v[c]):
                    self.mal(f"estado «{k}»", f"«{c}» debe ser número")

    def ciclos(self, ps):
        """Ninguna parte puede depender de sí misma (padre, brazo, ancla o «sigue»), ni colgar de más de 24 niveles."""
        dep: dict = {}
        for p in ps:
            if not isinstance(p, dict) or not p.get("id"):
                continue
            d = dep.setdefault(p["id"], set())
            for v in (p.get("de"), p.get("en_brazo")):
                if isinstance(v, str):
                    d.add(v)
            for k in ("brazo", "cuerda"):
                if isinstance(p.get(k), dict):
                    for v in (p[k].get("de"), p[k].get("a")):
                        m = _ANCLA.match(v) if isinstance(v, str) else None
                        if m:
                            d.add(m.group(1))
            canales = [p.get("anim") or {}] + [(e.get("partes") or {}).get(p["id"]) or {} for e in (self.d.get("estados") or {}).values() if isinstance(e, dict)]
            for an in canales:
                for ops in (an.values() if isinstance(an, dict) else []):
                    for o in (ops if isinstance(ops, list) and ops and isinstance(ops[0], list) else [ops]):
                        if isinstance(o, list) and o and o[0] == "sigue" and len(o) > 3 and isinstance(o[3], str):
                            d.add(o[3])
        prof: dict = {}

        def baja(x, pila):
            if x in pila:
                self.mal(f"parte «{x}»", "depende de sí misma (" + " → ".join([*pila[pila.index(x):], x]) + "): revisa «de», «en_brazo», las anclas @ y «sigue»")
                return 99
            if x in prof:
                return prof[x]
            if len(pila) > 40:
                return 99
            n = 1 + max([baja(y, [*pila, x]) for y in dep.get(x, ()) if y in dep] or [0])
            prof[x] = n
            return n
        for x in list(dep):
            n = baja(x, [])
            if n >= 99:
                return
            if n > 24:
                return self.mal(f"parte «{x}»", "cuelga de demasiados niveles de padres (máximo 24)")

    def correr(self):
        d = self.d
        self.claves("El dibujo", d, ARRIBA)
        if d.get("formato", FORMATO) != FORMATO:
            self.mal("formato", f"debe ser «{FORMATO}»")
        if not isinstance(d.get("id"), str) or not re.match(r"^[a-z][a-z0-9_]{1,40}$", d["id"]):
            self.mal("id", "falta un nombre corto en minúsculas, p. ej. \"pinata_estrella\"")
        if not isinstance(d.get("descripcion"), str) or len(d["descripcion"].strip()) < 4:
            self.mal("descripcion", "di en pocas palabras qué es (sirve para encontrarlo después)")
        c = d.get("caja", [400, 400])
        if not (isinstance(c, list) and len(c) == 2 and all(_n(x) and 20 <= x <= 3000 for x in c)):
            self.mal("caja", "debe ser [ancho, alto] en unidades; el centro es 0,0")
        for k, v in self.params.items():
            t = v.get("tipo") if isinstance(v, dict) else None
            if t not in (None, "color", "texto", "numero", "imagen"):
                self.mal(f"params.{k}", "«tipo» puede ser color, texto, numero o imagen")
            df = v.get("defecto") if isinstance(v, dict) else v
            if t == "color" or (t is None and isinstance(df, str) and df in COLORES):
                self.color(f"params.{k}", df)
        ps = d.get("partes")
        if not isinstance(ps, list) or not ps:
            return self.mal("partes", "falta la lista de partes")
        if len(ps) > MAX_PARTES:
            self.mal("partes", f"son {len(ps)}; el máximo es {MAX_PARTES}")
        vistos = set()
        for i, p in enumerate(ps):
            if not isinstance(p, dict):
                self.mal(f"parte {i + 1}", "debe ser un objeto")
                continue
            q = f"parte «{p.get('id') or i + 1}»"
            self.claves(q, p, PARTE)
            if not isinstance(p.get("id"), (str, type(None))):
                self.mal(q, "«id» debe ser texto")
                continue
            if p.get("id") in vistos:
                self.mal(q, "hay dos partes con el mismo id")
            vistos.add(p.get("id"))
            if p.get("de") is not None and p["de"] not in self.ids:
                self.mal(q, f"«de» apunta a «{p['de']}», que no existe")
            if p.get("en_brazo") is not None and p["en_brazo"] not in self.ids:
                self.mal(q, f"«en_brazo» apunta a «{p['en_brazo']}», que no existe")
            for k, n in (("pos", 2), ("piv", 2), ("ventana", 4)):
                if p.get(k) is not None and not (isinstance(p[k], list) and len(p[k]) == n and all(_n(x) for x in p[k])):
                    self.mal(q, f"«{k}» lleva {n} números")
            self.lista_fig(q, p.get("fig"))
            if p.get("anim") is not None:
                self.canales(q + ".anim", p["anim"])
            hay = bool(p.get("fig"))
            for k in EXTRA:
                if k in p and k != "cuelga":
                    hay = True
                    self.extra(q, k, p[k])
            if not hay and not any(isinstance(x, dict) and (x.get("de") == p.get("id")) for x in ps) and not p.get("id"):
                self.mal(q, "no dibuja nada (le falta «fig» o un generador como cuerda, tela, emisor, cara…)")
        self.ciclos(ps)
        for k, v in (d.get("estados") or {}).items():
            q = f"estado «{k}»"
            if k not in ("entra", "reposo", "sale") and not re.match(r"^accion:[a-zñáéíóú_]+$", k):
                self.mal(q, "los estados son entra, reposo, sale o accion:<verbo>")
            if not isinstance(v, dict):
                self.mal(q, "debe ser un objeto")
                continue
            self.claves(q, v, ESTADO)
            if v.get("todo") is not None:
                self.canales(q + ".todo", v["todo"])
            for pid, ch in (v.get("partes") or {}).items():
                if pid not in self.ids:
                    self.mal(q, f"mueve la parte «{pid}», que no existe.{_parecido(pid, self.ids)}")
                self.canales(f"{q}.{pid}", ch)
            for j, em in enumerate(v.get("emite") or []):
                self.extra(f"{q}, emite {j + 1}", "emisor", em)
                if isinstance(em, dict) and isinstance(em.get("de"), str):
                    self.punto(f"{q}, emite {j + 1}.de", em["de"])
            for pid in v.get("rompe") or []:
                if pid not in self.ids:
                    self.mal(q, f"rompe la parte «{pid}», que no existe")
        if d.get("anim") is not None:
            self.canales("anim", d["anim"])
        for k, v in (d.get("sonidos") or {}).items():
            if v not in SFX:
                self.mal(f"sonidos.{k}", f"«{v}» no existe; hay: {', '.join(sorted(SFX))}.{_parecido(v, SFX)}")
        self.numeros()
        if self.figs > MAX_FIGS:
            self.mal("costo", f"{self.figs} figuras; el máximo es {MAX_FIGS}")
        if self.part > MAX_PARTICULAS:
            self.mal("costo", f"{self.part} partículas; el máximo es {MAX_PARTICULAS}")
        if self.copias > MAX_COPIAS:
            self.mal("costo", f"{int(self.copias)} copias; el máximo es {MAX_COPIAS}")


def validar(dibujo) -> list[str]:
    if isinstance(dibujo, str):
        try:
            dibujo = json.loads(dibujo)
        except ValueError as ex:
            return [f"No es JSON válido: {ex}"]
    if not isinstance(dibujo, dict):
        return ["El dibujo debe ser un objeto JSON con «id», «descripcion» y «partes»."]
    if _hondo(dibujo) > 14:
        return ["El dibujo tiene listas u objetos demasiado anidados (máximo 14 niveles)."]
    if len(json.dumps(sin_imagenes(dibujo), ensure_ascii=False, default=str)) > MAX_BYTES:
        return [f"El dibujo pesa más de {MAX_BYTES // 1000} KB: simplifícalo (usa «repite» en vez de copiar partes)."]
    if _hondo(dibujo) > 14:
        return ["El dibujo tiene listas u objetos demasiado anidados (máximo 14 niveles)."]
    try:
        v = _V(dibujo)
        v.seguro("El dibujo", v.correr)
    except Exception:                                # nunca una excepción hacia quien lo pidió
        return ["El dibujo tiene valores del tipo equivocado: revisa «params», «partes» y «estados» contra la guía."]
    return v.e


def _hondo(x, n=0) -> int:
    if n > 20:
        return n
    if isinstance(x, dict):
        return max([_hondo(v, n + 1) for v in x.values()] or [n])
    if isinstance(x, list):
        return max([_hondo(v, n + 1) for v in x] or [n])
    return n


def sin_imagenes(x):
    if isinstance(x, dict):
        return {k: sin_imagenes(v) for k, v in x.items()}
    if isinstance(x, list):
        return [sin_imagenes(v) for v in x]
    return "data:…" if isinstance(x, str) and x.startswith("data:image") else x


def normalizar(dibujo, *, base_dir: str | None = None) -> dict:
    """Dibujo válido y autosuficiente (imágenes incrustadas). Lanza ElementoError."""
    if isinstance(dibujo, str):
        try:
            dibujo = json.loads(dibujo)
        except ValueError as ex:
            raise ElementoError(f"No es JSON válido: {ex}")
    e = validar(dibujo)
    if e:
        raise ElementoError(e)
    d = copy.deepcopy(dibujo)
    d["formato"] = FORMATO
    for k, v in (d.get("params") or {}).items():
        if isinstance(v, dict) and v.get("tipo") == "imagen" and v.get("defecto"):
            from ..pieza import _imagen
            v["defecto"] = _imagen(v["defecto"], base_dir, 900)
    return d


def parametros(dibujo: dict) -> dict:
    """{nombre: {tipo, defecto}} de un dibujo, con el tipo deducido si no se dijo."""
    out = {}
    for k, v in (dibujo.get("params") or {}).items():
        df = v.get("defecto") if isinstance(v, dict) else v
        t = (v.get("tipo") if isinstance(v, dict) else None) or ("numero" if _n(df) else "color" if isinstance(df, str) and (_HEX.match(df) or df.split("+")[0].split("-")[0] in COLORES)
                                                                 else "imagen" if isinstance(df, str) and df.startswith("data:") else "texto")
        out[k] = {"tipo": t, "defecto": df}
    return out


def variante(dibujo_o_ref, cambios: dict) -> dict:
    """Copia con cambios: {"params": {...}, "colores": {"rojo": "azul"}, "id": ..., "descripcion": ..., "escala": 1.2, "partes": {id: {...}}, "quita": [ids]}."""
    if isinstance(dibujo_o_ref, str) and not dibujo_o_ref.lstrip().startswith("{"):
        from . import almacen
        d = almacen.cargar(dibujo_o_ref)
    else:
        d = normalizar(dibujo_o_ref)
    d = copy.deepcopy(d)
    d.pop("ref", None)
    c = dict(cambios or {})
    for k, v in (c.pop("params", None) or {}).items():
        ps = d.setdefault("params", {})
        if isinstance(ps.get(k), dict):
            ps[k]["defecto"] = v
        else:
            ps[k] = v
    mapa = c.pop("colores", None) or {}
    if mapa:
        def cambia(x):
            if isinstance(x, dict):
                return {k: cambia(v) for k, v in x.items()}
            if isinstance(x, list):
                return [cambia(v) for v in x]
            if isinstance(x, str):
                m = re.match(r"^(#[0-9a-fA-F]{3,8}|[a-z]+\d?)([+-]\d+)?(/[\d.]+)?$", x)
                if m and m.group(1) in mapa:
                    return mapa[m.group(1)] + (m.group(2) or "") + (m.group(3) or "")
            return x
        for k in ("partes", "materiales", "estados", "params"):
            if k in d:
                d[k] = cambia(d[k])
    for pid, cm in (c.pop("partes", None) or {}).items():
        for p in d["partes"]:
            if p.get("id") == pid:
                p.update(cm)
    q = set(c.pop("quita", None) or [])
    if q:
        d["partes"] = [p for p in d["partes"] if p.get("id") not in q]
    if "escala" in c:
        k = float(c.pop("escala")) or 1.0
        d["caja"] = [x / k for x in d.get("caja", [400, 400])]
    d.update(c)
    return normalizar(d)


def imagen_ok(v, base_dir=None) -> bool:
    return isinstance(v, str) and (v.startswith("data:image") or os.path.isfile(v if os.path.isabs(v) else os.path.join(base_dir or os.getcwd(), v)))
