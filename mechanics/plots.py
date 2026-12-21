"""Dimensioned orthographic review and a pressure coupon, derived from simulation output."""
import os
from pathlib import Path
os.environ.setdefault('MPLCONFIGDIR', str(Path('out/mpl').resolve()))
import matplotlib as mpl
mpl.use('Agg')
from matplotlib import pyplot as plt, font_manager, patches
import numpy as np
from .geometry import assembly,LEVELS,WIDTH,HEIGHT,PAPER

out=Path('results')
for candidate in ('Microsoft YaHei','Noto Sans CJK SC','SimHei'):
    if candidate in {f.name for f in font_manager.fontManager.ttflist}:
        mpl.rcParams['font.family']=candidate
        break
mpl.rcParams.update({'axes.unicode_minus':False,'pdf.fonttype':42,'axes.spines.top':False,
    'axes.spines.right':False,'axes.edgecolor':'#cbd5d4','text.color':'#163942',
    'xtick.color':'#516c70','ytick.color':'#516c70','axes.labelcolor':'#395861'})
ink='#183a45'; green='#09776d';red='#be5b30';light='#d7e7e2'

def dim(ax,a,b,s,dy=6):
    ax.annotate('',xy=b,xytext=a,arrowprops=dict(arrowstyle='<->',color=green,lw=1))
    x,y=(np.array(a)+b)/2
    if a[1]==b[1]:ax.text(x,y+dy,s,ha='center',color=green,fontsize=9,bbox=dict(facecolor='#fcfcfa',alpha=.92,pad=1.5,edgecolor='none'))
    else:ax.text(x-dy-4,y,s,va='center',color=green,rotation=90,fontsize=9)


def sheet():
    fig=plt.figure(figsize=(15.2,9.8),facecolor='#fcfcfa')
    fig.text(.05,.931,'R1    /    纸台式写字机     ·     布置与压笔机构',fontsize=22,weight='bold')
    fig.text(.05,.892,'尺寸单位 mm     |     纸张居中姿态     |     坐标原点：书写线与纸张近边的交点     |     正投影示意，机构审阅用，非加工图',fontsize=11)
    plan=fig.add_axes([.035,.39,.59,.46]);plan.axis('off');plan.set_aspect('equal');plan.set(xlim=(-390,380),ylim=(-120,377))
    plan.set_title('01    俯视   /   隐去压笔总成，台板及纸面透明',loc='left',fontsize=13)
    parts=assembly(); by={p.label:p for p in parts}
    for p in sorted(parts,key=lambda p:p.mid[2]):
        if p.group in ('nib','head','sense','spring','cage','crank') and p.label!='Y.2':continue
        a,b,_=p.lo;dx,dy,_=p.size
        if p.label in ('platen','A4'):continue
        if p.kind=='z':obj=patches.Circle(p.mid[:2],dx/2,facecolor=p.color)
        else:obj=patches.Rectangle((a,b),dx,dy,facecolor=p.color)
        if p.label=='base':obj.set_facecolor('#efe6d9')
        plan.add_patch(obj)
    for p,c,sty in [(by['platen'],ink,'--'),(by['A4'],green,'-')]:
        plan.add_patch(patches.Rectangle(p.lo[:2],*p.size[:2],facecolor='none',edgecolor=c,lw=1.2,ls=sty))
    plan.plot([0,0],[0,210],color=red,lw=2.2);plan.scatter(0,105,s=80,facecolor='white',edgecolor=red,zorder=10)
    plan.text(-129,176,'A4    297 × 210',color=green)
    plan.text(-305,253,'纸台向 −X 移动',fontsize=10)
    plan.annotate('',(-303,240),(-175,240),arrowprops=dict(arrowstyle='->',color=ink))
    plan.text(173,182,'Y 轨伸出纸台',fontsize=10)
    plan.text(173,161,'最远至 Y = 460',fontsize=9,color=green)
    plan.annotate('书写线托轮',xy=(0,49),xytext=(-275,45),arrowprops=dict(arrowstyle='->',color=ink))
    plan.text(-311,-19,'双轨侧装',fontsize=9)
    dim(plan,(-325,-95),(325,-95),'650');dim(plan,(-355,-70),(-355,280),'350')
    dim(plan,(-177,72),(177,72),'X 带轮中心距 354');dim(plan,(354,-48),(354,254),'Y 带轮中心距 302',16)
    side=fig.add_axes([.045,.10,.56,.21]);side.set_aspect('equal');side.axis('off');side.set(xlim=(-69,275),ylim=(-25,64))
    side.set_title('02    纸台横截面    /    沿 X 轴看向书写线',loc='left',fontsize=13)
    for p in sorted(parts,key=lambda p:p.label.startswith('axle')):
        if not p.lo[0]<=0<=p.hi[0] or p.lo[2]>52:continue
        a,b,h=p.lo;dx,dy,dz=p.size
        side.add_patch(patches.Rectangle((b,h),dy,dz,facecolor=p.color,edgecolor=ink,lw=.45))
    dim(side,(-48,4),(-48,44),'40',3);dim(side,(49,-14),(161,-14),'托轮距 112',3)
    side.text(24,55,'5 厚台板  /  纸面标高 51.1',color=green,fontsize=9)
    side.text(110,17,'中心牵引',ha='center',fontsize=9)
    zax=fig.add_axes([.628,.125,.34,.71]);zax.axis('off');zax.set_aspect('equal');zax.set(xlim=(-40,46),ylim=(46,125))
    zax.set_title('03    Z 向剖面   /   中档 1700 µs',loc='left',fontsize=13)
    for name in ('barrel','tip','guide0','guide1','up-stop','lift','seat','collar','stop','plate','slider-back','web','shoe'):
        p=by[name];x1,_,z=p.lo;dx,_,h=p.size
        for a,b in ([(x1,-p.hole),(p.hole,x1+dx)] if p.hole else [(x1,x1+dx)]):
            zax.add_patch(patches.Rectangle((a,z),b-a,h,facecolor=p.color,edgecolor=ink,lw=.55))
    zax.plot([-30,35],[PAPER,PAPER],color=ink)
    for k in [-1,1]:
        p=by['spring-envelope'];z=np.linspace(p.lo[2],p.hi[2],12)
        zax.plot(k*(6.25+.68*(-1)**np.arange(12)),z,color='#bd8f32',lw=1.65)
    zax.add_patch(patches.Rectangle((-32,91),15,12,facecolor='#78a8cb'))
    zax.plot([-15,by['pin'].mid[0]],[97,by['pin'].mid[2]],'-o',lw=2.7,color=red)
    for name in ('slot0','slot1'):
        p=by[name];zax.add_patch(patches.Rectangle((p.lo[0],p.lo[2]),p.size[0],p.size[2],color=red))
    zax.text(-24.5,97,'位置舵机',ha='center',fontsize=9)
    for label,target,origin in [('上导套',(6,116),(24,117)),('T 形导向',(13,103),(24,111)),('弹簧座',(8,105),(24,107)),('压簧',(6,98),(24,100)),('笔杆轴环',(6,87),(24,91)),('主动托环',(7,83),(24,84)),('下止挡',(8,79),(24,77)),('下导套',(6,71),(24,70)),('软笔尖',(1,55),(24,58))]:
        zax.annotate(label,xy=target,xytext=origin,fontsize=9,arrowprops=dict(arrowstyle='-',lw=.65,color=green))
    dim(zax,(-34,71),(-34,117),'导套距 46',-1.5)
    zax.text(-29,62,'笔杆 Ø10\n摇臂半径 6\n压框行程 6.71',fontsize=9,linespacing=1.5)
    zax.text(-29,47,'纸面  Z = 51.1',fontsize=9)
    fig.text(.05,.046,'R1     ·     机构审阅稿     /     抽屉轨为分层包络，紧固、限位开关及走线需按到货尺寸细化。',fontsize=10,color=green)
    fig.savefig(out/'layout.png',dpi=130);fig.savefig(out/'layout.pdf');plt.close(fig)


def coupon():
    trace=np.genfromtxt(out/'stroke.csv',delimiter=',',names=True);levels=np.genfromtxt(out/'levels.csv',delimiter=',',names=True)
    fig=plt.figure(figsize=(12.6,7.7),facecolor='#fcfcfa')
    fig.text(.06,.914,'R1    /    软笔提按试条',fontsize=21,weight='bold')
    fig.text(.06,.858,'动态模型：4 mm/s，50 Hz 驱动；静态区间：20,000 组设定公差。所示墨迹由假定笔尖曲线推算。',fontsize=11)
    a,b,c=[fig.add_axes(r) for r in ([.08,.57,.85,.21],[.08,.13,.39,.29],[.56,.13,.37,.29])]
    t=trace['s'];x=trace['x_mm'];mask=(t>=.4)&(t<=3.4);half=trace['width_mm']*.5
    a.fill_between(x[mask],-half[mask],half[mask],color=ink);a.set(xlim=(0,12),ylim=(-.75,.75),ylabel='mm',xlabel='沿笔画距离 / mm')
    a.set_title('01    轻 → 重 → 轻    /    12 mm 连续行笔',fontsize=12,loc='left')
    b.plot(t,trace['normal_N'],color=green,lw=2);b.axhline(.055,color=red,ls=':');b.set(xlim=(0,3.75),ylim=(0,1),ylabel='N',xlabel='时间 / s')
    b.set_title('02    接触力随时间变化',loc='left',fontsize=12)
    for u in levels[2:]:
        col=red if u['us'] in LEVELS else '#9aacaf'
        c.plot([u['us']]*2,[u['w05_mm'],u['w95_mm']],color=col,lw=5,alpha=.65)
        c.scatter(u['us'],u['w50_mm'],color=col,s=40,edgecolor='white',zorder=3)
    c.set(ylabel='预测宽度 / mm',xlabel='脉宽 / µs',ylim=(.2,1.2),xticks=list(range(1550,1901,50)))
    c.set_title('03    中位数与 5–95 分位   /   橙色为三主档',fontsize=12,loc='left')
    for ax in [a,b,c]:ax.grid(axis='y',color=light);ax.set_axisbelow(True)
    fig.savefig(out/'coupon.png',dpi=130);plt.close(fig)

if __name__=='__main__':sheet();coupon()
