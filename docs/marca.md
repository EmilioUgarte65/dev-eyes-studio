# Kit de marca y plantillas de proyecto (`videostudio/marca`)

**Fecha:** 5-oct-2026 · Código: `videostudio/marca/{kit,plantillas,api}.py`, `marca/plantillas/*.json`,
`app/static/perfiles.js` · Pruebas: `python -m unittest videostudio.marca.tests.test_marca` (4).

## 1. Kit de marca (F1)

Menú del perfil › **Kit de marca** (o Archivo › Kit de marca). Dos pestañas: **Mi kit** (del perfil) y **Empresa**
(compartido). Contiene: nombre, logos (uno principal), colores (primario, secundario, acento, texto, fondo),
tipografías (títulos y texto: archivo .ttf/.otf del kit o nombre de una fuente de Windows), intro y outro (video o
imagen, con duración), marca de agua (activa, posición, ancho, opacidad), música (una por defecto), LUTs (.cube,
uno por defecto) y textos (cierre, llamado a la acción, eslogan). Se guarda solo al cambiar. Abajo se ve **lo que
recibe la IA**. «Videos nuevos usan»: Automático (mi kit; si está vacío, el de la empresa) · Solo mi kit · Empresa ·
Ninguno (preferencia del perfil `marca_origen`).

Archivos: `<perfil>\marca\kit.json` + `archivos\` y `<empresa>\marca\…`; se **copian** dentro del kit (autocontenido;
el mismo archivo dos veces no se duplica).

**Todo video nuevo lo usa** (`marca.aplicar_a_proyecto(proy)`, lo llama `POST /api/proyectos` y crear desde
plantilla): agrega como medios **por ruta** el logo principal (rol `logo`, nota «úsalo también como marca de
agua»), intro y outro (rol video/imagen con nota «va al inicio/final»), la música por defecto (rol `musica`); pone en
el cuestionario, si estaban vacíos, `color_principal` (acento o primario), `tipografia` (archivo de títulos),
`texto_cierre` y `cta`; y deja `<proyecto>\marca.json` con el kit usado. Así el «gusto» actual ya pone apertura,
cierre y marca de agua con ese logo y el color de acento, sin tocar `gusto.py`.

**Marca de un programa capturado** (9-nov-2026, `marca.desde_programa(carpeta, proy)`, lo llama la tarea «programa»
de `pipeline/pasos.py`): toma `<proyecto>\programa\marca_detectada.json` (videostudio/programa) y escribe
`<proyecto>\marca.json` encima del kit con que se creó el proyecto, **sin tocar el kit del perfil ni el de la
empresa**: colores hex válidos de la página (si no dio ninguno, el color saturado de su logo:
`_color_de_logo`), el logo como principal (si venía opaco sobre blanco, una copia `_sin_fondo.png`; si la página
tiene ícono + logotipo, el lockup `programa\logos\logo_compuesto.png`; nunca se agranda), tipografías solo si están
instaladas en Windows (`fuente_instalada`; las genéricas del navegador como Times New Roman no cuentan) y los textos
(cta, eslogan). Con `proy`, el logo del programa pasa a ser el logo del proyecto (el del kit del usuario queda como
imagen) y llena `color_principal` si estaba vacío.

## 2. Contrato para pipeline/gusto y la IA

```python
from videostudio import marca
marca.kit_actual()             # kit activo del perfil (o empresa) con rutas absolutas, o None
marca.kit_proyecto(carpeta)    # el kit con el que se creó el proyecto (<proyecto>\marca.json), o None
marca.resumen_para_ia()        # ≤ 700 caracteres; "" sin kit
```
Campos útiles del kit resuelto: `colores{primario,secundario,acento,texto,fondo}`, `logo{ruta,nombre}`,
`tipografias_rutas{titulos,texto}`, `intro/outro{ruta,dur}`, `marca_agua{activa,pos,ancho,opacidad}`,
`musica_defecto{ruta,nombre}`, `lut_defecto{ruta,nombre}`, `textos{cierre,cta,eslogan}`, `origen`.

- **Chat (su agente)**: al crear la sesión de Claude del proyecto, anteponer `marca.resumen_para_ia(
  marca.kit_proyecto(proy.carpeta))` junto al resumen de estilo (≈ 100-200 tokens; solo si no está vacío).
- **Gancho mínimo sugerido en `pipeline/gusto.py` (agente del motor)**, dentro de `aplicar_gusto` antes de
  `_defaults_proyecto`:
  ```python
  from videostudio.marca import kit_proyecto
  k = kit_proyecto(carpeta) if carpeta else None    # carpeta del proyecto (gusto ya la recibe vía integración)
  if k:
      col = plan.setdefault("colores", {}); col.setdefault("acento", k["colores"].get("acento") or k["colores"].get("primario"))
      t = (k.get("tipografias_rutas") or {}).get("titulos")
      if t: plan.setdefault("tipografias", {})["marca"] = t   # y usar "marca" en los estilos titulo/clave/cierre
      ma = k.get("marca_agua") or {}
      # _marca_agua(): respetar ma["activa"], ma["pos"] (esquina_sup_der → pos "arriba", alinear "derecha"…), ma["ancho"]
      # intro/outro: si k["intro"] o k["outro"], insertar un grupo al inicio/final con esa fuente (alias "intro"/"outro")
  ```
- **LUT del kit**: el efecto `lut` del motor solo acepta LUTs con nombre (`efectos/color.py`, enum). Para usar el
  `.cube` del kit hace falta que acepte `{"efecto": "lut", "archivo": ruta}` (gancho para el agente del motor). Hoy
  el LUT del kit se guarda y se informa a la IA, pero no se aplica solo.
- Opacidad de la marca de agua: el plan (`proyecto.marca_agua`) no tiene `opacidad`; se guarda en el kit para cuando
  el motor la soporte.

## 3. Plantillas de proyecto (F2-F3)

Inicio › **Desde plantilla** (o Archivo › Nuevo desde plantilla). Incluidas (`marca/plantillas/`, ids `de.*`):

| Plantilla | Formato | Huecos | Textos |
|---|---|---|---|
| Reel de producto | 9:16, ~13 s | P1 producto en acción, P2 detalle, P3 alguien usándolo, P4 foto final, música (opc.) | producto, beneficio, precio, cta |
| Testimonio | 16:9, ~26 s | toma de apoyo, la persona hablando (con su voz), imagen de cierre, música (opc., baja) | título, nombre, cargo, frase, cta |
| Anuncio de promoción | 1:1, ~11 s | arranque, producto/oferta, lugar (opc.), cierre, música (opc.) | gancho, oferta, vigencia, lugar, cta |

Al elegir una: nombre → se crea el proyecto (con el kit) y se abre la ventana **Huecos**: cada hueco dice qué va
(título, nota, tipo y duración) y se llena con «Elegir…» (ventana de Windows, sin copiar; si no hay, subida). Los
textos se editan ahí. Luego:
- **Armar video (sin IA)**: `plantillas.armar()` construye el plan desde el esqueleto: rutas en `fuentes`, tomas
  recortadas a la duración real de cada medio (ffprobe), tiempos de los textos relativos a su grupo, `{{textos}}`
  sustituidos, huecos opcionales vacíos fuera, música del kit si el hueco de música está vacío, color de acento,
  tipografía de títulos, logo al cierre y marca de agua del kit. Valida con el schema del motor, guarda la versión
  «plantilla» y lanza la vista previa. (Probado: reel armado y vista previa real en 12 s.)
- **Que lo arme la IA**: abre el chat; el cuestionario ya trae tipo, formato, duración, estilo de texto y en notas
  los huecos; los medios tienen su nota («Plantilla, hueco P1: Producto en acción…»).

**Guardar como plantilla** (Archivo): todo el video o un tramo (grupos completos que tocan `[desde, hasta)`); cada
fuente de video o imagen se vuelve un hueco (con el rol y la nota del medio), cada texto un campo editable
(`texto1`…), los overlays quedan relativos a su grupo; el logo lo pone el kit. Se guarda en **Mis plantillas**
(`<perfil>\plantillas\`, ids `usr.*`) o en **Empresa** (`emp.*`). El editor puede abrir el diálogo con su rango
I/O: `DEVEYES.plantillas.guardar(pid, {desde, hasta})`.

Estado de un proyecto creado desde plantilla: `<proyecto>\plantilla.json` (copia de la plantilla, huecos y textos).

## 4. API

| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/api/marca` | kits de perfil y empresa, origen, activo, texto para la IA |
| PUT | `/api/marca/origen` `{origen}` · `/api/marca/{perfil\|empresa}` `{cambios}` | preferencia / editar |
| POST | `/api/marca/{ámbito}/archivo` (multipart tipo, archivo) · `/archivo_ruta` `{tipo, ruta}` | agregar archivo |
| DELETE / GET | `/api/marca/{ámbito}/archivo?tipo=&archivo=` · `/api/marca/{ámbito}/archivo/{nombre}` | quitar / servir |
| GET / DELETE | `/api/plantillas` · `/api/plantillas/{id}` | listar / borrar (no las incluidas) |
| POST | `/api/plantillas/{id}/proyecto` `{nombre}` | proyecto nuevo desde plantilla |
| GET | `/api/proyectos/{pid}/plantilla` | huecos y textos |
| PUT | `/api/proyectos/{pid}/plantilla/hueco` `{hueco, ruta}` · POST `/hueco_subir` · PUT `/textos` | llenar |
| POST | `/api/proyectos/{pid}/plantilla/armar?preview=true` | armar sin IA (+ vista previa) |
| POST | `/api/proyectos/{pid}/guardar_plantilla` `{nombre, ambito, desde, hasta, descripcion}` | guardar como plantilla |
