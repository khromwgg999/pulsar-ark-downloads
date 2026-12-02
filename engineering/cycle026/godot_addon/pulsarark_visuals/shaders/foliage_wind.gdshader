shader_type spatial;
render_mode cull_disabled;

uniform vec4 leaf_color : source_color = vec4(0.14, 0.31, 0.11, 1.0);
uniform float wind_strength = 0.035;
varying float leaf_light;

void vertex() {
    vec3 world_point = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
    float upper = smoothstep(0.25, 1.5, VERTEX.y);
    VERTEX.x += sin(TIME * 1.3 + world_point.x * 0.7 + world_point.z * 0.6) * wind_strength * upper;
    VERTEX.z += cos(TIME * 0.9 + world_point.z * 0.8) * wind_strength * upper * 0.5;
    leaf_light = 0.92 + 0.08 * sin(world_point.x * 2.1 + world_point.z * 1.7);
}

void fragment() {
    ALBEDO = leaf_color.rgb * leaf_light;
    ROUGHNESS = 0.92;
    METALLIC = 0.0;
}
