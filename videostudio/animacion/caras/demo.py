"""Demo de caras: Leo y Nico platican con globos y blips (boca sincronizada, expresiones, parpadeo y mirada) y después una
foto real habla con voz TTS (lip-sync por audio + whisper). `python -m videostudio.animacion.caras.demo [salida.mp4]`."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile

from .. import render
from ..compositor import componer
from . import deteccion as D
from .escena import agregar_caras, foto_que_habla

RAIZ = D.RAIZ
SALIDA = os.path.join(RAIZ, "salidas", "demo_caras_w1.mp4")
RIG_M = os.path.join(RAIZ, "assets", "rigs", "m-d40699", "rig.json")
RIG_N = os.path.join(RAIZ, "assets", "rigs", "n-0cb907", "rig.json")

GUION = {
    "preset": "dialogo", "fondo": "dia", "dur": 19, "musica": "ninguna",
    "personajes": [{"id": "M", "rig": RIG_M, "lado": "izq"}, {"id": "N", "rig": RIG_N, "lado": "der"}],
    "dialogos": [["M", "¡Hola, N! ¿Ya viste la obra nueva?", "feliz"],
                 ["N", "¡Sí! Quedó increíble, M.", "sorprendido"],
                 ["M", "Mañana empezamos el segundo piso."],
                 ["N", "Uy... eso me da un poco de miedo.", "asustado"],
                 ["M", "Tranquilo, lo haremos juntos.", "feliz"],
                 ["N", "¡Trato hecho, compañero!", "feliz"]],
}
TEXTO_FOTO = "Hola, soy una foto que habla. Mi boca se mueve con la voz, y también parpadeo."


def tts_windows(texto: str, destino: str, voz: str = "Microsoft Sabina Desktop") -> str:
    """Voz con el TTS de Windows (System.Speech) → WAV. Respaldo mientras el TTS de videostudio/voces no esté listo."""
    t = texto.replace("'", "''")
    ps = ("Add-Type -AssemblyName System.Speech; $s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
          f"try {{ $s.SelectVoice('{voz}') }} catch {{}}; $s.SetOutputToWaveFile('{destino}'); $s.Speak('{t}'); $s.Dispose()")
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True, capture_output=True)
    return destino


def foto_ejemplo(destino: str) -> str:
    """Foto real de dominio público (NASA, la astronauta Eileen Collins; incluida en scikit-image)."""
    from PIL import Image
    from skimage import data
    Image.fromarray(data.astronaut()).save(destino)
    return destino


def _mezclar_audio(ffmpeg: str, video: str, sonidos: list, dur: float, salida: str):
    if not sonidos:
        subprocess.run([ffmpeg, "-y", "-v", "error", "-i", video, "-f", "lavfi", "-t", str(dur), "-i",
                        "anullsrc=r=48000:cl=stereo", "-c:v", "copy", "-c:a", "aac", "-shortest", salida], check=True)
        return
    args = [ffmpeg, "-y", "-v", "error", "-i", video]
    filtros = []
    for i, s in enumerate(sonidos):
        args += ["-i", s["archivo"]]
        ms = int(round(float(s["t"]) * 1000))
        filtros.append(f"[{i + 1}:a]aresample=48000,aformat=channel_layouts=stereo,adelay={ms}|{ms},"
                       f"volume={float(s.get('volumen', 1)):.3f}[a{i}]")
    filtros.append("".join(f"[a{i}]" for i in range(len(sonidos))) +
                   f"amix=inputs={len(sonidos)}:normalize=0,apad,atrim=0:{dur:.3f}[aout]")
    args += ["-filter_complex", ";".join(filtros), "-map", "0:v", "-map", "[aout]", "-c:v", "copy", "-c:a", "aac",
             "-b:a", "192k", salida]
    subprocess.run(args, check=True)


def generar(salida: str = SALIDA, fps: int = 30, trabajadores: int = 3) -> dict:
    tmp = tempfile.mkdtemp(prefix="deveyes_caras_demo_")
    ffmpeg = render._ffmpeg()
    info = {}
    try:
        # 1) Leo y Nico con globos y blips
        r = componer(GUION, carpeta=os.path.join(tmp, "esc1"))
        esc1, dur1 = r["escena"], float(r["dur"])
        info["caras"] = agregar_caras(esc1, emociones={"M": [{"desde": 16.2, "hasta": 19, "emocion": "enamorado", "intensidad": 0.6}]})
        info["avisos"] = r["informe"].get("avisos")
        v1 = os.path.join(tmp, "esc1.mp4")
        render.renderizar(esc1, v1, fps=fps, dur=dur1, trabajadores=trabajadores)
        a1 = os.path.join(tmp, "esc1_a.mp4")
        _mezclar_audio(ffmpeg, v1, [s for s in r["sonidos"] if os.path.isfile(s["archivo"])], dur1, a1)
        # 2) foto real que habla con voz TTS
        foto = foto_ejemplo(os.path.join(tmp, "foto.png"))
        wav = tts_windows(TEXTO_FOTO, os.path.join(tmp, "voz.wav"))
        t0 = 0.6
        act = foto_que_habla(foto, audio=wav, inicio=t0, x=960, y=500, ancho=820,
                             emociones=[{"desde": 5.4, "hasta": None, "emocion": "feliz", "intensidad": 0.8}],
                             mirada=[{"t": 0, "x": 0, "y": 0}, {"t": 2.6, "x": 0.7, "y": 0.1}, {"t": 3.6, "x": 0, "y": 0}])
        info["visemas_foto"] = len(act["params"]["visemas"])
        dur2 = 7.5
        esc2 = {"formato": "deveyes/escena@1", "ancho": 1920, "alto": 1080, "semilla": 5, "fondo": "#1d2230",
                "actores": [act, {"id": "rotulo", "tipo": "texto", "x": 960, "y": 1000, "z": 5,
                                  "params": {"texto": "Foto real + voz TTS: boca sincronizada", "tamano": 46, "color": "#ffffff"}}]}
        v2 = os.path.join(tmp, "esc2.mp4")
        render.renderizar(esc2, v2, fps=fps, dur=dur2, trabajadores=trabajadores)
        a2 = os.path.join(tmp, "esc2_a.mp4")
        _mezclar_audio(ffmpeg, v2, [{"archivo": wav, "t": t0, "volumen": 1.0}], dur2, a2)
        # 3) unir
        lista = os.path.join(tmp, "lista.txt")
        with open(lista, "w", encoding="utf-8") as f:
            f.write(f"file '{a1}'\nfile '{a2}'\n")
        os.makedirs(os.path.dirname(salida), exist_ok=True)
        subprocess.run([ffmpeg, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lista, "-c:v", "libx264",
                        "-pix_fmt", "yuv420p", "-crf", "18", "-c:a", "aac", "-b:a", "192k", salida], check=True)
        info.update(archivo=salida, dur=dur1 + dur2)
        with open(os.path.join(os.path.dirname(salida), "demo_caras_w1.escenas.json"), "w", encoding="utf-8") as f:
            json.dump({"escena_mn": esc1, "escena_foto": esc2}, f, ensure_ascii=False)
        return info
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    print(json.dumps(generar(*(sys.argv[1:2] or [SALIDA])), ensure_ascii=False, indent=1))
