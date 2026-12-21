'use strict';
// The expanded document is authoritative. A local JSON file can also keep the
// editable form; restore it only if it still expands to exactly the saved text.
let lastSingle, undoRecipe, activeRecipe, refreshRecipe;
const bindings=new Map();
function recipeGrid(item) {
  if(!activeRecipe || item.id.startsWith('o')) return;
  return bindings.get(item.kind);
}
const recentTemplates=[];
function snapshot() {
  const data=inputs();
  if (activeRecipe && data.text) {
    const both={...data,recipe:activeRecipe()};
    if (new Blob([JSON.stringify(both,null,2)]).size<=65536) return both;
  }
  return data;
}
async function verifiedRecipe(data,recipe) {
  if (data.mode!=='document' || !recipe) return;
  try {
    const generated=await api('recipe',recipe);
    if (generated.text===data.text && Array.isArray(recipe.values)) return recipe;
  } catch { /* Old templates remain editable as plain documents. */ }
}
function leaveRecipe() {
  activeRecipe=refreshRecipe=null;bindings.clear();
  $('quick').hidden = true;
  $('quick').replaceChildren();
  $('edit').hidden = false;
  $('insert').disabled = $('locate').disabled = $('paperSetup').disabled = false;
  $('syntax').textContent='查看排版说明';
}
function library() {
  const all = Object.keys(catalog.library);
  const signal=openPanel('library',`模板库 · ${all.length}`);
  const search=append('input',''); search.type='search'; search.id='search';
  search.placeholder='搜索教案、信封、曲线、标签…'; search.setAttribute('aria-label','搜索模板');
  const groups=append('div',''); groups.id='groups';
  const results=append('div',''); results.id='results';
  const top=[...new Set([...recentTemplates,'教学设计','实验报告','观察报告','套写表单','会议纪要','批量信件','姓名贴','月历','横线誊稿','课程表','田字格','数值曲线'])].slice(0,12);
  const aliases={教学设计:'教案 抄教案 备课 板书 教学方案 公开课',实验报告:'物理 曲线 实验表 抄报告 三线表 数据图',套写表单:'填空 预印 表单 模板纸 套打 批量填表',
    原始记录:'实验数据 记录表',待办清单:'todo 勾选 任务',月历:'日历 月计划',读书卡:'读书笔记 摘抄',
    库存盘点:'库存表 入库 出库',家庭账本:'记账 收支 账单',会议桌牌:'座位 名字牌',
    习惯打卡:'签到 自律',证书填名:'奖状',邀请函:'请柬',横线纸:'信纸',方格作文:'稿纸 作文纸',
    词汇闪卡:'单词卡',调查统计:'柱状图 柱形图',观察报告:'折线图',生字练习:'字帖 练字',
    横线誊稿:'抄写 誊写 抄报告',姓名贴:'姓名牌 名单 不干胶',数值曲线:'xy 绘图',批量信件:'邮件合并 信纸 批量写信',
    会议纪要:'会议记录',五线谱:'音乐',连续编号:'序号 流水号'};
  const previews=new IntersectionObserver(entries=>{
    for(const {target,isIntersecting} of entries) {
      if(!isIntersecting || !target.isConnected || !$('panel').open) continue;
      previews.unobserve(target);
      target.src='/api/thumbnails/'+encodeURIComponent(target.closest('button').dataset.name)+'.png';
    }
  },{root:results,rootMargin:'48px 0px'});
  signal.addEventListener('abort',()=>previews.disconnect());
  let active='常用', visible=[];
  function show() {
    const q=search.value.toLowerCase().trim();
    for (const el of groups.children) el.setAttribute('aria-pressed',String(!q && el.textContent===active));
    const terms=q.split(/\s+/);
    visible = !q && active==='常用' ? top : all.filter(name=>{
      const spec=catalog.library[name];
      const text=[name,spec.group,spec.kind,aliases[name],...spec.fields.map(f=>f.label)].join(' ').toLowerCase();
      return q ? terms.every(term=>text.includes(term)) :
        active==='全部'||spec.group===active;
    });
    if (q) visible.sort((a,b)=>Number(b===q)-Number(a===q) || Number(b.includes(q))-Number(a.includes(q)));
    previews.disconnect();results.replaceChildren();results.scrollTop=0;
    for (const name of visible) {
      const item=append('button','',results);
      item.dataset.name=name;
      const preview=append('span','',item);preview.className='sample';
      const img=append('img','',preview);img.alt='';img.decoding='async';
      img.onerror=()=>{preview.textContent='暂无预览';};
      previews.observe(img);
      append('span',name,item);
      append('small',catalog.library[name].kind,item);
      item.onclick=()=>applyRecipe(name);
    }
    if (!visible.length) append('p','没有匹配项，试试“表格”或“标签”。',results);
  }
  for (const group of ['常用',...new Set(all.map(name=>catalog.library[name].group)),'全部']) {
    button(group,()=>{active=group; search.value=''; show();},groups);
  }
  search.oninput=show;
  search.onkeydown=e=>{if (!e.isComposing && e.key==='Enter' && visible.length) applyRecipe(visible[0]);};
  show(); if (innerWidth>850) search.focus();
}
function applyRecipe(name) {
  const spec=catalog.library[name];
  const i=recentTemplates.indexOf(name);
  if (i!==-1) recentTemplates.splice(i,1);
  recentTemplates.unshift(name); recentTemplates.splice(6);
  undoRecipe=snapshot();
  closePanel();
  fill({...catalog.defaults,...spec.options,...Editor.calibration()});
  showRecipe(name);
}
function showRecipe(name,values) {
  const spec=catalog.library[name];
  const quick=$('quick'); quick.hidden=false; $('edit').hidden=true;
  const line=append('div','',quick); line.className='line';
  append('strong',name,line);
  if (!values) button('撤销套用',()=>{
    const {recipe,...data}=undoRecipe;
    fill(data);if(recipe) showRecipe(recipe.name,recipe.values);edit();
  },line);
  if (spec.hint) append('small',spec.hint,quick);
  const fields=append('div','',quick); fields.id='fields';
  function dataField(label,meta,value,area) {
    const {kind,header,widths,checklist}=meta;
    const table=kind==='表格',paired=!table && !!header;
    const isTable=source=>source.startsWith('|')||source.startsWith('@列宽 ');
    const plain=value=>value.replace(DataGrid.span,'');
    const title=append('div','',fields);title.className='gridLabel';
    const caption=append('span','',title);
    const toggle=paired && append('button','编辑表格',title);
    if(toggle) toggle.onclick=()=>{
      try {mount(!showTable,read());}
      catch(e) {message(e.message,'error');}
    };
    const slot=append('div','',fields);
    let layout,grid,showTable;
    function unpackTable(source) {
      if(isTable(source)) return DataGrid.unpack(source);
      const rows=checklist?source.split('\n').map(v=>['',v]):DataGrid.parse('表格',source);
      return {value:DataGrid.encode([header,...rows]),widths};
    }
    function samples(source) {
      if(!paired || !isTable(source)) return {value:source};
      layout=DataGrid.unpack(source);
      layout.rows=DataGrid.parse('表格',layout.value);
      if(layout.rows.some((row,i)=>row.some(v=>{
        const tag=v.match(DataGrid.span);return tag && (i>0 || +tag[1]>1);
      }))) layout.fixedRows=layout.rows.length-1;
      return {value:DataGrid.encode(layout.rows.slice(1).map(row=>row.map(plain)))};
    }
    function mount(asTable,source) {
      const data=asTable?unpackTable(source):samples(source);
      showTable=asTable;
      caption.textContent=asTable?'表格 · 首行为表头':label;
      if(toggle) toggle.textContent=asTable?'编辑图表数据':'编辑表格';
      slot.replaceChildren();
      grid=DataGrid.create(slot,{...data,kind:asTable?'表格':kind,label,fixedRows:!asTable && layout?.fixedRows,
        columns:paired?(layout?.rows[0].map(plain)||header):null,onChange:()=>generate(80)});
      grid.area.dataset.recipeField='';
    }
    function save(source) {
      if(!fields.isConnected) return;
      if(isTable(source)) {
        if(showTable) {
          const data=unpackTable(source);grid.load(data.value,data.widths);
        } else mount(false,source);
      } else {
        if(showTable) mount(false,read());
        grid.load(DataGrid.fromSource(kind,source).value);
      }
      generate(80,true);
    }
    function read() {
      if(showTable) return grid.source();
      const records=grid.read();
      if(kind==='流程') return records.flat().join(area?'\n':' > ');
      if(!layout) return DataGrid.encode(records);
      // Preserve the table's borders and each individual sample underneath.
      const [head,...rows]=layout.rows;
      const body=records.map((row,i)=>row.map((v,j)=>(rows[i]?.[j]?.match(DataGrid.span)?.[0]||'')+v));
      return DataGrid.source('表格',[head,...body],layout.widths);
    }
    mount(table,value);
    bindings.set(kind,{save,get fixedRows(){
      if(paired && showTable) samples(read());
      return layout?.fixedRows;
    }});
    if(paired) bindings.set('表格',{save,columns:header});
    return read;
  }
  const controls=spec.fields.map(({label,value,area,grid},i)=>{
    if (values) value=values[i];
    if(grid) return dataField(label,grid,value,area);
    const el=append(area?'textarea':'input','',append('label',label,fields));
    el.dataset.recipeField='';el.value=value; el.spellcheck=false; el.autocomplete='off';
    if (area) el.rows=Math.min(6,Math.max(2,value.split('\n').length));
    el.oninput=()=>generate(80);
    return ()=>el.value;
  });
  activeRecipe=()=>({name,values:controls.map(read=>read())});
  const raw=append('button','编辑排版全文 →',quick); raw.className='quiet';
  raw.onclick=()=>{leaveRecipe(); $('text').focus();};
  function generate(delay,keepPage=false) {
    if(!fields.isConnected) return;
    refreshRecipe=generate;
    discard(delay>0);
    const version=revision;
    $('text').value=''; if(!keepPage) docSpec.page=1;
    raw.disabled=$('insert').disabled=$('locate').disabled=$('paperSetup').disabled=true;
    message('正在排版…');
    timer=setTimeout(async()=>{
      try {
        const data=await api('recipe',activeRecipe());
        if (version!==revision) return;
        refreshRecipe=null;
        $('text').value=data.text; countText(); Editor.rebase(bindings.keys());
        raw.disabled=$('insert').disabled=$('locate').disabled=$('paperSetup').disabled=false;
        await preview(inputs());
      } catch (e) { if (version===revision) errorMessage(e); }
    },delay);
  }
  Editor.writer();
  if (!values) generate(0);
}

// The optional scan never leaves this dialog. Only millimetres and text go into the job.
function locationPanel() {
  const signal=openPanel('location','定位绘图');
  const content=$('contents'), w=docSpec.width, h=docSpec.height;
  const text=$('text').value.trim();
  const fixed=text.split('\n').every(line=>!line.trim() || /^@(填空|居中|线|框|圆) /.test(line));
  const lines=fixed && text ? text.split('\n') : [];
  const hint=append('p',(fixed?'':'将另起一页。')+'拖出文字框或图形。点框改字，拖框移位。参考图请裁至纸边，仅在这里显示。');
  const bar=append('div',''); bar.className='line';
  const file=append('input','',bar); file.type='file'; file.accept='image/png,image/jpeg'; file.hidden=true;
  button('选择参考图',()=>file.click(),bar);
  const tool=append('select','',bar); tool.setAttribute('aria-label','绘图工具');
  for (const k of ['填空','居中','线','框','圆','手绘']) append('option',k,tool);
  const undo=append('button','撤销',bar);
  const value=append('input',''); value.placeholder='先输入文字，再拖出书写区域'; value.setAttribute('aria-label','填空文字');
  const editBar=append('div',''); editBar.hidden=true; editBar.className='line';
  const selected=append('span','',editBar);
  button('删除此框',()=>{history.push(lines.slice()); lines.splice(editing,1); unselect(); redraw();},editBar);
  button('完成编辑',unselect,editBar);
  let editing=null;
  function unselect() {
    if (editing!==null) value.value='';
    editing=null; editBar.hidden=true; redraw();
  }
  value.oninput=()=>{
    if (editing===null) return;
    const m=read(lines[editing]);
    lines[editing]=`@${m[1]} ${m.slice(2,6).join(' ')} ${value.value || ' '}`;
    redraw();
  };
  tool.onchange=()=>{unselect();value.hidden=!['填空','居中'].includes(tool.value);};
  const area=append('canvas',''); area.id='pad'; area.width=Math.round(w*5); area.height=Math.round(h*5);
  area.style.aspectRatio=`${w}/${h}`;
  const pen=area.getContext('2d'); pen.scale(5,5);
  const batch=append('details','');
  append('summary','批量换内容 · 粘贴多行名单',batch);
  const order=append('p','',batch);
  const records=append('textarea','',batch); records.id='records';
  records.placeholder='按上面顺序粘贴数据，每行一张，列间用制表符或逗号，不含标题。空格子留空。';
  records.setAttribute('aria-label','批量套写数据');
  const history=[];
  let start,drag,ink,scan;
  signal.addEventListener('abort',()=>scan?.close());
  const read=line=>line.match(/^@(填空|居中) +(\S+) +(\S+) +(\S+) +(\S+) +(.+)$/);
  function redraw() {
    pen.clearRect(0,0,w,h);
    if (scan) {pen.globalAlpha=.55;pen.drawImage(scan,0,0,w,h);pen.globalAlpha=1;}
    pen.lineWidth=.45; pen.strokeStyle='#146a58'; pen.fillStyle='#146a58';
    pen.textBaseline='middle'; pen.font=`${docSpec.size*.8}px sans-serif`;
    const labels=[];
    for (const [i,line] of lines.entries()) {
      const m=read(line);
      if (m) {
        const [x,y,a,b]=m.slice(2,6).map(Number);
        labels.push(m[6]);
        if (editing===i) {pen.save(); pen.fillStyle='#19876928'; pen.fillRect(x,y,a,b); pen.restore();}
        pen.strokeRect(x,y,a,b); pen.fillText(m[6],x+1,y+b/2,a-2);
      } else {
        const [kind,...rest]=line.split(/[ ,]+/);
        const [x,y,a,b]=rest.map(Number);
        if (kind==='@框') pen.strokeRect(x,y,a,b);
        if (kind==='@圆' && a>0 && Number.isFinite(a)) {pen.beginPath(); pen.arc(x,y,a,0,Math.PI*2); pen.stroke();}
        if (kind==='@线') {
          pen.beginPath(); pen.moveTo(x,y);
          for (let i=2;i<rest.length;i+=2) pen.lineTo(Number(rest[i]),Number(rest[i+1]));
          pen.stroke();
        }
      }
    }
    undo.disabled=!history.length;
    batch.hidden=!labels.length;
    order.textContent='按框创建顺序填 '+labels.length+' 列：'+labels.map((v,i)=>`${i+1}. ${v.slice(0,12)}`).join(' / ');
  }
  file.onchange=async()=>{
    const image=file.files[0]; if (!image) return;
    try {
      if (image.size>12000000) throw Error();
      const bitmap=await createImageBitmap(image);
      if(signal.aborted || image!==file.files[0]) {bitmap.close();return;}
      scan?.close(); scan=bitmap; redraw();
    } catch { hint.textContent='请选择不超过 12 MB 的 PNG 或 JPEG。'; }
  };
  const round=n=>Math.round(n*10)/10;
  const limit=(a,b)=>round(Math.min(b,Math.max(0,a)));
  function coords(e) {
    const r=area.getBoundingClientRect();
    return [limit((e.clientX-r.left)*w/r.width,w),limit((e.clientY-r.top)*h/r.height,h)];
  }
  area.onpointerdown=e=>{
    if (start || !e.isPrimary || e.button!==0 || apply.disabled) return;
    const [x,y]=coords(e);
    unselect(); drag=null;
    if (!value.hidden) {
      for (const [i,line] of lines.entries()) {
        const m=read(line); if (!m) continue;
        const [a,b,c,d]=m.slice(2,6).map(Number);
        if (x>=a && x<=a+c && y>=b && y<=b+d) drag={i,m,a,b,c,d};
      }
      if (!drag && !value.value.trim()) {value.focus(); return;}
    }
    area.setPointerCapture(e.pointerId);
    history.push(lines.slice()); start=[x,y]; ink=[start];
    if (!drag) lines.push('');
  };
  function move(e) {
    if (!start || !e.isPrimary) return;
    const [x,y]=coords(e),[a,b]=start;
    if (drag) {
      const {i,m,c,d}=drag;
      lines[i]=`@${m[1]} ${limit(drag.a+x-a,w-c)} ${limit(drag.b+y-b,h-d)} ${c} ${d} ${m[6]}`;
    } else {
      const k=tool.value, dx=round(Math.abs(x-a)),dy=round(Math.abs(y-b));
      let item=`@${k} ${Math.min(x,a)} ${Math.min(y,b)} ${dx} ${dy}`;
      if (k==='线') item=`@线 ${a},${b} ${x},${y}`;
      else if (k==='圆') item=`@圆 ${a} ${b} ${round(Math.min(Math.hypot(dx,dy),a,b,w-a,h-b))}`;
      else if (k==='手绘') {
        const [u,v]=ink.at(-1);
        if (Math.hypot(x-u,y-v)>.6 && ink.length<500) ink.push([x,y]);
        item='@线 '+ink.join(' ');
      } else if (k!=='框') item+=' '+value.value.trim();
      lines[lines.length-1]=item;
    }
    redraw();
  }
  area.onpointermove=move;
  undo.onclick=()=>{if (history.length) {lines.splice(0,lines.length,...history.pop()); unselect();}};
  area.onpointercancel=area.onlostpointercapture=()=>{if (start) {undo.onclick();start=null;}};
  area.onpointerup=e=>{
    if (!start || !e.isPrimary) return;
    move(e);
    const [x,y]=coords(e),[a,b]=start;
    if (drag && Math.hypot(x-a,y-b)<1) {
      lines[drag.i]=drag.m[0];
      editing=drag.i; value.value=drag.m[6];
      editBar.hidden=false; selected.textContent=`${drag.c} × ${drag.d} mm`;
      redraw(); value.focus(); value.select();
    }
    if (!drag && (tool.value==='手绘' ? ink.length<2 : Math.hypot(x-a,y-b)<1)) undo.onclick();
    start=null;
  };
  redraw();
  const problem=append('p',''); problem.setAttribute('role','status');
  const apply=append('button','应用并预览');
  apply.onclick=async()=>{
    const rows=batch.hidden ? '' : records.value;
    if (!history.length && !rows.trim()) return closePanel();
    let result=lines.join('\n');
    if (rows.trim()) {
      const valid=panelRequest();
      apply.disabled=true;
      try { result=(await api('forms',{text:result,records:rows,paper:docSpec})).text; }
      catch (e) {problem.textContent=e.message;apply.disabled=false;return;}
      if(!valid()) {apply.disabled=false;return;}
    }
    closePanel(); Editor.close(); leaveRecipe();
    $('text').value=(fixed || !result?'':text+'\n---\n')+result;
    docSpec.page=fixed || !result?1:(pageCount||0)+1;
    edit();
  };
}
