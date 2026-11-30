uniform vec3 color_a; // = vec3(0.157, 0.431, 0.98)
uniform vec3 color_b; // = vec3(0.071, 0.235, 0.686)
vec4 fondo(vec2 uv) {
    vec2 c = vec2(0.5 + 0.04 * sin(tiempo * 0.7), 0.55 + 0.03 * cos(tiempo * 0.5));
    float r = length((uv - c) * vec2(ratio, 1.0));
    vec3 col = mix(color_a, color_b, smoothstep(0.0, 0.85, r));
    col += 0.12 * golpe * (1.0 - smoothstep(0.0, 0.6, r));
    return vec4(col, 1.0);
}
