#version 330
// Unfold the virtual corridors by tracing reflected rays inside the regular cell.
// The first face is an open window. Inset light rails stay attached to each face.
out vec4 pixel;
uniform vec2 resolution;
uniform vec3 eye;
uniform mat3 camera;
uniform float focal, time, reveal, fade;
uniform vec4 planes[12];
uniform int faceCount;
uniform vec3 tint, accent;

vec3 studio(vec3 ray) {
    float softbox = pow(max(0.,dot(ray,normalize(vec3(-.5,.84,-.2)))),7.);
    return vec3(.015,.019,.025) + vec3(.083,.104,.102)*softbox
           + .025*pow(1.-abs(ray.y),4.);
}
void main(){
    vec2 uv = (2.*gl_FragCoord.xy-resolution)/resolution.y;
    vec3 rd = normalize(camera * vec3(uv,-focal));
    vec3 origin = eye;
    float enter = -1e4, leave = 1e4;
    int front = 0;
    for(int i=0;i<faceCount;i++){
        float denom=dot(planes[i].xyz,rd);
        float h=planes[i].w-dot(planes[i].xyz,origin);
        if(abs(denom)<1e-6){if(h<0.) {pixel=vec4(studio(rd)*fade,1.);return;} continue;}
        float t=h/denom;
        if(denom<0. && t>enter){enter=t;front=i;}
        if(denom>0.)leave=min(leave,t);
    }
    vec3 col = studio(rd);
    if (leave>max(enter,0.)) {
        vec3 throughput=vec3(1.);
        col=vec3(.002,.004,.007);
        float traveled=0.;
        if(enter>0.) origin += rd*(enter+.0001);
        for(int depth=0;depth<15;depth++){
            float hit=1e4;
            int face=0;
            for(int i=0;i<faceCount;i++){
                float denom=dot(planes[i].xyz,rd);
                if(denom>1e-5){
                    float t=(planes[i].w-dot(planes[i].xyz,origin))/denom;
                    if(t>=0. && t<hit){hit=t;face=i;}
                }
            }
            vec3 pos=origin+rd*hit;
            traveled+=hit;
            float edge=5.;
            for(int i=0;i<faceCount;i++) if(i!=face){
                float d=planes[i].w-dot(planes[i].xyz,pos);
                edge=min(edge,d);
            }
            float incidence=abs(dot(rd,planes[face].xyz));
            float aa=clamp((traveled+.3)*1.3/(resolution.y*max(.26,incidence)),.0008,.036);
            float strip=abs(edge-.035);
            float led=1.-smoothstep(.003-aa*.3,.004+aa,strip);
            float glow=exp(-strip*120.);
            float seam=1.-smoothstep(.006,.030+aa,edge);
            float wave=.5+.5*cos(dot(pos,vec3(1.5,2.2,1.))+float(face)*.42-time*.43);
            vec3 hue=mix(tint,accent,.22*wave+.20*reveal);
            float chase=exp(-pow((float(depth)-mod(time*1.1,19.))*.65,2.));
            vec3 lamp=mix(hue,vec3(.99,.99,.97),.54)+reveal*chase*accent*.72;
            col+=throughput*(lamp*led*1.48 + hue*glow*.14 + hue*(.0018+.0032*wave));
            // A dark steel bevel separates successive reflections. Slightly tinted
            // mirrors lose intensity with each bounce, making distant layers legible.
            throughput*=mix(vec3(.77,.795,.805),vec3(.15),clamp(seam*.90+led*.95,0.,1.));
            rd=reflect(rd,planes[face].xyz);
            origin=pos+rd*.00012;
        }
        col+=throughput*vec3(.025,.033,.045);
        if(enter>0. && front!=0) col=mix(col,studio(rd)+tint*.05,.18);
    }
    // Soft shoulder keeps the white core and its coloured halo distinct.
    col=1.-exp(-col*1.38);
    col=pow(col,vec3(.79));
    pixel=vec4(col*fade,1.);
}
