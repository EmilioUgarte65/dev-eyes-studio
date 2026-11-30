// de.glitch_rgb: aberración cromática radial + corrimiento RGB direccional que se apaga en 3-6 cuadros, con bandas
// horizontales desplazadas y bloques corruptos en los primeros cuadros (el «rgb + glitch» de la entrevista v2).
// Modo inicio: pega al principio de la ventana; golpe: en cada golpe de la música; continuo: ráfagas al azar.
// Las bandas y bloques cambian cada cuadro (semilla = cuadro), así se ve digital y no un filtro quieto.
uniform float fuerza;      // = 0.6
uniform float aberracion;  // = 0.5
uniform float bandas;      // = 0.6
uniform float bloques;     // = 0.3
uniform vec2 direccion;    // = vec2(1.0, 0.0)
uniform float caida;       // = 0.62
uniform int cuando;        // = 0

float gt_hash(vec3 p) {
    p = fract(p * vec3(0.1031, 0.1030, 0.0973));
    p += dot(p, p.yxz + 33.33);
    return fract((p.x + p.y) * p.z);
}

vec3 gt_muestra(vec2 uv, vec2 c, float K, vec2 D) {
    vec2 q = uv - c;
    float r = getColor(c + q * (1.0 + K) + D).r;
    float g = getColor(uv).g;
    float b = getColor(c + q * (1.0 - K) - D).b;
    return vec3(r, g, b);
}

vec4 efecto(vec2 uv) {
    float k = -log(clamp(caida, 0.05, 0.98)) * 30.0;
    float cuadro = floor(tiempo * 30.0 + 0.5);
    float env = 0.0;
    float n = cuadro;                                         // cuadros desde el disparo (para las bandas)
    if (cuando == 0) env = exp(-k * tiempo);
    if (cuando == 1) { env = pow(clamp(golpe, 0.0, 1.0), k / 8.0); n = env > 0.5 ? 0.0 : 9.0; }
    if (cuando == 2) {
        float rafaga = step(0.72, gt_hash(vec3(floor(tiempo * 10.0), 3.0, 7.0)));
        env = rafaga * (0.55 + 0.45 * gt_hash(vec3(cuadro, 1.0, 1.0)));
        n = rafaga > 0.5 ? 0.0 : 9.0;
    }
    env *= fuerza;
    if (env < 0.003) return getColor(uv);
    float S = min(resolucion.x, resolucion.y) / 1080.0;
    vec2 R = resolucion / S;                                   // px@1080
    vec2 P = vec2(uv.x, 1.0 - uv.y) * R;
    vec2 c = vec2(0.5, 0.53);
    vec2 dn = length(direccion) > 0.0 ? normalize(direccion) : vec2(1.0, 0.0);
    float K = 0.0135 * aberracion * 2.0 * env;
    vec2 D = vec2(dn.x, -dn.y) * 14.0 * env / R;               // px@1080 -> uv
    vec2 uvb = uv;
    float sat = 0.0;
    float fuerte = env * step(n, 2.5);                          // bandas solo en los primeros cuadros
    if (bandas > 0.0 && fuerte > 0.05) {
        float alto = mix(20.0, 110.0, gt_hash(vec3(floor(P.y / 96.0), cuadro, 5.0)));
        float fila = floor(P.y / alto);
        float h1 = gt_hash(vec3(fila, cuadro, 11.0));
        if (h1 > 1.0 - 0.22 * bandas) {
            float sh = (gt_hash(vec3(fila, cuadro, 17.0)) - 0.5) * 2.0 * (10.0 + 26.0 * fuerte * 2.0);
            uvb.x += sh / R.x;
            D.x += 6.0 * fuerte / R.x;
            sat = 0.12;
        }
    }
    if (bloques > 0.0 && fuerte > 0.05) {
        vec2 b = floor(P / 48.0);
        if (gt_hash(vec3(b, cuadro + 0.5)) > 1.0 - 0.12 * bloques) {
            vec2 o = (vec2(gt_hash(vec3(b, 21.0 + cuadro)), gt_hash(vec3(b, 37.0 + cuadro))) - 0.5) * 96.0;
            uvb += vec2(o.x, -o.y) / R;
            sat = 0.25;
        }
    }
    vec3 col = gt_muestra(fract(uvb), c, K, D);
    // bandas y bloques: un poco de cuantización y brillo, como compresión rota
    if (sat > 0.0) col = mix(col, floor(col * 6.0 + 0.5) / 6.0, sat * 2.0) * (1.0 + sat * 0.4);
    return vec4(clamp(col, 0.0, 1.0), 1.0);
}
