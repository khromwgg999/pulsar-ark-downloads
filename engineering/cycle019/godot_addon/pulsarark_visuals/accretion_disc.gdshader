shader_type spatial;
render_mode unshaded,cull_disabled,depth_draw_never,blend_add,shadows_disabled;
// Stylized accretion disk. No claim of relativistic ray tracing.
uniform vec4 inner_color : source_color=vec4(1.0,0.82,0.50,1.0);
uniform vec4 outer_color : source_color=vec4(0.8,0.14,0.025,1.0);
uniform float body_seed=0.0;
varying vec3 p;
void vertex(){p=VERTEX;}
void fragment(){
    float r=length(p.xz); float a=atan(p.z,p.x);
    float radial=clamp((r-0.47)/1.15,0.0,1.0);
    float mask=smoothstep(0.47,0.62,r)*(1.0-smoothstep(1.38,1.62,r));
    float spiral=0.5+0.5*sin(radial*42.0+a*4.0+body_seed-TIME*0.4);
    ALBEDO=mix(inner_color.rgb,outer_color.rgb,radial)*(0.65+spiral*0.35);
    ALPHA=mask*(0.5+spiral*0.45);
}
