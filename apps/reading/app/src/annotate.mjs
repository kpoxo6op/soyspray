import {readFileSync} from 'node:fs';
const entries=new Map();
for(const line of readFileSync(new URL('./vocabulary.psv',import.meta.url),'utf8').trim().split('\n')){
  const [forms,plain]=line.split('|');
  const key='word-'+forms.split(' ')[0];
  for(const form of forms.split(' ')){
    if(entries.has(form)||!plain)throw Error(line);
    entries.set(form,{key,plain});
  }
}
// Each language starts fresh. Preserve authored phrases and group inflections by entry.
export function annotate(chapters, english){
  const seen=new Set();
  function mark(label,key){
    if(seen.has(key))return label;
    seen.add(key);
    return '[['+label+'|'+key+']]';
  }
  return chapters.map(c=>{
    const glosses={...c.glosses};
    const sections=c.sections.map(s=>({...s,original:s.original.replace(/\[\[([^|]+)\|([a-z0-9-]+)\]\]|_[^_]+_|\b[a-z]+\b/gi,(word,label,id)=>{
      if(id)return mark(label,id);
      const term=word.toLowerCase(), entry=entries.get(term);
      if(!english||!entry||seen.has(entry.key))return word;
      glosses[entry.key]={term,plain:entry.plain};
      return mark(word,entry.key);
    })}));
    return {...c,glosses,sections};
  });
}
