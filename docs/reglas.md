# Reglas automáticas «cada vez que… haz…» (`videostudio/reglas`) — 5-oct-2026

El usuario le dice a la IA (o escribe en el panel) cosas como «cada vez que diga TV pon un *ding* y el logo», «cuando
se ría pon risas», «cuando diga una cifra muéstrala en grande», «corta las muletillas», «en cada clic haz zoom».
La IA lo convierte en una **regla**; la app busca todas las coincidencias en el análisis (`analysis/eventos.py`), las
lleva a la línea de tiempo de salida con el mapeo de tomas y pone en el plan lo que dice la regla. Cada coincidencia
se puede aprobar o descartar, y todo se re-aplica solo si cambia la edición.

## 1. Formato (`<proyecto>/reglas.json`, `deveyes-reglas/1`)

```jsonc
{"id": "r1", "nombre": "Ding con TV", "texto": "cada vez que diga TV pon un ding", "activa": true,
 "disparador": {"tipo": "palabra", "valor": "TV", "variantes": ["te ve"], "valor_en": null, "medio": null,
                "umbral": 0.85, "conf_min": 0, "patron": null},
 "acciones": [{"tipo": "sfx", "sonido": "ding", "volumen": 0.8}, {"tipo": "sticker", "imagen": "logo"}],
 "min_sep": 1.5, "desfase": 0.0, "duracion": 1.0, "max": null, "revisar": false, "origen": "chat|panel|plantilla",
 "coincidencias": [{"id": "c1a2b3c4d", "medio": "A", "tipo": "palabra", "t0": 5.0, "t1": 5.4, "valor": "TV",
                    "conf": 1, "estado": "aprobada|pendiente|descartada", "salida": [[12.3, 12.7]],
                    "en_edicion": true, "x": 0.3, "y": 0.6, "ajuste": {"desfase": 0.2, "duracion": 2}}],
 "faltan": ["voz"], "error": null}
```

- **Disparadores** (`analysis.eventos.TIPOS`): `palabra`, `frase` (dicha; varias palabras, sin acentos, difuso),
  `muletilla`, `silencio`, `ocr` (texto en pantalla), `escena` (etiqueta del mapa: «combo», «nivel completado»),
  `corte`, `aplausos`, `golpe`, `pico`, `persona` (cara), `beat`, `downbeat`, **nuevos**: `gesto` (levantar la mano,
  aplaudir, saltar, señalar; RTMPose), `cursor`, `clic` (tutoriales), `risa` («jaja» en la voz + tramos de risa +
  CLIP), `objeto` (cualquier cosa descrita con texto; `valor_en` en inglés para CLIP). `patron` = regex sobre cada
  palabra (cifras: `^\d+([.,]\d+)?%?$`).
- **Acciones**: `sfx` (`sonido`: boom|golpe|hit|riser|whoosh del motor, o ding|salto|moneda|powerup|corazon|victoria|
  palmada|sello|glitch|puf… sintetizados con `animacion/sonidos.py`, o `archivo`), `efecto` (`efecto` o `preset` del
  catálogo o un plugin, `params`), `flash`, `texto` (`texto` con `{valor}` = lo detectado, `pos`, `anim`, `estilo`,
  `tamano`, `color`), `sticker` (`imagen`: logo|alias|ruta, o `emoji`), `escena` (`guion` de escena compuesta),
  `cortar`, `acelerar` (`factor`), `camara` (crash_zoom por defecto; en un clic, `zoom_punto` al x/y del clic),
  `marcador`, `musica` (aún sin soporte del motor: queda como nota).
- `min_sep` evita repeticiones (s entre disparos), `desfase` mueve antes (-) o después (+), `duracion` es lo que dura
  lo que se pone. `revisar: true` = las coincidencias nacen «pendiente» (si no, «aprobada»).

Lo que la regla pone en el plan lleva `"_regla": "r1:c1a2b3c4d"`; las tomas partidas por `cortar`/`acelerar`,
`"_regla_corte"`. Re-aplicar quita todo lo `_regla` y lo vuelve a poner con la edición actual (cortes primero, luego
el resto con el mapeo ya cortado).

## 2. API Python

```python
from videostudio import reglas
reglas.crear(proy, regla, origen="panel")            # normaliza, calcula coincidencias -> regla con n, n_aprobadas…
reglas.listar(proy); reglas.obtener(proy, "r1"); reglas.actualizar(proy, "r1", {"activa": False}); reglas.borrar(proy, "r1")
reglas.decidir(proy, "r1", cid, "descartada", ajuste={"desfase": 0.3}); reglas.decidir_todas(proy, "r1", "aprobada")
reglas.recalcular(proy)                               # tras agregar material o re-analizar
reglas.vista_previa(proy) -> (plan, resumen)          # sin guardar
reglas.aplicar(proy) -> {cambio, version, resumen, errores, avisos}   # versión nueva «reglas» (valida con el motor)
reglas.aplicar_a(plan, proy) -> (plan, resumen)       # PURA: para el pipeline antes de validar un plan nuevo
reglas.pendiente_reaplicar(proy); reglas.reaplicar(proy); reglas.quitar_todo(proy)
reglas.guardar_plantilla(proy, "r1", "Ding TV"); reglas.plantillas(); reglas.usar_plantilla(proy, "p1")
reglas.desde_texto("cuando se ría pon risas", proy)   # IA (tarea «reglas» de brain.proveedores) -> regla sin guardar
```

Plantillas: `<carpeta del perfil>/reglas_plantillas.json` (sin coincidencias ni medio).

## 3. Endpoints (`videostudio/chat/api.py`, montados en `server.py`)

| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/api/proyectos/{id}/reglas` | `{reglas: [...con n, n_aprobadas, n_pendientes, n_fuera], disparadores, acciones, aplicado, trabajando}` |
| POST | `/api/proyectos/{id}/reglas` | `{regla}` (JSON) o `{texto}` (lenguaje natural, la IA la convierte) → regla |
| PATCH / DELETE | `/api/proyectos/{id}/reglas/{rid}` | cambiar (nombre, activa, disparador, acciones, min_sep, desfase, duracion, max, revisar) / borrar |
| POST | `/api/proyectos/{id}/reglas/{rid}/coincidencias/{cid}` | `{estado: aprobada\|pendiente\|descartada, ajuste?: {desfase, duracion}}` |
| POST | `/api/proyectos/{id}/reglas/{rid}/todas` | `{estado}` para todas |
| POST | `/api/proyectos/{id}/reglas/recalcular` | recalcula todas |
| GET | `/api/proyectos/{id}/reglas/vista_previa` | `{plan, resumen}` sin guardar |
| POST | `/api/proyectos/{id}/reglas/aplicar` | versión nueva + vista previa (`tarea: "preview"`); 409 si hay tarea |
| POST | `/api/proyectos/{id}/reglas/quitar_todo` | quita del plan lo de reglas |
| POST | `/api/proyectos/{id}/reglas/{rid}/preparar` | corre en segundo plano las etapas que faltan (`faltan`: voz, pose, cursor…) |
| POST | `/api/proyectos/{id}/reglas/{rid}/plantilla` | `{nombre}` → plantilla |
| GET / DELETE | `/api/reglas/plantillas` · `/api/reglas/plantillas/{plid}` | listar / borrar |
| POST | `/api/proyectos/{id}/reglas/plantillas/{plid}` | crear una regla desde la plantilla |

## 4. Contrato del panel «Reglas» (para el agente del editor)

- Montar como pestaña con `DEVEYES.registrarPanel(...)` y registrar **`DEVEYES.abrirReglas(pid, rid)`**: el chat la llama
  (botón «Ver en Reglas» y chip) y además emite `window` `deveyes:abrir-reglas` `{pid, regla}`.
- Lista de reglas: interruptor `activa`, nombre, resumen («12 momentos · 3 pendientes · 2 fuera de la edición»),
  `faltan` → botón «Revisar mis videos» (`/preparar`; mientras, `trabajando` trae el texto), `error` en rojo.
- Detalle: disparador y acciones editables (PATCH), `min_sep`, `desfase`, `duracion`; lista de coincidencias con
  `valor`, tiempo de salida (`salida[0][0]`) y botones aprobar / descartar / ajustar desfase y duración de esa sola.
  Clic = mover el cabezal a `salida[0][0]`.
- **Marcadores en la línea de tiempo**: uno por coincidencia con `salida` (color por estado; descartadas atenuadas).
  `en_edicion: false` = el momento existe en la fuente pero no en la edición actual (mostrar en gris en la lista).
- Botones: «Aplicar» (`/aplicar` → luego `deveyes:plan-cambiado`), «Quitar todo», «Guardar como plantilla»,
  «Nueva regla» (texto libre → POST `{texto}`), «Desde plantilla».
- Re-aplicar: cuando el editor guarda una edición a mano, llamar `/aplicar` si `GET /reglas` trae reglas activas (o
  dejar que el pipeline use `reglas.aplicar_a` antes de validar; ver §5). Desde el chat ya se re-aplican solas tras
  `generar`/`ajustar` (`chat.api.despues_de_sincronizar`).

## 5. Para el pipeline (agente del motor)

`reglas.aplicar_a(plan, proy)` es pura (no guarda): si el pipeline la llama en `generar`/`ajustar`/guardar del
editor ANTES de validar, las reglas siguen la edición sin la versión extra «reglas» ni otra vista previa. Hasta que
eso exista, el chat re-aplica después de cada tarea y lanza la vista previa.

## 6. Pruebas

`python -m unittest videostudio.reglas.tests.test_reglas` (6 pruebas, ~5 s, sin IA ni video): palabra con variantes +
ding sintetizado + logo, descartar y re-aplicar sin duplicar, cifras con `{valor}` y desfase, cortar muletillas
(parte la toma una sola vez), gesto/clic (zoom al punto)/risa/downbeat, plantillas, validación y `desde_texto`.
Chat: `videostudio.chat.tests.test_acciones` (regla desde el chat, quitarla, re-aplicar tras un ajuste).
