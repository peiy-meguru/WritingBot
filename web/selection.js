'use strict';
// A surface owns exactly one layer of hit targets. A selection can outlive a
// repaint, but not a page change or the removal of any of its members.
function createSelection(layer) {
  const nodes=new Map(),index=new Map(),ids=new Set();
  let items=[], members=[], points, upright, pages;
  const node=item=>nodes.get(item.id);
  const has=item=>ids.has(item.id);
  const copy=item=>({...item,box:{...item.box}});
  function setBox(el,box) {
    const {width,height}=Workspace.paperSize();
    Object.assign(el.style,{left:100*box.x/width+'%',top:100*box.y/height+'%',
      width:100*box.w/width+'%',height:100*box.h/height+'%'});
  }
  function bounds(group=members) {
    if(group.length===1) return {...group[0].box};
    const boxes=group.map(m=>m.box);
    const x=Math.min(...boxes.map(b=>b.x)),y=Math.min(...boxes.map(b=>b.y));
    return {x,y,w:Math.max(...boxes.map(b=>b.x+b.w))-x,h:Math.max(...boxes.map(b=>b.y+b.h))-y};
  }
  function mark(item) {
    const el=node(item);
    el.classList.add('selected');el.setAttribute('aria-pressed','true');
    if(members.length!==1) return;
    const {width,height}=el.getBoundingClientRect();
    const horizontal=!item.box.h,vertical=!item.box.w;
    const corners=horizontal?['e','w']:vertical?['s','n']:['se','nw','sw','ne'];
    if(!horizontal && !vertical && !item.box.angle && item.kind!=='圆') {
      if(width>=60 && height>=30) corners.push('s','n');
      if(height>=60 && width>=30) corners.push('e','w');
    }
    for(const edge of corners) {
      const h=append('span','',el);h.className='resize';h.title='拖动调整大小';h.dataset.edge=edge;
      h.style.left=edge.includes('w')?'0':edge.includes('e')?'100%':'50%';
      h.style.top=edge.includes('n')?'0':edge.includes('s')?'100%':'50%';
      h.style.cursor=edge+'-resize';
    }
    const turn=append('span','↻',el);turn.className='resize turn';turn.dataset.edge='turn';
    turn.title='拖动旋转 · 按住 Alt 自由旋转';
    if(el.getBoundingClientRect().top-layer.getBoundingClientRect().top<42) turn.classList.add('below');
  }
  function select(next) {
    for(const item of members) {
      const el=node(item);
      if(!el) continue;
      el.classList.remove('selected');el.setAttribute('aria-pressed','false');el.replaceChildren();
    }
    members=next.filter(m=>node(m)).map(copy);
    ids.clear();
    for(const m of members) {ids.add(m.id);mark(m);}
  }
  function clear() {
    if(layer.contains(document.activeElement) && document.activeElement!==layer) layer.focus({preventScroll:true});
    nodes.clear();index.clear();items=[];points=null;layer.replaceChildren();
  }
  function mount(job) {
    clear();points=job.points;upright=!!job.sheet;pages=job.pages;
    items=job.items.map(item=>{
      const box={...item.box,angle:item.angle,local:item.local};
      return {...item,box,inkBox:box};
    });
    for(const item of items) {
      index.set(item.id,item);
      const el=append('button','',layer);el.className='item';el.dataset.id=item.id;
      el.setAttribute('aria-label',item.kind+' '+(item.start||item.id));
      el.setAttribute('aria-pressed','false');setBox(el,item.box);nodes.set(item.id,el);
    }
  }
  // Keep the hit geometry in sync between consecutive edits. Ink still
  // references the immutable points and original box of the last preview.
  function place(item,box) {
    item.box=box;
    if(!index.has(item.id)) return;
    index.get(item.id).box=box;setBox(node(item),box);
  }
  function path(ctx,item,box=item.box) {
    const base=item.inkBox,sx=base.w?box.w/base.w:1,sy=base.h?box.h/base.h:1;
    const transform=base.angle || box.angle ? Rotation.delta(base,box) : null;
    for(const [a,b] of item.spans) for(let i=a;i<b;i++) {
      const [x,y,p]=points[i];
      const py=upright?y:210-y;
      const [u,v]=transform?transform(x,py):[box.x+(x-base.x)*sx,box.y+(py-base.y)*sy];
      if(p) ctx.lineTo(u,v);else ctx.moveTo(u,v);
    }
  }
  // DOM z-index changes when an object is selected. Keep the cycle in document
  // order, and prefer actual ink over a covering shape's empty interior.
  const probe=document.createElement('canvas').getContext('2d');
  function hit(e,x,y) {
    const edge=e.target.closest('.resize');
    if(edge) return members[0];
    const margin=(e.pointerType==='touch'?8:3)*Workspace.paperSize().width/layer.clientWidth;
    const stack=items.filter(({box:b})=>{
      if(x<b.x-margin || x>b.x+b.w+margin || y<b.y-margin || y>b.y+b.h+margin) return false;
      if(!b.angle) return true;
      const a=b.angle*Math.PI/180,co=Math.cos(a),si=Math.sin(a);
      const u=x-b.x-b.w/2,v=y-b.y-b.h/2;
      return Math.abs(co*u+si*v)<=b.local.w/2+margin && Math.abs(co*v-si*u)<=b.local.h/2+margin;
    });
    if(stack.length<2) return stack[0];
    if(e.altKey) return stack[(stack.findIndex(has)+1)%stack.length];
    probe.lineWidth=2*margin;probe.lineCap='round';
    for(const it of stack.reverse()) {
      probe.beginPath();path(probe,it);
      if(probe.isPointInStroke(x,y)) return it;
    }
    return stack.reduce((a,b)=>a.box.w*a.box.h<=b.box.w*b.box.h?a:b);
  }
  function enclosed(rect) {
    return items.filter(({box:b})=>b.x>=rect.x && b.y>=rect.y && b.x+b.w<=rect.x+rect.w && b.y+b.h<=rect.y+rect.h);
  }
  return {node,has,mount,clear,select,hit,path,place,setBox,bounds,enclosed,
    get pages(){return pages;},get all(){return items;},get members(){return members;},get single(){return members.length===1?members[0]:null;}};
}
