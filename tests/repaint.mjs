// Exercise real Canvas2D clipping and antialiasing; compare against a fresh,
// unpartitioned render, including unchanged ink under the edit and tile seams.
import assert from 'node:assert/strict';
import {studio} from './studio.mjs';

function benchmark() {
  const make=()=>{
    const c=document.createElement('canvas');c.width=1536;c.height=1024;
    return c.getContext('2d',{willReadFrequently:true});
  };
  const pen=make(),ref=make(),{width:w,height:h}=pen.canvas;
  const paint=Repaint.draft(pen.canvas);
  let area=0,count=0;
  const prototype=CanvasRenderingContext2D.prototype,stroke=prototype.stroke,clear=pen.clearRect.bind(pen);
  prototype.stroke=function(...args) {if(this!==ref) count++;stroke.apply(this,args);};
  pen.clearRect=(x,y,w,h)=>{area+=w*h;clear(x,y,w,h);};
  function full(points) {
    ref.clearRect(0,0,w,h);ref.lineCap='round';ref.strokeStyle='#465973';
    for(let i=1;i<points.length;i++) {
      const [x,y,p]=points[i];if(!p) continue;
      ref.beginPath();ref.moveTo(points[i-1][0]*10,points[i-1][1]*10);ref.lineTo(x*10,y*10);
      ref.lineWidth=3+p;ref.stroke();
    }
  }
  const background=[[0,0,0],[150,100,4],[0,14.2,0],[150,14.2,7]];
  for(let i=0;i<6000;i++) {
    const x=(i%100)*1.52,y=Math.floor(i/100)*1.7;
    background.push([x,y,0],[x+1.04,y+.41,i%8+1]);
  }
  const a=[[12.76,12.76,0],[14.51,15.3,1]],b=[[140.7,89.4,0],[141.1,90.1,8]];
  const cases=[];
  for(const edit of [a,a,b,[],[...a,...b],[a[0],[14.51,15.3,8],...b],[]]) {
    const points=edit.concat(background);
    area=count=0;
    paint(points,true);full(points);
    const actual=new Uint32Array(pen.getImageData(0,0,w,h).data.buffer);
    const expected=new Uint32Array(ref.getImageData(0,0,w,h).data.buffer);
    const diff=actual.findIndex((v,i)=>v!==expected[i]);
    if(diff>=0) throw Error(`Frame ${cases.length}: pixel ${diff%w},${Math.floor(diff/w)} differs`);
    cases.push({count,area:area/(w*h)});
  }
  const frames=[a.concat(background),b.concat(background)];
  function timed(draw,ctx) {
    const times=[];
    for(let i=0;i<9;i++) {
      const start=performance.now();draw(frames[i%2],true);
      ctx.getImageData(127,127,1,1); // force completion for both implementations
      times.push(performance.now()-start);
    }
    return times.sort((a,b)=>a-b)[4];
  }
  prototype.stroke=stroke;
  return {cases,full:timed(full,ref),local:timed(paint,pen)};
}

await studio(async({navigate,evaluate,until,errors})=>{
  await navigate(1360,850);
  const result=await evaluate(`(${benchmark})()`);
  console.log('6,002 background segments, median ms',result);
  assert.deepEqual(result.cases[1],{count:0,area:0});
  for(const frame of result.cases.slice(2)) {
    assert.ok(frame.area<.15 && frame.count<1000);
  }
  // A physical proof may diverge from the edited geometry later in the job.
  // Measure actual copies, then check the whole canvas against an independent decode.
  await until(`$('sheet').dataset.side==='preview'`);
  await evaluate(`window.copied=0; window.oldPaint=ctx.drawImage.bind(ctx);
    ctx.drawImage=(img,...args)=>{
      copied+=args.length===8?args[2]*args[3]:canvas.width*canvas.height;oldPaint(img,...args);
    };
    $('text').value='山高水永';edit()`);
  await until(`$('sheet').dataset.side==='preview' && current.data.text==='山高水永'`);
  const proof=await evaluate(`(async()=>{
    ctx.drawImage=oldPaint;
    if(!canvas.offsetWidth || getComputedStyle(canvas).opacity!=='1') throw Error('Proof hidden');
    const {width:w,height:h}=canvas;
    const image=await createImageBitmap(await (await fetch('/api/'+current.id+'/preview.png')).blob());
    const ref=new OffscreenCanvas(w,h).getContext('2d');ref.drawImage(image,0,0);image.close();
    const actual=new Uint32Array(ctx.getImageData(0,0,w,h).data.buffer);
    const expected=new Uint32Array(ref.getImageData(0,0,w,h).data.buffer);
    return {area:copied/(w*h),diff:actual.findIndex((v,i)=>v!==expected[i])};
  })()`);
  console.log('Physical proof',proof);
  assert.equal(proof.diff,-1);
  assert.ok(proof.area>0 && proof.area<.5);
  assert.deepEqual(errors,[]);
});
