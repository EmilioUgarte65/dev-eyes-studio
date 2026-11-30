# -*- coding: utf-8 -*-
"""Interfaz común de los perfiles de análisis y el armado del MAPA DE CONTENIDO.

Un perfil dice:
  * `etapas`: qué etapas corre (además de la base: escenas, movimiento, tramos muertos, recorte, audio y BPM);
  * `etiquetas`: lista propia para CLIP (id en español que ve la IA + frases en inglés), con su clase
    (clave | accion | neutra | evitar) y su peso sobre la puntuación de toma;
  * `reglas_ocr`: patrones de texto en pantalla que confirman una etiqueta (mandan sobre CLIP);
  * `extras`: qué más va al mapa (voz, caras, ambiente, lentos, fuertes, estables).

`Perfil.aplicar(medio, contenido)` etiqueta cada segundo, arma tramos, anota los segmentos (etq, conf, punt
ponderada, evitar) y devuelve las líneas del mapa, p. ej.
    "186-210 abrir sobre o cartas .82 «ELIGE UNO»"      (segundos del archivo fuente)
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

import numpy as np

CLASES = ("clave", "accion", "neutra", "evitar")


@dataclass(frozen=True)
class Etiqueta:
    id: str                       # nombre corto en español (lo ve la IA)
    prompts: tuple = ()           # frases en inglés para CLIP (vacío = solo por OCR)
    clase: str = "neutra"         # clave | accion | neutra | evitar
    peso: float = 1.0             # multiplica la puntuación de toma de los segmentos con esta etiqueta


@dataclass(frozen=True)
class ReglaOCR:
    etiqueta: str
    patrones: tuple               # regex sobre cada texto normalizado (MAYÚSCULAS, sin acentos ni espacios)
    minimo: int = 1               # cuántos patrones distintos deben aparecer en la misma pantalla
    alto_min: float = 0.0         # alto mínimo del texto (fracción del alto del cuadro): títulos, no el HUD
    momentaneo: bool = False      # vale solo ±1 s alrededor de la lectura (combo, título de nivel), no toda la pantalla


@dataclass
class Perfil:
    id: str
    nombre: str
    chip: str                     # texto del chip en la conversación
    plantilla: str                # plantilla del plan: epico | comercial | ejecutivo
    etapas: tuple
    etiquetas: tuple
    reglas_ocr: tuple = ()
    extras: tuple = ()
    descripcion: str = ""         # qué busca este perfil (va en la leyenda del mapa)
    preguntas: tuple = ()         # lo propio que la entrevista debe averiguar para este tipo
    estatico_util: bool = False   # diapositivas / pantallas fijas NO son tramos muertos
    max_lineas: int = 36          # por video (se recortan primero los tramos neutros más cortos)
    min_tramo: float = 2.0
    conf_dudosa: float = 0.45
    params: dict = field(default_factory=dict)
    posproceso: object = None     # f(tramos) -> tramos: eventos compuestos propios del perfil
    # ------------------------------------------------------------------ utilidades
    @property
    def por_id(self) -> dict:
        return {e.id: e for e in self.etiquetas}

    def clase(self, etq: str) -> str:
        e = self.por_id.get(etq)
        return e.clase if e else "neutra"

    # ------------------------------------------------------------------ línea de tiempo por segundo
    def linea_tiempo(self, cont: dict) -> dict | None:
        """{"t": [...], "etq": [...], "conf": [...], "ocr": [textos por segundo], "fuente": ["clip"|"ocr"]}"""
        et = cont.get("etapas") or {}
        vis, ocr = et.get("vision"), et.get("ocr")
        clip_etqs = [e for e in self.etiquetas if e.prompts]
        emb = None
        if vis and vis.get("emb"):
            try:
                emb = np.load(vis["emb"]).astype(np.float32)
            except (OSError, ValueError):
                emb = None
        n = len(emb) if emb is not None else int((ocr or {}).get("n") or 0)
        if not n:
            return None
        fps = float((vis or ocr or {}).get("fps") or 1.0)
        P = None
        if emb is not None and clip_etqs:
            from videostudio.analysis.etapas import vision as V
            txt = V.embeber_textos([list(e.prompts) for e in clip_etqs])
            P = V.probabilidades(emb, txt)
            if n >= 3:   # suavizado de 3 s
                P = (np.vstack([P[:1], P[:-1]]) + P + np.vstack([P[1:], P[-1:]])) / 3
        # OCR vigente en cada segundo: la última lectura (<= 12 s) de una pantalla parecida
        ocr_i: list[list] = [[] for _ in range(n)]
        dist = [99] * n   # segundos desde la lectura OCR vigente
        if ocr:
            muestras = ocr.get("muestras") or []
            idx = [min(n - 1, int(round(t * fps))) for t, _ in muestras]
            k = -1
            for i in range(n):
                while k + 1 < len(idx) and idx[k + 1] <= i:
                    k += 1
                if k < 0 or i - idx[k] > 16 * fps:
                    continue
                if emb is not None and i != idx[k] and float(emb[i] @ emb[idx[k]]) < 0.88:
                    continue
                ocr_i[i] = muestras[k][1]
                dist[i] = (i - idx[k]) / fps
            for k, i0 in enumerate(idx):   # 1 s antes de la lectura también (el texto ya estaba)
                if i0 > 0 and dist[i0 - 1] > 1:
                    ocr_i[i0 - 1], dist[i0 - 1] = muestras[k][1], 1
        etq, conf, fuente = [], [], []
        ids = [e.id for e in clip_etqs]
        for i in range(n):
            ev = self.evento_ocr(ocr_i[i], dist[i])
            if ev:
                c = float(P[i, ids.index(ev)]) if (P is not None and ev in ids) else 0.0
                etq.append(ev); conf.append(max(0.9, c)); fuente.append("ocr")
            elif P is not None:
                j = int(P[i].argmax())
                etq.append(ids[j]); conf.append(float(P[i, j])); fuente.append("clip")
            else:
                etq.append(None); conf.append(0.0); fuente.append("")
        etq = _moda(etq, 5, [f == "ocr" for f in fuente])
        return {"fps": fps, "etq": etq, "conf": conf, "ocr": ocr_i, "fuente": fuente}

    def evento_ocr(self, textos: list, dist: float = 0.0) -> str | None:
        if not textos or not self.reglas_ocr:
            return None
        norm = [(normalizar(t[0]), t[2]) for t in con_renglones(textos)]
        for r in self.reglas_ocr:
            if r.momentaneo and dist > 1:
                continue
            hits = sum(1 for p in r.patrones if any(re.search(p, s) and h >= r.alto_min for s, h in norm))
            if hits >= r.minimo:
                return r.etiqueta
        return None

    # ------------------------------------------------------------------ tramos
    def tramos(self, lt: dict) -> list[dict]:
        etq, conf, fps = lt["etq"], lt["conf"], lt["fps"]
        runs = []
        for i, e in enumerate(etq):
            if runs and runs[-1]["etq"] == e:
                runs[-1]["i1"] = i + 1
            else:
                runs.append({"etq": e, "i0": i, "i1": i + 1})
        # tramos cortos: se pegan al anterior (o al siguiente si es el primero)
        min_n = max(1, int(round(self.min_tramo * fps)))
        out = []
        for r in runs:
            if r["etq"] is None:
                continue
            por_ocr = "ocr" in lt["fuente"][r["i0"]:r["i1"]]
            corto = r["i1"] - r["i0"] < min_n and self.clase(r["etq"]) != "evitar" and not por_ocr
            if corto and out:
                out[-1]["i1"] = r["i1"]
            elif out and out[-1]["etq"] == r["etq"]:
                out[-1]["i1"] = r["i1"]
            else:
                out.append(dict(r))
        # juego/acción genérica alternando en trozos cortos -> un solo tramo con la etiqueta dominante
        fus = []
        for r in out:
            if fus and fus[-1]["etq"] == r["etq"]:
                fus[-1]["i1"] = r["i1"]
            elif (fus and self.clase(r["etq"]) in ("neutra", "accion") and self.clase(fus[-1]["etq"]) in ("neutra", "accion")
                    and min(r["i1"] - r["i0"], fus[-1]["i1"] - fus[-1]["i0"]) < 6 * fps):
                a, b = fus[-1], r
                dom = a["etq"] if a["i1"] - a["i0"] >= b["i1"] - b["i0"] else b["etq"]
                fus[-1] = {"etq": dom, "i0": a["i0"], "i1": b["i1"]}
            else:
                fus.append(r)
        for r in fus:
            sl = slice(r["i0"], r["i1"])
            cs = [c for c, e in zip(lt["conf"][sl], etq[sl]) if e == r["etq"]]
            r["conf"] = round(float(np.mean(cs)) if cs else 0.0, 2)
            r["t0"], r["t1"] = r["i0"] / fps, r["i1"] / fps
            r["ocr"] = self._textos_tramo(lt["ocr"][sl], r["etq"])
            r["_todos"] = sorted({t[0] for tx in lt["ocr"][sl] for t in (tx or [])})   # para el posproceso
            r["fuente"] = "ocr" if "ocr" in lt["fuente"][sl] else "clip"
            r["clase"] = self.clase(r["etq"])
        return fus

    def _textos_tramo(self, ocr_sl: list, etq: str) -> list[str]:
        cands = {}
        regla = next((r for r in self.reglas_ocr if r.etiqueta == etq), None)
        for textos in ocr_sl:
            for t, c, h, _cx, _cy in con_renglones(textos or []):
                s = normalizar(t)
                if len(s) < 4 or sum(ch.isdigit() for ch in s) > len(s) / 2:
                    continue
                p = h * c + (0.2 if regla and any(re.search(x, s) for x in regla.patrones) else 0)
                if s not in cands or cands[s][0] < p:
                    cands[s] = (p, t.strip())
        mejores = sorted(cands.values(), key=lambda x: -x[0])[:2]
        return [m[1][:24] for m in mejores]

    # ------------------------------------------------------------------ aplicar a un medio del análisis
    def aplicar(self, medio: dict, cont: dict) -> dict:
        """Anota los segmentos del medio y devuelve {"lineas": [...], "tramos": [...], "resumen": {...}}."""
        a = medio.get("analisis") or {}
        segs = a.get("segmentos") or []
        if self.estatico_util:
            _estaticos_utiles(a)
        lt = self.linea_tiempo(cont)
        if lt:
            _vacias_con_presencia(lt, cont.get("etapas") or {})
        tramos = self.tramos(lt) if lt else []
        if self.posproceso and tramos:
            tramos = self.posproceso(tramos)
        if lt:
            self._anotar_segmentos(segs, lt)
        lineas = [(r["t0"], self._linea(r), r) for r in tramos]
        # recorte a max_lineas: fuera primero lo neutro/acción más corto
        if len(lineas) > self.max_lineas:
            quitables = sorted((x for x in lineas if x[2]["clase"] in ("neutra", "accion")),
                               key=lambda x: x[2]["t1"] - x[2]["t0"])
            sobran = len(lineas) - self.max_lineas
            fuera = {id(x) for x in quitables[:sobran]}
            lineas = [x for x in lineas if id(x) not in fuera]
        extra = []
        et = cont.get("etapas") or {}
        for ex in self.extras:
            fn = EXTRAS.get(ex)
            if fn:
                extra += fn(self, medio, et)
        todas = [x[1] for x in sorted(lineas, key=lambda x: x[0])] + extra
        resumen = {}
        for r in tramos:
            if r["clase"] in ("clave", "evitar"):
                resumen[r["etq"]] = resumen.get(r["etq"], 0) + 1
        return {"lineas": todas, "tramos": [{k: (round(v, 1) if isinstance(v, float) else v)
                                              for k, v in r.items() if k not in ("i0", "i1", "_todos")} for r in tramos],
                "resumen": resumen}

    def _linea(self, r: dict) -> str:
        s = f"{r['t0']:.0f}-{r['t1']:.0f} {r['etq']} {_c(r['conf'])}"
        if r["ocr"]:
            s += " «" + " / ".join(r["ocr"]) + "»"
        if r["clase"] == "evitar":
            s += " EVITAR"
        elif r["conf"] < self.conf_dudosa and r["fuente"] == "clip":
            s += " ?"
        return s

    def _anotar_segmentos(self, segs: list, lt: dict):
        fps, n = lt["fps"], len(lt["etq"])
        for s in segs:
            i0, i1 = int(s["t0"] * fps), max(int(s["t0"] * fps) + 1, int(np.ceil(s["t1"] * fps)))
            ets = [e for e in lt["etq"][i0:min(i1, n)] if e]
            if not ets:
                continue
            dom = max(set(ets), key=ets.count)
            frac = ets.count(dom) / len(ets)
            cs = [c for c, e in zip(lt["conf"][i0:i1], lt["etq"][i0:i1]) if e == dom]
            s["etq"] = dom
            s["etq_conf"] = round(float(np.mean(cs)) * frac, 2)
            e = self.por_id.get(dom)
            s.setdefault("punt_base", s.get("punt", 0))
            base = s["punt_base"]
            if e and e.clase == "evitar" and frac >= 0.5:
                s["evitar"] = dom
                s["punt"] = round(base * 0.05, 2)
            elif e:
                s.pop("evitar", None)
                s["punt"] = round(min(1.0, base * (1 + (e.peso - 1) * frac)), 2)


# "pantalla vacía" (fondo liso, pantalla en negro) NO es EVITAR si en ese momento hay voz o una cara: en una
# entrevista con fondo liso es justo el contenido (antes podía descartar un video completo)
VACIAS = ("pantalla vacía",)
CON_PRESENCIA = "fondo liso con voz o persona"


def presencia(etapas: dict, n: int, fps: float) -> list[bool]:
    """Por segundo (índices de la línea de tiempo): ¿hay voz (palabras de whisper) o una cara?"""
    out = [False] * n
    for a, b, _w in (etapas.get("voz") or {}).get("palabras") or []:
        for i in range(max(0, int((a - 0.5) * fps)), min(n, int(np.ceil((b + 0.5) * fps)))):
            out[i] = True
    ca = etapas.get("caras") or {}
    cada = float(ca.get("cada") or 2)
    for t, caras in ca.get("muestras") or []:
        if caras:
            for i in range(max(0, int(t * fps)), min(n, int(np.ceil((t + cada) * fps)))):
                out[i] = True
    return out


def _vacias_con_presencia(lt: dict, etapas: dict):
    etq = lt["etq"]
    if not any(e in VACIAS for e in etq):
        return
    pres = presencia(etapas, len(etq), lt["fps"])
    for i, e in enumerate(etq):
        if e in VACIAS and pres[i]:
            etq[i] = CON_PRESENCIA        # neutra (no es etiqueta del perfil): ni EVITAR ni momento clave


def _c(x: float) -> str:
    return f"{x:.2f}"[1:] if x < 1 else "1"


def _moda(etq: list, ventana: int, fijos: list | None = None) -> list:
    """Filtro de moda (quita parpadeos de CLIP); las posiciones `fijos` (confirmadas por OCR) no se tocan."""
    if len(etq) < ventana:
        return etq
    h = ventana // 2
    out = []
    for i in range(len(etq)):
        if fijos and fijos[i]:
            out.append(etq[i])
            continue
        v = [e for e in etq[max(0, i - h): i + h + 1] if e]
        cnt = {x: v.count(x) for x in set(v)}
        mejor = max(cnt.values()) if cnt else 0
        out.append(etq[i] if not cnt or cnt.get(etq[i], 0) == mejor else max(cnt, key=cnt.get))
    return out


def con_renglones(textos: list) -> list:
    """Las lecturas + cada renglón armado con las cajas de la misma altura (el OCR parte "NIVEL" y "1-7" en dos
    cajas cuando hay mucho espacio entre letras)."""
    if len(textos) < 2:
        return list(textos)
    grupos: list[list] = []
    for t in sorted(textos, key=lambda x: (x[4], x[3])):
        g = next((g for g in grupos if abs(g[0][4] - t[4]) < 0.025 and abs(g[0][2] - t[2]) < 0.35 * max(g[0][2], t[2])), None)
        if g is None:
            grupos.append([t])
        else:
            g.append(t)
    extra = []
    for g in grupos:
        if len(g) > 1:
            g.sort(key=lambda x: x[3])
            extra.append([" ".join(x[0] for x in g), min(x[1] for x in g), max(x[2] for x in g),
                          round(sum(x[3] for x in g) / len(g), 2), g[0][4]])
    return list(textos) + extra


def normalizar(t: str) -> str:
    t = unicodedata.normalize("NFD", str(t).upper())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^A-Z0-9]", "", t)


def _estaticos_utiles(a: dict):
    """En tutoriales y presentaciones una pantalla fija es contenido: se quitan de `muertos` (solo las
    estáticas, no las negras) y sus segmentos vuelven a ser elegibles."""
    if a.get("_estaticos_utiles"):
        return
    a["muertos"] = [m for m in a.get("muertos", []) if m.get("tipo") != "estatico"]
    for s in a.get("segmentos", []):
        if s.get("muerto") == "estatico":
            s["muerto"] = None
            s["fija"] = True
            s["punt"] = round(max(s.get("punt", 0), 0.35 + 0.3 * s.get("nit", 0)), 2)
    a["_estaticos_utiles"] = True


def _fmt_tramos(tr: list, maximo: int = 8, dec: int = 0) -> str:
    return ", ".join(f"{a:.{dec}f}-{b:.{dec}f}" for a, b in tr[:maximo]) + (f" (+{len(tr) - maximo})" if len(tr) > maximo else "")


# ---------------------------------------------------------------------------------- extras del mapa
def _x_voz(p: Perfil, medio: dict, et: dict) -> list[str]:
    v = et.get("voz")
    if not v or not v.get("palabras"):
        return ["voz: sin habla detectada"] if v else []
    dur = float(medio.get("dur") or 0) or 1
    largos = [s for s in v.get("silencios", []) if s[1] - s[0] >= 1.5]
    out = [f"voz: {v.get('voz_s', 0):.0f} s hablados de {dur:.0f}; muletillas {len(v.get('muletillas', []))}"
           + (f" (quitar: {_fmt_tramos([m[:2] for m in v['muletillas']], 6, 1)})" if v.get("muletillas") else "")
           + (f"; silencios largos (cortar): {_fmt_tramos(largos, 8, 1)}" if largos else "")]
    for a, b, txt, _pt in v.get("frases", [])[:6]:
        out.append(f"frase {a:.1f}-{b:.1f} «{txt[:90]}»")
    return out


def _x_caras(p: Perfil, medio: dict, et: dict) -> list[str]:
    c = et.get("caras")
    if not c or not c.get("muestras"):
        return []
    cada = float(c.get("cada") or 2)
    runs = []
    for t, caras in c["muestras"]:
        if caras:
            h = caras[0][3]
            tipo = "primer plano" if h >= 0.22 else ("plano medio" if h >= 0.1 else "plano abierto")
            if len(caras) >= 4:
                tipo = "grupo"
            cx = caras[0][0]
        else:
            tipo, cx = None, None
        if runs and runs[-1][2] == tipo and t - runs[-1][1] <= cada + 0.1:
            runs[-1][1] = t + cada
            if cx is not None:
                runs[-1][3].append(cx)
        else:
            runs.append([t, t + cada, tipo, [cx] if cx is not None else []])
    runs = [r for r in runs if r[2] and r[1] - r[0] >= 3]
    if not runs:
        return ["caras: ninguna"]
    partes = [f"{a:.0f}-{b:.0f} {t}" + (f" x{np.median(xs):.2f}" if "redes" == p.id and xs else "")
              for a, b, t, xs in runs[:12]]
    return ["caras: " + ", ".join(partes) + (f" (+{len(runs) - 12})" if len(runs) > 12 else "")]


def _x_ambiente(p: Perfil, medio: dict, et: dict) -> list[str]:
    am = et.get("ambiente")
    if not am:
        return []
    out = []
    if am.get("aplausos"):
        out.append("aplausos: " + _fmt_tramos(am["aplausos"], 8))
    if am.get("picos"):
        out.append("picos de energía: " + ", ".join(f"{t:.0f}" for t, _d in am["picos"][:8]))
    return out


def _x_lentos(p: Perfil, medio: dict, et: dict) -> list[str]:
    segs = [s for s in (medio.get("analisis") or {}).get("segmentos", []) if not s.get("muerto")]
    tr = []
    for s in segs:
        if s.get("mov", 1) < 0.12 and not s.get("fija"):
            if tr and s["t0"] - tr[-1][1] < 0.5:
                tr[-1][1] = s["t1"]
            else:
                tr.append([s["t0"], s["t1"]])
    tr = [t for t in tr if t[1] - t[0] >= 4]
    return ["lento (acelerar x2-x4): " + _fmt_tramos(tr, 10)] if tr else []


def _x_fuertes(p: Perfil, medio: dict, et: dict) -> list[str]:
    segs = [s for s in (medio.get("analisis") or {}).get("segmentos", []) if not s.get("muerto") and not s.get("evitar")]
    top = sorted(segs, key=lambda s: -s.get("punt", 0))[:6]
    if not top:
        return []
    return ["momentos más fuertes: " + ", ".join(f"{s['t0']:.0f}-{s['t1']:.0f}" for s in sorted(top, key=lambda s: s["t0"]))]


def _x_estables(p: Perfil, medio: dict, et: dict) -> list[str]:
    segs = [s for s in (medio.get("analisis") or {}).get("segmentos", []) if not s.get("muerto") and not s.get("evitar")]
    top = sorted((s for s in segs if s.get("mov", 1) < 0.5), key=lambda s: -(s.get("nit", 0) + 0.5 * s.get("punt", 0)))[:6]
    return ["tomas estables y nítidas: " + ", ".join(f"{s['t0']:.0f}-{s['t1']:.0f}" for s in sorted(top, key=lambda s: s["t0"]))] if top else []


def _x_cursor(p: Perfil, medio: dict, et: dict) -> list[str]:
    c = et.get("cursor")
    if not c:
        return []
    out = []
    if c.get("clics"):
        out.append("clics (zoom ahí): " + ", ".join(f"{k['t']:.1f} ({k['x']:.2f},{k['y']:.2f})" for k in c["clics"][:12])
                   + (f" (+{len(c['clics']) - 12})" if len(c["clics"]) > 12 else ""))
    if c.get("movimientos"):
        out.append("cursor moviéndose: " + _fmt_tramos([m[:2] for m in c["movimientos"]], 10, 1))
    return out


EXTRAS = {"voz": _x_voz, "caras": _x_caras, "ambiente": _x_ambiente, "lentos": _x_lentos,
          "fuertes": _x_fuertes, "estables": _x_estables, "cursor": _x_cursor}
