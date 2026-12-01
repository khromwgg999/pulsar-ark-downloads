shader_type spatial;
render_mode unshaded, cull_disabled, depth_draw_never, blend_add, shadows_disabled;
uniform vec4 nebula_a : source_color = vec4(0.08,0.17,0.40,1.0);
uniform vec4 nebula_b : source_color = vec4(0.45,0.10,0.28,1.0);
uniform sampler2D cloud_texture : repeat_disable, filter_linear_mipmap;
uniform float strength : hint_range(0.0,1.0) = 0.4;
uniform vec2 layer_offset = vec2(0.0);
void fragment() {
    vec2 p = UV+layer_offset;
    vec4 cloud = texture(cloud_texture,p);
    float fade = 1.0-smoothstep(0.28,0.5,length(UV-vec2(0.5)));
    ALBEDO = mix(nebula_a.rgb,nebula_b.rgb,cloud.g);
    ALPHA = clamp(cloud.r*cloud.a*fade*strength,0.0,1.0);
}
