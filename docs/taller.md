# Taller de creación (`videostudio/taller`)

El Taller deja que el cerebro de VideoStudio **cree lo que el video necesite** cuando no existe en la biblioteca:
un efecto, una transición, un fondo animado, un filtro, un gráfico (títulos, gráficas, maquetas, partículas), un
sonido o una «pieza» que combina varios. Lo creado queda guardado como **código** en la biblioteca personal y se usa
para siempre sin IA. Para que sea «de los mejores», cada elemento pasa por pruebas medidas y por el crítico antes
de entrar.

- Código: `videostudio/taller/` (extiende `videostudio/plugins`, no lo reemplaza). Pruebas:
  `videostudio/taller/tests/` (`test_taller`, `test_sandbox`; `test_taller_pesado` usa Claude real).
- Formato de los elementos: `defx/2` (superconjunto de `defx/1`, ver `docs/plugins.md` §12).
- Prompt del autor: `videostudio/brain/prompts/taller.md` (K2). Si falta, usa `videostudio/taller/prompts/autor_base.md`.
- Contratos técnicos por tipo (los lee el autor): `videostudio/taller/contratos/*.md`.

## 1. Tipos de elemento

| Tipo | Motor | Archivo de código | Cómo se usa en el video |
|---|---|---|---|
| `efecto` (luz, glitch, distorsión) | `glsl` (o `ffmpeg`) | `shader.glsl`: `vec4 efecto(vec2 uv)` | 2.ª pasada con libplacebo; en el plan como efecto de toma o ítem de `graficos` con `plano: "post"` |
| `transicion` | `glsl` | `shader.glsl` (formato gl-transitions) | `timeline[].transicion` |
| `fondo` | `glsl` | `shader.glsl`: `vec4 fondo(vec2 uv)` | capa opaca (`taller.render_capa`) en `plano: "fondo"` |
| `filtro_py` | `py` | `filtro.py`: `def filtro(img, t, p, ctx)` | por cuadro, en el sandbox (`taller.sandbox_py.Ejecutor`) |
| `grafico` | `html` | `escena.js` (módulo ES) | motor de escenas (S1) → capa con alfa |
| `sonido` | `audio` | `receta.json` (sin código) | `musica_original` (SFX por capas) → WAV |
| `pieza` | `pieza` | `pieza.json` (sin código) | `taller.expandir_pieza` → ítems de `graficos` + luz + sonidos |

## 2. Cómo se crea un elemento (el ciclo)

1. **Pedido**: solo un mensaje del usuario en el chat o el paso director del cerebro. La app crea
   `<proyecto>\ia\taller\<id>\` con `pedido.json`, `contrato.md` (contrato técnico del tipo con la salida y los
   colores de la marca) y `ejemplos\` (2-3 elementos del mismo tipo que ya pasaron la crítica).
2. **Autor**: una sesión de Claude aparte, con permiso solo para esa carpeta (`--restricted`, herramientas
   Read/Write/Edit/Grep), escribe `manifest.json` y el código.
3. **Validar** (sin ejecutar): manifest, archivos y código según el motor (ver §4).
4. **Probar**: una tira sobre 4 cuadros de referencia (2 del look aprobado, uno de la muestra y uno con cara
   sintética) a 1080×1920, 2 s, con golpes de música. Se mide: costo por cuadro, parpadeo, respuesta al golpe,
   cuánto cambia la imagen, píxeles quemados, NaN, cuánto tapa la cara, cuánto sale del área segura, halo del alfa.
   Queda `tira_r<n>.jpg` (la ve el crítico) y una vista previa.
5. **Criticar**: el crítico (`critico.revisar_elemento`) puntúa con su rúbrica. Si no está o no puntúa, se usa el
   puntaje por medidas (9 menos castigos). Los problemas graves medidos siempre cuentan.
6. **Informe**: `informe.json` en la carpeta (y la copia oficial de la app en `ia\taller\_estado\<id>.json`, fuera
   del alcance del autor). Si no alcanza, la **misma** sesión del autor sigue con el informe (hasta 3 rondas).
7. **Promover**: con puntaje ≥ 7.5 y sin graves, se guarda en la biblioteca personal como `usr.<id>@1.0.0`
   (inmutable). Si ya existe ese id con otro código, se usa `usr.<id>_2`; con `variante_de` en el pedido, sale la
   siguiente versión del mismo id. Se guardan el costo medido, la crítica y los tokens.

```python
from videostudio import taller
eid = taller.crear_borrador("proyectos/X", {"id": "barras_monedas", "tipo": "grafico", "origen": "usuario",
                                            "pedido": "Gráfica de barras de ventas que crecen con monedas cayendo",
                                            "params_esperados": [{"id": "valores", "tipo": "lista"}]})
r = taller.autor("proyectos/X", eid)        # {"ok": True, "ref": "usr.barras_monedas@1.0.0", "puntaje": 8.1, ...}
```

Los borradores **nunca** se usan en un render final: `taller.resolver` solo encuentra elementos instalados.

## 3. Usar lo creado

- En el plan: `"graficos": [{"id": "g1", "elemento": "usr.barras_monedas@1.0.0", "t_in": 30, "dur": 4,
  "plano": "delante", "params": {"valores": [12, 19, 31], "etiquetas": ["ENE", "FEB", "MAR"]}}]`.
  Sin versión = la más nueva; `plugins.fijar_versiones(plan)` la fija al guardar (también en `graficos`).
- Los textos que se ven (títulos, etiquetas) **son parámetros** (`texto`, `lista_texto`), nunca código.
- `taller.validar_uso(ref, params)` revisa un ítem; `taller.catalogo_llm()` da la lista para el prompt del plan;
  `taller.buscar("título que golpea", tipo="grafico")` busca por necesidad.
- Caché: `taller.huella(ref)` = sha256 de manifest + código + archivos propios. Si cambia el código (otra versión),
  cambia la clave de la toma o capa.

## 4. Seguridad

- **Lo que ve el autor**: solo `pedido.json` (lo escribe el cerebro: ≤ 800 caracteres, sin URLs, sin bloques de
  código, sin `<script`; colores `#RRGGBB` y tipografías validados), el contrato y los ejemplos. Nunca textos de
  páginas capturadas, OCR, transcripciones ni eventos.
- **Python** (`filtro_py`): lista blanca de AST (solo `numpy as np`, `cv2`, `math`; nada que empiece con `_`; sin
  `eval/exec/open/getattr/print...`; sin `while/try/with/class`; `for` solo sobre `range` con números fijos ≤ 1024;
  funciones de numpy/cv2 de una lista permitida). Además corre en otro proceso `python -I` con entorno mínimo y
  carpeta vacía, dentro de un **Job Object** de Windows (1.5 GB, 1 proceso, se mata al cerrar), con un **audit
  hook** que bloquea archivos, red, procesos, ctypes e importaciones nuevas, 2 s por cuadro y 300 s por render.
  El código se vuelve a ejecutar en cada cuadro, así que no puede guardar estado. Los cuadros viajan por memoria
  compartida (~15-18 ms de transporte a 1080×1920).
- **GLSL**: las reglas de siempre (sin `#include/#extension/#version/#pragma`, sin `//!`, sin texturas extra) más,
  para `defx/2`: ninguna directiva `#`, nada de `texture*`/`HOOKED`, sin `while/do`, y cada `for` con límites fijos
  y ≤ 64 vueltas (≤ 256 anidados).
- **HTML**: chequeo propio (sin fetch, XMLHttpRequest, WebSocket, eval, Function, innerHTML, import(), navigator,
  location, localStorage, timers, reloj real, URLs absolutas...) + el de S1 (`escenas.validar_elemento`) y, al
  renderizar, el bloqueo de red de S1. SVG sin scripts, manejadores ni enlaces externos.
- **Sonido y pieza**: solo JSON validado; la voz (Fish) cuesta dinero y no se genera en la prueba.
- Cada elemento solo tiene archivos planos en su carpeta (sin subcarpetas ni enlaces; tipos y tamaños limitados).

## 5. Medidas (9-nov-2026, esta laptop)

- Sandbox de Python: arranque 1-2.5 s (numpy+cv2); transporte 18 ms por cuadro a 1080×1920 con memoria
  compartida (47 ms por tubería, descartado). Un bucle sin fin muere a los 2 s del cuadro (≈ 3-4 s con el
  arranque); pedir 2 GB muere por memoria en ~1-2 s.
- GLSL con libplacebo a RGB crudo (`format=rgba`): ida y vuelta exacta (diferencia 0). El costo se mide en una
  pasada aparte que solo lee y descarta (si se mide mientras se procesa, la tubería se frena y se mide el
  procesamiento: así salió un falso «311 ms» en la primera corrida real) y se descuenta la misma tubería con un
  shader identidad: `ms_cuadro_*` = lo que agrega el shader; `ms_tuberia_*` = crudo (~16-28 ms a 1080×1920).
- libplacebo usaba la Intel UHD (dispositivo Vulkan 0); ahora `plugins.args_vulkan` elige la GPU dedicada (RTX
  3050) sola (`DEVEYES_VULKAN_DISPOSITIVO` para forzar otra).
- moderngl (sin ventana): 27-35 c/s a 1080×1920 subiendo y leyendo cada cuadro, en la Intel UHD (no la RTX): menos
  de 60 c/s, **no se adopta**; los GLSL siguen en la 2.ª pasada con libplacebo.

## 6. Archivos en un proyecto

```text
<proyecto>\ia\taller\<id>\        pedido.json, contrato.md, ejemplos\ (app) · manifest.json + código (autor)
                                   informe.json, informe_r<n>.json, tira_r<n>.jpg, _prueba\ (app)
<proyecto>\ia\taller\_estado\<id>.json   sesión del autor, tokens, informes oficiales, promoción (solo la app)
```
