shader_type spatial;
render_mode cull_disabled, unshaded, depth_draw_never, shadows_disabled;
uniform vec4 dust_color : source_color = vec4(0.67,0.60,0.47,1.0);
uniform float inner_radius = 1.25;
uniform float outer_radius = 2.10;
uniform float opacity : hint_range(0.0,1.0) = 0.72;
uniform vec3 star_direction_local = vec3(1.0,0.35,0.2);
uniform float planet_radius = 1.0;
varying vec3 local_position;
void vertex() { local_position = VERTEX; }
void fragment() {
    float r = length(local_position.xz);
    float x = clamp((r-inner_radius)/max(outer_radius-inner_radius,0.001),0.0,1.0);
    float envelope = smoothstep(0.0,0.035,x)*(1.0-smoothstep(0.96,1.0,x));
    float bands = 0.60+0.25*sin(105.0*x)+0.13*sin(271.0*x+1.3);
    float gap = smoothstep(0.014,0.028,abs(x-0.64));
    vec3 l = normalize(star_direction_local);
    float along = dot(local_position,l);
    float ray_dist = length(local_position-along*l);
    float shadow = along<0.0 ? smoothstep(planet_radius*0.94,planet_radius*1.04,ray_dist) : 1.0;
    ALBEDO = dust_color.rgb*(0.18+0.82*shadow);
    ALPHA = clamp(envelope*bands*gap*opacity*dust_color.a,0.0,1.0);
}
