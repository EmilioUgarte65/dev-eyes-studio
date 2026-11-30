# Investigación: personajes generativos (6-oct-2026)

Lo hizo un subagente de investigación del agente de personajes generativos. Ese agente se pausó; esta investigación sí terminó. Todo se verificó en fuentes oficiales salvo lo marcado como [no verificado].

## Resumen para decidir
- **Imagen → 3D en la RTX 3050 de 4 GB:** solo es viable **TripoSR** (MIT, sin dependencias problemáticas, oficial ~6 GB; habría que probar con offload). SF3D y SPAR3D son comerciales gratis solo con ingresos < 1 M USD/año.
  - Evitar por licencia: TRELLIS y TRELLIS.2 (nvdiffrast y diff-gaussian no comerciales, ≥16-24 GB), InstantMesh (Zero123++ CC-BY-NC), Hunyuan3D (no aplica en UE, UK ni Corea; con más de 1 M de usuarios activos al mes hay que pedir licencia).
- **Poses y vistas:** SD 1.5 + ControlNet OpenPose (OpenRAIL-M) + **DWPose** (Apache-2.0, en lugar del preprocesador OpenPose de CMU, que es no comercial) + IP-Adapter (Apache-2.0). SD1.5 en fp16 con un ControlNet pesa ~3 GB y cabría a 512×512 con offload [no verificado].
  - NO usar: IP-Adapter-FaceID e InsightFace (pesos no comerciales), Zero123++ (CC-BY-NC) ni Era3D (AGPL).
- **Video de referencia → personaje:** ningún modelo cabe en 4 GB. El más limpio comercialmente es MimicMotion (≥8 GB). LivePortrait (MIT) sirve para caras solo si se reemplaza su detector de InsightFace. UniAnimate y MusePose tienen pesos no comerciales; Champ usa SMPL (no comercial).
  - Alternativa local que ya existe: el mocap con RTMPose del rig 2D y las caras con MediaPipe.

## APIs de pago (opcionales)

| Servicio | Endpoint / modelo | Precio | Licencia de resultados |
|---|---|---|---|
| **OpenAI Images** | `POST /v1/images/generations` y `/v1/images/edits`; modelos `gpt-image-2.5-flare` (rápido) y `gpt-image-2.5-sunburst` (edición precisa). Edits: hasta 16 imágenes de referencia, `background: transparent`, `input_fidelity` high/low, `quality` low a max, lado máximo de 3840 | por millón de tokens: texto 5 USD, imagen de entrada 8 USD, imagen de salida 30 USD (15 en batch) | del usuario |
| **Higgsfield** (API oficial desde 16-sep-2026) | `https://api.higgsfield.ai`, header `Authorization: Key {KEY_ID}:{KEY_SECRET}`; envío por ruta de modelo, p.ej. `POST /higgsfield-ai/soul/v2/standard`; estado en `GET /requests/{id}/status`, con webhooks y estimación de costo; video con Seedance 2.0/2.5 y Wan 2.6-3.0 | créditos prepagados (1.5 créditos = 0.094 USD); las fallas y los rechazos NSFW no se cobran; los créditos caducan al año; los archivos se guardan 7 días | uso comercial libre, pero **entrenan con tu contenido** salvo con Enterprise Agreement |
| **Meshy** | `POST /openapi/v1/image-to-3d` con Bearer; meshy-6-lite, 6 o 7.1 (meshy-5 se retira el 10-oct y lowpoly el 30-oct-2026) | 20-35 créditos por modelo y 5 por rigging | exclusivos en planes de pago; CC BY 4.0 en el plan gratis |
| **Tripo** | **V2 se retira el 1-nov-2026** → V3: `https://openapi.tripo3d.ai/v3/`, `POST /v3/generation/image-to-model` | 1 USD = 100 créditos; 20-50 créditos por modelo | comerciales en pago (el gratis es ambiguo) |
| **Google Veo 3.1** | `…/models/veo-3.1-generate-preview:predictLongRunning` (variantes -fast- y -lite-); imagen→video y hasta 3 referencias; 4-8 s | Standard 0.40 USD/s (0.60 en 4K); Fast 0.10-0.30; Lite 0.05-0.08 | — |
| **Runway** | `https://api.dev.runwayml.com/v1`, `POST /image_to_video`, header `X-Runway-Version: 2024-11-06` | 0.01 USD/crédito: gen4_turbo 0.05 USD/s, gen4.5 0.12 USD/s, act_two 0.05 USD/s | — |

Kling y Luma no se verificaron.

## Fuentes principales
- **3D:** github.com/VAST-AI-Research/TripoSR · github.com/microsoft/TRELLIS · github.com/TencentARC/InstantMesh · github.com/Stability-AI/stable-fast-3d · github.com/Tencent-Hunyuan/Hunyuan3D-2 · github.com/NVlabs/nvdiffrast (LICENSE)
- **Poses y vistas:** huggingface.co/lllyasviel/control_v11p_sd15_openpose · github.com/IDEA-Research/DWPose · github.com/CMU-Perceptual-Computing-Lab/openpose (LICENSE) · github.com/tencent-ailab/IP-Adapter · huggingface.co/h94/IP-Adapter-FaceID
- **Video → personaje:** github.com/KwaiVGI/LivePortrait · github.com/Tencent/MimicMotion · github.com/ali-vilab/UniAnimate · github.com/TMElyralab/MusePose · github.com/fudan-generative-vision/champ
- **APIs:** developers.openai.com/api/docs/guides/image-generation · docs.higgsfield.ai · docs.meshy.ai/en/api/image-to-3d · developers.tripo3d.ai/en/docs/migration-v2-to-v3 · ai.google.dev/gemini-api/docs/veo · docs.dev.runwayml.com
