shader_type spatial;
render_mode unshaded,cull_back;
// Artistic slow animation, not physical plasma simulation.
uniform vec4 base_color : source_color=vec4(0.78,0.17,0.02,1.0);
uniform vec4 detail_color : source_color=vec4(1.0,0.82,0.44,1.0);
uniform float body_seed=0.0;
uniform int compact_mode=0;
uniform float brightness : hint_range(0.0,3.0)=1.2;
varying vec3 direction;
void vertex(){direction=normalize(VERTEX);}
void fragment(){
    vec3 d=normalize(direction); float t=TIME*0.13+body_seed;
    float wave=sin(d.x*23.0+sin(d.z*13.0+t)*3.0+t)*sin(d.y*19.0+cos(d.x*17.0-t)*2.0);
    float detail=0.5+0.5*sin(d.z*41.0+wave*3.0);
    float v=clamp(0.52+wave*0.31+detail*0.17,0.0,1.0);
    if(compact_mode==1){float pole=pow(abs(dot(d,normalize(vec3(0.5,0.86,0.1)))),12.0);v=clamp(v*0.45+pole,0.0,1.0);}
    else if(compact_mode==2){v=clamp(v*0.5+pow(abs(sin(d.y*11.0+d.x*4.0+wave)),8.0)*0.7,0.0,1.0);}
    ALBEDO=mix(base_color.rgb,detail_color.rgb,v)*brightness;
}
