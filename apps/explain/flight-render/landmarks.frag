#version 330
in vec3 normal,world;
in float along;
flat in float groupId;
uniform vec3 eye;
uniform float fade,time;
out vec4 pixel;
void main(){
    vec3 n=normalize(normal),v=normalize(eye-world);
    float rim=pow(1.-abs(dot(n,v)),2.);
    float strip=pow(abs(dot(reflect(-v,n),normalize(vec3(-.48,.79,.38)))),7.);
    float collar=smoothstep(.025,.055,min(along,1.-along));
    vec3 steel=vec3(.14,.29,.36)*(.46+.8*rim)+vec3(.72,.88,.95)*strip*.76;
    vec3 gold=vec3(1.,.59,.12)*(.81+.32*rim)+vec3(.65,.45,.22)*strip;
    float pulse=exp(-pow((along-fract(time*.25))*7.,2.));
    pixel=vec4(mix(steel,gold+.12*pulse,groupId)*(.70+.30*collar)*fade,1);
}
