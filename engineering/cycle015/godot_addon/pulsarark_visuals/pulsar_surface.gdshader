shader_type spatial;
render_mode unshaded, cull_back;
uniform vec4 cold_color : source_color = vec4(0.13,0.34,0.80,1.0);
uniform vec4 hot_color : source_color = vec4(0.66,0.87,1.0,1.0);
uniform vec3 magnetic_axis = vec3(0.36,0.93,0.0);
uniform float phase : hint_range(0.0, 6.283185) = 0.0;
uniform float brightness : hint_range(0.0,4.0) = 1.5;
varying vec3 local_dir;
void vertex() { local_dir = normalize(VERTEX); }
void fragment() {
    vec3 n = normalize(local_dir);
    float c = cos(phase); float s = sin(phase);
    vec3 a = normalize(vec3(c*magnetic_axis.x-s*magnetic_axis.z,magnetic_axis.y,s*magnetic_axis.x+c*magnetic_axis.z));
    float caps = pow(abs(dot(n,a)),12.0);
    float bands = 0.5+0.5*sin(26.0*dot(n,a)+4.0*sin(12.0*n.x));
    ALBEDO = mix(cold_color.rgb,hot_color.rgb,clamp(caps+0.15*bands,0.0,1.0));
    EMISSION = ALBEDO*brightness*(0.2+caps);
}
