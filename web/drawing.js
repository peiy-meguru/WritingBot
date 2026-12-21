'use strict';
// Convert local artwork into independent pen strokes. Neither the file nor its
// name is persisted: only the same millimetre paths used for the preview.
const Drawing=(()=>{
  function bounds(paths) {
    let left=Infinity,top=Infinity,right=-Infinity,bottom=-Infinity;
    for(const path of paths) for(const [x,y] of path) {
      left=Math.min(left,x);top=Math.min(top,y);right=Math.max(right,x);bottom=Math.max(bottom,y);
    }
    return {left,top,w:right-left,h:bottom-top};
  }
  // Iterative Douglas-Peucker in paper units, including closed loops.
  function simplify(path,tolerance) {
    const keep=new Uint8Array(path.length),end=path.length-1,stack=[[0,end]];
    keep[0]=keep[end]=1;
    while(stack.length) {
      const [a,b]=stack.pop(),[x,y]=path[a],dx=path[b][0]-x,dy=path[b][1]-y;
      let best=tolerance**2,split;
      for(let i=a+1;i<b;i++) {
        const u=path[i][0]-x,v=path[i][1]-y;
        const t=Math.max(0,Math.min(1,(dx*u+dy*v)/(dx*dx+dy*dy||1)));
        const d=(u-dx*t)**2+(v-dy*t)**2;
        if(d>best) {best=d;split=i;}
      }
      if(split) {keep[split]=1;stack.push([a,split],[split,b]);}
    }
    return path.filter((_,i)=>keep[i]);
  }
  function fit(paths,span,tolerance) {
    const {left,top,w,h}=bounds(paths),scale=span/Math.max(w,h);
    if(!(scale>0 && Number.isFinite(scale))) throw Error('没有提取到线条，请换图或调整参数。');
    const round=n=>Math.round(n*100)/100;
    const result=[];
    for(const path of paths) {
      const points=simplify(path,tolerance/scale).map(([x,y])=>[round((x-left)*scale),round((y-top)*scale)]);
      const stroke=[];
      for(const [x,y] of points) {
        const prev=stroke.at(-1);
        if(!prev || Math.hypot(x-prev[0],y-prev[1])>=.04) stroke.push([x,y]);
      }
      if(stroke.length>1) result.push(stroke);
    }
    if(!result.length) throw Error('线条太短，请增加尺寸或细节。');
    return result;
  }
  // Walk exposed pixel edges clockwise. Each hole is a separate stroke.
  function trace({data,width:w,height:h},threshold,hatch) {
    const black=(x,y)=>{
      if(x<0 || y<0 || x>=w || y>=h) return false;
      const i=(y*w+x)*4;
      return .299*data[i]+.587*data[i+1]+.114*data[i+2]<threshold;
    };
    const paths=[],edges=new Map(),stride=w+1;
    function edge(a,b) {
      if(!edges.has(a)) edges.set(a,[]);
      edges.get(a).push(b);
    }
    for(let y=0;y<h;y++) for(let x=0;x<w;x++) {
      if(!black(x,y)) continue;
      if(hatch) {
        const a=x;
        while(black(x+1,y)) x++;
        const row=[[a,y+.5],[x+1,y+.5]];
        paths.push(y%2?row.reverse():row);
        continue;
      }
      const k=y*stride+x;
      if(!black(x,y-1)) edge(k,k+1);
      if(!black(x+1,y)) edge(k+1,k+1+stride);
      if(!black(x,y+1)) edge(k+1+stride,k+stride);
      if(!black(x-1,y)) edge(k+stride,k);
    }
    for(const start of edges.keys()) while(edges.has(start)) {
      const path=[];
      let k=start;
      do {
        path.push([k%stride,Math.floor(k/stride)]);
        const previous=k,next=edges.get(k);
        k=next.pop();
        if(!next.length) edges.delete(previous);
      } while(k!==start);
      if(path.length>=8) paths.push([...path,path[0]]);
    }
    return paths;
  }
  async function raster(file) {
    const bitmap=await createImageBitmap(file);
    try {
      return [128,240,384].map(size=>{
        const canvas=document.createElement('canvas'),ratio=size/Math.max(bitmap.width,bitmap.height);
        canvas.width=Math.max(1,Math.round(bitmap.width*ratio));
        canvas.height=Math.max(1,Math.round(bitmap.height*ratio));
        const ctx=canvas.getContext('2d');
        ctx.fillStyle='white';ctx.fillRect(0,0,canvas.width,canvas.height);
        ctx.imageSmoothingQuality='high';ctx.drawImage(bitmap,0,0,canvas.width,canvas.height);
        return ctx.getImageData(0,0,canvas.width,canvas.height);
      });
    } finally {bitmap.close();}
  }
  // A synthetic M before a relative m makes getPointAtLength(0) return
  // the previous pen position in some browsers. Resolve the new start instead.
  const moveNumber=/^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?/;
  function subpath(part,end) {
    if(part[0]==='M') return part;
    let tail=part.slice(1).trimStart();
    function number() {
      const token=moveNumber.exec(tail);
      if(!token || !Number.isFinite(+token[0])) throw Error('SVG 移笔坐标无效。');
      tail=tail.slice(token[0].length).replace(/^\s*,?\s*/,'');
      return Number(token[0]);
    }
    const x=end.x+number(),y=end.y+number();
    // Extra coordinate pairs following m are implicit relative lineto commands.
    return `M${x},${y} `+(/^[+\-.\d]/.test(tail)?'l':'')+tail;
  }
  // The XML tree is never mounted. Only geometry attributes are copied to
  // temporary geometry primitives; no script, references, CSS or foreign nodes.
  function vector(xml) {
    if(/<!DOCTYPE|<!ENTITY/i.test(xml)) throw Error('请导出不含文档声明或实体的纯路径 SVG。');
    const root=new DOMParser().parseFromString(xml,'image/svg+xml').documentElement;
    if(root.localName!=='svg' || root.querySelector('parsererror')) throw Error('SVG 格式有误。');
    const names={rect:'x y width height rx ry',circle:'cx cy r',ellipse:'cx cy rx ry',
      line:'x1 y1 x2 y2',polygon:'points',polyline:'points',path:'d'};
    const paths=[];
    let count=0,total=0;
    function primitive(name) {return document.createElementNS('http://www.w3.org/2000/svg',name);}
    // Geometry APIs require a rendered viewport even for numeric SVG lengths.
    const viewport=primitive('svg');
    viewport.setAttribute('aria-hidden','true');
    viewport.style.cssText='position:fixed;left:0;top:0;visibility:hidden;pointer-events:none';
    if(root.hasAttribute('viewBox')) viewport.setAttribute('viewBox',root.getAttribute('viewBox'));
    function visit(node,matrix,depth) {
      if(++count>1200 || depth>40) throw Error('SVG 元素过多，请简化分组。');
      const name=node.localName;
      if(['defs','metadata','title','desc','style','script','namedview'].includes(name) ||
        node.getAttribute('display')==='none' || node.getAttribute('visibility')==='hidden' ||
        /(?:display\s*:\s*none|visibility\s*:\s*hidden)/i.test(node.getAttribute('style'))) return;
      if(node.hasAttribute('transform')) {
        const g=primitive('g');g.setAttribute('transform',node.getAttribute('transform'));
        const transform=g.transform.baseVal.consolidate();
        if(!transform) throw Error('无法识别 SVG 变换。');
        matrix=matrix.multiply(transform.matrix);
      }
      if(node.hasAttribute('clip-path') || node.hasAttribute('mask') || /(?:clip-path|mask)\s*:/i.test(node.getAttribute('style')))
        throw Error('请先将裁剪或蒙版转换为普通 SVG 路径。');
      if(node===root || name==='g' || name==='a') {
        for(const child of node.children) visit(child,matrix,depth+1);
        return;
      }
      if(!Object.hasOwn(names,name))
        throw Error('请先将文字、引用和裁剪效果转换为普通 SVG 路径。');
      const geo=primitive(name);
      for(const attr of names[name].split(' ')) {
        const value=node.getAttribute(attr);
        if(value!=null) geo.setAttribute(attr,value);
      }
      viewport.replaceChildren(geo);
      // Split at move commands. Relative moves start at the previous endpoint.
      const parts=name==='path'?(node.getAttribute('d')||'').match(/[Mm][^Mm]*/g)||[]:[null];
      let end={x:0,y:0};
      for(const part of parts) {
        if(part) geo.setAttribute('d',subpath(part,end));
        const length=geo.getTotalLength();
        if(!Number.isFinite(length)) throw Error('SVG 路径长度无效。');
        end=geo.getPointAtLength(length);
        if(!length) continue;
        const straight=['line','polygon','polyline'].includes(name);
        const n=name==='line'?1:straight?geo.points.numberOfItems-1:Math.min(2400,Math.max(180,32*(part?.match(/[a-z]/ig)?.length||20)));
        total+=n+1;
        if(total>200000 || paths.length>=512) throw Error('SVG 路径太多，请简化或分图。');
        const path=[];
        for(let i=0;i<=n;i++) {
          const p=straight && name!=='line'?geo.points.getItem(i):geo.getPointAtLength(i*length/n);
          const {x,y}=matrix.transformPoint(p);
          if(!Number.isFinite(x+y)) throw Error('SVG 坐标无效。');
          path.push([x,y]);
        }
        if(name==='polygon') path.push(path[0]);
        if(path.length>1) paths.push(path);
      }
    }
    document.body.append(viewport);
    try {visit(root,new DOMMatrix(),0);}
    finally {viewport.remove();}
    return paths;
  }
  function open(svg,file) {
    const kind=svg?'SVG':'图片',{width,height}=Workspace.paperSize();
    const signal=openPanel('drawing',kind+'绘制');
    const row=append('div','');row.className='line';
    const input=append('input','',row);input.id='drawingFile';input.type='file';input.hidden=true;
    button('选择'+kind,()=>input.click(),row);
    const name=append('span','未选择文件',row);name.id='drawingName';
    input.accept=svg?'.svg':'.png,.jpg,.jpeg,.webp';input.setAttribute('aria-label','选择'+kind);
    append('p',svg?'按轮廓和路径落笔，不填色。文字请先转路径。':'选择 PNG、JPEG 或 WebP。深色区域提取轮廓，或用平行线填充。');
    const choices=append('div','');choices.className='pair';
    const max=Math.min(width,height);
    const size=control(choices,'图形长边 · mm',Math.min(80,max));size.id='drawingSize';size.min=5;size.max=max;size.step=.1;
    const detail=control(choices,'细节',1,{0:'简洁',1:'标准',2:'精细'});detail.id='drawingDetail';
    const mode=svg?null:control(choices,'画法','outline',{outline:'描轮廓',hatch:'横向排线'});
    const threshold=svg?null:control(choices,'深浅阈值',150);
    if(!svg) {
      mode.id='drawingMode';threshold.id='drawingThreshold';threshold.min=1;threshold.max=254;threshold.step=1;threshold.type='range';
      threshold.parentNode.firstChild.nodeValue='深浅阈值 · '+threshold.value;
    }
    const hand=handControl(choices,'drawingHand');
    const proof=createInsertion(signal,()=>source,hand);
    const note=append('p','');note.id='drawingStatus';note.setAttribute('role','status');
    const add=append('button','插入当前页');add.id='drawingAdd';add.className='confirm';add.disabled=true;
    let original,source,ticket=0;
    signal.addEventListener('abort',()=>{ticket++;original=null;});
    function error(message) {
      note.setAttribute('role','alert');note.textContent=message;
    }
    function refresh() {
      if(threshold) threshold.parentNode.firstChild.nodeValue='深浅阈值 · '+threshold.value;
      if(!original) return;
      add.disabled=true;proof.clear();
      try {
        if(!size.checkValidity() || !size.value) throw Error(`长边范围为 5 至 ${max} mm。`);
        const level=+detail.value;
        const paths=svg?original:trace(original[level],+threshold.value,mode.value==='hatch');
        const strokes=fit(paths,+size.value,[.5,.2,.08][level]);
        if(strokes.length>512 || strokes.some(p=>p.length>500)) throw Error('笔画过密或过长，请调低细节或裁剪原图。');
        source='@'+kind+' '+strokes.map(p=>p.join(' ')).join(';');
        if(source.length>48000) throw Error('线条过多，请降低细节或拆图。');
        const {w,h}=bounds(strokes);
        note.setAttribute('role','status');
        note.textContent=`${+w.toFixed(2)} × ${+h.toFixed(2)} mm · ${strokes.length} 笔`;
        add.disabled=false;proof.refresh();
      } catch(e) {error(e.message);}
    }
    async function read(file) {
      const id=++ticket;
      original=null;add.disabled=true;proof.clear();
      name.textContent=file?.name||'未选择文件';
      note.textContent='';
      if(!file) return;
      note.setAttribute('role','status');note.textContent='正在提取线条…';
      try {
        if(svg?!/\.svg$/i.test(file.name):!/\.(png|jpg|jpeg|webp)$/i.test(file.name)) throw Error('文件类型不匹配。');
        if(file.size>(svg?512000:12000000)) throw Error(svg?'SVG 不能超过 500 KiB。':'图片不能超过 12 MB。');
        const data=svg?vector(await file.text()):await raster(file);
        if(id!==ticket || !input.isConnected) return;
        original=data;refresh();
      } catch(e) {if(id===ticket) error(e instanceof DOMException?'无法读取图形，请检查文件。':e.message);}
    }
    input.onchange=()=>read(input.files[0]);
    choices.oninput=e=>{
      if(e.target!==hand) refresh();
      else if(!add.disabled) proof.refresh();
    };
    add.onclick=proof.insert;
    if(file) return read(file);
  }
  return {open};
})();
