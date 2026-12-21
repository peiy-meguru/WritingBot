import assert from 'node:assert/strict';
import {studio} from './studio.mjs';

await studio(async ({startWriting,navigate,viewport,evaluate,until,screenshot,errors})=>{
  await navigate(1440,900);
  const click=id=>evaluate(`$('${id}').click()`);
  const set=(id,value)=>evaluate(`$('${id}').value=${JSON.stringify(value)};$('${id}').dispatchEvent(new Event('input',{bubbles:true}))`);
  async function checkReadability() {
    const failures=await evaluate(`(()=>{
      function lum(rgb) {
        const [r,g,b]=rgb.match(/[0-9.]+/g).slice(0,3).map(n=>n/255)
          .map(x=>x<=.04045?x/12.92:((x+.055)/1.055)**2.4);
        return .2126*r+.7152*g+.0722*b;
      }
      const bad=[];
      for(const el of document.querySelectorAll('body *:not(svg)')) {
        if(!el.offsetWidth || !el.offsetHeight || !([...el.childNodes].some(n=>n.nodeType===3 && n.data.trim()) ||
            el.matches('input,textarea,select'))) continue;
        const style=getComputedStyle(el);
        let parent=el;
        while(parent.parentElement && getComputedStyle(parent).backgroundColor==='rgba(0, 0, 0, 0)') parent=parent.parentElement;
        const fg=lum(style.color),bg=lum(getComputedStyle(parent).backgroundColor);
        const ratio=(Math.max(fg,bg)+.05)/(Math.min(fg,bg)+.05);
        if(parseFloat(style.fontSize)<14 || ratio<4.5) bad.push([el.id||el.tagName,style.fontSize,ratio]);
      }
      return bad;
    })()`);
    assert.deepEqual(failures,[]);
  }
  await checkReadability();
  async function inserted(kind) {
    await until(`!$('panel').open || !!$('contents').querySelector('[role=alert]')`,4000);
    assert.equal(await evaluate(`$('panel').open`),false,await evaluate(`$('contents').innerText`));
    assert.equal(await evaluate(`current.items.at(-1).kind`),kind);
    const {x,y,w,h}=await evaluate('current.items.at(-1).box');
    const {width,height}=await evaluate('Workspace.paperSize()');
    assert.ok(Math.abs(x+w/2-width/2)<.01 && Math.abs(y+h/2-height/2)<.01);
  }
  async function move(x,y) {
    for(const [k,v] of Object.entries({x,y})) {
      await set('geo'+k,v);
      await until(`current?.items.at(-1).box.${k}===${v}`,3000);
    }
    await click('dismiss');
  }
  async function checkLifts(n) {
    const pen=await evaluate('current.items.at(-1).spans.map(([start])=>current.points[start][2])');
    assert.deepEqual(pen,Array(n).fill(0));
  }
  // Sample the image visible in the browser, not a second copy of the
  // expected file from the API. Hold the samples across insertion and reset.
  await evaluate(`window.pixels=(image,x=0,y=0,w=image.naturalWidth??image.width,h=image.naturalHeight??image.height)=>{
    const c=new OffscreenCanvas(w,h).getContext('2d');
    c.drawImage(image,-x,-y);
    return new Uint32Array(c.getImageData(0,0,w,h).data.buffer);
  }`);
  async function staged(kind,shot) {
    await until(`!$('drawingPreview').hidden || $('insertStatus').getAttribute('role')==='alert'`,60000);
    assert.ok(await evaluate(`$('drawingPreview').offsetWidth>0`),await evaluate(`$('insertStatus').innerText`));
    await evaluate(`{
      const img=$('drawingPreview').querySelector('img'),rect=img.getBoundingClientRect();
      const view=img.parentNode.getBoundingClientRect(),scale=img.naturalWidth/rect.width;
      const [x,y,w,h]=[view.x-rect.x,view.y-rect.y,view.width,view.height].map(n=>Math.round(n*scale));
      window.region={x,y,w,h,samples:pixels(img,x,y,w,h)};void 0;
    }`);
    assert.ok(await evaluate('region.samples.some(v=>v===0xff000000)'));
    if(shot) await screenshot(shot);
    await click('inspectInk');
    assert.ok(await evaluate(`(()=>{
      const img=$('drawingPreview').querySelector('img'),rect=img.getBoundingClientRect();
      return rect.width===img.naturalWidth && rect.height===img.naturalHeight;
    })()`),kind+' native zoom');
    await click('inspectInk');
    await evaluate(`$('contents').lastElementChild.click()`);
    await inserted(kind);
    assert.equal(await evaluate(`$('sheet').dataset.side`),'preview');
    assert.ok(await evaluate(`(()=>{
      const {x,y,w,h,samples}=region,box=current.items.at(-1).box;
      if(x>10*box.x || y>10*box.y || x+w<10*(box.x+box.w) || y+h<10*(box.y+box.h)) return false;
      return pixels(canvas,x,y,w,h).every((v,i)=>v===samples[i]);
    })()`),kind+' dialog differs from the inserted proof');
  }
  async function writeAndCompare(label) {
    await until(`$('sheet').dataset.side==='preview'`,60000);
    await evaluate(`window.seen=pixels(canvas);void 0`);
    await click('write');await startWriting();
    await until(`$('sheet').dataset.side==='writing' || ['failed','rejected'].includes(current?.state.status)`,90000);
    assert.equal(await evaluate('current.state.comparison?.verified'),true,label);
    const diff=await evaluate(`(async()=>{
      const file=await fetch($('save').href),png=await createImageBitmap(await file.blob());
      const result=pixels(canvas),saved=pixels(png,0,0,png.width,png.height);
      const sheet=new Uint32Array(ctx.getImageData(0,0,canvas.width,canvas.height).data.buffer);
      if(!canvas.offsetWidth || getComputedStyle(canvas).opacity!=='1' || '/api/'+shown!==$('save').pathname || png.width!==canvas.width || png.height!==canvas.height ||
        seen.length!==result.length || saved.length!==seen.length) return null;
      png.close();
      let changed=0;
      for(let i=0;i<seen.length;i++) if(seen[i]!==result[i] || seen[i]!==saved[i] || seen[i]!==sheet[i]) changed++;
      return {pixels:seen.length,changed};
    })()`);
    assert.deepEqual(diff,{pixels:6237000,changed:0},label);
    console.log(label,diff);
  }
  await click('tableTool');
  const action=name=>evaluate(`$('contents').querySelector('[data-action="${name}"]').click()`);
  await action('text');await set('blockData','甲,乙,丙\n2,4');await action('cells');
  assert.equal(await evaluate(`$('blockData').hidden`),false);
  await set('blockData','甲,乙,丙\n2,4,6');await action('cells');
  await action('merge');
  await evaluate(`$('contents').querySelector('[data-r="0"][data-c="1"]').dispatchEvent(new PointerEvent('pointerdown',{bubbles:true}))`);
  assert.equal(await evaluate(`$('contents').querySelector('.matrix td').colSpan`),2);
  await action('text');
  assert.equal(await evaluate(`$('blockData').value`),'@并1x2:甲\t乙\t丙\n2\t4\t6');
  await action('cells');await action('merge');
  assert.equal(await evaluate(`$('contents').querySelector('[data-r="0"][data-c="1"]').value`),'乙');
  await evaluate(`document.activeElement.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight',shiftKey:true,bubbles:true}))`);
  await action('merge');
  assert.equal(await evaluate(`$('contents').querySelector('.matrix input').value`),'甲 乙');
  await checkReadability();
  await set('blockHand',1);
  await staged('表格');
  assert.equal(await evaluate(`$('properties').querySelector('.matrix td').colSpan`),2);
  await move(0,0);
  await click('chartTool');
  await until(`!$('drawingPreview').hidden`,60000);
  await set('blockData','甲,无效');
  assert.ok(await evaluate(`$('drawingPreview').hidden`));
  await until(`$('insertStatus').getAttribute('role')==='alert'`);
  await set('blockData','甲,2\n乙,3');
  for(const kind of ['折线','柱图']) {
    await evaluate(`$('blockType').value='${kind}';$('blockType').dispatchEvent(new Event('change'))`);
    assert.equal(await evaluate(`$('blockData').value`),'甲,2\n乙,3');
  }
  await staged('柱图','chart-import');await move(12,135);
  await click('svgTool');
  const svg=xml=>evaluate(`(()=>{
    const data=new DataTransfer();
    data.items.add(new File([${JSON.stringify(xml)}],'art.svg',{type:'image/svg+xml'}));
    $('drawingFile').files=data.files;$('drawingFile').dispatchEvent(new Event('change'));
  })()`);
  await svg('<svg><text>标题</text></svg>');
  await until(`$('drawingStatus').getAttribute('role')==='alert'`);
  assert.equal(await evaluate(`$('drawingAdd').disabled`),true);
  await svg('<svg xmlns="http://www.w3.org/2000/svg"><g transform="translate(8 5) scale(2 1)"><path d="M0 0 L10 0 m0,1e1-10 0"/><circle cx="5" cy="5" r="3"/></g></svg>');
  await until(`!$('drawingStatus').textContent.includes('正在')`);
  assert.equal(await evaluate(`$('drawingStatus').textContent`),'80 × 40 mm · 3 笔');
  await checkReadability();
  await set('drawingHand',3);
  await staged('SVG','svg-import');
  assert.equal(await evaluate(`$('itemHand').value`),'3');
  await checkLifts(3);await move(8,36);
  const openBitmap=()=>evaluate(`(async()=>{
    const c=document.createElement('canvas');c.width=c.height=100;
    const ctx=c.getContext('2d');ctx.fillRect(10,10,80,80);ctx.clearRect(30,30,40,40);
    const png=await new Promise(resolve=>c.toBlob(resolve));
    await openFile(new File([png],'square.png',{type:'image/png'}));
  })()`);
  await openBitmap();
  await set('drawingSize',46);
  assert.equal(await evaluate(`$('drawingStatus').textContent`),'46 × 46 mm · 2 笔');
  await set('drawingMode','hatch');
  assert.match(await evaluate(`$('drawingStatus').textContent`),/· \d{3} 笔/);
  await set('drawingMode','outline');
  await checkReadability();
  await set('drawingHand',2);
  await staged('图片','image-import');
  assert.equal(await evaluate(`$('itemHand').value`),'2');
  await checkLifts(2);await move(240,35);
  await until(`$('sheet').dataset.side==='preview'`,60000);
  await evaluate(`window.original=pixels(canvas);void 0`);
  const data=await evaluate(`JSON.stringify(snapshot())`);
  assert.doesNotMatch(data,/art\.svg|square\.png|<svg/);
  assert.deepEqual(await evaluate('current.items.filter(m=>m.hasRoutes).map(m=>snapshot().adjust[m.id]?.hand??0)'),[1,0,3,2]);
  const digest=await evaluate('current.digest');
  await evaluate(`openFile(new File([${JSON.stringify(data)}],'page.json'))`);
  await until(`current?.digest==='${digest}' && $('sheet').dataset.side==='preview'`,60000);
  assert.ok(await evaluate(`pixels(canvas).every((v,i)=>v===original[i])`));
  await writeAndCompare('Table + bar + SVG subpaths + PNG outline after move and reload');
  // The two horizontal SVG strokes have no right edge. Both simulator runs
  // could agree on the same erroneous conversion, so check the geometry too.
  assert.ok(await evaluate(`pixels(canvas,870,380,20,360).every(v=>v===0xffffffff)`),
    'relative moveto must lift the pen between horizontal strokes');
  await checkReadability();
  await screenshot('ribbon-proof');
  for(const [kind,text] of [['折线','甲,-3\n乙,2\n丙,1'],['曲线','0,0\n1,3\n4,1'],['流程','山\n水']]) {
    await evaluate(`fill({...catalog.defaults,text:'山',ruling:'blank'});edit()`);
    await click('chartTool');
    await evaluate(`$('blockType').value='${kind}';$('blockType').dispatchEvent(new Event('change',{bubbles:true}))`);
    await set('blockData',text);
    await set('blockHand',2);
    await staged(kind);await set('itemAngle',-12.5);
    await until('current?.items.at(-1).angle===-12.5');
    await writeAndCompare(kind+' · rotated portrait');
  }
  await evaluate(`fill({...defaults,text:'山'});edit()`);
  await openBitmap();
  await set('drawingSize',12);await set('drawingMode','hatch');
  await set('drawingHand',1);
  await staged('图片');await set('itemAngle',38);
  await until('current?.items.at(-1).angle===38');
  await writeAndCompare('rotated PNG hatching');
  await click('dismiss');
  for(const width of [1440,1280,1024,768,390,360,320]) {
    await viewport(width,820,width<=390);
    await evaluate(`new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve(true))))`);
    if(width===390) await checkReadability();
    const overflow=await evaluate(`[...document.querySelectorAll('header button,#ribbon button')].filter(b=>
      b.clientWidth && (b.scrollWidth>b.clientWidth+1 || parseFloat(getComputedStyle(b).fontSize)<14)).map(b=>b.id)`);
    assert.deepEqual(overflow,[],String(width));
    assert.equal(await evaluate(`document.documentElement.scrollWidth`),width,await evaluate(`JSON.stringify(
      [...document.querySelectorAll('body>*,header>*,footer>*')].filter(el=>el.getBoundingClientRect().right>innerWidth)
        .map(el=>[el.id||el.tagName,el.getBoundingClientRect().right]))`));
    if(width===390) await screenshot('mobile-ribbon');
  }
  assert.deepEqual(errors,[]);
  console.log('Ribbon table, chart, SVG, PNG, pen lifts, reload and physical proof OK');
});
