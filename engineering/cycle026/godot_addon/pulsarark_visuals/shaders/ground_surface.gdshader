shader_type spatial;
render_mode cull_disabled;

uniform sampler2D albedo_map : source_color, filter_linear_mipmap, repeat_enable;
uniform sampler2D normal_map : hint_normal, filter_linear_mipmap, repeat_enable;
uniform sampler2D orm_map : hint_default_white, filter_linear_mipmap, repeat_enable;
uniform vec4 base_tint : source_color = vec4(1.0);
uniform float texture_scale = 3.0;
uniform float variation = 0.12;
uniform bool has_textures = false;
varying vec3 world_point;

void vertex() {
    world_point = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}

void fragment() {
    vec2 tex_uv = world_point.xz / texture_scale;
    float broad = sin(world_point.x * 0.061 + cos(world_point.z * 0.083))
                * cos(world_point.z * 0.047 - world_point.x * 0.019);
    vec3 base = has_textures ? texture(albedo_map, tex_uv).rgb : vec3(1.0);
    ALBEDO = base * base_tint.rgb * (1.0 + broad * variation);
    vec3 orm = has_textures ? texture(orm_map, tex_uv).rgb : vec3(1.0, 0.85, 0.0);
    AO = orm.r;
    ROUGHNESS = clamp(orm.g, 0.25, 1.0);
    METALLIC = clamp(orm.b, 0.0, 0.9);
    if (has_textures) {
        NORMAL_MAP = texture(normal_map, tex_uv).rgb;
        NORMAL_MAP_DEPTH = 0.48;
    }
}
