'use strict';
// Navigation and pending renders are not edits. A failed draft can be undone
// without consuming the last good entry; an intentionally blank page is valid.
function createHistory(restore) {
  const entries=[];
  let cursor=-1, pending=false, restoring=false, lastField, lastTime=-Infinity;
  function sync() {
    $('undo').disabled=cursor<0 || (cursor===0 && !pending);
    $('redo').disabled=cursor+1>=entries.length;
  }
  function begin() {
    pending=!restoring;
    sync();
  }
  function commit(data,recipe) {
    const {page,...body}=data;
    const key=JSON.stringify({...body,recipe:recipe||undefined},(_,v)=>{
      if(v && typeof v==='object' && !Array.isArray(v))
        return Object.fromEntries(Object.keys(v).sort().map(k=>[k,v[k]]));
      return v;
    });
    const entry={key,page};
    const field=document.activeElement;
    const typing=field?.matches('textarea, #fields input, .matrix input') && !field.closest('dialog');
    const now=performance.now();
    if(entries[cursor]?.key===key) entries[cursor]=entry;
    else {
      const merge=typing && field===lastField && now-lastTime<420 && cursor>0 && cursor===entries.length-1;
      entries.splice(cursor+1);
      if(merge) entries.pop();
      entries.push(entry);
      if(entries.length>60) entries.shift();
      cursor=entries.length-1;
    }
    lastField=typing ? field : null;
    lastTime=now;
    pending=false;
    sync();
  }
  function travel(delta) {
    const index=cursor+(pending && delta<0 ? 0 : delta);
    const entry=entries[index];
    if(!entry) return;
    const {recipe,...data}=JSON.parse(entry.key);
    if(entry.page!=null) data.page=entry.page;
    cursor=index;lastField=null;pending=false;restoring=true;
    try { restore(data,recipe); }
    finally { restoring=false;sync(); }
  }
  return {begin,commit,travel};
}
