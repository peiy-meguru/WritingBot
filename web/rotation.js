'use strict';
// Paper coordinates are Y-down. Only the enclosing rectangle is draggable;
// local dimensions stay independent of angle, including at 45 and 90 degrees.
const Rotation=(()=>{
  const {round,clamp}=PaperMath;
  const radians=a=>a*Math.PI/180;
  const normalize=a=>round(((a%360)+540)%360-180);
  function turn(b,degrees) {
    const {width,height}=Workspace.paperSize(),angle=normalize(degrees);
    const co=Math.abs(Math.cos(radians(angle))),si=Math.abs(Math.sin(radians(angle)));
    const local=b.local,w=co*local.w+si*local.h,h=si*local.w+co*local.h;
    if(w>width+1e-7 || h>height+1e-7) return null;
    return {angle,local,w,h,x:clamp(b.x+(b.w-w)/2,0,width-w),y:clamp(b.y+(b.h-h)/2,0,height-h)};
  }
  function drag(b,g,x,y,free) {
    const heading=(u,v)=>Math.atan2(v-b.y-b.h/2,u-b.x-b.w/2);
    const a=b.angle+(heading(x,y)-heading(g.x,g.y))*180/Math.PI;
    return turn(b,free?a:Math.round(a/15)*15);
  }
  function scale(item,b,edge,dx,dy,cx,cy) {
    const {width,height}=Workspace.paperSize(),left=edge.includes('w'),top=edge.includes('n');
    const limit=(v,len,max,center,reverse)=>!len?Infinity:
      center?1+2*Math.min(v,max-v-len)/len:(reverse?v+len:max-v)/len;
    const ratios=['w','h'].filter(k=>item.base[k]).map(k=>item.base[k]/b.local[k]);
    const min=Math.max(...ratios)*.05,max=Math.min(20*Math.min(...ratios),
      limit(b.x,b.w,width,cx,left),limit(b.y,b.h,height,cy,top));
    const dot=dx*(left?-1:1)*(cx?2:1)*b.w+dy*(top?-1:1)*(cy?2:1)*b.h;
    const k=clamp(1+dot/(b.w*b.w+b.h*b.h),min,max),w=b.w*k,h=b.h*k;
    return {x:b.x+(b.w-w)*(cx ? .5 : +left),y:b.y+(b.h-h)*(cy ? .5 : +top),w,h,
      local:{w:b.local.w*k,h:b.local.h*k},angle:b.angle};
  }
  function delta(base,box) {
    // All provisional rotated resizes are uniform. Never scale a line by
    // its projected width, which can be zero at a quarter turn.
    const a=radians(box.angle-base.angle),k=Math.hypot(box.local.w,box.local.h)/Math.hypot(base.local.w,base.local.h);
    const c=k*Math.cos(a),s=k*Math.sin(a),x=base.x+base.w/2,y=base.y+base.h/2;
    return (u,v)=>[box.x+box.w/2+c*(u-x)-s*(v-y),box.y+box.h/2+s*(u-x)+c*(v-y)];
  }
  return {turn,drag,scale,delta};
})();
