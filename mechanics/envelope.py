"""Continuous XY envelope test. Only rigid group translations enter the inequalities."""
from itertools import combinations
import math
from .geometry import assembly, WIDTH, HEIGHT, LEVELS, LIFT, X0, Y0, LIMITS, PITCH_R, GUIDE_CLEARANCE, PAPER, ARM, STOP, DEG_US, CENTER

# direction cosines of the translations vs requested paper x, y
FLOW={'fixed':(0,0),'table':(-1,0),'halfX':(-.5,0),'halfY':(0,.5),
      **{g:(0,1) for g in ('head','sense','cage','nib','spring','crank')}}


def bounds(part):
    if not part.angle:
        return part.lo,part.hi
    c=abs(math.cos(math.radians(part.angle))); s=abs(math.sin(math.radians(part.angle)))
    a,b,h=part.size
    dims=(a*c+h*s,b,a*s+h*c)
    return tuple(tuple(p+sign*d/2 for p,d in zip(part.mid,dims)) for sign in (-1,1))


TRAVEL_BOX=tuple((a-origin,b-origin) for (a,b),origin in zip(LIMITS,(X0,Y0)))+((0.,0.),)


def interference(a,b):
    if a.group==b.group:
        return False
    # Coaxial plunger inside annuli. Bore clearances are explicit, not a blanket group exception.
    if a.kind==b.kind=='z' and a.mid[:2]==b.mid[:2] and FLOW[a.group]==FLOW[b.group]:
        if max(a.hole-b.size[0]/2,b.hole-a.size[0]/2)>=0:
            return False
    # Contact of round roller tip and slot is checked in local slot coordinates.
    (l,h),(m,n)=bounds(a),bounds(b)
    for i,(start,end) in enumerate(TRAVEL_BOX):
        rate=FLOW[a.group][i]-FLOW[b.group][i] if i<2 else 0
        if h[i]+max(rate*start,rate*end)<=m[i]+1e-7 or l[i]+min(rate*start,rate*end)>=n[i]-1e-7:
            return False
    return True


def audit(assembly=assembly,belt_cut=None):
    checks=set(); errors=[]
    for us in range(LIFT,1901,5):
        parts=assembly(0,0,us)
        for a,b in combinations(parts,2):
            if a.group==b.group: continue
            key=(a.label,b.label)
            if us!=LIFT and not ({a.group,b.group} & {'crank','cage','nib','spring','sense'}): continue
            checks.add(key)
            if interference(a,b): errors.append([us,*key])
    return dict(xy_limits_mm=TRAVEL_BOX[:2],poses=171,distinct_pairs=len(checks),hits=len(errors),first=errors[:10],
        margins_mm=[X0-LIMITS[0][0],LIMITS[0][1]-WIDTH-X0,Y0-LIMITS[1][0],LIMITS[1][1]-HEIGHT-Y0],
        min_adjacent_overlap_mm=[300-(X0+WIDTH)/2,250-(Y0+HEIGHT)/2],
        belt_cut_mm=belt_cut or [2*d+32+50 for d in (354,302)])


def load(peak):
    # Assumed output at 510 half-steps/s, after derating. No holding torque substituted.
    pull=.014*.82*1000/PITCH_R
    # kg, breakaway N, peak opposing cable N
    axes={}
    for name,mass,static,wire in [('X',.72,.86,0),('Y',.38,.56,.12)]:
        rest=mass*.08+.35*peak+wire
        axes[name]=dict(available_N=pull,demand_N=static+rest,margin=pull/(static+rest),
                        max_breakaway_N=pull/1.5-rest,margin_with_2N_drag=pull/(2+rest))
    # Euler-Bernoulli strip across Y, point load on 30 mm effective board width.
    # Upper bound in simple-support approximation includes board self-weight on strip.
    def sag(L):
        b=30.; h=5.; I=b*h**3/12; E=2600.
        w=650*9.81*b*h/1e9
        return peak*L**3/(48*E*I)+5*w*L**4/(384*E*I)
    # Bound friction from off-center loading of a T carriage with two contact edges.
    # e <= 26 mm to crank pin, effective separation 22 mm; ignore restoring spring moment.
    guide={}
    for mu in (.15,.3,.45):
        jam=2*mu*26/22
        guide[str(mu)]=dict(wedge_index=jam,
            required_Nm=(2.5*(peak+.2)*ARM/1000/(1-jam) if jam<1 else None))
    return dict(axes=axes,slide_friction=guide,center_sag_mm=dict(bare=sag(231),supported=sag(112)),
                backlash_deg_at_025mm=.25*360/32,
                tip_lateral_play_mm=GUIDE_CLEARANCE*(1+2*(71-PAPER)/46),
                permissible_total_gear_lash_deg=(.25-GUIDE_CLEARANCE*(1+2*(71-PAPER)/46))*360/32,
                stop_margin_mm=STOP-ARM*math.sin(math.radians((1900-CENTER)*DEG_US+3.0)),
                min_servo_Nm=guide['0.15']['required_Nm'])
