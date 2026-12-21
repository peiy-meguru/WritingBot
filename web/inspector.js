'use strict';
// All dynamic fields belong to a single inspection. Closing it invalidates
// even callbacks queued by composition/blur on the previous object.
function createInspector(surface,{getSource,updateSource,adjust,reset,remove,invalid,placement}) {
  const {round,clamp}=PaperMath;
  let scope;
  const target=id=>surface.node({id});
  function close() {
    scope?.abort();scope=null;
    const inline=$('inlineText');
    if(inline) {inline.onblur=null;inline.remove();}
    $('float').hidden=true;$('properties').replaceChildren();
  }
  function bind() {
    scope=new AbortController();
    const {signal}=scope;
    for(const el of $('properties').querySelectorAll('button,input,textarea,select')) {
      for(const type of ['input','change','click']) {
        const fn=el['on'+type];
        if(!fn) continue;
        el['on'+type]=null;el.addEventListener(type,fn,{signal});
      }
    }
  }
  function position(box) {
    const angle=$('itemAngle');
    if(angle && document.activeElement!==angle) angle.value=box.angle;
    for(const k of 'xywh') {
      const el=$('geo'+k);
      if(el && document.activeElement!==el) el.value=round(box.local?.[k]??box[k]);
    }
  }
  function contentFields(item,parent) {
    const line=getSource(item),kind=item.kind;
    const save=value=>updateSource(surface.single,value);
    if(DataGrid.supports(kind)) {
      const data=DataGrid.fromSource(kind,line);
      const link=recipeGrid(item);
      const grid=DataGrid.create(parent,{kind,...data,id:'itemText',columns:link?.columns,fixedRows:link?.fixedRows,onChange(){
        try {
          const value=grid.source();
          if(link) link.save(value);else save(value);
        } catch(e) {invalid(e.message);}
      }});
      if(link) append('div','与模板数据同步',parent).className='gridHint';
      return;
    }
    if(['框','圆','图片','SVG'].includes(kind)) return;
    const prefix=kind==='正文'?(line.startsWith('\\')?'\\':''):kind==='标题'?'# ':kind==='小标题'?'## ':
      ['填空','居中'].includes(kind)?line.match(/^@\S+\s+(?:\S+\s+){4}/)?.[0]:'@'+kind+' ';
    const el=append('textarea','',append('label','内容',parent));el.id='itemText';el.rows=2;
    el.value=line.slice(prefix.length);el.spellcheck=false;
    el.oninput=()=>{
      let t=el.value;
      if(!t.trim() && kind!=='正文') return invalid('请填写内容，或点击删除移除对象。');
      if(!['正文','标题','小标题'].includes(kind)) t=t.replaceAll('\n',' ');
      if(kind==='正文' && !prefix && /^(?:@|# |## |---$|\||\\)/.test(t)) t='\\'+t;
      save(prefix+t);
    };
  }
  function strokeFields(parent) {
    const group=surface.members;
    if(!group.length || !group.every(m=>m.hasRoutes)) return;
    function bindStyle(el,key,fallback) {
      const values=new Set(group.map(m=>placement(m)[key]??fallback));
      if(values.size>1) {
        const mixed=append('option','各自设置',el);mixed.value='';mixed.disabled=true;
        el.value='';
      } else el.value=[...values][0];
      el.onchange=()=>{
        const value=typeof fallback==='number'?Number(el.value):el.value;
        adjust(surface.single,{[key]:value===fallback?null:value});
      };
    }
    bindStyle(handControl(parent,'itemHand'),'hand',0);
    if(!group.every(m=>['线','框','圆'].includes(m.kind))) return;
    const thickness=control(parent,'厚度',1,{1:'单笔',2:'加粗 · 2 遍',3:'粗 · 3 遍',4:'特粗 · 4 遍'});
    thickness.id='itemThickness';thickness.title='相邻走笔间隔 0.30 mm，实际宽度还取决于笔压';
    bindStyle(thickness,'thickness',1);
    const line=control(parent,'线形','solid',{solid:'实线',dashed:'虚线'});
    line.id='itemLineStyle';bindStyle(line,'lineStyle','solid');
  }
  function inspect(item,focus=false) {
    const rect=target(item.id)?.getBoundingClientRect();
    close();
    const props=$('properties'),single=item.kind==='练字';
    $('writer').hidden=!single;props.hidden=false;
    if(item.fragment) append('small','内容跨页，编辑作用于整块，删除仅移除本页部分。',props);
    if(!single) contentFields(item,props);
    const title=append('div','',props);title.className='line';
    append('strong','位置与大小 · mm',title);
    button('还原对象',()=>{
      reset(item);
    },title);
    const pair=append('div','',props);pair.className='pair';
    for(const [k,name] of Object.entries({x:'X · 左',y:'Y · 上',w:'宽度',h:'高度'})) {
      const field=control(pair,name,round(item.local[k]??item.box[k])); field.id='geo'+k;field.step='0.01';field.min='xy'.includes(k)?0:.1;
      field.disabled='wh'.includes(k) && !item.base[k];
      field.oninput=()=>{
        if(!field.value) return invalid('请填写完整的坐标和尺寸。');
        const value=Number(field.value);
        adjust(surface.single,item.kind==='圆' && 'wh'.includes(k)?{w:value,h:value}:{[k]:value});
      };
    }
    const angle=control(pair,'旋转 · °',item.box.angle);
    angle.id='itemAngle';angle.step='0.01';angle.min=-360;angle.max=360;
    angle.title='顺时针为正 · 宽高按旋转前计算';
    angle.oninput=()=>{
      if(!angle.value || !angle.validity.valid) return;
      adjust(surface.single,{angle:+angle.value});
    };
    angle.onchange=()=>{angle.value=surface.single.box.angle;};
    const turns=append('div','',pair);turns.className='line';
    for(const [name,step] of [['−90°',-90],['0°',0],['+90°',90]])
      button(name,()=>adjust(surface.single,{angle:step?surface.single.box.angle+step:0}),turns);
    if(!single) {
      const c=placement(item);
      const pressure=control(pair,'笔压',c.pressure??'',{'':'跟随排版',...Object.fromEntries(Array.from({length:8},(_,i)=>[i+1,i+1]))});
      pressure.id='itemPressure';pressure.onchange=()=>adjust(surface.single,{pressure:+pressure.value||null});
      strokeFields(pair);
      if(item.textSize) {
        const font=control(pair,'字形',c.font||'',{'':'跟随排版',brush:'手写',serif:'楷宋',sans:'黑体'});
        font.id='itemFont';font.onchange=()=>adjust(surface.single,{font:font.value||null});
        const size=control(pair,'字号 · mm',c.size??round(item.textSize));
        size.id='itemSize';size.min=3;size.step=.01;size.max=item.maxSize;
        size.oninput=()=>size.value?adjust(surface.single,{size:+size.value}):invalid('请填写字号。');
        if(['填空','居中'].includes(item.kind)) {
          const align=control(pair,'对齐',item.kind,{填空:'左对齐',居中:'居中'});
          align.id='itemAlign';
          align.onchange=()=>updateSource(surface.single,getSource(surface.single).replace(/^@\S+/,'@'+align.value));
        }
      }
    }
    const bar=append('div','',props);bar.className='line';
    button('水平居中',()=>adjust(surface.single,{x:'center'}),bar);
    button('垂直居中',()=>adjust(surface.single,{y:'center'}),bar);
    button('删除',remove,bar);bar.lastChild.className='danger';
    bind();
    Workspace.popup(item.kind+' · 对象属性',rect);
    if(focus) {
      const el=single?$('text'):props.querySelector('textarea:not([hidden]),input');el.focus();el.select();
    }
  }
  function inline() {
    const selected=surface.single;
    if(!selected || !current || !target(selected.id) || $('inlineText')) return;
    const single=selected.kind==='练字';
    if(!single && !['标题','小标题','正文','填空','居中'].includes(selected.kind)) return inspect(selected,true);
    const field=single?$('text'):$('itemText');
    const box=target(selected.id).getBoundingClientRect(),paper=$('paper').getBoundingClientRect();
    const el=append('textarea','',$('paper'));el.id='inlineText';el.spellcheck=false;
    el.setAttribute('aria-label','纸面编辑');el.value=field.value;
    const w=Math.min(paper.width,Math.max(140,box.width+22));
    const h=Math.min(paper.height,Math.max(48,box.height+18));
    Object.assign(el.style,{width:w+'px',height:h+'px',left:clamp(box.left-paper.left-8,0,paper.width-w)+'px',
      top:clamp(box.top-paper.top-8,0,paper.height-h)+'px',
      fontSize:clamp((docSpec?.size||+form.elements.size.value)*paper.width/Workspace.paperSize().width,14,32)+'px'});
    el.oninput=()=>{
      if(!el.isConnected) return;
      field.value=el.value;field.dispatchEvent(new Event('input',{bubbles:true}));
    };
    el.onblur=()=>{el.oninput=null;el.remove();};
    el.onkeydown=e=>{if(!e.isComposing && e.key==='Enter' && (e.ctrlKey || e.metaKey)) el.blur();};
    el.focus({preventScroll:true});el.select();
  }
  function group() {
    close();$('writer').hidden=true;
    const props=$('properties');props.hidden=false;
    append('strong','整体位置 · mm',props);
    const pair=append('div','',props);pair.className='pair';
    for(const [k,label] of [['x','X · 左'],['y','Y · 上']]) {
      const field=control(pair,label,round(surface.bounds()[k]));
      field.id='geo'+k;field.step='.01';field.min='0';
      field.oninput=()=>field.value?adjust(null,{[k]:+field.value}):invalid('请填写完整的坐标。');
    }
    strokeFields(pair);
    const bar=append('div','',props);bar.className='line';
    button('水平居中',()=>adjust(null,{x:'center'}),bar);
    button('垂直居中',()=>adjust(null,{y:'center'}),bar);
    button('删除',remove,bar);bar.lastChild.className='danger';
    bind();Workspace.popup('已选 '+surface.members.length+' 个对象');
  }
  return {close,inspect,group,inline,position};
}
