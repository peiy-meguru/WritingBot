"""Contact and tolerance study. Every empirical coefficient below is a design assumption."""
import csv
from itertools import product
from math import copysign, sin, radians, pi
import numpy as np
from scipy.optimize import least_squares
from .geometry import ARM, CENTER, DEG_US, LIFT, LEVELS, STOP

KS, KN = .23, 1.30             # N/mm
BIAS, DRAG = .16, .025         # N, weight + spring preload; dry friction
RATE, LAG = 290., .034         # degree/s, seconds
DT = .0005

def width(force):
    # Placeholder nib law, not a measurement. Refit with pressure coupons.
    return np.where(force>.055, .10+1.16*force**.85, 0.)


def contact(d, e, ks, kn, bias):
    """d positive down, e positive for high paper. Collar can only rest on lift ring."""
    z=np.minimum(d,(bias+ks*d-kn*e)/(ks+kn))
    return np.maximum(kn*(z+e),0.), np.maximum(d-z,0.), np.maximum(-e-z,0.)


def equilibrium(us, e=0., friction=0.):
    # Unknowns: horn angle, cage, pen, nib force, ring reaction. Unilateral contact.
    target=radians(DEG_US*(us-CENTER))
    def residual(u):
        angle,d,z,f,reaction=u
        return [angle-target, d-ARM*sin(angle),
                BIAS+KS*(d-z)-friction-f-reaction,
                f-KN*max(0.,z+e),min(reaction,d-z)]
    start=ARM*sin(target)
    seed=[target,start,min(0.,start),max(.01,KS*start),max(.01,-start*.05)]
    sol=least_squares(residual,seed,bounds=([-1,-5,-5,0,0],[1,STOP,4,3,3]),
                      ftol=1e-13,gtol=1e-14,xtol=1e-13)
    if not sol.success or max(abs(sol.fun))>5e-7:
        raise ArithmeticError((us,e,sol.message,sol.fun))
    return sol.x


def study(n=20000,seed=232,height=.2,angle_error=1.3):
    rng=np.random.default_rng(seed)
    # Uniform design intervals; not probabilities of real product failure.
    bounds=[(-angle_error,angle_error),(-height,height),(.212,.248),(1.1,1.5),(.145,.175),(-DRAG,DRAG)]
    samples=np.array([rng.uniform(lo,hi,n) for lo,hi in bounds])
    corners=np.array(list(product(*bounds))).T
    rows=[]
    for us in [LIFT,*range(1500,1901,50)]:
        def draw(a):
            err,h,ks,kn,b,fr=a
            d=np.minimum(STOP,ARM*np.sin(np.radians((us-CENTER)*DEG_US+err)))
            return contact(d,h,ks,kn,b+fr)
        f,comp,clear=draw(corners)
        forces,_,_=draw(samples)
        w=width(forces)
        _,d,z,force,reaction=equilibrium(us)
        for h,fr in product([-height,0,height],[-DRAG,DRAG]):
            _,dc,zc,fc,rc=equilibrium(us,h,fr)
            analytic=contact(dc,h,KS,KN,BIAS-fr)[0]
            if abs(fc-analytic)>1e-6 or rc<0 or zc>dc+1e-6:
                raise AssertionError('contact solver mismatch')
        rows.append(dict(us=us,cage_mm=d,pen_mm=z,nom_N=force,lo_N=f.min(),hi_N=f.max(),
            max_spring_extra_mm=comp.max(),min_clear_mm=clear.min(),
            w05_mm=np.percentile(w,5),w50_mm=np.median(w),w95_mm=np.percentile(w,95)))
    return rows


def sweep(path, playback=None, duration=3.75, moving=(.4,3.4)):
    # 50 Hz sample-and-hold, 0.5 ms rigid pen time step, semi-implicit Euler.
    # One continuous 12 mm pressure coupon, then lift during the final dwell.
    rng=np.random.default_rng(111)
    angle=(LIFT-CENTER)*DEG_US
    z=ARM*sin(radians(angle)); velocity=0.; target=angle
    t_profile=[0,.18,.20,.60,1.10,1.55,1.95,2.40,2.95,3.40,3.42,3.75]
    u_profile=[LIFT,LIFT,1550,1550,1700,1900,1900,1700,1550,1550,LIFT,LIFT]
    mass=.012; visc=.0038; peak=0.; missing=0.; trace=[]
    for i in range(round(duration/DT)+1):
        t=i*DT
        if playback:
            x,us=playback(t)
        else:
            x=4*min(3.,max(0.,t-.4))
            if i%40==0: us=round(float(np.interp(t,t_profile,u_profile))/50)*50
        if i%40==0:
            wanted=(us+rng.uniform(-5.,5.)-CENTER)*DEG_US
            target=max(wanted-.75,min(wanted+.75,target))
        angle+=np.clip((target-angle)/LAG,-RATE,RATE)*DT
        cage=min(STOP,ARM*sin(radians(angle)))
        e=.12*sin(x*2*pi/9)+.055*sin(x*2*pi/1.7)
        force=KN*max(0.,z+e)
        net=BIAS+KS*(cage-z)-force-visc*velocity
        free=velocity+1000*net*DT/mass
        velocity=copysign(max(0.,abs(free)-1000*DRAG*DT/mass),free)
        z+=velocity*DT
        if z>cage:
            z=cage; velocity=min(velocity,0.)
        force=KN*max(0.,z+e)
        peak=max(peak,force)
        if moving[0]<=t<=moving[1] and force<.055: missing+=1
        if i%10==0:
            trace.append([t,x,us,angle,cage,z,e,force,float(width(force))])
    with path.open('w',newline='') as f:
        writer=csv.writer(f)
        writer.writerow('s x_mm us angle_deg cage_mm pen_mm height_mm normal_N width_mm'.split())
        writer.writerows([[round(v,6) for v in row] for row in trace])
    return dict(peak_N=peak,dropout_ms=missing*DT*1000,final_clear_mm=-e-z,
                max_width_mm=max(row[-1] for row in trace))
