## Contrato: sonido (motor audio, `receta.json`, cero código)

```json
{"motor": "musica_original", "sfx": "whoosh", "params": {"dur": 0.45}, "semilla": 3}
{"motor": "musica_original", "capas": [
   {"sfx": "clic_ui", "t": 0.0, "gan_db": -4},
   {"sfx": "cristal", "t": 0.03, "params": {"granos": 30}},
   {"sfx": "golpe", "t": 0.03, "gan_db": -6}],
 "ancla": 0.03, "dur_max": 1.2}
```
- SFX disponibles (musica_original): whoosh, swish, golpe, impacto, boom, riser, caida, platillo_reves, pop,
  clic_ui, notificacion, exito, check, glitch, cristal, confeti (y alias: soplo, zum, hit, click, vidrio...). Cada uno
  acepta sus propios `params` (p. ej. whoosh: dur, f0, f1, sube; golpe: dur, f; cristal: dur, granos).
- Capas: 1-8, cada una con `t` (o `desfase`) 0-3 s, `gan_db` -40..6, `pan` -1..1. `ancla` = segundo del archivo que
  cae en el evento visual (por defecto el de la primera capa). `dur_max` recorta. Pico final −1 dBFS.
- Voz: `{"motor": "voz", "texto": "...", "voz": "<id>"}` (cuesta dinero: solo si el pedido viene del usuario).
- Nunca campanitas, ding de victoria, fanfarrias ni latidos (reglas del usuario). Golpe corto y caída natural.
- `manifest.json`: tipo "sonido", motor "audio", sin `plano`.
