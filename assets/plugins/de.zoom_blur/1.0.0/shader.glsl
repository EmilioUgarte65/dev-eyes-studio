// de.zoom_blur: desenfoque radial de zoom (zoom-through) con empujón de escala: el «zoom ×1.9 con destello» de los
// teasers y el desenfoque de 9 muestras alrededor de los cortes de la entrevista, aquí con 40 muestras con
// giro por píxel (sin escalones) y promediadas en luz casi lineal (cuadrado → raíz), para que las estelas no
// se oscurezcan. Envolvente: pico (campana), entrada (después de un corte), salida (antes de un corte),
// constante o al golpe.
uniform float fuerza;     // = 0.5
uniform vec2 centro;      // = vec2(0.5, 0.45)
uniform float zoom;       // = 0.12
uniform float destello;   // = 0.1
uniform int forma_t;       // = 0

vec4 efecto(vec2 uv) {
    float p = clamp(progress, 0.0, 1.0);
    if (tiempo > 0.1 && progress < tiempo * 0.001) p = 0.5 - 0.5 * cos(6.2831853 * tiempo / 2.4);   // ventana sin fin: vaivén
    float env = 1.0;
    if (forma_t == 0) env = pow(sin(3.14159265 * p), 1.5);
    if (forma_t == 1) env = pow(1.0 - p, 2.2);
    if (forma_t == 2) env = pow(p, 2.2);
    if (forma_t == 4) env = clamp(golpe, 0.0, 1.0);
    if (env * (fuerza + zoom) < 0.002) return getColor(uv);
    vec2 c = vec2(centro.x, 1.0 - centro.y);
    float z = 1.0 + zoom * env;
    vec2 q = c + (uv - c) / z;
    float L = 0.24 * fuerza * env;
    vec2 fc = uv * resolucion;
    float j = fract(52.9829189 * fract(dot(fc, vec2(0.06711056, 0.00583715))));
    vec3 acc = vec3(0.0);
    for (int i = 0; i < 40; i++) {
        float s = (float(i) + j) / 40.0;
        vec2 m = c + (q - c) * (1.0 - L * s);
        vec3 x = getColor(m).rgb;
        acc += x * x;
    }
    vec3 col = sqrt(acc / 40.0);
    col += destello * env * env * (1.0 - col);
    return vec4(col, 1.0);
}
