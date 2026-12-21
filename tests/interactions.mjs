import assert from 'node:assert/strict';
import {studio} from './studio.mjs';

await studio(async ({navigate,call,evaluate,until,screenshot,errors})=>{
  await navigate(1440,900);
  const click=id=>evaluate(`$('${id}').click()`);
  const selected=()=>evaluate(`[...document.querySelectorAll('#layer .selected')].map(el=>el.dataset.id)`);
  const press=async(key,modifiers=0)=>{
    for(const type of ['keyDown','keyUp']) await call('Input.dispatchKeyEvent',{type,key,modifiers});
  };
  const r=await evaluate(`$('paper').getBoundingClientRect().toJSON()`);
  const pointer=(type,x,y,modifiers=0)=>call('Input.dispatchMouseEvent',{
    type,x:r.x+x*r.width/297,y:r.y+y*r.height/210,button:'left',clickCount:1,modifiers});
  async function tap(x,y,modifiers=0) {
    await pointer('mousePressed',x,y,modifiers);await pointer('mouseReleased',x,y,modifiers);
  }
  async function drag(x,y,a,b) {
    await pointer('mousePressed',x,y);await pointer('mouseMoved',a,b);await pointer('mouseReleased',a,b);
  }
  const load=async data=>{
    await evaluate(`fill({...defaults,${data}});edit()`);
    await until('!!current');
  };
  await tap(10,10);
  assert.ok(await evaluate(`$('float').hidden`));
  await press('a',2);assert.equal((await selected()).length,1);
  await click('rectTool');await click('tableTool');await click('close');
  assert.ok(await evaluate(`enabled('pointer') && !enabled('rectTool')`));
  await load(`text:'',extras:['@框 15 15 25 16','@框 50 15 20 16','@框 85 15 25 16'].map(source=>({page:1,source})),adjust:{o2:{pressure:3}}`);
  await drag(10,10,78,40);
  assert.deepEqual(await selected(),['o0','o1']);
  await tap(95,20,8);assert.equal((await selected()).length,3);
  await tap(60,20,8);assert.deepEqual(await selected(),['o0','o2']);
  await tap(60,20);assert.deepEqual(await selected(),['o1']);
  await evaluate(`window.expired=$('geox')`);
  await press('a',2);assert.equal((await selected()).length,3);
  await evaluate(`expired.value=99;expired.dispatchEvent(new Event('input'))`);
  assert.ok(await evaluate(`current && !inputs().adjust.o1`));
  await pointer('mousePressed',25,20);await pointer('mouseMoved',38,32);
  await until(`!!$('ghost')`);
  await press('Escape');await pointer('mouseReleased',38,32);
  assert.ok(await evaluate(`!$('ghost') && !$('sheet').classList.contains('muted') && !$('layer').querySelector('.resize')`));
  assert.deepEqual(await evaluate(`current.items.map(m=>m.box.x)`),[15,50,85]);
  await drag(25,20,35,30);
  await until('current?.items[0].box.x===25');
  assert.deepEqual(await evaluate(`current.items.map(m=>m.box.y)`),[25,25,25]);
  await press('z',2);await until('current?.items[0].box.x===15');
  await press('y',2);await until('current?.items[0].box.x===25');
  await press('a',2);
  await evaluate(`for(let i=0;i<4;i++) $('layer').dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight',shiftKey:true,bubbles:true}))`);
  await until('current?.items[0].box.x===29');
  assert.deepEqual(await evaluate(`current.items.map(m=>m.box.x)`),[29,64,99]);
  await screenshot('group-selection');
  // While an earlier placement is waiting for its preview, start dragging
  // at a point covered only by the new box, then let that preview arrive.
  await evaluate(`window.original=api;window.waitForRelease=new Promise(r=>window.allow=r);
    api=async(path,data)=>{const result=await original(path,data);
      if(path==='preview') {window.ready=true;await waitForRelease;}return result;}`);
  await drag(38,31,43,31);await until('window.ready');
  await pointer('mousePressed',57,31);await pointer('mouseMoved',61,31);
  await evaluate('api=original;allow()');await until('current?.items[0].box.x===34');
  assert.ok(await evaluate(`!!$('ghost') && $('sheet').classList.contains('muted')`));
  await pointer('mouseReleased',61,31);await until('current?.items[0].box.x===38');
  assert.deepEqual(await evaluate(`current.items.map(m=>m.box.x)`),[38,73,108]);
  await press('z',2);await until('current?.items[0].box.x===34');
  await press('z',2);await until('current?.items[0].box.x===29');
  await press('a',2);
  await tap(108,30,8);await press('Delete');
  await until('current?.items.length===1');
  assert.deepEqual(await evaluate(`[current.items[0].id,current.items[0].box.x,inputs().adjust.o0.pressure]`),['o0',99,3]);
  await press('a',2);await press('Delete');
  assert.ok(await evaluate(`!current && !inputs().extras && !inputs().adjust`));
  await press('z',2);await until('current?.items.length===1');
  await press('y',2);assert.ok(await evaluate('!current && !inputs().extras'));
  await load(`text:'山高',extras:['@框 15 15 25 16','@框 15 15 25 16'].map(source=>({page:1,source}))`);
  await tap(23,20);assert.deepEqual(await selected(),['o1']);
  await tap(23,20,1);assert.deepEqual(await selected(),['o0']);
  await tap(23,20,1);assert.deepEqual(await selected(),['o1']);
  await evaluate(`$('geox').focus()`);await press('a',2);await press('Delete');
  assert.ok(await evaluate('inputs().extras.length===2'));
  await click('openText');await press('a',2);
  assert.deepEqual(await selected(),[]);
  await click('dismiss');await click('rectTool');
  await pointer('mousePressed',20,40);await pointer('mouseMoved',80,70);
  await evaluate(`window.dispatchEvent(new Event('blur'))`);
  await pointer('mouseReleased',80,70);
  assert.ok(await evaluate(`!$('ghost') && inputs().extras.length===2`));
  await press('Escape');
  // Hold a real submission across a close + reopen. Neither its controls nor
  // its prepared preview may be reused by the new dialog.
  await click('tableTool');
  await evaluate(`window.realApi=api;window.gate=new Promise(resolve=>window.release=resolve);
    api=async(path,data)=>{
      const info=await realApi(path,data);
      if(path==='preview') {window.late=info.id;await gate;}
      if(path===window.late+'/forget') window.released=true;
      return info;
    };$('contents').lastChild.click()`);
  await until('!!window.late');
  await click('close');await click('tableTool');await evaluate('release()');
  await until('!!window.released');
  assert.ok(await evaluate(`$('panel').open && inputs().extras.length===2`));
  await evaluate('api=realApi');await click('close');
  await evaluate(`fill({...catalog.defaults,text:'山\\n---\\n水'});edit()`);
  await until('current?.page===1 && current.pages===2');
  await evaluate(`$('layer').focus()`);await press('a',2);
  await click('next');await until('current?.page===2');assert.deepEqual(await selected(),[]);
  await click('undo');await until('current && !docSpec');
  await click('redo');await until('current?.page===2');
  await evaluate(`$('layer').focus()`);await press('a',2);await press('Delete');
  await until('current?.data.text.startsWith("山") && current.pages===1');
  await click('undo');await until('current?.page===2');
  const deletePage=async()=>{
    await evaluate(`$('layer').focus()`);await press('a',2);await press('Delete');
    await until('current?.pages===1');
  };
  await evaluate(`fill({...catalog.defaults,width:75,height:73,indent:0,text:'山'.repeat(15)+'水高',
    extras:[{page:2,source:'@框 1 1 8 6'}],adjust:{'1:2':{pressure:3}}});edit()`);
  await until('current?.pages===2');
  assert.deepEqual(await evaluate('current.items[0].fragment'),{unit:'chars',begin:0,end:15});
  await deletePage();
  assert.deepEqual(await evaluate(`[$('text').value,inputs().extras[0].page,inputs().adjust['1:1'].pressure]`),['水高',1,3]);
  await click('undo');await until('current?.pages===2');
  assert.equal(await evaluate(`$('text').value`),'山'.repeat(15)+'水高');
  const table='@列宽 18 18\n|山|水|\n|1|2|\n|3|4|\n|5|6|';
  await evaluate(`fill({...catalog.defaults,width:75,height:73,text:${JSON.stringify(table)},page:2});edit()`);
  await until('current?.page===2');
  await deletePage();
  assert.equal(await evaluate(`$('text').value`),table.slice(0,table.lastIndexOf('\n')));
  await load(`text:'山',adjust:{'1:1':{x:15}}`);
  await evaluate(`$('layer').focus()`);await press('a',2);await press('Enter');
  await evaluate(`window.field=$('inlineText');field.value='';field.dispatchEvent(new Event('input'))`);
  assert.ok(await evaluate(`!current && document.activeElement===field && field.isConnected`));
  await call('Input.insertText',{text:'水'});await until('current?.data.text==="水"');
  assert.equal(await evaluate('current.items[0].box.x'),15);
  await press('Enter',2);
  await evaluate(`field.value='旧';field.dispatchEvent(new Event('input'))`);
  assert.equal(await evaluate('inputs().text'),'水');
  // One import operation spans file I/O, optional recipe validation and preview.
  await evaluate(`window.firstFile=openFile({name:'first.txt',size:3,arrayBuffer:()=>new Promise(r=>window.readFirst=r)});
    window.secondFile=openFile({name:'second.txt',size:3,arrayBuffer:()=>new Promise(r=>window.readSecond=r)});
    readFirst(new TextEncoder().encode('山'));firstFile`);
  assert.equal(await evaluate('inputs().text'),'水');
  await evaluate(`readSecond(new TextEncoder().encode('永'));secondFile`);
  assert.equal(await evaluate('current.data.text'),'永');
  await click('undo');await until('current?.data.text==="水"');
  assert.deepEqual(errors,[]);
  console.log('Selection, focus, group edits, gesture cancellation, stale dialogs, imports and paginated edits OK');
});
