'use strict';
// The capture, drawing frame and provisional DOM geometry share one lifetime.
function createGestures(surface,{choose,position,commit,add,centered,inline}) {
  const layer=document.getElementById('layer');
  let gesture,tool;
  const {snap,round,clamp}=PaperMath;
  function pick(kind) {
    cancel();tool=kind;
    for(const el of document.querySelectorAll('[data-tool]')) pressed(el.id,kind===el.dataset.tool);
    pressed('pointer',!kind);$('layer').classList.toggle('drawing',!!kind);
    $('hint').textContent=kind?`在纸上拖出${kind==='填空'?'文本框':kind} · Esc 退出`:'点选或框选 · Shift 多选 · Alt 切换重叠对象';
  }
  function coords(e) {
    const {width,height}=Workspace.paperSize(),r=$('paper').getBoundingClientRect();
    return [(e.clientX-r.left)*width/r.width,(e.clientY-r.top)*height/r.height];
  }
  function down(e) {
    if(!e.isPrimary || gesture || e.button!==0 || $('panel').open) return;
    const [x,y]=coords(e),item=!tool && surface.hit(e,x,y);
    const toggle=e.shiftKey || e.ctrlKey || e.metaKey;
    if(!item && !tool && e.pointerType==='touch') {
      choose([]);return; // Native one-finger scrolling on blank paper.
    }
    e.preventDefault();layer.focus({preventScroll:true});
    if(item && toggle && !e.target.dataset.edge) {
      choose(surface.has(item)?surface.members.filter(m=>m.id!==item.id):[...surface.members,item]);
      return;
    }
    if(item && !surface.has(item)) choose([item]);
    if(!item && !toggle) choose([]);
    const group=surface.members;
    layer.setPointerCapture(e.pointerId);
    gesture={item,tool,group,box:item?surface.bounds():null,x,y,resize:e.target.dataset.edge,trace:[],
      start:[e.clientX,e.clientY],pointer:e.pointerId,marquee:!item && !tool};
  }
  function draft(g) {
    const {width,height}=Workspace.paperSize(),ctx=g.pen,scale=ctx.canvas.width/width;
    const sy=ctx.canvas.height/height,coverage=Repaint.grid(ctx.canvas);
    // Only the old footprint contains ink. The new path paints its own
    // footprint; track actual transformed vertices including handwriting.
    let a,b;
    function moveTo(x,y) {a=x;b=y;ctx.moveTo(x,y);}
    function lineTo(x,y) {
      coverage.add(null,a*scale,b*sy,x*scale,y*sy,5);
      ctx.lineTo(x,y);a=x;b=y;
    }
    ctx.setTransform(scale,0,0,sy,0,0);
    ctx.lineWidth=.48;ctx.strokeStyle='#2563ce';ctx.lineCap=ctx.lineJoin='round';ctx.beginPath();
    if(g.marquee) {
      const {x,y,w,h}=g.box;
      coverage.add(null,x*scale,y*sy,(x+w)*scale,(y+h)*sy,5);
      ctx.rect(x,y,w,h);
    } else if(!g.item) {
      const [x,y]=g.trace[0], [u,v]=g.trace.at(-1);
      if(tool==='手绘' || tool==='线') {
        moveTo(x,y);
        for(let i=1;i<g.trace.length;i++) lineTo(...g.trace[i]);
      } else if(tool==='圆') {
        const r=g.radius;
        coverage.add(null,(x-r)*scale,(y-r)*sy,(x+r)*scale,(y+r)*sy,5);
        ctx.arc(x,y,r,0,2*Math.PI);
      } else {
        moveTo(x,y);lineTo(u,y);lineTo(u,v);lineTo(x,v);lineTo(x,y);ctx.closePath();
      }
    } else for(const [m,box] of g.boxes) surface.path({moveTo,lineTo},m,box);
    ctx.save();ctx.resetTransform();
    for(const rect of g.previous||[]) ctx.clearRect(...rect);
    ctx.restore();
    g.previous=coverage.regions(coverage.buckets);
    if(g.marquee) {ctx.fillStyle='#2563ce18';ctx.fill();}
    ctx.stroke();
  }
  function move(e) {
    const [x,y]=coords(e),g=gesture;
    $('coords').textContent=`X ${x.toFixed(1)}   Y ${y.toFixed(1)} mm`;
    if(!g || g.pointer!==e.pointerId) return;
    if(!g.pen) {
      if(Math.hypot(e.clientX-g.start[0],e.clientY-g.start[1])<3) return;
      const ghost=append('canvas','',$('paper'));ghost.id='ghost';
      ghost.width=canvas.width;ghost.height=canvas.height;g.pen=ghost.getContext('2d');
      if(g.item) $('sheet').classList.add('muted');
    }
    const {width,height}=Workspace.paperSize();
    if(g.marquee) {
      g.box={x:Math.min(x,g.x),y:Math.min(y,g.y),w:Math.abs(x-g.x),h:Math.abs(y-g.y)};
    } else if(g.item) {
      const b=surface.bounds(g.group);
      const point=n=>e.altKey?round(n):snap(n);
      const box=g.box={...b};
      if(g.resize==='turn') {
        const turned=Rotation.drag(b,g,x,y,e.altKey);
        if(!turned) $('coords').textContent='旋转超出纸面';
        Object.assign(box,turned||g.lastTurn||b);
        if(turned) {g.lastTurn=turned;$('coords').textContent=box.angle+'°';}
      } else if(g.resize && b.angle) {
        Object.assign(box,Rotation.scale(g.group[0],b,g.resize,x-g.x,y-g.y,centered(g.item,'x'),centered(g.item,'y')));
      } else if(g.resize) {
        const left=g.resize.includes('w'),top=g.resize.includes('n');
        // A centred axis grows symmetrically until either edge meets the sheet.
        const cx=centered(g.item,'x'),cy=centered(g.item,'y');
        const maxW=Math.min(20*g.item.base.w,cx ? b.w+2*Math.min(b.x,width-b.x-b.w) : left ? b.x+b.w : width-b.x);
        const maxH=Math.min(20*g.item.base.h,cy ? b.h+2*Math.min(b.y,height-b.y-b.h) : top ? b.y+b.h : height-b.y);
        const minW=Math.max(.1,.05*g.item.base.w),minH=Math.max(.1,.05*g.item.base.h);
        const dw=(x-g.x)*(left?-1:1)*(cx?2:1),dh=(y-g.y)*(top?-1:1)*(cy?2:1);
        if(g.item.kind==='圆') {
          box.w=box.h=clamp(point(b.w+(Math.abs(dw)>Math.abs(dh)?dw:dh)),minW,Math.min(maxW,maxH));
        } else {
          if(/[ew]/.test(g.resize)) box.w=clamp(point(b.w+dw),minW,maxW);
          if(/[ns]/.test(g.resize)) box.h=clamp(point(b.h+dh),minH,maxH);
        }
        box.local={w:box.w,h:box.h};
        if(cx) box.x=b.x+(b.w-box.w)/2;
        else if(left) box.x=b.x+b.w-box.w;
        if(cy) box.y=b.y+(b.h-box.h)/2;
        else if(top) box.y=b.y+b.h-box.h;
      } else {
        if(x!==g.x) box.x=clamp(point(b.x+x-g.x),0,width-b.w);
        if(y!==g.y) box.y=clamp(point(b.y+y-g.y),0,height-b.h);
      }
      g.boxes=g.group.map(m=>[m,g.resize?box:{...m.box,x:m.box.x+(box.x-b.x),y:m.box.y+(box.y-b.y)}]);
      for(const [m,b] of g.boxes) surface.setBox(surface.node(m),b);
      position(box);
    } else {
      const point=(x,y)=>[clamp(snap(x),0,width),clamp(snap(y),0,height)];
      const a=point(g.x,g.y),b=point(x,y);
      if(tool==='手绘') {
        if(!g.trace.length) g.trace.push(a);
        const [u,v]=g.trace.at(-1);
        if(g.trace.length<500 && Math.hypot(u-b[0],v-b[1])>.45) g.trace.push(b);
      } else g.trace=[a,b];
      g.radius=round(Math.min(Math.hypot(a[0]-b[0],a[1]-b[1]),a[0],a[1],width-a[0],height-a[1]));
    }
    if(!g.frame) g.frame=requestAnimationFrame(()=>{g.frame=0;if(g===gesture) draft(g);});
  }
  function finish(e) {
    const g=gesture;
    if(!g || (e && e.pointerId!==g.pointer)) return;
    if(e) move(e);
    gesture=null;
    if(g.onFinish) queueMicrotask(g.onFinish);
    if(layer.hasPointerCapture(g.pointer)) layer.releasePointerCapture(g.pointer);
    if(!g.pen) {
      if(e && g.item && g.group.length>1) choose([g.item]);
      return;
    }
    cancelAnimationFrame(g.frame);g.pen.canvas.remove();$('sheet').classList.remove('muted');
    if(!e) {
      if(g.item) {
        for(const m of g.group) surface.setBox(surface.node(m),m.box);
        position(surface.bounds(g.group));
      }
    } else if(g.marquee) choose([...g.group,...surface.enclosed(g.box).filter(m=>!surface.has(m))]);
    else if(!g.item) add(g);
    else commit(g.boxes,g.resize);
  }
  function cancel(e) {
    if(!e || e.pointerId==null || e.pointerId===gesture?.pointer) finish();
  }
  layer.onpointerdown=down;layer.onpointermove=move;layer.onpointerup=finish;
  layer.onpointercancel=layer.onlostpointercapture=cancel;
  layer.onpointerleave=()=>{$('coords').textContent='';};
  layer.ondblclick=e=>{if(!tool && !gesture && !e.altKey && !e.ctrlKey && !e.shiftKey && !e.metaKey && surface.single && !e.target.closest('.resize')) inline();};
  window.addEventListener('blur',cancel);
  document.addEventListener('visibilitychange',()=>{if(document.hidden) cancel();});
  function after(fn) {
    if(gesture) gesture.onFinish=fn;
    else fn();
  }
  return {pick,cancel,after,get busy(){return !!gesture;},get drawing(){return !!tool;}};
}
