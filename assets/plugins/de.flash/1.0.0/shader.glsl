// de.flash: destello de 2-3 cuadros con caída exponencial (el flash de corte de la entrevista v2 y unos teasers).
// Pico en el primer cuadro de la ventana (modo inicio) o en cada golpe de la música (modo golpe). Suma en modo
// pantalla (no satura a blanco plano) y además sube la exposición con hombro, así el cuadro «se quema» un instante
// como una cámara real. Forma: parejo (0) o centrado como flash de cámara (1). La caída se mide en tiempo (igual a
// 30 y 60 cps): cada 1/30 s queda `caida` del cuadro anterior.
uniform float fuerza;      // = 0.45
uniform vec3 color;        // = vec3(1.0, 0.96, 0.88)
uniform float caida;       // = 0.40
uniform float forma;       // = 0.4
uniform vec2 centro;       // = vec2(0.5, 0.45)
uniform float exposicion;  // = 0.25
uniform int cuando;        // = 0

vec3 fs_pantalla(vec3 a, vec3 b) { return a + b - a * b; }

vec4 efecto(vec2 uv) {
    vec3 base = getColor(uv).rgb;
    float k = -log(clamp(caida, 0.02, 0.98)) * 30.0;      // constante de caída por segundo
    float env = 0.0;
    if (cuando == 0 || cuando == 2) env = max(env, exp(-k * tiempo));
    if (cuando == 1 || cuando == 2) env = max(env, pow(clamp(golpe, 0.0, 1.0), k / 8.0));
    float A = fuerza * env;
    if (A < 0.002) return vec4(base, 1.0);
    vec2 d = (vec2(uv.x, 1.0 - uv.y) - centro) * vec2(resolucion.x / max(resolucion.x, resolucion.y),
                                                        resolucion.y / max(resolucion.x, resolucion.y));
    float r = length(d) / 0.62;
    float sh = mix(1.0, 1.25 - 0.85 * smoothstep(0.0, 1.0, r), clamp(forma, 0.0, 1.0));
    A = clamp(A * sh, 0.0, 1.0);
    // exposición con hombro: 1 - (1 - x)^g (los blancos no se queman de golpe, los medios suben)
    vec3 ex = 1.0 - pow(1.0 - clamp(base, 0.0, 1.0), vec3(1.0 + exposicion * 2.5 * A));
    return vec4(fs_pantalla(ex, A * color), 1.0);
}
