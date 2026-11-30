# Crítico interno: el video se revisa solo antes de enseñarlo

Actualizado el 9-nov-2026. Código: `videostudio/critico/` (`__init__.py` API y vueltas, `chequeos.py`, `medir.py`,
`contexto.py`, `parches.py`, `hojas.py`, `visual.py`, `rubrica.py`, `rubricas/*.json`). Prompts:
`videostudio/brain/prompts/critico.md` y `critico_taller.md`. Pruebas:
`python -W ignore -m unittest videostudio.critico.tests.test_critico` (25 pruebas, ~45 s, sin red y sin tokens).

## 1. Para qué sirve

El usuario quiere cada video «a calidad final desde la primera»: que nunca tenga que pedir «hazlo más vistoso». Antes
de enseñarle nada, Dev-eyes Studio hace lo que hacía el orquestador a mano con nuestros videos de referencia:

1. renderiza una **vista previa**;
2. arma una **hoja de contacto** y **tiras** de 5 cuadros alrededor de cada momento clave;
3. corre **chequeos medibles** (sin IA);
4. pide una **crítica visual** a Claude con una sola imagen (la «lámina»: referencias aprobadas + hoja + momentos),
   las reglas G del usuario y una rúbrica;
5. convierte lo que encontró en **parches** (JSON Patch) al plan, los **valida** con el motor y guarda el plan nuevo
   como versión «crítico ronda N» (se puede deshacer);
6. vuelve a renderizar la vista previa, hasta **2 vueltas** (o lo que diga `plan.critico.vueltas`).

Se entrega cuando no queda nada **grave** y el puntaje llega al **umbral** (8.0 por defecto).

## 2. Chequeos medibles

Gravedad: **grave** = no se entrega así (obliga a otra vuelta); **media** = baja el puntaje (1 punto); **leve** =
dato para la crítica (0.3). Grave resta 2.5. Puntaje medible = 10 − penalizaciones.

| id | gravedad | cuándo salta | arreglo automático |
|---|---|---|---|
| `texto_sobre_cara` | grave (texto, logo) / media (gráfico) | una caja de texto/logo/gráfico (delante) tapa ≥ 20 % de una cara en ≥ 2 muestras (3 por s) | overlay a la primera posición que no choca (tercio inferior, abajo, barra inferior, tercio superior, arriba…); gráfico a zona «abajo/arriba» + `evitar_caras` |
| `cortado_borde` | grave (fuera del cuadro) / media (fuera del área segura de `engine/formatos.py`) | caja de texto o logo | — (la crítica visual propone) |
| `portada` | grave (negra) / grave o media (vacía) / media (sin gancho) | cuadro 0 negro o de un solo color (`qa.analizar_portada`), o sin título/gráfico en el cuadro 0 en videos cortos | junto con `negro_inicial` |
| `negro_inicial` | grave | luma media < 20 en los primeros cuadros | `fundido_entrada = 0`, el título de gancho sin animación de entrada, y se quita una toma negra inicial (moviendo todos los tiempos) |
| `huecos` | media | > 0.7 s sin voz y sin cambio visual (fuera de la firma final de 2 s). Voz = línea de F o locuciones del plan; si no se sabe dónde hay voz, solo cuenta con el audio en silencio | — |
| `logo_agrandado` | grave (logo) / media (imagen) | se muestra a más de 1.05 × su ancho nativo | `ancho` = nativo (y `escala` 1) |
| `campanitas_final` | grave | sonido con nombre de campanita, ding, chime, fanfarria, victoria, latido, gong… en los últimos 3 s (sfx del plan, `sonido` de gráficos, eventos del Taller y de audio_pro). El «check»/arpegio seco del cierre SÍ está permitido (R62) | se quitan esos sfx; gráfico con `sonido: false`; audio_pro con `prohibidos_al_final` |
| `duracion` | grave (corto: > pedido + 0.2 s; largo: > 1.5×) / media (> 1.25×) / leve (mucho más corto) | pedido = `plan.critico.duracion_objetivo` > cuestionario `duracion_s` > tipo (teaser 15 s). La entrevista no se juzga (R2) | recorta del final de las tomas del medio (las que no tienen voz primero), luego de la primera (≥ 1 s) y la última (≥ 1.5 s), y mueve overlays, sfx, flashes, cues, luz, voz y `proyecto.duracion` |
| `voz_sobre_resto` | grave (p05 < +10 dB) / leve (mínimo < +10 dB) | informe de `audio_pro.verificar` (`ia/revision/audio_pro.json` o `extra["audio_pro"]`) | `audio_pro.voz_sobre_resto_db` + 2 dB |
| `lufs_tp` | leve en vista previa (el final se corrige solo) / media o grave en el final | `engine/qa.py`: volumen, pico, recorte, mudo (media: nunca se entrega mudo, R56) | — |
| `formato` | grave (solo final) | errores de entrega de `qa.revisar` (códec, yuvj420p, medidas impares) | — |
| `firma_final` | media | el final no se queda quieto ~1 s (no aplica a entrevista/tutorial) | — |
| `parpadeo` | leve / media (≥ 6 cambios en ≥ 1 s) | la luma sube y baja de golpe (≥ 10 de 255) 4 veces seguidas en 0.5 s, fuera de flashes y pulsos del plan | — |
| `texto_ilegible` | media (tamaño) / leve (tiempo) | texto < 3.5 % del lado corto, o en pantalla menos de 0.35 s + 0.12 s por palabra | `tamano` al mínimo legible |
| `plano` | media (índice < 4.5) / leve (< 6.0) | ver §3 | tomas clásicas con zoom casi quieto → acercamiento 1.0→1.18 (alternando entrar/salir) |

Las **cajas** de textos y logos salen, en este orden, de `ia/revision/cajas.json` (`deveyes-cajas/1`, si el compositor
la escribe), de los overlays clásicos con las posiciones reales del motor (`engine.plan.cargar_plan`) y de `graficos`
por su `zona` (aproximadas). Las **caras** salen de `extra["caras"]`, de `ia/revision/caras.json` o de YuNet sobre la
vista previa (3 muestras por segundo, solo donde hay cajas; la cara más cercana en ±0.6 s, así un texto que la tapa
no la «esconde»).

## 3. Métrica «plano»

El teaser de Excalidraw de la ronda 1 estaba técnicamente bien pero se sentía plano. Contar efectos en el plan no
sirve (tenía 18 textos y 13 sonidos): se mide **lo que se ve**. De la vista previa, 10 cuadros por segundo a 128 px:

- **cámara**: flujo óptico (Farnebäck) ajustado a traslación + zoom + giro; fracción del tiempo con movimiento
  > 0.35 px por cuadro (sin contar los cortes);
- **movimiento local**: el flujo que la cámara no explica (personas, objetos, gráficos que se mueven);
- **eventos por segundo**: picos de cambio entre cuadros (cortes, golpes, títulos que entran, flashes);
- **variedad**: cuánto cambia la imagen en 1 s.

Índice 0-10 = 3·cámara(tope 80 %) + 2.5·local(tope 1.5) + 2·eventos(tope 0.8/s) + 2.5·variedad(tope 12). Los
últimos 2 s (firma del logo, quieta a propósito) no cuentan. Calibrado el 9-nov-2026 con piezas reales:

| video | índice | |
|---|---|---|
| tráiler v6 vertical | 9.8 | aprobado |
| persecución v3 | 9.7 | referencia de calidad |
| «El manejo de tu cartera» | 9.2 | aprobado |
| teaser ropa v3 | 8.7 | referencia de calidad |
| entrevista v2.1 | 7.1 | la versión producida |
| entrevista v1 | 5.6 | «prodúcelo mucho mucho más» → **poco movido** (leve) |
| teaser Excalidraw (ronda 1) | 4.1 | **plano** (media) |
| teaser-01 v3 (monitos) | 1.9 | **plano**: gustó por simple, pero las reglas posteriores piden movimiento (R4, R6, R65) |

## 4. Crítica visual (Claude)

- **Lámina** (`ronda_N/critica.jpg`, 600 px de ancho, ~850 tokens de imagen): fila REFERENCIA con
  `docs/aprendizajes/referencias/*.png`, hoja de 12 cuadros del video y 2 momentos clave (5 cuadros, ±0.4 s).
- **Prompt** `brain/prompts/critico.md`: 16 reglas G que se ven en la imagen (sacadas de
  `docs/aprendizajes/feedback-usuario.md` sin las citas), la rúbrica `rubricas/video.json` (gancho, energía,
  cámara, luz y color, texto, composición, marca y cierre, nivel de las referencias), los chequeos que ya
  fallaron (para no repetirlos) y un resumen del plan con rutas JSON Pointer y la energía medida. Sin plan (un MP4
  de fuera) lo dice, para que no invente «no hay efectos».
- **Respuesta**: `{criterios: {id: 0-10}, problemas: [{t, tipo, gravedad, sugerencia, parche}], resumen}`. El
  puntaje visual es la suma ponderada; el puntaje final = 0.5 · medible + 0.5 · visual, con tope 6.5 si hay algo grave.
- **Tokens**: la imagen va DENTRO del mensaje (`claude -p --input-format stream-json`, un turno y sin herramientas).
  Medido: **4,284 tokens** (plan malo) y **3,940-4,097** (tráiler) por vuelta. Con la herramienta Read eran 11,610 (Read
  agrega ~2.9k de definición y un segundo turno que relee todo). Si el CLI no acepta stream-json, o en Ajustes se
  eligió otro proveedor para la tarea «critico», se usa la vía clásica (`brain.planificador._llamar` con Read).
- **Sin tokens en pruebas**: sin `llamar=`, la crítica real solo corre fuera de `python -m unittest` (o con
  `DEVEYES_PRUEBAS_PESADAS=1`). `DEVEYES_CRITICO_IA=0` la apaga siempre. Variables: `DEVEYES_MODELO_CRITICO`,
  `DEVEYES_ESFUERZO_CRITICO` (por defecto `low`), `DEVEYES_CRITICO_IMAGEN_EN_LINEA=0` (forzar la vía con Read).
- **Graves de la IA**: un problema «grave» de la crítica visual obliga a otra vuelta solo si es **accionable** (trae
  un parche que pasó el filtro) o lo **confirma** un chequeo medible que falló en el mismo tramo (±0.5 s). Si no,
  queda en `opiniones_graves`: baja el puntaje por la rúbrica, pero no detiene un video bueno. Medido en el tráiler
  v6: la IA vio «cuadro casi blanco a 54 s» (un flash atrapado en la hoja: opinión) y «cierre sin logo» (confirmado
  por `firma_final`): 1 grave.

## 5. Parches

- **Deterministas** (tabla del §2) y **de la IA** (`parche` de cada problema). Los de la IA solo pueden tocar
  overlays, graficos, cues, luz, cuadro, efectos, sfx, flashes, transiciones, `fundido_entrada/salida`, look y, en
  las tomas, zoom/pan/efectos/cuadro/shake/keyframes; **nunca** fuentes, voz ni música (cuestan dinero o cambian el
  contenido), ni borrar elementos de una lista (movería los índices de los demás arreglos).
- **Orden**: primero los que no mueven tiempos ni índices, luego los de la IA, luego quitar sonidos y al final el
  que mueve tiempos (quitar la toma negra o recortar duración), calculado sobre el plan ya simulado.
- **Validación**: cada grupo se aplica con `brain.planificador.aplicar_patch` y se valida con
  `pipeline.integracion.validar_con_motor`; el grupo que no aplica o rompe el plan se descarta y se anota
  (`rechazados`). Si en una vuelta no queda ningún arreglo válido, el crítico se detiene y entrega con sus notas.

## 6. Informe `deveyes-critica/1`

`<proyecto>/ia/revision/ronda_<n>/informe.json` + `hoja.jpg`, `tira_<momento>.jpg` (hasta 4) y `critica.jpg`:

```json
{"formato": "deveyes-critica/1", "ronda": 1, "salida": "…/salidas/preview.mp4", "puntaje": 6.5, "puntaje_medible": 8.0,
 "chequeos": [{"id": "texto_sobre_cara", "ok": false, "t": [1.55, 6.45], "gravedad": "grave",
               "detalle": "el texto «¿YA VISTE LO NUEVO?» tapa la cara de 1.6 a 6.5 s (/overlays/0)", "datos": {…}}],
 "visual": {"modelo": "claude-sonnet-5-5", "tokens": {"total": 4284, "efectivos": 4284, …}, "puntaje": 3.7,
            "criterios": {"gancho": 3, …}, "problemas": [{"t": [0, 1.5], "tipo": "cuadro 0 sin gancho",
            "gravedad": "grave", "sugerencia": "…", "parche": [{"op": "replace", "path": "/overlays/0/t_in", "value": 0}]}]},
 "parches": [{"op": "replace", "path": "/proyecto/fundido_entrada", "value": 0}, …],
 "grupos_parches": [{"chequeo": "negro_inicial", "motivo": "…", "ops": […]}],
 "decision": "otra_vuelta", "graves": ["…"], "medidas": {"energia": {…}, "duracion": 18.0, …}, "tiempo_s": 26.7}
```

`decision`: `entregar` (sin graves y puntaje ≥ umbral) u `otra_vuelta`.

## 7. Rúbrica del Taller (`revisar_elemento`)

Paso 4 del ciclo del Taller (contrato §4.3). `rubricas/taller.json`:

- **medidos** (de `taller.probar`): zonas (`sobre_caras_pct`, `fuera_zona_segura_pct`), estabilidad (`parpadeo_reposo`),
  limpieza (`recorte_extra_pct`/`recorte_pct`, `alfa_sucio_pct`, `halo_pct`; `nan_pct` > 0 = grave) y costo (`ms_cuadro_p95`; bien ≤ 20 ms, mal
  ≥ 120 ms a 1080x1920). Cada uno 10 en «bien», 0 en «mal», lineal en medio.
- **visuales** (Claude mira la tira con `critico_taller.md`): legibilidad, ritmo (anticipación, overshoot, ease),
  nitidez sin aliasing ni halo, marca, nivel de las referencias. El pedido del cerebro viaja como **dato** (≤ 800
  caracteres, sin URLs ni bloques de código).
- `decision`: **promover** con puntaje ≥ 7.5 y sin graves; **rechazar** con puntaje < 4; si no, **iterar**.
  Sin IA (pruebas), se puntúa solo con lo medido y `visual` dice `omitido`.

## 8. API

```python
from videostudio import critico
critico.validar(spec, donde="plan.critico") -> list[str]
critico.revisar(carpeta_proyecto, salida_mp4, *, plan_raw, ronda=1, visual=True, llamar=None, extra=None) -> dict
critico.vueltas(proy, rep, *, max_vueltas=2, umbral=8.0, llamar=None, renderizar=None, visual=None, extra=None) -> dict
critico.revisar_elemento(carpeta, prueba, *, llamar=None) -> dict
critico.resumen_texto(informe) -> str            # 3-6 líneas para el chat
```

- `llamar(prompt, adjuntos, schema, **kw)` devuelve lo mismo que `brain.cli_claude.ejecutar_claude` o el JSON.
- `extra` (opcional): `caras`, `cajas`, `audio_pro`, `cuestionario`, `tipo`, `duracion_objetivo`, `preview`,
  `umbral`, `detector_caras`, `validar` (función de validación para pruebas).
- `vueltas` → `{vueltas, rondas: [{ronda, puntaje, graves, decision, informe, aceptados, rechazados, tokens}],
  puntaje, decision, graves, tokens: {total, efectivos, por_vuelta}, informe, resumen}`. Registra el paso
  «critico» y cada llamada en el `Reporte`.

Clave del plan `critico` (opcional): `{"vueltas": 0-4, "umbral": 0-10, "visual": true, "duracion_objetivo": 15,
"tipo": "teaser"}`.

## 9. Medidas de aceptación (9-nov-2026)

- **Plan malo a propósito** (cabeza parlante local 720x1280: texto sobre la cara, logo de 150 px mostrado a 547,
  campanita a 16.6 s, fundido desde negro, 18 s con 15 pedidos): detecta **5/5 con su tiempo** (más «el logo tapa la
  cara», también real). Ronda 1: 7 graves, puntaje 0 → 6 arreglos → ronda 2: **0 graves**, 8.0, **en 1 vuelta**.
- **Tráiler v6 vertical**: 0 graves medibles (sí avisa −15.5 LUFS y final sin firma, ambos reales).
- **Teaser Excalidraw**: **plano** (índice 4.1) y 4 huecos sin voz ni cambio.
- **Tokens**: 3.9-4.3k por vuelta.
- Tiempo de una revisión sin IA: ~25 s para 18 s de vista previa 360x640 en la máquina cargada; ~85 s para el
  tráiler 1080x1920 de 74 s.

## 10. Límites

- Las cajas de `graficos` sin `cajas.json` del compositor son aproximadas (por zona); `zona: "auto"` y los textos
  con `evitar_caras` no se juzgan contra las caras (los coloca el compositor).
- La campanita se detecta por el **nombre** del sonido, no escuchando: un sonido mal nombrado se escapa.
- `huecos` necesita saber dónde hay voz (línea de F o locuciones); sin eso solo detecta silencio + imagen quieta.
- La crítica visual opina (puede equivocarse); por eso sus parches pasan por la misma validación y lo grave medido
  manda. Sus problemas graves sin parche no bloquean para siempre: si no hay arreglo válido, se entrega con notas.
- El arreglo de duración recorta el final de las tomas; con `edicion` (F) sin `timeline` no recorta.
