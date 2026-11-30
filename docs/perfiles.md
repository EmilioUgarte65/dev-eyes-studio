# Perfiles de usuario, autoguardado y métricas (`videostudio/perfiles.py`)

**Fecha:** 5-oct-2026 · Código: `videostudio/perfiles.py`, `videostudio/ajustes/{config,perfiles_api,metricas}.py`,
`app/static/perfiles.js` · Pruebas: `python -m unittest videostudio.ajustes.tests.test_perfiles` (8).

## 1. Qué es

Varios perfiles en la misma PC (como Netflix o Chrome). Al abrir la app, si hay más de un perfil (o alguno con PIN),
aparece **«¿Quién va a editar?»**: avatar (emoji o iniciales), nombre, color y candado si tiene PIN. Desde ahí se
agrega un perfil y, con **Administrar perfiles**, se edita o borra. Con la app abierta: botón del avatar (arriba a
la derecha) › Cambiar de perfil, Editar mi perfil, Kit de marca, Plantillas, Métricas y Respaldar mis datos; o
Archivo › Cambiar de perfil.

Cada perfil tiene lo suyo: **proyectos** (carpeta propia), **estilo** (`estilo.json`), **plugins personales**,
**favoritos y recientes**, **kit de marca y plantillas propias**, **configuración de IA** (proveedor, modelo,
esfuerzos, idioma), **espacio de trabajo** (preferencias de la interfaz) e **historial de tokens** (Métricas).
Se comparte: la **biblioteca de empresa** (plugins de empresa, kit de marca y plantillas de empresa), los ajustes de
la PC (ruta de Claude Code, codificador, calidad de vista previa, puerto) y la sesión de Claude Code.

## 2. Dónde vive

```
%APPDATA%\DevEyesStudio\
  config.json                 ajustes de la PC (y la IA del perfil Principal, como siempre)
  perfiles.json               {"ultimo": id, "empresa": carpeta de empresa opcional}
  perfiles\<id>\perfil.json   nombre, color, avatar, pin (pbkdf2), carpeta_proyectos, ajustes {modelo…}, creado…
  perfiles\<id>\prefs.json    espacio, favoritos, recientes {proyectos, plantillas…}, marca_origen…
  perfiles\<id>\estilo.json · plugins\ · plugins_borradores\ · plugins_ia.jsonl · fondos\ · marca\ · plantillas\
  empresa\                    biblioteca compartida (marca\, plantillas\); se puede apuntar a una carpeta de red
  respaldos\                  zips de respaldo y perfiles_borrados\
```

Carpeta de proyectos: **Principal** usa la de siempre (Ajustes › General o `<app>\proyectos`); los demás,
`<carpeta base>_<id>` (p. ej. `proyectos_ana`) o la que se elija al crear/editar el perfil.

## 3. Migración a «Principal» (protege los datos)

`perfiles.iniciar()` (lo llaman `iniciar.bat`/`ajustes.lanzar` y `python -m videostudio.app`) la primera vez:
1. **Respaldo** `respaldos\antes_de_perfiles_<fecha>.zip`: todo `%APPDATA%\DevEyesStudio` (sin respaldos ni logs)
   + los `.json` de cada proyecto (plan, historial, chat, brief) y `proyectos/_lista.json`. No incluye medios.
2. Crea `perfiles\principal\perfil.json` («Principal»). Estilo y plugins ya estaban en `perfiles\principal`
   (si seguían en la raíz se mueven, como antes).
3. **No mueve ni borra proyectos**: Principal sigue usando la misma carpeta.
Probado en una copia del `%APPDATA%` y de la carpeta `proyectos` (puerto 8808): zip de 1.9 MB, los 2 proyectos
copiados siguen en Principal. Además se dejó un respaldo manual del `%APPDATA%` real en el scratchpad del agente.

Borrar un perfil nunca borra datos en silencio: la carpeta del perfil va a `respaldos\perfiles_borrados\` y sus
proyectos se **conservan** (opción por defecto) o se mueven a `.papelera_perfiles\` junto a su carpeta. Principal
no se puede borrar. Para borrar hay que escribir el nombre (y el PIN si tiene).

PIN: 4-8 números, guardado con PBKDF2-SHA256 (120k iteraciones, sal). Evita entrar por error al perfil de otra
persona; **no cifra los archivos**. Al arrancar se activa el último perfil usado solo si no tiene PIN.

## 4. Contrato para los demás módulos: `perfil_actual()`

```python
from videostudio import perfiles
perfiles.perfil_actual()      # {"id", "carpeta", "nombre", "color", "avatar", "carpeta_proyectos", "tiene_pin"}
perfiles.carpeta_perfil()     # carpeta del perfil activo (se crea); úsala para TODO lo personal
perfiles.carpeta_proyectos()  # carpeta de proyectos del perfil activo
perfiles.dir_empresa()        # biblioteca compartida
perfiles.prefs() / guardar_prefs({...}) / registrar_reciente(tipo, valor)
perfiles.al_cambiar(fn)       # fn(perfil) al cambiar de perfil (para invalidar cachés propias)
```
- El perfil activo es **del proceso**: `activar()` pone `DEVEYES_PERFIL` (lo heredan los subprocesos), aplica las
  variables de IA del perfil (`config.aplicar_entorno`), pone `DEVEYES_PROYECTOS` y actualiza `PROYECTOS_DEFECTO` en
  **todos los módulos `videostudio.*` ya importados** (server, editor_api, pipeline, clips…). Quien guarde la
  carpeta de proyectos en una variable propia debe leer `pipeline.proyecto.PROYECTOS_DEFECTO` en cada uso o
  registrarse con `al_cambiar`.
- **config**: `config.cargar()` ya devuelve lo del perfil: `PERFIL_CLAVES` = proveedor, modelo, esfuerzo_plan,
  esfuerzo_ajuste, idioma, carpeta_proyectos. Principal las guarda en el `config.json` global; los demás en su
  `perfil.json` (mandan sobre lo global). `proveedor` acepta `claude` | `chatgpt` (chatgpt reservado: hoy todo usa
  Claude Code). La carpeta de proyectos se aplica al momento.
- **estilo / plugins / fondos**: ya usan `carpeta_perfil()`: no hay que cambiar nada.
- **pipeline**: `proyecto.PROYECTOS_DEFECTO` sale de `perfiles.carpeta_proyectos()` (cambio mínimo).
- **chat (pendiente para su agente)**: el modelo sale de `DEVEYES_MODELO`, que ya cambia con el perfil. Para separar
  los tokens por perfil en `claude_uso.jsonl` basta con agregar `"perfil": perfiles.id_actual()` a cada línea; hoy
  las Métricas los reparten por proyecto (y cada proyecto es de un perfil).
- **Interfaz (editor)**: `DEVEYES.perfil.actual()`, `DEVEYES.perfil.pref(clave)` / `guardarPref(clave, valor)` para el
  espacio de trabajo y favoritos, `DEVEYES.perfil.reciente(tipo, valor)` y el evento `deveyes:perfil-cambiado`. La app
  vuelve a Inicio al cambiar de perfil. El botón de perfil vive en la barra (`#btn-perfil`, junto a Ayuda);
  `#appbar-editor` sigue siendo del editor.

## 5. Métricas (L)

Ajustes › **Métricas** (también desde el menú del perfil): tiempo ahorrado (estimado), tiempo editando, tokens y
videos que funcionaron, por proyecto y por perfil.
- **Tiempo editando**: suma de los latidos de la interfaz (cada 30 s con el proyecto abierto y actividad del usuario
  en los últimos 90 s) en `<proyecto>\colab\metricas.json`.
- **Tiempo ahorrado** (estimación, así se muestra): `15 min + 40 min × minuto de video + 0.75 min × corte + 1 min ×
  texto/efecto` (tope 16 h) menos el tiempo real (edición + espera de la IA).
- **Tokens**: historial de versiones (plan, ajustes, correcciones) + turnos del chat (`chat|<proyecto>`).
- **«Este video funcionó»** (Archivo): `POST /api/proyectos/{pid}/funciono {valor, nota}` → métricas del proyecto
  y `estilo.registrar("video_funciono", {plan})`, que aprende del plan con **peso 3** (un plan aceptado pesa 1);
  `resumen_para_ia()` lo menciona («N marcados como funcionó, que pesan más»).

## 6. API

| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/api/perfiles` | perfiles, activo, último, `requiere_seleccion`, colores, avatares, carpeta de empresa |
| GET | `/api/perfiles/actual` | perfil activo + prefs + ajustes |
| POST | `/api/perfiles` `{nombre, color, avatar, pin, carpeta_proyectos}` | crear |
| PUT | `/api/perfiles/{id}` `{cambios, pin_actual}` | editar (nombre, color, avatar, pin, carpeta) |
| POST | `/api/perfiles/{id}/activar` `{pin}` | cambiar de perfil (403 PIN, 409 con tareas en curso) |
| POST | `/api/perfiles/{id}/borrar` `{confirmar, conservar_proyectos, pin}` | borrar (con respaldo) |
| GET/PUT | `/api/perfiles/actual/prefs` · POST `/api/perfiles/actual/reciente` | preferencias y recientes |
| POST | `/api/perfiles/respaldo` | zip de respaldo ahora |
| PUT | `/api/perfiles/empresa` `{carpeta}` | carpeta de la biblioteca de empresa |
| GET | `/api/metricas` | panel de métricas |

## 7. Autoguardado y recuperación (J1)

Ver `docs/colaboracion.md` §5.
