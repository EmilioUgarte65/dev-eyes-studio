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
                    mv.renderizar({k: v for k, v in pieza.items() if not k.startswith("_")}, salida, modo="alta", base_dir=p.carpeta)
                from videostudio.motores_externos import integrar_clip_en_proyecto
                m = (integrar_clip_en_proyecto(p, salida, nota=nota).get("medio") or {})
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
    pieza = dict(mv.normalizar(pieza, p.carpeta), _nota=str(d.get("nota") or "Video animado")[:120])
    ruta = _ruta_pieza(p, mid)
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, "w", encoding="utf-8") as fh:
        json.dump(pieza, fh, ensure_ascii=False)
    c.agregar("ia", "Así se ve, en movimiento. ¿La paso a video o le cambio algo?", previa=f"/api/proyectos/{p.id}/movimiento/{mid}",
              aspecto=pieza.get("aspecto"), opciones=["Pásala a video", "Cambia el estilo", "Cambia los textos"])
    c.agregar_evento(f"Vista previa mostrada: pieza «{mid}» ({pieza['_nota']}). Si el usuario la aprueba: accion movimiento con "
                     f'{{"render":"{mid}"}}.', oculto=True)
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
    html = mv.previa_html({k: v for k, v in pieza.items() if not k.startswith("_")}, p.carpeta)
    if tema == "oscuro":
        html = re.sub(r"<html", '<html data-theme="dark"', html, count=1)
        html = html.replace("@media (prefers-color-scheme:dark){:root:not([data-theme=light])", "@media all{:root:not([data-theme=light])", 1)
    return HTMLResponse(html, headers={"Cache-Control": "no-store", "Content-Security-Policy":
        "sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline' blob:; style-src 'unsafe-inline'; "
        "img-src data: blob:; font-src data:; media-src data: blob:; worker-src blob:; connect-src 'none'"})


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
