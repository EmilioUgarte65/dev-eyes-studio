# -*- coding: utf-8 -*-
"""Formato `deveyes-partitura/1`: música como DATOS (nada de código). `validar()` perdona todo: corrige, recorta y avisa, nunca truena.

Una partitura parte de un género (receta) y cambia lo que quiera: tempo, compás, tonalidad, acordes, secciones, batería, pistas, motivos,
golpes y final. Lo que no se diga sale de la receta; lo que no se entienda se ignora con un aviso.
"""
from __future__ import annotations

import json
import math

from . import recetas as G
from . import instrumentos as I
from . import patrones as P
from . import teoria as T
from .resolver import resolver

FORMATO = "deveyes-partitura/1"
TIPOS = ("intro", "verso", "estribillo", "build", "drop", "break", "medio", "puente", "outro")
ENERGIA = {"intro": 0.45, "verso": 0.6, "medio": 0.68, "estribillo": 0.9, "build": 0.72, "drop": 1.0, "break": 0.35, "puente": 0.55, "outro": 0.6}
ALIAS_TIPO = {"verse": "verso", "chorus": "estribillo", "coro": "estribillo", "hook": "estribillo", "climax": "drop", "subida": "build",
              "puente": "puente", "bridge": "puente", "final": "outro", "cierre": "outro", "corte": "break", "silencio": "break", "gancho": "drop",
              "entrada": "intro", "desarrollo": "medio", "nudo": "medio", "remate": "outro", "pausa": "break"}
PAPELES = ("bajo", "acordes", "arpegio", "colchon", "contra", "riff", "melodia", "adorno")
ALIAS_PAPEL = {"bass": "bajo", "chords": "acordes", "armonia": "acordes", "ritmo": "acordes", "pad": "colchon", "colchón": "colchon", "lead": "melodia", "melodía": "melodia",
               "voz": "melodia", "contracanto": "contra", "respuesta": "contra", "arp": "arpegio", "hook": "riff"}
COMPASES = {"4/4": (4, False), "3/4": (3, False), "2/4": (2, False), "6/8": (2, True), "12/8": (4, True), "9/8": (3, True), "5/4": (5, False),
            "7/8": (7, False), "7/4": (7, False), "6/4": (6, False), "5/8": (5, False), "2/2": (4, False)}
GOLPES = ("banda", "tropical", "salsa", "norteno", "mariachi", "tumbado", "suave", "urbano", "pop", "rock", "funk", "electro", "suave_electro", "ochentas",
          "jazz", "flamenco", "tango", "epico", "terror", "comedia", "orquesta", "chip", "pelea")
ESPACIOS = ("seco", "cuarto", "estudio", "sala", "placa", "sala_concierto", "catedral")
LIMITES = {"pistas": 14, "secciones": 24, "motivos": 8, "piezas": 24, "texto": 4000}


def _num(v, lo, hi, d):
    try:
        x = float(v)
        return d if not math.isfinite(x) else min(hi, max(lo, x))
    except (TypeError, ValueError):
        return d


def _txt(v, n=80) -> str:
    return str(v)[:n].strip() if isinstance(v, (str, int, float)) and not isinstance(v, bool) else ""


def _rejilla_ok(s: str, validos: str) -> str:
    """Deja solo lo que entiende; '' si no queda nada que suene."""
    out = "".join(ch for ch in s[:400] if ch in validos or ch in " |")
    return out if any(ch not in " |.-" for ch in out) else ""


_VB = "Xxorftu."
_VBAJO = "Rr53782461aN-."
_VAC = "Xxodumnbq123456789-."


def _patron(v, papel: str, avisos: list, defecto: str) -> str:
    """Nombre de patrón conocido o rejilla explícita."""
    if isinstance(v, (list, tuple)):
        v = "|".join(_txt(x, 64) for x in v[:8])
    s = _txt(v, 400)
    dic = P.BAJOS if papel == "bajo" else P.ACORDES
    if not s:
        return defecto
    n = I.normal(s)
    for k in dic:
        if I.normal(k) == n:
            return k
    r = _rejilla_ok(s, _VBAJO if papel == "bajo" else _VAC)
    if r and len([c for c in r if c not in " |"]) >= 3 and len(r.replace(" ", "")) >= 0.8 * len(s.replace(" ", "")):
        return r
    import difflib
    m = difflib.get_close_matches(n, list(dic), 1, 0.6)
    if m:
        return m[0]
    avisos.append(f"patrón «{s[:30]}» desconocido para {papel}; se usa «{defecto}»")
    return defecto


def _percusion(x) -> dict | None:
    """Una «pista» que en realidad es percusión (palmas, claves, shaker…): {pieza: rejilla}. Sin rejilla propia usa la de un ritmo que la tenga."""
    d = G.pista(x) if isinstance(x, str) and "|" in x else {"instrumento": x} if isinstance(x, str) else x
    if not isinstance(d, dict):
        return None
    nom = I.normal(_txt(d.get("instrumento", d.get("nombre", "")), 60))
    pieza = next((y for y in [I.buscar_pieza(nom)] + [I.buscar_pieza(w) for w in nom.split() if len(w) > 3] if y), None)
    if not pieza or I.buscar(nom, None):
        return None
    propia = _rejilla_ok(_txt(d.get("patron", d.get("rejilla", "")), 400), _VB)
    return {pieza: propia or next((r for b in P.BATERIAS.values() for k, r in b.items() if k.split("@")[0] == pieza), ".... X... .... X...")}


def _pista(p, i: int, base: list, avisos: list) -> dict | None:
    if isinstance(p, str):
        p = G.pista(p) if "|" in p else {"instrumento": p}
    if not isinstance(p, dict):
        return None
    papel = I.normal(_txt(p.get("papel", p.get("rol", "")), 20))
    papel = ALIAS_PAPEL.get(papel, papel)
    nom = _txt(p.get("instrumento", p.get("nombre", "")), 60)
    inst = I.buscar(nom, None)
    if inst is None:
        if not nom and papel not in PAPELES:
            return None
        bs = [b for b in base if b["papel"] == papel] or base
        inst = bs[0]["instrumento"] if bs else "piano"
        avisos.append(f"instrumento «{nom[:30]}» desconocido; se usa «{inst}»")
    if papel not in PAPELES:
        fam = I.INSTRUMENTOS[inst]["familia"]
        papel = "bajo" if fam == "bajo" else "colchon" if fam in ("pad", "coro") else "melodia" if fam in ("lead", "madera") else "acordes"
    out = {"id": _txt(p.get("id"), 24) or f"p{i + 1}", "papel": papel, "instrumento": inst}
    if papel in ("melodia", "riff", "adorno"):
        c = _txt(p.get("patron"), 24)
        out["patron"] = c if c in G.CELDAS else ""
        m = p.get("motivo")
        out["motivo"] = _txt(m, 24) if isinstance(m, str) else ""
    else:
        out["patron"] = _patron(p.get("patron", p.get("rejilla", "")), papel, avisos,
                                {"bajo": "negras", "acordes": "negras", "arpegio": "arpegio 8", "colchon": "redondas", "contra": "metales golpe"}.get(papel, "negras"))
    e = p.get("energia")
    if isinstance(e, (list, tuple)) and len(e) >= 1:
        a = _num(e[0], 0, 1, 0.0)
        b = _num(e[1], 0, 1, 1.0) if len(e) > 1 else 1.0
        out["energia"] = [min(a, b), max(a, b)]
    elif e is not None:
        out["energia"] = [_num(e, 0, 1, 0.0), 1.0]
    for k, lo, hi in (("oct", -3, 3), ("vol", -24, 9), ("pan", -1, 1), ("n", 1, 6), ("dur", 0.08, 1.3), ("centro", 36, 88), ("tras", 0, 12), ("vel", 0.2, 1.3)):
        v = p.get(k, p.get({"oct": "octava", "vol": "volumen"}.get(k, k)))
        if v is not None:
            out[k] = _num(v, lo, hi, 0.0 if k in ("oct", "vol", "pan") else None)
            if out[k] is None:
                del out[k]
    arm = _txt(p.get("arm", p.get("armonia", "")), 12).lower()
    if arm in ("terceras", "sextas", "octavas", "bloque"):
        out["arm"] = arm
    d = _txt(p.get("doblar"), 40)
    if d:
        di = I.buscar(d.replace("_", " "), None)
        if di:
            out["doblar"] = di
    return out


def _bateria(b, base_bat: str, base_kit: str, avisos: list) -> tuple:
    """(patrón {pieza: rejilla}, kit)."""
    kit = base_kit
    rej = None
    if isinstance(b, str):
        b = {"patron": b}
    if isinstance(b, dict):
        if b.get("kit"):
            kit = I.buscar_kit(_txt(b["kit"], 40), base_kit)
        pat = _txt(b.get("patron"), 40)
        if pat:
            n = I.normal(pat)
            k = next((x for x in P.BATERIAS if I.normal(x) == n), None)
            if k is None:
                import difflib
                m = difflib.get_close_matches(n, list(P.BATERIAS), 1, 0.6)
                dentro = [x for x in P.BATERIAS if f" {I.normal(x)} " in f" {n} "]      # «pop latino ligero» → «pop latino» o «pop»
                k = max(dentro, key=len) if dentro else m[0] if m else None
            if k is None:
                avisos.append(f"batería «{pat[:30]}» desconocida; se usa «{base_bat}»")
            else:
                rej = dict(P.BATERIAS[k])
        r = b.get("rejilla")
        if not isinstance(r, dict):
            r = {k: v for k, v in b.items() if k not in ("patron", "kit", "volumen", "rejilla", "id", "papel")}
        ex = {}
        for k, v in list(r.items())[:LIMITES["piezas"]]:
            if isinstance(v, (list, tuple)):
                v = "|".join(_txt(x, 64) for x in v[:8])
            nombre, arroba, en = _txt(k, 40).partition("@")
            pieza = I.buscar_pieza(nombre)
            s = _rejilla_ok(_txt(v, 400), _VB)
            if not pieza:
                avisos.append(f"pieza de batería «{nombre[:24]}» desconocida; se ignora")
                continue
            if s:
                ex[pieza + (arroba + en if arroba else "")] = s
        if ex:
            rej = {**(rej or {}), **ex}
    elif isinstance(b, (list, tuple)):
        for x in b[:4]:
            r2, kit = _bateria(x, base_bat, kit, avisos)
            rej = {**(rej or {}), **r2}
    if rej is None:
        rej = dict(P.BATERIAS.get(base_bat, {}))
    return {k: v for k, v in rej.items() if v}, kit


def _tonalidad(v, esc, avisos):
    """'Am', 'Do mayor', 'F# frigia' → (texto, pc, escala)."""
    s = _txt(v, 30)
    c = T.clase(s)
    if not c:
        return None
    pc, resto = c
    resto = resto.strip().lower()
    e = esc
    if resto in ("m", "min", "menor", "minor", "-"):
        e = esc if esc in ("menor", "menor_armonica", "menor_melodica", "dorica", "frigia", "pentatonica_menor", "blues", "disminuida", "frigia_mayor") else "menor"
    elif resto in ("", "mayor", "major", "maj"):
        e = esc if esc and esc not in ("menor", "menor_armonica", "menor_melodica", "frigia", "pentatonica_menor", "dorica") else "mayor"
    else:
        e = T.escala(resto, esc or "mayor")
    return pc, e


def validar(partitura) -> dict:
    """Cualquier cosa → partitura completa lista para tocar, con `avisos`. Acepta dict, JSON en texto, nombre de género o None."""
    avisos: list = []
    p = partitura
    if isinstance(p, (bytes, bytearray)):
        p = p[:200000].decode("utf-8", "ignore")
    if isinstance(p, str):
        s = p.strip()
        if s.startswith("{") or "```" in s:
            if "```" in s:
                s = s.split("```")[1].removeprefix("json") if s.count("```") >= 2 else s.replace("```", "")
            try:
                p = json.loads(s[:200000])
            except (ValueError, RecursionError):
                avisos.append("el JSON no se pudo leer; se usa el género que se parece más")
                p = {"genero": s[:200]}
        else:
            p = {"genero": s[:200]}
    if isinstance(p, dict) and isinstance(p.get("partitura"), dict):
        p = p["partitura"]
    if not isinstance(p, dict):
        if p is not None:
            avisos.append("la partitura no es un objeto; se usa el género por omisión")
        p = {}
    if p.get("_lista"):
        return p
    gtxt = _txt(p.get("genero", p.get("estilo", "")), 200)
    if gtxt in G.GENEROS:
        clave = gtxt
    else:
        r = resolver(gtxt or _txt(p.get("titulo"), 100) or "pop")
        clave = r["genero"]
        if gtxt and r["confianza"] < 0.5:
            avisos.append(f"género «{gtxt[:40]}» no claro; se usa «{clave}»")
    var = p.get("variante")
    g = G.receta(clave, int(_num(var, 0, 99, 0)) if var is not None else 0)
    if "compas" in p and _txt(p.get("compas"), 6).replace(" ", "") != g["compas"]:
        c0 = _txt(p["compas"], 6).replace(" ", "")
        alt = next((v for v in range(g["n_variantes"]) if G.receta(clave, v)["compas"] == c0), None)
        if alt is not None and var is None:
            g = G.receta(clave, alt)
        elif c0 in COMPASES:
            g["compas"] = c0
        else:
            avisos.append(f"compás «{c0}» no soportado; se usa {g['compas']}")
    out = {"_lista": True, "formato": FORMATO, "genero": clave, "variante": g["variante"], "titulo": _txt(p.get("titulo"), 80), "compas": g["compas"],
           "humano": _num(p.get("humano"), 0, 1, g["humano"]), "swing": _num(p.get("swing"), 0, 0.75, g["swing"]), "bombeo": _num(p.get("bombeo"), 0, 0.8, g["bombeo"]),
           "silencio_previo": _num(p.get("silencio_previo"), 0, 4, g["silencio"]), "cadencia": bool(g["cadencia"]), "vinilo": bool(p.get("vinilo", g.get("vinilo", False))),
           "filtro_build": bool(g.get("filtro_build", False)), "remate": g["remate"], "relleno": g["relleno"], "perfil": g["perfil"], "saltos": g["saltos"]}
    lo, pref, hi = g["bpm"]
    b = p.get("bpm")
    if isinstance(b, (list, tuple)) and len(b) >= 2:
        x = sorted(_num(v, 30, 260, pref) for v in b[:3])
        out["rango_bpm"] = [x[0], x[len(x) // 2] if len(x) > 2 else (x[0] + x[-1]) / 2, x[-1]]
        out["bpm"] = None
    elif b is not None and not isinstance(b, bool) and _num(b, 30, 260, 0):
        v = _num(b, 30, 260, pref)
        out["bpm"] = None
        out["rango_bpm"] = [v * 0.975, v, v * 1.025]
    else:
        out["bpm"], out["rango_bpm"] = None, [lo, pref, hi]
    # tonalidad y acordes
    r0 = _tonalidad(g["tono"], g.get("esc"), avisos)
    pc0 = r0[0]
    esc = g.get("esc", "mayor")
    pc = pc0
    if p.get("tonalidad") is not None or p.get("modo") is not None or p.get("escala") is not None:
        e_pedida = T.escala(p.get("modo", p.get("escala")), "") if (p.get("modo") or p.get("escala")) else ""
        t = _tonalidad(p.get("tonalidad", g["tono"]), e_pedida or esc, avisos)
        if t:
            pc, esc = t
        else:
            avisos.append("tonalidad no entendida; se usa la del género")
        if e_pedida:
            esc = e_pedida
    out["tono"], out["escala"] = pc, esc
    k = (pc - pc0 + 6) % 12 - 6
    ac = p.get("acordes", p.get("progresion"))
    progs: dict = {}
    if isinstance(ac, dict):
        for nom, v in list(ac.items())[:8]:
            pr = T.progresion(v)
            if pr:
                progs[_txt(nom, 12) or "A"] = pr
    elif ac:
        pr = T.progresion(ac)
        if pr:
            progs["A"] = pr
        else:
            avisos.append("acordes no entendidos; se usan los del género")
    propios = bool(progs)
    for i, v in enumerate(g["acordes"]):
        progs.setdefault("ABCDEFG"[i], T.progresion(v, k))
    if propios and "A" not in progs:
        progs["A"] = next(iter(progs.values()))
    out["acordes"] = progs
    out["acordes_propios"] = propios
    af = _txt(p.get("acorde_final"), 12) or (T.transponer_nombre(g["acorde_final"], k) if g.get("acorde_final") else "")
    if af:
        try:
            T.acorde(af)
        except ValueError:
            af = ""
    out["acorde_final"] = af
    # batería
    bat_p = p.get("bateria", p.get("percusion"))
    rej, kit = _bateria(bat_p, g["bat"], g["kit"], avisos) if bat_p is not None and bat_p is not False else (dict(P.BATERIAS[g["bat"]]), g["kit"])
    if bat_p is False or (isinstance(bat_p, str) and I.normal(bat_p) in ("sin", "ninguna", "no", "nada")):
        rej = {}
    if bat_p is None and g.get("percusion_extra"):
        rej.update(g["percusion_extra"])
    out["bateria"], out["kit"] = {k2: v for k2, v in rej.items() if not k2.endswith("@2")}, kit
    # pistas
    base = g["pistas"]
    for i, x in enumerate(base):
        x.setdefault("id", f"p{i + 1}")
    ps = p.get("pistas", p.get("instrumentos"))
    if isinstance(ps, dict):
        ps = [{"instrumento": n, **(v if isinstance(v, dict) else {"patron": v})} for n, v in ps.items()]
    out["pistas"] = []
    if isinstance(ps, (list, tuple)) and ps:
        for i, x in enumerate(ps[:LIMITES["pistas"]]):
            if isinstance(x, dict) and I.normal(_txt(x.get("papel", x.get("rol", "")), 20)) in ("bateria", "percusion", "drums"):
                r2, kit2 = _bateria(x, g["bat"], out["kit"], avisos)
                out["bateria"] = {**(out["bateria"] if bat_p is not None else {}), **r2}
                out["kit"] = kit2
                bat_p = x
                continue
            per = _percusion(x)
            if per:
                out["bateria"] = {**out["bateria"], **per}
                continue
            y = _pista(x, i, base, avisos)
            if y:
                out["pistas"].append(y)
        if len(ps) > LIMITES["pistas"]:
            avisos.append(f"demasiadas pistas; se usan las primeras {LIMITES['pistas']}")
        if not out["pistas"]:
            avisos.append("ninguna pista se entendió; se usan las del género")
    if not out["pistas"]:
        out["pistas"] = [y for y in (_pista(x, i, base, avisos) for i, x in enumerate(base)) if y]
    elif p.get("solo_mis_pistas") is not True:     # una pieza sin bajo ni acordes suena hueca: se completa con la receta
        tiene = {x["papel"] for x in out["pistas"]}
        if "bajo" not in tiene:
            out["pistas"] += [_pista(x, 90, base, avisos) for x in base if x["papel"] == "bajo"][:1]
        if not tiene & {"acordes", "arpegio", "colchon"}:
            out["pistas"] += [_pista(x, 91, base, avisos) for x in base if x["papel"] in ("acordes", "arpegio", "colchon")][:2]
    vistos: dict = {}
    for x in out["pistas"]:
        vistos[x["id"]] = vistos.get(x["id"], 0) + 1
        if vistos[x["id"]] > 1:
            x["id"] += f"_{vistos[x['id']]}"
        if x["papel"] in ("melodia", "riff", "adorno") and not x.get("patron"):
            x["patron"] = g["celdas"]
    # motivos
    mot = p.get("motivos", p.get("motivo"))
    out["motivos"] = {}
    if isinstance(mot, (str, list, tuple)):
        mot = {"A": mot}
    if isinstance(mot, dict):
        for nom, v in list(mot.items())[:LIMITES["motivos"]]:
            m = T.leer_motivo(v)
            if any(n is not None for _, n in m):
                out["motivos"][(_txt(nom, 6) or "A").upper()] = m
            else:
                avisos.append(f"motivo «{_txt(nom, 6)}» sin notas; se compone solo")
    f = p.get("forma", p.get("forma_melodia"))
    if isinstance(f, (list, tuple)):
        f = " ".join(_txt(x, 4) for x in f[:16])
    out["forma"] = (_txt(f, 80) or g["forma"]).upper().split()[:16]
    # secciones
    out["secciones"] = []
    secs = p.get("secciones")
    if isinstance(secs, (list, tuple)):
        for s in secs[:LIMITES["secciones"]]:
            y = _seccion(s, avisos)
            if y:
                out["secciones"].append(y)
        if len(secs) > LIMITES["secciones"]:
            avisos.append("demasiadas secciones; se recortan")
    out["golpes"] = p.get("golpes") if isinstance(p.get("golpes"), (list, tuple)) else []
    gt = I.normal(_txt(p.get("tipo_golpe"), 20)).replace(" ", "_")
    out["tipo_golpe"] = gt if gt in GOLPES else g["golpe"]
    fin = p.get("final")
    if isinstance(fin, dict):
        out["remate"] = _rejilla_ok(_txt(fin.get("remate"), 40), "Xx.") or out["remate"]
        fin = fin.get("tipo")
    fin = I.normal(_txt(fin, 20))
    out["final"] = {"seco": "seco", "corte": "seco", "fundido": "fundido", "fade": "fundido", "corto": "corto", "golpe": "corto", "acorde": "corto"}.get(fin, "")
    mz = p.get("mezcla") if isinstance(p.get("mezcla"), dict) else {}
    esp = I.normal(_txt(mz.get("espacio", p.get("espacio")), 20)).replace(" ", "_")
    out["espacio"] = esp if esp in ESPACIOS else g["espacio"]
    if mz.get("perfil") in G.PERFILES:
        out["perfil"] = mz["perfil"]
    out["reverb"] = _num(mz.get("reverb"), 0, 2, 1.0)
    if len(P.pasos("|".join(out["bateria"].values()))) == 0 and not out["pistas"]:
        avisos.append("la partitura quedó vacía")
    out["avisos"] = avisos[:40]
    return out


def _seccion(s, avisos) -> dict | None:
    if isinstance(s, str):
        s = {"tipo": s}
    elif isinstance(s, (list, tuple)):
        if not s:
            return None
        s = {"tipo": s[0], **({"t0": s[1], "t1": s[2]} if len(s) >= 3 else {"compases": s[1]} if len(s) == 2 else {}), **({"energia": s[3]} if len(s) > 3 else {})}
    if not isinstance(s, dict):
        return None
    t = I.normal(_txt(s.get("tipo", s.get("nombre", "medio")), 20))
    t = ALIAS_TIPO.get(t, t)
    if t not in TIPOS:
        avisos.append(f"sección «{t[:20]}» desconocida; se toma como medio")
        t = "medio"
    e = s.get("energia")
    out = {"tipo": t, "energia": _num(e, 0, 1, ENERGIA[t]) if e is not None and not isinstance(e, bool) else ENERGIA[t]}
    for k, al in (("t0", "desde"), ("t1", "hasta")):
        v = s.get(k, s.get(al))
        if v is not None:
            out[k] = _num(v, 0, 3600, None)
            if out[k] is None:
                del out[k]
    if "t0" not in out and s.get("compases") is not None:
        out["compases"] = int(_num(s["compases"], 1, 64, 4))
    if "t0" not in out and "compases" not in out and s.get("dur") is not None:
        out["dur"] = _num(s["dur"], 0.2, 600, 4.0)
    a = s.get("acordes")
    if isinstance(a, str) and a:
        out["acordes"] = a.strip()[:200]
    elif isinstance(a, (list, tuple)):
        out["acordes"] = " | ".join(_txt(x, 20) for x in a[:32])
    m = s.get("melodia")
    if m is False or (isinstance(m, str) and I.normal(m) in ("no", "nada", "sin", "silencio")):
        out["melodia"] = False
    elif isinstance(m, str):
        out["motivo"] = m.strip().upper()[:6]
    for k in ("solo", "sin"):
        v = s.get(k)
        if isinstance(v, (list, tuple, str)):
            out[k] = [I.normal(_txt(x, 30)) for x in ([v] if isinstance(v, str) else v[:12])]
    if s.get("silencio_final") is not None:
        out["silencio_final"] = _num(s["silencio_final"], 0, 8, 0.0)
    return out
