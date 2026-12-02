shader_type spatial;
render_mode cull_back, specular_schlick_ggx;
// Shared surface family; individual colors and seeds per visible body.
// mode: 0 rock, 1 ice, 2 ocean, 3 volcanic, 4 asteroid/moon.
uniform int surface_mode = 0;
uniform vec4 base_color : source_color = vec4(0.20,0.12,0.08,1.0);
uniform vec4 detail_color : source_color = vec4(0.75,0.55,0.32,1.0);
uniform float body_seed = 0.0;
uniform float roughness_value : hint_range(0.0,1.0) = 0.75;
varying vec3 local_dir;
float hash3(vec3 p) {
    p = fract(p * 0.1031);
    p += dot(p,p.yzx+33.33);
    return fract((p.x+p.y)*p.z);
}
float noise3(vec3 p) {
    vec3 i=floor(p); vec3 f=fract(p); f=f*f*(3.0-2.0*f);
    return mix(mix(mix(hash3(i),hash3(i+vec3(1,0,0)),f.x),mix(hash3(i+vec3(0,1,0)),hash3(i+vec3(1,1,0)),f.x),f.y),mix(mix(hash3(i+vec3(0,0,1)),hash3(i+vec3(1,0,1)),f.x),mix(hash3(i+vec3(0,1,1)),hash3(i+vec3(1,1,1)),f.x),f.y),f.z);
}
void vertex(){local_dir=normalize(VERTEX);}
void fragment(){
    vec3 d=normalize(local_dir); vec3 p=d*6.0+vec3(body_seed);
    float broad=noise3(p)*0.66+noise3(p*2.7)*0.34;
    float grain=noise3(p*7.0);
    float ridges=1.0-abs(2.0*noise3(p*3.1)-1.0);
    float polar=smoothstep(0.68,0.9,abs(d.y)+0.1*(broad-0.5));
    vec3 color=mix(base_color.rgb,detail_color.rgb,clamp(broad+grain*0.12,0.0,1.0));
    ROUGHNESS=roughness_value;
    if(surface_mode==1){color=mix(color,detail_color.rgb,0.35+0.65*polar); color*=0.75+0.25*ridges;}
    else if(surface_mode==2){float land=smoothstep(0.63,0.68,broad);color=mix(base_color.rgb*(0.6+grain*0.4),detail_color.rgb,land);ROUGHNESS=mix(0.22,0.8,land);color=mix(color,vec3(0.72,0.83,0.9),polar);}
    else if(surface_mode==3){float fissure=smoothstep(0.92,0.99,ridges);color=mix(color*0.32,detail_color.rgb,fissure);EMISSION=detail_color.rgb*fissure*2.0;}
    else if(surface_mode==4){color*=0.72+0.28*grain;}
    ALBEDO=color; METALLIC=0.0;
}
