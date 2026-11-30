shader_type spatial;
render_mode unshaded, cull_back, blend_add, depth_draw_never, shadows_disabled;
// Assign to a slightly larger sphere. Art approximation, not physical scattering.
uniform vec4 scatter_color : source_color = vec4(0.20,0.52,1.0,1.0);
uniform float intensity : hint_range(0.0,2.0) = 0.65;
uniform float falloff : hint_range(1.0,8.0) = 3.2;
// Direction to star in world coordinates, normalized in shader.
uniform vec3 star_direction_world = vec3(1.0,0.2,0.5);
void fragment() {
    vec3 n = normalize(NORMAL);
    vec3 l = normalize((VIEW_MATRIX * vec4(star_direction_world,0.0)).xyz);
    float rim = pow(1.0-clamp(dot(n,normalize(VIEW)),0.0,1.0),falloff);
    float day = smoothstep(-0.15,0.45,dot(n,l));
    ALBEDO = scatter_color.rgb;
    ALPHA = clamp(rim*day*intensity*scatter_color.a,0.0,1.0);
}
