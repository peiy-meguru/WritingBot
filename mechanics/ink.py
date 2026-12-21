"""Draw only pen traces whose simulated load crossed the ink threshold."""
import numpy as np
from .plots import plt,ink,green,red,out,light
from .contact import width
from matplotlib.collections import LineCollection


def draw(a,r,rr,rc,version='R1',out=out):
    fig=plt.figure(figsize=(13,8),facecolor='#fcfcf9')
    fig.text(.055,.918,version+'   /   引脚驱动的提按与复写',fontsize=21,weight='bold')
    fig.text(.056,.87,'位置与压力取自机电模型，线宽按假设的软笔曲线换算。单位 mm；未模拟洇墨和笔锋方向。',fontsize=11)
    ax=fig.add_axes((.055,.39,.675,.43),facecolor='#fffef8')
    ax.set(xlim=(10,48),ylim=(13,30),aspect='equal');ax.set_axisbelow(True)
    ax.grid(alpha=.4,color=light);ax.spines[:].set_visible(False)
    ax.set_xticks(np.arange(10,49,5));ax.set_yticks([15,20,25,30])
    # Matplotlib linewidths are points, independent of output DPI.
    fig.canvas.draw();scale=ax.get_window_extent().width*72/fig.dpi/38
    xy=np.c_[a.tip_x,a.tip_y];w=width(a.force)
    ok=(w[1:]>0)&(w[:-1]>0)
    line=LineCollection(np.stack((xy[:-1],xy[1:]),axis=1)[ok],colors=ink,linewidths=w[1:][ok]*scale,capstyle='round')
    ax.add_collection(line)
    for i,(lo,med,hi) in enumerate(r['width_q05_50_95_mm']):
        fig.text(.76,.765-i*.077,['轻','中','重'][i]+f'    {med:.2f}',fontsize=15,color=green,weight='bold')
        fig.text(.851,.765-i*.077,f'({lo:.2f} – {hi:.2f})',fontsize=11)
    fig.text(.76,.53,'中位数（5% – 95%）',fontsize=10)
    fig.text(.76,.46,'末行：同笔内连续八档指令',fontsize=11)
    fig.text(.76,.418,f"重 / 轻    {r['width_ratio']:.2f} 倍",fontsize=11)
    bx=fig.add_axes((.08,.095,.43,.20))
    end=a.t[np.flatnonzero(a.force>.055)[-1]]
    m=(a.t>end-4.5)&(a.t<end+.18)&(a.x>31)&(a.y<17)
    t=a.t[m];bx.plot(t-t[0],a.force[m],color=green,lw=1.8,label='法向力')
    bx.set(xlabel='局部时间 / s',ylabel='法向力 / N',ylim=(-.03,1.05),xlim=(0,t[-1]-t[0]))
    bx.set_title('八档扫压的实际响应（仿真）',fontsize=12,loc='left')
    bx.axhline(.055,color=red,lw=.9,ls='--');bx.grid(axis='y',alpha=.25)
    cx=fig.add_axes((.60,.095,.33,.20))
    for res,c,label in ((rr,red,'无补偿'),(rc,green,'有补偿')):
        e=res['waypoint_errors_mm']
        cx.plot(np.arange(1,len(e)+1),e,'o-',ms=4,color=c,label=label)
    cx.set(xlabel='方框顶点序号',ylabel='偏差 / mm',ylim=(0,.37),xticks=range(1,10))
    cx.axhline(.25,color='#829491',ls='--',lw=1);cx.legend(loc='center right',fontsize=9,frameon=False)
    cx.set_title('往返重描同一方框的定位误差',fontsize=12,loc='left')
    fig.savefig(out/'writing.png',dpi=155);plt.close(fig)
    mask=(w>0)|(a.us>1100)
    np.savetxt(out/'writing.csv',np.c_[a.t,a.tip_x,a.tip_y,a.force,w,a.us,a.slide,a['index']][mask],
        delimiter=',',header='seconds,tip_x_mm,tip_y_mm,force_N,width_mm,pulse_us,cage_mm,segment',comments='',fmt='%.6f')
