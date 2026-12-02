shader_type spatial;
render_mode cull_disabled;

uniform sampler2D albedo_map : source_color, filter_linear_mipmap, repeat_enable;
uniform bool has_texture = false;
uniform bool lava = false;
uniform vec4 liquid_color : source_color = vec4(0.035, 0.18, 0.25, 1.0);
varying vec3 world_point;

void vertex() {
    world_point = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
    // Only a visual ripple; ground picking and authoritative movement stay flat.
    VERTEX.y += sin(world_point.x * 1.4 + TIME * 0.45)
              * cos(world_point.z * 1.2 - TIME * 0.3) * 0.012;
}

void fragment() {
    vec2 uv = world_point.xz / 4.0;
    vec3 sampled = has_texture ? texture(albedo_map, uv).rgb : liquid_color.rgb;
    float waves = sin(world_point.x * 1.7 + TIME * 0.6)
                * cos(world_point.z * 1.3 - TIME * 0.4);
    ALBEDO = sampled * (0.9 + 0.1 * waves);
    ROUGHNESS = lava ? 0.72 : 0.3;
    METALLIC = 0.03;
    NORMAL_MAP = normalize(vec3(0.04 * waves, 0.04 * cos(world_point.x + TIME), 1.0)) * 0.5 + 0.5;
    if (lava) {
        float hot = smoothstep(0.22, 0.7, sampled.r - sampled.b);
        EMISSION = vec3(1.0, 0.19, 0.025) * hot * 0.8;
    }
}
