shader_type spatial;
render_mode cull_back;
uniform vec4 base_color : source_color=vec4(0.22,0.09,0.03,1.0);
uniform vec4 detail_color : source_color=vec4(0.8,0.57,0.24,1.0);
uniform float body_seed=0.0;
uniform float band_count : hint_range(3.0,24.0)=11.0;
uniform float drift : hint_range(0.0,0.5)=0.07;
varying vec3 direction;
void vertex(){direction=normalize(VERTEX);}
void fragment(){
    vec3 d=normalize(direction);
    float phase=body_seed+TIME*drift;
    float turbulent=sin(d.x*14.0+phase)*cos(d.z*11.0-phase)*0.17+sin(d.z*29.0+d.y*8.0)*0.035;
    float v=0.5+0.5*sin((d.y+turbulent)*band_count*3.14159);
    float narrow=0.5+0.5*cos((d.y+turbulent)*band_count*9.3+phase);
    ALBEDO=mix(base_color.rgb,detail_color.rgb,clamp(v*0.8+narrow*0.2,0.0,1.0));
    ROUGHNESS=0.88; METALLIC=0.0;
}
