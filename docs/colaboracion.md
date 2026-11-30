# Colaboración, revisión y recuperación (`videostudio/colab`)

**Fecha:** 5-oct-2026 · Código: `videostudio/colab/{revision,lan,historial,deproj,recuperacion,api}.py`,
`app/static/colab.js`, `app/static/revision.html` · Pruebas: `python -m unittest videostudio.colab.tests.test_colab` (4).

Con un proyecto abierto: Archivo › **Revisión y comentarios**, **Comparar versiones**, **Aprobación**, **Quién
cambió qué** y **Exportar proyecto (.deproj)** abren la misma ventana con pestañas. En Inicio: **Importar** (junto al
buscador) y, en el menú ⋯ de cada tarjeta, Exportar (.deproj).

## 1. Enlace de revisión en la red local (H1)

- **Se activa a mano** (interruptor «Revisión en la red local»), con aviso: cualquiera en la misma red (Wi-Fi u
  oficina) que tenga un enlace puede ver ese video y comentar; Windows puede pedir permiso de red para Python (elegir
  redes privadas). Se apaga con el mismo interruptor y al cerrar la app.
- Es un **segundo servidor** (uvicorn en un hilo) en `0.0.0.0:8790` que SOLO sirve `GET /r/<token>` (la página) y
  `/r/<token>/{info, video, comentarios, aprobar}`. La app principal sigue solo en `127.0.0.1`. Probado: `/api/*`,
  `/index.html` y la versión «final» viva devuelven 404 en ese puerto.
- Cada enlace tiene un **token aleatorio** (18 bytes), apunta a una **versión fija** del video (copia del render en
  `colab\versiones\V00N.mp4`) y vence a los 14 días; se puede desactivar.
- La página (`revision.html`, ligera, sin dependencias) muestra el video, marcas de los comentarios sobre la barra,
  la lista (clic = ir a ese segundo), un formulario «Comentar en 0:12» (el nombre se recuerda en el navegador) y
  **Aprobar / Pedir cambios**. Si hay otras versiones fijas, «Comparar con…» las pone lado a lado.
- En la app, la pestaña Revisión lista los enlaces (Copiar, Ver, desactivar), reproduce la versión y muestra los
  comentarios por tiempo (marcar «listo» = resuelto) y permite comentar como el perfil activo.

## 2. Versiones lado a lado (H2)

«Fijar versión» copia el render actual (final o, si no hay, la vista previa) como `V00N` con su perfil, nota y
versión del plan. La pestaña Comparar muestra dos versiones (fijas o el render actual) sincronizadas: un botón,
una barra de posición y elección de audio.

## 3. Aprobaciones (H3)

Estados: **aprobado** («listo para publicar»), **cambios** (pedidos), **pendiente**. Desde la app (por el perfil) o
desde el enlace (por nombre del revisor). `colab\aprobacion.json` guarda el último y el historial; las tarjetas de
Inicio muestran «Aprobado» o «Cambios pedidos».

## 4. Quién cambió qué (H4)

Un middleware del servidor registra cada petición que **modifica** un proyecto y sale bien (editar en el editor,
pedirle algo a la IA, generar/ajustar, vista previa, render, archivos, renombrar, deshacer, volver a versión,
brief…) en `<proyecto>\colab\historial.jsonl` con el perfil activo (id, nombre, color). Colab agrega lo suyo
(enlaces, comentarios, aprobaciones, versiones fijas, plantillas, recuperaciones, exportar/importar). Al leer se
intercalan las versiones del plan (las guardadas con `perfil=` en su meta se atribuyen directo; las demás al cambio
anterior ≤ 3 s) y se juntan los cambios repetidos del mismo perfil en < 2 min («editó en el editor (12 veces)»).
Para que una versión quede atribuida sin heurística, quien llame a `Proyecto.guardar_version()` puede pasar
`perfil=perfiles.id_actual()` (lo hacen plantillas y recuperación).

## 5. Autoguardado y recuperación tras un cierre inesperado (J1)

- El editor ya guarda cada operación en el servidor (plan.json + plan.history).
- **Latido** cada 30 s con el proyecto abierto (`perfiles.js`): `colab\sesion.json` (perfil, id del proceso del
  servidor, último latido) y tiempo activo para las métricas. Al volver a Inicio o cerrar la pestaña (sendBeacon)
  la sesión se cierra.
- **Puntos de autoguardado**: si el plan cambió y pasó ≥ 1 min, copia en `<proyecto>\autoguardado\plan_<fecha>.json`
  (los 20 últimos).
- **Al abrir la app** (después de elegir perfil): `GET /api/recuperacion` lista los proyectos cuya sesión quedó
  abierta en otro proceso del servidor (o sin latido > 150 s) y las tareas a medias (`estado.json` sin `fin`). La
  ventana **Recuperar tu trabajo** ofrece: **Restaurar** un punto de autoguardado (como versión nueva «recuperado»;
  nada se pierde), **Retomar** la tarea (generar/ajustar con el plan de la IA ya guardado, sin tokens; vista previa,
  final o análisis de nuevo), **Abrir** o **Descartar aviso** (marca la tarea como interrumpida).
- **Borradores del navegador** (gancho para el editor): `DEVEYES.autoguardado.borrador(pid, clave, datos)` guarda en
  localStorage lo que aún no llegó al servidor (p. ej. un texto a medio escribir) y `limpiar(pid, clave)` al
  confirmarse. Tras un cierre, la ventana de recuperación ofrece «Abrir y recuperar», que abre el proyecto y emite
  `deveyes:recuperar-borrador {pid, clave, datos}` para que el editor lo aplique.
- Probado de verdad: con el editor abierto se lanzó el render final y se **mató el proceso del servidor**; al
  rearrancar, la app pidió perfil (Ana tiene PIN) y mostró «Quedó a medias: final» con el autoguardado; se restauró
  y se retomó el render (OK).

## 6. Exportar e importar el proyecto completo (.deproj, H5)

Zip con `deproj.json` + `proyecto/…` (sin cachés, autoguardado ni estado; renders y versiones opcionales) +
`externos/…` (los videos agregados por ruta desde otras carpetas, opcional). «Guardar en una carpeta…» escribe el
archivo directo en disco (sin pasar GB por el navegador); «Descargar» también existe. Importar crea un proyecto
**nuevo** en el perfil activo (nunca reemplaza), revisa las rutas del zip (sin `..`, absolutas ni unidades; tope 40
GB) y reescribe en una sola pasada, en todos los `.json`, la carpeta vieja y las rutas de los medios externos.

## 7. API

| Método | Ruta | Qué hace |
|---|---|---|
| POST | `/api/proyectos/{pid}/latido` `{sesion, activo}` · `/cerrar` | sesión abierta / cerrada |
| GET | `/api/recuperacion` · `/api/proyectos/{pid}/autoguardado` | pendientes / puntos |
| POST | `/api/proyectos/{pid}/recuperar` `{archivo}` · `/recuperar/retomar` · `/recuperar/descartar` | recuperar |
| GET | `/api/proyectos/{pid}/historial_cambios` | quién cambió qué |
| GET/POST | `/api/proyectos/{pid}/versiones_video` · GET `/versiones_video/{V001\|final\|preview}` | versiones fijas |
| GET/POST | `/api/proyectos/{pid}/revision` · DELETE `/revision/{token}` · POST `/revision/comentarios/{id}` | enlaces |
| GET/POST | `/api/proyectos/{pid}/aprobacion` `{estado, nota}` | aprobación |
| GET/POST | `/api/colab/servidor` `{activo, puerto, confirmado}` | servidor de la red local |
| GET/POST | `/api/revision/{token}/{info,video,comentarios,aprobar}` | lo mismo que ve el revisor (desde la app) |
| POST | `/api/proyectos/{pid}/funciono` · GET `/metricas` | métricas (ver perfiles.md §5) |
| GET/POST | `/api/proyectos/{pid}/deproj` (descarga) · `{destino, medios, renders}` (a disco) | exportar |
| POST | `/api/deproj/importar` `{ruta}` · `/api/deproj/subir` (multipart) | importar |
