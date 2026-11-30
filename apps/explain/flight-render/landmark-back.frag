#version 330
in vec2 uv;
uniform vec3 viewDir;
uniform float fade;
uniform sampler2D chamber;
out vec4 pixel;
void main(){
    vec2 drift=vec2(dot(viewDir,vec3(.13,0,.07)), viewDir.y*.11);
    vec3 reflected=texture(chamber,.5+.34*uv+drift).rgb;
    float pool=exp(-1.6*dot(uv,uv));
    pixel=vec4(fade*(vec3(.012,.025,.034)+pool*vec3(.023,.045,.059)+.18*reflected),1.);
}
