import assert from 'node:assert/strict';
import {createServer} from 'node:net';
import {once} from 'node:events';
import {join} from 'node:path';
import {existsSync,readFileSync,readdirSync} from 'node:fs';
import {setTimeout as delay} from 'node:timers/promises';
import {studio} from './studio.mjs';

// Local TCP peer and C firmware over virtual USB. Exercise the actual HTTP server,
// controller packet encoder, decoder, calibration and fragmented replies.
const packets=[],controls=[],configs=[];
let breakLink=false;
const peer=createServer(socket=>{
  let buf=Buffer.alloc(0),job,points,index=0,held=false;
  socket.on('error',()=>{});
  socket.on('data',data=>{
    buf=Buffer.concat([buf,data]);
    for(;;) {
      if(!job) {
        if(buf.length<16) return;
        const magic=buf.toString('ascii',0,4);
        if(magic==='IRP3' || magic==='IRC3') {
          const response=Buffer.from(buf.subarray(0,16));buf=buf.subarray(16);
          response.write('IRA3');
          if(magic==='IRP3') [4096,4096,0,0].forEach((v,i)=>response.writeUInt16LE(v,4+i*2));
          else configs.push(response.readUInt16LE(4));
          socket.write(response.subarray(0,3));setTimeout(()=>socket.write(response.subarray(3)),5);continue;
        }
        assert.equal(magic,'INK2');points=buf.readUInt32LE(8);
        const length=16+5*points;
        if(buf.length<length) return;
        job=buf.readUInt32LE(4);packets.push(buf.subarray(0,length));buf=buf.subarray(length);
      }
      if(!buf.length) return;
      const op=buf.toString('ascii',0,1);buf=buf.subarray(1);controls.push(op);
      if(breakLink) {socket.destroy();return;}
      if(op==='p') held=true;if(op==='r') held=false;
      if(!held) index=Math.min(points,index+Math.max(1,Math.floor(points/20)));
      const ack=Buffer.alloc(16);ack.write('ACK1');ack.writeUInt32LE(job,4);ack.writeUInt32LE(index,8);
      ack.writeUInt32LE(op==='!'?9+7*256:held?65541:index===points?8:5,12);socket.write(ack);
    }
  });
});
peer.listen(9231,'127.0.0.1');await once(peer,'listening');
try {
  await studio(async ({navigate,evaluate,until,call,screenshot,errors,profile,viewport})=>{
    const click=id=>evaluate(`$('${id}').click()`);
    const state=async name=>{
      try {await until(`$('player').dataset.phase==='${name}' && (${['running','pausing'].includes(name)} || !$('playEdit').disabled)`,25000);}
      catch(e) {throw Error(e.message+' '+await evaluate(`$('playPhase').textContent+' '+$('playError').textContent+' '+$('playHint').textContent`));}
    };
    const choose=i=>evaluate(`$('strokeNo').value=${i};$('strokeNo').dispatchEvent(new Event('input'))`);
    await navigate(1320,840);
    await click('connection');await until(`!!$('testCard')`);await click('testCard');await state('paused');
    assert.equal(await evaluate(`$('playName').textContent.includes('校准')`),true);
    await click('playStop');await state('stopped');await click('playEdit');
    await evaluate(`$('write').click();$('playEdit').click()`);
    assert.ok(await evaluate(`Player.editing && !$('player').open && !Machine.state.active`));
    await click('write');await state('paused');await screenshot('player-ready');
    const id=await evaluate('current.id'),n=await evaluate('current.strokes');
    const flags=`tasks.get('${id}').play.flags`;
    assert.equal(await evaluate('current.play.started || current.state.submitted'),false);
    const point=await evaluate(`(()=>{
      const [x,y]=current.points[1],r=$('playSheet').getBoundingClientRect();
      return {x:r.left+x*r.width/297,y:r.top+(1-y/210)*r.height};
    })()`);
    for(const type of ['mousePressed','mouseReleased'])
      await call('Input.dispatchMouseEvent',{type,button:'left',clickCount:1,...point});
    assert.equal(await evaluate(`$('strokeNo').value`),'1');
    await choose(n+1);assert.ok(await evaluate(`$('playSkip').disabled`));
    await choose(n);await click('playSkip');await until(`${flags}.at(-1)==='skip'`);
    await click('playReset');await until(`${flags}.at(-1)==='pending'`);
    await click('playEdit');await click('resumeJob');await state('paused');
    await evaluate(`$('playSheet').focus()`);
    for(const type of ['keyDown','keyUp']) await call('Input.dispatchKeyEvent',{type,key:'z',code:'KeyZ',modifiers:2});
    await until(`${flags}.at(-1)==='skip'`);
    assert.equal(await evaluate('current.id'),id);
    await click('playStart');await state('running');await until(`${flags}[0]==='done'`);
    await click('playStart');await state('paused');
    const before=await evaluate(flags);
    await click('flagUndo');await until(`${flags}.filter(f=>f==='done').length===${before.filter(f=>f==='done').length-1}`);
    await click('playEdit');
    await evaluate(`$('text').value='山水';edit()`);await until(`current?.state.status==='ready'`);
    await click('resumeJob');await state('paused');
    assert.equal(await evaluate(`${flags}.at(-1)`),'skip');
    assert.equal(await evaluate('current.data.text'),'山水');
    await click('playStart');await state('finished');
    const file=join(profile,'inkrail-1.png');
    for(let i=0;i<100 && !existsSync(file);i++) await delay(30);
    const result=await fetch(await evaluate(`$('playDownload').href`));
    assert.deepEqual(readFileSync(file),Buffer.from(await result.arrayBuffer()));
    assert.equal(await evaluate(`${flags}.filter(f=>f==='done').length`),n-1);
    await click('playEdit');await click('write');await state('paused');
    await click('playStart');await state('running');await click('playStop');await state('stopped');
    await click('playEdit');await click('connection');await until(`!!$('boardHost')`);
    await click('wifiMode');
    await evaluate(`$('boardHost').value='127.0.0.1';$('connectBoard').click()`);
    await until(`!!$('applyScale')`);await screenshot('player-calibration');
    await evaluate(`$('stepsX').value=4100;$('applyScale').click()`);await until(`!!$('testCard')`);
    await click('close');await click('write');await until(`current?.state.status==='ready'`);
    await click('write');await state('paused');
    assert.equal(packets.length,0);assert.deepEqual(configs,[4100]);
    await choose(1);await click('playSkip');await until(`current.play.flags[0]==='skip'`);
    const expected=await evaluate(`current.points.slice(current.points.findIndex((p,i)=>i && !p[2]))`);
    await click('playStart');await state('running');await delay(200);await click('playStart');await state('paused');
    assert.ok(controls.includes('p'));assert.equal(packets.length,1);
    assert.equal(packets[0].readUInt32LE(8),expected.length);
    expected.forEach(([x,y,p],i)=>{
      assert.deepEqual([packets[0].readUInt16LE(16+i*5),packets[0].readUInt16LE(18+i*5),packets[0][20+i*5]],
        [Math.round(x*128),Math.round(y*128),p]);
    });
    await click('playEdit');await click('resumeJob');await state('paused');
    await click('playStart');await state('finished');
    assert.ok(controls.includes('r'));assert.equal(packets.length,1);
    assert.ok(await evaluate(`current.state.status==='sent' && !current.state.result && $('playDownload').hidden`));
    assert.equal(readdirSync(profile).filter(n=>n.endsWith('.png')).length,1);
    await click('playEdit');await click('write');await until(`current?.state.status==='ready'`);
    await click('write');await state('paused');await click('playStart');await state('running');
    await until(`current.play.active!==null`);await click('playStop');await state('stopped');
    assert.ok(controls.includes('!'));assert.equal(packets.length,2);
    await click('playEdit');await click('write');await until(`current?.state.status==='ready'`);
    await click('write');await state('paused');breakLink=true;await click('playStart');await state('fault');
    assert.equal(packets.length,3);assert.ok(await evaluate(`$('playHint').textContent.includes('中断') && !current.state.result`));
    await click('playEdit');await click('connection');await until(`!!$('disconnectBoard')`);await click('disconnectBoard');
    await until(`!!$('usbMode') && $('usbPort').length===3`);
    assert.deepEqual(await evaluate(`[...$('usbPort').options].map(o=>o.value)`),['','COM47','COM51']);
    assert.ok(await evaluate(`$('connectUsb').disabled`));
    await evaluate(`$('usbPort').value='COM47';$('usbPort').dispatchEvent(new Event('change'))`);
    await screenshot('player-usb');await click('connectUsb');await until(`!!$('applyScale')`);
    assert.ok(await evaluate(`Machine.state.transport==='usb' && !Machine.state.calibrated`));
    await click('applyScale');await until(`!!$('testCard')`);await click('close');
    await click('write');await until(`current?.state.status==='ready'`);await click('write');await state('paused');
    await click('playStart');await state('running');await delay(240);await click('playStart');await state('paused');
    await click('playEdit');await click('resumeJob');await state('paused');
    await click('playStart');await state('finished');
    assert.ok(await evaluate(`current.state.status==='sent' && !current.state.result && $('playDownload').hidden`));
    assert.equal(packets.length,3);assert.equal(readdirSync(profile).filter(n=>n.endsWith('.png')).length,1);
    await click('playEdit');await click('connection');await until(`!!$('disconnectBoard')`);await click('disconnectBoard');
    await until(`!!$('connectBoard')`);await click('close');await click('write');await until(`current?.state.status==='ready'`);
    await click('write');await state('paused');await viewport(390,790,true);await screenshot('player-small');
    await call('Page.reload');await until(`document.querySelector('#resumeJob')?.hidden===false`);
    await click('resumeJob');await state('paused');await click('playStop');await state('stopped');await click('playEdit');
    assert.deepEqual(errors,[]);console.log('Player OK: paused entry, history, resume, PNG download, stop, calibration, TCP payload, USB firmware, no retry, reload');
  },1,'tests.test_wired');
} finally {peer.close();}
