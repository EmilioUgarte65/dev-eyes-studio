# -*- coding: utf-8 -*-
"""Movimiento: motor propio de código a video, con vista previa instantánea.

    from videostudio import movimiento as mov
    pieza = mov.sugerir("Lanzamos Luma, la app que ordena tu día. Agenda, pagos y recordatorios")
    mov.validar(pieza)                       # [] = todo bien
    html = mov.previa_html(pieza)            # una sola página, sin red: se reproduce al instante
    jpg = mov.previa_imagen(pieza)           # guion gráfico con tiempos
    mov.renderizar(pieza, "video.mp4")       # MP4 final con música y efectos originales
"""
from __future__ import annotations

from .catalogo import CATALOGO, TRANSICIONES, estilos
from . import elementos
from .director import avisos, faltantes
from .pieza import ASPECTOS, FORMATO, PiezaError, duracion, normalizar, sugerir, validar

VERSION = "1.0.0"


def preparar_voz(pieza: dict, *, calidad: str = "rapida", progreso=None) -> dict:
    """Sintetiza la voz que falte. rapida = 1 toma por escena (vista previa); final = 3 tomas elegidas con whisper (render)."""
    from . import voz
    return voz.preparar(pieza, calidad=calidad, progreso=progreso)


def previa_html(pieza: dict | None, base_dir: str | None = None, con_voz: bool = False) -> str:
    """Página HTML única que reproduce la pieza en vivo (sin red, sin eval, sin almacenamiento).

    Con `pieza=None` devuelve la plantilla para MCP Apps: se presenta con `ui/initialize` y dibuja la pieza que llegue en
    `ui/notifications/tool-result` (`structuredContent.pieza` o `_meta.pieza`, ya pasada por `normalizar`)."""
    from . import paquete
    if pieza is None:
        return paquete.html_previa(None)
    from . import voz
    if con_voz:
        voz.preparar(pieza)
    p = normalizar(pieza, base_dir)
    return paquete.html_previa({**p, "audio": audio_previa(p)})


def audio_previa(p: dict) -> str | None:
    """Música y voz reales para la previa (p ya normalizada). Si la mezcla falla, al menos la voz."""
    from . import sonido, voz
    try:
        return sonido.previa_b64(p)
    except (OSError, ValueError, RuntimeError):
        return voz.pista_b64(p)


def previa_imagen(pieza: dict, n: int = 8, *, base_dir: str | None = None, max_kb: int = 200) -> bytes:
    """Guion gráfico en JPEG (n momentos con su tiempo)."""
    from . import salida
    return salida.hoja(pieza, base_dir=base_dir, n=max(1, min(24, int(n))), max_kb=max_kb)


def previa_video(pieza: dict, salida: str | None = None, *, base_dir: str | None = None, progreso=None, sonido: bool = False) -> str:
    """MP4 de borrador a 360p (ruta)."""
    from . import salida as s
    return s.video_previo(pieza, salida, base_dir=base_dir, progreso=progreso, sonido=sonido)


def renderizar(pieza: dict, salida: str, modo: str = "alta", progreso=None, **op) -> dict:
    """MP4 final con música y efectos. Ver `salida.renderizar`."""
    from . import salida as s
    return s.renderizar(pieza, salida, modo, progreso, **op)


def calentar() -> None:
    from . import salida
    salida.calentar()


def cerrar() -> None:
    from . import salida
    salida.cerrar()


def prompt_para_ia() -> str:
    """Instrucciones (≤ 1300 tokens) para que una IA escriba un corto con guion, voz y cosas que pasan."""
    from .director import ESCENARIOS
    lib = ", ".join(sorted(f["id"] for f in elementos.lista() if f["de"] == "lib"))
    est = ", ".join(k for k in CATALOGO if k not in ("ilustrado", "caricatura"))
    return f"""Escribe un CORTO con voz como JSON «{FORMATO}». No son diapositivas: en cada toma PASA algo.

GUION PRIMERO. Concepto en una línea (el giro) y 4-6 tomas: gancho (pregunta, contradicción o acción en 1.5 s) → tensión → giro → prueba → remate con marca + acción, que regresa algo del inicio. Mexicano hablado, 2.2-2.8 palabras/s, una idea por toma (≤ 14 palabras), sustantivos concretos, humor si cabe. Prohibido: «lo mejor», «calidad y servicio», «sin esfuerzo», cifras, clientes o datos inventados. El texto en pantalla (0-4 palabras) NUNCA repite la voz. Di qué se VE pasar.

{{"concepto":"La luna sale temprano por el café","estilo":"ilustrado","marca":{{"nombre":"Café Luna","color":"#C8553D","color2":"#F2B95E"}},"escenas":[
{{"voz":"[curious] Son las cinco de la tarde… y la luna ya salió.","se_ve":"la luna asoma y la cámara se mete en ella","escenario":{{"nombre":"calle","hora":"atardecer"}},"elementos":[
 {{"id":"luna","tipo":"luna","x":0.68,"y":0.2,"escala":0.85,"capa":"atras","entra":"sube","en":"luna-0.5"}},
 {{"id":"local","tipo":"fachada_tienda","x":0.5,"y":0.56,"escala":2,"capa":"atras","params":{{"texto":"CAFÉ LUNA"}}}},
 {{"tipo":"banderines","y":0.2,"ancho":1.1,"capa":"frente"}},
 {{"id":"rosa","tipo":"persona_rosa","x":0.2,"y":0.64,"mira":"luna","accion":[{{"hace":"se_sorprende","en":"luna"}}]}}],
 "camara":[{{"hace":"empuja","a":"luna","zoom":2.4,"en":"salió","dur":1.2}}]}},
{{"voz":"[excited] Este viernes tu latte viene con otro.","texto":"2 x 1","en_texto":"otro","zona":"pie","transicion":"iris","escenario":{{"nombre":"cocina"}},"elementos":[{{"id":"t","tipo":"taza_cafe","x":0.5,"y":0.5,"escala":1.6,"accion":[{{"hace":"tiembla","en":"viene"}},{{"hace":"se_parte_en_dos","en":"otro"}}]}}]}},
{{"tipo":"cierre","voz":"[excited] Café Luna. Solo este viernes.","titulo":"Café *Luna*","cta":"Este viernes"}}]}}

VOZ (siempre): texto hablado con etiquetas [excited] [curious] [whispering] [proud] [confident] [laughing] [sighing] [calm]. La duración sale de la voz; no pongas «dur». "pausa":0.4 = silencio cómico después.
TIEMPOS «en»: segundos desde el corte, o una palabra de la voz: "luna", "luna-0.3", "uno#2" (segunda vez), "fin".
ELEMENTOS: "tipo" (biblioteca: {lib}), "ref" guardado ("usr.pinata@1") o "dibujo" inventado; un tipo que no existe se dibuja: descríbelo («piñata que se rompe»). x,y 0-1 (centro), escala 1 = mediano, ancho (fracción del cuadro), capa atras|medio|frente, entra pop|cae|sube|lado|gira|crece|vuela|nada, sale, params, emocion, habla, mira:id.
ACCIÓN: hace = un estado del elemento (saluda, celebra, camina, senala, se_sorprende, toma, abraza, asiente, abre, revienta…) o salta, rebota, tiembla, gira, crece, choca (con), se_parte_en_dos, se_transforma_en (con), persigue (con), mueve (a:[x,y]), cae, desaparece, mira_a_los_lados, guina.
CÁMARA: empuja|aleja|sigue|latigo|sacude|ladea (a: id o [x,y], zoom, en, dur). ESCENARIO: {", ".join(ESCENARIOS)}; hora dia|atardecer|noche|marca.
MÚSICA original (siempre): "musica": el género que mejor le quede, en palabras («cumbia», «norteño», «lo-fi», «épica», «jazz», «terror», «infantil»…); o {{"archivo":"cancion.mp3","desde":s}} del usuario.
ZONA del texto: arriba, abajo, tercio, pie, centro, izq, der. Otras tomas: numero(valor,prefijo,sufijo,etiqueta) grafica(datos [["Ene",3]]) lista(items) imagen cita cierre(titulo,cta).
ESTILOS: ilustrado (cálido) y caricatura (gags) para contar historias; y {est}. Transiciones: {", ".join(TRANSICIONES[:9])}.
OFICIO: otra composición en cada toma; protagonista grande (1.4-2.2); acción → reacción; un motivo visual que regrese al final; cortes que empaten formas."""


__all__ = ["estilos", "validar", "normalizar", "previa_html", "previa_imagen", "previa_video", "renderizar", "preparar_voz", "elementos", "avisos", "faltantes", "sugerir", "prompt_para_ia",
           "calentar", "cerrar", "duracion", "PiezaError", "FORMATO", "ASPECTOS", "VERSION"]
