# Sistema de diseño de Dev-eyes Studio

**Fecha:** 30-sep-2026 · **Archivos:** `videostudio/app/static/tokens.css` (tokens y componentes), `app.css`,
`chat.css`, `editor.css`, `vendor/lucide/lucide.js` (iconos) y `vendor/inter/` (tipografía).

Los usuarios son editores y gente de marketing, no programadores. Los referentes son CapCut para escritorio,
Premiere Pro, DaVinci Resolve y Descript. El objetivo es manejar líneas de tiempo con muchas pistas y tareas
pesadas sin saturar al usuario.

## 1. Propuesta (antes de implementar)

Salió de la metodología del skill **ui-ux-pro-max**:
- `--design-system "video editor creative tool dark professional timeline" --density 8 --motion 3`;
- búsquedas `--domain color`, `ux` e `icons`.

### Lo que dijo la base del skill y cómo se aplicó

| Tema | Resultado del skill | Decisión |
|---|---|---|
| Estilo | **Dark Mode (OLED)**: alto contraste, baja emisión de blanco, foco visible y movimiento reducido | Tema oscuro neutro (grafito, sin tinte azul) para no alterar la percepción del color del video, como Resolve y Premiere |
| Paleta | Producto «Short Video Editor»: primario `#EC4899`, acento `#2563EB`, fondo `#0F172A`, tarjeta `#192134`, borde `rgba(255,255,255,.08)`, anillo de foco = primario | Se tomó la estructura (fondo, tarjeta, apagado, borde translúcido, anillo = acento). Se usa **un solo acento**, el ámbar de la marca (`#F5B82E`), porque el pedido es de un acento y el logo ya es ámbar. El azul queda solo como color de información |
| Tipografía | **Inter / Inter** («dark, cinematic, technical, precision… high-end productivity apps») | Inter variable incluida en la app (OFL, sin internet). Respaldo: Segoe UI Variable. Los números tabulares van en timecodes y duraciones |
| Densidad | Dial 8 = «Dense / Dashboard», escala de 8-32 px | Retícula de 4 px, controles de 28 px y paneles compactos |
| Movimiento | Dial 3 = sutil (micro-interacciones de 120-180 ms) | Transiciones de 120-180 ms, sin animaciones decorativas; `prefers-reduced-motion` las apaga |
| Iconos | «No emojis as icons (use SVG: Heroicons/Lucide)»; un solo estilo por superficie; si un ícono va sin texto, lleva nombre accesible | Un solo set: **Lucide** (ISC, trazo de 2 px, 24x24) incluido localmente. Se quitaron los emojis de la interfaz |
| UX | *Progress Indicators*, *Toast 3-5 s*, *Empty States con acción*, *Focus States visibles*, *Content Jumping (reservar espacio)*, *Keyboard Navigation*, *Reduced Motion* | Centro de tareas con progreso y tiempo estimado; toasts de 4.5 s (los errores duran más y tienen acción); estados vacíos que enseñan; anillo de foco ámbar; skeletons de tamaño fijo |

### Paleta (tema oscuro; contraste AA medido)

| Token | Valor | Uso | Contraste |
|---|---|---|---|
| `--bg-0` | `#0E0F11` | Fondo de la app y alrededor del visor | — |
| `--bg-1` | `#16171A` | Paneles | — |
| `--bg-2` | `#1D1F23` | Cabeceras, campos, tarjetas | — |
| `--bg-3` | `#26282D` | Hover y controles | — |
| `--bg-4` | `#30333A` | Presionado y activo | — |
| `--tx-1` | `#ECEDEF` | Texto principal | 15.3:1 sobre `bg-1` |
| `--tx-2` | `#A9ACB4` | Texto secundario | 7.9:1 |
| `--tx-3` | `#8B8F98` | Pistas y marcadores de posición | 5.5:1 (4.6:1 sobre `bg-3`) |
| `--ac` | `#F5B82E` | Acento único: acción principal, selección y foco | 10.1:1; texto encima `#17130A`, 10.4:1 |
| `--ok` / `--warn` / `--err` / `--info` | `#3DD68C` / `#F5A524` / `#FF6B70` / `#6AA8FF` | Solo estados | ≥ 6:1 |
| `--playhead` | `#FF4D5E` | Cabezal de la línea de tiempo | — |

**Colores por tipo de clip:** se usan igual en la línea de tiempo, la biblioteca y el inspector. El texto blanco
queda en ≥ 5:1 sobre todos.

| Tipo | Color |
|---|---|
| Video | `#2D5F99` |
| Texto | `#7447B0` |
| Imagen | `#2A756B` |
| Efecto | `#9E3C5F` |
| Música | `#22694A` |
| Sonido | `#8F5B1F` |
| Voz | `#24657F` |
| Destello | `#6B6E75` |
| Transición | Ámbar rayado |

### Tipografía y espaciado

- **Escala:** 11 / 12 / 13 (base) / 15 / 18 / 22 px, con interlineado de 1.45.
  - Es una herramienta densa de escritorio, así que la base es de 13 px como en Premiere, no los 16 px de la web.
  - El texto de lectura nunca baja de 12 px. Los 11 px quedan para rótulos en mayúsculas y la línea de tiempo.
- **Pesos:** 400 texto · 500 controles · 600 títulos y botones · 700 cifras destacadas.
- **Espacios:** 4 / 8 / 12 / 16 / 24 / 32 px.
- **Radios:** 4 (clips y chips) / 6 (controles) / 10 (tarjetas) / 14 (modales).
- **Sombras:** tres niveles.
- **Controles:** 28 px de alto (compactos) y 32 px en formularios.

### Layout

```
┌ Barra única (44 px): Inicio · Archivo · nombre del proyecto · [Simple|Avanzado] ·· guardado · tareas · IA · Versiones · Vista previa · Exportar · ? · ⚙
├ Biblioteca (Medios, Texto, Efectos, Transiciones, Audio, Animar) │ Visor (área segura, guías y zoom) + transporte │ Inspector | Asistente IA
├ Barra de la línea de tiempo (34 px): herramientas V/C/T · imán/ripple · dividir, copiar y borrar · zoom · altura de pistas
└ Línea de tiempo: cabeceras con candado, ojo o silencio, solo y asa de altura · regla y cabezal muy visibles
```

### Tres decisiones clave

1. **Una sola barra superior.**
   - La barra de la app y la del editor se fusionan: las acciones globales (tareas, IA, Versiones, Vista previa y
     Exportar) quedan arriba a la derecha.
   - Las herramientas de edición bajan a una barra propia de la línea de tiempo, como en CapCut y Resolve.
   - A 1366x768 se ganan 40 px para el visor y la jerarquía queda clara: arriba el proyecto, abajo la edición.
2. **Modo Simple y modo Avanzado** (divulgación progresiva; skill: *Progressive disclosure*, «Overwhelm upfront»).
   - Simple, el modo por defecto para marketing, oculta ripple, rango I/O, calidad del visor, fotogramas clave y
     las secciones avanzadas del inspector.
   - Avanzado muestra todo.
   - El interruptor está siempre visible en la barra y se recuerda.
3. **Centro de tareas no bloqueante.**
   - Cubre el análisis, la IA, las vistas previas (incluidos los proxies), el render, la exportación, las
     subidas y las instalaciones.
   - En la barra hay un indicador con anillo de progreso y contador.
   - Al abrirlo muestra un panel con el progreso, el tiempo estimado y el botón Cancelar de cada tarea.
   - Al terminar, avisa con un toast con acción. Si la ventana está en segundo plano, usa además la notificación
     del sistema y el título de la pestaña.
   - Ninguna tarea larga usa modales. Mientras carga algo, se ven skeletons del mismo tamaño que el contenido.

## 2. Componentes (en `tokens.css`, reutilizables en toda la app)

| Componente | Clases / uso | Estados |
|---|---|---|
| Botón | `.btn` (secundario por defecto), `.btn.primario` (acento, uno por zona), `.btn.fantasma`, `.btn.peligro`, `.chico`, `.grande`; en el editor `.bt` / `.bt.acento` | hover (`bg-4`), activo (se hunde 0.5 px), foco (anillo ámbar de 2 px con separación), deshabilitado (45 %, `not-allowed`) |
| Botón de ícono | `.icono-btn`, `.ib` (28 px). Siempre con `aria-label` (se genera del `title`) | `.on` / `aria-pressed="true"` = acento suave |
| Campo | `input`, `select` (flecha propia), `textarea` de 28 px (32 px en formularios); `.ayuda-campo` para el texto de ayuda | hover (borde más claro), foco (borde ámbar + halo), deshabilitado |
| Deslizador | `input[type=range]`: pista de 4 px con el avance en ámbar (`--p`, lo pone `DEVEYES.pintarRango`) y tirador blanco | hover (el tirador crece), foco (anillo) |
| Interruptor | `.interruptor > input[type=checkbox]` | encendido = ámbar |
| Segmentado | `.segmentado > button[aria-pressed]` (Simple/Avanzado, S/M/L) | — |
| Pestañas | `.pestanas` / `.de-tabs` con `role=tablist`; en la biblioteca, una rejilla de 3 columnas; flechas ←/→ | activa = subrayado ámbar |
| Chip | `.chip`, `.chip.ac`, `.chip.ok`, `.chip.err`; `.chip-op` en el chat | — |
| Toast | `DEVEYES.toast(msg, tipo, {titulo, accion, ms})`: ícono por tipo, acción primaria y cierre; 4.5 s (error 12 s); `role=status/alert` | — |
| Tooltip con atajo | Automático: cualquier botón con `title="Texto (Ctrl+Z)"` muestra un tooltip propio con el atajo en `<kbd>`, también al llegar con Tab | aparece a los 450 ms; se oculta con Esc o al hacer clic |
| Modal | `<dialog>` nativo (foco atrapado, Esc) con `.dlg-cab`; `.dlg-chico` y `.dlg-grande` | entrada de 180 ms |
| Menú | `.menu-lista` (Archivo), `.menu-flotante` (⋯ de proyecto), `.de-menu` (contextual del editor) | ↑/↓ y Esc en Archivo y ⋯ |
| Panel plegable | `details.plegable > summary + .cuerpo` (inspector) | chevron que gira |
| Skeleton | `.skel` (tarjetas de Inicio) | brillo en movimiento; sin movimiento con `prefers-reduced-motion` |
| Progreso | `.barra > div`, `.barra.indet`, `.giro`, anillo del centro de tareas | — |
| Estado vacío | `.vacio-guia` (ícono, título, texto y acciones) | — |

**Iconos:**
- Un solo set: **Lucide** v0.460.0 (ISC). Son 96 íconos en `vendor/lucide/lucide.js`, con trazo de 2 px en 24x24.
- Uso: `DEVEYES.icono(nombre, tamaño)` o `<span data-ico="nombre" data-tam="16">`.
- Los tipos de clip usan máscaras CSS (`--ico-clip`), así que no agregan nodos al DOM de la línea de tiempo.
- Se quitaron los emojis de la interfaz: 🖼 ✺ ⚡ ✦ ♫ ♪ 🎙 📁 👋 ✨ ✎ ★ ⇄. En los mensajes del chat que vienen del
  servidor se traducen a íconos.

**Tipografía:** Inter variable (`vendor/inter/`, OFL), cargada con `@font-face` y `font-display: swap`, con
respaldo en Segoe UI Variable. Los timecodes usan Cascadia Mono o Consolas con cifras tabulares.

## 3. Qué cambió en cada pantalla

- **Inicio:**
  - Hero con dos acciones: **Crear con IA** (primaria) y **Nuevo proyecto**.
  - Buscador con ícono.
  - Tarjetas con skeletons mientras cargan.
  - Estado vacío con la acción para empezar.
  - Menú ⋯ con íconos que se maneja con el teclado.
- **Nuevo proyecto:** diálogo con el nombre y dos caminos (IA o en blanco). Ver `uso-app.md` §3.
- **Nuevo video con IA:** cabecera con ícono, «Abrir en el editor» y el chat nuevo.
- **Chat:** estilo asistente integrado:
  - La IA escribe texto con un ícono, sin burbuja.
  - El usuario va en una burbuja compacta a la derecha.
  - Los eventos son líneas discretas con ícono.
  - Hay sugerencias en chips encima del campo.
  - El compositor incluye el adjunto (ventana nativa), una pista de Enter y Shift+Enter y el botón de enviar.
  - Tras un cambio de la IA aparecen **Ver el resultado** y **Deshacer**.
  - El progreso se muestra en una tarjeta compacta con Cancelar y el aviso «puedes seguir editando».
- **Editor:**
  - Barra única.
  - Biblioteca con pestañas en rejilla y la nueva pestaña **Animar**.
  - Barra del visor con área segura, guías y zoom.
  - Transporte con play resaltado mientras reproduce.
  - Inspector con título de color y secciones plegables.
  - Barra de herramientas de la línea de tiempo.
  - Cabeceras de pista con candado, ojo, silencio, solo y asa de altura.
  - Clips con color e ícono por tipo.
  - Regla con subdivisiones y cabezal grande.
  - Estados vacíos que enseñan.
  - Modo Simple y modo Avanzado.
- **Centro de tareas:** reemplaza el chip de progreso de la barra y la barrita del transporte. Ver `uso-app.md` §3.
- **Ajustes:**
  - Navegación con íconos y un indicador ámbar en la sección activa.
  - Formularios de 32 px, con la ayuda de cada campo debajo.
  - Botón **Examinar…** con la ventana nativa.
  - Acciones primarias en ámbar.
- **Ayuda (?) y recorrido:**
  - La ayuda es un panel lateral con los atajos de la app y del editor, con buscador.
  - El recorrido tiene 4 pasos con foco sobre la zona (biblioteca, visor, línea de tiempo e IA/tareas), se puede
    saltar y se puede repetir desde la ayuda.

## 4. Accesibilidad y rendimiento

- **Foco visible:** anillo ámbar de 2 px en todos los controles (`:focus-visible`).
- **Navegación por teclado:**
  - Pestañas con flechas; menús con ↑/↓ y Esc.
  - Enlace «Saltar al contenido».
  - Tooltips también al llegar con Tab.
  - Toda la edición tiene atajo (ver la ayuda).
- **Nombres accesibles:** `aria-label` en los botones de solo ícono; `aria-pressed` en los interruptores;
  `role=tab/tabpanel`, `role=log` en el chat y `aria-live` en los toasts, el guardado y el resumen de tareas.
- **Contraste:** AA en todos los textos (tabla del §1).
- **Movimiento:** `prefers-reduced-motion` desactiva las transiciones y las animaciones.
- **Sin saltos de layout:** los skeletons y los estados vacíos ocupan el espacio final, el anillo de tareas es de
  tamaño fijo y la tipografía usa `font-display: swap` con respaldo métrico parecido.
- **Sin scroll de página** a 1366x768 ni a 1920x1080 (verificado en el recorrido).
- **Línea de tiempo** (78 clips, 135 elementos, Edge headless, misma máquina):
  - redibujo con la vista completa: **9.4 ms** de mediana (antes 14.5 ms);
  - con zoom 4x: 5.5 ms (antes 8.7 ms);
  - la interfaz reproduce a **61 fps**;
  - las cabeceras nuevas suman menos de 20 nodos por redibujo;
  - los íconos de los clips no agregan nodos.

## 5. Capturas

En `C:\Users\carlo\AppData\Local\Temp\claude\c--Users-carlo-Videos-<otro proyecto>\35167820-47cc-4ce9-ba57-c3c09acae1b6\scratchpad\studio_diseno\`:
- `antes\` y `despues\`: `inicio`, `nuevo_ia`, `editor` (con un clip y un texto seleccionados), `tareas` y
  `ajustes`, cada una en `_1366x768.png` y `_1920x1080.png`.
- Solo en `despues\`: `chat_editor`, `recorrido`, `tareas_real` (vista previa de un rango en curso) y
  `exportar_listo`, todas en 1366x768.

## 6. Pendientes

- ~~Integración de las escenas animadas~~: hecha en `editor_anim.js` (ver `editor.md` §2.1), con los componentes
  de este sistema (interruptor, deslizador, `.btn`, tarjetas, skeletons, Lucide y `--clip-escena`).
- No hay tema claro: el skill lo desaconseja para este estilo y los editores de video trabajan en oscuro.

## 7. Orden visual y paridad con Premiere (30-sep-2026)

Pedido: «menos desorden, submenús desplegables». Con el skill **ui-ux-pro-max** (*Progressive disclosure*,
*Overwhelm upfront*, *Content density*, ayuda en tooltips, un solo acento) se aplicó:

- **Biblioteca:** pestañas en una sola fila (la activa con nombre, las demás con ícono y tooltip), buscador global,
  categorías en acordeón con una sola abierta (se recuerda), Favoritos y Recientes arriba, tarjetas 16:10 uniformes
  de 72 px mínimo con el nombre en una línea y la descripción en el tooltip, 8 por categoría y «Ver más».
- **Panel Proyecto:** bandejas como carpetas plegables, vista de iconos o lista, orden y filtro en dos selectores
  compactos, contador de seleccionados al pie.
- **Herramientas:** paleta de 6 grupos con menú desplegable (selección · pista hacia adelante, rizo · rodillo,
  cuchilla, slip · slide, pluma, mano) en lugar de 9 botones sueltos.
- **Monitores:** segmentado Programa | Origen | dividido en la barra del visor; el origen tiene su propio transporte
  en azul (`--info`) para distinguirlo del programa (ámbar).
- **Secuencias:** pestañas finas (26 px) sobre la barra de la línea de tiempo.
- **Cabeceras de pista:** botón de destino V/A (azul cuando está activo), medidor vertical de 3 px y micrófono en A.
- **Espacios de trabajo:** segmentado en la barra de la app (Importar · Editar · Animar · Exportar).
- Colores nuevos solo de estado: marcadores (8 colores), mapa de contenido (clave verde, acción ámbar, neutro gris,
  EVITAR rojo rayado). Todo con tokens existentes.
- Capturas de antes y después: `docs/paridad-premiere-ae.md` §5.
