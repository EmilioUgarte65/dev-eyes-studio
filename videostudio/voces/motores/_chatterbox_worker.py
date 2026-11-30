# -*- coding: utf-8 -*-
"""Se ejecuta con el Python del entorno de Chatterbox (no con el de la app). Lee un JSON por stdin y escribe un WAV."""
import json
import sys


def main():
    p = json.loads(sys.stdin.read())
    import torch
    import torchaudio
    from chatterbox.mtl_tts import ChatterboxMultilingualTTS
    dev = p.get("dispositivo", "auto")
    if dev == "auto":
        dev = "cuda" if torch.cuda.is_available() and torch.cuda.get_device_properties(0).total_memory > 6.5e9 else "cpu"
    m = ChatterboxMultilingualTTS.from_pretrained(device=dev)
    kw = {"language_id": p.get("idioma", "es"), "exaggeration": p["exaggeration"], "cfg_weight": p["cfg_weight"]}
    if p.get("muestra"):
        kw["audio_prompt_path"] = p["muestra"]
    wav = m.generate(p["texto"], **kw)
    torchaudio.save(p["salida"], wav, m.sr)
    print(json.dumps({"ok": True, "sr": m.sr, "dispositivo": dev}))


if __name__ == "__main__":
    main()
