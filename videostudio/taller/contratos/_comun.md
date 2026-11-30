## Reglas comunes (todos los tipos)

- Escribe SOLO en esta carpeta: `manifest.json` + el archivo de código del tipo + archivos propios planos (sin
  subcarpetas; .svg .png .jpg .webp .ttf .otf .woff2 .glb .json). No edites pedido.json, contrato.md, informe*.json,
  tira*.jpg ni ejemplos/ (son de la app).
- `manifest.json` (defx/2): `formato` "defx/2", `id` "usr.<id del pedido>", `version` "1.0.0", `nombre`,
  `categoria`, `tipo`, `motor`, `descripcion` (una frase: qué hace y cuándo usarlo), `parametros`, y según el tipo
  `plano`, `zonas` {respeta_caras, respeta_texto}, `eventos_sonido` [{en: golpe|aparece|t|evento, t?, sonido,
  gan_db?}], `duracion_sugerida`, `ejemplos` [{params, desc}] (la prueba usa el primero).
- Parámetros: `{"id", "nombre", "tipo", "defecto", "min"?, "max"?, "opciones"?}`. Tipos: num, int, bool, color
  (#RRGGBB), enum, vec2/3/4 (solo GLSL), texto (≤ 200), lista (≤ 50 números), lista_texto (≤ 20 × 80), imagen
  (alias de una fuente del plan, solo lectura), trozos (reservado: el karaoke, lo llena la app). Ids reservados:
  desde, hasta, t, al_beat, cada, efecto, preset, tipo, dur, id y las claves de un ítem de graficos.
- Los textos que muestra el video son PARÁMETROS de dato, nunca código ni HTML.
- Determinismo: función pura de (t, params, semilla). Nada de reloj real, azar sin semilla ni estado entre cuadros.
- La app valida (estático), prueba (tira de 4 referencias × golpes, 1080×1920, 30 fps) y critica. Entra a la
  biblioteca con puntaje ≥ 7.5 y sin problemas graves. Graves: NaN, no hace nada, vacío, parpadeo en reposo > 25/255,
  tapa caras (> 35 %), > 20 % fuera del área segura, no determinista, costo > 4 × el presupuesto.
- Medidas del informe: ms_cuadro_p50/p95 (y ms_extra_vs_identidad en GLSL), parpadeo (entrada fija y sin golpe),
  respuesta_golpe, cambio_vs_entrada, recorte_pct (píxeles quemados de más), nan_pct, cambio_en_cara;
  gráficos: alfa_max, fuera_zona_segura_pct, sobre_caras_pct, halo (< 0.6 = bordes oscuros); transiciones:
  inicio_vs_A, fin_vs_B; sonidos: dur, pico_dbfs, rms_dbfs.
