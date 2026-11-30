# -*- coding: utf-8 -*-
"""Interacciones entre actores de una escena compuesta (docs/interacciones.md).

El guion trae `interacciones`: prediseñadas ("chocar_manos", "pasar_objeto", "abrazo"…), miradas y seguimiento,
parenting de objetos a huesos y reglas "cuando… entonces…". También texto en lenguaje alto ("M le pasa la moneda
a N y N celebra"), que `interpretar` convierte a esas formas.

El compositor llama a `expandir(...)` con todos los disparadores YA resueltos a tiempos (las reglas de colisión,
proximidad, fin de animación o frase de globo se resuelven con una primera pasada: `resolver_disparadores`).
Todo sale como keyframes, acciones, IK con ventana (`params.ik` de rig2d: lo interpreta core/motor.js) y
comportamientos deterministas (pegar, arco, encarar, perseguir, huir): editable y reproducible por t.
"""
from __future__ import annotations

import math
import re

PREDISENADAS = ("chocar_manos", "pasar_objeto", "lanzar_objeto", "abrazo", "apreton", "empujon", "persecucion", "baile")
ALIAS = {"chocar": "chocar_manos", "chocar_los_cinco": "chocar_manos", "high_five": "chocar_manos", "choque": "chocar_manos",
         "pasar": "pasar_objeto", "dar": "pasar_objeto", "entregar": "pasar_objeto", "lanzar": "lanzar_objeto",
         "abrazar": "abrazo", "apreton_de_manos": "apreton", "saludo_de_mano": "apreton", "dar_la_mano": "apreton",
         "empujar": "empujon", "perseguir": "persecucion", "bailar": "baile", "baile_en_pareja": "baile"}
DISPARADORES = ("t", "beat", "colision", "toca", "proximidad", "fin", "globo", "impacto")
ACCIONES_REGLA = ("hace", "hacia", "entra", "sale", "sonido", "particulas", "camara", "globo", "mira", "aparece")


def _f(v, d):
    try:
        return float(v) if v is not None and not isinstance(v, bool) else float(d)
    except (TypeError, ValueError):
        return float(d)


# ------------------------------------------------------------------ lenguaje alto
_N = r"([\wÁÉÍÓÚÑáéíóúñ:]+)"


def interpretar(texto: str) -> list[dict]:
    """"M le pasa la moneda a N y N celebra" → [{"tipo": "pasar_objeto", "de": "M", "a": "N", "objeto": "moneda",
    "luego": [{"quien": "N", "hace": "celebrar"}]}]. Reconoce: chocar manos, pasar/dar/lanzar algo, abrazar, darse la
    mano, empujar, perseguir, bailar con, mirar a, seguir a, huir de y "cuando X toca a Y, Y <verbo>"."""
    out = []
    for frase in re.split(r"\.(?=\s|$)|[;\n]+", texto or ""):
        f = frase.strip()
        if not f:
            continue
        tm = re.search(r"(?:a los|en el segundo|en)\s+([\d.]+)\s*(?:s|seg|segundos)?\b", f)
        t = float(tm.group(1)) if tm else None
        f2 = re.sub(r"(?:a los|en el segundo)\s+[\d.]+\s*(?:s|seg|segundos)?", "", f).strip()
        luego = []
        m_l = re.search(r"\by\s+" + _N + r"\s+(celebra|salta|saluda|baila|festeja|asiente|se ríe|se rie)\b", f2)
        if m_l:
            verbo = {"salta": "saltar", "saluda": "saludar", "baila": "bailar", "asiente": "asentir"}.get(m_l.group(2), "celebrar")
            luego.append({"quien": m_l.group(1), "hace": verbo})
            f2 = f2[:m_l.start()].strip()
        it = None
        m = re.match(r"cuando\s+" + _N + r"\s+(?:toca|choca con|llega a|alcanza)\s+(?:a\s+)?" + _N + r"\s*,?\s*" + _N + r"\s+(\w+)", f2, re.I)
        if m:
            verbo = {"salta": "saltar", "saluda": "saludar", "celebra": "celebrar", "cae": "caer", "baila": "bailar"}.get(m.group(4), m.group(4))
            out.append({"cuando": {"colision": [m.group(1), m.group(2)]}, "entonces": [{"quien": m.group(3), "hace": verbo}]})
            continue
        for pat, tipo in (
            (_N + r"\s+y\s+" + _N + r"\s+(?:se\s+)?(?:chocan|choca)\s+(?:las\s+manos|los\s+cinco)", "chocar_manos"),
            (_N + r"\s+(?:le\s+)?choca\s+(?:las\s+manos|los\s+cinco)\s+(?:a|con)\s+" + _N, "chocar_manos"),
            (_N + r"\s+y\s+" + _N + r"\s+se\s+abrazan", "abrazo"),
            (_N + r"\s+abraza\s+a\s+" + _N, "abrazo"),
            (_N + r"\s+y\s+" + _N + r"\s+se\s+(?:dan|estrechan)\s+la\s+mano", "apreton"),
            (_N + r"\s+(?:le\s+)?(?:da|estrecha)\s+la\s+mano\s+a\s+" + _N, "apreton"),
            (_N + r"\s+empuja\s+a\s+" + _N, "empujon"),
            (_N + r"\s+persigue\s+a\s+" + _N, "persecucion"),
            (_N + r"\s+y\s+" + _N + r"\s+bailan", "baile"),
            (_N + r"\s+baila\s+con\s+" + _N, "baile"),
        ):
            m = re.search(pat, f2, re.I)
            if m:
                it = {"tipo": tipo, "entre": [m.group(1), m.group(2)]}
                break
        if not it:
            m = re.search(_N + r"\s+(?:le\s+)?(pasa|da|entrega|lanza|avienta|tira)\s+(?:la|el|una|un|su)?\s*([\wñ]+)\s+a\s+" + _N, f2, re.I)
            if m:
                it = {"tipo": "lanzar_objeto" if m.group(2) in ("lanza", "avienta", "tira") else "pasar_objeto",
                      "de": m.group(1), "a": m.group(4), "objeto": m.group(3)}
        if not it:
            m = re.search(_N + r"\s+(mira|sigue|huye de|se aleja de)\s+(?:a\s+)?" + _N, f2, re.I)
            if m:
                clave = {"mira": "mira", "sigue": "sigue"}.get(m.group(2), "huye")
                it = {clave: m.group(1), ("de" if clave == "huye" else "a"): m.group(3)}
        if it:
            if t is not None:
                it["t"] = t
            if luego:
                it["luego"] = luego
            out.append(it)
    return out


def normalizar(lista) -> list[dict]:
    """Textos → dicts; alias de tipos; "entre" a partir de de/a. Conserva el orden (cada una lleva su `id`)."""
    out = []
    for x in lista or []:
        its = interpretar(x) if isinstance(x, str) else [dict(x)] if isinstance(x, dict) else []
        for it in its:
            tp = it.get("tipo")
            if tp:
                tp = ALIAS.get(str(tp).lower().replace(" ", "_"), str(tp).lower().replace(" ", "_"))
                it["tipo"] = tp
            if tp in PREDISENADAS and not it.get("entre") and it.get("de") and it.get("a"):
                it["entre"] = [it["de"], it["a"]]
            it.setdefault("id", f"i{len(out) + 1}")
            out.append(it)
    return out


# ------------------------------------------------------------------ disparadores (primera pasada)
def necesita_pasada(lista: list[dict]) -> bool:
    """¿Hay reglas cuyo disparador depende de la escena ya compuesta (colisión, proximidad, fin, globo)?"""
    return any(isinstance(it.get("cuando"), dict) and any(k in it["cuando"] for k in ("colision", "toca", "proximidad", "fin", "globo"))
               for it in lista)


def _x_en(kfs: list, prop: str, t: float, defecto: float) -> float:
    ks = sorted((k for k in kfs or [] if k.get(prop) is not None), key=lambda k: k["t"])
    if not ks:
        return defecto
    if t <= ks[0]["t"]:
        return float(ks[0][prop])
    for a, b in zip(ks, ks[1:]):
        if t < b["t"]:
            u = (t - a["t"]) / max(1e-6, b["t"] - a["t"])
            u = u * u * (3 - 2 * u) if a.get("ease", "suave") != "lineal" else u
            return float(a[prop]) + (float(b[prop]) - float(a[prop])) * u
    return float(ks[-1][prop])


def resolver_disparadores(lista: list[dict], esc: dict, informe: dict, avisos: list) -> list[dict]:
    """Con la escena de la primera pasada, cambia cada `cuando` por su tiempo: {"t": te} (o la quita si nunca pasa)."""
    acts = {a.get("id"): a for a in esc.get("actores") or []}
    dur = float(esc.get("duracion") or 12)

    def caja(aid, t):
        a = acts.get(aid)
        if not a:
            return None
        x = _x_en(a.get("keyframes"), "x", t, a.get("x", 0))
        y = _x_en(a.get("keyframes"), "y", t, a.get("y", 0))
        p = a.get("params") or {}
        h = float(p.get("alto") or p.get("radio", 50) * 2 or 100)
        w = float(p.get("ancho") or h * (0.45 if a.get("tipo") in ("rig2d", "silueta", "imagen") else 1.0))
        piv = a.get("pivote") or [0.5, 0.5]
        if a.get("tipo") == "modelo3d":
            w, h = w * 0.7, h * 0.55          # el modelo no llena su recuadro
        return [x - piv[0] * w, y - piv[1] * h, x + (1 - piv[0]) * w, y + (1 - piv[1]) * h]

    out = []
    for it in lista:
        c = it.get("cuando")
        if not isinstance(c, dict) or not any(k in c for k in ("colision", "toca", "proximidad", "fin", "globo")):
            out.append(it)
            continue
        te = None
        if c.get("colision") or c.get("toca") or c.get("proximidad"):
            par = c.get("colision") or c.get("toca") or c.get("proximidad")
            prox = bool(c.get("proximidad"))
            dist = _f(c.get("distancia"), 0.15)
            dist = dist * float(esc.get("ancho", 1920)) if dist <= 1.5 else dist
            antes = False
            k, paso = int(_f(c.get("desde"), 0) * 30), 1 / 30
            while k * paso <= dur:
                t = k * paso
                A, B = caja(par[0], t), caja(par[1], t)
                if A and B:
                    if prox:
                        si = abs((A[0] + A[2]) / 2 - (B[0] + B[2]) / 2) < dist
                    else:
                        si = A[0] <= B[2] and B[0] <= A[2] and A[1] <= B[3] and B[1] <= A[3]
                    if si and not antes:
                        te = round(t, 3)
                        break
                    antes = si
                k += 1
        elif c.get("fin"):
            q = str(c["fin"])
            quien, _, hace = q.partition(":")
            segs = [s for s in informe.get("acciones") or [] if s["quien"] == quien and (not hace or s["hace"] == hace)]
            ints = [s for s in informe.get("interacciones") or [] if s["id"] == q]
            if segs:
                te = max(s["hasta"] for s in segs)
            elif ints:
                te = ints[0]["hasta"]
        elif c.get("globo"):
            frase = str(c["globo"]).lower()
            for d in informe.get("dialogos") or []:
                if frase in str(d.get("texto", "")).lower():
                    te = d.get("fin_texto", d["desde"])
                    break
        if te is None:
            avisos.append(f"regla {it.get('id')}: el disparador {c} no ocurre en la escena; no se aplicó")
            continue
        out.append({**it, "cuando": {"t": round(te + _f(c.get("retraso"), 0), 3)}, "_origen": c})
    return out


# ------------------------------------------------------------------ geometría de personajes
def _geo(v: dict, mira_der: bool) -> dict:
    """Hombro, mano en reposo y largo del brazo (px de escena, relativos a los pies) del lado que mira a la pareja."""
    alto = float(v.get("alto", 400))
    R = (v.get("rig") or {}).get("rig") if isinstance(v.get("rig"), dict) else None
    if R and R.get("tipo") == "humanoide":
        hs = {b["nombre"]: b for b in R.get("huesos") or []}
        k = alto / float(R["alto"])
        ax, ay = (R.get("ancla") or [R["ancho"] / 2, R["alto"]])[:2]
        esp = bool(v.get("espejo"))

        def X(px):   # x dibujada relativa al pivote (pies)
            lx = px * k
            return ((R["ancho"] * k - lx) if esp else lx) - ax * k

        cands = [lado for lado in ("_d", "_i") if "mano" + lado in hs and "brazo" + lado in hs]
        if cands:
            lado = max(cands, key=lambda s: X(hs["mano" + s]["fin"][0]) * (1 if mira_der else -1))
            otro = [s for s in cands if s != lado]
            br, an, ma = hs["brazo" + lado], hs.get("antebrazo" + lado), hs["mano" + lado]
            largo = sum(math.dist(b["inicio"], b["fin"]) for b in (br, an, ma) if b) * k
            return {"ik": True, "mano": "mano" + lado, "otra": ("mano" + otro[0]) if otro else None,
                    "hombro": [X(br["inicio"][0]), (br["inicio"][1] - ay) * k],
                    "mano_rep": [X(ma["fin"][0]), (ma["fin"][1] - ay) * k], "largo": largo, "alto": alto,
                    "cadena": 3 if an else 2}
    sgn = 1 if mira_der else -1
    if v.get("tipo") == "modelo3d":
        caja = alto * 1.25
        return {"ik": False, "mano": "mano", "otra": None, "hombro": [sgn * caja * 0.3, -caja * 0.35],
                "mano_rep": [sgn * caja * 0.38, -caja * 0.3], "largo": 0, "alto": caja * 0.5}
    return {"ik": False, "mano": "mano", "otra": None, "hombro": [sgn * alto * 0.12, -alto * 0.65],
            "mano_rep": [sgn * alto * 0.25, -alto * 0.45], "largo": alto * 0.35, "alto": alto}


def puntos_3d(mira_der: bool) -> dict:
    """Puntos con nombre del recuadro de un modelo3d de perfil (cuadrúpedo o persona): hocico/mano, cabeza, lomo."""
    u = (lambda x: x) if mira_der else (lambda x: 1 - x)
    return {"mano": [u(0.80), 0.50], "boca": [u(0.83), 0.53], "cabeza": [u(0.74), 0.42], "frente": [u(0.86), 0.5],
            "lomo": [0.5, 0.52], "torso": [0.5, 0.58], "pecho": [u(0.66), 0.58], "espalda": [u(0.3), 0.55]}


# ------------------------------------------------------------------ expansión
def expandir(lista: list[dict], info_pj: dict, *, W: int, H: int, suelo: float, dur: float, t_de, plan_d=None,
             estilo: str = "comic", medios=None) -> dict:
    """Interacciones (con disparadores ya en tiempos) → piezas para el compositor:
    {"acciones", "efectos", "sonidos", "actores", "comp": {pid: [..]}, "ik": {pid: [..]}, "camara": [..],
     "dialogos", "marcas": [{id, tipo, t, hasta, entre, descripcion}], "avisos"}."""
    R = {"acciones": [], "efectos": [], "sonidos": [], "actores": [], "comp": {}, "ik": {}, "camara": [], "dialogos": [],
         "marcas": [], "avisos": []}
    pos = {pid: float(v["x"]) for pid, v in info_pj.items()}
    mira = {pid: v.get("mira_der", True) for pid, v in info_pj.items()}

    def add_comp(pid, c):
        R["comp"].setdefault(pid, []).append(c)

    def add_ik(pid, e):
        R["ik"].setdefault(pid, []).append(e)

    def marca(it, t0, t1, desc):
        R["marcas"].append({"id": it["id"], "tipo": it.get("tipo") or ("regla" if it.get("cuando") else "mirada"),
                            "t": round(t0, 3), "hasta": round(t1, 3), "entre": [p for p in it.get("entre") or [] if p],
                            "descripcion": desc})

    def ok(*pids):
        falta = [p for p in pids if p not in info_pj]
        if falta:
            R["avisos"].append(f"interacción: no hay personaje {', '.join(map(str, falta))} en la escena")
        return not falta

    def acercar(a, b, t0, gap, dd=1.1):
        """A y B caminan hacia el punto medio hasta quedar a `gap` px (centro a centro). Devuelve el fin."""
        xa, xb = pos[a], pos[b]
        if abs(xb - xa) <= gap + 4:
            return t0
        m = (xa + xb) / 2
        s = 1 if xb >= xa else -1
        na, nb = m - s * gap / 2, m + s * gap / 2
        for pid, x0, x1 in ((a, xa, na), (b, xb, nb)):
            if abs(x1 - x0) > 3:
                R["acciones"].append({"t": round(t0, 3), "quien": pid, "hace": "caminar", "hacia": [round(x1, 1)], "dur": dd,
                                      "_interaccion": True})
            pos[pid] = x1
        mira[a], mira[b] = s > 0, s < 0
        return t0 + dd

    def mano_en(pid, t):
        """Punto (escena) de la mano de pid en reposo, con la posición seguida por la interacción."""
        g = _geo(info_pj[pid], mira[pid])
        return [pos[pid] + g["mano_rep"][0], info_pj[pid]["y"] + g["mano_rep"][1]]

    def alcanzable(pid, P):
        g = _geo(info_pj[pid], mira[pid])
        hx, hy = pos[pid] + g["hombro"][0], info_pj[pid]["y"] + g["hombro"][1]
        d = math.hypot(P[0] - hx, P[1] - hy)
        if not g["ik"] or d <= g["largo"] * 0.97 or d == 0:
            return P
        k = g["largo"] * 0.97 / d
        return [hx + (P[0] - hx) * k, hy + (P[1] - hy) * k]

    def ik(pid, objetivo, t0, t1, fundido=0.3, cual="mano"):
        g = _geo(info_pj[pid], mira[pid])
        if not g["ik"]:
            return False
        hueso = g["mano"] if cual == "mano" else (g["otra"] or g["mano"])
        add_ik(pid, {"hueso": hueso, "cadena": g["cadena"], "espacio": "escena", "desde": round(t0, 3), "hasta": round(t1, 3),
                     "fundido": fundido, "objetivo": objetivo})
        return True

    def punto_contacto(a, b, alto_rel):
        """Punto entre A y B a una altura relativa (fracción del más bajo)."""
        h = min(_geo(info_pj[a], mira[a])["alto"], _geo(info_pj[b], mira[b])["alto"])
        y = min(info_pj[a]["y"], info_pj[b]["y"]) - h * alto_rel
        return [(pos[a] + pos[b]) / 2, y]

    def chispa(P, t, preset="estrellas", n=26):
        R["actores"].append({"id": f"fx_int{len(R['actores']) + 1}", "tipo": "particulas", "z": 57, "x": round(P[0], 1),
                             "y": round(P[1], 1), "params": {"preset": preset, "rafagas": [{"t": round(t, 3), "n": n}],
                                                              "tamano": round(min(W, H) * 0.012)}})

    def luego(it, t):
        for x in (it.get("luego") or []):
            if isinstance(x, dict):
                accion_regla(x, t, it)

    def separacion(a, b, f):
        ga, gb = _geo(info_pj[a], mira[a]), _geo(info_pj[b], mira[b])
        return f * (ga["alto"] + gb["alto"]) / 2 + (0.35 * gb["alto"] if not gb["ik"] else 0) + (0.35 * ga["alto"] if not ga["ik"] else 0)

    def objeto_actor(it, nombre, t_in):
        oid = f"obj_{it['id']}"
        ruta = medios.ruta(nombre) if medios and nombre else None
        tam = min(W, H) * _f(it.get("tamano_objeto"), 0.045)
        if ruta:
            a = {"id": oid, "tipo": "imagen", "z": 30, "t_in": round(t_in, 3), "x": 0, "y": 0,
                 "params": {"src": ruta.replace("\\", "/"), "ancho": round(tam * 1.4)}}
        elif str(nombre).lower() in ("moneda", "coin", "monedita"):
            a = {"id": oid, "tipo": "forma", "z": 30, "t_in": round(t_in, 3), "x": 0, "y": 0, "pivote": [0.5, 0.5],
                 "params": {"forma": "circulo", "radio": round(tam / 2, 1), "relleno": "#FFC83D", "borde": "#B7791F",
                            "grosor": max(2, round(tam * 0.09))},
                 "comportamientos": [{"tipo": "oscilar", "prop": "escala_x", "amplitud": 0.55, "periodo": 0.9}]}
        else:
            a = {"id": oid, "tipo": "forma", "z": 30, "t_in": round(t_in, 3), "x": 0, "y": 0, "pivote": [0.5, 0.5],
                 "params": {"forma": "estrella", "radio": round(tam / 2, 1), "relleno": "#FFD23F", "borde": "#9A6B00", "grosor": 3}}
            R["avisos"].append(f"objeto '{nombre}': no hay un medio con ese alias; lo dibujé como una estrella")
        R["actores"].append(a)
        return a

    def accion_regla(x: dict, t: float, it: dict):
        if x.get("quien") and (x.get("hace") or any(x.get(k) is not None for k in ("hacia", "entra", "sale", "escala", "rota", "voltea"))):
            if ok(x["quien"]):
                R["acciones"].append({**{k: v for k, v in x.items() if k not in ("t",)}, "t": round(t + _f(x.get("t"), 0), 3)})
        if x.get("sonido"):
            R["sonidos"].append({"tipo": x["sonido"], "t": round(t, 3)})
        if x.get("particulas"):
            en = x.get("en")
            if isinstance(en, str) and en in info_pj:
                P = [pos[en], info_pj[en]["y"] - _geo(info_pj[en], mira[en])["alto"] * 0.9]
            elif isinstance(en, (list, tuple)) and len(en) >= 2:
                P = [_f(en[0], 0.5) * (W if _f(en[0], 0.5) <= 1.5 else 1), _f(en[1], 0.5) * (H if _f(en[1], 0.5) <= 1.5 else 1)]
            else:
                P = [W / 2, H * 0.4]
            pre = {"brillos": "estrellas", "explosion": "chispas"}.get(x["particulas"], x["particulas"])
            if pre in ("confeti", "monedas", "corazones"):
                R["efectos"].append({"tipo": pre, "t": round(t, 3)})
            else:
                chispa(P, t, pre if pre in ("chispas", "estrellas", "humo") else "chispas", int(_f(x.get("n"), 30)))
        if x.get("camara"):
            c = str(x["camara"]).lower()
            if c in ("temblor", "shake", "sacudir", "temblar"):
                R["camara"].append({"tipo": "shake", "en": [round(t, 3)], "fuerza": _f(x.get("fuerza"), 16), "caida": 7})
            elif c in ("pulso", "golpe"):
                R["camara"].append({"tipo": "pulso", "en": [round(t, 3)], "escala": 0.05, "dur": 0.35})
            elif c in ("zoom", "acercar"):
                R["camara"].append({"tipo": "zoom", "de": 1.0, "a": _f(x.get("zoom"), 1.2), "desde": round(t, 3), "dur": 0.8})
        if isinstance(x.get("globo"), dict) or isinstance(x.get("globo"), str):
            gl = x["globo"] if isinstance(x["globo"], dict) else {"quien": x.get("quien"), "texto": x["globo"]}
            R["dialogos"].append({"quien": gl.get("quien"), "texto": gl.get("texto", ""), "emocion": gl.get("emocion"),
                                  "t": round(t, 3)})
        if x.get("mira") and x.get("a"):
            mirada({"mira": x["mira"], "a": x["a"], "desde": t, "id": it["id"]})
        if x.get("aparece"):
            R["acciones"].append({"t": round(t, 3), "quien": x["aparece"], "entra": x.get("como", "pop"), "dur": 0.5})

    def mirada(it):
        if it.get("mira") and ok(it["mira"], it.get("a")):
            add_comp(it["mira"], {"tipo": "encarar", "objetivo": it["a"], "frente": 1 if info_pj[it["mira"]].get("mira_der", True) else -1,
                                  **({"desde": round(t_de(it["desde"]), 3)} if it.get("desde") is not None else {}),
                                  **({"hasta": round(t_de(it["hasta"]), 3)} if it.get("hasta") is not None else {})})
        elif it.get("sigue") and ok(it["sigue"], it.get("a")):
            add_comp(it["sigue"], {"tipo": "perseguir", "objetivo": it["a"], "retardo": _f(it.get("retardo"), 0.8),
                                   "distancia": _f(it.get("distancia"), 0.12) * W, **({"desde": round(t_de(it["desde"]), 3)} if it.get("desde") is not None else {}),
                                   **({"hasta": round(t_de(it["hasta"]), 3)} if it.get("hasta") is not None else {})})
        elif it.get("huye") and ok(it["huye"], it.get("de")):
            add_comp(it["huye"], {"tipo": "huir", "objetivo": it["de"], "distancia": _f(it.get("distancia"), 0.18) * W,
                                  "inclinar": 8, **({"desde": round(t_de(it["desde"]), 3)} if it.get("desde") is not None else {})})

    for it in sorted(lista, key=lambda i: t_de((i.get("cuando") or {}).get("t", i.get("t", i.get("desde", 0)))
                                                 if isinstance(i.get("cuando"), dict) else i.get("t", 0))):
        tp = it.get("tipo")
        # --- reglas "cuando… entonces…" (con el disparador ya en tiempo)
        if isinstance(it.get("cuando"), dict):
            c = it["cuando"]
            if c.get("impacto"):   # física: solo se sabe en el runtime → comportamientos con `cuando`
                for x in (it.get("entonces") if isinstance(it.get("entonces"), list) else [it.get("entonces") or {}]):
                    if x.get("quien") and x.get("hace") in ("saltar", "sacudir", "pulso", "girar", "parpadeo"):
                        add_comp(x["quien"], {"tipo": "disparador", "accion": x["hace"], "cuando": {"tipo": "impacto", "a": c["impacto"]}})
                    elif x.get("camara"):
                        R["camara"].append({"tipo": "shake", "fuerza": 16, "cuando": {"tipo": "impacto", "a": c["impacto"]}})
                    else:
                        R["avisos"].append(f"regla {it['id']}: con un impacto de física solo se puede saltar, sacudir, pulsar, girar, parpadear o mover la cámara")
                marca(it, 0, dur, f"cuando {c['impacto']} choca (física)")
                continue
            if c.get("beat") is not None:
                t = t_de(f"beat:{c['beat']}")
            else:
                t = t_de(c.get("t", 0))
            ents = it.get("entonces")
            for x in (ents if isinstance(ents, list) else [ents or {}]):
                if isinstance(x, dict):
                    accion_regla(x, t, it)
            marca(it, t, t + 0.5, f"cuando {it.get('_origen') or c} → " + ", ".join(
                str(next((f"{k}: {v}" for k, v in x.items() if k in ACCIONES_REGLA), x)) for x in (ents if isinstance(ents, list) else [ents or {}]) if isinstance(x, dict)))
            continue
        if it.get("mira") or it.get("sigue") or it.get("huye"):
            mirada(it)
            q = it.get("mira") or it.get("sigue") or it.get("huye")
            marca({**it, "entre": [q, it.get("a") or it.get("de")]}, t_de(it.get("desde", 0)), t_de(it.get("hasta", dur)),
                  f"{q} {'mira a' if it.get('mira') else 'sigue a' if it.get('sigue') else 'huye de'} {it.get('a') or it.get('de')}")
            continue
        if it.get("pegar"):   # parenting de un objeto (actor existente o alias de medio) a un hueso o punto
            obj, a = it["pegar"], it.get("a")
            if not ok(a):
                continue
            t0, t1 = t_de(it.get("desde", 0)), (t_de(it["hasta"]) if it.get("hasta") is not None else None)
            oid = obj
            if obj not in info_pj:
                oid = objeto_actor({**it, "id": it["id"]}, obj, t0)["id"]
            c = {"tipo": "pegar", "objetivo": a, "punto": it.get("hueso") or it.get("punto") or _geo(info_pj[a], mira[a])["mano"],
                 "desde": round(t0, 3), **({"hasta": round(t1, 3)} if t1 is not None else {})}
            if it.get("offset"):
                c["offset"] = it["offset"]
            if oid in info_pj:
                add_comp(oid, c)
            else:
                R["actores"][-1].setdefault("comportamientos", []).insert(0, c)
            marca({**it, "entre": [a]}, t0, t1 or dur, f"{obj} pegado a {a} ({c['punto']})")
            continue
        if tp not in PREDISENADAS:
            R["avisos"].append(f"interacción '{tp}' no existe (hay {', '.join(PREDISENADAS)}, mira, sigue, huye, pegar y reglas cuando/entonces)")
            continue
        ent = it.get("entre") or []
        if len(ent) < 2 or not ok(ent[0], ent[1]):
            continue
        a, b = str(ent[0]), str(ent[1])
        t0 = t_de(it.get("t", 1.0))
        if tp == "chocar_manos":
            tl = acercar(a, b, t0, separacion(a, b, 0.62), _f(it.get("caminar"), 1.1))
            tc = tl + 0.45
            P = punto_contacto(a, b, 0.92)
            for pid, otro in ((a, b), (b, a)):
                gp, go = _geo(info_pj[pid], mira[pid]), _geo(info_pj[otro], mira[otro])
                if gp["ik"]:
                    if go["ik"]:
                        obj = alcanzable(pid, P)
                    else:    # pareja sin brazos (3D, imagen): la mano va a su "mano"/hocico en vivo
                        obj = {"actor": otro, "punto": "mano"}
                    ik(pid, obj, tl, tc + 0.55, 0.35)
                else:        # sin brazos: salta hacia la mano de la pareja
                    add_comp(pid, {"tipo": "disparador", "accion": "saltar", "en": [round(tc - 0.28, 3)],
                                   "altura": round(gp["alto"] * 0.35, 1), "dur": 0.56})
            R["sonidos"].append({"tipo": "palmada", "t": round(tc, 3)})
            chispa(P, tc, "estrellas", 22)
            R["camara"].append({"tipo": "pulso", "en": [round(tc, 3)], "escala": 0.035, "dur": 0.3})
            luego(it, tc + 0.6)
            marca(it, t0, tc + 0.6, f"{a} y {b} chocan las manos")
        elif tp in ("pasar_objeto", "lanzar_objeto"):
            lanzar = tp == "lanzar_objeto"
            tl = acercar(a, b, t0, separacion(a, b, 1.25 if lanzar else 0.85), _f(it.get("caminar"), 1.1))
            ga, gb = _geo(info_pj[a], mira[a]), _geo(info_pj[b], mira[b])
            t_ini = t_de(it["aparece"]) if it.get("aparece") is not None else max(0.0, t0 - 0.8)
            obj = objeto_actor(it, it.get("objeto", "moneda"), t_ini)
            th = tl + (0.55 if not lanzar else 0.35)            # instante de la entrega (o del lanzamiento)
            tv = th + (0.55 if lanzar else 0.0)                 # llega a B
            P = punto_contacto(a, b, 0.5)
            punto_a = ga["mano"]
            punto_b = gb["mano"] if gb["ik"] else "boca"
            if ga["ik"]:   # A ofrece el objeto: a media altura hacia B (bien visible), o al punto de encuentro
                P_a = P if gb["ik"] else [pos[a] + (pos[b] - pos[a]) * 0.45, info_pj[a]["y"] - ga["alto"] * 0.55]
                ik(a, alcanzable(a, P_a), tl, th + 0.45, 0.35)
            if gb["ik"]:
                ik(b, alcanzable(b, P) if ga["ik"] else {"actor": a, "punto": punto_a}, tl + (0.2 if not lanzar else 0.45), tv + 0.45, 0.35)
            comps = [{"tipo": "pegar", "objetivo": a, "punto": punto_a, "hasta": round(th, 3)}]
            if lanzar or not (ga["ik"] and gb["ik"]):
                comps.append({"tipo": "arco", "de": {"objetivo": a, "punto": punto_a}, "a": {"objetivo": b, "punto": punto_b},
                              "desde": round(th, 3), "hasta": round(th + (0.55 if lanzar else 0.35), 3),
                              "altura": round(min(W, H) * (0.18 if lanzar else 0.06), 1), "giros": 2 if lanzar else 0})
                tv = th + (0.55 if lanzar else 0.35)
            comps.append({"tipo": "pegar", "objetivo": b, "punto": punto_b, "desde": round(tv, 3)})
            obj["comportamientos"] = comps + obj.get("comportamientos", [])
            obj["z"] = 30
            R["sonidos"].append({"tipo": "moneda" if "moned" in str(it.get("objeto", "moneda")) else "sobre", "t": round(tv, 3)})
            chispa(P if not lanzar else [pos[b], info_pj[b]["y"] - gb["alto"] * 0.5], tv, "estrellas", 14)
            luego(it, tv + 0.4)
            marca(it, t0, tv + 0.4, f"{a} {'lanza' if lanzar else 'pasa'} {it.get('objeto', 'moneda')} a {b}")
        elif tp == "abrazo":
            tl = acercar(a, b, t0, separacion(a, b, 0.32), _f(it.get("caminar"), 1.2))
            dd = _f(it.get("dur"), 1.8)
            for pid, otro in ((a, b), (b, a)):
                go = _geo(info_pj[otro], mira[otro])
                Pt = [pos[otro] - (1 if pos[otro] > pos[pid] else -1) * go["alto"] * 0.02, info_pj[otro]["y"] - go["alto"] * 0.6]
                ik(pid, alcanzable(pid, Pt), tl, tl + dd, 0.4)
                ik(pid, alcanzable(pid, [Pt[0], Pt[1] + go["alto"] * 0.08]), tl, tl + dd, 0.4, cual="otra")
            R["efectos"].append({"tipo": "corazones", "t": round(tl + 0.3, 3), "hasta": round(tl + dd, 3)})
            luego(it, tl + dd)
            marca(it, t0, tl + dd, f"{a} y {b} se abrazan")
        elif tp == "apreton":
            tl = acercar(a, b, t0, separacion(a, b, 0.75), _f(it.get("caminar"), 1.1))
            P = punto_contacto(a, b, 0.48)
            dd = _f(it.get("dur"), 1.4)
            kf = [{"t": round(tl + 0.35 + k * 0.18, 3), "x": round(P[0], 1), "y": round(P[1] + (12 if k % 2 else -8) * (min(W, H) / 1080), 1)}
                  for k in range(int(dd / 0.18))]
            for pid in (a, b):
                ik(pid, [{"t": round(tl, 3), **dict(zip(("x", "y"), alcanzable(pid, P)))}] + kf, tl, tl + dd, 0.35)
            luego(it, tl + dd)
            marca(it, t0, tl + dd, f"{a} y {b} se dan la mano")
        elif tp == "empujon":
            tl = acercar(a, b, t0, separacion(a, b, 0.55), _f(it.get("caminar"), 0.9))
            tc = tl + 0.3
            gb = _geo(info_pj[b], mira[b])
            Pt = [pos[b], info_pj[b]["y"] - gb["alto"] * 0.55]
            ik(a, alcanzable(a, Pt), tl, tc + 0.35, 0.2)
            ik(a, alcanzable(a, [Pt[0], Pt[1] + gb["alto"] * 0.1]), tl, tc + 0.35, 0.2, cual="otra")
            s = 1 if pos[b] >= pos[a] else -1
            x1 = min(W * 0.95, max(W * 0.05, pos[b] + s * _f(it.get("fuerza"), 0.18) * W))
            R["acciones"].append({"t": round(tc, 3), "quien": b, "hacia": [round(x1, 1)], "dur": 0.7, "ease": "salida"})
            R["acciones"].append({"t": round(tc, 3), "quien": b, "rota": s * 12, "dur": 0.25})
            R["acciones"].append({"t": round(tc + 0.5, 3), "quien": b, "rota": -s * 12, "dur": 0.4})
            pos[b] = x1
            R["sonidos"].append({"tipo": "golpe", "t": round(tc, 3)})
            R["camara"].append({"tipo": "shake", "en": [round(tc, 3)], "fuerza": 14, "caida": 7})
            luego(it, tc + 0.8)
            marca(it, t0, tc + 0.8, f"{a} empuja a {b}")
        elif tp == "persecucion":
            dd = _f(it.get("dur"), 3.0)
            s = 1 if pos[b] >= pos[a] else -1
            xb = W * (1.15 if s > 0 else -0.15) if it.get("sale", True) else W * (0.85 if s > 0 else 0.15)
            R["acciones"].append({"t": round(t0, 3), "quien": b, "hace": "correr", "hacia": [round(xb, 1)], "dur": dd})
            R["acciones"].append({"t": round(t0 + 0.5, 3), "quien": a, "hace": "correr",
                                  "hacia": [round(xb - s * separacion(a, b, 0.6), 1)], "dur": dd})
            mira[a] = mira[b] = s > 0
            pos[b], pos[a] = xb, xb - s * separacion(a, b, 0.6)
            luego(it, t0 + dd + 0.5)
            marca(it, t0, t0 + dd + 0.5, f"{a} persigue a {b}")
        elif tp == "baile":
            tl = acercar(a, b, t0, separacion(a, b, 0.8), _f(it.get("caminar"), 1.1))
            dd = _f(it.get("dur"), 4.0)
            for pid in (a, b):
                R["acciones"].append({"t": round(tl, 3), "quien": pid, "hace": "bailar", "dur": dd})
            P = punto_contacto(a, b, 0.62)
            per = 60.0 / _f(it.get("bpm"), 110)
            kf = [{"t": round(tl + k * per, 3), "x": round(P[0] + (14 if k % 2 else -14), 1), "y": round(P[1] + (10 if k % 2 else 0), 1),
                   "ease": "seno"} for k in range(int(dd / per) + 1)]
            for pid in (a, b):
                ik(pid, [{"t": round(tl, 3), **dict(zip(("x", "y"), alcanzable(pid, P)))}] + kf, tl, tl + dd, 0.4)
            R["camara"].append({"tipo": "pulso", "al_beat": True, "desde": round(tl, 3), "hasta": round(tl + dd, 3), "escala": 0.02})
            luego(it, tl + dd)
            marca(it, t0, tl + dd, f"{a} y {b} bailan en pareja")
    return R
