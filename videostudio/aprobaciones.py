# -*- coding: utf-8 -*-
"""Lo que el usuario tiene que ver y autorizar antes de seguir, igual en el conector (MCP) y en `python -m videostudio.paso`.

Guion → mock-up (imagen) → vista previa (MP4 con voz y música) → video final. Sin la respuesta del usuario no se pasa al siguiente.
"""
from __future__ import annotations

import hashlib
import json

PAGINA_FISH = "https://fish.audio/app/api-keys/"
PREGUNTA_VOZ = (
    "Para narrar tu video hay que conectar una voz de Fish Audio (tiene un modelo sin costo, de uso justo). Yo lo configuro; ¿cómo le hacemos?\n"
    "A) Ya tengo una clave (API key): pégamela aquí y yo la dejo configurada.\n"
    "B) Créala tú: abro mi navegador, creo tu cuenta contigo, tomo la clave y la configuro.")
COMO_CLAVE = (
    "TÚ haces la configuración; no mandes al usuario a menús ni le abras ventanas.\n"
    "Si contesta A: guarda la clave que te dé.\n"
    "Si contesta B: con tu navegador abre https://fish.audio , crea la cuenta con el correo que él te dé o con su Google, entra a " + PAGINA_FISH + ", crea una clave llamada «Dev-eyes Studio» "
    "y cópiala. La contraseña, los códigos, el captcha y aceptar los términos le tocan al usuario: ahí pídele que tome el control y luego sigues tú. No contrates nada de pago. Si en tu entorno "
    "no tienes navegador, dilo y usa A.\n"
    "Si no puede tomar el control o la pestaña no abre, NO lo reintentes ni le pidas solo que inicie sesión en su navegador (eso no te da la clave). Dile de una vez: «1) abre " + PAGINA_FISH +
    " en tu navegador y entra o crea tu cuenta; 2) Create API key; 3) cópiala y pégamela aquí», y tú la guardas. Mientras, sigue con el mock-up: no necesita la voz.\n"
    "Guárdala así: herramienta `conectar_voz` con `clave`; o en terminal, `printf '%s' \"$CLAVE\" | python -m videostudio.paso clave <carpeta>`. Debe contestar que quedó conectada.\n"
    "La clave no se escribe en ningún archivo del proyecto ni se repite en el chat. No uses otra voz ni entregues el video mudo, salvo que el usuario pida que no lleve voz.")
ELEGIR_VOZ = (
    "Ya hay clave de Fish Audio, pero el usuario no ha elegido voz. Pregúntale cómo la quiere (hombre o mujer, joven o adulta, seria, alegre, cálida, de locutor…) o si ya tiene una liga de "
    "fish.audio. Busca con sus palabras (`elegir_voz` con `buscar`, o `python -m videostudio.paso voces <carpeta> \"locutora cálida\"`), dale de 3 a 5 opciones con nombre y liga para escucharlas, "
    "y guarda la que elija (`elegir_voz` con `id`, o `paso voz <carpeta> <id o liga>`). No elijas por él. No sugieras voces de famosos ni de personajes ajenos.")


class FaltaUsuario(ValueError):
    """Falta que el usuario conteste: hay que detenerse y preguntarle."""


def hay_fish() -> bool:
    try:
        from videostudio.voces.motores import fish
        return bool(fish.config()["disponible"])
    except Exception:  # sin el módulo de voces no hay Fish
        return False


def hay_voz() -> bool:
    try:
        from videostudio.voces.motores import fish
        return hay_fish() and bool(fish.config()["voz_defecto"])
    except Exception:
        return False


def voz(elegida: str | None) -> str:
    """«fish» o «sin_voz» (solo si el usuario lo pidió). Sin clave de Fish Audio hay que detenerse y conectarla."""
    if str(elegida or "").strip().lower() in ("sin_voz", "sin voz", "ninguna"):
        return "sin_voz"
    if hay_voz():
        return "fish"
    if hay_fish():
        raise FaltaUsuario("ALTO: " + ELEGIR_VOZ)
    raise FaltaUsuario("ALTO: falta conectar la voz. Pregúntale al usuario, tal cual, y espera su respuesta:\n\n" + PREGUNTA_VOZ + "\n\n" + COMO_CLAVE)


def aviso_voz() -> str:
    return ("VOZ: ya está conectada la voz de Fish Audio que eligió el usuario." if hay_voz() else "VOZ: " + ELEGIR_VOZ if hay_fish() else
            "VOZ: no hay clave de Fish Audio y sin ella no se puede pasar del mock-up. Junto con el guion, hazle al usuario esta pregunta, tal cual, y espera su respuesta:\n\n" + PREGUNTA_VOZ + "\n\n" + COMO_CLAVE + "\nDespués: " + ELEGIR_VOZ)


def respuesta(txt, que: str, como: str) -> str:
    """Las palabras del usuario al ver `que`. Vacío = no se le ha enseñado."""
    t = " ".join(str(txt or "").split())
    if len(t) < 2:
        raise FaltaUsuario(f"ALTO: el usuario no ha autorizado {que}. {como} Termina tu turno ahí y espera. Cuando conteste, manda aquí sus palabras tal cual.")
    return t[:300]


def huella(*cosas) -> str:
    return hashlib.sha1(json.dumps(cosas, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()
