'use strict';
// Coordinate document, selection, interaction and preview lifetimes. Only a
// placement edit can safely reuse hit targets while the next proof is pending.
const Editor=(()=>{
  const model=createObjects(),layer=document.getElementById('layer');
  const surface=createSelection(layer);
  const {grid,round,clamp}=PaperMath;
  const history=createHistory((data,recipe)=>{
    fill(data);if(recipe) showRecipe(recipe.name,recipe.values);
    edit();
  });
  const inspector=createInspector(surface,{
    getSource:model.getSource,placement:model.placement,adjust,remove,
    updateSource(item,value) {model.updateSource(item,value);edit();},
    reset(item) {model.reset(item);reopen=item.id;edit();},
    invalid(text) {discard();message(text,'error');}
  });
  const gestures=createGestures(surface,{choose,commit,add,centered:model.centered,
    position:inspector.position,inline:inspector.inline});
  let reopen=null,optimistic=false;
  function choose(group,focus=false) {
    reopen=null;inspector.close();surface.select(group);
    if(group.length===1) inspector.inspect(surface.single,focus);
    else if(group.length>1) inspector.group();
  }
  function close() {
    gestures.pick(null);choose([]);
  }
  function load(data) {
    close();surface.clear();
    return model.load(data);
  }
  function writer() {
    close();
    $('writer').hidden=false;$('properties').hidden=true;
    Workspace.popup(activeRecipe?'模板内容':docSpec?'编辑全文':'编辑文字');
    if(!activeRecipe) $('text').focus();
  }
  function clear() {
    gestures.cancel();history.begin();
    if(!optimistic) surface.clear();
  }
  function editingEmpty() {
    const m=surface.single,field=document.activeElement;
    return m && ['练字','正文'].includes(m.kind) &&
      ['text','itemText','inlineText'].includes(field.id) && !field.value.trim();
  }
  function blank() {
    if((surface.members.length || reopen) && !editingEmpty()) close();
    history.commit(inputs());
  }
  function render(job) {
    history.commit(job.data,job.recipe);
    // A second drag may already own the layer when the first proof arrives.
    gestures.after(()=>{if(current===job) mount(job);});
  }
  function mount(job) {
    const prior=surface.members;
    surface.mount(job);
    if(reopen) {
      const it=surface.all.find(m=>m.id===reopen);
      choose(it?[it]:[],it?.kind==='填空');
    } else if(prior.length) {
      const index=new Map(surface.all.map(it=>[it.id,it]));
      const next=prior.map(m=>{
        const item=index.get(m.id);
        // A linked chart follows its data table, so changing the row count
        // shifts its source line. Keep the same inspector and caret alive.
        if(recipeGrid(m) && item?.kind!==m.kind)
          return surface.all.find(v=>v.kind===m.kind && recipeGrid(v));
        return item;
      });
      if(next.some(m=>!m)) {if(!editingEmpty()) choose([]);}
      else if(next.some((m,i)=>m.kind!==prior[i].kind || m.hasRoutes!==prior[i].hasRoutes)) choose(next);
      else {
        surface.select(next);
        const m=surface.single;
        if(m && $('itemText') && ['正文','标题','小标题'].includes(m.kind))
          m.end=m.start+$('itemText').value.split('\n').length-1;
        inspector.position(surface.bounds());
        if(m) Workspace.avoid(surface.node(m).getBoundingClientRect());
      }
    }
  }
  function remove() {
    if(!surface.members.length) return;
    const group=surface.members;
    close();model.remove(group,surface.pages,surface.all);edit();
  }
  function adjust(item,patch) {
    if(item && 'angle' in patch) {
      const box=Rotation.turn(item.box,patch.angle);
      if(!box) {
        message('旋转后超出纸面，请先缩小对象。','error');
        $('itemAngle').value=item.box.angle;return;
      }
      commit([[item,box]],'turn');return;
    }
    if(item) {model.setPlacement(item,patch);edit();return;}
    if('hand' in patch || 'thickness' in patch || 'lineStyle' in patch) {
      for(const m of surface.members) model.setPlacement(m,patch);
      edit();return;
    }
    const [axis]=Object.keys(patch),width=axis==='x'?'w':'h';
    const b=surface.bounds(),size=Workspace.paperSize()[axis==='x'?'width':'height'];
    const target=patch[axis]==='center'?(size-b[width])/2:patch[axis];
    commit(surface.members.map(m=>[m,{...m.box,[axis]:m.box[axis]+(target-b[axis])}]));
  }
  function commit(boxes,resize=false) {
    let changed=false;
    for(const [m,b] of boxes) {
      const patch={};
      if(resize==='turn' && m.box.angle!==b.angle) {patch.angle=b.angle||null;changed=true;}
      for(const k of 'xywh') {
        if(resize && 'xy'.includes(k) && model.centered(m,k)) continue;
        const from=m.box.local[k]??m.box[k],to=b.local[k]??b[k];
        if(Math.abs(from-to)>1e-8) {patch[k]=to;changed=true;}
      }
      model.setPlacement(m,patch);
    }
    if(!changed) return;
    for(const [m,b] of boxes) surface.place(m,b);
    inspector.position(surface.bounds());
    optimistic=true;
    try {edit();} finally {optimistic=false;}
  }
  async function prepare(source,style) {
    const data=inputs(),id='o'+(data.extras?.length||0);
    const {x,y}=model.offsets();
    (data.extras??=[]).push({page:docSpec?.page||1,source});
    (data.adjust??={})[id]={...style,centerX:x,centerY:y};
    if(new Blob([JSON.stringify({...data,recipe:activeRecipe?.()})]).size>65536)
      throw Error('文稿过大，请简化图形或另起一张。');
    const info=await api('preview',data);
    return {...info,data,recipe:activeRecipe?.(),ticket:0,dots:[],state:{status:'waiting'}};
  }
  function insert(source,job,image,style) {
    closePanel();close();discard(true);
    reopen=model.appendObject(source,{...style,x:'center',y:'center'});
    selectJob(job,image);
  }
  function add(g) {
    const o=model.offsets(),tool=g.tool;
    const path=g.trace;
    const [x,y]=path[0],[u,v]=path.at(-1),w=round(Math.abs(x-u)),h=round(Math.abs(y-v));
    let line;
    if(tool==='线'||tool==='手绘') {
      if(path.length<2 || (tool==='线' && w+h<.1)) return;
      line='@线 '+path.join(' ');
    } else if(tool==='圆') {
      if(g.radius<1) return;
      line=`@圆 ${x} ${y} ${g.radius}`;
    } else {
      const field=tool==='填空';
      if(w<(field?(docSpec?.cell||9)+2:.1) || h<(field?(docSpec?.size||8.5):.1)) {
        $('hint').textContent='区域太小，请拖出更大的框';return;
      }
      line=`@${tool} ${Math.min(x,u)} ${Math.min(y,v)} ${w} ${h}`+(field?' 字':'');
    }
    // Keep the source on the sheet even when calibration moves the origin.
    const patch={};
    if(o.x) patch.x=tool==='圆'?x-g.radius:Math.min(...path.map(p=>p[0]));
    if(o.y) patch.y=tool==='圆'?y-g.radius:Math.min(...path.map(p=>p[1]));
    reopen=model.appendObject(line,patch);gestures.pick(null);edit();
  }
  function key(e) {
    if(!Player.editing || e.isComposing || e.defaultPrevented) return;
    if($('panel').open) {
      if(e.key==='Escape' && !$('panel').matches(':modal')) closePanel();
      return;
    }
    if(e.key==='Escape') {
      if(gestures.busy) gestures.cancel();
      else if($('inlineText')) {$('inlineText').blur();layer.focus({preventScroll:true});}
      else close();
      return;
    }
    if(gestures.busy || e.target.closest?.('input,textarea,select,[contenteditable]')) return;
    const cmd=e.ctrlKey || e.metaKey, letter=e.key.toLowerCase();
    if(cmd) {
      if(letter==='a') {
        e.preventDefault();gestures.pick(null);layer.focus({preventScroll:true});choose(surface.all);
      } else if(letter==='z'||letter==='y') {
        e.preventDefault();history.travel(letter==='y'||e.shiftKey?1:-1);
      }
      return;
    }
    if(!surface.members.length || !surface.members.every(surface.node)) return;
    if(!layer.contains(e.target) && e.target!==document.body) return;
    if(e.key==='Delete' || e.key==='Backspace') {e.preventDefault();remove();return;}
    if(e.key==='Enter' && e.target===layer) {e.preventDefault();inspector.inline();return;}
    const step=e.shiftKey?1:grid();
    const dirs={ArrowLeft:['x',-step],ArrowRight:['x',step],ArrowDown:['y',step],ArrowUp:['y',-step]};
    if(!Object.hasOwn(dirs,e.key)) return;
    e.preventDefault();
    const [k,delta]=dirs[e.key],{width,height}=Workspace.paperSize(),b=surface.bounds();
    const value=clamp(b[k]+delta,0,k==='x'?width-b.w:height-b.h);
    if(value!==b[k]) adjust(null,{[k]:value});
  }
  function setup() {
    const machineKeys=['drag','power','wave','ppm'];
    for(const key of ['align','anchor']) form.elements[key].oninput=()=>{
      const x=(key==='align')===(form.elements.direction.value==='rows');
      const value=form.elements[key].value==='center'?'center':null;
      model.setPlacement({id:'1:1'},{[x?'x':'y']:value});
    };
    layer.onclick=e=>{
      if(e.detail || gestures.drawing) return;
      const item=surface.all.find(m=>m.id===e.target.dataset.id);
      if(item) choose([item],true);
    };
    document.addEventListener('keydown',key);
    $('dismiss').onclick=close;$('openText').onclick=writer;
    $('undo').onclick=()=>history.travel(-1);$('redo').onclick=()=>history.travel(1);
    $('pointer').onclick=()=>{gestures.pick(null);layer.focus({preventScroll:true});};
    for(const btn of document.querySelectorAll('[data-tool]')) btn.onclick=()=>{
      close();gestures.pick(btn.dataset.tool);
    };
    for(const id of ['offsetX','offsetY',...machineKeys]) $(id).oninput=()=>edit();
    $('zero').onclick=()=>{$('offsetX').value=$('offsetY').value=0;edit();};
    $('nominal').onclick=()=>{for(const id of machineKeys) $(id).value=$(id).defaultValue;edit();};
  }
  return {setup,load,values:model.values,calibration:model.calibration,clear,blank,render,close,writer,
    rebase:model.rebase,prepare,insert,cancel:gestures.cancel,stopTool:()=>gestures.pick(null)};
})();
