"""Nominal B-rep narrow phase plus continuous translation envelopes, in mm."""
from itertools import combinations
import json
from pathlib import Path
from .geometry import WIDTH, HEIGHT, LIFT, CENTER, throw
from .cad import build
from .envelope import audit


def check(x,y,us,build=build):
    model=build(x,y,us)
    parts={p.label:p for group in model.children for p in group.children}
    boxes={n:p.bounding_box() for n,p in parts.items()}
    hits=[]; tests=0
    for a,b in combinations(parts,2):
        aa,bb=boxes[a],boxes[b]
        if any(min(h,k)-max(l,j)<1e-6 for l,h,j,k in zip(aa.min,aa.max,bb.min,bb.max)):
            continue
        tests+=1
        common=parts[a]&parts[b]
        if common and common.volume>1e-6:
            hits.append([a,b,common.volume])
    def gap(a,b): return round(float(parts[a].distance_to(parts[b])),6)
    return dict(x=x,y=y,us=us,bodies=len(parts),boolean_pairs=tests,hits=hits,
                contact_mm=[gap('carrier',f'finger{i}') for i in range(2)],
                pin_mm=gap('carrier','pin'),slider_mm=gap('carrier','slider-lip0'),
                sleeve_mm=gap('guide0','barrel'),lower_mm=gap('carrier','stop'),
                upper_mm=gap('carrier','guide1'))


def run():
    poses=[(0,0,LIFT),(WIDTH,0,1900),(WIDTH,HEIGHT,LIFT),(0,HEIGHT,1900)]
    poses.extend((WIDTH/2,HEIGHT/2,u) for u in (LIFT,CENTER,*range(1550,1901,50)))
    results=[check(*p) for p in poses]
    swept=audit()
    ok=not swept['hits'] and all(not a['hits'] and a['pin_mm']>=.099 and a['slider_mm']>=.099
        and all(abs(v-max(0,2.4+throw(a['us'])))<1e-5 for v in a['contact_mm'])
        and a['sleeve_mm']>=.049 and min(a['lower_mm'],a['upper_mm'])>=.2 for a in results)
    Path('results/interference.json').write_text(json.dumps(dict(passed=ok,boxes=swept,poses=results),indent=2))
    print(len(results),'poses;',sum(a['boolean_pairs'] for a in results),'boolean tests; passed:',ok)
    if not ok: raise SystemExit(1)


if __name__=='__main__':run()
