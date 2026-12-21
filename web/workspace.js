'use strict';
// View state is intentionally excluded from files, controller packets and proofs.
const Workspace = (()=>{
  const paths={
    files:'M3 6h7l2 3h9v10H3z M3 10h18', undo:'M9 5 4 10l5 5M4 10h10a6 6 0 0 1 6 6v2',redo:'m15 5 5 5-5 5m5-5H10a6 6 0 0 0-6 6v2',
    queue:'M9 6h12M9 12h12M9 18h12M3 6h1M3 12h1M3 18h1',examples:'M3 3h7v8H3zM14 3h7v5h-7zM3 15h7v6H3zM14 12h7v9h-7z',
    openText:'M3 8V5h18v3M12 5v14M8 19h8',paperSetup:'M5 2h10l4 4v16H5z M8 10h8M8 14h8M8 18h5',insert:'M4 4h16v16H4z M7 12h10M12 7v10',locate:'M3 9V4h5M16 4h5v5M3 15v5h5M16 20h5v-5M7 12h10M12 7v10',
    tableTool:'M3 4h18v16H3zM3 9h18M3 14h18M9 9v11M15 9v11',chartTool:'M3 3v18h18M7 17v-6h3v6zM14 17V5h3v12z',
    imageTool:'M3 4h18v16H3zM3 17l5-5 4 4 5-6 4 5M10 9a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0',svgTool:'M4 18Q6 6 18 6M3 16h4v4H3zM17 4h4v4h-4zM5 16V6h12M3 4h4v4H3z',
    pointer:'M5 3l15 10-7 1-4 7z',textbox:'M3 7V4h3M18 4h3v3M3 17v3h3M18 20h3v-3M8 9h8M12 9v7',lineTool:'M4 20 20 4',rectTool:'M3 5h18v14H3z',circleTool:'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0',drawTool:'M3 19c3 0 2-5 7-4L20 5l-2-2L8 13c0 5-5 3-5 6ZM12 20h9',
    leftToggle:'M3 4h18v16H3zM9 4v16',rightToggle:'M3 4h18v16H3zM15 4v16'
  };
  const paperSize=()=>docSpec || {width:297,height:210};
  function ruler(id,mm,pixels,vertical) {
    const bar=$(id), ratio=devicePixelRatio, length=Math.round(pixels*ratio), thick=24*ratio;
    bar.width=vertical?thick:length; bar.height=vertical?length:thick;
    const pen=bar.getContext('2d');
    pen.scale(ratio,ratio);
    if(vertical) {pen.translate(24,0);pen.rotate(Math.PI/2);}
    pen.font='14px Segoe UI, sans-serif';pen.fillStyle='#344660';pen.textAlign='center';
    const step=pixels/mm<.8 ? 100 : pixels/mm<1.9 ? 50 : pixels/mm<3.7 ? 20 : 10;
    for(let n=0;n<=mm;n+=step/10) {
      const x=Math.floor(n*pixels/mm);
      pen.fillRect(x,vertical?0:24-(n%step===0?8:4),.8,n%step===0?8:4);
      if(n%step===0 && x<pixels-12) pen.fillText(n,Math.max(5,x),vertical?21:13);
    }
  }
  function layout() {
    const {width,height}=paperSize(),desk=$('desk');
    const fit=Math.min((desk.clientWidth-62)/width,(desk.clientHeight-90)/height);
    const w=Math.max(.25,fit)*width*Number($('magnify').value)/100;
    if(Math.abs($('paper').getBoundingClientRect().width-w)>.1) Editor.cancel();
    $('paper').style.width=w+'px';
    if(enabled('rulers')) {
      ruler('horizontal',width,w,false);ruler('vertical',height,w*height/width,true);
    }
  }
  function zoom(value) {
    const desk=$('desk'),paper=$('paper'),r=paper.getBoundingClientRect(),d=desk.getBoundingClientRect();
    const x=(d.left+d.width/2-r.left)/r.width,y=(d.top+d.height/2-r.top)/r.height;
    $('magnify').value=value;
    $('percent').textContent=$('magnify').value+'%';
    pressed('zoom',value!==100); $('zoom').textContent=value===100?'放大':'适合窗口';
    layout();
    const after=paper.getBoundingClientRect();
    desk.scrollBy(after.left+x*after.width-d.left-d.width/2, after.top+y*after.height-d.top-d.height/2);
  }
  function clampFloat(x,y,panel=$('float')) {
    panel.style.left=Math.max(6,Math.min(innerWidth-panel.offsetWidth-6,x))+'px';
    panel.style.top=Math.max(6,Math.min(innerHeight-panel.offsetHeight-6,y))+'px';
  }
  function popup(title,rect) {
    const panel=$('float');
    panel.hidden=false; $('floatTitle').textContent=title;
    $('problem').textContent='';panel.querySelector('.scroll').scrollTop=0;
    const p=$('paper').getBoundingClientRect(),r=rect||p;
    const right=innerWidth-r.right,left=r.left,w=panel.offsetWidth;
    const top=$('ribbon').getBoundingClientRect().bottom+8;
    if(!rect && innerWidth>=720) return clampFloat(innerWidth-w-14,top);
    if(innerWidth<720 || (right<w+26 && left<w+26)) {
      const below=innerHeight-r.bottom>r.top || !rect;
      clampFloat((innerWidth-w)/2,below?r.bottom+16:r.top-panel.offsetHeight-16);
    } else clampFloat(right>=w+26?r.right+20:left-w-20,Math.max(top,r.top-46));
  }
  function avoid(rect) {
    if(!rect || $('float').hidden) return;
    const r=$('float').getBoundingClientRect();
    if(r.left<rect.right+14 && r.right>rect.left-14 && r.top<rect.bottom+14 && r.bottom>rect.top-14)
      popup($('floatTitle').textContent,rect);
  }
  function setup() {
    for(const [id,d] of Object.entries(paths)) {
      const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
      svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('aria-hidden','true');
      const path=document.createElementNS(svg.namespaceURI,'path');path.setAttribute('d',d);
      svg.append(path);$(id).prepend(svg);
    }
    const compact=matchMedia('(max-width: 970px)');
    function side(key,visible) {
      if(compact.matches && visible) side(key==='left'?'right':'left',false);
      $(key+'Side').hidden=!visible; pressed(key+'Toggle',visible);
    }
    compact.onchange=()=>{for(const key of ['left','right']) side(key,!compact.matches);};
    compact.onchange();
    for(const key of ['left','right']) {
      $(key+'Toggle').onclick=()=>side(key,!enabled(key+'Toggle'));
      $('hide'+key[0].toUpperCase()+key.slice(1)).onclick=()=>side(key,false);
    }
    document.addEventListener('pointerdown',e=>{
      if(Player.editing && compact.matches && !e.target.closest('aside,footer')) {
        side('left',false);side('right',false);
      }
    });
    $('rulers').onclick=()=>{
      pressed('rulers',!enabled('rulers'));
      $('horizontal').hidden=$('vertical').hidden=!enabled('rulers');layout();
    };
    $('grid').onclick=()=>{pressed('grid',!enabled('grid'));renderGuides(current);};
    $('magnify').oninput=e=>zoom(+e.target.value);
    $('percent').onclick=()=>zoom(100);
    $('plus').onclick=()=>zoom(+$('magnify').value+25);
    $('minus').onclick=()=>zoom(+$('magnify').value-25);
    $('zoom').onclick=()=>zoom(enabled('zoom')?100:175);
    $('desk').addEventListener('wheel',e=>{
      if(!e.ctrlKey) return;
      e.preventDefault();zoom(+$('magnify').value-10*Math.sign(e.deltaY));
    },{passive:false});
    new ResizeObserver(()=>requestAnimationFrame(layout)).observe($('desk'));
    draggable($('float'),$('grip'));
    draggable($('panel'),$('heading').parentNode);
    document.addEventListener('pointerdown',event=>{
      const panel=$('panel');
      if(panel.open && !panel.matches(':modal') && !panel.contains(event.target) && !event.target.closest('aside'))
        closePanel();
    },true);
  }
  function draggable(panel,grip) {
    let shift;
    grip.onpointerdown=e=>{
      if(e.target.closest('button') || e.button!==0 || panel.matches(':modal')) return;
      shift=[e.clientX-panel.offsetLeft,e.clientY-panel.offsetTop];grip.setPointerCapture(e.pointerId);
    };
    grip.onpointermove=e=>{
      if(grip.hasPointerCapture(e.pointerId)) clampFloat(e.clientX-shift[0],e.clientY-shift[1],panel);
    };
    const fit=()=>{
      if(panel.offsetWidth && !panel.matches(':modal')) clampFloat(panel.offsetLeft,panel.offsetTop,panel);
    };
    new ResizeObserver(()=>requestAnimationFrame(fit)).observe(panel);
    window.addEventListener('resize',fit);
  }
  return {paperSize,popup,avoid,setup,layout,zoom};
})();
