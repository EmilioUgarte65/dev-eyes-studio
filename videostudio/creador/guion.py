# -*- coding: utf-8 -*-
"""Guion de un video animado (`deveyes-guion/1`): lo que se aprueba ANTES de dibujar nada.

    guion = {"concepto": "la luna sale temprano por el café", "dur": 18, "aspecto": "9:16", "tono": "cálido y pícaro",
             "escenas": [{"voz": "[curious] Son las cinco… y la luna ya salió.",
                          "se_ve": "Caen banderines de lado a lado; la luna asoma y resulta ser la espuma de un latte.",
                          "elementos": ["banderines", "fachada de café", "luna que guiña"]}]}
    problemas = revisar(guion)          # {"errores": [...], "consejos": [...]}

`errores` impiden seguir (falta algo); `consejos` se le regresan a la IA una vez para que lo mejore (guion plano, voz que
se lee igual que el texto, escena donde no pasa nada, demasiado texto para su tiempo…).
"""
from __future__ import annotations

import re

FORMATO = "deveyes-guion/1"
PALABRAS_S = (1.6, 3.0)                 # ritmo hablado en español
_CLICHES = ("calidad y servicio", "lo mejor de lo mejor", "sin esfuerzo", "al siguiente nivel", "la solución que",
            "soluciones integrales", "líderes en", "no te lo pierdas", "somos tu mejor opción", "a la vanguardia")
# estados («aparece el texto», «se muestra el logo») no son acciones: algo tiene que PASAR
_PASIVOS = re.compile(r"^(?:se (?:ve|muestra|lee|presenta)|aparece|texto|título|logo|fondo|pantalla con)\b", re.I)
_VERBO = re.compile(r"\b\w+(?:a|e|an|en)\b", re.I)


def sin_etiquetas(t: str) -> str:
    return re.sub(r"\s{2,}", " ", re.sub(r"\[[^\]]{1,30}\]", " ", str(t or ""))).strip()


def palabras(t: str) -> list[str]:
    return re.findall(r"[\wáéíóúñü]+", sin_etiquetas(t).lower())


def duracion_hablada(guion: dict) -> float:
    return sum(len(palabras(e.get("voz"))) for e in guion.get("escenas") or []) / 2.5


def revisar(guion: dict) -> dict:
    err, con = [], []
    if not isinstance(guion, dict):
        return {"errores": ["el guion debe ser un objeto"], "consejos": []}
    if len(str(guion.get("concepto") or "").strip()) < 12:
        err.append("falta «concepto»: la idea en una línea (qué giro lo hace distinto)")
    es = guion.get("escenas")
    if not isinstance(es, list) or not 2 <= len(es) <= 12:
        return {"errores": err + ["«escenas» debe traer de 2 a 12"], "consejos": con}
    vistas = []
    for i, e in enumerate(es, 1):
        if not isinstance(e, dict):
            err.append(f"escena {i}: debe ser un objeto")
            continue
        voz, ve = sin_etiquetas(e.get("voz")), str(e.get("se_ve") or "").strip()
        if len(ve) < 15:
            err.append(f"escena {i}: falta «se_ve» (qué PASA en pantalla)")
        elif _PASIVOS.match(ve) or not _VERBO.search(ve):
            con.append(f"escena {i}: en «se_ve» nada pasa; pon una acción (cae, se parte, persigue, se asoma…)")
        if not [x for x in e.get("elementos") or [] if str(x).strip()]:
            con.append(f"escena {i}: no trae elementos; dibuja al menos uno que actúe")
        if len(palabras(voz)) > 24:
            con.append(f"escena {i}: la voz es larga ({len(palabras(voz))} palabras); deja una idea por toma (≤ 16)")
        txt = " ".join(palabras(e.get("texto")))
        if txt and len(txt) > 8 and txt in " ".join(palabras(voz)) and len(palabras(e.get("texto"))) > 3:
            con.append(f"escena {i}: el texto en pantalla repite la voz; que sume algo distinto o quítalo")
        vistas.append(" ".join(palabras(ve))[:60])
        for c in _CLICHES:
            if c in (voz + " " + str(e.get("texto") or "")).lower():
                con.append(f"escena {i}: «{c}» es frase hecha; di algo concreto")
    if any(palabras(e.get("voz")) for e in es if isinstance(e, dict)):
        p1 = es[0] if isinstance(es[0], dict) else {}
        gancho = sin_etiquetas(p1.get("voz"))
        if gancho and not (re.search(r"[¿?!¡…]", gancho) or len(palabras(gancho)) <= 7):
            con.append("escena 1: el gancho no engancha; abre con pregunta, contradicción o acción corta")
        dur = float(guion.get("dur") or 0)
        habla = duracion_hablada(guion)
        if dur and not dur * 0.35 <= habla <= dur * 1.02:
            con.append(f"la voz dura ~{habla:.0f} s y el video {dur:.0f} s: ajústalo")
    else:
        con.append("ninguna escena trae voz: el video va narrado salvo que el usuario pida que no")
    n = len(elementos(guion))
    if n > 8:
        con.append(f"son {n} elementos: junta los estados de un mismo personaje en uno solo, con el mismo nombre en cada escena (4 a 7)")
    if len(set(vistas)) < len(vistas):
        con.append("hay dos escenas iguales en pantalla: cambia el lugar, el encuadre o la acción")
    return {"errores": err, "consejos": list(dict.fromkeys(con))[:8]}


def elementos(guion: dict) -> list[dict]:
    """[{que, escenas: [1, 3]}] sin repetir, en orden de aparición."""
    out: dict[str, dict] = {}
    for i, e in enumerate(guion.get("escenas") or [], 1):
        for x in (e.get("elementos") or []) if isinstance(e, dict) else []:
            q = re.sub(r"\s+", " ", str(x.get("que") if isinstance(x, dict) else x)).strip()[:160]
            if len(q) >= 3:
                out.setdefault(q.lower(), {"que": q, "escenas": []})["escenas"].append(i)
    return list(out.values())[:24]


def pulir(guion: dict, consejos: list[str], llamar=None) -> dict:
    """Una vuelta de la IA para quitar los puntos flojos antes de enseñarlo; si no mejora, se queda el original."""
    import json
    from . import autor
    llamar = llamar or autor._llamar
    try:
        n = llamar(prompt() + "\n\nGuion (dato):\n" + json.dumps(guion, ensure_ascii=False) + "\n\nCorrige solo esto, sin perder la idea:\n- "
                   + "\n- ".join(consejos) + '\nResponde {"guion":{…completo…}}.', [],
                   {"type": "object", "required": ["guion"], "properties": {"guion": {"type": "object"}}}, "creador:guion")["json"]["guion"]
    except Exception:  # sin la vuelta extra el guion sigue sirviendo
        return guion
    r = revisar(n)
    return {**guion, **n} if not r["errores"] and len(r["consejos"]) < len(consejos) else guion


def prompt() -> str:
    """Cómo se piensa y escribe un guion (va en el chat y en el conector; ~450 palabras)."""
    return """GUION PRIMERO (nunca dibujes sin guion aprobado). Objeto «deveyes-guion/1»:
{"concepto":"la idea en una línea, con su giro","dur":18,"aspecto":"9:16","tono":"cálido y pícaro","musica":"alegre","escenas":[
{"voz":"[curious] Son las cinco de la tarde… y la luna ya salió.","se_ve":"Caen banderines de lado a lado y se mecen; la luna se asoma tras el techo y resulta ser la espuma de un latte.","texto":"","elementos":["banderines","fachada de café al atardecer","luna que guiña"]}]}
Cómo pensarlo:
1. Busca el GIRO: ¿qué tiene de raro, gracioso o tierno lo que vende? Piensa 5 ideas, descarta las 3 primeras (son las obvias). Una sola idea por video.
2. Forma: gancho (1.5 s: pregunta, contradicción o algo que YA está pasando) → tensión o problema → giro → prueba concreta → remate con llamado, y al final regresa algo del principio (un objeto o chiste que vuelve).
3. Cada escena se puede ver con el sonido apagado: escribe qué PASA (verbos: cae, se parte, persigue, se asoma, sirve, estalla), quién lo hace y dónde. Cambia de lugar, encuadre o escala en cada una.
4. Voz en español de México, como habla la gente: 2 a 2.8 palabras por segundo, frases cortas, una idea. Una emoción por frase: [excited] [curious] [proud] [whispering] [laughing] [sighing] [confident] [shouting]. Deja un silencio antes del remate.
5. El texto en pantalla no repite la voz: suma un dato o un chiste (≤ 5 palabras) o no va.
6. Elementos: lo que actúa en cada escena, como se lo pedirías a un ilustrador («piñata de estrella que se rompe y suelta dulces»). TODO lo que no exista se dibuja nuevo: pide lo que el cuento necesite, no lo que ya hay. Un personaje u objeto que vuelve es UN SOLO elemento, con el MISMO nombre en todas sus escenas y todo lo que hace dentro («latte con cara que suspira, tamborilea, se emociona y brinda»); nunca uno por estado. Entre 4 y 7 elementos en total: los actores, dos o tres objetos y el escenario; confeti, brillos y textos no cuentan, los hace la pieza.
7. Música: en "musica" di en una frase la pista que este video necesita (género, instrumento propio, qué siente y dónde calla); después se compone una original solo para él; si el usuario subió una canción, {"archivo":"nombre.mp3"}.
8. Solo datos que dio el usuario. Nada de «calidad y servicio», «sin esfuerzo», «al siguiente nivel»."""
