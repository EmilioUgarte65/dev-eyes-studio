uniform float fuerza; // = 0.6
vec4 efecto(vec2 uv) {
    vec2 d = (uv - 0.5) * 0.02 * fuerza * golpe;
    float r = getColor(uv + d).r;
    float g = getColor(uv).g;
    float b = getColor(uv - d).b;
    return vec4(r, g, b, 1.0);
}
