'use strict';
// The editor keeps a single UTF-8 source; measurements live alongside it in JSON.
let catalog, docSpec, previousSpec, pageCount=0;
function setDocument(data) {
  const changed = !!data !== !!docSpec;
  docSpec = data ? {...catalog.defaults,...data} : null;
  const active = !!docSpec;
  document.body.classList.toggle('document',active);
  $('docTools').hidden = $('docHint').hidden = !active;
  $('singleSettings').hidden = $('singleSettings').disabled = active;
  pressed('document',active); pressed('single',!active);
  if (changed) {
    pressed('grid',active);
    Workspace.zoom(100);
  }
  $('grid').textContent = active ? '底纸' : '田字格';
  $('text').placeholder = active ? '输入正文，或从上方套用报告、教案示例…' : '在这里输入想写的话…';
  const {width:w,height:h} = docSpec || {width:297,height:210};
  $('orientation').textContent = active ? `${w} × ${h} mm` : 'A4 横向';
  $('ruleInfo').textContent = active ? `${{blank:'白纸',ruled:'横线',grid:'方格'}[docSpec.ruling]} · 行高 ${docSpec.pitch} mm` : '';
  resizePaper(Math.round(10*w),Math.round(10*h));
  canvas.setAttribute('aria-label',`${w} × ${h} mm 模拟笔迹`);
  $('paper').style.aspectRatio = `${w} / ${h}`;
  Workspace.layout();
}
let guideKey,drawGuides;
function renderGuides(job) {
  const layer = $('guides');
  layer.hidden = !job || !enabled('grid');
  if (layer.hidden) return;
  if(docSpec) {
    if(guideKey!=='document') {
      if(guideKey) layer.getContext('2d').clearRect(0,0,layer.width,layer.height);
      drawGuides=Repaint.guides(layer);
      guideKey='document';
    }
    drawGuides(job.guides);
    return;
  }
  const key=JSON.stringify([job.data.size,job.guides]);
  if(key===guideKey) return;
  guideKey=key;
  const pen = layer.getContext('2d');
  pen.clearRect(0,0,layer.width,layer.height);
  pen.save();
  {
    const step = job.data.size*10;
    pen.strokeStyle = '#ad634640';
    pen.lineWidth = 2;
    for (let i=0;i<2;i++) {
      pen.setLineDash(i ? [9,7] : []);
      pen.beginPath();
      for (let x=1485+(i-31)*step/2;x<=2970;x+=step) {
        pen.moveTo(x,0); pen.lineTo(x,2100);
      }
      for (let y=1050+(i-31)*step/2;y<=2100;y+=step) {
        pen.moveTo(0,y); pen.lineTo(2970,y);
      }
      pen.stroke();
    }
  }
  pen.restore();
  pen.strokeStyle='#347f7980'; pen.lineWidth=2.5; pen.beginPath();
  for (const line of job.guides) {
    line.forEach(([x,y],i)=>i ? pen.lineTo(x*10,y*10) : pen.moveTo(x*10,y*10));
  }
  pen.stroke();
}
function navigation(job) {
  pageCount = job?.pages || 0;
  $('pages').hidden = pageCount<2;
  $('book').hidden = !!Machine.state?.host || !!Machine.state?.active || pageCount<2 || pageCount>16 || tasks.has(job?.id) || !!job?.state.submitted;
  if (!pageCount) return;
  $('previous').disabled = job.page===1;
  $('next').disabled = job.page===pageCount;
  $('pageNo').textContent = `第 ${job.page} / ${pageCount} 页`;
  $('book').textContent = `模拟整份文稿 · ${pageCount} 页`;
}
function changePage(delta) {
  if(!current || !docSpec) return;
  Editor.close();
  const page = current.page+delta;
  const data = {...inputs(),page};
  const saved = [...tasks.values()].reverse().find(j=>j.page===page &&
    Object.keys(data).length===Object.keys(j.data).length && Object.keys(data).every(k=>JSON.stringify(j.data[k])===JSON.stringify(data[k])));
  if (saved) {
    discard(); docSpec.page=page; selectJob(saved);
  } else {
    docSpec.page = page;
    edit();
  }
}

function control(parent,label,value,choices) {
  const wrap = append('label',label,parent);
  const el = append(choices ? 'select' : 'input','',wrap);
  if (choices) {
    for (const [id,name] of Object.entries(choices)) append('option',name,el).value=id;
  } else {
    el.type='number'; el.step='0.1'; el.required=true;
  }
  el.value=value;
  return el;
}
function handControl(parent,id,value=0) {
  const field=control(parent,'笔迹模仿',value,{0:'规整',1:'轻微',2:'自然',3:'明显'});
  field.id=id;
  field.title='沿线连续改变走笔方向，保留端点和拐角';
  return field;
}
function paperSetup() {
  openPanel('paper','纸张与书写');
  append('p','按正向阅读时的纸张量尺寸，单位 mm。上边距量到第一行格子的上沿。');
  const panel = append('div',''); panel.className='pair';
  const preset = control(panel,'纸型','custom',{custom:'自定义',a4:'A4 竖向',wide:'A4 横向',a5:'A5 竖向',b5:'B5 · 176 × 250'});
  const fields = {};
  function field(key,label,choices) {
    const el = control(panel,label,docSpec[key],choices);
    el.name = key; fields[key]=el;
  }
  field('ruling','底纸',{blank:'白纸',ruled:'横线',grid:'方格'});
  for (const [key,name] of Object.entries({width:'纸宽',height:'纸高',left:'左边距',right:'右边距',top:'上边距',bottom:'下边距',pitch:'行高',cell:'格宽',size:'字号'})) field(key,name);
  field('indent','首行缩进',{0:'无',1:'一格',2:'两格',3:'三格',4:'四格'});
  field('font','字形',{brush:'手写优先',serif:'楷宋优先',sans:'黑体优先'});
  field('pressure','文字笔压',Object.fromEntries([...form.elements.pressure.options].map(o=>[o.value,o.textContent])));
  field('borders','表格边框',{draw:'画出表格',three:'三线表',printed:'已有印线'});
  const formats = {a4:[210,297],wide:[297,210],a5:[148,210],b5:[176,250]};
  preset.value=Object.keys(formats).find(k=>formats[k][0]===docSpec.width && formats[k][1]===docSpec.height)||'custom';
  fields.width.oninput = fields.height.oninput = ()=>{preset.value='custom';};
  preset.onchange = ()=>{
    if (formats[preset.value]) [fields.width.value,fields.height.value]=formats[preset.value];
  };
  const note = append('p','底纸与已有印线仅作参考。竖版纸顺时针旋转 90°，纸张外框靠工作区左上角。');
  button('应用到全文',()=>{
    const options = {...docSpec,page:1};
    for (const [key,el] of Object.entries(fields)) {
      if (!el.reportValidity()) return;
      options[key] = typeof docSpec[key]==='number' ? Number(el.value) : el.value;
    }
    if (Math.min(options.width,options.height)>210 || Math.max(options.width,options.height)>297 || Math.min(options.width,options.height)<70) {
      note.textContent='纸张短边需为 70–210 mm，长边不能超过 297 mm。'; return;
    }
    closePanel(); Editor.close();setDocument(options); edit();
  });
}
function addBlock(text) {
  const box = $('text'), a=box.selectionStart, b=box.selectionEnd;
  const pre = a && box.value[a-1]!=='\n' ? '\n' : '';
  const post = box.value[b]==='\n' ? '' : '\n';
  closePanel(); Editor.close();leaveRecipe();
  box.setRangeText(pre+text+post,a,b,'end');
  docSpec.page=1; edit();
}
function insertPanel(initial) {
  const floating=!!initial;
  const signal=openPanel('insert',floating?'插入到当前页':'在光标处插入');
  const types = {
    表格:['环节\t教学活动\t时间\n导入\t观察实物\t5 分','可粘贴电子表格，列间用制表符或逗号。首行作表头。'],
    柱图:['甲,3\n乙,5\n丙,7','每行一个标签和数值，逗号或制表符分隔。'],
    曲线:['0,0\n1,2\n3,6','每行一对 X,Y 数值，按 X 递增。按数值间距绘图。'],
    折线:['周一,1\n周三,3\n周五,2','每行一个标签和数值，逗号或制表符分隔。'],
    流程:['观察\n思考\n总结','每行一个步骤，自动绘制连接箭头。'],
    填空:['三年级','仅在预印纸指定框内写字，按纸张左上角量坐标。与普通正文分页。'],
    标题:['观察报告','居中标题'],小标题:['教学目标','左对齐小标题'],分页:['','从一张新纸开始。']
  };
  if(floating) for(const k of ['分页','标题','小标题','填空']) delete types[k];
  const kind = control($('contents'),'类型',initial||'表格',Object.fromEntries(Object.keys(types).map(k=>[k,({柱图:'柱状图',折线:'分类折线图',曲线:'数值曲线图',流程:'流程图',填空:'定位填空'})[k]||k])));
  kind.id='blockType';
  const note = append('p','');
  const slot=append('div','');
  let editor,grid,prior;
  const drafts=new Map();
  const box = append('div',''); box.className='pair';
  const coords = ['左 / mm','上 / mm','宽 / mm','高 / mm'].map((k,i)=>control(box,k,[20,20,60,14][i]));
  const selected = floating?'':$('text').value.slice($('text').selectionStart,$('text').selectionEnd);
  function readSource() {
    if(grid) return grid.source();
    const k=kind.value, text=editor.value.trim();
    if(!text && k!=='分页') throw Error('请输入内容或数据。');
    if (k==='填空') return '@填空 '+coords.map(c=>c.value).join(' ')+' '+text.replaceAll('\n','');
    return k==='分页' ? '---' : (k==='标题'?'# ':'## ')+text;
  }
  const hand=floating?handControl($('contents'),'blockHand'):null;
  const proof=floating?createInsertion(signal,readSource,hand):null;
  if(hand) hand.oninput=refresh;
  function refresh() {
    note.removeAttribute('role');note.textContent=types[kind.value][1];
    if(grid||editor.value.trim()) proof?.refresh();else proof?.clear();
  }
  kind.onchange = ()=>{
    const k=kind.value,key=DataGrid.category(k)?'分类':k;
    if(editor) drafts.set(prior,{value:editor.value,widths:grid?.widths,textMode:grid?.textMode});
    prior=key;
    const draft=drafts.get(key)||{value:selected||types[k][0]};
    slot.replaceChildren();grid=null;
    if(DataGrid.supports(k)) {
      grid=DataGrid.create(slot,{kind:k,id:'blockData',...draft,onChange:refresh});
      editor=grid.area;
    } else {
      editor=append('textarea','',slot);editor.id='blockData';editor.setAttribute('aria-label','内容');
      editor.value=draft.value;editor.hidden=k==='分页';editor.oninput=refresh;
    }
    box.hidden=k!=='填空';
    if(hand) hand.parentNode.hidden=k==='表格' && docSpec?.borders==='printed';
    refresh();
  };
  kind.onchange();
  button(floating?'插入当前页':'插入文稿',async()=>{
    if(!grid && !editor.value.trim() && kind.value!=='分页') return editor.focus();
    if(proof) return proof.insert();
    const valid=panelRequest();
    try {
      const source=await readSource();
      if(valid()) addBlock(source);
    } catch(e) {if(valid()) {note.textContent=e.message;note.setAttribute('role','alert');}}
  });
  $('contents').lastElementChild.className='confirm';
}
function submitBook() {return Player.open(current,true);}
function setupDocuments() {
  $('single').onclick=()=>{
    if (docSpec) { fill({...(lastSingle||defaults),...Editor.calibration()}); edit(); }
  };
  $('document').onclick=()=>{
    if (!docSpec) {
      fill({...catalog.defaults,...(previousSpec||{text:$('text').value}),...Editor.calibration(),page:1}); edit();
    }
  };
  $('paperSetup').onclick=paperSetup;
  $('insert').onclick=()=>insertPanel();
  $('tableTool').onclick=()=>insertPanel('表格');
  $('chartTool').onclick=()=>insertPanel('柱图');
  $('imageTool').onclick=()=>Drawing.open(false);
  $('svgTool').onclick=()=>Drawing.open(true);
  $('examples').onclick=library;
  $('locate').onclick=locationPanel;
  $('previous').onclick=()=>changePage(-1);
  $('next').onclick=()=>changePage(1);
  $('book').onclick=submitBook;
  $('syntax').onclick=()=>{
    openPanel('syntax','排版说明');
    for (const text of [
      '输入正文即可自动换行、分页。每段独占一行，空行留一行。# 加空格为标题，## 加空格为小标题，单独一行 --- 分页。',
      '用「插入」生成表格、图表或填空。选中文字后插入会替换选区。表格每行写成 |内容|内容|，上方可加一行 @列宽 60 120 指定毫米数。',
      '表格可拖选后合并，或选中起始格，点「合并」再点结束格。@并2x3: 表示从该格起占两行三列，合并格中的文字只写一次。',
      '@柱图 春:2 夏:5 秋:3　或　@折线 甲:-1 乙:5。每项用空格分开。@流程 提问 > 探究 > 结论。',
      '@曲线 0,0 1,2 3,6 按横坐标的实际间距连线，横坐标严格递增。',
      '@填空 20 30 60 14 姓名：依次为距纸左、距纸顶、框宽、框高和内容。填写框仅用于定位。要逐字抄写指令，行首加反斜杠。',
      '@线 10,10 40,20 50,30；@框 10 10 20 30；@圆 30 30 12。定位绘图和填空可在同页；@居中 是框内居中填空。',
      '底纸只供对齐。导出只含实际笔迹。每页独立核验，单页多包按编号顺序运行，同页保持纸张固定。'
    ]) append('p',text);
  };
}
