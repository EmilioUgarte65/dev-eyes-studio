## Contrato: pieza (motor pieza, `pieza.json`, cero código)

```json
{"elementos": [{"ref": "de.texto_slam@1.0.0", "plano": "detras_persona", "desfase": 0.0, "dur": 2.2,
                "zona": "arriba", "params": {"texto": "$texto"}}],
 "luz": [{"efecto": "flash", "fuerza": 3, "dur": 0.1, "desfase": 0.0}],
 "sonidos": [{"sonido": "de.sfx_golpe@1.0.0", "desfase": 0.0, "gan_db": -3, "tipo": "golpe"}],
 "expone": ["texto"]}
```
- `elementos`: refs CON versión de elementos instalados (grafico, fondo, efecto, filtro_py); sin piezas dentro de
  piezas. `desfase` -2..10 s respecto al ancla del ítem; `dur` 0.04-30 s; `plano`, `zona`, `escala`, `opacidad`,
  `modo` opcionales.
- `luz`: efectos flash | leak | flare | rgb | pulso | quemado | vineta | rayos | bloom, `fuerza` 1-3, `dur`.
- `sonidos`: ref de un sonido instalado (`de.sfx_golpe@1.0.0`) o `musica_original:<sfx>`; cada uno en el cuadro de
  su golpe.
- `expone`: parámetros de la pieza (declarados en `manifest.parametros`) que se pasan a sus partes con "$<id>".
- `manifest.requiere` lo llena la app con las refs usadas.
- Cuando el plan usa la pieza (`graficos`: {"elemento": "usr.x@1.0.0", "cue": "c_gancho", "params": {...}}), la
  app la expande en sus ítems, eventos de luz y de sonido.
