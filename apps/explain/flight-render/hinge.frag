#version 330
in vec3 normal,world;
in float along;
flat in float groupId;
uniform vec3 eye;
uniform float fade,clock;
out vec4 pixel;
void main(){
  vec3 n=normalize(normal),view=normalize(eye-world);
  float facing=abs(dot(n,view));
  float softbox=pow(abs(dot(reflect(-view,n),normalize(vec3(-.4,.86,.30)))),8.);
  float seam=pow(max(0.,1.-abs(dot(n,normalize(vec3(.2,1.,.03))))),9.);
  vec3 hue=groupId>1.5?vec3(1.,.51,.12):groupId>.5?vec3(.08,1.,.79):vec3(.50,.67,.94);
  float core=groupId>1.5?.98:groupId>.5?.49:.21;
  float pulse=exp(-pow((along-fract(clock*.17))*7.,2.));
  vec3 c=hue*(core+.17*(1.-facing)+.55*seam+.19*pulse)+softbox*.78;
  pixel=vec4((1.-exp(-c*1.9))*fade,1.);
}
