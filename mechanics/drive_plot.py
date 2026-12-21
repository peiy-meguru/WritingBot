"""Compare the two actual pitch lines, expressed in local drive coordinates."""
from pathlib import Path
import numpy as np
from .plots import plt, patches, green, ink, red, light
from .geometry import PITCH_R
from . import omega
from .constraints import layout


def draw():
    fig,axes=plt.subplots(2,1,figsize=(9,8.2),layout='constrained')
    for single,ax in enumerate(axes):
        d,h=(0,layout()['h']) if single else (omega.D,omega.H)
        a,_=omega.tangent(d,h)
        angle=np.linspace(0,a,100)
        n=np.c_[np.sin(angle),np.cos(angle)]
        pin=PITCH_R*n
        roller=np.array([d,-h])-omega.R*n
        right=np.vstack((pin,roller[::-1],[51,-h-omega.R]))
        left=[[-51,PITCH_R]] if single else right[::-1]*[-1,1]
        path=np.vstack((left,right))
        ax.set(aspect='equal',xlim=(-55,55),ylim=(-36,13))
        ax.axis('off')
        for x,y,r,bore in [(0,0,PITCH_R-.5,2.5)]+[(t,-h,11,4) for t in sorted({-d,d})]:
            ax.add_patch(patches.Circle((x,y),r,facecolor=light if y else '#ffdbba',ec=ink))
            ax.add_patch(patches.Circle((x,y),bore,facecolor='white',ec=ink))
            ax.text(x,y,'608' if y else '16T',ha='center',va='center',fontsize=9)
        ax.plot(*path.T,color=green,lw=4,solid_capstyle='butt')
        for j in (0,-1):
            x,y=path[j];ax.add_patch(patches.Rectangle((x-2,y-1.8),4,3.6,facecolor=red,zorder=5))
        info=omega.audit(single)
        ax.set_title(('R2S    单背轮 S 形' if single else 'R2     双背轮 Ω 形')+
                     f"     /     包角 {info['wrap_deg']:.1f}°     ·     公差下最小包覆 {info['worst_teeth']:.2f} 齿距",loc='left',weight='bold',fontsize=14)
        if single:
            ax.annotate('',(35,PITCH_R),(35,-h-omega.R),arrowprops=dict(arrowstyle='<->',color=red))
            ax.text(37,-13,'36.59 mm',va='center',color=red)
            ax.text(-48,-14,'两轮中心距 20 mm',color=ink)
        else:ax.text(0,-32,'两端夹带等高   /   背轮中心距 38 mm',ha='center')
    fig.suptitle('开口同步带绕法     /     绿色为节线，橙色为移动端夹（直段截短）',fontsize=15)
    fig.savefig(Path('results/r2s/drive.png'),dpi=145)
    plt.close(fig)

if __name__=='__main__':draw()
