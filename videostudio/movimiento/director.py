# -*- coding: utf-8 -*-
"""Dirección automática: resuelve los elementos de una pieza, propone los que no se pidieron y avisa de guiones flojos."""
from __future__ import annotations

import hashlib
import json
import re

from . import elementos as EL
from .elementos import almacen, formato

MAX_ELEMENTOS = 16
ESCENARIOS = ("plano", "cielo", "calle", "tienda", "escritorio", "cocina", "escenario", "estudio", "ciudad", "fiesta", "naturaleza")
HORAS = ("dia", "atardecer", "noche", "marca")
ACCIONES = ("cae rebota choca se_parte_en_dos sirve abre senala persigue se_transforma_en celebra salta tiembla gira voltea crece encoge desaparece mueve camina "
            "mira_a_los_lados guina se_sorprende asiente abraza toma saluda feliz triste enojo sorpresa risa piensa dormido").split()
CAMARAS = ("empuja", "aleja", "sigue", "latigo", "sacude", "ladea", "quieta")
ENTRADAS = ("pop", "cae", "sube", "lado", "desliza", "gira", "crece", "vuela", "propia", "nada")
ZONAS = ("todo", "arriba", "abajo", "centro", "tercio", "pie", "izq", "der")

# (palabras, elementos, escenario, hora)
TEMAS = [
    (r"caf[eé]|latte|cappuccino|desayun|panader", ["taza_cafe", "vaso_llevar"], "cocina"), (r"app|aplicaci|celular|tel[eé]fono|m[oó]vil|descarg|pantalla", ["telefono"], "escritorio"),
    (r"oferta|descuento|promo|rebaja|2x1|dos por uno|liquidaci|buen fin|inaugur|gran apertura|aniversario", ["banderines", "globos"], "fiesta"), (r"fiesta|celebr|cumplea|evento|concierto", ["globos", "guirnalda_luces"], "fiesta"),
    (r"regalo|sorpresa|navidad|premio", ["caja_regalo"], "fiesta"), (r"ahorr|dinero|cobr|pag[oa]|venta|gana|precio|\$|peso|factur", ["monedas"], "tienda"), (r"compra|carrito|pedido|env[ií]o|tienda en l[ií]nea|s[uú]per", ["carrito", "bolsa_compras"], "tienda"),
    (r"tienda|local|negocio|sucursal|boutique|moda|ropa", ["fachada_tienda", "bolsa_compras"], "calle"), (r"mensaje|whats|chat|pl[aá]tica|escrib|respond|pregunta|cita", ["burbuja_chat"], "escritorio"),
    (r"noche|luna|dormir|sue[nñ]o|descans", ["luna"], "ciudad"), (r"verano|sol\b|calor|playa|vacacion", ["sol"], "cielo"), (r"planta|natural|jard[ií]n|org[aá]nico|ecol[oó]g|campo", ["planta"], "naturaleza"),
    (r"amor|encanta|me gusta|coraz[oó]n|like|salud|bienestar", ["corazon"], "estudio"), (r"mejor calidad|estrella|favorit|reconoc|califica|reseñ", ["estrella"], "estudio"),
]
GENTE = [(r"repart|entrega|env[ií]o|mensajer|moto", "persona_beto"), (r"due[nñ]a|se[nñ]ora|do[nñ]a|abuel|cocin|negocio", "persona_rosa"), (r"cliente|t[uú]\b|te\b|equipo|gente|amig|familia|persona|alguien|nadie|quien", "persona_ana")]
FESTIVO = re.compile(r"oferta|descuento|promo|rebaja|2x1|inaugur|fiesta|celebr|aniversario|apertura|gran|viernes|buen fin", re.I)


def resolver(e: dict, *, carpeta_proyecto=None) -> dict | None:
    """El dibujo de un elemento de la pieza (o None si no existe todavía)."""
    if isinstance(e.get("dibujo"), dict):
        return EL.normalizar(e["dibujo"])
    for k in ("ref", "tipo"):
        v = e.get(k)
        if not isinstance(v, str) or not v.strip():
            continue
        try:
            return EL.cargar(re.sub(r"\s+", "_", v.strip().lower()) if k == "tipo" else v.strip(), carpeta_proyecto=carpeta_proyecto)
        except EL.ElementoError:
            if k == "ref":
                return None
        r = EL.buscar(v, 1, carpeta_proyecto=carpeta_proyecto)
        if r and r[0]["parecido"] >= 0.82:
            return EL.cargar(r[0]["ref"], carpeta_proyecto=carpeta_proyecto)
    return None


def faltantes(pieza: dict, base_dir: str | None = None) -> list[dict]:
    """Elementos que la pieza pide y no existen: [{"que", "escena", "indice"}] (escena desde 1)."""
    out = []
    for i, s in enumerate((pieza or {}).get("escenas") or []):
        for j, e in enumerate((s.get("elementos") if isinstance(s, dict) else None) or []):
            if isinstance(e, str):
                e = {"tipo": e}
            if not isinstance(e, dict) or isinstance(e.get("dibujo"), dict):
                continue
            if resolver(e, carpeta_proyecto=base_dir) is None:
                out.append({"que": str(e.get("tipo") or e.get("que") or e.get("ref") or "elemento"), "escena": i + 1, "indice": j})
    return out


def validar_escena(q: str, s: dict) -> list[str]:
    e = []
    from .pieza import _num, _parecido
    el = s.get("elementos")
    if el is not None and not isinstance(el, list):
        return [q + "«elementos» debe ser una lista."]
    if el and len(el) > MAX_ELEMENTOS:
        e.append(f"{q}son {len(el)} elementos; el máximo es {MAX_ELEMENTOS}.")
    ids = {x.get("id") for x in el or [] if isinstance(x, dict)}
    for j, x in enumerate(el or []):
        w = f"{q}elemento {j + 1}: "
        if isinstance(x, str):
            continue
        if not isinstance(x, dict):
            e.append(w + "debe ser un objeto con «tipo», «ref» o «dibujo».")
            continue
        if not (x.get("tipo") or x.get("ref") or x.get("dibujo")):
            e.append(w + "dile qué es con «tipo», «ref» o «dibujo».")
        if isinstance(x.get("dibujo"), dict):
            e += [w + m for m in EL.validar(x["dibujo"])[:4]]
        for k in ("x", "y"):
            if x.get(k) is not None and not (_num(x[k]) and -1 <= x[k] <= 2):
                e.append(f"{w}«{k}» va de 0 a 1 (0.5 es el centro).")
        if x.get("escala") is not None and not (_num(x["escala"]) and 0.05 <= x["escala"] <= 8):
            e.append(w + "«escala» va de 0.05 a 8 (1 es mediano).")
        if x.get("capa") not in (None, "atras", "medio", "frente"):
            e.append(w + "«capa» puede ser atras, medio o frente.")
        if x.get("entra") not in (None, *ENTRADAS):
            e.append(f"{w}«entra» puede ser {', '.join(ENTRADAS)}.{_parecido(x['entra'], ENTRADAS)}")
        for a in _lista(x.get("accion")):
            if not isinstance(a, (str, dict)):
                e.append(w + "«accion» es un verbo o {hace, en, con, a}.")
    for a in _lista(s.get("accion")):
        if not isinstance(a, dict) or not a.get("quien") or not a.get("hace"):
            e.append(q + "cada «accion» lleva {quien, hace, en}.")
        elif a["quien"] not in ids:
            e.append(f"{q}la acción es de «{a['quien']}», que no es el id de ningún elemento.{_parecido(a['quien'], [i for i in ids if i])}")
    for c in _lista(s.get("camara")):
        if not isinstance(c, dict) or c.get("hace") not in CAMARAS:
            e.append(f"{q}«camara» lleva {{hace: {' | '.join(CAMARAS)}, a, zoom, en, dur}}.")
        elif isinstance(c.get("a"), str) and c["a"] not in ids:
            e.append(f"{q}la cámara va a «{c['a']}», que no es el id de ningún elemento.")
    esc = s.get("escenario")
    if esc is not None:
        n = esc if isinstance(esc, str) else esc.get("nombre", "plano") if isinstance(esc, dict) else None
        if n not in ESCENARIOS:
            e.append(f"{q}no existe el escenario «{n}»; hay: {', '.join(ESCENARIOS)}.{_parecido(n, ESCENARIOS)}")
        if isinstance(esc, dict) and esc.get("hora") not in (None, *HORAS):
            e.append(f"{q}«hora» puede ser {', '.join(HORAS)}.")
    if s.get("zona") not in (None, *ZONAS):
        e.append(f"{q}«zona» puede ser {', '.join(ZONAS)}.")
    if s.get("voz") is not None and not isinstance(s["voz"], (str, bool)):
        e.append(q + "«voz» es el texto que se dice, con etiquetas como [excited].")
    elif isinstance(s.get("voz"), str) and len(s["voz"]) > 420:
        e.append(q + "«voz» es muy larga para una escena (máximo 420 letras).")
    return e


def _lista(x):
    return [] if x is None else x if isinstance(x, list) else [x]


def _texto(s: dict) -> str:
    t = [str(s.get(k) or "") for k in ("voz", "titulo", "sub", "antetitulo", "etiqueta", "cta", "cita", "se_ve")] + [x if isinstance(x, str) else " ".join(str(v) for v in x.values()) for x in s.get("items") or []]
    return re.sub(r"\[[^\]]*\]", " ", " ".join(t)).lower()


def _temas(t: str) -> list[tuple]:
    return [x for x in TEMAS if re.search(x[0], t)]


def enriquecer(pieza: dict) -> None:
    """A las escenas sin `elementos` les pone objetos, escenario, zona de texto y cámara según sus palabras. Determinista."""
    if pieza.get("elementos_auto") is False:
        return
    asp = pieza.get("aspecto", "9:16")
    ancho = asp == "16:9"
    todo = " ".join(_texto(s) for s in pieza["escenas"] if isinstance(s, dict))
    usados: list[str] = []
    marca = str((pieza.get("marca") or {}).get("nombre") or "")
    disp = {f["id"] for f in almacen.lista()}
    n = len(pieza["escenas"])
    for i, s in enumerate(pieza["escenas"]):
        if s.get("codigo") or "elementos" in s or s.get("elementos_auto") is False:
            continue
        est = s.get("estilo") or pieza.get("estilo") or ""
        film = est in ("ilustrado", "caricatura")
        t = _texto(s)
        tp = s.get("tipo") or "titulo"
        loc = _temas(t)
        gen = _temas(todo)
        cand = [x for tm in loc for x in tm[1]] + [x for tm in gen for x in tm[1]]
        heroe = next((c for c in cand if c in disp and c not in usados and c not in ("banderines", "guirnalda_luces")), None) or next((c for c in cand if c in disp and c not in ("banderines", "guirnalda_luces")), None)
        if not heroe:
            heroe = ["estrella", "corazon", "caja_regalo", "globos"][int(hashlib.sha1(todo.encode()).hexdigest(), 16) % 4]
        persona = next((p for rx, p in GENTE if re.search(rx, t)), None) if (film or i % 2) else None
        usados.append(heroe)
        els: list[dict] = []
        festivo = bool(FESTIVO.search(t)) or (tp == "cierre" and FESTIVO.search(todo))
        par = {"burbuja_chat": {"texto": (s.get("titulo") or "¡Hola!")[:22].replace("*", "")}, "fachada_tienda": {"texto": marca or "TIENDA"}, "bolsa_compras": {"texto": marca or "hola"},
               "telefono": {"titulo": marca or "Hola"}, "vaso_llevar": {"texto": marca or "café"}}.get(heroe, {})
        arriba = i % 2 == 0
        if tp in ("titulo", "escena", "cierre", "numero", "cita"):
            if ancho:
                s.setdefault("zona", "izq" if arriba else "der")
                x = 0.74 if arriba else 0.26
                els.append({"id": "heroe", "tipo": heroe, "x": x, "y": 0.54, "escala": 1.25, "capa": "medio", "en": 0.25, "params": par})
                if persona and persona in disp:
                    els.append({"id": "persona", "tipo": persona, "x": x + (0.16 if arriba else -0.16), "y": 0.6, "escala": 1.45, "capa": "frente", "en": 0.5, "entra": "lado", "accion": [{"hace": ["saluda", "senala", "celebra"][i % 3], "en": 1.2}]})
                    els[0]["x"] = x - (0.08 if arriba else -0.08)
            else:
                corto = {"9:16": 1.0, "4:5": 0.82, "1:1": 0.66}[asp]
                s.setdefault("zona", "arriba" if arriba else "abajo")
                y = 0.7 if arriba else 0.31
                els.append({"id": "heroe", "tipo": heroe, "x": 0.5, "y": y, "escala": 1.5 * corto, "capa": "medio", "en": 0.22, "params": par, **({"accion": [{"hace": "rebota", "en": 1.5}]} if tp != "cierre" else {})})
                if persona and persona in disp:
                    els[0].update(x=0.34, y=y + 0.02, escala=1.15 * corto)
                    els.append({"id": "persona", "tipo": persona, "x": 0.71, "y": y, "escala": 1.75 * corto, "capa": "frente", "en": 0.45, "entra": ["lado", "sube"][i % 2], "habla": bool(s.get("voz")),
                                "mira": "heroe", "accion": [{"hace": ["senala", "se_sorprende", "saluda", "celebra"][i % 4], "en": 1.1}]})
        elif asp == "9:16":
            els.append({"id": "heroe", "tipo": heroe, "x": 0.86, "y": 0.88, "escala": 0.55, "capa": "frente", "en": 0.8, "rot": 0.08, "params": par})
        if festivo and "banderines" in disp:
            els.append({"id": "fiesta", "tipo": "banderines" if "banderines" not in usados[-3:] or i % 2 == 0 else "guirnalda_luces", "x": 0.5, "y": 0.09, "ancho": 1.1 if not ancho else 0.9, "capa": "atras", "en": 0.05})
            usados.append("banderines")
        if i == 0:                                    # portada: ya se ve en el primer cuadro
            for x in els:
                x.pop("en", None)
        if tp == "cierre" and els:
            els[0]["accion"] = [{"hace": "celebra", "en": 1.2}]
        s["elementos"] = els
        if film and "escenario" not in s:
            nom = (loc or gen or [(None, None, "estudio")])[0][2]
            s["escenario"] = {"nombre": nom, "hora": "atardecer" if re.search(r"tarde|atardecer", todo) else "noche" if re.search(r"noche|luna", t) else {"calle": "dia", "cielo": "dia", "naturaleza": "dia", "ciudad": "noche"}.get(nom, "marca")}
            s.setdefault("camara", [{"hace": ["empuja", "aleja"][i % 2], "a": [0.5, 0.5], "zoom": [1.1, 1.0][i % 2]}] if i % 2 == 0 else None)
            if s["camara"] is None:
                s.pop("camara")
    _ = n


def incrustar(pieza: dict, base_dir: str | None = None) -> None:
    """Cada elemento queda con la llave `d` de su dibujo en pieza["dibujos"] (sin repetir). Lo que falte se omite."""
    dibs: dict[str, dict] = {}
    for s in pieza["escenas"]:
        out = []
        for e in s.get("elementos") or []:
            e = {"tipo": e} if isinstance(e, str) else dict(e)
            d = resolver(e, carpeta_proyecto=base_dir)
            if d is None:
                continue
            k = d.get("ref") or hashlib.sha1(json.dumps(d, sort_keys=True).encode("utf-8")).hexdigest()[:12]
            dibs[k] = d
            for q in ("dibujo", "ref", "tipo", "que", "descripcion"):
                e.pop(q, None)
            e["d"] = k
            ps = formato.parametros(d)
            for pk, pv in list((e.get("params") or {}).items()):
                if ps.get(pk, {}).get("tipo") == "imagen" and isinstance(pv, str) and not pv.startswith("data:"):
                    from .pieza import _imagen
                    e["params"] = {**e["params"], pk: _imagen(pv, base_dir, 900)}
            out.append(e)
        if "elementos" in s:
            s["elementos"] = out
    pieza["dibujos"] = dibs


# ---------------------------------------------------------------- guion flojo
_CLICHE = re.compile(r"lo mejor\b|la mejor\b|el mejor\b|calidad y servicio|sin esfuerzo|soluci[oó]n integral|de otro nivel|no te lo pierdas|a un clic|revolucion|innovador|[uú]nico e inigualable|"
                     r"expertos en|comprometidos con|llev(a|ar) tu .* al siguiente nivel", re.I)
_VERBO = re.compile(r"\b(\w+(a|e|o|as|es|an|en|ó|é|aste|iste|amos|emos|imos|ar|er|ir|ando|iendo|aron|ieron|alo|ela|elo|ame|ate))\b", re.I)


def avisos(pieza: dict) -> list[str]:
    """Consejos de guion (nunca bloquean)."""
    from . import voz as V
    a, es = [], [s for s in (pieza or {}).get("escenas") or [] if isinstance(s, dict)]
    if not es:
        return a
    g = es[0]
    ini = V.limpio(g.get("voz") or g.get("titulo") or "")
    if ini and not re.search(r"[¿?!¡…]", ini) and not re.search(r"\b(mira|imagina|deja|para|oye|espera|nunca|nadie|cu[aá]nt|por qu[eé]|qu[eé])\b", ini, re.I):
        a.append("Escena 1: el gancho no pregunta, contradice ni mueve nada; arranca con una pregunta o una acción en el primer segundo y medio.")
    prev = None
    for i, s in enumerate(es):
        q = f"Escena {i + 1}: "
        v, t = V.limpio(s.get("voz") if isinstance(s.get("voz"), str) else ""), str(s.get("titulo") or s.get("texto") or "").replace("*", "")
        if v and t and len(t.split()) > 2 and almacen.palabras(t) and set(almacen.palabras(t)) <= set(almacen.palabras(v)) and len(almacen.palabras(t)) >= 0.7 * len(almacen.palabras(v)):
            a.append(q + "el texto en pantalla repite la voz; que diga otra cosa (o nada).")
        if v and isinstance(s.get("dur"), (int, float)) and len(V.palabras_de(v)) / max(0.5, s["dur"] - 0.6) > 2.8:
            a.append(q + f"la voz va muy rápida para {s['dur']} s (más de 2.8 palabras por segundo).")
        if len(V.palabras_de(v)) > 22:
            a.append(q + "son muchas palabras para una toma; parte la idea en dos.")
        for tx in (v, t):
            m = _CLICHE.search(tx)
            if m:
                a.append(q + f"«{m.group(0)}» es un cliché: di algo concreto.")
                break
        if s.get("tipo") == "escena" or pieza.get("estilo") in ("ilustrado", "caricatura"):
            if "elementos" in s and not s["elementos"]:
                a.append(q + "no tiene ningún elemento: ¿qué se ve pasar?")
        if s.get("elementos") and not s.get("accion") and not any(isinstance(e, dict) and e.get("accion") for e in s["elementos"]) and not s.get("camara"):
            a.append(q + "nada actúa: agrega una «accion» o un movimiento de cámara.")
        firma = (s.get("zona"), tuple(sorted((round(float(e.get("x", 0.5)), 1), round(float(e.get("y", 0.5)), 1)) for e in s.get("elementos") or [] if isinstance(e, dict))))
        if prev is not None and firma == prev and firma[1]:
            a.append(q + "misma composición que la anterior; cambia dónde está el texto o el objeto.")
        prev = firma
    if not any(isinstance(s.get("voz"), str) for s in es) and pieza.get("voz", True) is not False:
        a.append("Nadie habla: agrega «voz» a las escenas (o «voz»: false si va sin voz a propósito).")
    u = es[-1]
    if not (u.get("cta") or u.get("tipo") == "cierre" or (pieza.get("marca") or {}).get("nombre", "\0").lower() in V.limpio(str(u.get("voz") or "")).lower()):
        a.append("El final no dice quién ni qué hacer: cierra con la marca y una acción.")
    return a
