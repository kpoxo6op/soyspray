import './style.css';
import * as T from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import guide from './guide.json';
import { colors, model } from './model.js';

const $=s=>document.querySelector(s);
const canvas=$('canvas');
const scene=new T.Scene();
const camera=new T.OrthographicCamera(-1,1,1,-1,.1,1000);
const renderer=new T.WebGLRenderer({canvas,antialias:true,alpha:true});
renderer.setPixelRatio(Math.min(devicePixelRatio,2));
const light=new T.DirectionalLight(0xffffff,2.1);
light.position.set(-4,7,4);
scene.add(light,new T.HemisphereLight(0xffffff,0x9cb9e3,1.8));
const root=new T.Group();
scene.add(root);
const controls=new OrbitControls(camera,canvas);
controls.minZoom=.4;
controls.maxZoom=14;
controls.maxPolarAngle=Math.PI*.95;
const render=()=>renderer.render(scene,camera);
controls.addEventListener('change',render);
const labels=['Толстые','Длинные','Средние','Короткие'];
const use=[
  '2 толстые слева. Соедини их одним толстым штырьком. Сверху поставь большое кольцо. Вся эта деталь идёт в центр верхнего яруса.',
  'Самые длинные тонкие ставь целиком. По три на два нижних яруса. Нижний конец в маленькое гнездо, сверху маленькая чашка.',
  '12 средних соедини с короткими. Остальные ставь целиком, по три на два верхних яруса.',
  '12 коротких справа. К каждой присоедини одну среднюю тонким штырьком. Получится 12 удлинённых веток.'
];
const notes=[
  '', 'Версия 190 см. В основание вставь трубу ствола. Чередуй трубы и держатели. Все маленькие гнёзда смотрят вверх. Если ствол уже стоит, иди дальше.',
  'Отдели один тонкий штырёк. Зелёная короткая снизу, голубая средняя сверху. Надвинь обе до бортика. Сделай 12 таких пар.',
  'На нижнем ярусе возьми длинную тонкую без удлинителя. Вставь сверху в подсвеченное гнездо. Большое отверстие в центре оставь для макушки.',
  'Три пары поставь через одно гнездо. В промежутки вставь три одиночные трубки. Сверху на каждую ветку надень маленькую чашку.',
  'На каждом ярусе 3 пары и 3 одиночные. Вариант раскладки — длинные одиночные внизу, средние вверху. Всего 24 маленькие чашки.',
  'Соедини две толстые толстым штырьком. Большое кольцо надень ободом вверх. Вставь сборку в центр верхнего держателя.',
  'Надень чашку на ветку. Завяжи шар, проведи хвостик вниз через прорезь, оберни вокруг ножки и зацепи за соседнюю прорезь.',
  'Закрепи крупный шар на верхнем кольце за спицу. Распредели остальные по чашкам с противоположных сторон. Цвета трубок условные.'
];
let step,choice=1,tier=0,view,animation;
const slider=$('input');
function resize(){
  const {clientWidth:w,clientHeight:h}=canvas;
  if(!w||!h)return;
  const [,,width,height]=view.frame;
  const u=Math.max(width/w,height/h)/2;
  Object.assign(camera,{left:-w*u,right:w*u,top:h*u,bottom:-h*u});
  camera.updateProjectionMatrix();
  renderer.setSize(w,h,false);
  render();
}
function orient(above=false){
  const [x,y,,,tilt]=view.frame;
  controls.target.set(x,y,0);
  camera.position.set(x,y+(above?260:240*tilt),above?.1:240);
  camera.zoom=above?([4,5,8].includes(step)?1.3:1):1;
  controls.update();
  resize();
}
function progress(t){
  slider.value=Math.round(t*100);
  view.update(t);
  render();
}
function play(){
  cancelAnimationFrame(animation);
  const start=performance.now();
  function tick(now){
    const t=Math.min(1,(now-start)/(step===4||step===7?4400:2700));
    progress(t);
    if(t<1)animation=requestAnimationFrame(tick);
  }
  tick(start);
}
function show(){
  cancelAnimationFrame(animation);
  step=Math.max(0,guide.chapters.findIndex(c=>'#'+c.id===location.hash));
  root.traverse(o=>{o.geometry?.dispose();o.material?.dispose()});
  root.clear();
  view=model(root,step,choice,tier);
  $('#heading').textContent=guide.chapters[step].title;
  $('#track').style.setProperty('--done',100*(step+1)/guide.chapters.length+'%');
  $('#steps').selectedIndex=step;
  $('#back').disabled=!step;
  $('#next').textContent=step===8?'К деталям ↺':'Дальше →';
  $('#note').textContent=step?notes[step]:use[choice];
  $('#levels').hidden=step!==4;
  $('#choices').hidden=step!==0;
  [...$('#levels').children].forEach((button,i)=>button.setAttribute('aria-pressed',i===tier));
  $('#timeline').hidden=step===0;
  [...$('#choices').children].forEach((button,i)=>button.setAttribute('aria-pressed',i===choice));
  orient();
  if(!step||matchMedia('(prefers-reduced-motion: reduce)').matches)progress(1);
  else play();
}
function go(i){location.hash=guide.chapters[i].id}
guide.chapters.forEach((c,i)=>$('#steps').add(new Option((i+1)+' · '+c.title,c.id)));
['1 · низ','2','3','4 · верх'].forEach((label,i)=>{
  const button=document.createElement('button');
  button.textContent=label;
  button.style.setProperty('--c',colors[i<2?1:2]);
  button.onclick=()=>{tier=i;show()};
  $('#levels').append(button);
});
labels.forEach((label,i)=>{
  const button=document.createElement('button');
  button.textContent=label;
  button.style.setProperty('--c',colors[i]);
  button.onclick=()=>{choice=i;show()};
  $('#choices').append(button);
});
$('#steps').onchange=e=>go(e.target.selectedIndex);
$('#back').onclick=()=>go(step-1);
$('#next').onclick=()=>go((step+1)%guide.chapters.length);
$('#above').onclick=()=>orient(true);
$('#reset').onclick=()=>orient();
$('#play').onclick=play;
slider.oninput=()=>{cancelAnimationFrame(animation);progress(slider.value/100)};
addEventListener('hashchange',show);
show();
new ResizeObserver(resize).observe(canvas);
