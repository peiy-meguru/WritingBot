"""R2: analytical pitch path for an inverted moving-rack drive. Distances in mm."""
from itertools import product
from math import asin, atan2, degrees, hypot, pi, sqrt, cos, sin
from .geometry import PITCH_R

D,H,R=19.,10.5,11.5
SPAN=(400.,350.)
CUT=(480.,430.)
GRIP=20.
PEN_EXTENSION=.24  # beyond the R1 collar datum on R2S only


def tangent(d=D,h=H,r=R):
    s=PITCH_R+r
    a=atan2(h,d)+asin(s/hypot(d,h))
    straight=sqrt(d*d+h*h-s*s)
    # Each end contributes one inclined section, one idler and half the pulley.
    return a, straight+s*a-d


def spacing():
    from .constraints import layout
    return layout()['h']


def audit(single=False):
    dx,dy,span,cut,count=D,H,SPAN,CUT,2
    if single:
        from .constraints import layout
        sol=layout()
        dx,dy,span,cut,count=0,sol['h'],sol['span'],sol['cut'],1
    rows=[]
    for d,h,r in product((dx-.3,dx+.3),(dy-.3,dy+.3),(R-.15,R+.15)):
        a,extra=tangent(d,h,r)
        rows.append(dict(d=d,h=h,r=r,teeth=8*count*a/pi,extra_mm=count*extra,
                         clearance_mm=hypot(d,h)-11-7.5))
    a,extra=tangent(dx,dy)
    worst=max(t['extra_mm'] for t in rows)
    # Hard travel limits q=0..300, y=-20..230 (include switch overrun).
    margin=min((span[0]-300)/2,(span[1]-250)/2)-dx-.3-11
    minimum=min(t['teeth'] for t in rows)
    reserve=[l-s-2*GRIP-worst for l,s in zip(cut,span)]
    return dict(wrap_deg=degrees(count*a),teeth=8*count*a/pi,worst_teeth=minimum,
                cut_mm=cut,installed_mm=[s+count*extra+2*GRIP for s in span],
                tolerance_reserve_mm=reserve,offcut_mm=1000-sum(cut),grip_liners_mm=4*GRIP,final_spare_mm=1000-sum(cut)-4*GRIP,end_margin_mm=margin,
                passed=minimum>=6 and margin>=5 and min(reserve)>=(5 if single else 0) and sum(cut)+4*GRIP<=1000
                       and min(t['clearance_mm'] for t in rows)>0,corner_cases=rows)


def contour(left,right,single=False):
    """Exact inner/outer profiles. Each tuple is a line or three-point circular arc."""
    dx,dy=(0,spacing()) if single else (D,H)
    a,_=tangent(dx,dy)
    def side(t):
        # t positive towards the toothed wheel's outside, so reverse bends shrink.
        r=R-t
        def roller(b):return (dx-r*sin(b),-dy-r*cos(b))
        def pinion(b):return ((PITCH_R+t)*sin(b),(PITCH_R+t)*cos(b))
        def flip(p):return (-p[0],p[1])
        start=(left,-dy-r);end=(right,-dy-r)
        if single:
            return [((left,PITCH_R+t),pinion(0)),(pinion(0),pinion(a/2),pinion(a)),
                    (pinion(a),roller(a)),tuple(roller(b) for b in (a,a/2,0)),(roller(0),end)]
        return [(start,flip(roller(0))),tuple(flip(roller(b)) for b in (0,a/2,a)),
                (flip(roller(a)),pinion(-a)),(pinion(-a),pinion(0),pinion(a)),
                (pinion(a),roller(a)),tuple(roller(b) for b in (a,a/2,0)),(roller(0),end)]
    top,low=side(.5),side(-.5)
    return [*top,(top[-1][-1],low[-1][-1]),*(s[::-1] for s in reversed(low)),(low[0][0],top[0][0])]
