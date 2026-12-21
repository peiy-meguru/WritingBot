"""Discrete spacing & stock with HiGHS, then locate the belt planes with Cassowary."""
from functools import lru_cache
from itertools import product
from math import hypot, pi
from pathlib import Path
import json
import kiwisolver as kiwi
from scipy.optimize import milp, Bounds, LinearConstraint
from .geometry import PITCH_R
from .omega import R, GRIP, tangent

TRAVEL=(300,250)
SPAN=tuple(s+60 for s in TRAVEL)  # 30 mm from the wheel axis to either grip at full travel


def candidates():
    for i in range(36,56):
        h=i/2
        corners=list(product((-.3,.3),(h-.3,h+.3),(R-.15,R+.15)))
        path=[tangent(*p) for p in corners]
        yield dict(h=h, min_teeth=min(8*a/pi for a,_ in path),
                   max_extra=max(e for _,e in path),
                   # d can cross zero: bound the flange clearance also at d=0.
                   gap=h-.3-11-7.5)


def select(stock=1000):
    rows=list(candidates())
    # One spacing for both jigs, two integer cuts in 5 mm increments. Minimize
    # stock first, then maximize worst wrap. The unused roll must cover four jaws.
    def v(key):return [r[key] for r in rows]
    ones=[1]*len(rows);zeros=[0]*len(rows)
    constraints=[LinearConstraint(ones+[0,0],1,1),LinearConstraint(v('min_teeth')+[0,0],6),
                 LinearConstraint(v('gap')+[0,0],1),LinearConstraint(zeros+[5,5],0,stock-4*GRIP)]
    for span,cut in zip(SPAN,([5,0],[0,5])):
        constraints.append(LinearConstraint([-e for e in v('max_extra')]+cut,span+2*GRIP+5))
    res=milp([-r['min_teeth'] for r in rows]+[10,10],integrality=1,
             bounds=Bounds(0,ones+[stock//5]*2),constraints=constraints)
    if res.status==2:raise ValueError('no feasible spacing and pair of cuts')
    if not res.success:raise RuntimeError(res.message)
    choice=rows[res.x[:-2].argmax()]
    return dict(**choice,cut=[5*round(x) for x in res.x[-2:]],span=SPAN)


def locate(h,deck=121,web=105):
    # Coordinates are global Y for the X drive and global Z for the Y drive.
    variables={name:kiwi.Variable(name) for name in 'cx ix x1 x2 cz iz z1 z2'.split()}
    cx,ix,x1,x2,cz,iz,z1,z2=variables.values()
    s=kiwi.Solver()
    for c in [ix-cx==h,x1==cx-PITCH_R,x2==ix+R,cz-iz==h,z1==cz+PITCH_R,z2==iz-R,
              z2==deck+1.5, z1+5.5<=deck+44, x1>=web-21,x2<=web+21,
              cx-8-14>=57+2, ix+11<=153-2, (cx==web-15)|kiwi.strength.weak]:
        s.addConstraint(c)
    s.updateVariables()
    return {name:v.value() for name,v in variables.items()}


@lru_cache(maxsize=1)
def layout():
    opt=select()
    return dict(**opt,**locate(opt['h']))


def report(dest=Path('results/r2s')):
    best=layout()
    required=sum(best['cut'])+4*GRIP
    try:select(required-1)
    except ValueError:pass
    else:raise AssertionError('shorter stock feasible')
    data=dict(solution=best,candidates=list(candidates()),min_stock_mm=required,
              stock_minus_one_infeasible=True,solver='HiGHS / Kiwi Cassowary')
    dest.mkdir(parents=True,exist_ok=True)
    (dest/'constraints.json').write_text(json.dumps(data,indent=2))
    print(best)

if __name__=='__main__':report()
