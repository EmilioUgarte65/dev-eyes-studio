# -*- coding: utf-8 -*-
"""Conector MCP local de Dev-eyes Studio (stdio, JSON-RPC 2.0, protocolo MCP 2024-11-05).

Sin dependencias externas: Claude Desktop / Claude Code lo lanzan como `python -m videostudio.mcp_server`.
Los motores (HyperFrames, Remotion) se usan directo; proyectos y agente conversacional se hablan con la app local
(`DEVEYES_URL`, o el puerto de Ajustes, 8765 por defecto) que se puede arrancar con la herramienta `iniciar_estudio`.
Todo corre con prioridad baja y concurrencia acotada para que la PC no batalle.
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

VERSION_PROTOCOLO = "2024-11-05"
NOMBRE = "dev-eyes-studio"
VERSION = "1.0.0"
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


_url_viva: str | None = None


def url_app() -> str:
    if os.environ.get("DEVEYES_URL"):
        return os.environ["DEVEYES_URL"].rstrip("/")
    return _url_viva or f"http://127.0.0.1:{_puerto()}"


def _puerto() -> int:
    try:
        from videostudio.ajustes import config
        return int(config.valor("puerto") or 8765)
    except Exception:  # sin Ajustes legibles se usa el puerto de fábrica
        return 8765


def _es_la_app(u: str) -> bool:
    try:
        with urllib.request.urlopen(u + "/openapi.json", timeout=20) as r:
            return "Dev-eyes" in r.read(4000).decode("utf-8", "replace")
    except (OSError, ValueError):
        return u == _url_viva        # ya se sabía que es la app y su puerto sigue abierto: está ocupada renderizando


def _buscar_app() -> bool:
    """La app usa el puerto de Ajustes o, si está ocupado, uno de los 19 siguientes (ajustes/lanzar.py): la busca."""
    global _url_viva
    if os.environ.get("DEVEYES_URL"):
        return _es_la_app(url_app())
    base = _puerto()
    for u in ([_url_viva] if _url_viva else []) + [f"http://127.0.0.1:{p}" for p in range(base, base + 20)]:
        with socket.socket() as s:
            s.settimeout(0.3)
            if s.connect_ex(("127.0.0.1", int(u.rsplit(":", 1)[1]))) != 0:
                continue
        if _es_la_app(u):
            _url_viva = u
            return True
    _url_viva = None
    return False


def _http(metodo: str, ruta: str, cuerpo: dict | None = None, timeout: float = 600.0):
    datos = json.dumps(cuerpo).encode("utf-8") if cuerpo is not None else None
    req = urllib.request.Request(url_app() + ruta, data=datos, method=metodo,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8") or "null")
    except urllib.error.HTTPError as e:
        detalle = e.read().decode("utf-8", "replace")[:500]
        raise RuntimeError(f"La app respondió {e.code}: {detalle}")
    except (urllib.error.URLError, ConnectionError, TimeoutError):
        raise RuntimeError("Dev-eyes Studio no está abierto. Usa la herramienta `iniciar_estudio` (o ejecuta iniciar.bat).")


def _esquema(props: dict | None = None, requeridos: list | None = None) -> dict:
    return {"type": "object", "properties": props or {}, "required": requeridos or []}


_MODO = {"type": "string", "enum": ["ligero", "final"], "description": "ligero = vista previa 540p rápida; final = 1080p"}

HERRAMIENTAS = {
    "estado_estudio": ("Estado de Dev-eyes Studio: si la app está abierta, motores disponibles (HyperFrames, Remotion), "
                       "recursos de la PC y licencias.", _esquema()),
    "iniciar_estudio": ("Arranca la interfaz local de Dev-eyes Studio en segundo plano (prioridad baja, sin abrir navegador).",
                        _esquema()),
    "listar_proyectos": ("Lista los proyectos de video de Dev-eyes Studio.", _esquema()),
    "crear_proyecto": ("Crea un proyecto de video nuevo.", _esquema({"nombre": {"type": "string"}}, ["nombre"])),
    "pedir_al_agente": ("Habla con el agente de video del proyecto: dile lo que quieres (editar un video crudo, hacer uno desde cero, "
                        "promo de un programa con su liga) y te responde.",
                        _esquema({"proyecto_id": {"type": "string"}, "mensaje": {"type": "string"}}, ["proyecto_id", "mensaje"])),
    "agregar_archivo": ("Agrega al proyecto un archivo de esta PC (video crudo, audio, imagen o logo) por su ruta. La app "
                        "analiza los videos en segundo plano; luego pide la edición con `pedir_al_agente`.",
                        _esquema({"proyecto_id": {"type": "string"}, "ruta": {"type": "string"},
                                  "rol": {"type": "string", "description": "opcional: logo, musica, video, imagen"}},
                                 ["proyecto_id", "ruta"])),
    "avance_proyecto": ("Cómo va el proyecto: tarea en curso, porcentaje, errores, últimos mensajes del agente y la ruta de "
                        "la vista previa y del video final si ya existen.",
                        _esquema({"proyecto_id": {"type": "string"}}, ["proyecto_id"])),
    "video_final": ("Lanza el render final del proyecto (calidad completa, con revisión automática). Consulta el avance con "
                    "`avance_proyecto`.", _esquema({"proyecto_id": {"type": "string"}}, ["proyecto_id"])),
    "cancelar": ("Cancela la tarea en curso del proyecto.", _esquema({"proyecto_id": {"type": "string"}}, ["proyecto_id"])),
    "guia_de_video": ("Antes de hacer un video con animación, lee esto una vez: cómo se escribe la pieza, los 14 estilos y sus "
                      "reglas.", _esquema()),
    "vista_previa": ("Vista previa INMEDIATA y en movimiento de un video animado (2 a 4 s, sin renderizar). Muéstrala SIEMPRE "
                     "antes de `crear_video` y pregunta si así o qué cambia. `pieza` se escribe como dice `guia_de_video`.",
                     _esquema({"pieza": {"type": "object"}}, ["pieza"])),
    "crear_video": ("Renderiza en MP4 la pieza ya aprobada en la vista previa, con música y efectos. Devuelve la ruta del video.",
                    _esquema({"pieza": {"type": "object"}, "nombre": {"type": "string", "description": "nombre del archivo"},
                              "calidad": {"type": "string", "enum": ["rapido", "alta", "maxima", "4k"]},
                              "proyecto_id": {"type": "string", "description": "opcional: lo agrega a ese proyecto"}}, ["pieza"])),
    "resultado_trabajo": ("Espera el resultado de una herramienta que contestó «en_curso» (hasta 45 s por llamada).",
                          _esquema({"trabajo_id": {"type": "string"}}, ["trabajo_id"])),
    "renderizar_hyperframes": ("Renderiza una composición HTML/CSS/JS (GSAP, canvas) a MP4 con HyperFrames. Sin html usa una plantilla de título.",
                               _esquema({"html": {"type": "string"}, "css": {"type": "string"}, "js": {"type": "string"},
                                         "titulo": {"type": "string"}, "subtitulo": {"type": "string"},
                                         "duracion_s": {"type": "number"}, "ancho": {"type": "integer"},
                                         "alto": {"type": "integer"}, "fps": {"type": "integer"}, "modo": _MODO,
                                         "salida": {"type": "string"}})),
    "renderizar_remotion": ("Renderiza una composición React/TSX a MP4 con Remotion (se instala bajo demanda la primera vez; "
                            "licencia gratuita solo hasta 3 empleados).",
                            _esquema({"codigo_tsx": {"type": "string"}, "titulo": {"type": "string"}, "subtitulo": {"type": "string"},
                                      "duracion_s": {"type": "number"}, "ancho": {"type": "integer"}, "alto": {"type": "integer"},
                                      "fps": {"type": "integer"}, "modo": _MODO, "instalar_si_falta": {"type": "boolean"},
                                      "salida": {"type": "string"}})),
    "vista_previa_ligera": ("Atajo: render rápido y ligero (540p) de HyperFrames o Remotion para revisar antes del final.",
                            _esquema({"motor": {"type": "string", "enum": ["hyperframes", "remotion"]},
                                      "titulo": {"type": "string"}, "subtitulo": {"type": "string"}}, ["motor"])),
    "exportar_video": ("Atajo: render final (1080p) de HyperFrames o Remotion, con CPU/RAM acotadas.",
                       _esquema({"motor": {"type": "string", "enum": ["hyperframes", "remotion"]},
                                 "titulo": {"type": "string"}, "subtitulo": {"type": "string"}}, ["motor"])),
}


RECURSO_PREVIA = "ui://dev-eyes-studio/previa.html"
INSTRUCCIONES = ("Dev-eyes Studio hace y edita videos en esta PC. Para un video animado nuevo: guia_de_video → vista_previa (enséñala y "
                 "pide visto bueno) → crear_video. Para editar un video del usuario: iniciar_estudio si hace falta → crear_proyecto → "
                 "agregar_archivo → pedir_al_agente → avance_proyecto hasta que termine → video_final. Habla en español sencillo, sin "
                 "tecnicismos, y da siempre la ruta del archivo.")


def _carpeta_videos() -> str:
    from videostudio import instalado
    d = (os.path.join(os.path.dirname(instalado.carpeta_proyectos()), "Videos") if instalado.es_instalada()
         else os.path.join(RAIZ, "salidas", "videos"))
    os.makedirs(d, exist_ok=True)
    return d


def _nombre_archivo(pieza: dict, nombre: str | None, ext: str) -> str:
    import re
    base = nombre or (pieza.get("marca") or {}).get("nombre") or (pieza.get("escenas") or [{}])[0].get("titulo") or "video"
    base = re.sub(r"[^\w áéíóúñÁÉÍÓÚÑ-]+", "", str(base)).strip()[:50] or "video"
    ruta, n = os.path.join(_carpeta_videos(), base + ext), 2
    while os.path.exists(ruta):
        ruta, n = os.path.join(_carpeta_videos(), f"{base} {n}{ext}"), n + 1
    return ruta


def _pieza(a: dict) -> dict:
    from videostudio import movimiento as mv
    p = a.get("pieza")
    if isinstance(p, str):
        p = json.loads(p)
    errs = mv.validar(p)
    if errs:
        raise ValueError("Corrige la pieza: " + "; ".join(errs[:6]))
    return mv.normalizar(p)


def _vista_previa(a: dict) -> dict:
    """Guion en imagen (lo ve cualquier cliente), la pieza para la previa en vivo dentro de Claude (MCP Apps) y un .html."""
    import base64
    import tempfile
    from videostudio import movimiento as mv
    p = _pieza(a)
    html = os.path.join(tempfile.gettempdir(), "dev-eyes-previa.html")
    with open(html, "w", encoding="utf-8") as f:
        f.write(mv.previa_html(p))
    jpg = base64.b64encode(mv.previa_imagen(p)).decode("ascii")
    dur = p.get("duracion") or sum(float(e.get("dur") or 0) for e in p.get("escenas") or [])
    return {"_resultado_mcp": {
        "content": [{"type": "text", "text": f"Vista previa lista ({float(dur):.0f} s, {p.get('aspecto')}). En movimiento, en el "
                     f"navegador: {html}\nSi le gusta al usuario, usa crear_video con la misma pieza."},
                    {"type": "image", "data": jpg, "mimeType": "image/jpeg"}],
        "structuredContent": {"pieza": p}, "isError": False}}


def _crear_video(a: dict) -> dict:
    from videostudio import movimiento as mv
    from videostudio.engine import procesos
    p = _pieza(a)
    salida = _nombre_archivo(p, a.get("nombre"), ".mp4")
    with procesos.tarea("mcp-" + uuid.uuid4().hex[:6]):
        r = mv.renderizar(p, salida, modo=a.get("calidad") or "alta")
    out = {"video": salida, "segundos": (r or {}).get("segundos"), "duracion_s": (r or {}).get("duracion") or p.get("duracion")}
    if a.get("proyecto_id") and _app_abierta():
        out["agregado"] = llamar_herramienta("agregar_archivo", {"proyecto_id": a["proyecto_id"], "ruta": salida}).get("nombre")
    return out


def _salida_defecto(prefijo: str) -> str:
    import uuid
    carpeta = os.path.join(RAIZ, "salidas", "motores")
    os.makedirs(carpeta, exist_ok=True)
    return os.path.join(carpeta, f"{prefijo}_{uuid.uuid4().hex[:8]}.mp4")


def _render(motor: str, a: dict, modo: str):
    from videostudio import motores_externos as me
    if motor == "hyperframes":
        html = a.get("html")
        malos = me.seguridad.revisar_html(html or "", a.get("css", ""), a.get("js", ""))
        if malos:
            raise ValueError("El código no pasó la revisión de seguridad: " + "; ".join(malos))
        if not html:
            html = me.plantilla_titulo_hf(a.get("titulo") or "Dev-eyes Studio", a.get("subtitulo", ""),
                                          duracion_s=float(a.get("duracion_s") or 4.0),
                                          ancho=int(a.get("ancho") or 1080), alto=int(a.get("alto") or 1920))
        return me.renderizar_hyperframes(salida=os.path.abspath(a.get("salida") or _salida_defecto("hyperframes")),
                                         html=html, css=a.get("css", ""), js=a.get("js", ""),
                                         duracion_s=float(a.get("duracion_s") or 4.0), ancho=int(a.get("ancho") or 1080),
                                         alto=int(a.get("alto") or 1920), fps=int(a.get("fps") or 30), modo=modo)
    malos = me.seguridad.revisar_tsx(a.get("codigo_tsx") or "")
    if malos:
        raise ValueError("El código no pasó la revisión de seguridad: " + "; ".join(malos))
    codigo = a.get("codigo_tsx") or me.plantilla_tsx(a.get("titulo") or "Dev-eyes Studio", a.get("subtitulo") or "Hecho con Remotion")
    return me.renderizar_remotion(salida=os.path.abspath(a.get("salida") or _salida_defecto("remotion")), codigo_tsx=codigo,
                                  duracion_s=float(a.get("duracion_s") or 4.0), ancho=int(a.get("ancho") or 1080),
                                  alto=int(a.get("alto") or 1920), fps=int(a.get("fps") or 30), modo=modo,
                                  instalar_si_falta=bool(a.get("instalar_si_falta")))


def _app_abierta() -> bool:
    return _buscar_app()


def _pid(a: dict) -> str:
    p = str(a.get("proyecto_id") or "")
    if not p or "/" in p or "\\" in p or ".." in p:
        raise ValueError("proyecto_id inválido; usa el id que da listar_proyectos")
    return urllib.parse.quote(p)


def _avance(pid: str) -> dict:
    e = _http("GET", f"/api/proyectos/{pid}/estado")
    c = _http("GET", f"/api/proyectos/{pid}/chat")
    p = _http("GET", f"/api/proyectos/{pid}")
    vistos = [{"de": m.get("rol"), "texto": str(m.get("texto") or "")[:1500], "opciones": m.get("opciones") or []}
              for m in c.get("mensajes") or [] if m.get("texto") and not m.get("oculto")][-6:]
    videos = {}
    for cual, nom in (("vista_previa", "preview.mp4"), ("final", "final.mp4")):
        r = os.path.join(p.get("carpeta") or "", "salidas", nom)
        if p.get("carpeta") and os.path.isfile(r):
            videos[cual] = r
    return {"trabajando": bool(e.get("corriendo") or c.get("trabajando")), "tarea": e.get("tarea"), "paso": e.get("paso"),
            "progreso": e.get("progreso"), "error": e.get("error"), "sugerencia": e.get("sugerencia"),
            "mensajes": vistos, "videos": videos}


# Claude corta una herramienta que tarda mucho: lo largo sigue en un hilo y se recoge con `resultado_trabajo`.
ESPERA_S = 45.0
_trabajos: dict[str, dict] = {}


def _esperar(tid: str, espera: float) -> dict:
    t = _trabajos[tid]
    t["listo"].wait(espera)
    if not t["listo"].is_set():
        return {"en_curso": True, "trabajo_id": tid, "herramienta": t["nombre"], "segundos": round(time.time() - t["t0"]),
                "nota": "Sigue trabajando. Vuelve a llamar resultado_trabajo con este trabajo_id."}
    _trabajos.pop(tid, None)
    if t["error"] is not None:
        raise t["error"]
    return t["valor"]


def ejecutar(nombre: str, a: dict, espera: float | None = None):
    """Llama la herramienta sin bloquear más de `espera` segundos."""
    espera = ESPERA_S if espera is None else espera
    if nombre == "resultado_trabajo":
        tid = str(a.get("trabajo_id") or "")
        if tid not in _trabajos:
            raise ValueError("Ese trabajo no existe o su resultado ya se entregó.")
        return _esperar(tid, espera)
    tid = uuid.uuid4().hex[:8]
    t = _trabajos[tid] = {"nombre": nombre, "t0": time.time(), "listo": threading.Event(), "valor": None, "error": None}

    def correr():
        try:
            t["valor"] = llamar_herramienta(nombre, a)
        except Exception as e:  # se entrega al recoger el resultado
            t["error"] = e
        finally:
            t["listo"].set()
    threading.Thread(target=correr, name=f"mcp-{nombre}", daemon=True).start()
    return _esperar(tid, espera)


_DE_APP = ("listar_proyectos", "crear_proyecto", "pedir_al_agente", "agregar_archivo", "avance_proyecto", "video_final",
           "cancelar")


def llamar_herramienta(nombre: str, a: dict):
    if nombre == "guia_de_video":
        from videostudio import movimiento as mv
        mv.calentar()
        return mv.prompt_para_ia()
    if nombre == "vista_previa":
        return _vista_previa(a)
    if nombre == "crear_video":
        return _crear_video(a)
    if nombre == "estado_estudio":
        from videostudio import motores_externos as me
        abierta = _app_abierta()
        return {"app_abierta": abierta, "url": url_app(), **me.estado()}
    if nombre == "iniciar_estudio":
        if _app_abierta():
            return {"ya_abierta": True, "url": url_app()}
        bat = os.path.join(RAIZ, "iniciar.bat")
        flags = 0x00004000 | 0x00000008 | 0x08000000 if os.name == "nt" else 0   # BELOW_NORMAL | DETACHED | NO_WINDOW
        subprocess.Popen(["cmd", "/c", bat, "--sin-navegador"] if os.name == "nt" else [bat], cwd=RAIZ,
                         creationflags=flags, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return {"iniciando": True, "url": url_app(), "nota": "Espera unos segundos y vuelve a llamar estado_estudio."}
    if nombre in _DE_APP and not _app_abierta():
        raise RuntimeError("Dev-eyes Studio no está abierto. Usa la herramienta `iniciar_estudio` (o ejecuta iniciar.bat).")
    if nombre == "listar_proyectos":
        return _http("GET", "/api/proyectos")
    if nombre == "crear_proyecto":
        return _http("POST", "/api/proyectos", {"nombre": a["nombre"]})
    if nombre == "pedir_al_agente":
        r = _http("POST", f"/api/proyectos/{_pid(a)}/chat", {"texto": a["mensaje"]})
        m = r.get("mensaje") or {}
        return {"respuesta": m.get("texto"), "opciones": m.get("opciones") or [], "tarea_lanzada": r.get("tarea"),
                "nota": "Consulta avance_proyecto para ver cuándo termina." if r.get("tarea") else None}
    if nombre == "agregar_archivo":
        m = _http("POST", f"/api/proyectos/{_pid(a)}/medios", {"ruta": a["ruta"], "rol": a.get("rol")})
        _http("POST", f"/api/proyectos/{_pid(a)}/chat/evento",
              {"tipo": "adjunto", "texto": f"Agregaste {os.path.basename(a['ruta'])}."})
        return m
    if nombre == "avance_proyecto":
        return _avance(_pid(a))
    if nombre == "video_final":
        return _http("POST", f"/api/proyectos/{_pid(a)}/tareas/final", {})
    if nombre == "cancelar":
        return _http("POST", f"/api/proyectos/{_pid(a)}/cancelar", {})
    if nombre == "renderizar_hyperframes":
        return _render("hyperframes", a, a.get("modo") or "ligero")
    if nombre == "renderizar_remotion":
        return _render("remotion", a, a.get("modo") or "ligero")
    if nombre in ("vista_previa_ligera", "exportar_video"):
        return _render(a["motor"], a, "ligero" if nombre == "vista_previa_ligera" else "final")
    raise KeyError(nombre)


def _version(pedida) -> str:
    """Las versiones de MCP que este servidor cumple (solo usa tools/list y tools/call)."""
    return pedida if pedida in ("2024-11-05", "2025-03-26", "2025-06-18") else VERSION_PROTOCOLO


def manejar(msg: dict) -> dict | None:
    """Procesa un mensaje JSON-RPC y devuelve la respuesta (None si es notificación)."""
    metodo, id_ = msg.get("method"), msg.get("id")
    if id_ is None:
        return None
    if metodo == "initialize":
        return {"jsonrpc": "2.0", "id": id_, "result": {
            "protocolVersion": _version((msg.get("params") or {}).get("protocolVersion")), "capabilities": {"tools": {}, "resources": {}}, "instructions": INSTRUCCIONES,
            "serverInfo": {"name": NOMBRE, "version": VERSION}}}
    if metodo == "ping":
        return {"jsonrpc": "2.0", "id": id_, "result": {}}
    if metodo == "tools/list":
        return {"jsonrpc": "2.0", "id": id_, "result": {"tools": [
            {"name": n, "description": d, "inputSchema": s,
             **({"_meta": {"ui": {"resourceUri": RECURSO_PREVIA}, "ui/resourceUri": RECURSO_PREVIA}} if n == "vista_previa" else {})}
            for n, (d, s) in HERRAMIENTAS.items()]}}
    if metodo == "resources/list":
        return {"jsonrpc": "2.0", "id": id_, "result": {"resources": [
            {"uri": RECURSO_PREVIA, "name": "Vista previa", "mimeType": "text/html;profile=mcp-app"}]}}
    if metodo == "resources/templates/list":
        return {"jsonrpc": "2.0", "id": id_, "result": {"resourceTemplates": []}}
    if metodo == "resources/read":
        if (msg.get("params") or {}).get("uri") != RECURSO_PREVIA:
            return {"jsonrpc": "2.0", "id": id_, "error": {"code": -32002, "message": "Recurso desconocido"}}
        from videostudio import movimiento as mv
        return {"jsonrpc": "2.0", "id": id_, "result": {"contents": [
            {"uri": RECURSO_PREVIA, "mimeType": "text/html;profile=mcp-app", "text": mv.previa_html(None),
             "_meta": {"ui": {"prefersBorder": False}}}]}}
    if metodo == "tools/call":
        p = msg.get("params") or {}
        nombre, args = p.get("name"), p.get("arguments") or {}
        if nombre not in HERRAMIENTAS:
            return {"jsonrpc": "2.0", "id": id_, "error": {"code": -32602, "message": f"Herramienta desconocida: {nombre}"}}
        try:
            r = ejecutar(nombre, args)
            if isinstance(r, dict) and "_resultado_mcp" in r:
                return {"jsonrpc": "2.0", "id": id_, "result": r["_resultado_mcp"]}
            if isinstance(r, str):
                return {"jsonrpc": "2.0", "id": id_, "result": {"content": [{"type": "text", "text": r}], "isError": False}}
            texto, malo = json.dumps(r, ensure_ascii=False, indent=2, default=str), False
        except Exception as e:  # el error se le devuelve al modelo, no tumba el servidor
            texto, malo = f"{type(e).__name__}: {e}", True
        return {"jsonrpc": "2.0", "id": id_, "result": {"content": [{"type": "text", "text": texto}], "isError": malo}}
    return {"jsonrpc": "2.0", "id": id_, "error": {"code": -32601, "message": f"Método no soportado: {metodo}"}}


def main() -> None:
    sys.path.insert(0, RAIZ)
    # el protocolo va por la salida real; cualquier print de la app se desvía a stderr para no ensuciarlo
    salida, sys.stdout = sys.stdout, sys.stderr
    for f in (sys.stdin, salida):
        if hasattr(f, "reconfigure"):
            f.reconfigure(encoding="utf-8", errors="replace", newline="\n" if f is salida else None)
    try:
        from videostudio.motores_externos.recursos import bajar_prioridad_actual
        bajar_prioridad_actual()
    except Exception as e:
        print(f"[Dev-eyes Studio] no se pudo bajar la prioridad: {e}", file=sys.stderr)
    for linea in sys.stdin:
        linea = linea.strip().lstrip("\ufeff")
        if not linea:
            continue
        try:
            r = manejar(json.loads(linea))
        except json.JSONDecodeError:
            r = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "JSON inválido"}}
        if r is not None:
            salida.write(json.dumps(r, ensure_ascii=False) + "\n")
            salida.flush()


if __name__ == "__main__":
    main()
