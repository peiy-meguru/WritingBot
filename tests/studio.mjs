// Run against an isolated browser profile and a real local controller process.
import {spawn} from 'node:child_process';
import {once} from 'node:events';
import {tmpdir} from 'node:os';
import {readFileSync, mkdirSync, mkdtempSync, writeFileSync, rmSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {setTimeout as delay} from 'node:timers/promises';

export async function studio(run, scale=1, serverModule='ink') {
  mkdirSync('out',{recursive:true});
  const profile = mkdtempSync(resolve('out/browser-'));
  // Chromium uses a Unix socket under TMPDIR. A nested release path can exceed its length limit.
  const tempPath=process.platform==='win32' ? resolve('out') : tmpdir();
  const env={...process.env,TMP:tempPath,TEMP:tempPath,TMPDIR:tempPath};
  const executable = process.env.BROWSER_BIN || (process.platform==='win32' ?
    join(process.env['ProgramFiles(x86)'],'Microsoft','Edge','Application','msedge.exe') : 'google-chrome');
  const server = spawn(process.argv[2] || 'python',['-X','utf8','-m',serverModule,'--port','0','--exit-on-eof'],
    {stdio:['pipe','pipe','inherit'],windowsHide:true,env});
  const browser = spawn(executable,['--headless=new', '--disable-gpu','--in-process-gpu','--disable-gpu-compositing','--no-first-run',
    ...(process.env.INK_SINGLE ? ['--single-process','--js-flags=--jitless','--no-proxy-server','--disable-extensions'] : []),
    '--no-default-browser-check','--disable-background-networking','--remote-debugging-port=0',
    `--user-data-dir=${profile}`,'about:blank'],{stdio:['ignore','ignore','inherit'],windowsHide:true,env});
  let url, ws, seq=0;
  const pending=new Map(), errors=[];
  server.stdout.on('data',data=>{ url = data.toString().match(/http:\/\/127\.0\.0\.1:\d+\//)?.[0] || url; });
  async function wait(check, why, timeout=20000) {
    const deadline = Date.now()+timeout;
    do {
      const result = await check();
      if (result) return result;
      await delay(20);
    } while (Date.now()<deadline);
    throw Error(`Timed out: ${why}; ${errors.join(' ')}`);
  }
  function call(method,params={}) {
    const id=++seq;
    return new Promise((resolve,reject)=>{
      const timer=setTimeout(()=>{pending.delete(id);reject(Error(method));},25000);
      pending.set(id, msg=>{clearTimeout(timer);msg.error ? reject(Error(msg.error.message)) : resolve(msg.result);});
      ws.send(JSON.stringify({id,method,params}));
    });
  }
  async function evaluate(expression) {
    const out = await call('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});
    if (out.exceptionDetails) throw Error(out.exceptionDetails.exception?.description||out.exceptionDetails.text);
    return out.result.value;
  }
  const until = (expression,timeout)=>wait(()=>evaluate(expression),expression,timeout);
  const viewport = (width,height,mobile=false)=>call('Emulation.setDeviceMetricsOverride',
    {width,height,mobile,deviceScaleFactor:scale});
  async function screenshot(name) {
    const {data}=await call('Page.captureScreenshot');
    writeFileSync(`out/${name}.png`,Buffer.from(data,'base64'));
  }
  try {
    const port = await wait(()=>{
      if (browser.exitCode!==null || server.exitCode!==null) throw Error('Startup failed');
      try {return readFileSync(join(profile,'DevToolsActivePort'),'utf8').split(/\r?\n/)[0];} catch {return false;}
    },'browser');
    const page = await wait(async()=>{
      if (browser.exitCode!==null) throw Error(`Browser exited: ${browser.exitCode}`);
      const tabs = await fetch(`http://127.0.0.1:${port}/json/list`).then(r=>r.json()).catch(()=>[]);
      return tabs.find(t=>t.type==='page' && t.url==='about:blank');
    },'blank tab');
    ws=new WebSocket(page.webSocketDebuggerUrl);
    await once(ws,'open');
    ws.onmessage=({data})=>{
      const msg=JSON.parse(data);
      if (msg.method==='Runtime.exceptionThrown') errors.push(msg.params.exceptionDetails.exception?.description);
      if (pending.has(msg.id)) { pending.get(msg.id)(msg); pending.delete(msg.id); }
    };
    ws.addEventListener('close',e=>{for(const fn of pending.values()) fn({error:{message:`Page closed ${e.code}`}});});
    await call('Runtime.enable');
    await call('Browser.setDownloadBehavior',{behavior:'allow',downloadPath:profile});
    console.log('Connected to browser');
    const navigate = async (width,height) => {
      await viewport(width,height);
      await call('Page.navigate',{url:await wait(()=>url,'local studio')});
      await until(`document.querySelector('#sheet')?.dataset.side==='preview'`);
    };
    async function startWriting() {
      await until(`$('player').open && $('player').dataset.phase==='paused' && !$('playStart').disabled`,60000);
      await evaluate(`$('playStart').click()`);
      let count,changed=Date.now();
      await wait(async()=>{
        const state=await evaluate(`({phase:$('player').dataset.phase,count:$('playCount').textContent,
          hint:$('playHint').textContent,busy:$('playEdit').disabled})`);
        if (count!==state.count) {count=state.count;changed=Date.now();}
        if (['fault','stopped'].includes(state.phase) || Date.now()-changed>45000)
          throw Error(`Writing stalled: ${JSON.stringify(state)}; ${errors.join(' ')}`);
        return state.phase==='finished' && !state.busy;
      },'finish writing',180000);
      await evaluate(`$('playEdit').click()`);
    }
    await run({startWriting,profile,navigate, viewport, call, evaluate, until, screenshot, errors});
  } finally {
    if (ws?.readyState===1) {
      ws.send(JSON.stringify({id:++seq,method:'Browser.close'}));
      ws.close();
    }
    if (browser.exitCode===null) await Promise.race([once(browser,'exit'),delay(1200)]);
    if (browser.exitCode===null) browser.kill();
    server.stdin.end();
    if (server.exitCode===null) await Promise.race([once(server,'exit'),delay(2500)]);
    if (server.exitCode===null) server.kill();
    if (profile.startsWith(resolve('out/browser-'))) {
      try {rmSync(profile,{recursive:true,force:true,maxRetries:5});} catch {console.warn('Browser profile still busy under out/.');}
    }
  }
}
