(()=>{
const d=document,h=d.documentElement,$=(s,r=d)=>r.querySelector(s),all=(s,r=d)=>[...r.querySelectorAll(s)],A=$('#labels').dataset,B=d.body.dataset.book,C=d.body.dataset.ref,P='reading.',K=P+B+'.',M={},D=()=>Date.now()/1000|0,E=()=>new Date().toLocaleDateString('sv-SE');
function F(k,f={}){try{return k in M?M[k]:JSON.parse(localStorage.getItem(k))??f}catch{return f}}
function G(k,v){M[k]=v;try{localStorage.setItem(k,JSON.stringify(v));return true}catch{return false}}
function H(){let v={...M};try{for(let i=0;i<localStorage.length;i++){let k=localStorage.key(i);if(k.startsWith(P))v[k]=F(k)}}catch{}for(let k of ['theme','size','view','format'])v[P+k]=h.dataset[k];return v}
function I(tag,ax,p){let n=d.createElement(tag);n.textContent=ax;p?.append(n);return n}
function J(ax,ai,p){let n=I('a',ax,p);n.href=ai;return n}
const L={theme:A.themes.split(' '),size:A.sizes.split(' '),view:A.views.split(' '),format:['prose','code']};
function N(){
 const button=$('#code-format');
 if(button && (h.dataset.format==='code'||$('.code-prose'))){
  import(button.dataset.module).then(m=>m.render(h.dataset.format==='code')).catch(()=>{
   if(h.dataset.format==='code')O('format','prose');
  });
 }
 all('[data-set]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.value===h.dataset[b.dataset.set]));$('meta[name="theme-color"]').content=getComputedStyle(h).getPropertyValue('--bg').trim()}
function O(k,v){h.dataset[k]=v;M[P+k]=v;try{localStorage.setItem(P+k,v)}catch{}let t=F(P+'updated');t[k]=D();G(P+'updated',t);N()}
N();matchMedia('(prefers-color-scheme:dark)').addEventListener?.('change',N);
const Q=n=>O('size',''+Math.max(-2,Math.min(2,(+h.dataset.size||0)+n))),R=$('#sheet'),S=()=>F(K+'kept');let T,U;
function V(n){let x=S()[C+'#'+n];return !!x&&!x.deleted}
function W(){all('[data-keep]').forEach(b=>{let x=V(b.dataset.keep);b.textContent=x?A.kept:A.keep;b.setAttribute('aria-pressed',x)});$('.sheet-keep',R).textContent=V(U)?A.kept:A.keep}
function X(n){let v=S();v[C+'#'+n]={t:D(),deleted:V(n)};G(K+'kept',v);W()}
function Y(){if(!R.classList.contains('open'))return;R.classList.remove('open');R.setAttribute('aria-hidden','true');R.inert=true;T?.focus()}
function Z(a,t,ax,why,n){T=a;U=n;t.removeAttribute('id');$('.t',R).replaceChildren(t);$('.d',R).textContent=ax;$('.why',R).textContent=why;$('.sheet-keep',R).hidden=!n;W();R.inert=false;R.classList.add('open');R.setAttribute('aria-hidden','false');$('.close',R).focus()}
const aa=$('#notes'),ab=$('#done'),ac=$('#morning');let ad=false,ae;
function af(){if(!ad)return;ad=false;let ok=aa?G(K+'notes.'+C,{text:aa.value,t:D()}):G(K+'days.'+E(),{morning:ac.value,evening:$('#evening').value,t:D()});$('#saved').textContent=ok?A.saved:A.storage}
function ag(){ad=true;clearTimeout(ae);ae=setTimeout(af,400)}
addEventListener('pagehide',af);
if(aa){aa.value=F(K+'notes.'+C).text||'';aa.oninput=ag}
if(ab){ab.checked=!!F(K+'done')[C];ab.onchange=()=>{let v=F(K+'done'),t=F(K+'done-updated');v[C]=ab.checked?E():null;t[C]=D();G(K+'done',v);G(K+'done-updated',t)};let p=F(K+'pos')[C];if(p?.s>1&&!ab.checked&&$('#o'+p.s)){let r=$('.resume');r.hidden=false;r.textContent=A.stopped+p.s+'. ';J(A.continue,'#o'+p.s,r)}W();if('IntersectionObserver'in window){let ar=0,ap;function aq(){if(!ap)return;let v=F(K+'pos');v[C]={s:ap,t:D()};G(K+'pos',v);ar=Date.now();ap=0}let ob=new IntersectionObserver(es=>{for(let e of es)if(e.isIntersecting)ap=+e.target.id.slice(1);if(Date.now()-ar>=1000)aq();else setTimeout(aq,1000-(Date.now()-ar))},{rootMargin:'-25% 0px -65% 0px'});all('.o[id]').forEach(p=>ob.observe(p));addEventListener('pagehide',aq)}}
d.onclick=e=>{let b=e.target.closest('button'),g=e.target.closest('a.g'),dp=$('.disp');if(dp.open&&!e.target.closest('.disp'))dp.open=false;if(R.classList.contains('open')&&!e.target.closest('#sheet'))Y();if(b?.dataset.set)return O(b.dataset.set,b.dataset.set==='format'&&h.dataset.format==='code'?'prose':b.dataset.value);if(b?.dataset.size)return Q(+b.dataset.size);if(b?.classList.contains('close'))return Y();if(b?.classList.contains('sheet-keep'))return X(U);if(b?.dataset.keep)return X(b.dataset.keep);if(b?.classList.contains('write-on')){aa.value+=(aa.value?'\n\n':'')+'> '+b.previousElementSibling.textContent+'\n\n';aa.focus();aa.setSelectionRange(aa.value.length,aa.value.length);ag()}if(g){e.preventDefault();if(getComputedStyle(g.nextElementSibling).display!=='none')return;let dt=$(g.hash),dd=dt.nextElementSibling;Z(g,dt.cloneNode(true),$('.meaning',dd).textContent,$('.why',dd)?.textContent||'',g.closest('.o').id.slice(1))}};
d.onkeydown=e=>{if(e.metaKey||e.ctrlKey||e.altKey||e.target.closest('textarea,input,select,[contenteditable]'))return;let k=e.key;if(k==='Escape'){Y();$('.disp').open=false}if(['j','ArrowRight','k','ArrowLeft'].includes(k)){let a=$(k==='j'||k==='ArrowRight'?'a[rel=next]':'a[rel=prev]');if(a)location.href=a.href}if(k==='t')O('theme',L.theme[(L.theme.indexOf(h.dataset.theme)+1)%4]);if(k==='+')Q(1);if(k==='-'||k==='−')Q(-1);if(k==='s'&&innerWidth>=1200)O('view',h.dataset.view==='facing'?'stacked':'facing')};
const ah=(r=d)=>all('template[data-chapter]',r).map(t=>({...t.dataset,html:t.content})),ai=c=>$('a',c.html).getAttribute('href');
function aj(ay,id){let cs=ah(ay),k=P+id+'.',v=F(k+'done'),ps=F(k+'pos'),order=c=>F(k+'done-updated')[c.chapter]||Date.parse(v[c.chapter])/1000,ar=cs.filter(c=>v[c.chapter]).sort((a,b)=>order(a)-order(b)).at(-1),aw=cs.filter(c=>ps[c.chapter]).sort((a,b)=>ps[a.chapter].t-ps[b.chapter].t).at(-1),av=ar?cs[cs.indexOf(ar)+1]:cs[0],n=1;if(aw&&(!ar||ps[aw.chapter].t>order(ar))){av=aw;n=ps[aw.chapter].s}let box=$('.progress',ay);if(box&&(ar||aw)){I('p',`${cs.filter(c=>c.work==='handbook'&&v[c.chapter]).length}${A.of}${cs.find(c=>c.work==='handbook')?.total||0} ${A.read}`,box);if(av)J(A.resume+av.cite+(n>1?', '+A.section.toLowerCase()+n:'')+'.',ai(av)+(n>1?'#o'+n:''),box);if(ar)box.append($('.carry',ar.html).cloneNode(true))}all('[data-chapter-link]',ay).forEach(a=>$('.status',a).textContent=(v[a.dataset.chapterLink]?'✓ ':'')+(F(k+'notes.'+a.dataset.chapterLink).text?'notes':''));all('.work-progress',ay).forEach(p=>p.textContent=`${cs.filter(c=>c.work===p.dataset.work&&v[c.chapter]).length}${A.of}${p.dataset.total}${A.done}`);return ar}
if(d.body.dataset.page==='shelf')all('.shelf-book').forEach(s=>aj(s,s.dataset.book));else if(d.body.dataset.page==='book')aj(d,B);
const cs=ah(),ak=$('#entries');
function al(p){let v=H();Object.keys(v).filter(k=>k.startsWith(K+'days.')).sort().reverse().forEach(k=>{I('h2',k.slice(-10),p);for(let name of ['morning','evening'])if(v[k][name]){I('h3',name==='morning'?A.morning:A.evening,p);I('p',v[k][name],p)}})}
function am(){ak.replaceChildren();for(let c of cs){let r=c.chapter,n=F(K+'notes.'+r).text,ps=all('[data-section]',c.html).filter(p=>{let x=S()[r+'#'+p.dataset.section];return x&&!x.deleted});if(!n&&!ps.length)continue;ak.append($('h2',c.html).cloneNode(true));for(let p of ps){I('blockquote',p.textContent,ak);J(c.cite+'.'+p.dataset.section,ai(c)+'#o'+p.dataset.section,ak)}if(n)I('p',n,ak)}al(ak);if(!ak.children.length)I('p',A.empty,ak)}
function an(ext,ax,type){let u=URL.createObjectURL(new Blob([ax],{type})),a=J('',u,d.body);a.download=B+'-notes-'+E()+ext;a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(u),1000)}
function ao(v){
const as=x=>{if(!x)throw Error(A.invalid)},at=(k,x,id,v)=>k.endsWith('.done')?(v[k+'-updated']?.[id]||Date.parse(x)/1000||0):typeof x==='number'?x:x?.t||0;
as(v&&typeof v==='object');let out={},old=H();
for(let [k,x]of Object.entries(v)){as(k.startsWith(P));let n=k.slice(8),a=old[k]||{};
if(L[n]){as(L[n].includes(x));if((v[P+'updated']?.[n]||0)>=(old[P+'updated']?.[n]||0))out[k]=x;continue}
as(x&&typeof x==='object');if(/\.(notes|days)\./.test(k)){as(Number.isFinite(x.t));if(x.t>=(a.t||0))out[k]=x;continue}
let r={__proto__:null,...a};for(let [id,y]of Object.entries(x)){if(at(k,y,id,v)>=at(k,a[id],id,old))r[id]=y}out[k]=r}return out}

if(ak){am();$('#export').onclick=()=>{af();am();an('.md',A.heading+'\n\n'+[...entries.children].map(n=>(n.tagName==='H2'?'## ':n.tagName==='H3'?'### ':n.tagName==='BLOCKQUOTE'?'> ':'')+n.textContent).join('\n\n'),'text/markdown');an('.json',JSON.stringify(H(),null,2),'application/json')};$('#erase').onclick=()=>$('#confirm-erase').hidden=false;$('#erase-no').onclick=()=>$('#confirm-erase').hidden=true;$('#erase-yes').onclick=()=>{let ok=true;for(let k of Object.keys(H())){delete M[k];try{localStorage.removeItem(k)}catch{ok=false}}Object.assign(h.dataset,{theme:'auto',size:'0',view:'stacked',format:'prose'});N();am();$('#confirm-erase').hidden=true;$('#message').textContent=ok?A.erased:A.eraseError};$('#import').onchange=async e=>{try{let f=e.target.files[0];if(!f) return;let v=ao(JSON.parse(await f.text())),ok=true;for(let [k,x]of Object.entries(v)){let n=k.slice(8);if(L[n]){h.dataset[n]=x;M[k]=x;try{localStorage.setItem(k,x)}catch{ok=false}}else ok=G(k,x)&&ok}N();am();$('#message').textContent=ok?A.imported:A.storage}catch(x){$('#message').textContent=A.importError+x.message}e.target.value=''}}
if(ac){let v=F(K+'days.'+E());$('#date').textContent=E();for(let n of ['morning','evening']){$('#'+n).value=v[n]||'';$('#'+n).oninput=ag}let c=aj(d,B);if(c)$('#last-practice').append($('.carry',c.html).cloneNode(true),$('.exercise',c.html).cloneNode(true));al($('#past-days'))}
{let Z=I('button',A.back,d.body),r;Z.className='back';Z.hidden=1;all('.sref').forEach(a=>a.onclick=()=>{Z.hidden=!(r=a)});Z.onclick=()=>history.back();onpopstate=()=>{if(!Z.hidden&&location.hash!=r.hash){r.focus({preventScroll:1});Z.hidden=1}}}
})();
