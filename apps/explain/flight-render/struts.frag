#version 330
in vec3 normal,world;
in float along;
flat in float groupId;
uniform vec3 eye,tint,accent;
uniform float time,reveal,fade;
out vec4 pixel;
void main(){
    vec3 n=normalize(normal), view=normalize(eye-world), r=reflect(-view,n);
    float softbox=pow(abs(dot(r,normalize(vec3(-.34,.86,.39)))),9.);
    float strip=exp(-pow((r.y+.16*r.x-.18)*17.,2.));
    float rim=pow(1.-abs(dot(n,view)),2.);
    float run=exp(-pow((along-fract(time*.25+groupId*.09))*6.,2.));
    vec3 hue=mix(tint,accent,.18+.22*sin(world.x*2.+world.y+time*.2));
    vec3 steel=vec3(.040,.048,.065)+hue*(.035+.22*rim)+vec3(.9,.96,.99)*(softbox*.95+strip*.7);
    if(mod(groupId,2.)>.5)steel+=mix(accent,vec3(1.),.16)*(.045+reveal*(.59+1.75*run));
    if(groupId>1.5){
        float gate=1.-smoothstep(.07,.5,reveal);
        steel=mix(steel,vec3(1.62,.77,.12)*(.81+.42*rim+softbox*.30),gate*.96);
    }
    // Machined sleeves around the structural joints.
    float collar=smoothstep(.04,.055,min(along,1.-along));
    steel=mix(steel*.29+vec3(.05),steel,collar);
    pixel=vec4(pow(1.-exp(-steel*1.5),vec3(.81))*fade,1.);
}
