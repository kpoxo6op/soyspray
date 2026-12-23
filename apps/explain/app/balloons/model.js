import * as T from 'three';

export const colors = ['#ff97cb','#ffbe53','#62caff','#65efb4'];
const [thick,long,medium,short] = colors;
const white='#e0ecff', pin='#fff088';
const turn = Math.PI*2;
const yAxis = new T.Vector3(0,1,0);

function group(parent,x=0,y=0,z=0){
  const g=new T.Group();
  parent.add(g);
  g.position.set(x,y,z);
  return g;
}
function mesh(parent,geometry,color,x,y,z){
  const m=new T.Mesh(geometry,new T.MeshPhongMaterial({color,side:T.DoubleSide,shininess:45}));
  m.position.set(x,y,z);
  parent.add(m);
  return m;
}
function rod(parent,y,h,r,color,x=0,z=0,open=false){
  return mesh(parent,new T.CylinderGeometry(r,r,h,24,1,open),color,x,y+h/2,z);
}
function ring(parent,h,r,width,color){
  const rim=mesh(parent,new T.TorusGeometry(r,width,8,40),color,0,h,0);
  rim.rotation.x=Math.PI/2;
}
function joint(g,y,r){
  rod(g,y-1.7,3.4,r*.78,pin);
  rod(g,y-.14,.28,r*1.34,pin);
}
function cup(parent,y,big=false){
  const g=group(parent,0,y);
  rod(g,-1.3,1.5,big?.82:.54,white,0,0,true);
  if(big){
    ring(g,2.6,3.8,.18,white);
    for(let i=0;i<4;i++){
      const spoke=group(g);
      spoke.rotation.y=i*turn/4;
      rod(spoke,0,4.6,.14,white).geometry.translate(0,2.3,0);
      const arm=spoke.children[0];
      arm.position.y=0;
      arm.rotation.z=-.97;
    }
  }else{
    for(let i=0;i<3;i++){
      mesh(g,new T.CylinderGeometry(2.2,.54,1.2,24,1,true,i*turn/3+.13,turn/3-.26),white,0,.6,0);
    }
  }
}
function balloon(g,y,r,color){
  const ball=mesh(g,new T.SphereGeometry(r,32,24),color,0,y+r*1.1,0);
  ball.scale.y=1.13;
}
function socket(parent,angle,selected){
  const g=group(parent,1.85*Math.sin(angle),0,1.85*Math.cos(angle));
  rod(g,0,1.2,.5,selected?pin:white,0,0,true);
  ring(g,1.2,.5,.07,selected?pin:white);
  rod(g,.12,.04,.48,'#192536');
  return g;
}
function hub(g,empty){
  rod(g,-.6,.7,2.55,white);
  rod(g,-1.8,empty?4:2.9,1.15,white,0,0,true);
  if(empty)ring(g,2.2,1.14,.08,white);
}

// Each moving group starts one displacement away and seats at progress 1.
export function model(root,step,choice,tierIndex){
  const moves=[];
  function slide(g,distance,delay=0,end=1){
    const fixed=g.position.y;
    moves.push(t=>{
      const k=T.MathUtils.clamp((t-delay)/(end-delay),0,1);
      g.position.y=fixed+distance*(1-k*k*(3-2*k));
    });
  }
  let frame=[0,0,40,48,.24];
  if(step===0){
    frame=[0,17,41,44,.18];
    let x=-18;
    [2,6,18,12].forEach((n,i)=>{
      for(let j=0;j<n;j++){
        const r=i===0?.72:.32;
        const tube=rod(root,0,[33,34,28.5,19.5][i],r,colors[i],x,0,true);
        if(i!==choice)tube.material.color.multiplyScalar(.23);
        else slide(tube,-3);
        x+=i===0?1.8:.82;
      }
      x+=1.6;
    });
  }else if(step===2){
    frame=[0,4.5,14,64,.08];
    joint(root,0,.59);
    slide(rod(root,-19.5,19.4,.59,short,0,0,true),-5);
    slide(rod(root,.1,28.4,.59,medium,0,0,true),5);
  }else if(step===3){
    frame=[0,1.6,8,10,.65];
    hub(root,false);
    rod(root,-8,20,.98,white);
    for(let i=0;i<6;i++){
      const g=socket(root,i*turn/6,i===0);
      if(i===0)slide(rod(g,.2,12,.34,long),4);
    }
  }else if(step===7){
    frame=[0,1,8,10,.28];
    rod(root,-7,6.6,.32,long);
    const holder=group(root);
    cup(holder,0);
    slide(holder,2.4,0,.38);
    const ball=group(holder);
    balloon(ball,.75,3.6,'#fc548c');
    slide(ball,5,.38,.7);
    const points=[[0,1,1],[0,.6,1.6],[0,-.5,.66]];
    for(let i=1;i<=20;i++)points.push([.69*Math.sin(i*turn/20),-.56-i*.015,.69*Math.cos(i*turn/20)]);
    points.push([.9,-1.2,.8]);
    const tie=mesh(holder,new T.TubeGeometry(new T.CatmullRomCurve3(points.map(p=>new T.Vector3(...p))),50,.11,8), '#fc548c',0,0,0);
    moves.push(t=>tie.geometry.setDrawRange(0,48*Math.floor(50*T.MathUtils.clamp((t-.7)/.3,0,1))));
  }else if(step===6){
    frame=[0,33,20,94,.13];
    hub(root,true);
    for(let i=0;i<6;i++)socket(root,i*turn/6,false);
    const top=group(root);
    rod(top,0,32.9,.72,thick);
    joint(top,33,.72);
    const upper=group(top,0,33);
    rod(upper,.1,32.9,.72,thick);
    const wheel=group(upper,0,33);
    cup(wheel,0,true);
    slide(upper,6,0,.35);
    slide(wheel,6,.35,.65);
    slide(top,6,.65,1);
  }else{
    const single=step===4;
    const full=step===8;
    frame=single?[0,22,44,64,.32]:full?[0,105,66,244,.12]:step===1?[0,66,33,164,.19]:[0,83,48,200,.17];
    if(!single){
      rod(root,0,2,10,white);
      rod(root,2,2,1.6,white);
    }
    for(let j=0;j<(single?1:4);j++){
      const tier=group(root,0,single?0:31+29*j);
      if(!single)rod(tier,-29,29,.98,white);
      if(step===1)slide(tier,7*(j+1),j*.22,j*.22+.34);
      hub(tier,j===3);
      for(let i=0;i<6;i++){
        const angle=i*turn/6;
        const slot=socket(tier,angle,false);
        if(step===1)continue;
        const arm=group(slot,0,.3);
        const length=i%2===0 ? 48 : ((single?tierIndex:j)<2 ? 34 : 28.5);
        arm.quaternion.setFromUnitVectors(yAxis,new T.Vector3(.32*Math.sin(angle),1,.32*Math.cos(angle)).normalize());
        if(length===48){
          rod(arm,0,19.5,.32,short);
          joint(arm,19.5,.32);
          rod(arm,19.5,28.5,.32,medium);
        }else rod(arm,0,length,.32,length===34?long:medium);
        cup(arm,length);
        if(single || step===5){
          const start=single?i*.13:j*.22;
          slide(arm,9,start,start+.34);
          moves.push(t=>arm.visible=t>=start);
        }
        if(full){
          const b=group(arm,0,length);
          balloon(b,1,7.8,i%2?'#ffb845':'#ff5187');
          moves.push(t=>b.scale.setScalar(T.MathUtils.clamp((t*28-(j*6+i))/4,0,1)));
        }
      }
      if(full && j===3){
        rod(tier,0,66,.72,thick);
        cup(tier,66,true);
        const b=group(tier,0,68);
        balloon(b,0,10,'#ff5187');
        moves.push(t=>b.scale.setScalar(T.MathUtils.clamp((t*28-24)/4,0,1)));
      }
    }
  }
  return {frame,update:t=>moves.forEach(fn=>fn(t))};
}
