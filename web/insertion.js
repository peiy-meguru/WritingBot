'use strict';
// A floating object is simulated in place, including any ink underneath it.
// One dialog owns the job until it is cancelled or handed off to the editor.
function createInsertion(signal, readSource, hand) {
  const view=append('div','');view.id='drawingPreview';view.hidden=true;
  const clip=append('div','',view);
  const info=append('div','');info.id='insertInfo';
  const status=append('p','',info);status.id='insertStatus';status.hidden=true;
  const zoom=append('button','原大查看',info);zoom.id='inspectInk';zoom.hidden=true;
  zoom.setAttribute('aria-controls',view.id);
  function inspect(native) {
    view.classList.toggle('native',native);
    zoom.textContent=native?'适应窗口':'原大查看';
    if(native) {
      view.scrollLeft=(view.scrollWidth-view.clientWidth)/2;
      view.scrollTop=(view.scrollHeight-view.clientHeight)/2;
    }
  }
  zoom.onclick=()=>inspect(!view.classList.contains('native'));
  let draft,timer;
  function message(text,error=false) {
    status.hidden=!text;status.textContent=text;
    status.setAttribute('role',error?'alert':'status');
  }
  function clear() {
    clearTimeout(timer);
    if(draft?.job) action(draft.job,'forget').catch(()=>{});
    draft=null;view.hidden=zoom.hidden=true;clip.replaceChildren();inspect(false);message('');
  }
  function active(item) {
    return draft===item && item.version===revision && !signal.aborted;
  }
  function fail(item,e) {
    if(!active(item)) return;
    clear();message(e.message,true);
  }
  // Clip the actual decoded sheet. The editor takes this same image on insert;
  // resampling a second canvas can lose thin lines at thumbnail scale.
  function crop(img,box) {
    const x=Math.max(0,Math.floor(10*box.x)-25),y=Math.max(0,Math.floor(10*box.y)-25);
    const w=Math.min(img.naturalWidth,Math.ceil(10*(box.x+box.w))+25)-x;
    const h=Math.min(img.naturalHeight,Math.ceil(10*(box.y+box.h))+25)-y;
    clip.style.setProperty('--width',w+'px');
    clip.style.setProperty('--ratio',w/h);
    clip.style.setProperty('--sheet-width',100*img.naturalWidth/w+'%');
    clip.style.setProperty('--left',-100*x/w+'%');
    clip.style.setProperty('--top',-100*y/h+'%');
    img.alt='插入区域的模拟笔迹';
    clip.replaceChildren(img);
    view.hidden=zoom.hidden=false;
  }
  async function watch(item) {
    const job=item.job;
    try {
      const state=await api(`${job.id}/state`);
      if(!active(item)) return;
      if(state.status==='ready') {
        const image=await loadInk(job,'preview');
        if(!active(item)) return;
        const id='o'+(job.data.extras.length-1);
        crop(image,job.items.find(m=>m.id===id).box);
        job.state=state;item.image=image;
        message('物理预览 · 含已有笔迹');
      } else if(terminal(state.status)) {
        throw Error(titles[state.status]);
      } else timer=setTimeout(()=>watch(item),100);
    } catch(e) {fail(item,e);}
  }
  async function prepare(item) {
    try {
      item.source=await readSource();
      if(!active(item)) return;
      const job=await Editor.prepare(item.source,item.style);
      if(!active(item)) {action(job,'forget').catch(()=>{});return;}
      item.job=job;
      watch(item);
    } catch(e) {fail(item,e);}
  }
  function start() {
    clearTimeout(timer);
    const style=!hand.parentNode.hidden && +hand.value?{hand:+hand.value}:{};
    const item=draft={version:revision,style};
    item.ready=prepare(item);
    return item;
  }
  function refresh() {
    clear();
    message('正在模拟插入区域…');
    timer=setTimeout(start,120);
  }
  async function insert() {
    const item=draft||start(),valid=panelRequest();
    await item.ready;
    if(!active(item) || !valid() || !item.job) return;
    draft=null; // closePanel will release only drafts still owned by the dialog.
    Editor.insert(item.source,item.job,item.image,item.style);
  }
  signal.addEventListener('abort',clear,{once:true});
  $('panel').addEventListener('paperchange',()=>{if(!status.hidden) refresh();},{signal});
  return {refresh,clear,insert};
}
