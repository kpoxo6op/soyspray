#version 330
uniform vec2 center;
uniform float scale,strength;
out vec4 pixel;
void main(){
    vec2 q=(gl_FragCoord.xy-center)/scale;
    float r=length(q);
    float intensity=exp(-r*r*1.4)+.35*exp(-r*.63)+.09*exp(-abs(q.y)*9.-abs(q.x)*.24);
    pixel=vec4(strength*intensity*vec3(1.,.76,.35),1.);
}
