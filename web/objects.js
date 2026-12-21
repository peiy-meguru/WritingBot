'use strict';
const PaperMath=(()=>{
  const grid=()=>Number($('snap').value);
  const round=v=>Math.round(v*100)/100;
  const snap=v=>round(Math.round(v/grid())*grid());
  const clamp=(n,l,h)=>Math.max(l,Math.min(h,n));
  return {grid,round,snap,clamp};
})();

// Only this model writes source ranges, overlay indices and placement overrides.
// Explicit splices carry identity even when adjacent paragraphs are identical.
function createObjects() {
  const machineKeys=['drag','power','wave','ppm'];
  let changes={},extras=[],raw='';
  const offsets=()=>({x:+$('offsetX').value,y:+$('offsetY').value});
  const overlay=item=>item.id.startsWith('o');
  function calibration() {
    const machine={};
    for(const k of machineKeys) if(+$(k).value!==+$(k).defaultValue) machine[k]=+$(k).value;
    return {offsetX:+$('offsetX').value,offsetY:+$('offsetY').value,machine};
  }
  function values() {
    const out={}, {offsetX,offsetY,machine}=calibration();
    if(extras.length) out.extras=structuredClone(extras);
    if(Object.keys(changes).length) out.adjust=structuredClone(changes);
    if(offsetX) out.offsetX=offsetX;
    if(offsetY) out.offsetY=offsetY;
    if(Object.keys(machine).length) out.machine=machine;
    return out;
  }
  function load(data) {
    const {adjust={},extras:annotations=[],offsetX=0,offsetY=0,machine={},...content}=data;
    changes=structuredClone(adjust); extras=structuredClone(annotations);raw=content.text||'';
    $('offsetX').value=offsetX;$('offsetY').value=offsetY;
    for(const k of machineKeys) $(k).value=machine[k]??$(k).defaultValue;
    return content;
  }
  function rebase(boundKinds=[]) {
    const next=$('text').value;
    if(docSpec && raw!==next && Object.keys(changes).length) {
      // Preserve coordinates on intact lines after a selection splice, and on
      // the first replaced block itself. Deleted rows cannot donate modifiers.
      const a=raw.split('\n'),b=next.split('\n');let left=0,tail=0;
      while(left<Math.min(a.length,b.length) && a[left]===b[left]) left++;
      while(tail<Math.min(a.length,b.length)-left && a.at(-1-tail)===b.at(-1-tail)) tail++;

      // One template field can replace both the table and a later chart. Their
      // bound source blocks remain the same objects even if neither line survives.
      const bound=new Map();
      for(const kind of boundKinds) {
        const starts=kind==='表格'?s=>s.startsWith('|')||s.startsWith('@列宽 '):s=>s.startsWith('@'+kind+' ');
        const before=a.findIndex(starts),after=b.findIndex(starts);
        if(before>=0 && after>=0) bound.set(before+1,after+1);
      }
      const mapped={};
      for(const [id,v] of Object.entries(changes)) {
        if(id.startsWith('o')) {mapped[id]=v;continue;}
        const [line,page]=id.split(':').map(Number);
        if(bound.has(line)) mapped[`${bound.get(line)}:${page}`]=v;
        else if(line<=left || (line===left+1 && line<=a.length-tail && line<=b.length-tail)) mapped[id]=v;
        else if(line>a.length-tail) mapped[`${line+b.length-a.length}:${page}`]=v;
      }
      changes=mapped;
    }
    raw=next;
  }
  function centered(item,axis) {
    return changes[item.id]?.['center'+axis.toUpperCase()]!=null;
  }
  function setPlacement(item,patch) {
    const v=changes[item.id]||{};
    for(const [k,val] of Object.entries(patch)) {
      if(k==='x'||k==='y') {
        const center='center'+k.toUpperCase();
        delete v[center];delete v[k];
        if(val==='center') v[center]=offsets()[k];
        // A snapped edge can have more decimals than the displayed millimetres.
        else if(val!=null) v[k]=+(val-offsets()[k]).toFixed(8);
      } else if(val==null) delete v[k];
      else v[k]=val;
    }
    if(Object.keys(v).length) changes[item.id]=v;else delete changes[item.id];
  }
  function getSource(item) {
    if(overlay(item)) return extras[Number(item.id.slice(1))].source;
    return $('text').value.split('\n').slice(item.start-1,item.end).join('\n');
  }
  function updateSource(item,value) {
    if(overlay(item)) {extras[Number(item.id.slice(1))].source=value;return;}
    leaveRecipe();
    const lines=raw.split('\n'),replacement=value.split('\n');
    const count=item.end-item.start+1;
    lines.splice(item.start-1,count,...replacement);
    if(count!==replacement.length) {
      const mapped={};
      for(const [id,v] of Object.entries(changes)) {
        const [line,page]=id.split(':').map(Number);
        if(id.startsWith('o') || line<=item.start) mapped[id]=v;
        else if(line>item.end) mapped[`${line+replacement.length-count}:${page}`]=v;
      }
      changes=mapped;
    }
    item.end=item.start+replacement.length-1;
    raw=$('text').value=lines.join('\n');
  }
  function remove(group,pages,items) {
    const removed=new Set(),rows=new Set(),parts=new Set(),lines=raw.split('\n');
    let body=false;
    for(const m of group) {
      if(overlay(m)) {removed.add(m.id);continue;}
      if(m.kind==='练字') {raw=$('text').value='';delete changes[m.id];continue;}
      body=true;
      const part=m.fragment;
      if(part) parts.add(m.id);
      if(part?.unit==='chars') {
        const line=lines[m.start-1].replaceAll('\t','    ').trimEnd();
        const prefix=line.match(/^(?:##? +|\\)/)?.[0]||'';
        const text=[...line.slice(prefix.length)];
        text.splice(part.begin,part.end-part.begin);
        const rest=text.join('');
        lines[m.start-1]=(!prefix && /^(?:@|# |## |---$|\||\\)/.test(rest)?'\\':prefix)+rest;
      } else {
        const first=part?.begin??m.start,limit=part?.end??m.end+1;
        for(let i=first;i<limit;i++) rows.add(i);
      }
    }
    // Compact both coordinate spaces just once. The identity of each
    // surviving object comes from the old snapshot, never its new index.
    const page=docSpec?.page||1;
    const selected=new Set(group.map(m=>m.id));
    const collapse=body && pages>1 && items.every(m=>overlay(m)||selected.has(m.id));
    const pageOf=n=>collapse && n>page?n-1:n;
    const indexes=new Map();
    let next=0;
    extras=extras.filter((extra,i)=>{
      const id='o'+i;
      if(removed.has(id)) return false;
      if(collapse) extra.page=Math.min(pageOf(extra.page),pages-1);
      indexes.set(id,'o'+next++);return true;
    });
    if(body) {
      leaveRecipe();
      let n=0;
      const kept=lines.filter((_,i)=>{
        if(rows.has(i+1)) return false;
        indexes.set(i+1,++n);return true;
      });
      if(kept.every(line=>!line.trim() || line.trimEnd()==='---')) kept.length=0;
      raw=$('text').value=kept.join('\n');
      if(collapse) docSpec.page=Math.min(page,pages-1);
    }
    const mapped={};
    for(const [id,v] of Object.entries(changes)) {
      if(id.startsWith('o')) {
        if(indexes.has(id)) mapped[indexes.get(id)]=v;
      } else if(body) {
        const [line,sheet]=id.split(':').map(Number);
        if(indexes.has(line) && !parts.has(id)) mapped[`${indexes.get(line)}:${pageOf(sheet)}`]=v;
      } else mapped[id]=v;
    }
    changes=mapped;
  }
  function appendObject(source,patch) {
    const id='o'+extras.length;
    extras.push({page:docSpec?.page||1,source});setPlacement({id},patch);
    return id;
  }
  function reset(item) {delete changes[item.id];}
  return {values,load,calibration,offsets,rebase,centered,setPlacement,appendObject,
    getSource,updateSource,remove,reset,placement:item=>changes[item.id]||{}};
}
