# Perfil de estilo del usuario (`videostudio/estilo`)

Un archivo por **perfil** que aprende solo el estilo de video de quien usa la app, para que la IA proponga en su
estilo y las plantillas sin IA partan de sus preferencias. Visible y editable en **Ajustes › Mi estilo**
(`app/static/estilo_panel.js`; también en `/plugins.html?tab=b3`).

## 1. Dónde vive

`<carpeta del perfil>\estilo.json`, con la carpeta de `videostudio.perfiles.carpeta_perfil()`; hoy el perfil
"principal": `%APPDATA%\DevEyesStudio\perfiles\principal\estilo.json`. Nunca se usa una ruta fija: cada perfil tiene
el suyo y al cambiar de perfil se usa el del perfil activo (docs/perfiles.md). Si había un
`estilo.json` en la raíz de `%APPDATA%\DevEyesStudio`, se mueve solo al perfil principal. Pruebas: `DEVEYES_ESTILO`
(ruta del archivo) o `DEVEYES_PERFILES_DIR` / `DEVEYES_PERFIL`. Exportable e importable (reemplazar o mezclar).

## 2. Qué guarda (`deveyes-estilo/1`)

```jsonc
{
  "formato": "deveyes-estilo/1", "aprendizaje": true, "creado": "…", "actualizado": "…",
  "eventos": {"plan_aceptado": 12, "edicion_manual": 40, …},
  "c": {   // contadores (se podan a los 150 más usados)
    "tipografias", "colores", "colores_acento", "estilos_texto", "posiciones", "anims_texto",
    "transiciones", "transiciones_evitadas", "efectos", "efectos_evitados", "looks", "luts", "musica",
    "cierres", "logos", "formatos", "frases", "palabras", "plugins", "plugins_creados", "descartes"
  },
  "num": { "tamano_texto", "dur_toma", "beats_por_toma", "dur_video", "dur_transicion", "bpm", "cortes_por_min" },  // {n, s, s2}
  "manual": { … preferencias fijadas a mano: mandan sobre lo aprendido … },
  "recientes": [{"ts", "evento", "resumen"}]   // últimos 30
}
```
Claves editables a mano (`estilo.MANUAL`): tipografia, color_texto, color_acento, tamano_texto, posicion_texto,
anim_texto, transicion, dur_transicion, dur_toma, efectos (lista), evitar (lista), lut, formato, duracion, musica,
cierre, logo, notas. Los tamaños de texto se normalizan a 1920 px de lado mayor.

## 3. Cómo se alimenta: `estilo.registrar(evento, datos)` (función pública; no lanza, devuelve False en pausa)

| Evento | datos | Quién debe llamarlo |
|---|---|---|
| `plan_aceptado` / `plan_final` | `{"plan": plan_crudo}` | pipeline al aceptar el plan final (y al exportar) |
| `edicion_manual` | `{"antes", "despues", "desc"}` (overlay, grupo, toma o plan) | editor (ya tiene esos datos para `chat.evento_edicion`) |
| `ajuste_ia` | `{"texto": pedido del usuario}` | chat al mandar un ajuste |
| `deshacer` / `descartado` | `{"tipo": "efecto"|"transicion"|…, "nombre"}` o `{"antes","despues"}` | editor (deshacer), chat (propuesta descartada) |
| `plugin_creado` / `plugin_aceptado` / `plugin_usado` / `plugin_descartado` | `{"id"|"ref", "tipo"}` | plugins (ya lo hace `plugins.ia`), editor al insertar un plugin |
| `render` / `exportar` | `{"ancho", "alto", "duracion"}` | pipeline/exportador |
| `musica_elegida` / `logo` / `cierre` | `{"nombre"}` | editor |
| `video_funciono` | `{"plan", "nombre", "nota"}` | Archivo › «Este video funcionó» (`POST /api/proyectos/{pid}/funciono`): aprende del plan con peso 3 |

Desde el navegador: `POST /api/estilo/registrar {evento, datos}` o `DEVEYES.estilo.registrar(evento, datos)`.
Lo que se quita en una edición o se deshace cuenta como **evitado** (y resta en las preferencias).
Un plan aceptado aporta: formato, duración, look/LUT, música y bpm, duración media de toma, beats por corte, cortes
por minuto, transiciones (y su duración), efectos, plugins, tipografía, colores, tamaños, posiciones y animaciones de
texto, cierres (overlays con estilo `cierre` o en los últimos 3 s) y logos (overlays de imagen y marca de agua).

## 4. Cómo se usa

```python
from videostudio import estilo
estilo.resumen()              # dict con las preferencias (top de cada cosa, medias, evitados; lo manual manda)
estilo.resumen_para_ia()      # texto < 400 tokens (≤ 1400 caracteres); "" si aún no hay datos
estilo.resumen_para_ia(corto=True)   # solo formato, textos, ritmo, transiciones, efectos y looks
estilo.defaults_plantilla()   # {tipografia, color_texto, color_acento, tamano_texto, posicion_texto, anim_texto,
                              #  dur_toma, beats_por_toma, transicion{tipo,dur}, efectos, lut, formato{ancho,alto,nombre},
                              #  duracion, musica, cierre, logo}  (con los defaults de la app si no hay datos)
estilo.editar({...}); estilo.olvidar("efectos", "vhs"); estilo.pausar(True); estilo.borrar()
estilo.exportar(ruta); estilo.importar(ruta, mezclar=False)
```

Ejemplo de `resumen_para_ia()`:
`Estilo del usuario (de 3 planes; úsalo salvo que pida otra cosa): formato 9:16 ~8 s; textos: titulo, colores
#FFFFFF/#FF3355, acento #FFD23F, ~156 px (ref. 1920), en barra_inferior, anim punch/slam; ritmo: toma media 1.25 s
(~2.5 beats por corte), 48 cortes/min; transiciones: zoom_blur, fade (~0.4 s); efectos: bounce, lut, grano; evita
vhs; look: vineta=True, neon_gamer; música: 8bit_level (~120 bpm); cierre típico: "SÍGUENOS"; logo: LOGO.`

### Contrato para el agente de chat/cerebro (NO se editó `chat\`)
- Al **crear** la sesión de Claude del proyecto (o al reanudarla si cambió), anteponer al primer mensaje / al prompt
  de sistema: `texto = estilo.resumen_para_ia()` si no está vacío (≈ 150-350 tokens). Reinyectarlo solo si cambió
  mucho (comparar `estilo.cargar()["actualizado"]` o un hash del texto) para no gastar tokens en cada turno.
- Llamar `estilo.registrar("ajuste_ia", {"texto": mensaje})` en cada pedido de ajuste y
  `estilo.registrar("plan_aceptado", {"plan": plan})` al aceptar el plan; `descartado` al descartar propuestas.
- `plugins.ia.crear` ya inyecta `resumen_para_ia(corto=True)`.

### Contrato para plantillas sin IA
Las plantillas (pipeline sin IA / "Plantilla rápida") deben tomar sus valores iniciales de
`estilo.defaults_plantilla()` (formato, duración, tipografía/colores/tamaño/posición de textos, transición y
efectos favoritos sin los evitados, LUT, música, cierre y logo).

### Contrato para la interfaz (agente de paridad)
`<script src="estilo_panel.js"></script>`; se registra solo con `DEVEYES.registrarPanel({id: "mi_estilo", …})` si
existe, o `DEVEYES.estilo.montar(contenedor)` dentro de Ajustes. Muestra lo que la IA recibe, preferencias editables,
pausar el aprendizaje, borrar todo, exportar/importar y "olvidar" datos sueltos.

## 5. API `/api/estilo`

| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/api/estilo` | `{aprendizaje, resumen, manual, contadores, eventos, recientes, para_ia, defaults, ruta, editables, semillas}` (`semillas` = las ya sembradas en este perfil) |
| GET | `/api/estilo/para_ia?corto=` | texto para la IA |
| GET | `/api/estilo/defaults` | valores para plantillas |
| POST | `/api/estilo/registrar` `{evento, datos}` | registra un evento |
| POST | `/api/estilo/manual` `{cambios}` | fija/borra preferencias |
| POST | `/api/estilo/olvidar` `{contador, clave}` | borra un dato aprendido |
| POST | `/api/estilo/pausar` `{pausado}` | pausa/reanuda el aprendizaje |
| POST | `/api/estilo/borrar` | borra todo lo aprendido |
| GET / POST | `/api/estilo/exportar` · `/api/estilo/importar?mezclar=` (multipart `archivo`) | respaldo / compartir |
| GET | `/api/estilo/semillas` | `{semillas: [{id, version, descripcion, claves}]}` (9-nov-2026, §6) |
| POST | `/api/estilo/sembrar` `{semilla="promos_epicas", perfil=null, forzar=false}` | siembra gustos de partida sin pisar nada; devuelve la vista + `sembrado` (400 si la semilla o el perfil no existen) |

Pruebas: `python -m unittest videostudio.estilo.tests.test_estilo` y `python -W ignore -m unittest videostudio.estilo.tests.test_semillas`.

## 6. Semillas de gustos (9-nov-2026)

Una **semilla** es un `deveyes-estilo/1` con solo `manual` (claves de `estilo.MANUAL`), `version` y `descripcion`, en
`videostudio/estilo/semillas/<id>.json`. Sirve para que un perfil nuevo arranque con los gustos generales del usuario sin
esperar a que la app los aprenda.

- **`promos_epicas`**: los gustos generales (G) que el usuario dejó claros haciendo nuestros videos de referencia, sin nada exclusivo
  de los videos de referencia: 9:16, ~15 s, texto grande (150 px) en el tercio inferior con `slam`, acento amarillo `#FFD23F`, tomas de
  ~1.2 s, `whip` de 0.25 s, efectos `crash_zoom`, `shake_impacto`, `bloom` y `speed_lines`; **NUNCA**: campanitas o
  fanfarria al final, latidos, negro o «PRESENTA» al inicio, voz robótica, huecos o saltos en la música, texto antes que
  la voz, agrandar el logo; notas: gancho urgente en el primer segundo con golpe de sonido, sin tiempos muertos, sonido en
  cada acción, música de principio a fin, voz natural con emoción, cierre con el logo, golpe corto y caída natural.
  `_explicacion` dice de qué regla (R1…R113 de la investigación) sale cada cosa. Cabe completa en `resumen_para_ia()`
  (`evitar` ≤ 160 caracteres y `notas` ≤ 200).

```python
from videostudio.estilo.perfil import sembrar, semillas, leer_semilla
sembrar()                          # perfil activo, semilla "promos_epicas"
sembrar("pruebas", "promos_epicas")    # otro perfil (ValueError si no existe)
# -> {"semilla", "perfil", "ya_sembrada": False, "aplicadas": {clave: valor}, "omitidas": {clave: "por qué"}}
```

Reglas de `sembrar(perfil_id=None, semilla="promos_epicas", forzar=False)`:
- **no pisa nada**: una clave que el perfil ya fijó a mano, o en la que ya aprendió algo de sus planes (formato,
  transiciones, efectos, tamaños, colores…), se queda como está y sale en `omitidas`;
- `evitar` se **une**: se agregan solo los que falten, después de los del usuario;
- **idempotente**: guarda `semillas.<id> = {version, fecha, claves}` en el `estilo.json`; si esa versión ya se sembró, no
  escribe nada (`ya_sembrada: True`). `forzar=True` la vuelve a pasar con las mismas reglas (sirve si el usuario borró
  algo de `evitar` y lo quiere de vuelta). `borrar()` olvida también las semillas;
- es **global por perfil** (afecta todos los proyectos de ese perfil), por eso **no se siembra sola**: la app la ofrece
  con un botón o el integrador llama al endpoint. Las pruebas usan `DEVEYES_ESTILO` / `DEVEYES_PERFILES_DIR` temporales.

`estilo.ruta(pid)`, `cargar(pid)` y `guardar(d, pid)` aceptan ahora el perfil (None = el activo; `DEVEYES_ESTILO` manda).
Arreglo del mismo día: una `musica` fijada a mano como texto (así la guarda el panel) salía letra por letra en
`resumen_para_ia()` («é, p, i, c, a»); ahora se trata como lista.
