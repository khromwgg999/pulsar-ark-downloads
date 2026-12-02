shader_type spatial;
render_mode cull_back, specular_schlick_ggx;
// Godot 4 candidate. Low cost: 3 texture-free octaves, no screen buffers.
uniform vec4 ocean_color : source_color = vec4(0.025, 0.13, 0.22, 1.0);
uniform vec4 land_color : source_color = vec4(0.22, 0.39, 0.28, 1.0);
uniform vec4 ice_color : source_color = vec4(0.68, 0.79, 0.9, 1.0);
uniform float sea_level : hint_range(0.1, 0.9) = 0.49;
uniform float ice_latitude : hint_range(0.3, 0.99) = 0.78;
uniform float seed_offset = 12.0;
varying vec3 sphere_dir;
float hash3(vec3 p) {
    p = fract(p * 0.1031);
    p += dot(p, p.yzx + 33.33);
    return fract((p.x + p.y) * p.z);
}
float noise3(vec3 p) {
    vec3 i = floor(p); vec3 f = fract(p); f = f*f*(3.0-2.0*f);
    return mix(mix(mix(hash3(i),hash3(i+vec3(1,0,0)),f.x),
                   mix(hash3(i+vec3(0,1,0)),hash3(i+vec3(1,1,0)),f.x),f.y),
               mix(mix(hash3(i+vec3(0,0,1)),hash3(i+vec3(1,0,1)),f.x),
                   mix(hash3(i+vec3(0,1,1)),hash3(i+vec3(1,1,1)),f.x),f.y),f.z);
}
void vertex() { sphere_dir = normalize(VERTEX); }
void fragment() {
    vec3 d = normalize(sphere_dir);
    vec3 p = d*4.0 + vec3(seed_offset);
    float h = noise3(p)*0.58 + noise3(p*2.08)*0.28 + noise3(p*4.22)*0.14;
    float coast = smoothstep(sea_level-0.018, sea_level+0.018, h);
    float polar = smoothstep(ice_latitude-0.04, ice_latitude+0.05, abs(d.y)+0.06*(h-0.5));
    ALBEDO = mix(mix(ocean_color.rgb,land_color.rgb*(0.78+0.36*h),coast),ice_color.rgb,polar);
    ROUGHNESS = mix(mix(0.26,0.87,coast),0.66,polar);
    METALLIC = 0.0;
}
