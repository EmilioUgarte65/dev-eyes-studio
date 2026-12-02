# -*- coding: utf-8 -*-
"""Hacer un video paso a paso desde una terminal (Windows, Linux o la nube), sin abrir la app ni el conector. Lo usa la IA que solo tiene el repositorio.

    python -m videostudio.paso inicio  mi-video                     # revisa que todo esté y qué preguntarle al usuario
    python -m videostudio.paso guia    mi-video guion|mockup|musica|pelicula
    python -m videostudio.paso guion   mi-video                     # lee mi-video/guion.json            → ALTO: enseñarlo
    python -m videostudio.paso clave   mi-video                     # guarda la clave de Fish Audio (la lee de la entrada estándar o de DEVEYES_FISH_KEY)
    python -m videostudio.paso voces   mi-video "locutora cálida"   # voces para que el usuario escuche y elija
    python -m videostudio.paso voz     mi-video <id o liga>|sin_voz # la que eligió; sin_voz solo si lo pidió
    python -m videostudio.paso aprobar mi-video guion  --dijo "…"   # lo que contestó el usuario
    python -m videostudio.paso mockup  mi-video                     # lee mi-video/mockup.js   → mockup.jpg  → ALTO
    python -m videostudio.paso aprobar mi-video mockup --dijo "…"
    python -m videostudio.paso musica  mi-video                     # lee mi-video/musica.json → musica.wav
    python -m videostudio.paso previa  mi-video                     # lee mi-video/pelicula.js → cuadros.jpg + previa.mp4 → ALTO
    python -m videostudio.paso aprobar mi-video previa --dijo "…"
    python -m videostudio.paso final   mi-video                     # video.mp4

Los archivos del usuario (logo, fotos, SVG, modelos 3D, videos) van en mi-video/archivos/: su alias es el nombre sin extensión.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import time

from . import aprobaciones as A

PASOS = ("guion", "mockup", "previa")


def _leer(p: str, defecto=None):
    if not os.path.isfile(p):
        return defecto
    with open(p, encoding="utf-8-sig") as f:
        return json.load(f) if p.endswith(".json") else f.read()


class Video:
    def __init__(self, carpeta: str):
        self.d = os.path.abspath(carpeta)
        os.makedirs(os.path.join(self.d, "archivos"), exist_ok=True)
        self.e = _leer(self.r("estado.json"), {}) or {}

    def r(self, n: str) -> str:
        return os.path.join(self.d, n)

    def guardar(self) -> None:
        with open(self.r("estado.json"), "w", encoding="utf-8") as f:
            json.dump(self.e, f, ensure_ascii=False, indent=1)

    # ------------------------------------------------------------ lo que escribe la IA
    def guion(self) -> dict:
        g = _leer(self.r("guion.json"))
        if not isinstance(g, dict):
            raise ValueError(f"Falta {self.r('guion.json')}. Primero: python -m videostudio.paso guia {self.d} guion")
        if self.e.get("voz") == "sin_voz":
            g["voz"] = False
        m = _leer(self.r("musica.json"))
        if isinstance(m, dict) and m.get("partitura"):
            g["musica"] = m
        return g

    def codigo(self, n: str, guia: str) -> str:
        c = _leer(self.r(n))
        if not c:
            raise ValueError(f"Falta {self.r(n)}. Primero: python -m videostudio.paso guia {self.d} {guia}")
        return c

    def recursos(self) -> dict:
        from videostudio.lienzo import recursos
        d = self.r("archivos")
        todos = {os.path.splitext(f)[0]: os.path.join(d, f) for f in sorted(os.listdir(d)) if os.path.isfile(os.path.join(d, f))}
        rec = recursos.preparar(todos)
        if rec["errores"]:
            raise ValueError("; ".join(rec["errores"][:5]))
        return rec

    def marca(self) -> dict | None:
        m = _leer(self.r("marca.json"), {}) or {}
        logo = next((os.path.join(self.r("archivos"), f) for f in sorted(os.listdir(self.r("archivos"))) if f.lower().startswith("logo")), None)
        if logo and not m.get("logo"):
            m["logo"] = logo
        return m or None

    # ------------------------------------------------------------ autorizaciones
    def huella(self, paso: str) -> str:
        g = {k: v for k, v in self.guion().items() if k != "musica"}
        return A.huella(g) if paso == "guion" else A.huella(g, self.codigo("mockup.js", "mockup")) if paso == "mockup" else \
            A.huella(g, self.codigo("pelicula.js", "pelicula"), _leer(self.r("musica.json")))

    def exige(self, paso: str, como: str) -> None:
        ok = (self.e.get("aprobado") or {}).get(paso) or {}
        que = {"guion": "el guion", "mockup": "el mock-up", "previa": "la vista previa"}[paso]
        A.respuesta(ok.get("dijo"), que, como + f" Después: python -m videostudio.paso aprobar \"{self.d}\" {paso} --dijo \"sus palabras\".")
        if ok.get("huella") != self.huella(paso):
            raise A.FaltaUsuario(f"ALTO: {que} cambió después de que el usuario lo autorizó. {como} Termina tu turno y espera su respuesta.")

    def ensenado(self, paso: str) -> None:
        self.e.setdefault("ensenado", {})[paso] = {"huella": self.huella(paso), "cuando": time.strftime("%Y-%m-%d %H:%M:%S")}
        self.guardar()


# ------------------------------------------------------------------ órdenes
def inicio(v: Video, *_):
    from videostudio.escenas.navegador import buscar_navegador, hay_playwright
    faltan = []
    if not shutil.which("ffmpeg"):
        faltan.append("ffmpeg (Windows: winget install Gyan.FFmpeg; Linux: apt-get install ffmpeg)")
    if not hay_playwright():
        faltan.append("playwright (python -m pip install -r requirements-nube.txt)")
    elif not buscar_navegador():
        faltan.append("un navegador (Edge o Chrome; en Linux: apt-get install chromium, o python -m playwright install --with-deps chromium)")
    print("FALTA INSTALAR:\n- " + "\n- ".join(faltan) if faltan else "Todo listo para dibujar y exportar.")
    print("\n" + A.aviso_voz())
    print(f"\nPon en {v.r('archivos')} el logo y los archivos que dio el usuario. Sigue: python -m videostudio.paso guia \"{v.d}\" guion")
    return 1 if faltan else 0


def guia(v: Video, cual: str = "guion", *_):
    from videostudio import lienzo
    from videostudio.lienzo import maqueta, objetos
    if cual == "guion":
        from videostudio.creador import guion as G, refinar
        print(refinar.metodo() + "\n\n" + G.prompt() + f"\n\nEscríbelo en {v.r('guion.json')} y corre: python -m videostudio.paso guion \"{v.d}\"\n\n" + A.aviso_voz())
        return
    g = v.guion()
    extra = lienzo.con_archivos(v.recursos())
    if cual == "mockup":
        v.exige("guion", "Enséñale el guion en una tabla.")
        print(maqueta.prompt() + extra + objetos.referencia(g) + f"\n\nEscríbelo en {v.r('mockup.js')} y corre: python -m videostudio.paso mockup \"{v.d}\"")
    elif cual == "musica":
        v.exige("mockup", "Enséñale mockup.jpg.")
        A.voz(v.e.get("voz"))
        from videostudio import compositor_musica as cm
        from videostudio.creador import musica as Mu
        print(cm.prompt_para_ia() + "\n\nCOMPÓN SOLO PARA ESTA PELÍCULA:\n" + Mu._pelicula(g, lienzo.tiempos(g))
              + f"\n\nEscribe {{\"partitura\":…,\"golpes\":[…]}} en {v.r('musica.json')} y corre: python -m videostudio.paso musica \"{v.d}\"")
    elif cual == "pelicula":
        v.exige("mockup", "Enséñale mockup.jpg.")
        A.voz(v.e.get("voz"))
        print(lienzo.prompt() + extra + "\n\nTIEMPOS REALES de la voz: " + json.dumps(lienzo.tiempos(g), ensure_ascii=False) + objetos.referencia(g)
              + f"\n\nEscríbelo en {v.r('pelicula.js')} (con las mismas funciones del mock-up autorizado) y corre: python -m videostudio.paso previa \"{v.d}\"")
    else:
        raise ValueError("guías: guion, mockup, musica, pelicula")


def guion(v: Video, *_):
    from videostudio.creador import guion as G
    g = v.guion()
    r = G.revisar(g)
    if r["errores"]:
        raise ValueError("Corrige el guion:\n- " + "\n- ".join(map(str, r["errores"])))
    if r["consejos"]:
        print("PUNTOS FLOJOS: mejóralos y vuelve a correr esto antes de enseñarlo:\n- " + "\n- ".join(map(str, r["consejos"])) + "\n")
    print("| # | Se oye | Se ve | Texto en pantalla |\n|---|---|---|---|")
    for i, e in enumerate(g["escenas"], 1):
        print(f"| {i} | {e.get('voz') or '—'} | {e.get('se_ve') or ''} | {e.get('texto') or '—'} |")
    v.ensenado("guion")
    muda = v.e.get("voz") == "sin_voz"
    print("\nALTO. Pégale esta tabla al usuario en el chat y pregúntale si así o qué cambia. " + ("" if muda else A.aviso_voz()) + "\nTERMINA TU TURNO AQUÍ. Cuando conteste:\n"
          + ("" if muda else f"  python -m videostudio.paso voz \"{v.d}\" <id o liga de la voz que eligió>   (si ya había una elegida: fish)\n") +
          f"  python -m videostudio.paso aprobar \"{v.d}\" guion --dijo \"sus palabras\"")


def clave(v: Video, *_):
    """Guarda la clave sin enseñarla: `… | python -m videostudio.paso clave mi-video`."""
    from videostudio.voces.motores import fish
    k = (sys.stdin.readline() if not sys.stdin.isatty() else "").strip()
    r = fish.conectar(k) if k else fish.probar_clave()
    print("Clave de Fish Audio conectada." if r["ok"] else f"No funcionó: {r.get('motivo')}. Pídele al usuario que la revise.")
    return 0 if r["ok"] else 1


def voces(v: Video, texto: str = "", *_):
    from videostudio.voces.motores import fish
    for i, x in enumerate(fish.buscar_voces(texto), 1):
        print(f"{i}. {x['nombre']} — {x['descripcion'] or 'sin descripción'} — oír: {x['oir']}")
    print("\nALTO. Dale al usuario de 3 a 5 (ninguna de famosos ni de personajes ajenos) con su liga para oírlas y que elija. Después: "
          f"python -m videostudio.paso voz \"{v.d}\" <liga>")


def voz(v: Video, cual: str = "", *_):
    from videostudio.voces.motores import fish
    if fish.id_de(cual) and A.hay_fish():
        fish.config_guardar(voz_defecto=fish.id_de(cual))
    v.e["voz"] = A.voz(cual)
    v.guardar()
    print(f"Voz: {v.e['voz']}")


def aprobar(v: Video, paso: str = "", *resto):
    if paso not in PASOS:
        raise ValueError("aprobar guion | mockup | previa")
    dijo = resto[resto.index("--dijo") + 1] if "--dijo" in resto and resto.index("--dijo") + 1 < len(resto) else ""
    dijo = A.respuesta(dijo, paso, "Enséñaselo y pregúntale.")
    vis = (v.e.get("ensenado") or {}).get(paso) or {}
    if vis.get("huella") != v.huella(paso):
        raise A.FaltaUsuario(f"ALTO: esta versión de «{paso}» no se ha sacado para enseñarla. Corre antes: python -m videostudio.paso {paso} \"{v.d}\"")
    v.e.setdefault("aprobado", {})[paso] = {"dijo": dijo, "huella": v.huella(paso), "cuando": time.strftime("%Y-%m-%d %H:%M:%S")}
    v.guardar()
    print(f"Autorizado: {paso}. Sigue: python -m videostudio.paso guia \"{v.d}\" " + {"guion": "mockup", "mockup": "musica", "previa": ""}[paso]
          if paso != "previa" else f"Autorizado. Sigue: python -m videostudio.paso final \"{v.d}\"")


def _defectos(medido: list[str], que: str) -> None:
    if medido:
        print(f"DEFECTOS MEDIDOS (reales, en los pixeles): corrígelos y vuelve a correr {que} antes de enseñarlo:\n- " + "\n- ".join(medido))


def mockup(v: Video, *_):
    from videostudio.lienzo import maqueta
    v.exige("guion", "Enséñale el guion en una tabla.")
    cod = v.codigo("mockup.js", "mockup")
    errs = maqueta.validar(cod)
    if errs:
        raise ValueError("Corrige mockup.js: " + "; ".join(errs))
    jpg, medido = maqueta.revisada(v.guion(), cod, marca=v.marca(), recursos=v.recursos())
    with open(v.r("mockup.jpg"), "wb") as f:
        f.write(jpg)
    print(f"Imagen: {v.r('mockup.jpg')}")
    _defectos(medido, "mockup")
    if medido and "--asi" not in _:
        return 2
    v.ensenado("mockup")
    print(maqueta._RUBRICA.split("Responde {")[0] + "\nMÍRALA tú primero con esa rúbrica y corrige hasta que llegue a 8.\n"
          "ALTO. Enséñale al usuario LA IMAGEN mockup.jpg en el chat (adjunta o incrustada, no descrita) y pregúntale si así o qué cambia. TERMINA TU TURNO AQUÍ. "
          f"Cuando conteste:\n  python -m videostudio.paso aprobar \"{v.d}\" mockup --dijo \"sus palabras\"" + ("" if A.hay_voz() or v.e.get("voz") == "sin_voz" else "\n\n" + A.aviso_voz()))


def musica(v: Video, *_):
    from videostudio import lienzo
    from videostudio.creador import musica as Mu
    m = _leer(v.r("musica.json"))
    if not isinstance(m, dict) or not m.get("partitura"):
        raise ValueError(f"Falta musica.json. Primero: python -m videostudio.paso guia \"{v.d}\" musica")
    A.voz(v.e.get("voz"))
    ts = lienzo.tiempos(v.guion())
    r = Mu.tocar({"partitura": m["partitura"], "golpes": Mu.limpiar_golpes(m.get("golpes"), ts[-1]["t1"])}, ts, v.r("musica.wav"))
    print(json.dumps({k: x for k, x in r.items() if k != "ruta"}, ensure_ascii=False, default=str)[:3000])
    print("Corrige musica.json si algo salió flojo. Sigue: python -m videostudio.paso guia \"" + v.d + "\" pelicula")


def _con_voz(v: Video, p: dict) -> None:
    """Si el usuario eligió voz, el video sale con voz o no sale."""
    import copy
    from videostudio import movimiento as mv
    if v.e.get("voz") == "sin_voz":
        return
    r = mv.preparar_voz(copy.deepcopy(p), calidad="rapida")
    if not r["ok"]:
        raise A.FaltaUsuario(f"ALTO: la voz elegida ({v.e.get('voz')}) no se pudo generar: {r['aviso']}\nDíselo al usuario con ese motivo y arréglalo con él "
                             "(clave, saldo o internet); no uses otra voz ni entregues el video mudo.\n\n" + A.PREGUNTA_VOZ)


def _pieza(v: Video) -> dict:
    from videostudio import lienzo, movimiento as mv
    cod = v.codigo("pelicula.js", "pelicula")
    errs = lienzo.validar(cod)
    if errs:
        raise ValueError("Corrige pelicula.js: " + "; ".join(errs))
    p = lienzo.pieza_de(v.guion(), cod, marca=v.marca(), recursos=v.recursos())
    errs = mv.validar(p)
    if errs:
        raise ValueError("Corrige la película: " + "; ".join(errs[:6]))
    return p


def previa(v: Video, *resto):
    import copy
    from videostudio import lienzo, movimiento as mv
    v.exige("guion", "Enséñale el guion en una tabla.")
    v.exige("mockup", "Enséñale la imagen mockup.jpg.")
    v.e["voz"] = A.voz(v.e.get("voz"))
    p = _pieza(v)
    _con_voz(v, p)
    cuadros, medido = lienzo.revisar_cuadros(v.guion(), v.codigo("pelicula.js", "pelicula"), marca=v.marca(), recursos=v.recursos())
    with open(v.r("cuadros.jpg"), "wb") as f:
        f.write(cuadros)
    print(f"Cuadros: {v.r('cuadros.jpg')}")
    _defectos(medido, "previa")
    if medido and "--asi" not in resto:
        return 2
    r = mv.renderizar(copy.deepcopy(p), v.r("previa.mp4"), modo="rapido", voz="rapida")
    v.ensenado("previa")
    print(f"Vista previa: {v.r('previa.mp4')} ({r['dur']} s, calidad de borrador, " + ("sin voz" if v.e.get("voz") == "sin_voz" else "con voz") + " y con música)" + (f"\nAviso de voz: {r['aviso_voz']}" if r["aviso_voz"] else ""))
    print(lienzo._RUBRICA.split("Responde {")[0] + "\nMIRA cuadros.jpg con esa rúbrica y corrige hasta 8.\n"
          "ALTO. Dale al usuario previa.mp4 y cuadros.jpg en el chat y pregúntale si así o qué cambia. TERMINA TU TURNO AQUÍ. Cuando conteste:\n"
          f"  python -m videostudio.paso aprobar \"{v.d}\" previa --dijo \"sus palabras\"")


def final(v: Video, *_):
    from videostudio import movimiento as mv
    from videostudio.lienzo import objetos
    v.exige("guion", "Enséñale el guion en una tabla.")
    v.exige("mockup", "Enséñale la imagen mockup.jpg.")
    v.exige("previa", "Dale previa.mp4.")
    p = _pieza(v)
    _con_voz(v, p)
    r = mv.renderizar(p, v.r("video.mp4"), modo="alta", voz="rapida")
    objetos.guardar_de(v.codigo("pelicula.js", "pelicula"), v.guion())
    print(f"LISTO: {v.r('video.mp4')} ({r['dur']} s)")


ORDENES = {f.__name__: f for f in (inicio, guia, guion, clave, voces, voz, aprobar, mockup, musica, previa, final)}


def main(argv: list[str]) -> int:
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    if len(argv) < 2 or argv[0] not in ORDENES:
        print(__doc__)
        return 1
    try:
        return int(ORDENES[argv[0]](Video(argv[1]), *argv[2:]) or 0)
    except A.FaltaUsuario as ex:
        print(ex)
        return 3
    except Exception as ex:  # el que lo corre es una IA: el error tiene que decirle qué corregir
        print(f"ERROR ({type(ex).__name__}): {str(ex)[:1500]}")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
