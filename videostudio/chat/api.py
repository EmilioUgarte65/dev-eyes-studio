# -*- coding: utf-8 -*-
"""Endpoints del chat que no caben en el flujo básico de server.py: cerebro (proveedores), reglas automáticas,
vocabulario y las acciones nuevas del chat (regla, versión para otro formato, crear efecto, reintentar sin IA).

server.py los monta con `chat.api.montar(app, proy=_proy, lanzar=_lanzar, ocupado=_ocupado, modelo=_modelo,
ahora=_ahora)` y llama `acciones_extra(p, c, r)` después de cada turno y `despues_de_sincronizar(p, c, m)` al
leer el chat. Contrato completo en docs/reglas.md y docs/uso-app.md §3.1.
"""
from __future__ import annotations

import uuid
import json
import re
import os
import threading

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

router = APIRouter()
_h: dict = {}
_trabajos: dict[str, dict] = {}        # pid -> {clave: texto} (trabajos del chat en segundo plano)
_tlock = threading.Lock()


def montar(app, **helpers):
    _h.update(helpers)
    app.include_router(router)


def trabajando(pid: str) -> list[str]:
    with _tlock:
        return list((_trabajos.get(pid) or {}).values())


def _trabajo(pid: str, clave: str, texto: str | None):
    with _tlock:
        t = _trabajos.setdefault(pid, {})
        if texto:
            t[clave] = texto
        else:
            t.pop(clave, None)


def _en_hilo(pid: str, clave: str, texto: str, fn):
    _trabajo(pid, clave, texto)

    def correr():
        try:
            fn()
        finally:
            _trabajo(pid, clave, None)
    threading.Thread(target=correr, name=f"chat-{clave}-{pid}", daemon=True).start()


def _chat_de(p):
    from videostudio.chat import Chat
    return Chat(p)


def _preview(p, c, motivo: str = "preview"):
    """Lanza la vista previa (si no hay otra tarea) para que el editor y el chat vean el cambio."""
    pid = p.id
    if _h["ocupado"](pid):
        return False
    c.marcar_pendiente("preview", _h["ahora"]())
    _h["lanzar"](pid, p, "preview", {})
    return True


def nombre_proveedor(pid_prov: str) -> str:
    return {"claude": "Claude", "codex": "ChatGPT", "openai": "OpenAI"}.get(pid_prov, pid_prov)


# ============================================================================= acciones del chat
def acciones_extra(p, c, r: dict) -> str | None:
    """Después de un turno: ejecuta regla / version_formato / crear_efecto / voz / programa. Devuelve la tarea
    lanzada o None."""
    acc = r.get("accion")
    try:
        if acc == "regla" and r.get("regla"):
            return _accion_regla(p, c, r)
        if acc == "version_formato" and r.get("formato"):
            return _accion_formato(p, c, r["formato"])
        if acc == "crear" and r.get("crear"):
            return _accion_crear(p, c, r["crear"])
        if acc == "crear_efecto" and r.get("efecto"):   # alias de «crear» (tipo efecto|transición)
            return _accion_crear(p, c, r["efecto"])
        if acc == "voz" and r.get("voz"):
            return _accion_voz(p, c, r["voz"])
        if acc == "programa" and r.get("programa"):
            return _accion_programa(p, c, r["programa"])
        if acc == "guion" and r.get("guion"):
            return _accion_guion(p, c, r["guion"])
        if acc == "elemento" and r.get("elemento"):
            return _accion_elemento(p, c, r["elemento"])
        if acc == "movimiento" and r.get("movimiento"):
            return _accion_movimiento(p, c, r["movimiento"])
        if acc in ("hyperframes", "remotion") and r.get(acc):
            return _accion_motor(p, c, acc, r[acc])
    except Exception as e:  # noqa: BLE001  (un fallo aquí no rompe la conversación)
        c.agregar("ia", f"No pude hacerlo: {str(e)[:240]}", evento="error", opciones=["Intentar de nuevo"])
        c.agregar_evento(f"Tu acción «{acc}» falló: {str(e)[:240]}", oculto=True, icono="!")
    return None


# ============================================================================= captura de programas (liga)
def lanzar_captura(p, c, url: str, opciones: dict | None = None) -> dict:
    """Valida la liga y lanza la tarea «programa» (captura + integración + marca + análisis, pipeline/pasos.py) en el
    hilo de tareas del proyecto: con barra de progreso y «Cancelar». Devuelve {ok, lanzada, url, motivo?}; nunca
    lanza excepciones (el motivo va en español sencillo para el usuario). `opciones` puede traer `acciones` con una
    cuenta de prueba: viajan solo en memoria hasta la captura (no se guardan ni se registran)."""
    from videostudio.programa import UrlNoPermitida, validar_url
    from videostudio.programa.nucleo import opciones_de
    try:
        u = validar_url(url)
        op = opciones_de(opciones or {})
    except (UrlNoPermitida, ValueError) as e:
        return {"ok": False, "lanzada": False, "url": url, "motivo": str(e)[:300]}
    if _h["ocupado"](p.id):
        cur = (p.estado() or {}).get("tarea")
        return {"ok": False, "lanzada": False, "url": u,
                "motivo": ("Ya estoy capturando un programa en este proyecto; espera a que termine." if cur == "programa"
                           else "Estoy terminando otra tarea del proyecto; en cuanto acabe lo capturo (pídemelo de "
                                "nuevo).")}
    c.marcar_pendiente("programa", _h["ahora"](), url=u)
    _h["lanzar"](p.id, p, "programa", {"url": u, "opciones": op})
    return {"ok": True, "lanzada": True, "url": u}


def _accion_programa(p, c, d: dict) -> str | None:
    """La IA pide capturar un programa (el usuario dio la liga en palabras o quiere «otra parte»)."""
    op = {k: v for k, v in (d.get("opciones") or {}).items() if k != "acciones"} if isinstance(d.get("opciones"), dict) else {}
    r = lanzar_captura(p, c, str(d.get("url") or ""), op)
    if r["lanzada"]:
        c.agregar_evento(f"La app está capturando {r['url']} (te aviso con [Eventos] Programa capturado).",
                         oculto=True, clave="programa")
        return "programa"
    c.agregar("ia", f"No pude revisar esa liga: {r['motivo']}", evento="error")
    c.agregar_evento(f"No se pudo capturar {r['url']}: {r['motivo']}", oculto=True, icono="!")
    return None


class PedidoCaptura(BaseModel):
    url: str
    opciones: dict | None = None


@router.post("/api/proyectos/{pid}/programa", operation_id="chat_programa_capturar")
def chat_programa_capturar(pid: str, d: PedidoCaptura):
    """Captura un programa como la liga pegada en el chat: tarea «programa» del pipeline (captura + medios + marca +
    análisis) y, al terminar, el mensaje «Ya revisé tu programa…» y el evento con la ficha para la IA. Se monta ANTES
    que el router de videostudio/programa (que sigue dando GET de la ficha, capturas, recorridos y logo)."""
    p = _h["proy"](pid)
    r = lanzar_captura(p, _chat_de(p), d.url, d.opciones)
    if not r["lanzada"]:
        raise HTTPException(409 if _h["ocupado"](pid) else 400, r["motivo"])
    return {"ok": True, "url": r["url"], "tarea": "programa"}


class CuentaDemo(BaseModel):
    """Cuenta de PRUEBA para capturar lo que hay después de iniciar sesión. NUNCA se guarda ni se registra: va de
    este formulario directo a la captura (programa/acciones.py redacta lo escrito como «•••»)."""
    url: str | None = None
    usuario: str = ""
    contrasena: str = ""
    boton: str | None = None          # texto del botón para llegar al login («Iniciar sesión»), opcional
    pasos: list[dict] | None = None   # avanzado: pasos de programa/acciones.py tal cual

    def __repr__(self) -> str:        # por si alguien la imprime: sin lo escrito
        return f"CuentaDemo(url={self.url!r}, usuario=•••, contrasena=•••)"

    __str__ = __repr__


SEL_USUARIO = ("input[type=email], input[autocomplete=username], input[name*=user i], input[name*=email i], "
               "input[name*=login i], input[id*=user i], input[id*=email i], input[type=text]")
SEL_CONTRASENA = "input[type=password]"


def acciones_cuenta_demo(d: CuentaDemo) -> list[dict]:
    """Pasos de entrada con la cuenta de prueba (selectores genéricos de usuario y contraseña + Enter)."""
    if d.pasos:
        return list(d.pasos)
    pasos = []
    if (d.boton or "").strip():
        pasos += [{"clic": d.boton.strip()[:120]}, {"esperar": 1.5}]
    if d.usuario:
        pasos.append({"escribir": {"en": SEL_USUARIO, "texto": d.usuario}})
    if d.contrasena:
        pasos.append({"escribir": {"en": SEL_CONTRASENA, "texto": d.contrasena}})
    pasos += [{"tecla": "Enter"}, {"esperar": 4}]
    return pasos


@router.post("/api/proyectos/{pid}/programa/cuenta_demo")
def programa_cuenta_demo(pid: str, d: CuentaDemo):
    """Formulario «Cuenta de prueba» del chat: vuelve a capturar el programa entrando con esa cuenta. Las
    credenciales van de aquí a la captura en memoria: no pasan por el chat ni por la IA, no se guardan en
    chat.json, estado.json, la ficha ni el log (la ficha guarda los pasos con «•••»)."""
    p = _h["proy"](pid)
    c = _chat_de(p)
    if not (d.usuario or d.contrasena or d.pasos):
        raise HTTPException(400, "Escribe el usuario y la contraseña de la cuenta de prueba")
    url = (d.url or "").strip() or (p.cuestionario() or {}).get("url_programa") or ""
    if not url:
        try:
            from videostudio.programa import cargar_ficha
            f = cargar_ficha(p.carpeta) or {}
            url = f.get("url_final") or f.get("url") or ""
        except Exception:  # noqa: BLE001
            url = ""
    if not url:
        raise HTTPException(400, "Primero pega en el chat la liga del programa")
    try:
        from videostudio.programa.acciones import normalizar
        acciones = normalizar(acciones_cuenta_demo(d))
    except ValueError as e:
        raise HTTPException(400, str(e))
    r = lanzar_captura(p, c, url, {"acciones": acciones})
    if not r["lanzada"]:
        raise HTTPException(409 if _h["ocupado"](pid) else 400, r["motivo"])
    c.agregar("ia", "Gracias. Entro con tu cuenta de prueba y vuelvo a capturar tu programa; te aviso aquí. "
                    "(La cuenta no se guarda.)")
    c.agregar_evento("El usuario dio una cuenta de prueba por el formulario (la IA no la ve); la app está volviendo "
                     "a capturar el programa con la sesión iniciada.", oculto=True, clave="programa")
    return {"ok": True, "tarea": "programa", "url": r["url"]}


def _texto_regla(r: dict) -> str:
    fuera = r.get("n_fuera", 0)
    if not r.get("n"):
        return "no encontré ningún momento así en tus videos (por ahora)"
    t = f"encontré {r['n']} momento{'s' if r['n'] != 1 else ''}"
    if fuera and fuera < r["n"]:
        t += f" ({fuera} quedan fuera de la edición actual)"
    elif fuera == r["n"]:
        t += " pero ninguno está en la edición actual"
    if r.get("n_pendientes"):
        t += f"; {r['n_pendientes']} esperan tu visto bueno"
    return t


def _accion_regla(p, c, r: dict) -> str | None:
    from videostudio import reglas
    regla = dict(r["regla"])
    regla.setdefault("texto", r.get("instruccion") or "")
    nueva = reglas.crear(p, regla, origen="chat")
    pid = p.id
    if nueva.get("error"):
        c.agregar("ia", f"Guardé la regla «{nueva['nombre']}», pero no pude buscar sus momentos: {nueva['error'][:200]}",
                  regla=nueva["id"], opciones=["Ver en Reglas"])
        return None
    if nueva.get("faltan"):
        que = {"voz": "lo que se dice", "pose": "los movimientos de las personas", "cursor": "el cursor y los clics",
               "ocr": "el texto en pantalla", "caras": "las caras", "ambiente": "el audio", "vision": "las imágenes"}
        faltan = nueva["faltan"]
        c.agregar("ia", "Para esa regla necesito revisar " + ", ".join(que.get(f, f) for f in faltan)
                  + " en tus videos. Lo hago en segundo plano y te aviso.", regla=nueva["id"])

        def preparar():
            from videostudio.analysis.eventos import preparar as prep
            try:
                prep(p.ruta("analisis.json"), tuple(faltan), log=lambda m: None)
                rr = reglas.recalcular(p, nueva["id"])["reglas"]
                _cerrar_regla(p, _chat_de(p), next(x for x in rr if x["id"] == nueva["id"]))
            except Exception as e:  # noqa: BLE001
                _chat_de(p).agregar("ia", f"No pude revisar los videos para la regla: {str(e)[:200]}",
                                    evento="error", regla=nueva["id"])
        _en_hilo(pid, "regla:" + nueva["id"], "Revisando tus videos para la regla", preparar)
        return None
    return _cerrar_regla(p, c, nueva)


def _cerrar_regla(p, c, r: dict) -> str | None:
    from videostudio import reglas
    lanzada = None
    if p.plan() is not None and r.get("n"):
        res = reglas.aplicar(p)
        if res.get("errores"):
            c.agregar("ia", f"La regla «{r['nombre']}»: {_texto_regla(r)}, pero el video no la aceptó: "
                      + "; ".join(res["errores"][:2])[:300], regla=r["id"], evento="error",
                      opciones=["Ver en Reglas", "Quitar la regla"])
            return None
        if res.get("cambio") and _preview(p, c):
            lanzada = "preview"
        texto = f"Listo, {_texto_regla(r)} y ya lo puse en el video. Revísalos uno por uno en el panel Reglas."
    elif p.plan() is None:
        texto = f"Guardé la regla «{r['nombre']}»: {_texto_regla(r)}. La aplico en cuanto armemos el video."
    else:
        texto = f"Guardé la regla «{r['nombre']}», pero {_texto_regla(r)}. Si agregas más material la vuelvo a buscar."
    c.agregar("ia", texto, regla=r["id"], opciones=["Ver en Reglas", "Quitar la regla"])
    c.agregar_evento(f"Regla «{r['nombre']}» ({r['id']}) creada: {r.get('n', 0)} coincidencias "
                     f"({r.get('n_aprobadas', 0)} aplicadas). El usuario puede revisarlas en el panel Reglas.",
                     oculto=True, clave="regla:" + r["id"])
    return lanzada


def _accion_formato(p, c, f: dict) -> str | None:
    from videostudio.pipeline.formatos import crear_version_proyecto
    pid = p.id
    if _h["ocupado"](pid):
        c.agregar("ia", "Estoy terminando otra tarea; en cuanto acabe, vuelve a pedírmelo.")
        return None
    formato = str(f.get("formato") or "9:16")
    plat = f.get("plataforma") or None
    res = crear_version_proyecto(p, formato, plat)
    v = res.get("version") or {}
    nombre = (plat or "").capitalize() or formato
    if res.get("errores"):
        c.agregar("ia", f"Hice la versión para {nombre}, pero tiene detalles que revisar: "
                  + "; ".join(res["errores"][:2])[:300], evento="error", opciones=["Deshacer"])
    else:
        c.agregar("ia", f"Listo: hice la versión para {nombre} ({formato}). Estoy actualizando la vista previa.",
                  opciones=["Deshacer", "Render final"])
    c.agregar_evento(f"Se creó la versión {formato}" + (f" para {plat}" if plat else "")
                     + f" (versión {v.get('n')}; {len(res.get('cambios') or [])} cambios). ia/plan.json ya la refleja.",
                     oculto=True, clave="version")
    return "preview" if _preview(p, c) else None


def _accion_crear(p, c, d: dict) -> str | None:
    """Acción «crear» del chat (contrato §4.3): el usuario pidió algo que no existe → tarea «crear» del pipeline
    (Taller: autor → validar → probar → criticar → promover, ≤ 3 rondas; barra de progreso y Cancelar). Al terminar,
    sincronizar deja «[Eventos] Elemento creado usr.x@1.0.0 (puntaje …). Úsalo así: …»."""
    from videostudio.pipeline.creacion import PedidoInvalido, pedido_de
    try:
        pedido = pedido_de(p, d, "usuario")
    except PedidoInvalido as e:
        c.agregar("ia", f"No puedo mandar ese pedido al Taller: {e}. Dímelo con otras palabras (sin ligas ni código).",
                  evento="error")
        c.agregar_evento(f"El pedido de «crear» no pasó: {e}. Reescríbelo en palabras (≤ 800 caracteres, sin ligas, "
                         "código ni rutas; los textos que se ven van como parámetros).", oculto=True, icono="!")
        return None
    if _h["ocupado"](p.id):
        c.agregar("ia", "Estoy terminando otra tarea; en cuanto acabe, vuelve a pedírmelo y lo creo.")
        return None
    tipo = {"grafico": "el gráfico", "efecto": "el efecto", "transicion": "la transición", "fondo": "el fondo",
            "sonido": "el sonido", "pieza": "la pieza", "filtro_py": "el filtro"}.get(pedido["tipo"], "el elemento")
    c.agregar("ia", f"Va, programo {tipo} y lo pruebo y reviso antes de usarlo (tarda unos minutos). Te aviso aquí.")
    c.marcar_pendiente("crear", _h["ahora"](), id=pedido["id"])
    _h["lanzar"](p.id, p, "crear", {"pedido": pedido})
    return "crear"


def _ruta_pieza(p, mid: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{8}", str(mid or "")):
        raise ValueError("pieza desconocida")
    return p.ruta("ia", "movimiento", f"{mid}.json")


def _accion_movimiento(p, c, d: dict) -> str | None:
    """Acción «movimiento»: {"pieza": {...}} deja la vista previa en vivo en el chat (sin renderizar); {"render": "<id>"}
    la convierte en video del proyecto cuando el usuario la aprueba (docs/movimiento.md)."""
    from videostudio import movimiento as mv
    if d.get("cambiar") and d.get("cambios"):
        with open(_ruta_pieza(p, d["cambiar"]), encoding="utf-8") as fh:
            lz = json.load(fh).get("_lienzo")
        if not lz:
            c.agregar_evento("Esa pieza no es un lienzo: manda la pieza completa corregida.", oculto=True, icono="!")
            return None
        if any(k.startswith("guion") for k in (_trabajos.get(p.id) or {})):
            c.agregar("ia", "Estoy terminando el cambio anterior; en cuanto salga hago este.")
            return None
        _en_hilo(p.id, "guion", "Haciendo el cambio", lambda: _producir_lienzo(p, lz["guion"], codigo=lz["codigo"], cambios=str(d["cambios"])[:800], rondas=1,
                                                                                  solo_musica=d.get("solo_musica") is True))
        return "guion"
    if d.get("render"):
        with open(_ruta_pieza(p, d["render"]), encoding="utf-8") as fh:
            pieza = json.load(fh)
        nota = str(pieza.get("_nota") or "Video animado")[:120]
        salida = p.ruta("media", f"movimiento_{d['render']}.mp4")
        c.agregar("ia", "Va, la paso a video con su música. Tarda menos de un minuto; te aviso aquí.")

        def hacer():
            ch = _chat_de(p)
            try:
                from videostudio.engine import procesos
                with procesos.tarea(f"mov-{p.id}"):
                    mv.renderizar({k: v for k, v in pieza.items() if not k.startswith("_")}, salida, modo="alta", base_dir=p.carpeta,
                                  voz="rapida" if pieza.get("_lienzo") else "final")    # lo aprobado en la previa es lo que sale
                from videostudio.motores_externos import integrar_clip_en_proyecto
                m = (integrar_clip_en_proyecto(p, salida, nota=nota).get("medio") or {})
                if pieza.get("_lienzo"):
                    _trabajo(p.id, "movimiento", "Guardando sus objetos")
                    _guardar_objetos(pieza["_lienzo"])
                ch.agregar("ia", f"Listo: «{nota}» ya es un video de tu proyecto.", video=f"/api/proyectos/{p.id}/movimiento/{d['render']}.mp4",
                           opciones=["Ponlo en mi video", "Cámbiale algo"])
                ch.agregar_evento(f"Video de movimiento listo: medio «{m.get('id') or os.path.basename(salida)}» ({nota}).", oculto=True)
            except Exception as e:  # noqa: BLE001  (el error se cuenta en el chat)
                ch.agregar("ia", f"No salió el video: {str(e)[:240]}", evento="error", opciones=["Intentar de nuevo"])
                ch.agregar_evento(f"El render de movimiento falló: {str(e)[:300]}", oculto=True, icono="!")
        _en_hilo(p.id, "movimiento", "Pasando la animación a video", hacer)
        return "movimiento"
    pieza = d.get("pieza") if isinstance(d.get("pieza"), dict) else {}
    errs = mv.validar(pieza, p.carpeta)
    if errs:
        c.agregar("ia", "Me faltó un detalle para armarla; pídemela de nuevo y la corrijo.", evento="error", opciones=["Corrígela"])
        c.agregar_evento("La pieza de movimiento no pasó: " + "; ".join(errs[:6]), oculto=True, icono="!")
        return None
    mid = uuid.uuid4().hex[:8]
    aspecto = mv.normalizar(pieza, p.carpeta).get("aspecto")
    lz = d.get("_lienzo") if isinstance(d.get("_lienzo"), dict) else None
    pieza = dict(pieza, **({"_lienzo": lz} if lz else {}), _nota=str(d.get("nota") or "Video animado")[:120])
    ruta = _ruta_pieza(p, mid)
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, "w", encoding="utf-8") as fh:
        json.dump(pieza, fh, ensure_ascii=False)
    c.agregar("ia", "Así se ve, en movimiento. ¿La paso a video o le cambio algo?", previa=f"/api/proyectos/{p.id}/movimiento/{mid}",
              aspecto=aspecto, opciones=["Pásala a video", "Cambia el estilo", "Cambia los textos"])
    c.agregar_evento(f"Vista previa mostrada: pieza «{mid}» ({pieza['_nota']}). Si el usuario la aprueba: accion movimiento con "
                     f'{{"render":"{mid}"}}.' + (f' Si pide cambios: accion movimiento con {{"cambiar":"{mid}","cambios":"sus palabras"}}.' if lz else ""), oculto=True)
    return None


@router.get("/api/proyectos/{pid}/movimiento/{mid}.mp4", operation_id="movimiento_video")
def movimiento_video(pid: str, mid: str):
    p = _h["proy"](pid)
    _ruta_pieza(p, mid)
    r = p.ruta("media", f"movimiento_{mid}.mp4")
    if not os.path.isfile(r):
        raise HTTPException(404, "Todavía no está ese video")
    from fastapi.responses import FileResponse
    return FileResponse(r, media_type="video/mp4")


@router.get("/api/proyectos/{pid}/movimiento/{mid}", operation_id="movimiento_previa")
def movimiento_previa(pid: str, mid: str, tema: str = ""):
    """La previa en vivo (HTML suelto). Va en un iframe aislado: sin red, sin acceso a la app."""
    from fastapi.responses import HTMLResponse
    from videostudio import movimiento as mv
    p = _h["proy"](pid)
    try:
        with open(_ruta_pieza(p, mid), encoding="utf-8") as fh:
            pieza = json.load(fh)
    except (OSError, ValueError):
        raise HTTPException(404, "No existe esa vista previa")
    limpia = {k: v for k, v in pieza.items() if not k.startswith("_")}
    try:
        html = mv.previa_html(limpia, p.carpeta, con_voz=True)
    except Exception:  # sin voz (sin internet, sin clave): la previa se ve de todos modos
        html = mv.previa_html(limpia, p.carpeta)
    if tema == "oscuro":
        html = re.sub(r"<html", '<html data-theme="dark"', html, count=1)
        html = html.replace("@media (prefers-color-scheme:dark){:root:not([data-theme=light])", "@media all{:root:not([data-theme=light])", 1)
    return HTMLResponse(html, headers={"Cache-Control": "no-store", "Content-Security-Policy":
        "sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline' blob:; style-src 'unsafe-inline'; "
        "img-src data: blob:; font-src data:; media-src data: blob:; worker-src blob:; connect-src 'none'"})


# ============================================================================= guion y elementos (creador/)
_ESTILO_CHAT = re.compile(r"[a-z]{3,20}")


def _marca_mov(p) -> dict:
    """Marca para el motor de movimiento, del kit del proyecto."""
    try:
        from videostudio.pipeline.creacion import marca_de
        cols = list((marca_de(p).get("colores") or {}).values())
    except Exception:  # noqa: BLE001  (sin kit: el estilo trae su paleta)
        cols = []
    nombre = (p.cuestionario() or {}).get("nombre") if hasattr(p, "cuestionario") else None
    m = {"nombre": str(nombre)[:60]} if isinstance(nombre, str) and nombre else {}
    for k, v in zip(("color", "color2"), cols):
        m[k] = v
    return m


def _ruta_guion(p, gid: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{8}", str(gid or "")):
        raise ValueError("guion desconocido")
    return p.ruta("ia", "guion", f"{gid}.json")


def _accion_guion(p, c, d: dict) -> str | None:
    """Acción «guion»: el objeto deveyes-guion/1 se enseña como tabla; {"aprobar": id} dirige la película."""
    if d.get("aprobar"):
        with open(_ruta_guion(p, d["aprobar"]), encoding="utf-8") as fh:
            g = json.load(fh)
        from videostudio import aprobaciones
        if g.get("voz") is not False and any(e.get("voz") for e in g.get("escenas") or []) and not aprobaciones.hay_voz():
            c.agregar("ia", "Para narrarlo falta tu voz de Fish Audio. Ponla en Voces › Motores › Fish Audio: tu clave (se crea en " + aprobaciones.PAGINA_FISH + ") y la liga de la voz que quieras. "
                      "Cuando esté, vuelve a autorizar. Si lo quieres sin voz, dímelo.")
            return None
        if any(k.startswith("guion") for k in (_trabajos.get(p.id) or {})):
            c.agregar("ia", "Ya estoy dibujando el mock-up; en un momento te lo enseño.")
            return None
        if g.get("_maqueta"):
            _en_hilo(p.id, "guion", "Poniéndolo en movimiento", lambda: _producir_lienzo(p, g, maqueta=g["_maqueta"]))
        else:
            _en_hilo(p.id, "guion", "Dibujando el mock-up", lambda: _con_tarea(p, lambda: _hacer_maqueta(p, d["aprobar"], g)))
        return "guion"
    if d.get("maqueta") and d.get("cambios"):
        with open(_ruta_guion(p, d["maqueta"]), encoding="utf-8") as fh:
            g = json.load(fh)
        _parar_guion(p.id)
        _en_hilo(p.id, "guion", "Cambiando el mock-up", lambda: _con_tarea(p, lambda: _hacer_maqueta(p, d["maqueta"], g, cambios=str(d["cambios"])[:800])))
        return "guion"
    if d.get("pedido") or d.get("cambios"):
        _parar_guion(p.id)                        # cambió de idea: lo que se estaba dibujando ya no sirve
        previo = None
        if d.get("id"):
            with open(_ruta_guion(p, d["id"]), encoding="utf-8") as fh:
                previo = json.load(fh)
        _en_hilo(p.id, "guion", "Pensando la idea", lambda: _pensar_guion(p, d, previo))
        return "guion"
    _mostrar_guion(p, c, d)
    return None


def _leer_guion(p, gid: str) -> dict:
    with open(_ruta_guion(p, gid), encoding="utf-8") as fh:
        return json.load(fh)


_PERSONAJES = re.compile(r"personaj|caricatur|muñec|dibujo animado|cuento|con (?:gente|personas|niños|un perro|un gato)", re.I)


_tarea_guion: dict[str, str] = {}      # pid -> id de la tarea en curso (guion, mock-up o película)


def _parar_guion(pid: str) -> None:
    """Cancela lo que se esté pensando o dibujando y espera a que suelte (máx. 10 s)."""
    import time
    from videostudio.engine import procesos
    t = _tarea_guion.get(pid)
    if t and "guion" in (_trabajos.get(pid) or {}):
        procesos.cancelar(t)
        for _ in range(100):
            if "guion" not in (_trabajos.get(pid) or {}):
                break
            time.sleep(0.1)


def _con_tarea(p, fn) -> None:
    """Corre fn como tarea cancelable del proyecto; si se cancela, se calla (el usuario cambió de idea)."""
    from videostudio.engine import procesos
    tid = _tarea_guion[p.id] = f"guion-{p.id}-{uuid.uuid4().hex[:6]}"
    try:
        with procesos.tarea(tid):
            fn()
    except procesos.Cancelado:
        pass


def _hacer_maqueta(p, gid: str, g: dict, cambios: str | None = None) -> None:
    """Mock-up de un guion: se enseña para autorizar el diseño antes de animarlo."""
    from videostudio.engine import procesos
    from videostudio.lienzo import maqueta
    ch = _chat_de(p)
    try:
        logo, rec, _ = _archivos_del_proyecto(p, ch)
        r = maqueta.crear({k: v for k, v in g.items() if not k.startswith("_")}, marca={**_marca_mov(p), **({"logo": logo} if logo else {})}, recursos=rec, base_dir=p.carpeta,
                          codigo=g.get("_maqueta") if cambios else None, cambios=cambios, progreso=lambda t: _trabajo(p.id, "guion", t))
        procesos.comprobar()
        with open(_ruta_guion(p, gid), "w", encoding="utf-8") as fh:
            json.dump({**g, "_maqueta": r["codigo"]}, fh, ensure_ascii=False)
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            hoja = os.path.join(d, "maqueta.jpg")
            with open(hoja, "wb") as f:
                f.write(r["imagen"])
            foto = _foto_elemento(p, hoja)
        ch.agregar("ia", "Este es el mock-up: así se va a ver cada escena. ¿Lo autorizas y lo pongo en movimiento?", foto=foto,
                   opciones=["Autorizado, anímalo", "Cambia algo", "Dame otra idea"])
        ch.agregar_evento(f'Mock-up mostrado del guion «{gid}» ({r["puntaje"]} de 10). Si lo autoriza: accion guion con {{"aprobar":"{gid}"}}; si pide un cambio de diseño: '
                          f'{{"maqueta":"{gid}","cambios":"sus palabras"}}; si cambia la historia: {{"id":"{gid}","cambios":"…"}}.'
                          + (" Por mejorar: " + "; ".join(r["problemas"][:3]) if r["problemas"] else ""), oculto=True)
    except procesos.Cancelado:
        raise
    except Exception as e:  # noqa: BLE001  (el error se cuenta en el chat)
        if procesos.cancelada(_tarea_guion.get(p.id)):      # cambió de idea: no es un error
            return
        ch.agregar("ia", f"No pude dibujar el mock-up: {str(e)[:200]}", evento="error", opciones=["Intentar de nuevo"])
        ch.agregar_evento(f'El mock-up falló: {str(e)[:300]}. Para intentarlo otra vez: accion guion con {{"aprobar":"{gid}"}}.', oculto=True, icono="!")


def _pensar_guion(p, d: dict, previo: dict | None) -> None:
    _con_tarea(p, lambda: _pensar_guion_(p, d, previo))


def _pensar_guion_(p, d: dict, previo: dict | None) -> None:
    """Refina el pedido (brief → ideas → dirección → guion), lo enseña y sigue con su mock-up."""
    from videostudio.creador import refinar
    from videostudio.engine import procesos
    ch = _chat_de(p)
    try:
        if previo is not None and d.get("cambios") and not d.get("otra_idea"):
            g = refinar.cambiar({k: v for k, v in previo.items() if not k.startswith("_")}, str(d["cambios"]))
            gid = _mostrar_guion(p, ch, g, extra={k: previo[k] for k in ("_pedido", "_ideas") if k in previo})
            return _hacer_maqueta(p, gid, _leer_guion(p, gid)) if gid else None
        vistas = list((previo or {}).get("_ideas") or [])
        pedido = str(d.get("pedido") or (previo or {}).get("_pedido") or "") + (f"\nAdemás: {d['cambios']}" if d.get("cambios") else "")
        r = refinar.refinar(pedido, personajes=bool(_PERSONAJES.search(" ".join(
            str(m.get("texto") or "") for m in ch.cargar()["mensajes"] if m.get("rol") == "usuario"))), marca=_marca_mov(p), descartar=vistas, progreso=lambda t: _trabajo(p.id, "guion", t))
        otras = [str(x["idea"])[:160] for i, x in enumerate(r["ideas"]) if i != r["elegida"]][:2]
        gid = _mostrar_guion(p, ch, r["guion"], extra={"_pedido": pedido, "_ideas": vistas + [str(r["ideas"][r["elegida"]]["idea"])[:200]]},
                       otras=otras, preguntas=r["preguntas"])
        if gid:
            _trabajo(p.id, "guion", "Dibujando el mock-up")
            _hacer_maqueta(p, gid, _leer_guion(p, gid))
    except procesos.Cancelado:
        raise
    except Exception as e:  # noqa: BLE001  (el error se cuenta en el chat)
        if procesos.cancelada(_tarea_guion.get(p.id)):      # cambió de idea: no es un error
            return
        ch.agregar("ia", f"No pude escribir el guion: {str(e)[:200]}", evento="error", opciones=["Intentar de nuevo"])
        ch.agregar_evento(f"El guion falló: {str(e)[:300]}", oculto=True, icono="!")


def _mostrar_guion(p, c, d: dict, *, extra: dict | None = None, otras: list | None = None, preguntas: list | None = None) -> str | None:
    """Enseña el guion y devuelve su id (None si no pasó la revisión)."""
    from videostudio.creador import guion as G
    g = {k: v for k, v in d.items() if k in ("concepto", "dur", "aspecto", "tono", "estilo", "musica", "escenas", "nota", "direccion")}
    rev = G.revisar(g)
    if rev["errores"]:
        c.agregar("ia", "Al guion le faltó un detalle; dime «corrígelo» y lo completo.", evento="error", opciones=["Corrígelo"])
        c.agregar_evento("El guion no pasó: " + "; ".join(rev["errores"][:6]), oculto=True, icono="!")
        return None
    gid = uuid.uuid4().hex[:8]
    ruta = _ruta_guion(p, gid)
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, "w", encoding="utf-8") as fh:
        json.dump({**g, **(extra or {})}, fh, ensure_ascii=False)
    tabla = {"id": gid, "concepto": str(g["concepto"])[:240], "escenas": [
        {"voz": G.sin_etiquetas(e.get("voz"))[:300], "se_ve": str(e.get("se_ve") or "")[:400], "texto": str(e.get("texto") or "")[:80]}
        for e in g["escenas"]], "elementos": [x["que"] for x in G.elementos(g)],
             "paleta": (g.get("direccion") or {}).get("paleta") or [], "motivo": str((g.get("direccion") or {}).get("motivo") or "")[:160],
             "otras": otras or [], "preguntas": [x["pregunta"] for x in preguntas or []]}
    c.agregar("ia", "Este es el guion. Mientras lo lees voy dibujando el mock-up; si quieres cambiarle algo, dímelo ya." if extra is not None else "Este es el guion. ¿Te enseño el mock-up o le cambio algo?",
              guion=tabla, opciones=["Dame otra idea", "Cambia el tono", "Más corto"] if extra is not None else ["Enséñame el mock-up", "Dame otra idea", "Cambia el tono"])
    flojo = (" Puntos flojos que debes mejorar si lo corriges: " + "; ".join(rev["consejos"])) if rev["consejos"] else ""
    c.agregar_evento(f'Guion mostrado «{gid}». El mock-up se enseña solo en cuanto esté (si no se está haciendo: accion guion con {{"aprobar":"{gid}"}}); si pide un cambio: {{"id":"{gid}","cambios":"…"}}; si quiere otra idea: {{"id":"{gid}","otra_idea":true,"cambios":"…"}}.'
                     + (" Otras ideas: " + " | ".join(otras) if otras else "") + flojo, oculto=True)
    return gid


def _foto_elemento(p, hoja: str | None) -> str | None:
    """Guarda la hoja del elemento en el proyecto y devuelve su liga para el chat."""
    if not hoja or not os.path.isfile(hoja):
        return None
    import shutil
    eid = uuid.uuid4().hex[:8]
    os.makedirs(p.ruta("ia", "elementos"), exist_ok=True)
    shutil.copyfile(hoja, p.ruta("ia", "elementos", eid + ".jpg"))
    return f"/api/proyectos/{p.id}/elemento/{eid}.jpg"


def _guardar_objetos(lz: dict) -> None:
    try:
        from videostudio.lienzo import objetos
        objetos.guardar_de(lz["codigo"], lz["guion"])
    except Exception as e:  # noqa: BLE001  (el video ya salió; guardar sus objetos es un extra)
        print(f"[objetos] {e}")


@router.get("/api/elementos", operation_id="elementos_mios")
def elementos_mios():
    """Todo lo que la IA ha dibujado para este usuario: objetos de películas y elementos sueltos."""
    from videostudio.lienzo import objetos
    from videostudio.movimiento import elementos as E
    return {"elementos": [{"ref": o["ref"], "que": o["descripcion"], "de": o["de"], "tipo": "objeto"} for o in reversed(objetos.lista())]
            + [{"ref": x["ref"], "que": x.get("descripcion") or x["ref"], "de": "", "tipo": "elemento"} for x in E.lista() if str(x["ref"]).startswith("usr.")]}


@router.get("/api/elementos/{ref}.jpg", operation_id="elementos_miniatura")
def elementos_miniatura(ref: str):
    from fastapi.responses import FileResponse, Response
    from videostudio.lienzo import objetos
    r = objetos.ruta_miniatura(ref)
    if r:
        return FileResponse(r, media_type="image/jpeg")
    if re.fullmatch(r"usr\.[a-z0-9_]{1,60}@\d{1,4}", ref):
        import base64
        from videostudio.movimiento.elementos import almacen
        b = almacen.miniatura_b64(ref)
        if b:
            return Response(base64.b64decode(b.split(",")[-1]), media_type="image/jpeg")
    raise HTTPException(404, "No hay imagen de ese elemento")


@router.delete("/api/elementos/{ref}", operation_id="elementos_borrar")
def elementos_borrar(ref: str):
    from videostudio.lienzo import objetos
    if not objetos.borrar(ref):
        raise HTTPException(404, "Ese elemento no se puede quitar")
    return {"ok": True}


def _archivos_del_proyecto(p, ch=None) -> tuple[str | None, dict, str | None]:
    """(logo, recursos preparados, canción) de todo lo que el usuario subió o nombró por su ruta."""
    from videostudio.lienzo import recursos
    try:
        d = recursos.de_proyecto(p)
        rec = recursos.preparar(d["archivos"], d["notas"])
    except Exception as e:  # noqa: BLE001  (sin archivos la película se hace igual)
        print(f"[recursos] {e}")
        return None, {}, None
    if rec["errores"] and ch is not None:
        ch.agregar("ia", "Estos archivos no los pude usar: " + "; ".join(rec["errores"][:4]) + ".")
    return d["logo"], rec, d["cancion"]


def _producir_lienzo(p, g: dict, *, codigo: str | None = None, cambios: str | None = None, rondas: int | None = None, solo_musica: bool = False,
                     maqueta: str | None = None) -> None:
    """La película completa (lienzo): la IA la dirige, la mira y la corrige; aquí se enseña la previa con voz."""
    from videostudio import lienzo
    from videostudio.engine import procesos
    ch = _chat_de(p)
    try:
        logo, rec, cancion = _archivos_del_proyecto(p)
        marca = {**_marca_mov(p), **({"logo": logo} if logo else {})}
        if cancion and not isinstance(g.get("musica"), dict):      # la canción que subió el usuario manda
            g = {**g, "musica": {"archivo": cancion}}
        g = {k: v for k, v in g.items() if not k.startswith("_")}
        _tarea_guion[p.id] = f"guion-{p.id}-{uuid.uuid4().hex[:6]}"
        with procesos.tarea(_tarea_guion[p.id]):
            r = lienzo.crear(g, marca=marca, recursos=rec, base_dir=p.carpeta, codigo=codigo, cambios=cambios, rondas=rondas or lienzo.RONDAS, solo_musica=solo_musica, maqueta=maqueta,
                             progreso=lambda t: _trabajo(p.id, "guion", t))
        _accion_movimiento(p, ch, {"pieza": r["pieza"], "nota": g.get("nota") or str(g.get("concepto") or "Video animado")[:80],
                                   "_lienzo": {"guion": r["guion"], "codigo": r["codigo"]}})
        por = ((r["guion"].get("musica") or {}) if isinstance(r["guion"].get("musica"), dict) else {}).get("por_que")
        if por and (solo_musica or not codigo):
            ch.agregar("ia", f"La música: {por}")
        if r["problemas"] and not r["aprobado"]:
            ch.agregar("ia", "Todavía la siento floja en algunas partes. Si quieres le doy otra vuelta.", opciones=["Dale otra vuelta", "Así está bien"])
        if r["problemas"]:
            ch.agregar_evento(f"La película quedó con {r['puntaje']} de 10. Por mejorar: " + "; ".join(r["problemas"][:4]), oculto=True)
    except procesos.Cancelado:
        return
    except Exception as e:  # noqa: BLE001  (el error se cuenta en el chat; no tumba la app)
        if procesos.cancelada(_tarea_guion.get(p.id)):      # cambió de idea: no es un error
            return
        ch.agregar("ia", f"No pude terminarlo: {str(e)[:240]}", evento="error", opciones=["Intentar de nuevo"])
        ch.agregar_evento(f"La producción falló: {str(e)[:300]}", oculto=True, icono="!")


def _accion_elemento(p, c, d: dict) -> str | None:
    """Acción «elemento»: dibuja algo nuevo, o una versión nueva de uno que ya existe ({"ref","cambios"})."""
    from videostudio.creador import autor
    from videostudio.movimiento import elementos as E
    base = None
    if d.get("ref"):
        base = E.cargar(str(d["ref"]), carpeta_proyecto=p.carpeta)
    que = d.get("que") or (base or {}).get("descripcion") or (base or {}).get("id") or ""
    try:
        que = autor.limpiar(que)
        cambios = autor.limpiar(d["cambios"]) if base is not None and d.get("cambios") else None
    except autor.PedidoInvalido as e:
        c.agregar("ia", f"No puedo dibujarlo así: {e}.", evento="error")
        c.agregar_evento(f"El pedido de «elemento» no pasó: {e}.", oculto=True, icono="!")
        return None
    estilo = d.get("estilo") if _ESTILO_CHAT.fullmatch(str(d.get("estilo") or "")) else None
    clave = "elemento-" + uuid.uuid4().hex[:4]
    corto = que if len(que) <= 60 else que[:57] + "…"
    c.agregar("ia", "Lo dibujo, lo reviso y te lo enseño aquí.")

    def hacer():
        ch = _chat_de(p)
        try:
            from videostudio.engine import procesos
            with procesos.tarea(f"{clave}-{p.id}"):
                r = autor.crear(que, estilo=estilo, marca=_marca_mov(p), carpeta_proyecto=p.carpeta, base=base, cambios=cambios,
                                progreso=lambda f, t="": _trabajo(p.id, clave, f"Dibujando «{corto}»: {t}"))
            if not r["ok"]:
                ch.agregar("ia", "No me quedó como para enseñártelo. ¿Me lo describes distinto?", evento="error",
                           foto=_foto_elemento(p, r.get("hoja")), opciones=["Intentar de nuevo"])
                ch.agregar_evento(f"El elemento «{corto}» no pasó: {'; '.join(r.get('problemas') or [])[:300]}", oculto=True, icono="!")
                return
            foto = _foto_elemento(p, r.get("hoja"))
            if foto is None:            # ya existía: su hoja se hace al momento
                foto = _foto_de_ref(p, r["ref"])
            ch.agregar("ia", "Ya quedó. ¿Así o le cambio algo?" if r["nuevo"] else "Ya lo tenías en tus elementos. ¿Este o hago uno nuevo?",
                       foto=foto, opciones=["Así está bien", "Cámbiale algo", "Úsalo en un video"])
            ch.agregar_evento(f"Elemento listo «{r['ref']}» ({corto}" + (f", puntaje {r['puntaje']}" if r.get("puntaje") else "") +
                              '). Se usa en una pieza con {"ref":"' + r["ref"] + '"}; para cambiarlo: accion elemento con ref y cambios.', oculto=True)
        except Exception as e:  # noqa: BLE001
            ch.agregar("ia", f"No pude dibujarlo: {str(e)[:240]}", evento="error", opciones=["Intentar de nuevo"])
            ch.agregar_evento(f"Dibujar «{corto}» falló: {str(e)[:300]}", oculto=True, icono="!")
    _en_hilo(p.id, clave, f"Dibujando «{corto}»", hacer)
    return "elemento"


def _foto_de_ref(p, ref: str) -> str | None:
    import tempfile
    from videostudio.movimiento import elementos as E
    with tempfile.TemporaryDirectory() as d:
        hoja = os.path.join(d, "hoja.jpg")
        with open(hoja, "wb") as f:
            f.write(E.previa_imagen(E.cargar(ref, carpeta_proyecto=p.carpeta)))
        return _foto_elemento(p, hoja)


@router.get("/api/proyectos/{pid}/elemento/{eid}.jpg", operation_id="elemento_foto")
def elemento_foto(pid: str, eid: str):
    p = _h["proy"](pid)
    if not re.fullmatch(r"[0-9a-f]{8}", eid) or not os.path.isfile(p.ruta("ia", "elementos", eid + ".jpg")):
        raise HTTPException(404, "No existe ese dibujo")
    from fastapi.responses import FileResponse
    return FileResponse(p.ruta("ia", "elementos", eid + ".jpg"), media_type="image/jpeg")


def _accion_motor(p, c, motor: str, d: dict) -> str | None:
    """Acciones «hyperframes» y «remotion»: la IA escribió una pieza (HTML+CSS+JS o TSX); se revisa, se renderiza en
    segundo plano con prioridad baja y queda como video del proyecto (docs/motores-externos.md)."""
    from videostudio import motores_externos as me
    nombre = {"hyperframes": "HyperFrames", "remotion": "Remotion"}[motor]
    codigo = str(d.get("html" if motor == "hyperframes" else "codigo_tsx") or "")
    malos = (me.seguridad.revisar_html(codigo, str(d.get("css") or ""), str(d.get("js") or ""))
             if motor == "hyperframes" else me.seguridad.revisar_tsx(codigo))
    if not codigo.strip():
        malos = ["falta el código de la pieza"]
    if malos:
        c.agregar("ia", f"La pieza de {nombre} no pasó la revisión de seguridad. Pídemela de nuevo y la rehago.",
                  evento="error", opciones=["Rehazla"])
        c.agregar_evento(f"Tu pieza de {nombre} no pasó: {'; '.join(malos)}. Reescríbela sin eso.", oculto=True, icono="!")
        return None
    dur = max(0.5, min(30.0, float(d.get("duracion_s") or 4.0)))
    ancho, alto = {"16:9": (1920, 1080), "1:1": (1080, 1080), "4:5": (1080, 1350)}.get(str(d.get("formato")), (1080, 1920))
    nota = str(d.get("nota") or f"Escena {nombre}")[:120]
    salida = p.ruta("media", f"{motor}_{uuid.uuid4().hex[:8]}.mp4")
    c.agregar("ia", f"Va, la hago con {nombre} (sin trabar la compu). Te aviso aquí cuando esté.")

    def hacer():
        ch = _chat_de(p)
        try:
            if motor == "hyperframes":
                me.renderizar_hyperframes(salida=salida, html=codigo, css=str(d.get("css") or ""),
                                          js=str(d.get("js") or ""), duracion_s=dur, ancho=ancho, alto=alto, modo="final")
            else:
                me.renderizar_remotion(salida=salida, codigo_tsx=codigo, duracion_s=dur, ancho=ancho, alto=alto,
                                       modo="final", instalar_si_falta=True)
            res = me.integrar_clip_en_proyecto(p, salida, nota=nota)
            alias = (res.get("medio") or {}).get("id") or os.path.basename(salida)
            ch.agregar("ia", f"Listo: «{nota}» ({dur:g} s) ya está en tus archivos. ¿La pongo en el video?",
                       opciones=["Ponla en el video", "Cámbiale algo"])
            ch.agregar_evento(f"Pieza de {nombre} lista: medio «{alias}», {dur:g} s, {ancho}x{alto} ({nota}).", oculto=True)
        except Exception as e:  # noqa: BLE001  (el error se cuenta en el chat; no tumba la app)
            ch.agregar("ia", f"No salió la pieza de {nombre}: {str(e)[:240]}", evento="error", opciones=["Intentar de nuevo"])
            ch.agregar_evento(f"Tu pieza de {nombre} falló al renderizar: {str(e)[:400]}", oculto=True, icono="!")
    _en_hilo(p.id, f"motor:{motor}", f"Renderizando la pieza con {nombre}", hacer)
    return motor


def _accion_efecto(p, c, e: dict) -> str | None:
    """(Ronda 1) efecto con plugins.ia sin crítica. Ya no lo usa el chat: «crear_efecto» va al Taller (_accion_crear)."""
    desc = str(e.get("descripcion") or "").strip()
    if not desc:
        raise ValueError("falta describir el efecto")
    tipo = e.get("tipo") if e.get("tipo") in ("efecto", "transicion") else None
    ref = e.get("ref")
    c.agregar("ia", "Va, programo ese efecto y lo pruebo; tarda un minuto. Te aviso aquí.")

    def crear():
        from videostudio.brain import proveedores
        from videostudio.plugins import ia
        ch = _chat_de(p)

        def llamar(prompt):
            return proveedores.ejecutar(prompt, tarea="plugins", proyecto=p, schema=ia.ESQUEMA, sistema=ia.SISTEMA,
                                        etiqueta="plugin_ia", reintentos_json=1, timeout=240)
        try:
            res = ia.variante(ref, desc, llamar=llamar) if ref else ia.crear(desc, tipo, llamar=llamar)
            if not res.get("ok"):
                raise ValueError(res.get("error") or "la prueba del efecto falló")
            pl = ia.aceptar(res["borrador"])
            r = getattr(pl, "ref", None) or (pl.get("ref") if isinstance(pl, dict) else None)
            nombre = (res.get("manifest") or {}).get("nombre") or r
            t = (res.get("manifest") or {}).get("tipo") or tipo or "efecto"
            ch.agregar("ia", f"Listo, creé {'la transición' if t == 'transicion' else 'el efecto'} «{nombre}» y quedó en "
                       "tu biblioteca. ¿Lo pongo en el video? Dime en qué parte.",
                       opciones=["Ponlo en todo el video", "Solo en el final", "Ahorita no"])
            uso = ('"transicion": {"tipo": "%s", "dur": 0.5}' % r) if t == "transicion" else ('{"efecto": "%s"}' % r)
            ch.agregar_evento(f"Se creó el plugin {r} ({t}): «{desc[:120]}». Para usarlo en el plan: {uso}.",
                              oculto=True, clave="plugin:" + str(r))
        except Exception as ex:  # noqa: BLE001
            ch.agregar("ia", f"No pude crear el efecto: {str(ex)[:240]}", evento="error", opciones=["Intentar de nuevo"])
    _en_hilo(p.id, "efecto", "Programando el efecto", crear)
    return None


def _textos_en_pantalla(plan: dict | None) -> list[tuple[float, float]]:
    """Tramos [t_in, t_out] con texto o el logo en pantalla (sin contar subtítulos de voz ya puestos): ahí un
    subtítulo de la voz se encimaría (se vio en la prueba real del 9-nov-2026)."""
    plan = plan or {}
    total = float(((plan.get("proyecto") or {}).get("duracion")) or 0) or 9999.0
    out = []
    for o in plan.get("overlays") or []:
        if not isinstance(o, dict) or str(o.get("id") or "").startswith("sub_tts"):
            continue
        if not (str(o.get("texto") or "").strip() or o.get("imagen") == "logo"):
            continue
        try:
            a = float(o.get("t_in") or 0)
            b = total if o.get("t_out") in (None, "fin") else float(o["t_out"])
        except (TypeError, ValueError):
            continue
        out.append((a, b))
    return out


def _accion_voz(p, c, v: dict) -> str | None:
    """«Ponle narrador» / «que M diga…»: locuciones con voces/api (POST /api/voces/plan/{pid}/agregar) en segundo
    plano. Un 400 (p. ej. voz clonada fuera de su consentimiento) se le muestra al usuario TAL CUAL."""
    lineas = v.get("lineas") if isinstance(v.get("lineas"), list) else [v]
    lineas = [x for x in lineas if isinstance(x, dict) and str(x.get("texto") or "").strip()][:12]
    if not lineas:
        raise ValueError("falta el texto que hay que decir")
    if _h["ocupado"](p.id):
        c.agregar("ia", "Estoy terminando otra tarea; en cuanto acabe, vuelve a pedírmelo.")
        return None

    def generar():
        from fastapi import HTTPException as _HE
        from videostudio.voces.api import AlPlan, voces_plan_agregar
        ch = _chat_de(p)
        hechas = []
        ocupado_txt = _textos_en_pantalla(p.plan())
        for x in lineas:
            datos = {k: x[k] for k in ("texto", "voz", "en", "volumen", "subtitulos", "emocion", "efectos",
                                        "tomas", "hueco_s", "marca_fonetica", "redacciones") if k in x}
            if "subtitulos" not in datos:   # subtítulos sí, salvo que tapen un texto o el logo que ya está en pantalla
                try:
                    t0 = float(datos.get("en") or 0)
                    t1 = t0 + float(datos.get("hueco_s") or 2.0)
                except (TypeError, ValueError):
                    t0, t1 = 0.0, 0.0
                datos["subtitulos"] = not any(min(t1, b) - max(t0, a) > 0.15 for a, b in ocupado_txt)
            if "tomas" not in datos:
                try:   # con Fish (la narradora predeterminada si está configurada): la mejor de 3 tomas
                    from videostudio.voces import perfil as _pf
                    vid = datos.get("voz") or _pf.narrador_defecto()
                    if isinstance(vid, str) and _pf.obtener(vid).get("motor") == "fish":
                        datos["tomas"] = 3          # whisper revisa marca, etiquetas leídas y cola
                except Exception:  # noqa: BLE001 - voz por nombre de personaje u otra: sin tomas
                    pass
            try:
                r = voces_plan_agregar(p.id, AlPlan(**datos))
                hechas.append((r.get("locucion") or {}).get("texto") or datos["texto"])
            except _HE as e:
                ch.agregar("ia", str(e.detail), evento="error")       # el motivo tal cual (consentimiento, voz…)
                ch.agregar_evento(f"No se pudo poner la voz «{datos.get('voz')}»: {e.detail}", oculto=True, icono="!")
                break
            except Exception as e:  # noqa: BLE001
                ch.agregar("ia", f"No pude generar la voz: {str(e)[:240]}", evento="error")
                break
        if hechas:
            ch.agregar("ia", f"Listo, puse {len(hechas)} {'locución' if len(hechas) == 1 else 'locuciones'} "
                       "(con subtítulos donde no tapan otro texto). Estoy actualizando la vista previa.",
                       opciones=["Deshacer", "Me gusta"])
            ch.agregar_evento("Se agregaron locuciones (voz.continua del plan, ia/plan.json ya las tiene): "
                              + " | ".join(f"«{t[:60]}»" for t in hechas), oculto=True, clave="voz_ia")
            _preview(p, ch)
    _en_hilo(p.id, "voz", "Generando la voz", generar)
    return None


def despues_de_sincronizar(p, c, m: dict | None):
    """Al terminar generar/ajustar: si hay reglas y el plan nuevo no las refleja, se re-aplican (y vista previa)."""
    if not m or m.get("evento") != "listo" or m.get("tarea") not in ("generar", "ajustar"):
        return
    try:
        from videostudio import reglas
        if not reglas.pendiente_reaplicar(p):
            return
        res = reglas.reaplicar(p)
        if res.get("cambio") and not res.get("errores"):
            puestas = sum(v["puestas"] for v in (res.get("resumen") or {}).get("reglas", {}).values())
            c.agregar_evento(f"Las reglas automáticas se volvieron a aplicar sobre la versión nueva ({puestas} "
                             "elementos).", icono="✓", clave="reglas:reaplicar")
            _preview(p, c)
    except Exception as e:  # noqa: BLE001
        c.agregar_evento(f"No se pudieron re-aplicar las reglas: {str(e)[:200]}", oculto=True, icono="!")


def evento_extra(p, c, tipo: str, texto: str) -> dict | None:
    """Eventos del chat nuevos (los llama server.chat_evento): reintentar_sin_ia, quitar_regla, me_gusta."""
    from videostudio.chat.conversacion import registrar_estilo
    pid = p.id
    if tipo == "reintentar_sin_ia":
        if _h["ocupado"](pid):
            raise HTTPException(409, "Espera a que termine la tarea en curso")
        est = p.estado() or {}
        tarea = est.get("tarea") if est.get("tarea") in ("generar", "ajustar") else None
        try:
            from videostudio.pipeline.recuperar import leer_crudo
            crudo = leer_crudo(p) or {}
            tarea = crudo.get("tarea") or tarea
        except Exception:  # noqa: BLE001
            pass
        if tarea not in ("generar", "ajustar"):
            raise HTTPException(400, "No hay trabajo de la IA guardado para retomar")
        c.agregar("usuario", "Reintentar sin IA")
        c.agregar("ia", "Va, retomo con lo que ya había hecho la IA (sin volver a preguntarle).")
        c.marcar_pendiente(tarea, _h["ahora"](), desde_chat=True)
        _h["lanzar"](pid, p, tarea, {"modelo": _h["modelo"](None), "desde_guardado": True})
        return {"ok": True, "tarea": tarea}
    if tipo == "quitar_regla":
        from videostudio import reglas
        rid = (texto or "").strip()
        r = reglas.obtener(p, rid)
        reglas.borrar(p, rid)
        plan = p.plan()
        if plan is not None:
            import copy
            nuevo = copy.deepcopy(plan)
            if reglas.quitar_de_reglas(nuevo, rid):
                p.guardar_version(nuevo, "reglas", resumen=f"se quitó la regla «{r['nombre']}»")
                _preview(p, c)
        c.agregar("ia", f"Listo, quité la regla «{r['nombre']}» y lo que había puesto.")
        c.agregar_evento(f"El usuario quitó la regla «{r['nombre']}» ({rid}).", oculto=True, clave="regla:" + rid)
        return {"ok": True, "tarea": "preview" if _h["ocupado"](pid) else None}
    if tipo == "me_gusta":
        plan = p.plan()
        if plan is not None:
            registrar_estilo("plan_aceptado", {"plan": plan})
        c.agregar("usuario", "Me gusta")
        c.agregar("ia", "¡Qué bien! Cuando quieras pide otro cambio, o haz el render final para descargarlo.",
                  opciones=["Render final"])
        c.agregar_evento("Al usuario le gustó la versión actual.", oculto=True, clave="gusto")
        return {"ok": True, "tarea": None}
    if tipo == "locucion":
        return _evento_locucion(p, c)
    if tipo == "whatsapp":
        return _evento_whatsapp(p, c, texto)
    return None


def _evento_locucion(p, c) -> dict:
    """Chip «Ponle la voz»: las frases de "_locucion" del plan con la narradora predeterminada (Fish + la mejor de 3
    tomas si está configurada) y subtítulos sin [etiquetas]. No llama a la IA."""
    from videostudio.chat.conversacion import OPCION_VOZ, locucion_del_plan
    frases = locucion_del_plan(p.plan())
    c.agregar("usuario", OPCION_VOZ)
    if not frases:
        c.agregar("ia", "Este video no trae frases para el narrador. Dime qué quieres que diga y lo grabo.")
        return {"ok": True, "tarea": None}
    c.agregar("ia", f"Va, grabo {len(frases)} frase{'s' if len(frases) > 1 else ''} con la voz del narrador "
                    "(elijo la mejor toma de cada una); tarda un par de minutos.")
    lineas = [{"texto": f["texto"], "en": f["en"],          # subtítulos: _accion_voz decide (sin encimarse)
               **({"hueco_s": f["hueco_s"]} if f.get("hueco_s") else {}),
               **({"emocion": f["emocion"]} if f.get("emocion") else {})} for f in frases]
    _accion_voz(p, c, {"lineas": lineas})
    return {"ok": True, "tarea": None}


def _evento_whatsapp(p, c, texto: str = "") -> dict:
    """Chip «Copia ligera para WhatsApp»: engine.qa.copia_whatsapp del final (o del archivo indicado) como trabajo
    aparte (~30 s por cada 15 s de video); queda junto al original como <nombre>.whatsapp.mp4."""
    from videostudio.chat.conversacion import OPCION_WHATSAPP
    ruta = _salida_qa(p, (texto or "").strip() or None)
    if not ruta:
        raise HTTPException(404, "Primero haz el render final")
    c.agregar("usuario", OPCION_WHATSAPP)
    c.agregar("ia", "Va, hago la copia ligera para WhatsApp (pesa menos y se ve igual en el celular).")

    def hacer():
        from videostudio.engine.qa import copia_whatsapp
        ch = _chat_de(p)
        try:
            r = copia_whatsapp(ruta)
            if not r.get("ok"):
                raise ValueError(r.get("error") or "no se pudo")
            ch.agregar("ia", f"Listo: la copia para WhatsApp pesa {r['mb']:.1f} MB ({r['ancho']}x{r['alto']}, "
                             f"{r['fps']:g} fps).", opciones=["Descargar copia para WhatsApp"],
                       whatsapp=os.path.basename(r["salida"]))
            ch.agregar_evento(f"Se hizo la copia ligera para WhatsApp: {os.path.basename(r['salida'])} ({r['mb']:.1f} MB).",
                              oculto=True, clave="whatsapp")
        except Exception as e:  # noqa: BLE001
            ch.agregar("ia", f"No pude hacer la copia para WhatsApp: {str(e)[:200]}", evento="error")
    _en_hilo(p.id, "whatsapp", "Haciendo la copia para WhatsApp", hacer)
    return {"ok": True, "tarea": None}


# ============================================================================= revisión de calidad (engine/qa.py)
def _salida_qa(p, archivo: str | None = None) -> str | None:
    """Ruta de un MP4 de <proyecto>/salidas (por nombre) o el final; None si no existe."""
    if archivo:
        r = os.path.realpath(os.path.join(p.ruta("salidas"), os.path.basename(archivo)))
        return r if r.lower().endswith(".mp4") and os.path.isfile(r) else None
    r = p.salida(False)
    return r if os.path.isfile(r) else None


def _vista_qa(p, q: dict) -> dict:
    from videostudio.engine.qa import resumen_texto
    m = q.get("medidas") or {}
    nombre = os.path.splitext(os.path.basename(q.get("archivo") or "video"))[0]
    wa = p.ruta("salidas", nombre + ".whatsapp.mp4")
    return {"archivo": os.path.basename(q.get("archivo") or ""), "ok": q.get("ok"), "resumen": resumen_texto(q),
            "problemas": q.get("problemas") or [], "duracion": m.get("duracion"), "lufs": m.get("lufs_i"),
            "pico": m.get("tp"), "mb": m.get("mb"), "whatsapp_conviene": bool(m.get("whatsapp_ligera_conviene")),
            "whatsapp": os.path.basename(wa) if os.path.isfile(wa) else None,
            "hoja": f"/api/proyectos/{p.id}/qa/hoja?archivo={nombre}" if q.get("hoja") else None}


@router.get("/api/proyectos/{pid}/qa")
def qa_listar(pid: str):
    """Revisiones automáticas de las salidas del proyecto (<proyecto>/salidas/*.qa.json), la más nueva primero."""
    p = _h["proy"](pid)
    d = p.ruta("salidas")
    out = []
    try:
        nombres = [n for n in os.listdir(d) if n.endswith(".qa.json")]
    except OSError:
        nombres = []
    for n in sorted(nombres, key=lambda n: -os.path.getmtime(os.path.join(d, n))):
        try:
            with open(os.path.join(d, n), encoding="utf-8") as fh:
                out.append(_vista_qa(p, json.load(fh)))
        except (OSError, ValueError):
            continue
    return {"revisiones": out[:10], "trabajando": trabajando(pid)}


class RevisarQA(BaseModel):
    archivo: str | None = None      # nombre en salidas/ (p. ej. «final.mp4» o el de la cola de exportación)


@router.post("/api/proyectos/{pid}/qa/revisar")
def qa_revisar(pid: str, d: RevisarQA | None = None):
    """Revisa (otra vez) un MP4 de salidas/ con engine.qa.revisar (3-5 s por cada 15 s de video)."""
    from videostudio.engine import qa
    p = _h["proy"](pid)
    ruta = _salida_qa(p, (d or RevisarQA()).archivo)
    if not ruta:
        raise HTTPException(404, "No encuentro ese video en las salidas del proyecto")
    return _vista_qa(p, qa.revisar(ruta, p.carpeta, tipo=tipo_qa(p.cuestionario())))


@router.post("/api/proyectos/{pid}/qa/whatsapp")
def qa_whatsapp(pid: str, d: RevisarQA | None = None):
    p = _h["proy"](pid)
    return _evento_whatsapp(p, _chat_de(p), (d or RevisarQA()).archivo or "")


@router.get("/api/proyectos/{pid}/qa/hoja")
def qa_hoja(pid: str, archivo: str = "final"):
    from fastapi.responses import FileResponse
    p = _h["proy"](pid)
    nombre = os.path.splitext(os.path.basename(archivo))[0]
    r = p.ruta("ia", "revision", f"{nombre}_hoja.jpg")
    if not os.path.isfile(r):
        raise HTTPException(404, "Todavía no hay hoja de contacto de ese video")
    return FileResponse(r, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.get("/api/proyectos/{pid}/qa/whatsapp")
def qa_whatsapp_archivo(pid: str, archivo: str = "final"):
    from fastapi.responses import FileResponse
    p = _h["proy"](pid)
    nombre = os.path.splitext(os.path.basename(archivo))[0].removesuffix(".whatsapp")
    r = p.ruta("salidas", nombre + ".whatsapp.mp4")
    if not os.path.isfile(r):
        raise HTTPException(404, "Todavía no hay copia para WhatsApp")
    return FileResponse(r, media_type="video/mp4", filename=os.path.basename(r))


def tipo_qa(cuest: dict | None) -> str | None:
    from videostudio.pipeline.pasos import tipo_qa as _t
    return _t(cuest)


# ============================================================================= cerebro (proveedores)
class ConfigCerebro(BaseModel):
    proveedor: str | None = None
    tareas: dict | None = None
    modelos: dict | None = None


class Probar(BaseModel):
    proveedor: str = "claude"
    modelo: str | None = None


class Clave(BaseModel):
    clave: str


@router.get("/api/cerebro")
def cerebro():
    """Proveedores (detección: instalado, sesión, versión, ayuda), configuración global y tareas."""
    from videostudio.brain import proveedores as pv
    return {"proveedores": pv.detectar(), "config": pv.config_global(), "tareas": list(pv.TAREAS),
            "nombres": pv.NOMBRES}


@router.post("/api/cerebro/config")
def cerebro_config(d: ConfigCerebro):
    from videostudio.brain import proveedores as pv
    try:
        return pv.guardar_global({k: v for k, v in d.model_dump().items() if v is not None})
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.post("/api/cerebro/probar")
def cerebro_probar(d: Probar):
    """Prueba de conexión (una llamada mínima; con ChatGPT/Codex ~20k tokens de su prompt base, casi todo en caché)."""
    from videostudio.brain import proveedores as pv
    return pv.probar(d.proveedor, d.modelo)


@router.post("/api/cerebro/clave_openai")
def cerebro_clave(d: Clave):
    from videostudio.brain.proveedores.openai_api import guardar_clave
    if not d.clave.strip().startswith("sk-"):
        raise HTTPException(400, "Eso no parece una clave de OpenAI (empiezan con «sk-»)")
    guardar_clave(d.clave)
    return {"ok": True}


@router.delete("/api/cerebro/clave_openai")
def cerebro_borrar_clave():
    from videostudio.brain.proveedores.openai_api import borrar_clave
    return {"ok": borrar_clave()}


@router.get("/api/proyectos/{pid}/cerebro")
def cerebro_proyecto(pid: str):
    from videostudio.brain import proveedores as pv
    p = _h["proy"](pid)
    return {"config": pv.config_proyecto(p), "efectivo": {t: pv.proveedor_de(t, p) for t in pv.TAREAS}}


@router.put("/api/proyectos/{pid}/cerebro")
def cerebro_proyecto_guardar(pid: str, d: ConfigCerebro):
    from videostudio.brain import proveedores as pv
    p = _h["proy"](pid)
    try:
        cfg = pv.guardar_proyecto(p, {k: v for k, v in d.model_dump().items() if k != "modelos" and v is not None})
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"config": cfg, "efectivo": {t: pv.proveedor_de(t, p) for t in pv.TAREAS}}


# ============================================================================= reglas
class ReglaIn(BaseModel):
    regla: dict | None = None
    texto: str | None = None


class Decision(BaseModel):
    estado: str
    ajuste: dict | None = None


class Nombre(BaseModel):
    nombre: str | None = None


def _reglas_err(fn, *a, **k):
    try:
        return fn(*a, **k)
    except KeyError as e:
        raise HTTPException(404, str(e).strip("'"))
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.get("/api/proyectos/{pid}/reglas")
def reglas_listar(pid: str):
    from videostudio import reglas
    from videostudio.analysis.eventos import TIPOS
    return {**reglas.listar(_h["proy"](pid)), "disparadores": list(TIPOS), "trabajando": trabajando(pid)}


@router.post("/api/proyectos/{pid}/reglas")
def reglas_crear(pid: str, d: ReglaIn):
    """{regla} (JSON) o {texto} en lenguaje natural (la IA de la tarea «reglas» la convierte)."""
    from videostudio import reglas
    p = _h["proy"](pid)
    regla = d.regla
    if not regla:
        if not (d.texto or "").strip():
            raise HTTPException(400, "Escribe la regla («cada vez que… haz…»)")
        regla = _reglas_err(reglas.desde_texto, d.texto, p)
    r = _reglas_err(reglas.crear, p, regla, origen="panel")
    c = _chat_de(p)
    c.agregar_evento(f"Creaste la regla «{r['nombre']}» en el panel Reglas ({r.get('n', 0)} coincidencias).",
                     icono="•", clave="regla:" + r["id"])
    return r


@router.patch("/api/proyectos/{pid}/reglas/{rid}")
def reglas_actualizar(pid: str, rid: str, cambios: dict):
    from videostudio import reglas
    return _reglas_err(reglas.actualizar, _h["proy"](pid), rid, cambios)


@router.delete("/api/proyectos/{pid}/reglas/{rid}")
def reglas_borrar(pid: str, rid: str):
    from videostudio import reglas
    return {"ok": reglas.borrar(_h["proy"](pid), rid)}


@router.post("/api/proyectos/{pid}/reglas/{rid}/coincidencias/{cid}")
def reglas_decidir(pid: str, rid: str, cid: str, d: Decision):
    from videostudio import reglas
    return _reglas_err(reglas.decidir, _h["proy"](pid), rid, cid, d.estado, d.ajuste)


@router.post("/api/proyectos/{pid}/reglas/{rid}/todas")
def reglas_decidir_todas(pid: str, rid: str, d: Decision):
    from videostudio import reglas
    return {"n": _reglas_err(reglas.decidir_todas, _h["proy"](pid), rid, d.estado)}


@router.post("/api/proyectos/{pid}/reglas/recalcular")
def reglas_recalcular(pid: str):
    from videostudio import reglas
    return reglas.recalcular(_h["proy"](pid))


@router.get("/api/proyectos/{pid}/reglas/vista_previa")
def reglas_vista_previa(pid: str):
    """El plan con las reglas aplicadas, SIN guardar (para marcadores o una vista previa en el editor)."""
    from videostudio import reglas
    plan, res = _reglas_err(reglas.vista_previa, _h["proy"](pid))
    return {"plan": plan, "resumen": res}


@router.post("/api/proyectos/{pid}/reglas/aplicar")
def reglas_aplicar(pid: str):
    """Pone en el plan lo aprobado (versión nueva «reglas») y lanza la vista previa."""
    from videostudio import reglas
    p = _h["proy"](pid)
    if _h["ocupado"](pid):
        raise HTTPException(409, "Espera a que termine la tarea en curso")
    res = _reglas_err(reglas.aplicar, p)
    if res.get("cambio") and not res.get("errores"):
        c = _chat_de(p)
        c.agregar_evento("Aplicaste las reglas automáticas desde el panel Reglas.", icono="✓", clave="reglas:aplicar")
        res["tarea"] = "preview" if _preview(p, c) else None
    return res


@router.post("/api/proyectos/{pid}/reglas/quitar_todo")
def reglas_quitar_todo(pid: str):
    from videostudio import reglas
    return reglas.quitar_todo(_h["proy"](pid))


@router.post("/api/proyectos/{pid}/reglas/{rid}/preparar")
def reglas_preparar(pid: str, rid: str):
    """Corre (en segundo plano, con caché) las etapas de análisis que la regla necesita y recalcula."""
    from videostudio import reglas
    p = _h["proy"](pid)
    r = _reglas_err(reglas.obtener, p, rid)
    if not r.get("faltan"):
        return {"ok": True, "trabajando": False}

    def prep():
        from videostudio.analysis.eventos import preparar
        preparar(p.ruta("analisis.json"), tuple(r["faltan"]), log=lambda m: None)
        reglas.recalcular(p, rid)
    _en_hilo(pid, "regla:" + rid, "Revisando tus videos para la regla", prep)
    return {"ok": True, "trabajando": True}


@router.post("/api/proyectos/{pid}/reglas/{rid}/plantilla")
def reglas_a_plantilla(pid: str, rid: str, d: Nombre):
    from videostudio import reglas
    return _reglas_err(reglas.guardar_plantilla, _h["proy"](pid), rid, d.nombre)


@router.get("/api/reglas/plantillas")
def reglas_plantillas():
    from videostudio import reglas
    return {"plantillas": reglas.plantillas()}


@router.post("/api/proyectos/{pid}/reglas/plantillas/{plid}")
def reglas_usar_plantilla(pid: str, plid: str):
    from videostudio import reglas
    return _reglas_err(reglas.usar_plantilla, _h["proy"](pid), plid)


@router.delete("/api/reglas/plantillas/{plid}")
def reglas_borrar_plantilla(plid: str):
    from videostudio import reglas
    return {"ok": reglas.borrar_plantilla(plid)}


# ============================================================================= vocabulario (transcripción)
class Vocab(BaseModel):
    terminos: list
    proyecto: str | None = None


@router.get("/api/vocabulario")
def vocabulario(proyecto: str | None = None):
    from videostudio.analysis import vocabulario as V
    carpeta = _h["proy"](proyecto).carpeta if proyecto else None
    return {"terminos": V.cargar(carpeta), "prompt_whisper": V.prompt_inicial(V.cargar(carpeta))}


@router.put("/api/vocabulario")
def vocabulario_guardar(d: Vocab):
    from videostudio.analysis import vocabulario as V
    carpeta = _h["proy"](d.proyecto).carpeta if d.proyecto else None
    ruta = V.guardar(d.terminos, carpeta)
    return {"ok": True, "ruta": ruta, "terminos": V.cargar(carpeta)}
