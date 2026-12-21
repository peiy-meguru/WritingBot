import assert from 'node:assert/strict';
import {setTimeout as delay} from 'node:timers/promises';
import {existsSync,readFileSync} from 'node:fs';
import {join} from 'node:path';
import {studio} from './studio.mjs';

await studio(async ({profile,startWriting,navigate, viewport, call, evaluate, until, screenshot, errors})=>{
  await navigate(1360,850);
  await screenshot('desktop');
  assert.equal(await evaluate(`document.querySelector('#settings').open`),false);
  await evaluate(`$('openText').click(); $('text').focus(); $('text').select();`);
  // Force multiple re-layouts, with less time between edits than a full physical execution.
  for (const text of ['永','山','水']) {
    await call('Input.insertText',{text});
    await delay(72);
  }
  await evaluate(`window.times={}; window.startEdit=performance.now();
    new MutationObserver(()=>{
      const key=$('title').textContent;
      times[key] ??= Math.round(performance.now()-startEdit);
    }).observe($('title'),{childList:true});`);
  await call('Input.insertText',{text:'长'});
  await until(`$('sheet').dataset.side==='preview' && $('text').value==='永山水长'`);
  const times=await evaluate('times');
  console.log('Browser timings (ms)',times);
  assert.ok(times['排版草图']<times['实时落墨'] && times['实时落墨']<times['物理预览']);
  await evaluate(`window.pixels=()=>new Uint32Array(ctx.getImageData(0,0,2970,2100).data.buffer);
    window.beforePixels=pixels(); $('write').click();`);
  await startWriting();
  await until(`$('sheet').dataset.side==='writing'`);
  const result=await evaluate(`(()=>{
    const after=pixels(); let changed=0, ink=0;
    for(let i=0;i<after.length;i++) { changed+=after[i]!==beforePixels[i]; ink+=after[i]!==0xffffffff; }
    return {changed,ink,comparison:current.state.comparison,strokes:current.state.result.strokes,
      deviation:current.state.result.deviation};})()`);
  console.log('A4 (6,237,000 pixels)',result);
  assert.ok(result.comparison.verified && result.ink>5000 && result.changed===0);
  const download=join(profile,'inkrail-1.png');
  for(let i=0;i<200 && !existsSync(download);i++) await delay(25);
  const saved=await fetch(await evaluate(`$('save').href`));
  assert.ok(saved.ok && readFileSync(download).equals(Buffer.from(await saved.arrayBuffer())),
    'The automatic PNG download must match the completed page');
  assert.equal(await evaluate(`(async()=>{
    if(!canvas.offsetWidth || getComputedStyle(canvas).opacity!=='1' ||
       '/api/'+shown!==$('save').pathname) return false;
    const file=await fetch($('save').href);
    if(file.headers.get('Content-Type')!=='image/png') return false;
    const bitmap=await createImageBitmap(await file.blob());
    const exported=new OffscreenCanvas(bitmap.width,bitmap.height), independent=exported.getContext('2d');
    independent.drawImage(bitmap,0,0);
    const data=independent.getImageData(0,0,bitmap.width,bitmap.height).data;
    return bitmap.width===2970 && bitmap.height===2100 &&
      new Uint32Array(data.buffer).every((v,i)=>v===beforePixels[i]);})()`),true);
  await evaluate(`$('before').click()`);
  await until(`$('sheet').dataset.side==='preview'`);
  assert.equal(await evaluate(`pixels().every((v,i)=>v===beforePixels[i])`),true);
  // Change a mechanical parameter, then revert it. Never show a stale completion.
  await evaluate(`window.setPressure=value=>{
    const field=document.querySelector('[name=pressure]');
    field.value=value; field.dispatchEvent(new Event('input',{bubbles:true}));
  }; window.natural=current.digest; setPressure('8')`);
  await until(`$('sheet').dataset.side==='preview' && current.digest!==natural`);
  assert.equal(await evaluate(`pixels().some((v,i)=>v!==beforePixels[i])`),true);
  assert.equal(await evaluate(`current.state.proof.passed`),true);
  await evaluate(`setPressure('1')`);
  await until(`$('sheet').dataset.side==='live'`);
  assert.equal(await evaluate(`canvas.hidden && !!$('liveInk').offsetWidth`),true);
  await evaluate(`window.revert=performance.now(); setPressure('0')`);
  await until(`$('sheet').dataset.side==='preview' && current.digest===natural`);
  console.log('Cached preview (ms)',await evaluate('Math.round(performance.now()-revert)'));
  assert.equal(await evaluate(`pixels().every((v,i)=>v===beforePixels[i])`),true);
  await evaluate(`$('openText').click(); $('text').focus();$('text').select()`);
  await call('Input.insertText',{text:'山'.repeat(200)});
  await until(`$('write').disabled && $('message').textContent.includes('超出 A4')`);
  await evaluate(`$('queue').click(); $('contents').querySelector('button').click()`);
  await until(`$('text').value==='永山水长' && $('sheet').dataset.side==='writing'`);
  await viewport(390,844,true);
  await screenshot('mobile');
  assert.ok(await evaluate(`$('paper').getBoundingClientRect().bottom<=innerHeight`));
  assert.equal(await evaluate(`document.documentElement.scrollWidth<=innerWidth`),true);
  assert.deepEqual(errors,[]);
  console.log('Browser OK');
});
