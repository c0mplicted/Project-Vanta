#version 440
layout(location=0) in vec2 qt_TexCoord0;
layout(location=0) out vec4 fragColor;
layout(std140,binding=0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    vec2 extent;
    vec4 region;
    float curve;
    float tint;
    float diffusion;
    float fx;
};
layout(binding=1) uniform sampler2D backdrop;
void main(){
    vec2 uv=qt_TexCoord0;
    vec2 p=(uv-.5)*extent;
    vec2 corner=abs(p)-extent*.5+curve;
    float sd=length(max(corner,vec2(0.)))+min(max(corner.x,corner.y),0.)-curve;
    float a=1.-smoothstep(-1.,0.,sd);
    vec2 xy=region.xy+region.zw*(uv+(.5-uv)*.018*fx*exp(min(0.,sd)*.23));
    vec2 b=diffusion*vec2(.011,.018);
    vec3 c=texture(backdrop,xy).rgb*.2;
    if(diffusion>.01){
        for(int j=0;j<8;j++){
            float f=float(j)*2.4;
            c+=.1*texture(backdrop,xy+b*sqrt(float(j)+1.)*vec2(cos(f),sin(f))).rgb;
        }
    }else c*=5.;
    vec3 color=mix(c, mix(vec3(.097,.118,.163),vec3(.042,.051,.078),smoothstep(0.,.92,uv.y)),tint);
    float spec=pow(1.-uv.y,6.)*(.25+.75*pow(abs(uv.x-.5)*2.,3.));
    color+=vec3(.8,.88,1.)*(.055*spec*fx+(.105+.2*spec*fx)*(1.-smoothstep(.35,1.65,abs(sd))));
    color+=fx*(fract(52.982*fract(dot(p,vec2(.06711,.00583))))-.5)*.009;
    fragColor=vec4(color*a,a)*qt_Opacity;
}
