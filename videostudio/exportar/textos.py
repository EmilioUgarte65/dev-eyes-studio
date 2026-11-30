# -*- coding: utf-8 -*-
"""textos.csv / textos.srt y el LEEME.txt de la carpeta exportada."""
from __future__ import annotations

import csv
import os

from .modelo import Linea


def _tc(seg: float, fps: int) -> str:
    c = int(round(seg * fps))
    h, r = divmod(c, 3600 * fps)
    m, r = divmod(r, 60 * fps)
    s, f = divmod(r, fps)
    return f"{h:02d}:{m:02d}:{s:02d}:{f:02d}"


def _srt(seg: float) -> str:
    ms = int(round(seg * 1000))
    h, r = divmod(ms, 3600000)
    m, r = divmod(r, 60000)
    s, ms = divmod(r, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def escribir_textos(L: Linea, carpeta: str) -> list:
    out = []
    if not L.textos:
        return out
    csvp = os.path.join(carpeta, "textos.csv")
    campos = ["n", "id", "texto", "t_in", "t_out", "tc_in", "tc_out", "cuadro_in", "cuadro_out", "estilo", "tipografia",
              "archivo_tipografia", "tamano", "color", "borde", "color_borde", "sombra", "sombra_opacidad", "anim",
              "pos", "centro_x", "centro_y", "alinear", "png"]
    with open(csvp, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=campos, extrasaction="ignore")
        w.writeheader()
        for t in L.textos:
            row = dict(t)
            row["tc_in"] = _tc(t["cuadro_in"] / L.fps, L.fps)
            row["tc_out"] = _tc(t["cuadro_out"] / L.fps, L.fps)
            row["png"] = os.path.relpath(t["png"], carpeta) if t.get("png") else ""
            if row.get("centro_x") in ("", None):
                row["centro_x"] = L.W / 2
            w.writerow(row)
    out.append(csvp)
    srtp = os.path.join(carpeta, "textos.srt")
    with open(srtp, "w", encoding="utf-8", newline="\n") as fh:
        for i, t in enumerate(sorted(L.textos, key=lambda x: x["cuadro_in"]), 1):
            fh.write(f"{i}\n{_srt(t['cuadro_in'] / L.fps)} --> {_srt(t['cuadro_out'] / L.fps)}\n{t['texto']}\n\n")
    out.append(srtp)
    return out


def escribir_leeme(L: Linea, carpeta: str, archivos: dict, horneado: str) -> str:
    fps = L.fps
    info = L.info
    lin = []
    a = lin.append
    a(f"Dev-eyes Studio - exportación para seguir editando en Premiere Pro / DaVinci Resolve")
    a("=" * 78)
    a(f"Proyecto: {L.nombre}")
    a(f"Plan:     {info.get('plan')}")
    a(f"Secuencia: {L.W}x{L.H} a {fps} fps, {L.total} cuadros ({L.total / fps:.3f} s)")
    a(f"Tomas: {info.get('tomas')} ({info.get('crudas')} crudas editables + {info.get('horneadas')} horneadas), "
      f"{info.get('transiciones')} transiciones reales, {info.get('huecos')} huecos en negro")
    if info.get("voz_ia"):
        a(f"AVISO: {info['voz_ia']} locución(es) usan VOZ GENERADA CON IA (sintética o clonada). Van marcadas «Voz IA»")
        a("       en la pista de voz (nombre del clip y marcador). Mantén esta etiqueta visible al publicar.")
    a("")
    a("ARCHIVOS")
    a("--------")
    if archivos.get("premiere"):
        a(f"  {os.path.basename(archivos['premiere'])}   -> Premiere Pro (Final Cut Pro 7 XML / xmeml)")
    if archivos.get("resolve"):
        a(f"  {os.path.basename(archivos['resolve'])} -> DaVinci Resolve (FCPXML 1.9)")
    if archivos.get("otio"):
        a(f"  {os.path.basename(archivos['otio'])}  -> OpenTimelineIO nativo (rutas relativas a esta carpeta)")
    a("  textos.csv / textos.srt -> los textos con su tiempo y estilo, para recrearlos como títulos editables")
    a("  media\\tomas     tomas horneadas (render del motor con zoom, shake, efectos...), " +
      ("ProRes 422" if horneado == "prores" else "H.264 alta calidad (CRF 12)"))
    a("  media\\overlays  textos y logos a pantalla completa: PNG fijo + .mov ProRes 4444 con alfa (entrada/salida)")
    a("  media\\textos    PNG de cada texto sin posicionar (para reutilizar)")
    a("  media\\capas     letterbox.png, vineta.png, flashes y fundidos (.mov con alfa)")
    a("  media\\sfx       efectos de sonido en WAV")
    a("  media\\luts      look_plan.cube (el look de color del plan) y las LUT de los efectos")
    a("  media\\audio     mezcla_motor.wav: la mezcla final exacta del motor (referencia)")
    a("  media\\fuentes   copias de los archivos originales (si se pidió copiarlas)")
    a("")
    a("PISTAS")
    a("------")
    for i, p in enumerate(L.video, 1):
        a(f"  V{i}  {p.nombre:28s} {len(p.clips):4d} clips  {p.nota}")
    for i, p in enumerate(L.audio, 1):
        a(f"  A{i}  {p.nombre:28s} {len(p.clips):4d} clips  {p.nota}")
    a("  (En Premiere cada pista de audio estéreo llega como UNA pista estéreo; en el XML va 'explotada' en 2.)")
    a("")
    a("IMPORTAR EN PREMIERE PRO")
    a("------------------------")
    a(f"  1. Archivo > Importar... y elige {os.path.basename(archivos.get('premiere') or 'proyecto.xml')}.")
    a("     Premiere crea una carpeta con la secuencia y todos los medios.")
    a("  2. Si pregunta por medios sin conexión: 'Localizar' y apunta a esta carpeta media\\ (o a los originales);")
    a("     al encontrar uno encuentra los demás. Si moviste la carpeta, antes puedes correr:")
    a("       python -m videostudio.exportar reubicar <esta carpeta>")
    a("  3. Look de color: Archivo > Nuevo > Capa de ajuste, ponla encima de V1 (debajo de Flashes) en toda la")
    a("     secuencia y en Lumetri Color > Creativo > Look (o Básico > LUT de entrada) carga media\\luts\\look_plan.cube.")
    lk = info.get("look")
    if lk:
        a(f"     Valores del plan: contraste {lk['contraste']:g}, saturación {lk['saturacion']:g}, brillo {lk['brillo']:g}.")
    a("  4. Textos editables: usa textos.csv (texto, tiempo, tipografía, tamaño, color, borde) para crear títulos")
    a("     con la herramienta Texto / Gráficos esenciales, y apaga la pista Overlays correspondiente.")
    a("     textos.srt se puede importar como subtítulos (Archivo > Importar) para tener los tiempos.")
    a("")
    a("IMPORTAR EN DAVINCI RESOLVE")
    a("---------------------------")
    a(f"  1. Archivo > Importar > Timeline... (File > Import > Timeline) y elige "
      f"{os.path.basename(archivos.get('resolve') or 'proyecto.fcpxml')}.")
    a("     Deja marcado 'Automatically import source clips into media pool'.")
    a("  2. Si Resolve no enlaza algún medio: en el Media Pool, clic derecho > Relink / Reconectar a esta carpeta.")
    a("  3. Los .mov con alfa (overlays, flashes, fundidos): si se ven con fondo negro, en Clip Attributes pon")
    a("     Alpha mode = Straight.")
    a("  4. Look: en Color, nodo de la línea de tiempo (Timeline) > clic derecho > LUT > media\\luts\\look_plan.cube.")
    a(f"  Alternativa: Resolve también importa {os.path.basename(archivos.get('premiere') or 'proyecto.xml')} (FCP7 XML).")
    a("")
    a("QUÉ ES EDITABLE Y QUÉ VA HORNEADO")
    a("---------------------------------")
    a("  Editable:")
    a("   - Tomas crudas de V1: apuntan al archivo ORIGINAL con su in/out real y su velocidad; puedes recortar,")
    a("     deslizar o cambiar la toma. La escala (Movimiento > Escala) replica el encuadre del motor.")
    a("   - Cortes y transiciones simples (fade/dissolve -> Disolución cruzada, fadeblack -> Fundido a negro).")
    a("   - Las demás transiciones del motor (pixelize, zoomin, circleopen...) quedan como corte con un marcador")
    a("     rojo 'Transición: ...' para que elijas una equivalente.")
    a("   - Toda la música (tramos sobre el archivo original), cada SFX y la voz son clips separados con su nivel.")
    a("   - Letterbox, viñeta, flashes, marca de agua y fundidos: cada uno en su pista, se pueden apagar.")
    a("   - Marcadores de secuencia: compases de la música, secciones (tramos) y grupos del plan.")
    a("  Horneado (render del motor, no editable por dentro):")
    a("   - Tomas con zoom animado, paneo, shake, congelado, rampa de velocidad, desenfoque, oscurecer o efectos")
    a("     del catálogo (partículas, glitch, LUT, etc.). Van en V1 ya renderizadas; la toma cruda equivalente")
    a("     está en V2 DESACTIVADA (actívala y desactiva la de V1 si quieres rehacer el efecto).")
    a("   - Las animaciones de entrada/salida de los textos (fade, punch, slam, slide, máquina de escribir...)")
    a("     van en .mov con alfa; la parte quieta de cada texto es un PNG normal.")
    a("   - El look de color NO va horneado en las tomas: se aplica con look_plan.cube (paso 3).")
    luts = info.get("luts_efectos") or []
    if luts:
        a("  LUT de efectos (ya horneadas en sus tomas; la copia .cube sirve para rehacerlas en Lumetri):")
        for l in luts:
            a(f"   - {l['nombre']}.cube  intensidad {l['intensidad']}  ({l['donde']})")
    son = info.get("sonoridad")
    a("")
    a("AUDIO")
    a("-----")
    if son:
        a(f"  El motor normaliza la mezcla a {son['objetivo_lufs']:.1f} LUFS (loudnorm). Aquí no hay loudnorm: a todos")
        a(f"  los niveles se les sumó {son['ganancia_db']:+.1f} dB para acercarse (mezcla medida sin ajuste: "
          f"{son['medida_lufs']:.1f} LUFS).")
    a("  Los niveles de cada clip están en Efectos de audio > Volumen > Nivel. La pista 'Referencia: mezcla del motor'")
    a("  trae la mezcla final exacta, desactivada, para comparar.")
    a("")
    a("PRECISIÓN Y LIMITACIONES")
    a("------------------------")
    a("  - El FCP7 XML solo admite cuadros enteros: los puntos de entrada de la música se redondean al cuadro")
    a("    (error máximo medio cuadro, 17 ms a 30 fps). FCPXML y .otio llevan los tiempos exactos.")
    a("  - El motor estira la toma cruda al recuadro de la imagen sin conservar proporción; aquí se usa una escala")
    a("    uniforme que cubre el recuadro (diferencia menor al 1-2 % con estas grabaciones).")
    a("  - Los flashes del motor suman brillo; aquí son una capa blanca con transparencia (muy parecido).")
    a("  - En FCPXML las transiciones deben tener un número par de cuadros: las impares se acortan 1 cuadro.")
    for n in L.notas:
        a(f"  - {n}")
    a("")
    a("REVISAR AL ABRIR (no se pudo probar en Premiere/Resolve en la máquina donde se generó):")
    a("  [ ] Premiere: las tomas con velocidad distinta de 100 % empiezan en el cuadro correcto de la fuente.")
    a("  [ ] Premiere: 'Fundido a negro' (Dip to Color) se importa como tal y no como otra transición.")
    a("  [ ] Premiere: las pistas de audio llegan estéreo (no mono / solo canal izquierdo).")
    a("  [ ] Premiere: los PNG/.mov a pantalla completa quedan al 100 % (sin 'Escalar al tamaño del cuadro').")
    a("  [ ] Premiere: los clips de V2 aparecen desactivados y los marcadores de secuencia están.")
    a("  [ ] Resolve: la escala de las tomas crudas y el alfa de los .mov ProRes 4444.")
    a("  [ ] Comparar un par de cuadros con el render del motor (p. ej. un texto y una transición).")
    a("")
    ruta = os.path.join(carpeta, "LEEME.txt")
    with open(ruta, "w", encoding="utf-8-sig", newline="\r\n") as fh:
        fh.write("\n".join(lin) + "\n")
    return ruta
