#version 330
in vec3 local;
in vec3 endA, endB;
in float radius, family;
uniform vec3 eye;
uniform mat3 camera;
uniform vec2 resolution;
uniform float focal;
out vec3 normal, world;
out float along;
flat out float groupId;
void main(){
    vec3 axis=normalize(endB-endA);
    vec3 ref=abs(axis.y)>.85?vec3(1,0,0):vec3(0,1,0);
    vec3 u=normalize(cross(axis,ref)),v=cross(axis,u);
    normal=local.x*u+local.y*v;
    world=mix(endA,endB,local.z)+radius*normal;
    along=local.z; groupId=family;
    vec3 p=transpose(camera)*(world-eye);
    float near=.009, far=20.;
    gl_Position=vec4(p.x*focal*resolution.y/resolution.x,p.y*focal,
                     -(far+near)/(far-near)*p.z-2.*far*near/(far-near),-p.z);
}
