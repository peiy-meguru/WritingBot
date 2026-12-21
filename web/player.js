'use strict';
// The modal owns its canvas, keyboard scope, polling and asynchronous image loads.
// A job outlives the view: only the backend can confirm pauses and completed ink.
const Player=(()=>{
  const next={
    editing:['loading'], loading:['paused','running','pausing','stopping','finished','stopped','fault','editing'],
    paused:['running','pausing','stopping','stopped','fault','editing','finished'],
    running:['pausing','paused','stopping','finished','stopped','fault'],
    pausing:['paused','stopping','stopped','finished','fault'],
    stopping:['stopped','finished','fault'], finished:['editing','loading'],stopped:['editing'],fault:['editing']
  };
  const names={loading:'准备预览…',paused:'已暂停',running:'书写中',pausing:'正在抬笔…',stopping:'正在停止…',
    finished:'书写完成',stopped:'已停止',fault:'作业中断'};
  const complete=phase=>['finished','stopped','fault'].includes(phase);
  let phase='editing',view;
  function enter(to) {
    if(to===phase) return;
    if(!next[phase].includes(to)) throw Error('状态已变化，请刷新作业。');
    phase=to;document.body.dataset.mode=to==='editing'?'editing':'player';
    $('player').dataset.phase=to;
  }
  function updateButton(job) {
    const done=terminal(job.state.status),active=Machine.state?.active;
    const resume=active===job.id,real=Machine.state?.host;
    $('write').disabled=!Machine.online || (!done && !resume && (job.state.submitted || tasks.has(job.id)));
    $('write').firstChild.nodeValue=done?'重新预览 ':resume?'返回书写 ':real?'实机书写 ':job.pages>1?'模拟本页 ':'模拟书写 ';
  }
  function build(v,job) {
    const sheet=$('playSheet');
    sheet.width=Math.round((job.sheet?.width||297)*10);sheet.height=Math.round((job.sheet?.height||210)*10);
    v.paths=[];v.bounds=[];v.frame=null;
    let path,box;
    for(const [x,y,p] of job.points) {
      const a=x*10,b=(job.sheet?y:210-y)*10;
      if(!p) {
        path=new Path2D();path.moveTo(a,b);v.paths.push(path);
        box=[a,b,a,b];v.bounds.push(box);
      } else {
        path.lineTo(a,b);
        box[0]=Math.min(box[0],a);box[1]=Math.min(box[1],b);
        box[2]=Math.max(box[2],a);box[3]=Math.max(box[3],b);
      }
    }
  }
  function paint(v) {
    if(!v.paths.length) return;
    const sheet=$('playSheet'),pen=sheet.getContext('2d'),last=v.frame;
    if(v.result) {
      if(last?.result!==v.result) pen.drawImage(v.result,0,0);
      v.frame={result:v.result};return;
    }
    const unit=sheet.width/Math.max(sheet.clientWidth,1);
    const flags=v.data?.flags||[],active=v.data?.active,selected=phase==='paused'?[...v.selected]:[];
    let index=last?.index,dirty;
    if(last?.unit!==unit) {
      index=Repaint.grid(sheet);
      v.bounds.forEach((box,i)=>index.add(i,...box,Math.max(2,unit*3.5)+2));
      dirty=new Uint8Array(index.buckets.length).fill(1);
    } else {
      const changed=new Set();
      if(last.active!==active) {changed.add(last.active);changed.add(active);}
      if(last.flags!==flags) for(let i=0;i<v.paths.length;i++) {
        if((last.flags[i]||'pending')!==(flags[i]||'pending')) changed.add(i);
      }
      // Selection order matters where translucent highlights overlap.
      for(let i=0;i<Math.max(selected.length,last.selected.length);i++) {
        if(selected[i]!==last.selected[i]) {changed.add(selected[i]);changed.add(last.selected[i]);}
      }
      if(!changed.size) return;
      dirty=index.buckets.map(ids=>ids.some(id=>changed.has(id)));
    }
    v.frame={index,unit,flags,active,selected};
    const colors=['#215cc1','#7e3fb5','#b13663','#006e98','#94410f'];
    Repaint.repaint(pen,index,dirty,(pen,ids,visible)=>{
      pen.lineCap=pen.lineJoin='round';
      for(const i of ids) {
        const flag=flags[i];
        pen.setLineDash(flag==='skip'?[3*unit,3*unit]:[]);
        pen.strokeStyle=active===i?'#e0500c':flag==='done'?'#007860':flag==='skip'?'#778497':colors[i%colors.length];
        pen.lineWidth=Math.max(4,unit*(active===i?3.3:1.65));pen.stroke(v.paths[i]);
      }
      pen.setLineDash([]);
      for(const i of selected) if(visible.has(i)) {
        pen.strokeStyle='#f29500a0';pen.lineWidth=unit*7;pen.stroke(v.paths[i]);
        pen.strokeStyle='#753500';pen.lineWidth=unit*1.4;pen.stroke(v.paths[i]);
      }
    },true);
  }
  function fit(v) {
    const stage=$('stage'),sheet=$('playSheet'),pad=parseFloat(getComputedStyle(stage).padding)*2;
    const scale=Math.min((stage.clientWidth-pad)/sheet.width,(stage.clientHeight-pad)/sheet.height);
    sheet.style.width=Math.floor(sheet.width*scale*(enabled('playZoom')?2.5:1))+'px';
    paint(v);
  }
  function select(v,i,add=false) {
    if(phase!=='paused' || !Number.isInteger(i) || !v.paths[i]) return;
    if(!add) v.selected.clear();
    if(v.selected.has(i)) v.selected.delete(i);else v.selected.add(i);
    $('strokeNo').value=i+1;render(v);
  }
  function hit(v,event) {
    if(phase!=='paused') return;
    const sheet=$('playSheet'),pen=sheet.getContext('2d'),box=sheet.getBoundingClientRect();
    const scale=sheet.width/box.width,x=(event.clientX-box.left)*scale,y=(event.clientY-box.top)*scale;
    pen.lineCap=pen.lineJoin='round';
    for(const tolerance of [3,8,16]) {
      pen.lineWidth=scale*tolerance;
      const i=v.paths.findIndex(path=>pen.isPointInStroke(path,x,y));
      if(i!==-1) return select(v,i,event.shiftKey || event.ctrlKey || event.metaKey);
    }
    v.selected.clear();$('strokeNo').value='';render(v);
  }
  function render(v) {
    const paused=phase==='paused',end=complete(phase),flags=v.data?.flags||[],ids=[...v.selected];
    const done=flags.filter(f=>f==='done').length,skips=flags.filter(f=>f==='skip').length,total=v.paths.length;
    $('playName').textContent=(v.device?'实机 · '+v.device:'模拟机')+(v.job.card?' · 校准样张':v.job.page?` · 第 ${v.job.page} / ${v.job.pages} 页`:'');
    $('playPhase').textContent=names[phase];
    $('playStart').textContent=phase==='running'?'Ⅱ 暂停':v.data?.started?'▶ 继续':'▶ 开始';
    $('playStart').disabled=v.busy || (!paused && phase!=='running') || (paused && !flags.includes('pending'));
    $('playEdit').disabled=!(phase==='loading' && v.cancellable) && (!(paused || end) || v.busy);
    $('playStop').disabled=end || phase==='stopping' || phase==='loading';
    $('strokeNo').disabled=!paused;$('strokeNo').max=total;
    $('strokeLabel').textContent=ids.length>1?`已选 ${ids.length} 笔`:ids.length?`笔 · ${{pending:'待写',skip:'已跳过',done:'已写'}[flags[ids[0]]]}`:'笔';
    const locked=!paused || v.busy;
    $('playSkip').disabled=locked || !ids.some(i=>flags[i]==='pending') || ids.some(i=>flags[i]==='done');
    $('playReset').disabled=locked || !ids.some(i=>flags[i]!=='pending');
    $('flagUndo').disabled=locked || !v.data?.undo;
    $('playCount').textContent=`已写 ${done} / ${total} 笔${skips?' · 跳过 '+skips:''}`;
    $('playTrack').setAttribute('aria-valuemax',total);$('playTrack').setAttribute('aria-valuenow',done+skips);
    $('playTrack').firstElementChild.style.width=`${100*(done+skips)/Math.max(total,1)}%`;
    $('playHint').textContent=v.data?.note || (end?phase==='finished'?(v.device?'控制器已确认完成，请核对纸面。':v.batch?'整份模拟 · 完成后下载 ZIP':'已生成模拟笔迹，可重新下载。'):'可返回编辑。':
      v.batch?'整份模拟 · 开始后依次书写每一页':paused?(v.device?'实机将按页面轨迹运动。请确认纸张与笔架已就绪。':'点选笔迹 · Shift 多选 · 撤销标记不会擦除墨迹'):'空格暂停 · 停止后作业结束');
    paint(v);
  }
  function listen(v) {
    const {signal}=v.scope;
    const on=(id,type,fn)=>$(id).addEventListener(type,fn,{signal});
    const toggle=()=>{if(!$('playStart').disabled) command(v,phase==='running'?'pause':'start');};
    on('playEdit','click',()=>leave(v));on('playStart','click',toggle);
    for(const [key,op] of Object.entries({playStop:'stop',playSkip:'skip',playReset:'reset',flagUndo:'undo'}))
      on(key,'click',()=>command(v,op));
    on('playSheet','click',e=>hit(v,e));
    on('strokeNo','input',e=>{
      if(e.target.value && e.target.checkValidity()) select(v,e.target.valueAsNumber-1);
      else {v.selected.clear();render(v);}
    });
    on('playZoom','click',()=>{pressed('playZoom',!enabled('playZoom'));fit(v);});
    on('player','cancel',e=>{e.preventDefault();if(phase==='running') toggle();else leave(v);});
    on('player','keydown',e=>{
      if(e.target.tagName==='INPUT') return;
      if(e.code==='Space' && !e.target.closest('button:not(#playStart),a')) {e.preventDefault();if(!e.repeat) toggle();}
      if((e.ctrlKey || e.metaKey) && e.key.toLowerCase()==='z') {e.preventDefault();$('flagUndo').click();}
    });
    window.addEventListener('pagehide',()=>{
      if(phase!=='running') return;
      const json=JSON.stringify({op:'pause',epoch:v.epoch,digest:v.job.digest});
      navigator.sendBeacon(`/api/${v.job.id}/player`,new Blob([json],{type:'application/json'}));
    },{signal});
    const resize=new ResizeObserver(()=>{if(view===v) fit(v);});resize.observe($('stage'));
    signal.addEventListener('abort',()=>{resize.disconnect();clearTimeout(v.timer);});
  }
  function releaseBatch(v) {
    if(!v.batch) return;
    for(const id of v.job.bookIds||[]) {
      const job=tasks.get(id);
      if(!job) continue;
      delete job.bookIds;
      if(job.play) continue;
      tasks.delete(id);
      if(job!==current) action(job,'forget').catch(()=>{});
    }
    $('count').textContent=tasks.size;
  }
  function leave(v) {
    if(view!==v || $('playEdit').disabled) return;
    if(phase==='loading') releaseBatch(v);
    v.scope.abort();view=null;enter('editing');$('player').close();
    $('playSheet').width=1;
    if(current && !current.play && !current.state.proof && !terminal(current.state.status)) poll(current);
    else if(current) present(current).catch(errorMessage);
    Machine.refresh().catch(errorMessage);
  }
  function track(job) {tasks.set(job.id,job);$('count').textContent=tasks.size;}
  async function prepare(v,auto) {
    const job=v.job;
    enter('loading');v.cancellable=true;job.ticket++;
    build(v,job);v.selected.clear();v.data=v.result=null;v.busy=true;
    $('strokeNo').value='';$('playDownload').hidden=true;$('playDownload').removeAttribute('href');
    $('playError').textContent='';pressed('playZoom',false);fit(v);render(v);
    do {
      const state=await api(`${job.id}/state`,undefined,v.scope.signal);
      if(view!==v) return;
      job.state=state;
      if(!['waiting','previewing'].includes(job.state.status)) break;
      await new Promise(resolve=>setTimeout(resolve,100));
    } while(view===v);
    if(view!==v) return;
    if(terminal(job.state.status)) throw Error(titles[job.state.status]);
    v.cancellable=false;render(v);
    const result=await send(v,'open');
    if(view!==v) return;
    if(result.flags.length!==v.paths.length) throw Error('笔迹数量与轨迹不符。');
    track(job);Machine.active(job.id);v.busy=false;
    await accept(v,result);
    $('playSheet').focus({preventScroll:true});
    if(auto && phase==='paused' && !v.device && !result.started) await command(v,'start');
  }
  async function open(job,book=false) {
    if(!job || phase!=='editing') return;
    const target=Machine.state;
    if(!Machine.online || (target.host && !target.calibrated)) return Machine.panel();
    if(target.active && target.active!==job.id) return message('请先点击「返回书写」继续或停止上一份文稿。','error');
    Editor.cancel();Editor.stopTool();Editor.close();closePanel();importTicket++;
    const v=view={scope:new AbortController(),job,epoch:target.epoch,device:target.host,selected:new Set(),
      seq:0,cancellable:true,batch:book || !!job.bookIds,paths:[],busy:true};
    enter('loading');$('player').showModal();listen(v);render(v);
    try {
      if(book) {
        const pages=await api('book',{id:job.id,document:job.data});
        if(view!==v) {
          for(const info of pages) if(info.id!==job.id) action(info,'forget').catch(()=>{});
          return;
        }
        for(const info of pages) {
          const next=info.id===job.id?job:{...info,recipe:job.recipe,data:{...job.data,page:info.page},dots:[],ticket:0,state:{status:'waiting'}};
          next.bookIds=pages.map(p=>p.id);track(next);
        }
        v.job=tasks.get(pages[0].id);
      }
      await prepare(v,false);
    } catch(e) {fail(v,e);}
  }
  async function resume() {
    const id=Machine.state.active;
    try {
      const job=tasks.get(id) || {...await api(`${id}/layout`),state:{status:'waiting'},recovered:true,ticket:0,dots:[]};
      await open(job);
    } catch(e) {Machine.refresh().catch(()=>{});errorMessage(e);}
  }
  function send(v,op) {
    return api(`${v.job.id}/player`,{op,digest:v.job.digest,epoch:v.epoch,version:v.data?.version,ids:[...v.selected]});
  }
  function fail(v,e) {
    if(view!==v) return;
    if(!complete(phase)) enter('fault');
    if(phase==='fault') releaseBatch(v);
    v.busy=false;render(v);$('playError').textContent=e.message;
    Machine.refresh().catch(()=>{});
    if(current && !tasks.has(current.id)) poll(current);
  }
  function schedule(v,delay) {
    clearTimeout(v.timer);
    v.timer=setTimeout(async()=>{
      const seq=v.seq;
      try {
        const state=await api(`${v.job.id}/player`,undefined,v.scope.signal);
        if(view===v && seq===v.seq) {$('playError').textContent='';await accept(v,state);}
      } catch(e) {
        if(view!==v || seq!==v.seq) return;
        if(complete(phase) || phase==='loading') return fail(v,e);
        $('playError').textContent='后端连接中断，正在恢复作业状态…';schedule(v,800);
      }
    },delay);
  }
  async function command(v,op) {
    if(view!==v || (v.busy && op!=='stop')) return;
    clearTimeout(v.timer);const seq=++v.seq;
    v.busy=true;$('playError').textContent='';render(v);
    try {
      const state=await send(v,op);
      if(view!==v || seq!==v.seq) return;
      v.busy=false;
      if(op==='start') {v.selected.clear();$('strokeNo').value='';}
      await accept(v,state,true);
    } catch(e) {
      if(view!==v || seq!==v.seq) return;
      if(complete(phase) || phase==='loading') return fail(v,e);
      $('playError').textContent=e.message;v.busy=false;render(v);schedule(v,900);
    }
  }
  async function accept(v,data,force=false) {
    const job=v.job;
    const changed=data.version!==v.data?.version || data.phase!==phase || data.active!==v.data?.active;
    v.data=job.play=data;enter(data.phase);
    if(!complete(phase)) {
      if(changed || force) render(v);
      schedule(v,phase==='paused'?1200:85);return;
    }
    if(phase!=='finished') releaseBatch(v);
    v.busy=true;render(v);Machine.active(null);
    job.state=await api(`${job.id}/state`);
    await present(job);
    if(phase==='finished' && !v.device) {
      const more=job.bookIds?.[job.page];
      if(more && tasks.has(more)) {v.job=tasks.get(more);return prepare(v,true);}
      const link=$('playDownload'),zip=job.bookIds?.every(id=>['complete','played'].includes(tasks.get(id)?.state.status));
      link.href=`/api/${job.id}/${zip?'book.zip':'writing.png'}`;
      link.download=zip?'inkrail-book.zip':`inkrail-${job.page||1}.png`;
      link.textContent=zip?'下载整份 ZIP ↓':'下载 PNG ↓';link.hidden=false;
      const image=new Image();image.src=`/api/${job.id}/writing.png`;await image.decode();
      v.result=image;link.click();
    }
    v.busy=false;render(v);
  }
  return {open,resume,updateButton,get editing(){return phase==='editing';}};
})();
