'use strict';
// A grid is an editing view. Only the portable table or chart goes to the plotter.
const DataGrid=(()=>{
  const span=/^@并([0-9]{1,4})x([0-9]{1,2}):/;
  const point=k=>k==='曲线'||k==='线';
  const category=k=>k==='折线'||k==='柱图';
  const supports=k=>point(k)||category(k)||k==='表格'||k==='流程';
  const encode=rows=>rows.map(row=>row.map(s=>/["\t]/.test(s)?'"'+s.replaceAll('"','""')+'"':s).join('\t')).join('\n');
  const coords=(r,c)=>String.fromCharCode(65+c)+(r+1);
  function rowValues(line,sep) {
    const row=[];
    let s='',quoted=false,closed=false;
    for(let i=0;i<line.length;i++) {
      const ch=line[i];
      if(quoted) {
        if(ch!=='"') s+=ch;
        else if(line[i+1]==='"') {s+='"';i++;}
        else {quoted=false;closed=true;}
      } else if(ch===sep) {row.push(s.trim());s='';closed=false;}
      else if(closed && ch.trim()) throw Error('请检查引号后的分隔符。');
      else if(ch==='"' && !s && !closed) quoted=true;
      else s+=ch;
    }
    if(quoted) throw Error('请补全引号，格内不能换行。');
    row.push(s.trim());return row;
  }
  function parse(kind,text) {
    if(text.length>6000) throw Error('数据超过 6000 字符，请分批填写。');
    const value=text.replace(/\r\n?/g,'\n').replace(/^\n+|\n+$/g,'');
    if(!value) throw Error('请至少填写一行。');
    if(kind==='流程') return value.split(/[>→\n]/).map(s=>[s.trim()]);
    const lines=value.split('\n').filter(Boolean);
    if(kind==='表格' && lines.every(s=>s.startsWith('|')&&s.endsWith('|')))
      return lines.map(s=>s.slice(1,-1).split('|').map(v=>v.trim()));
    // Also accept the compact notation used in existing document sources.
    if(category(kind) && !/[\t,，]/.test(value) && /[:：]/.test(value))
      return value.trim().split(/\s+/).map(s=>s.split(/[:：]/));
    if(point(kind) && lines.length===1 && !value.includes('\t') && /\s/.test(value.trim())) {
      const points=value.trim().split(/[\s,，]+/);
      if(points.length%2===0) return Array.from({length:points.length/2},(_,i)=>points.slice(i*2,i*2+2));
    }
    const sep=value.includes('\t')?'\t':value.includes(',')?',':'，';
    return lines.map(line=>rowValues(line,sep));
  }
  function structure(kind,rows,partial=false) {
    const table=kind==='表格', n=rows[0].length;
    if(!partial && table && (n<2||n>12)) throw Error('表格需要 2 至 12 列。');
    if(!partial && !table && n!==(kind==='流程'?1:2)) throw Error('请每行填写两列数据。');
    const owners=rows.map(()=>Array(n));
    rows.forEach((row,r)=>{
      if(row.length!==n) throw Error(`第 ${r+1} 行应有 ${n} 列。`);
      row.forEach((value,c)=>{
        if(value.includes('|')) throw Error('格内不能有竖线，请改用「｜」。');
        const tag=table && value.match(span);
        if(owners[r][c] && !tag) return;
        const h=tag?+tag[1]:1,w=tag?+tag[2]:1;
        if(!h || !w || r+h>rows.length || c+w>n) throw Error(`${coords(r,c)} 的合并范围超出表格。`);
        const cell={r,c,h,w,tag:tag?tag[0]:''};
        for(let i=r;i<r+h;i++) for(let j=c;j<c+w;j++) {
          if(owners[i][j]) throw Error('合并范围重叠，请先拆分。');
          owners[i][j]=cell;
        }
      });
    });
    return owners;
  }
  function unpack(source) {
    const lines=source.split('\n').map(line=>line.trimEnd());
    const widths=lines[0].startsWith('@列宽 ')?lines.shift().slice(4):'';
    return {value:encode(parse('表格',lines.join('\n'))),widths};
  }
  function fromSource(kind,line) {
    if(kind==='表格') return unpack(line);
    const body=line.slice(kind.length+1).trim();
    if(kind==='流程') return {value:body.split(/[>→]/).map(s=>s.trim()).join('\n')};
    const rows=category(kind)?body.split(/\s+/).map(pair=>pair.split(/[:：]/)):parse(kind,body);
    return {value:encode(rows)};
  }
  function source(kind,rows,widths) {
    if(kind==='表格') {
      const w=widths.trim().replace(/[,，\s]+/g,' ');
      return (w?'@列宽 '+w+'\n':'')+rows.map(row=>'|'+row.join('|')+'|').join('\n');
    }
    if(rows.some(row=>row.some(v=>!v))) throw Error('请填完数据，或删除空行。');
    if(category(kind) && rows.some(([key])=>/[:：\s]/.test(key))) throw Error('分类名不能含空格或冒号。');
    if(kind==='流程') return '@流程 '+rows.flat().join(' > ');
    return '@'+kind+' '+rows.map(row=>row.join(point(kind)?',':':')).join(' ');
  }
  function create(parent,{kind,value,widths='',id,label,columns,fixedRows,textMode=false,onChange}) {
    const table=kind==='表格',flow=kind==='流程';
    const root=append('section','',parent);root.className='dataGrid';root.dataset.kind=kind;
    const bar=append('div','',root);bar.className='gridBar';
    function action(name,text,fn,group=bar) {
      const button=append('button',text,group);button.type='button';button.dataset.action=name;
      button.onclick=()=>{if(root.isConnected) fn();};return button;
    }
    const gridButton=action('cells','单元格',()=>switchView(false));
    const textButton=action('text','文本输入',()=>switchView(true));
    const status=append('span','',bar);
    const area=append('textarea','',root);area.rows=5;area.spellcheck=false;area.value=value;
    area.setAttribute('aria-label',label||kind+'数据');if(id) area.id=id;
    const scroll=append('div','',root);scroll.className='matrix';
    const tools=append('div','',root);tools.className='gridBar';
    const addRow=action('addRow','加行',()=>resize(true,1),tools);
    const delRow=action('delRow','删行',()=>resize(true,-1),tools);
    let addCol,delCol,merge,width;
    if(table) {
      addCol=action('addCol','加列',()=>resize(false,1),tools);
      delCol=action('delCol','删列',()=>resize(false,-1),tools);
      merge=action('merge','合并',combine,tools);
    }
    const hint=append('div','',root);hint.className='gridHint';hint.setAttribute('aria-live','polite');
    if(table) {
      width=append('input','',append('label','列宽 · mm',root));
      width.placeholder='留空等宽，例：36 108 36';width.value=widths;
      width.oninput=()=>notify();
    }
    let rows,owners,first,last,range,picking=false,drag;
    let sizedColumns;
    const maxRows=category(kind)?12:flow?8:kind==='曲线'?80:kind==='线'?500:1500;
    function notify() {if(root.isConnected) onChange();}
    function note(message,error=false) {
      hint.textContent=message;hint.classList.toggle('error',error);
    }
    function validate(data) {
      if(fixedRows && data.length!==fixedRows) throw Error('数据行已合并，请在表格中增删行。');
      if(data.length>maxRows) throw Error(`最多可填 ${maxRows} 行。`);
      if(table && columns && data[0].length!==columns.length) throw Error('与图表联动的表格需要两列。');
      return structure(kind,data);
    }
    function read() {
      if(!textMode) {
        if(area.value.length>6000) throw Error('数据超过 6000 字符，请分批填写。');
        if(flow && rows.some(([s])=>!s.trim())) throw Error('请填完步骤，或删除空行。');
      }
      const data=parse(kind,area.value);
      validate(data);
      return data;
    }
    function switchView(text,focus=true) {
      picking=false;
      let error;
      if(!text) {
        try {
          rows=parse(kind,area.value);owners=validate(rows);
          sizedColumns=rows[0].length;
          render(first?.r,first?.c);
        } catch(e) {text=true;error=e.message;}
      }
      textMode=text;
      area.hidden=!text;scroll.hidden=tools.hidden=text;
      gridButton.setAttribute('aria-pressed',String(!text));textButton.setAttribute('aria-pressed',String(text));
      if(text) {
        status.textContent=flow?'每行一步':'逗号或 Tab 分列';
        note(error||(table?'首行为表头。合并标记 @并行数x列数: 保留在左上格。':flow?'每行一个步骤，也可用 > 分隔。':'每行一组，可直接粘贴电子表格。'),!!error);
        if(focus) area.focus();
      } else if(focus) focusCell(first);
    }
    function each({r,c,h,w},fn) {
      for(let i=r;i<r+h;i++) for(let j=c;j<c+w;j++) fn(i,j);
    }
    function select(a,b=a) {
      first=a;last=b;
      const r=Math.min(a.r,b.r),c=Math.min(a.c,b.c);
      const h=Math.max(a.r+a.h,b.r+b.h)-r,w=Math.max(a.c+a.w,b.c+b.w)-c;
      range={r,c,h,w};
      let cut=false;
      for(const el of scroll.querySelectorAll('.selected')) el.classList.remove('selected');
      each(range,(i,j)=>{
        const cell=owners[i][j];cell.input.parentNode.classList.add('selected');
        if(cell.r<r||cell.c<c||cell.r+cell.h>r+h||cell.c+cell.w>c+w) cut=true;
      });
      status.textContent=coords(r,c)+(w*h>1?' : '+coords(r+h-1,c+w-1):'');
      addRow.disabled=!!fixedRows||rows.length>=maxRows;
      delRow.disabled=!!fixedRows||rows.length<=h||cut;
      if(table) {
        addCol.disabled=!!columns||rows[0].length>=12;
        delCol.disabled=!!columns||rows[0].length-w<2||cut;
        merge.disabled=cut;
        merge.textContent=picking?'取消':a===b && a.tag?'拆分':'合并';
        merge.setAttribute('aria-pressed',String(picking));
      }
      if(a===b && a.input.readOnly && !picking) return note('此格对应多个图表数据，请拆分或在图中改值。');
      if(fixedRows) return note('数据行已合并，请在表格中增删行。');
      note(cut?'请完整选中合并格。':picking?'再点对角的单元格即可合并。':table?
        a===b && a.tag?'拆分可恢复原格，改写后只保留新内容。':'拖选或按住 Shift 点选，再点「合并」。':'Enter 到下一行，支持整块粘贴。');
    }
    function focusCell(cell) {cell.input.focus();cell.input.select();}
    function render(r=0,c=0) {
      const el=document.createElement('table');el.setAttribute('aria-label',label||kind);
      el.style.minWidth=(rows[0].length*64)+'px';
      if(!table) {
        const tr=append('tr','',append('thead','',el));
        for(const name of columns||(flow?['步骤']:point(kind)?['X','Y']:['分类','数值'])) append('th',name,tr);
      }
      const body=append('tbody','',el);
      rows.forEach((row,i)=>{
        const tr=append('tr','',body);
        row.forEach((v,j)=>{
          const cell=owners[i][j];if(cell.r!==i||cell.c!==j) return;
          const td=append('td','',tr);td.rowSpan=cell.h;td.colSpan=cell.w;
          const input=cell.input=append('input','',td);
          const parts=[];each(cell,(a,b)=>parts.push((table?rows[a][b].replace(span,''):rows[a][b]).trim()));
          input.value=parts.filter(Boolean).join(' ');input.spellcheck=false;
          // Editing a joined chart sample as one string would erase its other coordinates.
          input.readOnly=!!(columns && table && cell.tag && cell.r+cell.h>1);
          input.dataset.r=i;input.dataset.c=j;input.setAttribute('aria-label',`第 ${i+1} 行第 ${j+1} 列`);
          if(point(kind)||category(kind)&&j===1) input.inputMode='decimal';
        });
      });
      scroll.replaceChildren(el);
      select(owners[Math.min(r,rows.length-1)][Math.min(c,rows[0].length-1)]);
    }
    function commit(next,r,c,newWidth=width?.value) {
      try {
        const nextOwners=validate(next),text=flow?next.flat().join('\n'):encode(next);
        if(text.length>6000) throw Error('数据超过 6000 字符，请分批填写。');
        rows=next;owners=nextOwners;area.value=text;
        if(width) {width.value=newWidth;sizedColumns=next[0].length;}
        picking=false;render(r,c);focusCell(first);notify();
      } catch(e) {note(e.message,true);}
    }
    function combine() {
      if(picking) {picking=false;select(first);return;}
      if(first===last && !first.tag) {picking=true;select(first);return;}
      const next=rows.map(row=>row.slice()),{r,c,h,w}=range;
      each(range,(i,j)=>next[i][j]=next[i][j].replace(span,''));
      if(first!==last) next[r][c]=`@并${h}x${w}:`+next[r][c];
      commit(next,r,c);
    }
    function overlaps(box) {
      const {r,c,h,w}=box;
      let cut=false;
      each(box,(i,j)=>{
        const cell=owners[i]?.[j];
        if(cell && (cell.r<r||cell.c<c||cell.r+cell.h>r+h||cell.c+cell.w>c+w)) cut=true;
      });
      return cut;
    }
    function resize(vertical,delta) {
      const {r,c,h,w}=range,n=rows[0].length,m=rows.length;
      const next=rows.map(row=>row.slice());
      if(delta<0 && overlaps(vertical?{r,c:0,h,w:n}:{r:0,c,h:m,w}))
        return note('此操作会切断合并格，请先拆分或选全。',true);
      // Append at the end so adding a row never divides an existing span.
      if(vertical) {
        if(delta===1) next.push(Array(n).fill(''));else next.splice(r,h);
        commit(next,delta===1?m:r,delta===1?0:c);
      } else {
        for(const row of next) {if(delta===1) row.push('');else row.splice(c,w);}
        const sizes=width.value.trim().split(/[\s,，]+/);
        if(delta<0) sizes.splice(c,w);
        commit(next,r,delta===1?n:c,delta===1?'':sizes.join(' '));
      }
    }
    const at=el=>el?.matches('input') && scroll.contains(el)?owners[el.dataset.r][el.dataset.c]:null;
    scroll.addEventListener('focusin',e=>{
      const cell=at(e.target);if(cell && cell!==first) select(cell);
    });
    scroll.addEventListener('dragstart',e=>e.preventDefault());
    scroll.addEventListener('pointerdown',e=>{
      const cell=at(e.target);if(!cell||e.button!==0) return;
      if(picking || e.shiftKey) {
        e.preventDefault();const join=picking;picking=false;select(first,cell);
        if(join && first!==last && !merge.disabled) combine();
        return;
      }
      drag=table && e.pointerType==='mouse'?cell:null;
      // A previous paste selects the value. Starting a range there must not
      // start a native text drag, which moves the value to the drop cell.
      if(drag && e.target.selectionStart!==e.target.selectionEnd) e.target.setSelectionRange(0,0);
      select(cell);
    });
    scroll.addEventListener('pointermove',e=>{
      if(!(e.buttons&1)) drag=null;
      if(!drag) return;
      // Native input selection can keep routing moves to the first field.
      const cell=at(document.elementFromPoint(e.clientX,e.clientY));
      if(!cell||cell===last) return;
      e.preventDefault();select(drag,cell);
    });
    scroll.addEventListener('pointerup',()=>{drag=null;});
    scroll.addEventListener('pointercancel',()=>{drag=null;});
    scroll.addEventListener('keydown',e=>{
      const cell=at(e.target);if(!cell||e.isComposing) return;
      if(e.key==='Enter') {
        e.preventDefault();
        const target=owners[e.shiftKey?cell.r-1:cell.r+cell.h]?.[cell.c];
        if(target) focusCell(target);
        else if(!e.shiftKey && !addRow.disabled) resize(true,1);
      } else if(table && e.shiftKey && e.key.startsWith('Arrow')) {
        e.preventDefault();
        const r=e.key==='ArrowUp'?last.r-1:e.key==='ArrowDown'?last.r+last.h:last.r;
        const c=e.key==='ArrowLeft'?last.c-1:e.key==='ArrowRight'?last.c+last.w:last.c;
        if(owners[r]?.[c]) select(first,owners[r][c]);
      }
    });
    scroll.addEventListener('input',e=>{
      const cell=at(e.target);if(!cell||!root.isConnected) return;
      if(first!==last || picking) {picking=false;select(cell);}
      each(cell,(i,j)=>rows[i][j]='');
      if(e.target.value.includes('|')) e.target.value=e.target.value.replaceAll('|','｜');
      rows[cell.r][cell.c]=cell.tag+e.target.value;
      area.value=flow?rows.flat().join('\n'):encode(rows);notify();
    });
    scroll.addEventListener('paste',e=>{
      const cell=at(e.target),text=e.clipboardData?.getData('text/plain');
      if(!cell || !text || !/[\t\r\n]/.test(text) && (table || flow || !/[,，]/.test(text))) return;
      e.preventDefault();
      try {
        const data=parse(kind,text);structure(kind,data,true);
        const {r,c}=cell,h=data.length,w=data[0].length;
        if(r+h>maxRows || c+w>(table&&!columns?12:rows[0].length)) throw Error('粘贴超出行列限制。');
        if(overlaps({r,c,h,w})) throw Error('请先拆分，或完整覆盖合并格。');
        const n=Math.max(c+w,rows[0].length);
        const next=Array.from({length:Math.max(r+h,rows.length)},(_,i)=>
          Array.from({length:n},(_,j)=>data[i-r]?.[j-c]??rows[i]?.[j]??''));
        commit(next,r,c,n===rows[0].length?width?.value:'');
      } catch(error) {note(error.message,true);}
    });
    area.oninput=()=>{
      if(width?.value) {
        // A replacement matrix with a different shape has no matching column sizes.
        try {
          const data=read();
          if(sizedColumns && data[0].length!==sizedColumns) width.value='';
          sizedColumns=data[0].length;
        } catch { /* Keep the old sizes until the replacement is valid. */ }
      }
      if(!textMode) switchView(false,false);
      notify();
    };
    function load(value,sizes='') {
      area.value=value;if(width) width.value=sizes;
      switchView(textMode,false);
    }
    switchView(textMode,false);
    return {area,root,load,read,get widths(){return width?.value||'';},
      get textMode(){return textMode;},source:()=>source(kind,read(),width?.value)};
  }
  return {create,parse,unpack,fromSource,encode,source,supports,category,span};
})();
