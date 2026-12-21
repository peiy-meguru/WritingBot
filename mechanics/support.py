"""7-DOF static reduction: platen and two telescoping rails, compliant unilateral rollers."""
from itertools import product
from pathlib import Path
import csv
import numpy as np
from scipy.linalg import solve
from .geometry import X0, WIDTH, HEIGHT

# Stiffness N/mm per station. Downward displacements in mm, rotations scaled by 100 mm.
K=np.array([65.,65.,65.,65.]*2+[85.,85.])
GAPS=(.00,.01)  # residual mismatch after shimming
GRID=(31,9,4)
FMAX=1.2


def equilibrium(x,y,normal,gaps=GAPS,added_kg=0.):
    q=x+X0
    center=150-q
    def table(X,Y):return np.array([1.,(X-center)/100,(Y-105)/100,0,0,0,0])
    def mid(i,X):
        a=np.zeros(7);a[3+2*i:5+2*i]=[1.,(X-150+q/2)/100];return a
    load=(.62+added_kg)*9.81*table(center,105)+normal*table(0,y)
    rows=[]
    for i,Y in enumerate((-10.5,220.5)):
        load+=.10*9.81*mid(i,150-q/2)
        # Two transfer stations 10 mm in from each end of the actual overlap.
        for X in (10,290-q/2):rows.append(mid(i,X))
        for X in (10-q/2,290-q):rows.append(table(X,Y)-mid(i,X))
    rows.extend(table(0,Y) for Y in (49,161))
    A=np.array(rows);g=np.r_[np.zeros(8),gaps]
    for mask in ((1,1),(1,0),(0,1),(0,0)):
        k=K.copy();k[-2:]*=mask
        u=solve((A.T*k)@A,load+A.T@(k*g),assume_a='pos')
        delta=A@u-g
        if any(d*(2*m-1)<-1e-10 for d,m in zip(delta[-2:],mask)):continue
        r=K*delta;r[-2:]=np.maximum(r[-2:],0)
        residual=max(abs(A.T@r-load))
        if residual>1e-8:raise ArithmeticError('support imbalance')
        corners=[table(center+X,Y)@u for X,Y in product((-160,160),(-28,238))]
        return dict(drop_mm=table(0,y)@u,corner_mm=max(corners),pitch_mrad=10*u[1],roll_mrad=10*u[2],
                    bearing_min_N=min(r[:8]),bearing_max_N=max(r[:8]),wheel0_N=r[8],wheel1_N=r[9],
                    residual_N=residual)
    raise ArithmeticError('no admissible contact set')


def prepare(out=Path('out'),dest=Path('results'),gaps=GAPS,tag='support',added_kg=0.):
    rows=[]
    for x,y,f in product(*(np.linspace(0,end,n) for end,n in zip((WIDTH,HEIGHT,FMAX),GRID))):
        rows.append(dict(x=x,y=y,load_N=f,**equilibrium(x,y,f,gaps,added_kg)))
    with (dest/(tag+'.csv')).open('w',newline='') as stream:
        w=csv.DictWriter(stream,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    with (out/(tag+'.dat')).open('w') as stream:
        print(*GRID,WIDTH,HEIGHT,FMAX,file=stream)
        for r in rows:print(r['drop_mm'],file=stream)
    # Check interpolated deflection away from the solved points, including active-set changes.
    from scipy.interpolate import RegularGridInterpolator
    interp=RegularGridInterpolator(tuple(np.linspace(0,e,n) for e,n in zip((WIDTH,HEIGHT,FMAX),GRID)),
                                   np.array([r['drop_mm'] for r in rows]).reshape(GRID))
    query=np.random.default_rng(178).random((180,3))*[WIDTH,HEIGHT,FMAX]
    error=abs(interp(query)-[equilibrium(*p,gaps,added_kg)['drop_mm'] for p in query])
    result={key:[float(min(r[key] for r in rows)),float(max(r[key] for r in rows))] for key in rows[0]}
    result.update(gaps_mm=gaps,solves=len(rows),max_interpolation_error_mm=float(max(error)),
                  both_free=sum(r['wheel0_N']==0 and r['wheel1_N']==0 for r in rows),
                  one_free=sum((r['wheel0_N']==0)!=(r['wheel1_N']==0) for r in rows))
    return result

if __name__=='__main__':print(prepare())
