// de.fondo_rayos (fondo): fondo de marca procedural a resolución completa (nunca un JPG escalado). Degradado
// radial de color de marca, rayos que salen de un «sol» (antialias exacto: el borde se mide en píxeles), giro muy
// lento, resplandor en el centro donde los rayos se funden (ahí va el logo o el título), motitas de luz que
// titilan y suben despacito en dos capas con paralaje, viñeta suave y difuminado anti-bandas. En cada golpe de la
// música los rayos se encienden un instante y crece un halo detrás del centro. Receta medida en unos teasers de
// una app (teaser-01: 20 rayos cada 18°, 7.3° de ancho, +7.3 % hacia blanco, 2°/s).
uniform vec3 color_centro;   // = vec3(0.16, 0.43, 0.98)
uniform vec3 color_borde;    // = vec3(0.07, 0.24, 0.69)
uniform vec3 color_brillo;   // = vec3(0.47, 0.71, 1.0)
uniform vec3 color_rayos;    // = vec3(1.0, 1.0, 1.0)
uniform int rayos;           // = 20
uniform float ancho;         // = 0.405
uniform float intensidad;    // = 0.1
uniform float giro;          // = 2.0
uniform vec2 centro;         // = vec2(0.5, 0.42)
uniform float estrellas;     // = 0.6
uniform float golpe_brillo;  // = 0.6
uniform float vineta;        // = 0.15

float fr_hash(vec2 p) {
    vec3 q = fract(vec3(p.xyx) * 0.1031);
    q += dot(q, q.yzx + 33.33);
    return fract((q.x + q.y) * q.z);
}

// una capa de motitas: rejilla que sube despacio; solo `llenas` de las celdas tienen motita (en un lugar al azar);
// una parte de ellas son chispitas de 4 puntas que titilan (las «chispitas» de la firma de unos teasers)
float fr_motas(vec2 P, float celda, float sube, float t, float tam, float semilla, float llenas, float chispas, float aa,
               float vecinas) {
    vec2 Q = P + vec2(0.0, t * sube);
    vec2 b = floor(Q / celda);
    float acc = 0.0;
    for (int j = -1; j <= 1; j++) {
        for (int i = -1; i <= 1; i++) {
            if (vecinas < 0.5 && (i != 0 || j != 0)) continue;
            vec2 cb = b + vec2(float(i), float(j));
            if (fr_hash(cb + semilla) > llenas) continue;
            vec2 pos = (cb + vec2(0.15, 0.15) + 0.7 * vec2(fr_hash(cb + semilla + 7.1), fr_hash(cb + semilla + 3.3))) * celda;
            float ef = fr_hash(cb + semilla + 11.7);
            float r = tam * (0.6 + 1.4 * ef);
            vec2 d2 = Q - pos;
            float d = length(d2);
            float tit = 0.5 + 0.5 * sin(t * (1.6 + ef * 4.0) + ef * 30.0);
            float punto = smoothstep(r + aa, r - aa, d) * 0.9 + exp(-d * d / (2.0 * (r * 2.4) * (r * 2.4))) * 0.4;
            if (fr_hash(cb + semilla + 19.3) < chispas) {
                float L = r * 7.0 * (0.4 + 0.6 * tit);
                float brazo = exp(-abs(d2.x) / L) * exp(-d2.y * d2.y / (2.0 * aa * aa * 0.5))
                            + exp(-abs(d2.y) / L) * exp(-d2.x * d2.x / (2.0 * aa * aa * 0.5));
                acc += tit * tit * (punto * 1.2 + brazo * 0.9);
            } else {
                acc += (0.35 + 0.65 * tit) * punto;
            }
        }
    }
    return acc;
}

vec4 fondo(vec2 uv) {
    float S = min(resolucion.x, resolucion.y) / 1080.0;
    vec2 R = resolucion / S;                                   // px@1080
    vec2 P = vec2(uv.x, 1.0 - uv.y) * R;
    vec2 C = centro * R;
    vec2 q = P - C;
    float r = length(q);
    // degradado radial: lleno de color cerca del centro y oscuro solo en las esquinas lejanas
    vec2 esq = max(C, R - C);
    float rn = r / length(esq);
    vec3 col = mix(color_centro, color_borde, smoothstep(0.05, 1.05, rn));
    float glow = exp(-r / R.y * 2.6);
    col = mix(col, color_brillo, glow * 0.55);
    // rayos con borde antialias medido en píxeles
    float n = float(max(rayos, 2));
    float th = atan(q.y, q.x) / 6.2831853 + 0.5;
    float f = fract(th * n + tiempo * giro / 360.0 * n);
    float w = clamp(ancho, 0.02, 0.98);
    float dang = min(f, w - f);                               // >0 dentro del rayo (en unidades de periodo)
    if (f > w) dang = -min(f - w, 1.0 - f);
    float dpx = dang / n * 6.2831853 * r;                     // distancia al borde en px@1080
    float suave = 0.75 + r * 0.004;                           // un pelo más suave lejos del centro
    float ray = smoothstep(-suave, suave, dpx * S) * smoothstep(0.0, 90.0, r);
    float dt = tiempo;                                        // el golpe enciende los rayos un instante
    float g = clamp(golpe, 0.0, 1.0) * golpe_brillo;
    float I = intensidad * (1.0 + g * 1.1) * (1.0 - glow * 0.65);
    col = mix(col, color_rayos, ray * I);
    // segunda capa: la mitad de rayos, más anchos y suaves, girando al revés (da profundidad)
    float n2 = max(2.0, floor(n * 0.5));
    float f2 = fract(th * n2 - tiempo * giro * 0.6 / 360.0 * n2);
    float r2 = smoothstep(0.0, 0.5, 0.5 - abs(f2 - 0.5)) * smoothstep(0.0, 140.0, r);
    col = mix(col, color_rayos, r2 * I * 0.35);
    // halo detrás del centro en el golpe
    vec3 hal = color_brillo * g * 0.35 * exp(-r * r / (2.0 * 260.0 * 260.0));
    col = col + hal * (1.0 - col);
    // motitas de luz (dos capas con paralaje)
    float m = 0.0;
    if (estrellas > 0.0) {
        float aa = 0.9 / S;
        m += fr_motas(P, 150.0, 10.0, dt, 1.8, 1.0, 0.34, 0.3, aa, 1.0);
        m += 0.55 * fr_motas(P, 90.0, 4.0, dt, 0.9, 37.0, 0.3, 0.0, aa, 0.0);
    }
    vec3 mot = clamp(vec3(0.9, 0.95, 1.0) * m * estrellas * 0.85, 0.0, 1.0);
    col = col + mot * (1.0 - col);
    // viñeta elíptica
    vec2 vq = (P / R - 0.5) * vec2(1.0, 0.9);
    col *= 1.0 - vineta * pow(clamp((length(vq) - 0.3) / 0.45, 0.0, 1.0), 1.6);
    // difuminado anti-bandas (±0.5 nivel de 8 bits)
    col += (fr_hash(P + fract(tiempo) * 91.0) - 0.5) / 255.0;
    return vec4(clamp(col, 0.0, 1.0), 1.0);
}
