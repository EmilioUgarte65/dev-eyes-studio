# Motores externos: HyperFrames y Remotion

Dev-eyes Studio puede crear video a partir de código, sin instalar nada pesado de entrada.

| Motor | Qué es | Instalación | Licencia |
|---|---|---|---|
| HyperFrames | HTML/CSS/JS (GSAP, canvas) capturado cuadro por cuadro con el navegador del sistema y FFmpeg | Ninguna (modo nativo); el CLI oficial es opcional y bajo demanda | Apache 2.0 (libre) |
| Remotion | Composiciones React/TSX | Bajo demanda, una sola copia en `%LOCALAPPDATA%\DevEyesStudio\runtimes` | Gratis hasta 3 empleados; empresas más grandes necesitan la licencia de empresa de Remotion |

## Que la PC no batalle
- Procesos de render con prioridad baja en Windows; trabajadores máximos 2 (`DEVEYES_MAX_CONCURRENCIA`, tope 4).
- Node limitado a 2 GB de memoria.
- Modo `ligero` (540p, máx. 30 fps, 1 trabajador) para revisar y `final` (1080p) para entregar.
- No instala runtimes si quedan menos de 1.5 GB libres (`DEVEYES_RUNTIMES` permite usar otra unidad).

## Cómo se usan
- Desde la app: API `/api/motores` (`/hyperframes/render`, `/remotion/render`, `/remotion/preparar`).
- Desde el agente de la app o desde Claude Desktop / Claude Code: conector MCP (`scripts/instalar_claude_mcp.ps1`, herramientas `renderizar_hyperframes`, `renderizar_remotion`, `vista_previa_ligera`, `exportar_video`, `pedir_al_agente`, `estado_estudio`, `iniciar_estudio`).

## Motor propio (el predeterminado)

Para videos animados se usa `videostudio/movimiento` (docs/movimiento.md): 14 estilos, vista previa en vivo sin renderizar y render más rápido. HyperFrames y Remotion quedan para quien los pida por su nombre.
