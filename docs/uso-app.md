# Dev-eyes Studio: uso de la app (interfaz, Ajustes, chat con la IA y pipeline)

**Fecha:** 30-sep-2026 · **Paquetes:** `videostudio/app` (marco de la app), `videostudio/ajustes` (configuración,
dependencias, asistente de Claude Code), `videostudio/chat` (chat con la IA), `videostudio/pipeline` y el motor.

## Primeros pasos (para quien no es técnico)

**Abrir la app.** Entra a la carpeta `Dev-eyes Studio` y haz doble clic en **`iniciar.bat`**. Se abre una ventana
negra (déjala abierta: es el motor de la app) y, en unos segundos, el navegador con la pantalla de **Inicio**. Para
cerrar la app, cierra esa ventana negra.

**Hacer un video nuevo.**
1. En Inicio, pulsa **«Crear con IA»** o **«Nuevo proyecto»** (o Ctrl+N).
2. Escribe el **nombre del proyecto** (ya viene uno propuesto) y elige el camino:
   - **Crear con IA** (o Enter): se abre el chat.
   - **Proyecto en blanco**: entras directo al editor vacío para importar tus videos y editar a mano.
3. Con IA, arrastra a la ventana tus videos (y, si tienes, la música y el logo en PNG). También puedes pulsar el
   clip o «elígelos de tu PC»: se abre la ventana normal de Windows para elegir archivos y **no se copian**.
4. Platica con la IA: te hace preguntas cortas con botones (qué tipo de video, cuánto dura, qué texto quieres…).
   Cuando pregunte **«¿Lo armo?»**, contesta que sí.
5. Espera a que termine; el avance se ve en el **centro de tareas**, el círculo de arriba a la derecha. Al acabar se
   abre el **editor** con tu video. Con **«Abrir en el editor»** puedes entrar antes y editar a mano.
6. Si cierras el chat de un proyecto nuevo sin archivos ni mensajes, la app **pregunta** si lo descarta o lo
   conserva en Inicio. Nunca se borra en silencio.

**Simple o Avanzado.** La primera vez la app pregunta **¿Cómo quieres editar?** Se recuerda en esa PC y se cambia
cuando quieras con el botón **Simple | Avanzado**, arriba, junto al nombre del video. Quien ya tenía un modo lo
conserva. Los dos modos editan el **mismo video**: cambiar de modo no guarda ni cambia nada, y deshacer sigue
funcionando.

*Modo Simple* (para quien no edita video): video grande, tus clips en una tira y seis botones.

| Quiero… | Cómo |
|---|---|
| Empezar | **Sube tu video**, arrástralo a la ventana o **Pídeselo a la IA** |
| Agregar videos o fotos | **Agregar** (o el **+** de la tira). Van después del clip elegido, o al final |
| Cambiar el orden | Arrastra el clip (con el dedo, mantén pulsado). También **Antes / Después**, o Alt + flechas |
| Recortar | Toca el clip y mueve las asas, o **Empieza aquí / Termina aquí** con la barra de tiempo |
| Cortar en dos | Pon la barra en el punto y pulsa **Dividir** (tecla S) |
| Duplicar, borrar, velocidad (0.5× a 2×), silencio y entrada | Toca el clip; todo está en su panel |
| Poner un texto | **Texto**, elige un estilo y escribe. Lugar, tamaño, color y cuánto dura. Se arrastra sobre el video |
| Subtítulos | **Texto > Subtítulos automáticos**; después se corrigen uno por uno |
| Música | **Música**: elegir, cambiar, volumen y quitar. Se repite y se ajusta sola al largo del video |
| Filtro | **Filtros**: 6 opciones con muestra de tu video |
| Vertical, cuadrado u horizontal | **Formato**. Los videos de otra forma quedan **Completos** (con fondo borroso) o **Llenan la pantalla** |
| Arrepentirme | **Deshacer** (Ctrl+Z). No hay preguntas de «¿estás seguro?» |
| Ver cómo queda | **Ver cómo queda** prepara el video con todo y lo reproduce |
| Tener el archivo | **Descargar**: lo prepara y lo baja solo. Si no cambiaste nada, baja al instante |

- **La IA** está siempre a un toque (**Asistente IA** o Ctrl+K).
- **Lo hecho en Avanzado se respeta:** animaciones, efectos, capas, música con varias partes o un filtro a la medida
  se ven, se conservan y dicen **«Hecho en Avanzado»**, con un botón para editarlos ahí.
- Al mover un clip, sus textos y sonidos se van con él. Al recortar o borrar, lo que sigue se recorre.
- El volumen es general para todos los videos; por clip solo hay sonido o silencio (así lo permite el motor). El
  sonido de los videos sale en mono; la música, en estéreo.

*Modo Avanzado*: el editor completo, con todas las herramientas (lo que sigue en esta guía).

**Editar (Avanzado).** El editor funciona como CapCut o Premiere. La primera vez, un **recorrido de 4 pasos** (se puede
saltar) enseña dónde está cada cosa; el botón **?** (o la tecla ?) muestra los atajos y repite el recorrido.
- **Reproducir:** barra espaciadora (o el botón ▶). Haz clic en la regla de tiempo para ir a otro momento.
- **Cambiar un texto:**
  - Haz clic en el bloque morado de la línea de tiempo y escribe en el cuadro de la derecha (Inspector).
  - Ahí mismo cambias tamaño, color y fuente.
  - Las secciones del inspector se pliegan con un clic en su título.
- **Deshacer / rehacer:** Ctrl+Z / Ctrl+Y (o las flechas de la barra de la línea de tiempo). Todo se guarda solo.
- **Herramientas** (barra encima de la línea de tiempo): Seleccionar (V), Cortar (C), Texto (T), Imán (N),
  Dividir (S), Copiar y Borrar, zoom (deslizador o Ctrl + rueda) y la altura de las pistas (S/M/L).
- **Pistas:** cada cabecera tiene un **candado** (nada se mueve ni se recorta), un **ojo** (oculta la pista en el
  visor mientras editas) o **silencio** (audio), y un asa abajo para cambiar su altura.
- **Visor:** botones de **área segura** (márgenes donde el texto se ve bien en cualquier pantalla), **guías**
  (tercios y centro) y **zoom** (Ajustar, 25-200 %).
- **Pedir cambios con palabras:**
  - Pulsa **Asistente IA** (o Ctrl+K) y escribe, por ejemplo, «pon el texto final en amarillo» o «más rápido al
    final». La IA aplica el cambio y el editor se actualiza solo.
  - Debajo de la respuesta aparecen **Ver el resultado** y **Deshacer**.
- **Ver cómo queda con efectos:** marca un tramo con **I** (inicio) y **O** (fin) y pulsa
  **Vista previa**. Sin tramo marcado, se renderiza todo el video.
- **Versiones:** botón del reloj para volver a cualquier estado anterior.

**Exportar.** Botón ámbar **Exportar** (arriba a la derecha):
- **Video MP4 (calidad final, 1080p):**
  - Trabaja en segundo plano: sigue editando mientras tanto.
  - El avance se ve en el centro de tareas y al terminar aparece un aviso con **Descargar**.
  - El video queda en la carpeta `salidas` del proyecto.
- **Proyecto editable para Premiere / DaVinci Resolve:** crea una carpeta con el proyecto y un LEEME. Al terminar,
  el aviso ofrece **Abrir carpeta**.

**Instalar en otra PC (con la licencia de Claude de esa persona).**
1. Instala **Python 3.12** desde python.org (marca «Add python.exe to PATH»).
2. Copia la carpeta `Dev-eyes Studio` completa a la otra PC (los proyectos no hacen falta) y abre `iniciar.bat`.
3. Si la app abre **⚙ Ajustes** sola, sigue el semáforo: en **Dependencias** pulsa «Instalar o reparar» en lo que
   esté en rojo (ffmpeg, paquetes).
4. En **Ajustes > Claude Code** sigue los 4 pasos: *Detectar* → *Instalar* (botón del método recomendado; no hace
   falta ser administrador) → *Iniciar sesión* (se abre una ventana negra y luego el navegador: entra con la
   cuenta de Claude de la empresa, plan Pro, Max, Team o Enterprise; cuando diga *Login successful* pulsa Enter,
   escribe `/exit` y cierra la ventana) → *Probar conexión* (debe salir en verde).
5. Listo: ya puedes crear videos. Cada persona usa su propia licencia; el consumo se ve en **Claude hoy** (arriba).

## 1. Instalación (cada PC con Windows y su propia licencia de Claude)

1. Instala **Python 3.12** (python.org, marca «Add python.exe to PATH», o `winget install Python.Python.3.12`).
2. Copia la carpeta `Dev-eyes Studio` y abre **`iniciar.bat`**. Si faltan los paquetes de la interfaz, los instala
   solo (`requirements.txt`, `-analisis` y `-app`).
3. La primera vez, si falta algo crítico (ffmpeg o Claude Code), la app abre **Ajustes** y lo instala con un clic.

Todo lo demás (ffmpeg, paquetes, Git, Node, Claude Code, inicio de sesión) se hace desde **⚙ Ajustes**.

## 2. Arrancar

- Doble clic en **`iniciar.bat`**: comprueba Python (3.11+; si no está, explica cómo instalarlo), arranca el
  servidor y **abre el navegador**. Si ya hay una Dev-eyes Studio abierta en ese puerto, solo abre el navegador; si
  otro programa ocupa el puerto, usa el siguiente libre. Si algo falla, la ventana queda abierta con el mensaje.
- Opciones: `iniciar.bat --puerto 8766`, `iniciar.bat --sin-navegador`. Por dentro:
  `python -m videostudio.ajustes.lanzar` (también sigue funcionando `python -m videostudio.app`).
- El servidor solo escucha en `127.0.0.1`. API documentada en `/api/docs`.

## 3. La interfaz (como un editor de video)

Diseño: ver `docs/diseno.md` (tokens, componentes, iconos Lucide y decisiones).

- **Barra única** (arriba, siempre):
  - A la izquierda: logo (vuelve a Inicio), menú **Archivo** (Nuevo proyecto, Abrir, Guardar versión, Regenerar
    con IA, Exportar, Render final, Descargar, Duplicar, Ajustes), **nombre del proyecto editable** y el
    interruptor **Simple | Avanzado**.
  - A la derecha, con un proyecto abierto: estado de guardado, **Versiones**, **Vista previa** y **Exportar**
    (las pone `editor.js` en `#appbar-editor`).
  - Luego el **centro de tareas**, **Asistente IA**, **?** (ayuda y atajos) y **⚙ Ajustes**.
  - En Inicio se ve además **Claude hoy** (llamadas y tokens; clic = Ajustes > Uso).
- **Centro de tareas** (`DEVEYES.tareas`, en `app.js`):
  - En la barra hay un anillo de progreso con un contador y un resumen («Render final 42 % · ≈ 2 min»). El título
    de la pestaña también muestra el porcentaje.
  - Al abrirlo muestra un panel con cada tarea: progreso, tiempo estimado y **Cancelar**. Las terminadas duran un
    minuto, salvo las que fallan, que quedan hasta que las quitas.
  - Reúne las tareas del proyecto (análisis, IA que arma o ajusta, vista previa, vista previa de un rango, render
    final y exportación), la preparación de la vista fluida (proxies), las subidas, la respuesta de la IA en el
    chat y las instalaciones de Ajustes.
  - Al terminar avisa con un toast con acción (**Descargar**, **Abrir carpeta**). Si la ventana está en segundo
    plano y activaste la opción del panel, también con una notificación de Windows.
  - Ninguna tarea larga abre un modal: se sigue editando.
- **Inicio**:
  - Arriba, **Crear con IA** y **Nuevo proyecto**.
  - Debajo, los proyectos recientes en tarjetas: miniatura del último render, duración, hace cuánto y archivos.
    Mientras cargan se ven skeletons.
  - El menú ⋯ de cada tarjeta (se maneja con el teclado) permite abrir, renombrar, duplicar y borrar. Borrar pide
    confirmación y no toca los videos agregados por ruta desde otra carpeta.
  - Hay un buscador. Si no hay proyectos, un estado vacío explica qué hacer.
- **Nuevo proyecto** (`#dlg-proy-nuevo`): pide el nombre (propone «Video nuevo dd/mm hh:mm») y ofrece **Crear con
  IA** o **Proyecto en blanco**.
- **Nuevo video con IA**: ventana con el chat grande.
  - Se arrastran los videos, la música y el logo, o se eligen con la ventana de Windows. Así no se copian: sirve
    para grabaciones de varios GB.
  - La IA pregunta una cosa a la vez, con opciones en botones, para entender el pedido (para qué, para quién,
    tono…). Luego resume y pregunta «¿Lo armo?».
  - Al confirmar, la MISMA conversación arma el video y al terminar entra al **editor**.
  - **Abrir en el editor** entra antes, para editar a mano.
  - Si se cierra un proyecto nuevo vacío, se **pregunta** si se descarta.
- **Editor** (espacio de trabajo a pantalla completa, lo lleva `editor.js`). El **Asistente IA** (Ctrl+K) abre el
  chat a la derecha: «haz los textos más grandes», «más rápido al final»… La IA ajusta el plan, responde con un
  resumen humano de lo que cambió y ofrece **Deshacer** o **Render final**.
- **Arrastrar y soltar** en cualquier parte de la ventana: al chat visible, al proyecto abierto o, en Inicio, a un
  proyecto nuevo.
- **Errores legibles** con acción: p. ej. «Claude Code no está instalado → Instalar en Ajustes», «Falta iniciar
  sesión → Iniciar sesión», «Problema con ffmpeg → Revisar en Ajustes».
- **Atajos**:
  - Ctrl+N nuevo, Ctrl+O abrir (Inicio), Ctrl+S guardar versión, Ctrl+E exportar, Ctrl+K asistente IA y Ctrl+,
    ajustes.
  - **?** abre el panel de ayuda, que se puede buscar. Esc cierra paneles y menús.
  - Los botones muestran un **tooltip con su atajo** al pasar el ratón o al llegar con Tab.
- **Elegir archivos: ventana nativa de Windows.**
  - `POST /api/sistema/elegir {tipo: "archivos"|"carpeta", filtro: "medios"|"videos"|"audio"|"imagenes"|"ejecutable"|"todo", multiple, titulo}`
    abre, desde el servidor local, el diálogo moderno de Windows y devuelve las rutas **sin copiar nada**.
  - Usa tkinter en un proceso aparte con `pythonw`. La ventana va siempre encima y se trae al frente.
  - Si ya hay una ventana abierta, devuelve 409.
  - Lo usan Importar y Desde carpeta (agrega todos los medios de la carpeta), el clip del chat y «Examinar…» en
    Ajustes (carpeta de proyectos y claude.exe).
  - Si la ventana nativa falla, se usa `<input type=file>`, que sí sube una copia. Arrastrar y soltar sigue igual.
- **Caché**: la interfaz se sirve con `Cache-Control: no-cache` (ETag → 304). Después de actualizar la app, el
  navegador no se queda con JS o CSS viejos.
- El **cuestionario** y el **plan JSON** ya no se muestran. El plan solo aparece en Ajustes > Avanzado >
  **Modo desarrollador** (añade «Ver plan JSON» al menú Archivo, con Validar).
- Diseño pensado para 1366x768 sin scroll de página (layout de altura 100vh) y 1920x1080. Accesibilidad:
  - foco visible (anillo ámbar);
  - pestañas con flechas y menús con flechas y Esc;
  - `aria-label` en los botones de solo ícono;
  - enlace «Saltar al contenido»;
  - respeta `prefers-reduced-motion`.

### 3.1 Chat con la IA: UNA conversación de Claude Code por proyecto (`videostudio/chat`, `brain/sesion_claude.py`)

Desde el 30-sep-2026 la entrevista, el plan, los ajustes y las dudas van a **la misma sesión persistente** del CLI
(antes: turnos sin estado con Haiku + una llamada suelta de Sonnet para el plan + otra por ajuste). Claude recuerda
todo lo platicado (probado: «¿qué público te dije al principio?» → «gamers mexicanos de 15 a 25 años… redes y una
feria», 4 turnos y un plan después).

**Flags del CLI** (verificados con `claude --help`, Claude Code 2.1.285):

| Uso | Flags |
|---|---|
| Crear la sesión | `-p --output-format json --session-id <uuid> --system-prompt <brain/prompts/conversacion.md>` |
| Continuar | `--resume <uuid>` (el CLI reutiliza el prompt de sistema grabado: `--system-prompt-snapshot` está en `on` por defecto) |
| Proyecto duplicado | `--resume <uuid> --fork-session` (copia la memoria con otro id; se detecta con una huella de la carpeta guardada en `chat.json`) |
| Siempre | `--safe-mode --strict-mcp-config --restricted --permission-mode acceptEdits --permission-prompts none --model <m> --effort <e>`; cwd = `<proyecto>\ia` |
| Herramientas | Entrevista: `--tools ""` (~3k tokens menos por turno). Desde que hay plan: `--tools Read,Write,Edit,Grep` + `--allowedTools` igual. `--restricted` confina las herramientas de archivos a la carpeta de trabajo (probado: escribir `..\fuera.txt` queda denegado) |

El CLI guarda la sesión en `%USERPROFILE%\.claude\projects\…\<uuid>.jsonl`; `chat.json["sesion"]` guarda `id`,
`huella`, `contexto`, `turnos`, `tokens` acumulados y `costo_sesion`. Un turno a la vez por proyecto (candado): si
hay una generación en curso, el chat responde 409 «Estoy trabajando en tu video…».

**Flujo.**

1. **Entrevista** (prompt editable `brain/prompts/conversacion.md`): rol de productor/editor que primero entiende el
   problema (para qué, quién lo verá, qué deben sentir o hacer, qué lo hace especial, mensajes, tono, referencias,
   duración/formato, música, marca, qué evitar, fecha límite). Una pregunta a la vez, con chips; repregunta si algo es
   vago; resume y pregunta «¿Lo armo?». `brain/cuestionario.json` es solo el **checklist interno** (se añadieron
   `objetivo`, `publico`, `reaccion`, `diferenciador`, `tono`, `referencias`, `evitar`, `fecha_limite`). Cada
   respuesta de Claude es JSON `{respuesta, opciones, accion: preguntar|confirmar|generar|ajustar|nada, brief}`; el
   brief (oculto) se normaliza y se guarda en `chat.json` y en `cuestionario.json`. Claude respeta el rol y la nota
   («¿cómo te gustaría usarlo?») de cada archivo (`pipeline.proyecto.medios_para_ia`); si la nota está vacía, decide él.
2. **Generar** (tarea `generar` con `chat=True`): en el MISMO hilo se manda `[App] El usuario confirmó…` con la
   plantilla, el esquema, el cuestionario, el análisis compacto y los archivos con su rol y nota; Claude escribe el
   plan con **Write en `ia\plan_nuevo.json`** y responde solo un resumen humano (sale en el chat: «¡Listo! …»). Luego
   todo sigue igual: completar fuentes/música, «gusto», validación con el motor, reparación automática y, si quedan
   errores, se mandan **a la misma sesión** para que corrija `ia\plan.json`. Si el archivo no es JSON válido o no
   cumple el esquema, 1 corrección en la misma sesión.
3. **Ajustar**: antes de cada turno la app escribe la versión actual en `ia\plan.json` (JSON válido con **una línea
   por grupo, toma, texto o efecto**). Si el usuario pide un cambio, Claude usa Grep → Read (solo esas líneas) → Edit
   en ESE turno y responde «Listo, …». Si el archivo cambió, el servidor lanza `ajustar` con `desde_chat`: valida,
   repara, guarda la versión (con el JSON Patch calculado por diferencia) y hace la vista previa. Deshacer sigue con
   `plan.history` y se le informa a la sesión.
4. **Eventos en la misma conversación** (no llaman a Claude: se acumulan y se anteponen al siguiente mensaje como
   `[Eventos desde tu último mensaje]`): edición a mano en el editor (resumen del cambio, p. ej. «cambió el texto
   «CONSTRUYE» por «¡CONSTRUYE!»»; escribir letra por letra deja un solo evento), archivos agregados y analizados,
   cambios de rol/nota de un medio (`medio_actualizado`), deshacer / volver a una versión, render final, exportación
   Premiere/DaVinci y fallos de tareas. En el chat se ven discretos («✎ Editaste a mano…»); los internos van ocultos.
   **API pública:** `videostudio.chat.registrar_evento(proyecto, tipo, texto, clave=None, oculto=False)` (proyecto =
   `Proyecto` o ruta; `clave` junta eventos pendientes iguales). También `Chat(p).agregar_evento(texto, clave=…,
   icono=…, **extra)`.
4b. **Recursos del proyecto** (30-sep-2026): además de los medios, la sesión recibe todo lo que el usuario tiene:
   personajes con huesos (`pj:M`, `pj:N`…: los registrados al crearlos en Animar, los insertados en el editor aunque
   el plan se haya regenerado —se leen del plan, `plan.history/` y `escenas/`— y la biblioteca `assets/rigs`, con
   tipo, huesos, sprites reales y movimientos de `/api/rig/animaciones`), modelos 3D (`3d:fox`), escenas y firmas ya
   puestas, fondos creados por IA y plugins personales. API: `pipeline.proyecto.recursos_para_ia(proy)`,
   `recursos_txt()`, `personajes_proyecto()`, `registrar_personaje()`, `resolver_rig(ref, carpeta)`. Van en la
   semilla de cada sesión nueva y, en una sesión abierta, se anteponen como `[Recursos del proyecto actualizados…]`
   cuando cambian (huella en `chat.json["sesion"]["recursos"]`; una sesión anterior a este cambio los recibe en su
   siguiente turno). Endpoints: `GET /api/proyectos/{id}/recursos`, `POST /api/proyectos/{id}/personajes`
   `{rig, nombre}` (lo llama Animar al crear o guardar un personaje; deja el evento «Agregaste el personaje «M» (con
   huesos)»). Nombre: el del archivo; si es genérico («idle.png», «Gemini_Generated_Image…») Animar lo pregunta
   (sugiere la carpeta: «M_sprites_transparentes» → «M»). Eventos de edición redactados sin nombres internos
   («pegó 2 elementos en los efectos de sonido», «agregó el personaje «M»»), repetidos agrupados («(varias veces)») y
   sin triviales (área de trabajo, textos vacíos); los viejos triviales se ocultan al leer `chat.json`.
5. **Sesión perdida o corrupta** (`No conversation found…`): se crea otra sembrada con el brief, los archivos, el
   resumen del video y los últimos 12 mensajes, y queda un aviso en `claude_uso.jsonl` (`sesion|<proyecto>`).
6. **Compactación**: si el contexto del último turno pasa de `DEVEYES_CHAT_MAX_CONTEXTO` (defecto 90k tokens), se pide
   a la misma sesión un resumen de 10-15 líneas y se sigue en una sesión nueva sembrada con ese resumen + estado.
7. **Nueva conversación** (botón discreto arriba del chat, con confirmación): archiva `chat.json` en
   `chat.history\` y empieza otra sesión; medios, plan y versiones no cambian.

**Modelo.** Toda la conversación en **Sonnet** (`DEVEYES_MODELO` de Ajustes) por coherencia: la entrevista con Sonnet
cuesta ~4k tokens de contexto por turno, casi todo en caché, y 3 s, así que no hizo falta Haiku. `DEVEYES_MODELO_CHAT`
permite otro modelo solo para los turnos de chat (el CLI sí permite cambiar de modelo al reanudar; probado haiku →
sonnet). Esfuerzo: chat `low` (`DEVEYES_ESFUERZO_CHAT`), ajustes `DEVEYES_ESFUERZO_AJUSTE` (defecto `low`), plan
`DEVEYES_ESFUERZO_PLAN` (`medium`).

**Tokens medidos** (30-sep-2026, prueba real con una copia de `Prueba_de_fuego_2`, Sonnet 5.5; «ctx» = contexto de la
última llamada; USD = equivalente API, con licencia no se cobra):

| Turno | Entrada nueva | Caché leída | Caché escrita | Salida (razonamiento) | ctx | Tiempo | USD |
|---|---|---|---|---|---|---|---|
| Entrevista 1 (crea la sesión) | 2 | 0 | 3,642 | 242 | 3.6k | 3.3 s | 0.017 |
| Entrevista 2 | 2 | 2,748 | 1,216 | 224 | 4.0k | 3.2 s | 0.008 |
| Entrevista 3 | 2 | 2,748 | 1,546 | 369 | 4.3k | 3.7 s | 0.010 |
| Entrevista 4 («¡ármalo!» → generar) | 2 | 2,748 | 1,974 | 226 | 4.7k | 3.0 s | 0.011 |
| Generar (2 llamadas: Write + resumen) | 4 | 27,009 | 34,936 | 7,965 (4,517) | 35.6k | 54 s (+27 s análisis, validación y vista previa) | 0.225 |
| Ajuste «PRÓXIMAMENTE en amarillo y más grande» (Grep/Read/Edit, 3 llamadas) | 6 | 106,130 | 1,301 | 641 | ~36k | 6.8 s (+8.9 s validar y vista previa) | 0.033 |
| Pregunta «¿qué público te dije?» | 2 | 36,237 | 216 | 148 | 36.5k | 2.5 s | 0.010 |
| Pregunta «¿qué cambié a mano?» (con el evento antepuesto) | 2 | 36,453 | 255 | 104 | 36.7k | 2.5 s | 0.009 |
| **Total (8 turnos)** | 22 | 214,073 | 45,086 | 9,919 | | | 0.32 |

Comparado con antes: el plan pasó de ~17.5k escritos + 13-18k de salida a 35k escritos + 8k de salida (el plan va
por Write, no como respuesta, y el razonamiento bajó); cada turno posterior relee ~36k de caché (barato) en vez de
reenviar el plan completo. El contexto crece ~1-2k por ajuste; con el umbral de 90k caben decenas de ajustes antes de
compactar. Nota: `total_cost_usd` del CLI es **acumulado** en una sesión reanudada; la app registra la diferencia.

- Endpoints: `GET/POST /api/proyectos/{id}/chat`, `POST /api/proyectos/{id}/chat/evento` (`adjunto`, `deshacer`,
  `final`, `reiniciar`). `POST /deshacer` y `/version/{n}` también dejan evento. `chat.js`: el modal «Nuevo video con
  IA»/«Regenerar con IA» y la pestaña Asistente IA del editor montan el mismo componente sobre el mismo `chat.json`.
- Pruebas: `python -m unittest videostudio.chat.tests.test_sesion` (16 pruebas con el CLI simulado: crear y reanudar,
  sesión perdida, bifurcación, compactación, candado, reiniciar, eventos acumulados y juntados, render, formato del
  plan, ajuste editando el archivo, `ajustar_desde_chat`, generar dentro de la sesión, flags del comando y costo).
  Prueba real: `…\scratchpad\studio_sesion\prueba_real.py`; capturas en `…\studio_sesion\capturas\`.

#### 3.1.1 Chat conectado (5-oct-2026)

- **Cerebro por tarea** (`brain/proveedores`, ver `analisis-y-cerebro.md` §2.7): Claude Code, ChatGPT (Codex CLI) u
  OpenAI API, elegido en Ajustes, por proyecto o por tarea. Una sesión por proveedor (`chat.json["sesiones"]`), con
  puesta al día si otro habló; cada mensaje guarda `proveedor`. `GET /chat` trae `proveedor` y `proveedor_nombre`
  (el chat muestra «· ChatGPT» junto al título si no es Claude). API: `GET /api/cerebro` (detección para Ajustes),
  `POST /api/cerebro/config {proveedor, tareas, modelos}`, `POST /api/cerebro/probar {proveedor}`,
  `POST|DELETE /api/cerebro/clave_openai`, `GET|PUT /api/proyectos/{id}/cerebro`.
- **Estilo**: `estilo.resumen_para_ia()` va en la semilla de cada sesión y se reinyecta solo si cambia (huella en
  `sesion.estilo`); se registra `ajuste_ia` (cuando la IA editó el plan), `plan_aceptado` («Me gusta» y render
  final) y `descartado` (Deshacer desde el chat). Plugins: `plugins.catalogo_llm()` va en el pedido del plan y
  `plugins.fijar_versiones` se aplica al plan generado.
- **Acciones nuevas** de la respuesta (`accion` + datos): `regla` + `"regla"` (docs/reglas.md: crea, busca y aplica;
  si faltan etapas del análisis las corre en segundo plano), `version_formato` + `"formato": {formato, plataforma}`
  (`pipeline.formatos.crear_version_proyecto` + vista previa), `crear_efecto` + `"efecto": {descripcion, tipo, ref?}`
  (`plugins.ia.crear`/`variante` con el proveedor de la tarea «plugins»; se acepta en la biblioteca personal y la IA
  recibe su id), `voz` + `"voz": {lineas: [{texto, voz, en, subtitulos, emocion}]}` (`voces/api` → locución en el
  plan con subtítulos; un 400 de voces —p. ej. voz clonada sin consentimiento— se muestra TAL CUAL). Las voces del
  perfil van en «Recursos del proyecto» (`chat.conversacion.voces_txt`). Lo hace `videostudio/chat/api.py`
  (`acciones_extra`, en hilo cuando tarda; `GET /chat` trae `trabajando: [texto]` y el chat sondea cada 2 s).
- **Error recuperable** (contrato del motor: `estado.json` con `recuperable: true` y `ia/recuperable.json`): el
  mensaje de error sale con el botón y chip **«Reintentar sin IA»** → `POST /chat/evento {tipo:"reintentar_sin_ia"}`
  → `pasos.ejecutar(p, tarea, desde_guardado=True)` (no llama a la IA). Otros eventos: `quitar_regla` (texto = id),
  `me_gusta`.
- **Reglas tras un ajuste**: al terminar `generar`/`ajustar`, si hay reglas y el plan no las refleja, se re-aplican
  y se lanza la vista previa (`chat.api.despues_de_sincronizar`).
- **Solo con guion**: brief `solo_guion` + `guion`; «generar» ya no exige archivos y el plan se arma con escenas.
- Pruebas: `videostudio.chat.tests.test_acciones` (11, simuladas). Prueba real (copia de `Prueba_de_fuego_2` en el
  puerto 8806, chat con Codex): «cada vez que caiga el compás fuerte pon un destello» → `accion: regla` con
  `downbeat` en 11 s (15.8k de entrada + 11.1k de caché), regla aplicada como versión nueva, validada por el motor
  y vista previa OK.

#### 3.1.2 Pegar la liga de un programa (9-nov-2026)

Para el usuario:

1. **Pega la liga** de su web app, página o repo de GitHub en el chat (o suéltala desde la barra del navegador; en
   el «Nuevo video con IA» también está el chip «Promo de app o programa (pego la liga)»).
2. La app **la captura en segundo plano** (barra «Capturando tu app · Revisando tu app», con Cancelar; 2-4 min) y la
   IA sigue la entrevista mientras tanto: para quién es, qué deben sentir o hacer, qué función presumir, formato y
   fecha. No describe el programa hasta tener la ficha.
3. Al terminar sale **«Ya revisé tu programa «X»: N pantallas, 2 recorridos…, logo. Ya tomé sus colores y su logo»**
   con los chips «Proponme 3 ideas» y «Graba otra parte». Los recorridos (videos) y las mejores capturas ya son
   archivos del proyecto (con su nota de qué se ve en cada segundo) y la marca del programa queda en el kit del
   proyecto.
4. **Si pide iniciar sesión**, el chat muestra el formulario **«Cuenta de prueba»** (usuario, contraseña y, opcional,
   el botón para llegar al inicio de sesión). La cuenta va directo a la captura: no pasa por el chat ni por la IA, no
   se guarda en `chat.json`, `estado.json`, la ficha ni el log. Si alguien escribe una contraseña en el chat, la app
   no se la manda a la IA, no la guarda y ofrece el formulario.
5. La IA propone **3 ideas** con un boceto de una línea (gancho → qué se ve → remate con el logo) y chips
   «Idea 1/2/3» y «Dame otras»; con la elegida resume y pregunta «¿Lo armo?».
6. **Generar** usa la plantilla `plan_app` (gancho en el primer segundo, ≤ 15 s si es teaser, cierre de ≤ 3 s con
   el logo, sin campanitas) y, si no hay pista, **música original** cortada a la medida de los cortes. Si el plan
   trae frases para el narrador, el mensaje de «listo» ofrece **«Ponle la voz»**: la narradora predeterminada
   (Fish si hay llave) graba cada frase eligiendo la mejor de 3 tomas, con subtítulos sin `[etiquetas]`.
7. **Render final**: al terminar se revisa solo (volumen, pico, formato, primer cuadro, firma del logo, duración);
   el chat dice el resultado y muestra «Ver la hoja de revisión»; si hay errores ofrece «Arréglalo» y, si pesa
   mucho para WhatsApp, **«Copia ligera para WhatsApp»** (trabajo aparte, ~30 s por cada 15 s).

Cómo está cableado (para quien programa):

| Pieza | Dónde |
|---|---|
| Detectar la liga (http/https, `www.`, `github.com/o/r`; NO correos, dominios sueltos, YouTube/Drive/…, archivos) | `chat/conversacion.py` `detectar_liga` |
| Lanzar la captura ANTES de la IA (validar con `programa.validar_url`, `marcar_pendiente("programa")`, tarea del pipeline) | `Chat.turno(…, al_pegar_liga=)` → `chat/api.py` `lanzar_captura` → `server._lanzar(pid, p, "programa", {url, opciones})` |
| `[App]` para la IA, `brief.tipo_video = "app"` (si no había tipo) y `brief.url_programa` | `Chat._aviso_liga`, `Chat.turno` |
| Tarea `programa` = `captura` + `analisis` (capturar → `integrar_medios` → `marca.desde_programa` → `analizar`) | `pipeline/pasos.py` `capturar_programa`, `ejecutar` |
| Marca del programa en `<proyecto>\marca.json` (colores hex válidos, logo principal, tipografía solo si está instalada) | `marca/kit.py` `desde_programa`, `fuente_instalada` |
| Mensaje «Ya revisé tu programa…» + evento oculto «Programa capturado» con `texto_para_ia(ficha, 1500)` (empieza con la línea de seguridad y se repite al final), los archivos analizados y, si pide login, el aviso del formulario | `Chat.sincronizar` → `Chat._programa_listo` |
| `Read` en la entrevista cuando existe `ia/programa/` (la IA abre `programa/hoja.jpg`) | `Chat.turno` |
| Acción de la IA `programa` + `{"programa": {"url", "opciones"?}}` (liga dicha en palabras, «graba otra parte») | `ACCIONES`, `chat/api.py` `_accion_programa` |
| Contraseña escrita en el chat: no va a la IA ni se guarda | `parece_credencial`, `Chat._sin_credenciales` |
| Formulario «Cuenta de prueba» → `POST /api/proyectos/{pid}/programa/cuenta_demo {usuario, contrasena, boton?, url?, pasos?}` | `chat/api.py` `programa_cuenta_demo`, `app/static/chat.js` (`.chat-cuenta`) |
| `POST /api/proyectos/{pid}/programa {url, opciones?}` (lo mismo que pegar la liga; se monta antes que el router de `videostudio/programa`, que sigue dando `GET` de la ficha, `captura/{n}`, `recorrido/{n}`, `logo` e `integrar`) | `chat/api.py` `chat_programa_capturar`, `app/server.py` |
| Guía de producción del chat (`produccion_chat.md`, ≤ 1200 tokens) en el sistema (`{{PRODUCCION}}`) y reinyectada por huella (`sesion.produccion`) en sesiones abiertas | `chat/conversacion.py` `produccion_txt`, `sistema`, `Chat.enviar` |
| Frases del narrador en el plan: UNA clave, `"_locucion": [{"en", "texto": "[excited] …", "max"}]` (plan_app, produccion, produccion_chat) → chip «Ponle la voz» → acción `voz` (Fish + 3 tomas por defecto) | `locucion_del_plan`, `chat/api.py` `_evento_locucion`, `_accion_voz` |
| Etiquetas `[excited]` fuera de textos, tiempos y subtítulos (y fuera del texto que reciben motores que no son Fish) | `voces/nucleo.py` `voz` (`texto_vis`, `texto_motor`) |
| Música original si no hay pista o `brief.musica_original` (y se rehace tras un ajuste si el plan ya la usa) | `pipeline/pasos.py` `poner_musica_original`, `musica_original_en_plan`, `estilo_musica` |
| Revisión del render final (`salidas/final.qa.json`, `ia/revision/final_hoja.jpg`); la promo de app que es teaser se revisa como `teaser` (≤ 15 s) | `pipeline/pasos.py` `render` → `revisar_salida`, `tipo_qa` |
| QA en el chat (rama `final` de `sincronizar`) y en Exportar › «Revisión de calidad» (`GET …/qa`, `POST …/qa/revisar {archivo}`, `GET …/qa/hoja`, `POST|GET …/qa/whatsapp`) | `Chat.sincronizar`, `chat/api.py`, `app/static/editor_export.js` |
| Gustos de promos épicas: botón «Aplicar gustos de promos» en Ajustes › Mi estilo (`POST /api/estilo/sembrar {semilla}`, no pisa nada) | `app/static/estilo_panel.js`, `estilo.sembrar` |
| Logo del programa usable en video: si la captura lo trajo opaco sobre blanco, copia `_sin_fondo.png` (mate suave: el color de marca queda opaco y exacto); si hay ícono cuadrado + logotipo ancho de la página, el «lockup» `logo_compuesto.png` (ícono reducido a la altura del logotipo, nada se agranda) | `marca/kit.py` `_sin_fondo_blanco`, `_logo_compuesto` |
| Color de marca cuando la página casi blanca no da ninguno: el color saturado y con luz más presente del logo (manda sobre el del kit del usuario); las tipografías por defecto del navegador (Times New Roman, serif, system-ui…) no cuentan | `marca/kit.py` `_color_de_logo`, `fuente_instalada` |
| Subtítulos de la voz solo donde no hay otro texto ni el logo en pantalla (si no, la voz va sin subtítulo: el texto ya lo dice) | `chat/api.py` `_accion_voz`, `_textos_en_pantalla` |
| 9:16 automático sobre una captura fija (JPG): ffmpeg 8 no daba cuadros con `-ss` y el render tronaba («float division by zero») | `efectos/seguimiento.py` `centroides`, `_calcular` |

**Prueba real (9-nov-2026, puerto 8777, APPDATA aislado, Claude Code sonnet, Fish con la llave de respaldo).**
Proyecto nuevo → pegar `https://excalidraw.com` → «Es un teaser vertical de 15 segundos para redes sociales, con
mucha energía» → «Tú decide» → «Idea 1» → «¡Sí, ármalo!» → «Ponle la voz» → Render final:

- Captura 75-79 s + análisis 26-31 s (2 pantallas: es una sola página; 2 recorridos de 8 s; 4 logos). La IA
  contestó en 3-7 s por turno, siguió la entrevista mientras capturaba, vio la hoja con `Read` y propuso 3 ideas con
  boceto; el plan tardó 31-33 s (~69k tokens de caché leída, 4.6k de salida, ~0.17 USD equivalentes).
- Música original energética 121-126 bpm con golpes en los 9-10 cortes; 3 frases de Fish (`narrador_fish`, la
  mejor de 3 tomas, 78 s las tres) sin etiquetas.
- Final 1080x1920, 15.000 s, H.264 High yuv420p bt709, AAC 48 kHz, 5.0 MB; −14.2 LUFS, pico −1.5 dBTP, sin huecos;
  cuadro 0 con el gancho (luma media 240, no negro); termina con el logo y «PRUÉBALO GRATIS» quietos ~2 s. La
  revisión automática dijo «lista para entregar».
- Lo que la primera pasada enseñó y se arregló (filas de arriba): el render tronaba en el 9:16 de las capturas fijas;
  el logo salía como recuadro blanco y sin color de marca; los subtítulos de la voz se encimaban con los textos y el
  logo; el evento «Render final» salía dos veces.
- Débil todavía: el video se ve monótono (la página de inicio de Excalidraw es un lienzo casi vacío y el análisis
  marcó por error el recorrido de escritorio como «error o página caída», así que el plan lo evitó); el logo del
  cierre es discreto (552 px, nunca se agranda). Ver PENDIENTES.md §10.

Pruebas: `python -W ignore -m unittest videostudio.chat.tests.test_programa` (24, CLI simulado, sin red ni
navegador: detección de ligas y de contraseñas, captura antes de la IA, acción `programa`, evento con la línea de
seguridad, formulario de cuenta de prueba sin fugas al chat ni a `estado.json`, tarea `programa` con la marca, logo
sin fondo + lockup + color, 9:16 de una captura fija, guía de producción en el sistema y reinyectada por huella,
`_locucion` → voz con 3 tomas, subtítulos sin etiquetas y sin encimarse, QA del final en el chat con un solo evento
y música original solo cuando hace falta).

### 3.2 Contrato con el editor (`window.DEVEYES`, en `app.js` y `chat.js`)

| Función / evento | Uso |
|---|---|
| `<div id="workspace">` vacío | `editor.js` construye ahí todo el editor (y carga `editor_insp.js`, `editor_player.js` y `editor.css`). `index.html` solo carga `app.js`, `chat.js` y `editor.js`. |
| `DEVEYES.abrirEditor(pid, contenedor)` | Lo define `app.js`: muestra `#workspace` y la barra del proyecto, arranca el sondeo, llama a `DEVEYES.editorMontar(pid, contenedor)` (lo registra `editor.js`) y emite `deveyes:proyecto-abierto`. Sin `app.js`, `abrirEditor` es directamente el montaje del editor. |
| `DEVEYES.cerrarEditor()` | Lo registra `editor.js`: pausa y deja de escuchar el teclado. |
| `DEVEYES.regenerar(pid)` / `DEVEYES.nuevoProyecto(pid)` | «Regenerar con IA» de ese proyecto (lo usa el botón Regenerar del editor). `nuevoProyecto(files?)` sin id crea un proyecto nuevo. |
| `DEVEYES.montarChat(pid, el, {bienvenida, opciones, grande, alTerminar})` | Monta el chat en `el`; devuelve `{adjuntar(files), enviar(t), enfocar(), recargar(), desmontar()}`. El editor puede montarlo en su panel «Asistente IA». |
| `DEVEYES.asistenteIA(pid)` / `DEVEYES.abrirAsistente()` | Modal «Regenerar con IA» / asistente: con el editor abierto cambia su panel derecho a la pestaña **Asistente IA** (el chat se monta ahí con `montarChat`); el cajón lateral `#cajon-ia` queda como respaldo. |
| `DEVEYES.nuevoProyecto(files?)`, `DEVEYES.cerrarProyecto()`, `DEVEYES.proyectoActual()`, `DEVEYES.refrescar()` | Navegación. |
| `DEVEYES.elegirNativo({tipo, filtro, multiple, titulo})` | Ventana nativa de Windows: devuelve las rutas (`[]` si se canceló, `null` si no se pudo abrir). |
| `DEVEYES.elegirMedios(pid, {carpeta})`, `DEVEYES.explorar(pid, alAgregar)` | Agrega medios al proyecto con la ventana nativa, sin copiarlos. Con `carpeta: true` agrega toda la carpeta. Si falla, usa `<input type=file>`. |
| `DEVEYES.subirVarios(pid, files, onprog)` | Sube archivos (arrastrar y soltar); aparece en el centro de tareas. |
| `DEVEYES.nuevoProyecto(files?)`, `DEVEYES.nuevoConIA(nombre)`, `DEVEYES.nuevoEnBlanco(nombre)` | Diálogo de nombre + dos caminos; o crear directo con IA / en blanco. |
| `DEVEYES.tareas.poner(id, {titulo, texto, frac, eta, tipo, cancelar, silenciosa})`, `.terminar(id, ok, {texto, accion})`, `.quitar(id)` | Centro de tareas. `frac: null` = sin medida (anillo girando). |
| `DEVEYES.modo()` / `DEVEYES.ponerModo("simple"\|"avanzado")`, evento `deveyes:modo` | Divulgación progresiva: `body.modo-simple` oculta todo lo que tenga la clase `.solo-avanzado`. |
| `DEVEYES.icono(nombre, tamaño)`, `DEVEYES.hidratarIconos(raíz)` | Iconos Lucide (`vendor/lucide/lucide.js`); `<span data-ico="nombre">` se rellena solo. |
| `DEVEYES.ayuda()`, `DEVEYES.recorrido.iniciar(true)` | Panel de atajos (?) y recorrido de primer uso (`localStorage deveyes-tour-visto`). |
| `DEVEYES.registrarPanel(nombre, montarFn, {titulo, icono})` | Pestaña de la biblioteca del editor para otros módulos (ver `editor.md` §1). |
| `DEVEYES.toast(msg, tipo, {titulo, accion})`, `DEVEYES.errorToast(err)`, `DEVEYES.confirmar({...})` | Avisos y confirmaciones. |
| `DEVEYES.vigilar()`, `DEVEYES.cancelarTarea()`, `DEVEYES.progresoTarea(estado)` | Tareas largas. |
| `DEVEYES.comando("exportar" \| "final" \| "guardar" \| …)`, `DEVEYES.abrirAjustes(sec)` | Menú Archivo y Ajustes. |
| evento `deveyes:plan-cambiado` `{pid, tarea}` | Lo emite `chat.js` al terminar `generar`/`ajustar`/`preview` y al deshacer (`tarea: "deshacer"`), una vez por tarea; el editor recarga el plan. |
| eventos `deveyes:estado`, `deveyes:tarea-terminada`, `deveyes:proyecto-abierto` | Estado de la tarea en curso. |
| eventos cancelables `deveyes:exportar`, `deveyes:guardar-version` `{pid}` | Quien los atienda llama `preventDefault()`; si nadie lo hace, la app descarga el final / avisa que se guarda solo. |

`editor.js` no usa globales de `app.js` (se quitaron `irTab` y el markup viejo de `#tab-editor`).

**Teclado.** `app.js` solo atiende atajos con Ctrl (N, O, S, E, K, «,»), Esc y «?» (fuera del editor), y ninguno
con un diálogo abierto.
El editor atiende las teclas sueltas (espacio, J/K/L, S, T, flechas…) y Ctrl+Z/Y/C/V/D/A, pero las ignora cuando
el foco está en un campo de texto, en el chat (pestaña Asistente IA o cajón) o en un diálogo. Ctrl+K funciona
siempre (también escribiendo en el chat) para abrir o cerrar el asistente.

## 4. Ajustes (⚙, `videostudio/ajustes`)

- **General** → `%APPDATA%\DevEyesStudio\config.json` (fuera del repo, uno por usuario de Windows): ruta del CLI,
  modelo (sonnet, opus, haiku), esfuerzo del plan (defecto `medium`) y de ajustes (`low`), carpeta de proyectos,
  encoder (auto, nvenc, cpu), calidad de la vista previa, idioma de los textos y puerto. Al arrancar y al guardar,
  `config.aplicar_entorno()` los traduce a variables: `DEVEYES_CLAUDE_CLI`, `DEVEYES_MODELO`, `DEVEYES_ESFUERZO_PLAN`,
  `DEVEYES_ESFUERZO_AJUSTE`, `DEVEYES_PROYECTOS`, `DEVEYES_ENCODER`, `DEVEYES_ESCALA_PREVIEW` (0.33/0.5/0.75) y `DEVEYES_IDIOMA`. Lo
  guardado gana; lo no guardado respeta la variable que el usuario ya tuviera. Carpeta y puerto: al reiniciar.
- **Dependencias** con semáforo y botón «Instalar o reparar»: Python, ffmpeg y ffprobe (`winget install Gyan.FFmpeg`;
  si winget lo instaló y el PATH es viejo, la app lo encuentra en `WinGet\Packages`), paquetes pip de
  `requirements*.txt` (instala solo los que faltan), GPU y CUDA (nvidia-smi + `torch.cuda` en un subproceso),
  Node.js, Git for Windows, WinGet y Claude Code.
- **Claude Code** (asistente en 4 pasos): detectar → instalar → iniciar sesión → probar conexión.
- **Uso de Claude**: tokens por día (log `%LOCALAPPDATA%\DevEyesStudio\logs\claude_uso.jsonl`) y por día y
  proyecto (historial de cada proyecto + turnos del chat).
- Instalaciones: solo se ejecutan comandos de un catálogo del servidor (`ajustes/tareas.py`, el navegador manda un
  id), siempre tras confirmar viendo el comando exacto, con la salida en vivo, una a la vez y con botón Cancelar.
  Al terminar se recarga el PATH desde el registro para detectar lo recién instalado sin reiniciar.

### 4.1 Claude Code: comandos oficiales (verificados el 29/30-sep-2026)

Fuentes: <https://code.claude.com/docs/en/setup> y <https://code.claude.com/docs/en/authentication>.

| Paso | Comando | Notas de la documentación |
|---|---|---|
| Instalar (recomendado) | `irm https://claude.ai/install.ps1 \| iex` (PowerShell) | Instalador nativo; se actualiza solo; no requiere administrador. Queda en `%USERPROFILE%\.local\bin\claude.exe`. En CMD: `curl -fsSL https://claude.ai/install.cmd -o install.cmd && install.cmd && del install.cmd` |
| Alternativa | `winget install Anthropic.ClaudeCode` | No se actualiza solo (`winget upgrade Anthropic.ClaudeCode`). |
| Alternativa | `npm install -g @anthropic-ai/claude-code` | Requiere Node.js 22+. No usar `sudo`. |
| Requisito | Git for Windows (recomendado) | Da Git Bash a Claude Code; sin él usa PowerShell. Windows 10 1809+, 4 GB RAM. |
| Verificar | `claude --version`, `claude doctor` | `doctor` solo lee. `claude update` actualiza. |
| Iniciar sesión | `claude` → navegador | Plan Pro, Max, Team, Enterprise o Console (el plan gratis no incluye Claude Code). Credenciales en `%USERPROFILE%\.claude\.credentials.json`, protegidas por el perfil del usuario. |
| Token (opcional) | `claude setup-token` | Token OAuth de 1 año para uso sin navegador; no se guarda solo: se usa como `CLAUDE_CODE_OAUTH_TOKEN`. |

Cómo lo hace la app: «Abrir inicio de sesión» abre una consola visible con `claude` (el usuario entra en el
navegador, pulsa Enter y escribe `/exit`). «Generar token» abre una consola con `claude setup-token`; el token
pegado en Ajustes se guarda **cifrado con DPAPI** (ligado al usuario de Windows) en
`%APPDATA%\DevEyesStudio\claude_token.dpapi`, nunca en el proyecto, y el servidor lo pasa a los subprocesos de
`claude` como `CLAUDE_CODE_OAUTH_TOKEN`. «Probar conexión» hace `claude -p` mínimo (medido: Sonnet, 1.75 s,
481 tokens de entrada y 9 de salida) y muestra modelo, tiempo y tokens. Detección del CLI: ruta de Ajustes,
`DEVEYES_CLAUDE_CLI`, PATH, `%USERPROFILE%\.local\bin`, npm (`%APPDATA%\npm`), WinGet Links y la extensión de VS Code;
si hay varias, se elige cuál usar.

### 4.2 Pruebas

`python -m unittest videostudio.ajustes.tests.test_ajustes` (18 pruebas, ~1 s, subprocess y Claude simulados:
config y entorno, lectura de la ruta en `cli_claude`, requisitos pip, ffmpeg faltante o viejo, estado y prueba del
CLI, consola de login, catálogo oficial, salida en vivo con un proceso real inofensivo, confirmación obligatoria y
una instalación a la vez, token DPAPI, uso por día y proyecto, brief del chat, turno sin video y sincronización).

### 4.3 Pendientes

- ~~`DEVEYES_ESFUERZO_AJUSTE`, `DEVEYES_ENCODER`, `DEVEYES_ESCALA_PREVIEW` y `DEVEYES_IDIOMA` no se leían~~: conectados el
  30-sep-2026 (ver `docs/plan-formato.md` §9, punto 9; pruebas en `pipeline/tests/test_entorno.py`).
- Cancelar corta la tarea en el siguiente paso del pipeline y detiene sus `ffmpeg`/`claude` (si hay varias tareas a
  la vez, solo los que mencionan la carpeta del proyecto).
- ~~El turno del chat con Haiku gasta ~1k tokens de razonamiento~~: el chat ahora es una sesión de Sonnet con
  `--effort low` (0 tokens de razonamiento medidos, ver §3.1).

## 5. Carpeta de un proyecto

```
proyectos\<nombre>\
  proyecto.json        nombre, medios (ruta, rol, si se copió), fechas
  media\               archivos subidos desde el navegador
  chat.json            conversación con la IA y brief
  chat.history\        conversaciones archivadas con «Nueva conversación»
  ia\                  carpeta de trabajo de la sesión de Claude: plan.json (editable), plan_nuevo.json
  cuestionario.json    brief que usa el plan (lo llena el chat)
  analisis.json        análisis completo (+ analisis.llm.json, mosaicos\, .cache_analisis\)
  plan.json            versión actual del plan
  plan.history\        v001_generar.json, v002_ajuste.json… e indice.json
  salidas\             preview.mp4, final.mp4, sus .render.json y miniatura.jpg (tarjeta de Inicio)
  estado.json          progreso de la tarea en curso (lo lee la interfaz)
```

### 5.1 Medios: tipo, rol y «¿Cómo te gustaría usarlo?» (30-sep-2026)

**Bug corregido:** «no me deja poner más de una imagen y las toma como logo». Toda imagen entraba con el rol
`logo` por su extensión (`EXT["logo"] = png/jpg/webp`) y `agregar_medio` borraba el logo anterior («un solo logo»):
cada imagen nueva sustituía a la anterior. Además, dos subidas con el mismo nombre de archivo se pisaban en `media\`.

Cada medio de `proyecto.json` es `{ruta, nombre, tipo, rol, nota, rol_origen, bytes, copiado, agregado}`:

| tipo | roles (el primero es el de defecto) |
|---|---|
| `video` | `video` (gameplay / toma) |
| `audio` | `musica`, `voz`, `efecto` |
| `imagen` | `imagen`, `logo`, `fondo`, `personaje`, `marca_agua` |

- Se pueden agregar varios archivos de cada tipo. El nombre del archivo solo sugiere un rol (p. ej. «logo…» → logo si
  aún no hay logo; «fondo/bg» → fondo; «voz/narración» → voz). Queda `rol_origen: "sugerido"` y se puede cambiar.
  Ninguna otra imagen se vuelve logo.
- `nota`: texto libre del usuario (máx. 600 caracteres; vacío = la IA decide).
- Migración al leer (`Proyecto.meta`): los medios viejos `{rol: video|musica|logo}` reciben `tipo` y `nota: ""`.
  `video` y `musica` conservan su valor, así que `medios("video")` y `medios("musica")` siguen funcionando.
- Alias: videos A, B…; música M1…; imágenes: la primera con rol logo es `logo` y las demás `img1`, `img2`…; voces
  `voz1`…; efectos `sfx1`…. `cuestionario_para_claude()` manda `logo` (solo si hay una imagen con rol logo) y
  `imagenes {img1: ruta…}`, y `integracion.preparar_plan` las agrega a `fuentes`. El gusto solo trata como logo al
  alias `logo` (o a su misma ruta). Sin logo, el gusto no pone apertura, cierre ni marca de agua con logo.
- Motor: una toma puede tener de `fuente` una imagen fija (`inicio: 0`, con `zoom`/`movimiento` para Ken Burns). Se
  recorta para cubrir el cuadro. Cualquier `imgN` también sirve como overlay `{"imagen": "img1"}`.
- API: `PATCH /api/proyectos/{pid}/medios {ruta, rol?, nota?}` cambia el rol o la nota y deja el evento
  `medio_actualizado`. `POST …/medios` y `POST …/subir` aceptan `nota`.
- Interfaz: en el editor, un clic en la tarjeta de un medio abre su rol y su nota (se guardan solos). La tarjeta
  muestra el rol y un ✎ si tiene nota. En «Nuevo video con IA» / «Regenerar con IA», debajo del chat aparece la
  lista «Archivos del proyecto» con rol y nota.

**Contrato para la IA:** `pipeline.proyecto.medios_para_ia(proy) -> list[dict]`. Cada elemento es
`{alias, tipo, rol, rol_texto, nota, nombre, ruta, duracion, n_escenas, bpm, res}`, en el orden del proyecto
(`duracion`, `n_escenas` y `bpm` salen del análisis si existe; `res` de las imágenes, con PIL). El chat lo usa en
`_medios_txt`. `analysis.compacto.compactar(analisis, medios=None)` añade `rol` y `nota` a videos y música, y
agrega `imagenes` y `audios` (voz y efecto) del proyecto. Sin `medios`, los lee del proyecto de
`analisis["carpeta_salida"]`.

**Evento para la conversación:** al cambiar el rol o la nota, `server._evento_medio` llama a
`Chat(p).agregar_evento(texto, clave="medio:<ruta>", icono="✎", tipo_evento="medio_actualizado",
medio={alias, nombre, tipo, rol, nota}, cambios={campo: [antes, después]})`. El evento queda pendiente para el
siguiente mensaje, y los cambios seguidos del mismo archivo se juntan en uno. El texto siempre describe el estado
completo, por ejemplo: «El usuario actualizó el archivo img3 «marca_demo.png»: rol logo; cómo usarlo: «…»».

Pruebas: `python -m unittest videostudio.pipeline.tests.test_medios` (8). Prueba en el navegador (puerto 8770,
copia de la Prueba de fuego 2): `…\scratchpad\studio_medios\e2e.mjs` y `capturas\01…07_*.png`.

## 6. Pipeline por línea de comandos

```powershell
python -m videostudio.pipeline crear "Mi tráiler"
python -m videostudio.pipeline agregar Mi_tráiler "C:\...\gameplay.mp4" "C:\...\musica.wav" "C:\...\logo.png"
python -m videostudio.pipeline cuestionario Mi_tráiler respuestas.json
python -m videostudio.pipeline generar Mi_tráiler            # análisis + plan + validación + preview
python -m videostudio.pipeline ajustar Mi_tráiler "baja los textos"
python -m videostudio.pipeline deshacer Mi_tráiler
python -m videostudio.pipeline historial Mi_tráiler
python -m videostudio.pipeline validar Mi_tráiler
python -m videostudio.pipeline preview|final Mi_tráiler [--forzar]
```

Desde Python: `from videostudio.pipeline import Proyecto, ejecutar` (ver el docstring del paquete).

### 6.1 Validación y reintento

Tras el plan (o un ajuste) se hace lo siguiente:

1. **Preparación** sin LLM (`integracion.preparar_plan`): fuentes y datos de música desde el análisis,
   `primer_beat` = primer downbeat (3 decimales) y recorte.
2. **Validación** con el motor (schema + reglas) y con el análisis (`validar_plan_con_analisis`).
3. **Reparaciones deterministas** (sin tokens): si `proyecto.duracion` no coincide con la suma real del
   timeline, se corrige; si una toma se sale del final de su fuente, se adelanta su `inicio`.
4. Si quedan errores, se hace **1 reintento con Claude** mediante un JSON Patch de corrección con la lista
   de errores. Si sigue fallando, la tarea termina con los errores a la vista.

`validar_plan_con_analisis(plan, analisis, cuestionario)` devuelve `(errores, avisos)`:

- **Errores:** la toma se sale del video, una fuente no existe o no es video, o la toma cae en un tramo
  que el cuestionario pide evitar.
- **Avisos:** la toma cae en un tramo estático o negro, repite un tramo ya usado, o un tramo de música
  pasa del final de la pista o mezcla rejillas de BPM.

También está disponible en el motor: `python -m videostudio.engine validar plan.json --analisis analisis.json`.

### 6.2 Integraciones resueltas (pendientes del informe del cerebro)

- **`compas_desde`:** el motor ya calcula `primer_beat + compás × s_compás`. El pipeline fuerza siempre
  `musica.primer_beat` = primer downbeat del análisis, que es el "compás 0" que se le dice a Claude.
  `en_compas` cuenta desde el segundo 0 de la salida. Además, `_comun.md` ahora aclara que un tramo de
  otra pista con otro BPM va en segundos.
- **Recorte exacto:** resuelto (29-sep-2026). El schema acepta `recorte` entero, `[izq, arriba, der, abajo]` o
  `"w:h:x:y"`, y el pipeline traduce el crop del análisis sin aproximar: entero si es simétrico (±2 px), la
  lista exacta si no (`engine/recorte.py: desde_crop`).
- **Duración:** `_comun.md` decía "menos el traslape de las transiciones", pero el motor no resta nada.
  Se corrigió el texto.

## 7. Motor: cambios y números

| Cambio | Antes | Ahora |
|---|---|---|
| Codificación final (`auto` = NVENC) | p6, `-cq 18 -b:v 0` → **159 MB** | p5, CQ 25, VBR con tope de 9 Mb/s a 1080p, lookahead, AQ temporal, B-frames como referencia → **76.6 MB** en 24 s. SSIM 0.9925 contra la v2.1 hecha a mano |
| Alternativa `codec: "libx264"` | — | CRF 18 slow: 71.8 MB en 91 s (SSIM 0.9935); medium: 73.8 MB en 65 s |
| Vista previa `--preview` | no existía | 960x540 (escala 0.5), tomas libx264 veryfast, final NVENC p2, caché en `.cache/render/preview`. Tráiler v2.1 en frío: **31.6 s**, contra 128.5 s del render completo |
| Unión | un solo `base.mp4` que se rehacía completo (~42 s) | Racimos: las tomas sin transición se usan tal cual; cada par unido por xfade se renderiza aparte (en paralelo) y se cachea. La base es una lista de concat. Cambiar el zoom de una toma: unión **0.0 s** y total 30 s (antes 66 s) |
| Progreso | — | `render(..., progreso=cb)` informa por etapa; la pasada final lee `-progress` de ffmpeg |

Tabla medida con `ejemplos/trailer_v2_1.plan.json` (81 s) en la laptop (i5-12450H, RTX 3050):

| Codificador final | Tamaño | Tiempo pasada final | SSIM contra `Trailer.mp4` |
|---|---|---|---|
| NVENC p6 cq18 (antes) | 159.1 MB | ~26 s | 0.9929 |
| NVENC p7 cq23 tope 12M | 97.7 MB | 24 s | 0.9929 |
| **NVENC p5 cq25 tope 9M (por defecto)** | **76.6 MB** | **24 s** | 0.9925 |
| libx264 CRF 18 medium | 73.8 MB | 65 s | 0.9931 |
| libx264 CRF 18 slow | 71.8 MB | 91 s | 0.9935 |

Nota: el tiempo de NVENC incluye los filtros de la pasada final (overlays, eq y viñeta, que corren en la
CPU), no solo el codificador.

Uso: `python -m videostudio.engine render plan.json --preview` escribe `plan.preview.mp4`. Con `--escala`
se usa otra escala.

### 7.1 Blindaje: nunca perder el trabajo de la IA, errores amigables y «Reintentar sin IA» (5-oct-2026)

Contrato para el **agente del chat** (lo muestra el chat) y para el centro de tareas.

**Qué hace el pipeline** (`pipeline/pasos.py`, `pipeline/recuperar.py`, `pipeline/errores.py`):
- En cuanto llega el plan de la IA (generar en la sesión del chat o llamada suelta; ajustar en el chat o suelto) se
  guarda tal cual en `<proyecto>/ia/recuperable.json` (más una copia con fecha `ia/plan_ia_<fecha>.json`, se quedan
  las 10 últimas), ANTES de normalizar, aplicar gusto, validar, guardar versión y renderizar.
- Si después falla un paso de la app, la tarea termina con `estado.json`:
  `{"ok": false, "error": "<mensaje amigable en español>", "error_tecnico": "<Tipo: detalle>", "error_id": "a1b2c3d4e5",
  "recuperable": true|false, "cancelado": bool, "traza": "...", "pasos": [...], "log": [...]}`.
  `recuperable: true` = el plan de la IA quedó guardado y se puede retomar **sin gastar tokens**.
- Cada error (menos las cancelaciones) se anota en `%LOCALAPPDATA%\DevEyesStudio\logs\errores.jsonl`
  (o `$DEVEYES_LOG_DIR`), una línea JSON con id, fecha, proyecto, tarea, paso, tipo, mensaje, amigable y traza completa.
- Al terminar bien, `recuperable.json` se borra (las copias con fecha se quedan).
- Al retomar no se vuelve a llamar a Claude: se completa/normaliza el plan guardado, se aplica gusto, se repara y
  valida SIN el reintento con Claude, se guarda la versión («plan inicial (retomado sin volver a llamar a la IA)») y se
  hace la vista previa. Si la versión ya se había guardado (`fase: "render"`), solo se rehace la vista previa.

**Endpoints**

| Ruta | Respuesta | Uso en el chat |
|---|---|---|
| `GET /api/proyectos/{pid}/estado` | además de lo de siempre: `error` (amigable), `error_tecnico`, `error_id`, `recuperable`, `cancelado`, `sugerencia` | si `ok === false && recuperable`, mostrar el botón **«Reintentar sin volver a llamar a la IA»** junto al mensaje |
| `GET /api/proyectos/{pid}/recuperable` | `{recuperable, tarea, fase, fecha, copia}` | al abrir el proyecto (p. ej. tras cerrar la app a media tarea) |
| `POST /api/proyectos/{pid}/reintentar` | `{ok, tarea, fase, fecha}` · 404 si no hay nada guardado · 409 si hay tarea | el botón; luego vigilar `/estado` como cualquier tarea (`estado.retomada_sin_ia = true`) |
| `GET /api/proyectos/{pid}/soporte` | `{texto}` | botón **«Copiar detalles para soporte»** (código, tarea, pasos, mensaje técnico, traza, ruta del log y últimas líneas) |

Mensajes: `errores.mensaje_amigable(exc)` explica qué pasó y qué hacer, sin nombres internos («'tipo'», «NoneType»).
Si la tarea fue `recuperable`, el mensaje termina con «Usa «Reintentar sin volver a llamar a la IA» (no gasta tokens)».

### 7.2 Render: calidad, tiempo estimado, cola por plataforma y cancelar (5-oct-2026)

Contrato para el **agente del editor** (la UI la hace él). Detalles del motor: `docs/rendimiento.md`.

| Ruta | Cuerpo / respuesta |
|---|---|
| `GET /api/render/presets` | `{calidades: {rapida, normal, maxima: {nombre, nota, modo}}, plataformas: {youtube, shorts, tiktok, reels, instagram_1x1, linkedin, whatsapp, evento, original: {nombre, formato, lufs, audio_kbps, maxrate_mbps?, alto_max?, mb_max?, calidad_min?, nota}}, por_defecto}` |
| `GET /api/proyectos/{pid}/estimar?calidad=normal&preview=false` | `{modo, segundos, frio_s, tomas, tomas_nuevas, segundos_final_nuevos, duracion, nvenc}` (con la caché actual; se recalibra solo con cada render) |
| `POST /api/proyectos/{pid}/tareas/final` | `{calidad?: "rapida"\|"normal"\|"maxima", plataforma?: id, forzar?}` |
| `POST /api/proyectos/{pid}/tareas/lote` | `{trabajos: [{plataforma?, formato?: "16:9"\|"9:16"\|"1:1"\|"4:5", calidad?, nombre?}], calidad?}`; avance en `estado.lote = [{trabajo, estado: en_cola\|renderizando\|listo\|error, pct, etapa, salida, error, calidad, segundos}]`; salidas en `<proyecto>/salidas/<plan>_<plataforma>[_<formato>]_<calidad>.mp4` |
| `POST /api/proyectos/{pid}/cancelar` | `{ok, procesos_detenidos, detalle?}`; **nunca responde 500**. Detiene ffmpeg, navegadores headless de escenas y libplacebo de la tarea; el estado queda `error: "Cancelaste la tarea."`, `cancelado: true` |

UI sugerida: selector **Rápida · Normal · Máxima** junto a «Exportar» con el tiempo estimado debajo («≈ 45 s»,
pedido a `/estimar` al abrir el menú y tras cada cambio del plan) y una nota: Rápida = borrador (GPU, archivo más
pesado), Normal = recomendada (GPU), Máxima = mejor imagen y menor peso (CPU, tarda más). «Evento» fuerza Máxima. La
cola: casillas por plataforma (YouTube, TikTok, Reels, WhatsApp, LinkedIn, Evento) y/o formato (16:9, 9:16, 1:1),
un botón «Renderizar N versiones» que llama a `/tareas/lote`, y una lista con el avance de `estado.lote`.
La cola propia del editor (`editor/salida.py`) puede seguir igual: el motor publica `engine.calidad.CALIDADES` y
`PLATAFORMAS` (que `presets()` ya lee); para que la calidad tenga efecto debe pasar `calidad=j["calidad"]` y
`plataforma=j["plataforma"]` a `engine.render.render(...)`.

## 8. Prueba de fuego (29-sep-2026)

Proyecto: `proyectos\Prueba_de_fuego_OBRA_MAESTRA`. Material: A = grabación 103013 (872.6 s),
B = grabación 104051 (309.8 s), M1 = Level BGM (120 BPM), M2 = Menu BGM (80 BPM) y el logo.
Cuestionario: `respuestas_prueba.json` (épico, 80 s, mensaje clave al centro en amarillo, textos en la
barra inferior, cierre PRÓXIMAMENTE, evitar `A 2:21-2:42`, que es el anuncio de garrafones y se ubicó
viendo los cuadros).

| Paso | Resultado |
|---|---|
| Análisis (en frío) | 37.9 s: A tiene 136 escenas y 317 segmentos; B, 70 escenas y 100 segmentos; M1, 120 BPM; M2, 80 BPM. Unos 2.7k tokens para Claude. Con caché tarda 0.4 s |
| Plan (`claude -p`, Sonnet) | **1 llamada, 94 s: 18,016 tokens de entrada (escritura de caché) + 2 sin caché, y 13,063 de salida.** Equivale a 0.20 USD de API (con licencia no se cobra) |
| Validación | **Válido a la primera**: 0 errores, 0 reparaciones, sin reintento. 2 avisos por tramos repetidos. Respetó el tramo a evitar y dejó una `_nota` explicándolo |
| Vista previa (en frío) | 45.1 s en 960x540, 26 MB (tomas 22 s, unión 2.9 s, audio 7.3 s, final 12.5 s) |
| Ajuste real "haz el clímax más rápido" | **1 llamada, 6.4 s: 4,401 tokens de entrada (caché) y 526 de salida** (0.023 USD equivalentes). El patch subió la velocidad de la serie del clímax a 1.5 |
| Vista previa tras el ajuste | **12.7 s** (8 tomas nuevas, 2 racimos nuevos y el resto desde caché) |
| Render final 1080p (en frío) | **114 s, 78.9 MB**, 2400 cuadros, 80.0 s, −13.8 LUFS (tomas 58 s, unión 13.8 s, audio 6.7 s, final 35 s) |

Comparación de 6 cuadros con la v2.1 hecha a mano: `salidas\comparacion_6_cuadros.png`.

**Calidad subjetiva:** estructura, ritmo, look, letterbox, flashes y mensaje clave (NUNCA JUGARÁS / EL
MISMO NIVEL / DOS VECES, al centro y en amarillo, en el drop) están bien resueltos. Sin embargo, todavía
**no llega a la v2.1**:

- Los textos de la barra salen chicos (64 px contra 130 en la v2.1) y el mensaje clave también (150 contra 250).
- El logo del cierre es pequeño (520 px contra 1150), sin resplandor y sin el título "OBRA MAESTRA".
- No hay marca de agua.
- Usa casi solo el video A: B aparece poco y hay poca variedad de escenarios (tormenta, noche).

Son decisiones de "gusto" que conviene fijar en `plan_epico.md`: tamaños mínimos por estilo, bloque de
cierre con logo grande, resplandor y título, marca de agua, y repartir tomas entre las fuentes.

## 9. Prueba de fuego 2 (29-sep-2026, tras la integración)

Proyecto clonado: `proyectos\Prueba_de_fuego_2_OBRA_MAESTRA` (mismo material, mismo cuestionario y la misma
instrucción de ajuste que la prueba 1). Claude CLI real, Sonnet (`claude-sonnet-5-5`), `--effort medium`.

| Paso | Prueba 1 | Prueba 2 |
|---|---|---|
| Plan: tokens de entrada (escritura de caché) | 18,016 | **17,487** |
| Plan: tokens de salida (de ellos, razonamiento) | 13,063 (9,746) | **17,987 (14,334)** |
| Plan: JSON visible (salida − razonamiento) | ~3.3k tokens, 12 overlays, 0 efectos | ~3.65k tokens, 31 overlays + efectos |
| Plan: tiempo / equivalente API | 94 s / 0.20 USD | 128 s / 0.25 USD |
| ¿Válido a la primera? | sí | **sí** (0 errores, 0 reparaciones, 0 avisos) |
| "Gusto" aplicado por la app (sin tokens) | — | look, letterbox, apertura con logo, cierre con logo 1150 px + título + PRÓXIMAMENTE en 74.0 s, marca de agua 3-72 s, 3 tamaños ajustados |
| Ajuste "haz el clímax más rápido" | 4,401 entrada · 526 salida · 6.4 s | 5,781 entrada · 1,190 salida (1,035 razonamiento) · 12.8 s · válido |
| Vista previa tras el plan / tras el ajuste | 45.1 s / 12.7 s | 32.5 s / 25.6 s |
| Render final 1080p (caché fría de tomas) | 114 s, 78.9 MB | **186.7 s, 82.7 MB** (tomas 91 s, unión 55 s por las transiciones del catálogo, audio 4 s, final 35 s), 80.0 s, −13.6 LUFS |
| Tomas por fuente | A casi todo | **A 39 · B 37** (el modelo ya alternó; la app no tuvo que repartir) |

Salida: `salidas\final.mp4`. Mosaico de 8 cuadros (v2.1 a mano · prueba 1 · prueba 2):
`proyectos\Prueba_de_fuego_2_OBRA_MAESTRA\salidas\comparacion_8_cuadros.png`.

**Evaluación honesta.**
- Lo que se cerró frente a la v2.1: apertura con logo grande, resplandor y PRESENTA; palabras de la barra a
  130 px (SALTA, CONSTRUYE, SUPERA...); mensaje clave al centro a 200-250 px con "DOS VECES" en amarillo; cierre
  con logo de 1150 px, "OBRA MAESTRA" y "PRÓXIMAMENTE" sobre fondo desenfocado; marca de agua; reparto
  A/B y escenarios variados (tormenta, atardecer, día); efectos con criterio (impacto en el drop y en el clímax,
  `climax_gamer` a 0.6, rgb_split en los congelados, transiciones pixel_disolver/glitch/zoom_blur). Visualmente
  el mosaico ya se parece a la v2.1.
- Lo que no: **la salida no bajó** (subió de 13k a 18k tokens). El JSON visible es parecido (~3.6k); lo que
  creció es el razonamiento (9.7k → 14.3k), probablemente por el catálogo de efectos y las reglas nuevas, aun con
  `--effort medium`. Los estilos por nombre y los bloques automáticos sí evitaron escribir estilos, cierre y
  logos, pero el modelo usó ese margen para un plan más rico (31 overlays contra 12). Siguiente paso sugerido:
  probar `DEVEYES_ESFUERZO_PLAN=low` (no se hizo para respetar "una llamada de plan").
- El ajuste duplicó la serie del clímax (cortes de 0.25 s, 8 cuadros) y dejó 16 avisos de tramos repetidos:
  válido pero frenético y repetitivo.
- Faltan momentos de "contenido" que la v2.1 sí tiene (menús de sobres/cartas, construcción de la casa): el
  análisis no describe las escenas (`desc` vacío), así que el modelo no sabe qué segmento es un menú.
- "¿LISTO PARA / LA OBRA?" salió en blanco las dos piezas (en la v2.1 la segunda va en acento).
- El render final es más lento (187 s contra 114 s) por las transiciones del catálogo y `climax_gamer`.

## 10. Prueba de punta a punta (30-sep-2026, cierre de la integración)

Edge headless (CDP) a 1366x768 contra un servidor de prueba en el puerto 8768, con una copia de
`Prueba_de_fuego_2_OBRA_MAESTRA` en la carpeta temporal (`DEVEYES_PROYECTOS` y `DEVEYES_CONFIG` apuntando ahí).
Script y capturas: `…\scratchpad\studio_cierre\e2e.mjs` y `…\studio_cierre\capturas\01…10_*.png`.

| Paso | Resultado |
|---|---|
| Inicio → clic en la tarjeta del proyecto | Se abre el editor en `#workspace` (135 clips en la línea de tiempo), Inicio oculto, nombre en la barra, `#p=` en la URL, sin scroll de página |
| Reproducir 3 s con la barra espaciadora | Avanzó 3.0 s; pausa con espacio |
| Clic en un texto de V2 → escribir en el Inspector → Ctrl+Z | El plan cambia a «PRUEBA E2E» y Ctrl+Z lo regresa; el visor también (antes se quedaba con el texto escrito: corregido) |
| Ctrl+K con el foco en el chat; espacio y S dentro del chat | Abre la pestaña Asistente IA; espacio y S se escriben en el chat, no reproducen ni dividen |
| Ajuste real «pon el texto final en amarillo» | 46 s (Haiku + Sonnet). El chat emitió `deveyes:plan-cambiado` y el editor recargó (hash nuevo); «PRÓXIMAMENTE» quedó con `color: #FFD23F`. El chip «Deshacer» también emite el evento y recarga |
| I en 10 s, O en 13 s → Vista previa | Render del rango `[10, 13)` y reproducción en el visor |
| Exportar ▾ → Premiere / DaVinci | «Listo y verificado» (`validacion.ok = true`, 0 errores; 1 aviso conocido: el adaptador FCPXML de OTIO no relee todo el FCPXML) |
| Consola del navegador | Sin errores (el único 404, `favicon.ico`, se resolvió con un ícono en línea) |

