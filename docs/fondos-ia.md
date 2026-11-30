# Fondos y ambientes creados por IA (código) y fondos como imagen (5-oct-2026)

Claude **programa** el fondo de una escena desde una descripción: no es una imagen generada, es código
determinista (mismo t = mismo cuadro) que se valida, se prueba renderizándolo y se guarda en la **biblioteca de
fondos del perfil** para reusarlo sin IA. Módulo `videostudio/animacion/fondos/`, actor `fondo_codigo`.

## 1. Tipos (`deveyes/fondo@1`)

| tipo | Qué escribe Claude | Cómo se dibuja |
|---|---|---|
| `svg` | 3-5 capas SVG ilustradas (`profundidad` 0 lejos … 1 cerca, `deriva` px/s para nubes) | parallax por capa con la cámara de la escena |
| `pixel` | `function pintar(ctx, t, info)` (+ `var CAPAS = n`), lienzo chico `res`, paleta limitada | escalado sin suavizado (pixel art 16-bit), capas con parallax |
| `shader` | GLSL ES 1.0: `vec4 fondo(vec2 uv, float t)` | WebGL a `res`, cubre el cuadro |
| `3d` | `function construir(T, escena, info)` con three.js (primitivas, luces, niebla) → `{camara, animar(t)}` | WebGL; la cámara 3D acompaña a la de la escena (paneo y zoom). Se renderiza con la **proporción de la escena** (9:16, 1:1…): no se recorta, se abre el campo de visión |

Todos reciben `info.rand(i, canal)` e `info.ruido(x, canal)` con semilla. Seguridad (`validar.py`, mismo criterio que
los plugins): el JS no puede nombrar red, DOM, `eval`, relojes ni `Math.random`; el SVG no puede tener scripts,
eventos, enlaces externos ni SMIL; el GLSL no puede usar directivas ni texturas.

Shaders por plugins: un plugin personal (`docs/plugins.md`) puede aportar un fondo `shader` como cualquier otro
(`fondo.json` con `tipo: "shader"`); el validador es el mismo.

## 2. Uso

```python
from videostudio.animacion import fondos
r = fondos.crear("obra en construcción al atardecer, low-poly", tipo="3d", ancho=1920, alto=1080)  # ~1 llamada
fondos.variante(r["id"], "hazlo de noche con luces de obra")   # fondo nuevo con padre = r["id"]
fondos.listar(); fondos.buscar("…", "3d"); fondos.cargar(fid); fondos.borrar(fid)
fondos.actor(fid, W, H)                                        # actor fondo_codigo (o imagen) para una escena
```

- Reuso: misma descripción y tipo → se devuelve el de la biblioteca (`reusado: true`), sin llamar a Claude.
- Modelo: `DEVEYES_MODELO_FONDOS` o el de Ajustes (`DEVEYES_MODELO`), esfuerzo bajo; si falla la validación o el render,
  un reintento con el error. Costo real: `uso` (tokens) en el resumen.
- Biblioteca: `<perfil>/fondos/<id>/fondo.json` + `vista.png` (perfil actual: `videostudio.perfiles`), o
  `DEVEYES_FONDOS_DIR` (pruebas).
- **Recurso del proyecto**: `pipeline.proyecto.recursos_para_ia` ya lista la biblioteca como `fondo:<id>`; la IA
  los usa en el guion con `"fondo": "fondo:<id>"` o `{"biblioteca": "<id>"}` sin crearlos otra vez.

En el guion de una escena: `"fondo": {"crear": "playa de noche con luna, pixel art", "tipo": "pixel"}`,
`{"biblioteca": "id"}` o `"fondo:id"`. El `suelo` del fondo (fracción de la altura) coloca a los personajes.

## 3. API (`/api/anim/fondos…`)

`GET /api/anim/fondos?tipo=` (lista + estado de la opción imagen) · `POST /crear {descripcion, tipo, ancho, alto,
modelo?, reusar?}` → tarea · `GET /tarea/{id}` · `POST /{fid}/variante {instruccion}` → tarea · `GET /{fid}` ·
`GET /{fid}/vista` · `POST /{fid}/actor {ancho, alto}` · `DELETE /{fid}` · `POST /imagen {descripcion, ancho, alto,
calidad?, confirmar}` · `POST /imagen/clave {clave}` · `PUT /imagen/config {modelo, calidad, tope_usd}`.

## 4. Prueba real (5-oct-2026)

`crear("plaza de una obra en construcción al atardecer, estilo low-poly colorido: grúa, andamios, conos naranjas,
montones de ladrillos, sol bajo y nubes; suelo de tierra clara amplio al frente", tipo="3d")` → «Obra al atardecer»,
1 llamada (sonnet, ~8 400 tokens de salida), validó y renderizó a la primera; es el fondo del demo
`salidas/demo_escenas_w1.mp4` y `…_9x16.mp4` (el mismo código sirve en los dos formatos).

## 5. Fondos como IMAGEN (proveedores de pago) — gancho

`fondos/imagen.py`. Primero busca la **capa de proveedores** del agente de personajes generativos:
`videostudio.generativo.proveedores.generar_imagen(prompt, ancho, alto, calidad=None, confirmar=False,
etiqueta="fondo") → {"ok", "png" (bytes) | "ruta", "usd", "estimacion", "motivo", "proveedor", "modelo"}`. Si existe,
clave, costo estimado, tope y gasto quedan de su lado y el fondo se guarda en la biblioteca como `tipo: "imagen"`.
Si no existe (hoy), usa el adaptador local (OpenAI Images: estimación antes de generar, tope configurable, clave
cifrada con DPAPI; **sin clave o sin `confirmar=True` no gasta nada** y responde la estimación). En el guion,
`{"crear": "...", "tipo": "imagen"}` sin clave cae a un fondo en código (svg) con aviso.
