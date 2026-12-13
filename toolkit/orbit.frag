#version 440
layout(location=0) in vec2 qt_TexCoord0;
layout(location=0) out vec4 fragColor;
layout(std140,binding=0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    vec2 viewport;
    vec2 drift;
    float flight;
    float clockTime;
    float intensity;
    float stars;
    float glow;
    float light;
    float dust;
    float palette;
    float detail;
    float arrival;
    float spin;
};
layout(binding=1) uniform sampler2D terrain;
float random2(vec2 p) {
    vec3 v=fract(p.xyx*vec3(.1031,.11369,.13787));
    v+=dot(v,v.yzx+19.19);
    return fract((v.x+v.y)*v.z);
}
float flecks(vec2 p,float density) {
    vec2 q=p*density;
    float z=random2(floor(q));
    vec2 a=fract(q)-.14-.72*fract(vec2(196.3,514.72)*z);
    return smoothstep(.89,1.,z)*exp(-dot(a,a)*density*density*1.65);
}
void main(){
    vec2 uv=qt_TexCoord0;
    float aspect=viewport.x/viewport.y;
    vec2 p=(uv-vec2(.5,0.))*vec2(aspect,1.)-drift;
    float t=flight;
    // Project a sphere of unit radius. Move the eye towards its tangent plane.
    float radius=mix(.94,1.,arrival)*.263*exp(t*log((1.45*aspect+.5)/.263));
    float top=.083+.032*(1.-arrival)+.116*t+.105*sin(t*3.14159);
    vec2 q=(p-vec2(.12*t,top+radius))/radius;
    float h=length(q);
    float edge=(h-1.)*radius;
    vec2 dir=q/max(.00001,h);
    vec2 sun=normalize(vec2(-.38+.58*t,-1.));
    float facing=max(0.,dot(dir,sun));
    float spec=pow(facing,16.);
    vec3 blue=palette<.5?vec3(.22,.5,1.):palette<1.5?vec3(.56,.4,1.):vec3(.58,.72,.86);
    vec3 rim=mix(blue,vec3(.96,.83,1.),spec*.62);
    vec3 sky=vec3(.016,.021,.034)+blue*.032*exp(-dot(p-vec2(0.,.26),p-vec2(0.,.26))*3.);
    if(edge>-.002){
        vec2 sp=p+drift*.63;
        sky+=stars*(flecks(sp,27.)*.54+flecks(sp*1.22,43.)*.21);
        if(dust>0.)sky+=dust*stars*flecks(sp+clockTime*vec2(.001,.002),22.)*.27;
    }
    float fall=max(edge,0.);
    float energy=(.115+.43*facing+.51*spec)*glow;
    sky+=energy*blue*(.36*exp(-fall*9.)+.47*exp(-fall*48.)+.7*exp(-fall*208.));
    vec2 hot=q-sun;
    float glare=exp(-length(hot)*radius*31.);
    vec3 col=sky;
    if(edge<.002){
        float z=sqrt(max(0.,1.-h*h));
        float focal=1.65;
        float k=focal/radius;
        float d=sqrt(1.+k*k);
        float ray=(d-z)/(1.+h*h/(k*k));
        vec3 n=normalize(vec3(q*ray/k,d-ray));
        // Transform only the surface normal. Sun and atmospheric scattering
        // stay in view space. The spin axis is tilted 11 degrees from vertical.
        float pitch=.62*t*intensity;
        vec3 m=vec3(n.x,n.y*cos(pitch)+n.z*sin(pitch),n.z*cos(pitch)-n.y*sin(pitch));
        const vec3 axis=vec3(.190809,.981627,0.);
        m=m*cos(spin)+cross(axis,m)*sin(spin)+axis*dot(axis,m)*(1.-cos(spin));

        // All three planar coordinates stay inside the original texture.
        // No longitude cut, singular pole, fractional repeat or wrapped mip gradients.
        vec3 weight=m*m;
        weight*=weight;
        weight/=dot(weight,vec3(1.));
        vec2 freq=vec2(.178,.33);
        vec3 f=texture(terrain,.5+m.zy*freq).rgb*weight.x
              +texture(terrain,.5+m.xz*freq).rgb*weight.y
              +texture(terrain,.5+m.xy*freq).rgb*weight.z;
        float grain=.5;
        if(detail>.5){
            vec3 uvw=.5+m*.474+(f-.5)*.017;
            grain=dot(weight,vec3(texture(terrain,uvw.zy).b,
                                    texture(terrain,uvw.xz).b,
                                    texture(terrain,uvw.xy).b));
        }
        float relief=smoothstep(.31,.81,f.r*.65+f.g*.23+grain*.24);
        float diffuse=max(0.,dot(n,normalize(vec3(sun,-.79+.21*t))));
        vec3 surface=vec3(.014,.019,.031)+blue*(.025+relief*.066)*(.25+facing);
        surface+=mix(blue*.24,vec3(.8,.85,.98),relief)*diffuse*(.5+grain*.9);
        float depth=max(0.,-edge);
        float reflection=pow(max(0.,dot(n,normalize(vec3(.63,.62,.4)))),2.);
        surface+=(1.-t)*vec3(.32,.49,.72)*(.046+.092*relief+.048*grain+.048*reflection);
        surface+=(1.-t)*rim*(.09+.09*reflection)*exp(-depth*100.);
        surface+=energy*rim*(.33*exp(-depth*42.)+.62*exp(-depth*175.))*(.77+f.b*.45);
        // The horizon catches light slightly before the terrain emerges.
        surface*=mix(.36,1.,smoothstep(.02,.78,arrival));
        col=mix(surface,sky,smoothstep(-.00085,.00085,edge));
    }
    col+=glow*(vec3(.92,.95,1.)*(.18+facing*.91)*exp(-abs(edge)*800.)+rim*glare*.89);
    col+=glow*vec3(.53,.68,1.)*exp(-abs(hot.y)*radius*660.-abs(hot.x)*radius*12.)*.28;
    col=mix(col,col*vec3(.71,.76,.89),t);
    col+=(random2(floor(uv*viewport))-.5)*.012;
    fragColor=vec4(col*light,1.)*qt_Opacity;
}
