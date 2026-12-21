"""Cut a set of R2S frame blanks out of two 450 x 350 plywood sheets."""
import csv
from itertools import combinations
from math import ceil
from pathlib import Path
from .r2cad import parts
from .plots import plt, patches, green, ink, light

DEST=Path('results/r2s')
WIDTH,HEIGHT,KERF,EDGE=450,350,2,5


def nest():
    model={p.label:p for p in parts(148.5,105,1700,single=True)}
    rows=[]
    def strip(page,x,y,names):
        for name in names:
            thickness,w,l=sorted(model[name].size)
            for i in range(ceil(thickness/5)):
                rows.append((page,len(rows)+1,name,i+1,x,y,ceil(l),ceil(w),round(l,3),round(w,3),thickness))
                y+=ceil(w)+KERF
        return y
    def turn():
        row=rows[-1]
        rows[-1]=(*row[:6],row[7],row[6],*row[8:])
    strip(1,EDGE,EDGE,['platen'])
    strip(1,327,EDGE,['tie']);turn()
    strip(1,EDGE,273,['X-foot1','X-foot2'])
    rows[-1]=(*rows[-1][:4],419,EDGE,*rows[-1][6:]);turn()
    strip(1,307,273,['Y-mount'])
    strip(1,371,273,[f'stool{i}.{j}' for i in range(2) for j in range(2)])
    # Put the widest batten at the bottom, freeing a continuous strip on the right.
    strip(2,EDGE,EDGE,['foot0','foot1','web0','web1','flange0','flange1','Y-rib',
                       'Y-neck','X-cleat1','X-cleat2','X-rib'])
    y=strip(2,357,EDGE,['pillar0','pillar1'])
    strip(2,357,y,['X-block0','X-tab0','X-tab1'])
    strip(2,403,y,['X-jaw0','X-jaw1','X-back0','X-back1','Y-end1','Y-jaw0','Y-jaw1','Y-back'])
    strip(2,357,299,['Y-end0'])
    for page,num,name,layer,x,y,w,h,*_ in rows:
        assert EDGE<=x<=WIDTH-EDGE-w and EDGE<=y<=HEIGHT-EDGE-h,(name,x,y,w,h)
    for a,b in combinations(rows,2):
        if a[0]==b[0]:
            assert any(m[k]+m[k+2]+KERF<=n[k] for m,n in ((a,b),(b,a)) for k in (4,5)), (a,b)
    return rows


def main():
    rows=nest()
    DEST.mkdir(exist_ok=True,parents=True)
    with (DEST/'cutting.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f)
        writer.writerow('sheet id cad_part ply x y blank_X blank_Y final_long final_short bonded_thickness'.split())
        writer.writerows(rows)
    area=sum(r[6]*r[7] for r in rows)
    # Primary crosscuts from one retail sheet. Keep a full rectangular remnant.
    stock_length=920
    assert 2*(HEIGHT+KERF)<=stock_length
    with (DEST/'stock.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f)
        writer.writerow(['sheet','origin_y','width','height','kerf_after','used_mm2'])
        for i in range(2):
            writer.writerow([i+1,i*(HEIGHT+KERF),WIDTH,HEIGHT,KERF,sum(r[6]*r[7] for r in rows if r[0]==i+1)])
        writer.writerow(['remnant',2*(HEIGHT+KERF),WIDTH,stock_length-2*(HEIGHT+KERF),0,0])
    fig,axes=plt.subplots(2,1,figsize=(8,13),layout='constrained')
    for j,ax in enumerate(axes,1):
        ax.set(xlim=(0,WIDTH),ylim=(HEIGHT,0),aspect='equal',facecolor='#f4f5f2')
        ax.set_title(['01   纸台、系梁、轨座及支撑','02   底脚、箱梁、随动筋、立柱与端夹'][j-1],loc='left',color=ink)
        for page,n,name,i,x,y,w,h,*_ in rows:
            if j!=page:continue
            ax.add_patch(patches.Rectangle((x,y),w,h,facecolor=light if i%2 else '#f1d9c4',ec=green,lw=.8))
            label=f'{n:02d}   {name}    {w}×{h}' if max(w,h)>100 else f'{n:02d}'
            ax.text(x+w/2,y+h/2,label,fontsize=min(9,min(w,h)*.92),ha='center',va='center',rotation=90 if h>w else 0)
    fig.suptitle(f'R2S    /    木件下料   ·   450 × 350 × 5 mm   /   2 张\n{len(rows)} 块毛坯    分板利用率 {area/(2*WIDTH*HEIGHT):.1%}    锯缝 2 mm    边距 ≥ 5 mm    编号见 cutting.csv',fontsize=13)
    fig.savefig(DEST/'cutting.png',dpi=150)
    plt.close(fig)
    print(len(rows),'blanks, area mm2',area)


if __name__=='__main__':main()
