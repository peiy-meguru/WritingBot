'use strict';
const $ = id => document.getElementById(id);
const form = $('edit'), canvas = $('sheet'), ctx = canvas.getContext('2d');
const tasks = new Map();
const titles = {waiting:'等待预览', previewing:'正在模拟笔尖接触…', ready:'物理预览已就绪',
  queued:'等待书写', writing:'书写中…', sent:'控制器已确认完成', played:'按选定笔迹完成模拟', complete:'预览与结果逐像素一致', failed:'作业中断，请检查任务',
  cancelled:'任务已取消', rejected:'未通过物理核验，请查看详情'};
const terminal = state => ['complete','sent','played','failed','cancelled','rejected'].includes(state);
let defaults, current, revision = 0, timer, shown, dialogMode;

async function api(path, body, signal) {
  const response = await fetch('/api/'+path, body === undefined ? {signal} : {
    method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)
  });
  const value = await response.json();
  if (!response.ok) throw Error(value.error || '请求失败');
  return value;
}
function action(job, op) { return api(`${job.id}/${op}`, {digest:job.digest}); }
function message(text, tone='') {
  if(!current && tone==='error') draw();
  $('message').textContent = text;
  $('message').dataset.tone = tone;
  $('problem').textContent=tone==='error'?text:'';
}
function fill(values) {
  if (!docSpec && values.mode==='document') lastSingle=inputs();
  leaveRecipe();
  if (docSpec) previousSpec=inputs();
  values=Editor.load(values);
  const doc = values.mode==='document';
  setDocument(doc ? values : null);
  if (doc) $('text').value=values.text;
  else for (const [key, value] of Object.entries(values)) form.elements.namedItem(key).value = value;
  countText();
}
function countText() { $('length').textContent = `${[...$('text').value].length} / ${docSpec?6000:240}`; }
function inputs() {
  if (docSpec) return {...docSpec,text:$('text').value,...Editor.values()};
  return {...Editor.values(),...Object.fromEntries([...new FormData(form)].map(([key,val]) =>
    [key, typeof defaults[key]==='number' ? Number(val) : val]))};
}
function pressed(key, on) { $(key).setAttribute('aria-pressed', String(on)); }
function enabled(key) { return $(key).getAttribute('aria-pressed')==='true'; }

// Each stage keeps its raster across revisions. A resize destroys a canvas,
// so invalidate all spatial indices together, even for a rapid A → B → A.
let drawDraft,drawDots,drawProof;
function resizePaper(width,height) {
  if(drawDraft && width===canvas.width && height===canvas.height) return;
  for(const layer of [canvas,$('draftInk'),$('liveInk'),$('guides')]) {
    if(layer.width!==width) layer.width=width;
    if(layer.height!==height) layer.height=height;
  }
  drawDraft=Repaint.draft($('draftInk'));
  drawDots=Repaint.live($('liveInk'));
  drawProof=Repaint.proof(canvas);
  guideKey=null;
}
function draw(img,tiles) {
  canvas.hidden=!img;
  $('draftInk').hidden=!!img || !current || !!current.dots.length;
  $('liveInk').hidden=!!img || !current?.dots.length;
  if(img) drawProof(img,tiles);
  else if(!current) renderGuides(null);
  else if(current.dots.length) drawDots(current.dots);
  else drawDraft(current.points,!!current.sheet);
}
async function loadInk(job,side) {
  const img=new Image();
  img.src=`/api/${job.id}/${side}.png`;
  await img.decode();
  if(img.naturalWidth!==canvas.width || img.naturalHeight!==canvas.height)
    throw Error('笔迹尺寸与当前纸张不一致，请重新预览。');
  return img;
}
async function image(job,side,decoded) {
  const request = `${job.id}/${side}.png`;
  shown = request;
  let img;
  try {img=decoded||await loadInk(job,side);}
  catch(e) {
    if(current===job && shown===request) {shown=null;throw e;}
    return;
  }
  if (current!==job || shown!==request) return;
  draw(img,(side==='writing'?job.state.result:job.state.proof)?.tiles);
  $('title').textContent = side==='writing' ? '书写结果' : '物理预览';
  pressed('before',side==='preview'); pressed('after',side==='writing');
  canvas.dataset.side = side;
}
function clearSheet(keepView) {
  shown = current = null;
  Editor.clear();navigation(null);
  canvas.dataset.side = '';
  $('title').textContent = '纸面预览';
  $('stats').textContent = '';
  $('switch').hidden = $('actions').hidden = $('write').disabled = true;
  $('write').firstChild.nodeValue = '模拟书写 ';
  if(!keepView) draw();
}
function discard(keepView=false) {
  clearTimeout(timer);
  revision++;
  if (current && !tasks.has(current.id)) {
    current.ticket++;
    action(current,'forget').catch(()=>{});
  }
  clearSheet(keepView);
  if(panelScope) $('panel').dispatchEvent(new Event('paperchange'));
}
function describe(job) {
  const stats = job.state.result?.selected ? job.state.proof : job.state.result || job.state.proof;
  const timing = stats ? `模拟用时 ${Math.round(stats.t_s)} 秒` : `预计 ${Math.ceil(job.seconds/60)} 分钟`;
  $('stats').textContent = (job.packets>1 ? `${job.packets} 包 · ` : '')+`${job.chars} 字 · ${job.strokes} 笔 · ${timing}`;
}
async function present(job) {
  if (current!==job) return;
  const {status,proof,result,submitted} = job.state;
  const done = terminal(status);
  describe(job);
  Player.updateButton(job);
  navigation(job);
  $('switch').hidden = !result;
  $('actions').hidden = !proof;
  $('save').hidden = !['complete','played'].includes(status);
  $('save').download=job.page ? `inkrail-${job.page}.png` : 'inkrail.png';
  $('save').href = `/api/${job.id}/writing.png`;
  message(job.play?.phase==='paused'?'书写已暂停 · 可返回继续':job.play?.note || titles[status],status==='complete' || status==='ready' ? 'ok' :
          status==='rejected' || status==='failed' ? 'error' : '');
  const side = result ? 'writing' : proof ? 'preview' : '';
  if (side && shown!==`${job.id}/${side}.png`) await image(job,side);
}
function errorMessage(error) { message(error.message || '服务不可用，请重启工作台。','error'); }
async function poll(job) {
  const ticket = ++job.ticket;
  try {
    const live = current===job && !job.state.proof;
    const state = await api(`${job.id}/state`+(live ? `?from=${job.dots.length}` : ''));
    if (job.ticket!==ticket || (current!==job && !tasks.has(job.id))) return;
    if (state.dots?.length && current===job && !state.proof) {
      const first=!job.dots.length;
      for (const value of state.dots) job.dots.push(value);
      if(first) draw();else drawDots(job.dots);
      $('title').textContent = '实时落墨';
      canvas.dataset.side = 'live';
    }
    delete state.dots;
    if (state.proof) job.dots = [];
    job.state = state;
    if (dialogMode==='queue') refreshQueue();
    await present(job);
    if (!job.play && job.ticket===ticket && state.status!=='ready' && !terminal(state.status)) {
      setTimeout(()=>{ if (job.ticket===ticket) poll(job); },live ? 24 : 150);
    }
  } catch (error) {
    if (current===job && job.ticket===ticket) errorMessage(error);
  }
}
function selectJob(job,decoded) {
  current = job;
  Editor.render(job);
  renderGuides(job);
  if(decoded) image(job,'preview',decoded).catch(errorMessage);
  else { $('title').textContent = '排版草图'; draw(); }
  present(job).catch(errorMessage);
  poll(job);
}
async function preview(data) {
  const version = revision;
  try {
    const info = await api('preview',data);
    if (version!==revision) { action(info,'forget').catch(()=>{}); return; }
    if (info.sheet) docSpec.page=info.page;
    selectJob({...info, data, recipe:activeRecipe?.(), ticket:0, dots:[], state:{status:'waiting'}});
  } catch (error) {
    if (version===revision) errorMessage(error);
  }
}
function edit() {
  if(refreshRecipe) return refreshRecipe(80);
  discard(true); countText(); Editor.rebase();
  if ($('leftSide').querySelector('input:invalid')) return message('请检查机器参数的范围和步长。','error');
  if (!defaults || (!$('text').value.trim() && !Editor.values().extras)) {if(defaults) Editor.blank();draw();return message('输入文字或在纸上绘图');}
  if (!docSpec && $('text').value.length>240 && [...$('text').value].length>240) return message('单张最多 240 个字符，请分张排版。','error');
  if (!form.checkValidity()) return message('请在允许范围内填写整数。','error');
  message('正在排版…');
  timer = setTimeout(()=>preview(inputs()),docSpec ? 24 : 10);
}
form.oninput = ()=>{if (docSpec) docSpec.page=1; edit();};
form.onsubmit = event => event.preventDefault();
$('clear').onclick = ()=>{ $('text').value=''; if (docSpec) docSpec.page=1; edit(); $('text').focus(); };
$('reset').onclick = ()=>{ fill({...defaults,...Editor.values(),text:$('text').value}); edit(); };
$('reroll').onclick = ()=>{ form.elements.seed.value = (Number(form.elements.seed.value)+1)%10000; edit(); };
$('before').onclick = ()=>image(current,'preview').catch(errorMessage);
$('after').onclick = ()=>image(current,'writing').catch(errorMessage);
$('write').onclick = ()=>current && (terminal(current.state.status)?edit():Player.open(current));
// A dialog owns its observers, file reads and submissions. New input or a
// newer submission invalidates any older result, even on a same-mode reopen.
let panelScope,panelTicket=0;
function panelRequest() {
  const ticket=++panelTicket,version=revision;
  return ()=>ticket===panelTicket && version===revision && $('panel').open;
}
for(const type of ['input','change']) $('contents').addEventListener(type,()=>panelTicket++,true);
function openPanel(mode, title) {
  closePanel();Editor.stopTool();
  panelScope=new AbortController();
  $('panel').dataset.mode=mode;
  dialogMode = mode;
  $('heading').textContent = title;
  $('contents').replaceChildren();
  const panel=$('panel');
  panel.style.left=panel.style.top='';
  if(mode==='paper' || mode==='insert') {
    Editor.close();panel.show();
  } else panel.showModal();
  panel.scrollTop=0;
  return panelScope.signal;
}
function append(tag, value, parent=$('contents')) {
  const el = document.createElement(tag);
  el.textContent = value;
  parent.append(el);
  return el;
}
function button(text, fn, parent) { append('button',text,parent).onclick = fn; }
function closePanel() {
  panelTicket++;panelScope?.abort();panelScope=null;dialogMode=null;
  $('panel').close();$('contents').replaceChildren();
}
$('close').onclick = closePanel;
$('panel').onclose = ()=>{ if(!$('panel').open && panelScope) closePanel(); };
function save(name, data) {
  const link = document.createElement('a');
  const project=name==='inkrail.json';
  const blob=new Blob([JSON.stringify(data,null,project?0:2)],{type:'application/json'});
  if(project && blob.size>65536) return message('文稿超过 64 KiB，请拆分后再保存。','error');
  link.href = URL.createObjectURL(blob);
  link.download = name;
  link.click();
  setTimeout(()=>URL.revokeObjectURL(link.href),2000);
}
$('files').onclick = ()=>{
  openPanel('files','文件与示例');
  button('打开文稿、表格、图片或 SVG',()=>{closePanel(); $('import').click();});
  const exportFile=append('button','保存文稿与排版 · JSON');
  exportFile.disabled=!$('text').value.trim() && !Editor.values().extras;
  exportFile.onclick=()=>{save('inkrail.json',snapshot()); closePanel();};
  append('p','可将文稿、表格、图片或 SVG 拖到工作台。表格首行作表头，自动分配列宽。');
  button('从模板库新建',library);
  append('p','单张练字 · 中文扩展字形取自本机字体。');
  for (const [label,options] of [['横排 · 山高水长',{}],['竖排 · 山高 / 水长',{text:'山高\n水长',direction:'columns',size:38}],['提按练习 · 永',{text:'永',size:48,jitter:0}],['混排 · 永 A4',{text:'永 A4',size:32}]]) {
    button(label,()=>{ closePanel(); fill({...defaults,...options,...Editor.calibration()}); edit(); });
  }
};
$('import').onchange = event=>{
  const file=event.target.files[0];
  event.target.value='';
  return openFile(file);
};
for (const name of ['dragover','drop']) window.addEventListener(name,event=>{
  if (!event.dataTransfer.types.includes('Files')) return;
  event.preventDefault();
  if (name==='drop' && Player.editing && !$('panel').open) openFile(event.dataTransfer.files[0]);
});
let importTicket=0;
async function openFile(file) {
  if (!file || !defaults) return;
  const ticket=++importTicket,version=revision;
  const valid=()=>ticket===importTicket && version===revision;
  if (/\.(png|jpg|jpeg|webp|svg)$/i.test(file.name)) return Drawing.open(/\.svg$/i.test(file.name),file);
  if (!/\.(json|txt|csv|tsv)$/i.test(file.name)) return message('请选择 TXT、JSON、CSV、TSV、PNG、JPEG、WebP 或 SVG。','error');
  try {
    if (file.size>65536) return message('文稿文件不能超过 64 KiB。','error');
    const text = new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer());
    if (!valid()) return;
    const json = /\.json$/i.test(file.name);
    const sheet = /\.(csv|tsv)$/i.test(file.name);
    const {recipe,...value} = json ? JSON.parse(text) : sheet ? await api('table',{text}) : {text:text.replace(/\r?\n$/,'')};
    if (!valid()) return;
    if (!value || typeof value.text!=='string') throw Error('文稿缺少正文。');
    const base = json || sheet ? (value.mode==='document' ? catalog.defaults : defaults) :
      docSpec ? {...docSpec,page:1} : [...value.text].length>240 ? catalog.defaults : defaults;
    const data={...base,...value,...(json?{}:Editor.calibration())};
    const fields=await verifiedRecipe(data,recipe);
    if (!valid()) return;
    const info=await api('preview',data);
    if (!valid()) {action(info,'forget').catch(()=>{});return;}
    discard();fill(data);
    if(fields) showRecipe(fields.name,fields.values);
    selectJob({...info,data,recipe:fields,ticket:0,dots:[],state:{status:'waiting'}});
  } catch (e) {
    if (valid()) message(e instanceof TypeError || e instanceof SyntaxError ? '请检查 UTF-8 文稿格式。' : e.message,'error');
  }
}
function bookLink(job,parent) {
  if (job.bookIds?.every(id=>['complete','played'].includes(tasks.get(id)?.state.status))) {
    const link=append('a',`导出整份 · ${job.pages} 页 ZIP`,parent);
    link.href=`/api/${job.id}/book.zip`; link.download='inkrail-book.zip';
  }
}
function refreshQueue() {
  const list = $('contents');
  list.replaceChildren();
  append('p',tasks.size ? '当前页面的任务 · 服务最多保留 16 张，较早结果请及时导出。' : '还没有提交书写任务。');
  for (const job of [...tasks.values()].reverse()) {
    const row = append('div',''); row.className = 'line';
    const name = append('div',(job.page ? `第 ${job.page} 页 · ` : '')+(job.card?'校准样张':job.data?.text.slice(0,14)||'纸面任务'),row);
    append('small',job.play?.phase==='paused'?'已暂停':job.play?.note || titles[job.state.status],name);
    if(job.id!==Machine.state?.active && job.bookIds?.includes(Machine.state?.active)) continue;
    if (job.page===1) bookLink(job,name);
    if (job.id===Machine.state?.active) {
      button('返回书写',()=>{closePanel();Player.open(job);},row);continue;
    }
    if(!job.recovered && !job.card) button('查看',()=>{
      closePanel(); discard(); fill(job.data); selectJob(job);
      if (job.recipe) showRecipe(job.recipe.name,job.recipe.values);
    },row);
    const done = terminal(job.state.status);
    button(done ? '移除' : '取消',async ()=>{
      try {
        job.ticket++;
        job.state = await action(job,done ? 'forget' : 'cancel');
        if (done) {
          tasks.delete(job.id);
          if (job===current) edit();
        } else await present(job);
      } catch (error) { tasks.delete(job.id); errorMessage(error); }
      $('count').textContent = tasks.size;
      if (dialogMode==='queue') refreshQueue();
    },row);
  }
}
$('queue').onclick = ()=>{openPanel('queue','书写任务'); refreshQueue();};
$('report').onclick = ()=>{
  const job = current, state = job.state, result = state.result?.selected ? state.proof : state.result || state.proof;
  openPanel('report','核对详情');
  if (state.result?.selected || state.status==='sent') append('p','以下数据为原始物理预览。');
  if(Object.keys(job.conditions).length) append('p','仿真工况 · '+Object.entries(job.conditions).map(([k,v])=>`${k} = ${v}`).join(' / '));
  append('p',`${job.fonts.join('、')} · ${job.lines} ${job.data.direction==='columns'?'列':'行'} · ${result.waypoints}/${job.count} 个轨迹点`);
  append('p',`实际接触 ${result.strokes}/${result.expected} 笔 · 断墨 ${result.dropout_samples} 次采样 · 拖墨 ${result.smear_samples} 次采样`);
  append('p',`笔迹最大偏差 ${result.deviation?.toFixed(3) ?? '未知'} mm · 峰值 ${result.max_force_N.toFixed(3)} N`);
  if (!result.passed) {
    const names = {packet:'任务包',mechanical:'机构运行',strokes:'笔数',path:'笔迹偏差',tension:'张力',home:'回零'};
    append('p','未通过：'+Object.keys(result.checks).filter(k=>!result.checks[k]).map(k=>names[k]).join('、'));
  }
  if (state.comparison) {
    const names = {digest:'任务包',edges:'引脚与开关',trace:'物理轨迹',png:'PNG 文件',pixels:'整页像素'};
    for (const [key,ok] of Object.entries(state.comparison.equal)) {
      const row = append('div',names[key]); row.className='line'; append('span',ok?'一致':'不一致',row);
    }
  }
  append('p','比较同一模型中的两次运行。实机精度需装配后另行测量。');
  button('保存核对报告',()=>save('report.json',state));
  if (state.status==='complete') {
    const multi = job.packets>1;
    if (multi) append('p',`本页 ${job.packets} 包。按编号依次书写，全部完成后再换纸。`);
    const link = append('a',multi?'导出同页任务包 · ZIP':'导出控制器任务包');
    link.href=`/api/${job.id}/${multi?'packets.zip':'job.ink2'}`;
    link.download=`sheet-${job.page||1}.${multi?'zip':'ink2'}`;
  }
  bookLink(job,$('contents'));
};
Promise.all([api('defaults'),api('documents')]).then(values=>{
  [defaults,catalog]=values;
  Workspace.setup(); Editor.setup(); setupDocuments(); Machine.setup(); fill(defaults); edit();
}).catch(errorMessage);
