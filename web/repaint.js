'use strict';
// All coverage is in backing pixels. Each tile retains the ordered primitives
// touching it, including strokes whose centre line lies just outside the tile.
const Repaint=(()=>{
  function grid(canvas,size=128) {
    const {width,height}=canvas,cols=Math.ceil(width/size),rows=Math.ceil(height/size);
    const buckets=new Array(cols*rows);
    function add(id,x,y,u,v,pad) {
      const l=Math.max(0,Math.floor((Math.min(x,u)-pad)/size));
      const r=Math.min(cols-1,Math.floor((Math.max(x,u)+pad)/size));
      const t=Math.max(0,Math.floor((Math.min(y,v)-pad)/size));
      const b=Math.min(rows-1,Math.floor((Math.max(y,v)+pad)/size));
      for(let j=t;j<=b;j++) for(let i=l;i<=r;i++) {
        if(id===null) buckets[j*cols+i]=true;
        else (buckets[j*cols+i]??=[]).push(id);
      }
    }
    // Coalesce horizontal runs. Never join distant old and new locations
    // across the untouched space between them.
    function regions(dirty) {
      const rects=[];
      for(let j=0;j<rows;j++) for(let i=0;i<cols;i++) {
        if(!dirty[j*cols+i]) continue;
        const x=i*size,y=j*size;
        while(i+1<cols && dirty[j*cols+i+1]) i++;
        rects.push([x,y,Math.min(width,(i+1)*size)-x,Math.min(size,height-y)]);
      }
      return rects;
    }
    return {width,height,add,buckets,regions};
  }
  function sameSize(old,canvas) {return old?.width===canvas.width && old.height===canvas.height;}
  function changes(old,index,equal) {
    const dirty=new Uint8Array(index.buckets.length);
    for(let i=0;i<dirty.length;i++) {
      const a=old?.buckets[i],b=index.buckets[i];
      if(a===b) continue;
      if(a?.length!==b?.length) {dirty[i]=1;continue;}
      for(let j=0;j<a.length;j++) if(!equal(a[j],b[j])) {dirty[i]=1;break;}
    }
    return dirty;
  }
  // A clip can change the rasterizer's antialiasing even inside a rectangle.
  // Replay in absolute coordinates on a shared scratch surface, then copy only
  // dirty rectangles. Stale pixels outside those rectangles are never read.
  const scratch=document.createElement('canvas');
  function repaint(target,index,dirty,draw,white=false) {
    const rects=index.regions(dirty);
    if(!rects.length) return;
    const ids=new Set();
    let full=true;
    for(let i=0;i<dirty.length;i++) {
      if(!dirty[i]) {full=false;continue;}
      if(!index.buckets[i]) continue;
      for(const id of index.buckets[i]) ids.add(id);
    }
    if(!full && scratch.width!==index.width) scratch.width=index.width;
    if(!full && scratch.height!==index.height) scratch.height=index.height;
    const pen=full?target:scratch.getContext('2d');
    pen.save();
    pen.fillStyle='white';
    for(const rect of rects) white?pen.fillRect(...rect):pen.clearRect(...rect);
    draw(pen,[...ids].sort((a,b)=>a-b),ids);
    pen.restore();
    if(full) return;
    for(const rect of rects) {
      if(!white) target.clearRect(...rect);
      target.drawImage(scratch,...rect,...rect);
    }
  }
  function draft(canvas) {
    const pen=canvas.getContext('2d');
    let previous;
    return (points,upright)=>{
      const index=grid(canvas),old=sameSize(previous,canvas)?previous:null;
      const data=new Float64Array(3*points.length);
      for(let i=0;i<points.length;i++) {
        const point=points[i],k=i*3,p=data[k+2]=point[2];
        const x=data[k]=point[0]*10,y=data[k+1]=upright?point[1]*10:2100-point[1]*10;
        if(p && i) index.add(k,data[k-3],data[k-2],x,y,(3+p)/2+2);
      }
      // Inserting a point renumbers the entire suffix. Compare coordinates
      // and pressure, never global array indices or approximate bounds.
      const prev=old?.data;
      const dirty=changes(old,index,(k,l)=>prev[k-3]===data[l-3] && prev[k-2]===data[l-2] &&
        prev[k]===data[l] && prev[k+1]===data[l+1] && prev[k+2]===data[l+2]);
      repaint(pen,index,dirty,(pen,ids)=>{
        pen.lineCap='round';pen.strokeStyle='#465973';
        for(const k of ids) {
          pen.beginPath();pen.moveTo(data[k-3],data[k-2]);pen.lineTo(data[k],data[k+1]);
          pen.lineWidth=3+data[k+2];pen.stroke();
        }
      });
      previous={...index,data};
    };
  }
  function guides(canvas) {
    let previous;
    return lines=>{
      const index=grid(canvas),old=sameSize(previous,canvas)?previous:null;
      const keys=lines.map((line,i)=>{
        for(let j=1;j<line.length;j++) {
          const [x,y]=line[j-1],[u,v]=line[j];
          index.add(i,x*10,y*10,u*10,v*10,15); // include acute miter joins
        }
        return JSON.stringify(line);
      });
      const dirty=changes(old,index,(a,b)=>old.keys[a]===keys[b]);
      repaint(canvas.getContext('2d'),index,dirty,(pen,ids)=>{
        pen.strokeStyle='#347f7980';pen.lineWidth=2.5;pen.beginPath();
        for(const id of ids) lines[id].forEach(([x,y],i)=>i?pen.lineTo(x*10,y*10):pen.moveTo(x*10,y*10));
        pen.stroke();
      });
      previous={...index,keys};
    };
  }
  // Within a job only append wet samples. On a new job a checkpoint can
  // replay a long prefix; diff it against the last live frame tile by tile.
  function live(canvas) {
    const pen=canvas.getContext('2d');
    let last;
    function dot(ctx,data,i) {
      ctx.beginPath();ctx.arc(data[i],data[i+1],data[i+2]/2,0,Math.PI*2);ctx.fill();
    }
    return data=>{
      const old=sameSize(last,canvas)?last:null,append=old?.data===data;
      const index=append?old:grid(canvas),start=append?old.length:0;
      for(let i=start;i<data.length;i+=3) {
        const x=data[i],y=data[i+1];
        index.add(i,x,y,x,y,data[i+2]/2+2);
      }
      if(!old || append) {
        pen.fillStyle='#151817';
        for(let i=start;i<data.length;i+=3) dot(pen,data,i);
      } else {
        const prev=old.data;
        const dirty=changes(old,index,(i,j)=>prev[i]===data[j] && prev[i+1]===data[j+1] && prev[i+2]===data[j+2]);
        repaint(pen,index,dirty,(ctx,ids)=>{
          ctx.fillStyle='#151817';
          for(const i of ids) dot(ctx,data,i);
        });
      }
      last=Object.assign(index,{data,length:data.length});
    };
  }
  function proof(canvas) {
    const pen=canvas.getContext('2d');
    let previous;
    return (image,tiles)=>{
      const index=grid(canvas,256);
      if(!Array.isArray(tiles) || tiles.length!==index.buckets.length) tiles=null;
      if(!tiles || !previous?.tiles || !sameSize(previous,canvas)) pen.drawImage(image,0,0);
      else {
        const dirty=tiles.map((key,i)=>key!==previous.tiles[i]);
        // Physical PNGs are opaque, including every newly white pixel.
        for(const rect of index.regions(dirty)) pen.drawImage(image,...rect,...rect);
      }
      previous={...index,tiles};
    };
  }
  return {grid,repaint,draft,guides,live,proof};
})();
