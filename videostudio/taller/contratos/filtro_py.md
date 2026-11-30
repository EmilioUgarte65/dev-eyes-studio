## Contrato: filtro_py (motor py, `filtro.py`)

```python
import numpy as np
import cv2
import math

def filtro(img, t, p, ctx):
    # img: uint8 RGB H×W×3 (puedes modificarlo); t: segundos; p: parámetros ya resueltos (dict)
    # ctx: {"W", "H", "fps", "n", "golpe", "progreso", "semilla", "caras": [[x, y, w, h] normalizadas], "dur"}
    f = float(p.get("fuerza", 0.5)) * float(ctx.get("golpe", 0.0))
    out = img.astype(np.float32)
    ...
    return np.clip(out, 0, 255).astype(np.uint8)     # SIEMPRE uint8 H×W×3
```
- Sandbox (lista blanca de AST): solo `import numpy as np`, `import cv2`, `import math`; en el nivel del módulo solo
  import, def y constantes; sin `while`, `try`, `with`, `class`, `global`, `lambda` con estado, `print`, `open`,
  `eval`, `exec`, `getattr`, nombres o atributos que empiecen con `_`; `for` solo sobre `range(...)` con enteros
  literales (≤ 1024); llamadas solo a funciones permitidas de np/cv2/math (sin load/save/imread/imwrite/VideoCapture,
  sin `np.empty`, `np.random.default_rng(semilla)` con semilla de `ctx["semilla"]`).
- Corre en un proceso aparte con 1.5 GB, 2 s por cuadro y 300 s por render. El módulo se vuelve a ejecutar en cada
  cuadro: no hay estado entre cuadros (pura de img, t, p, ctx).
- Presupuesto ≤ 40 ms por cuadro a 1080×1920 contando el transporte (~15-18 ms). Vectoriza; lo caro a 1/4 de
  resolución (`cv2.resize(..., interpolation=cv2.INTER_AREA)`) y de vuelta con INTER_LINEAR.
- Antialias en todo lo que dibujes (`cv2.LINE_AA`). `plano` "post".
