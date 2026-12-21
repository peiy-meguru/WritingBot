"""R1. All dimensions in mm; right-handed CAD, x along paper, z upwards."""
from dataclasses import dataclass, replace
from math import radians, sin, cos, pi

WIDTH, HEIGHT = 297., 210.
X0, Y0 = 1.5, 20.
TRAVEL = (300., 250.)
LIMITS = ((0.5, 299.5), (2., 248.))
PAPER = 51.1
PITCH_R = 16*2/(2*pi)
ARM = 6.
STOP = 3.70
LIFT = 1050
LEVELS = (1550, 1700, 1900)
CENTER = 1500
DEG_US = .08
GUIDE_CLEARANCE = .10  # diametral fit to a smooth sleeve, not raw pen diameter

def throw(us):
    return min(STOP, ARM*sin(radians((us-CENTER)*DEG_US)))

@dataclass(frozen=True)
class Part:
    label: str
    group: str
    kind: str
    lo: tuple
    hi: tuple
    color: str
    hole: float = 0.   # radius of concentric bore for cylindrical parts
    angle: float = 0.  # rotation about Y through center for the crank

    drill: tuple = ()  # through a box: axis, radius, global Z of center line

    def finger_profile(self):
        # Thin preformed cantilever: y/z section from free end to fixed root.
        # Vertical deflection is proportional to 1 - (3t-t^3)/2, t measured from tip.
        y0,z0=self.lo[1:]; y1,z1=self.hi[1:]; h=.08
        bottom=[(y0+t*(y1-y0),z0+(z1-z0-h)*(3*t-t**3)/2) for t in (i/12 for i in range(13))]
        return bottom+[(y,z+h) for y,z in reversed(bottom)]

    @property
    def size(self):
        return tuple(b-a for a,b in zip(self.lo,self.hi))

    @property
    def mid(self):
        return tuple((a+b)/2 for a,b in zip(self.lo,self.hi))

WOOD='#c59c68'; STEEL='#92a5ac'; FIX='#325569'; PEN='#11625e'; DRIVE='#cc6338'; INK='#252e3a'


def assembly(x=148.5, y=105., us=1700, indent=None, extension=0.):
    """x,y are material coordinates, not motor positions. Zero at near left of sheet."""
    if not (0<=x<=WIDTH and 0<=y<=HEIGHT and LIFT<=us<=1900):
        raise ValueError('outside R1 working envelope')
    q=x+X0
    v=y+Y0
    d=throw(us)
    if indent is None:
        indent=min(d, (.16+.23*d-1.3*extension)/(1.3+.23))
    parts=[]
    def box(name,g,x1,y1,z1,x2,y2,z2,color=STEEL,rot=0,drill=()):
        parts.append(Part(name,g,'box',(x1,y1,z1),(x2,y2,z2),color,angle=rot,drill=drill))
    def tube(name,g,axis,start,end,a,b,r,color=STEEL,bore=0):
        # a,b denote the other two coordinates in XYZ order.
        i='xyz'.index(axis)
        lo=[a-r,b-r]; hi=[a+r,b+r]
        lo.insert(i,start); hi.insert(i,end)
        parts.append(Part(name,g,axis,tuple(lo),tuple(hi),color,bore))
    def ring(name,g,z,h,r,bore,color):
        tube(name,g,'z',z,z+h,0,y,r,color,bore)

    box('base','fixed',-325,-70,0,325,280,4,WOOD)
    for i,a in enumerate((-28,225.5)):
        # Nested slide sections are clearance envelopes, not bearing profiles.
        for j,(t,w,h) in enumerate(((0,4.5,40),(4.5,4,34),(8.5,4,28))):
            low=a+t if i==0 else a+12.5-t-w
            box(f'X{i+1}.{j}',('fixed','halfX','table')[j],-q*j/2,low,4+(40-h)/2,
                300-q*j/2,low+w,44-(40-h)/2, [FIX,STEEL,PEN][j])
        b=-15.5 if not i else 215.5
        box(f'X-cleat{i+1}','table',-q,b,28,300-q,b+10,46,WOOD)
        b=-38 if not i else 238
        box(f'X-foot{i+1}','fixed',0,b,4,300,b+10,25,WOOD)
    box('platen','table',-10-q,-28,46,310-q,238,51,WOOD)
    box('A4','table',-x,0,51,WIDTH-x,HEIGHT,PAPER,'#fbfaf5')
    for i,a in enumerate((49,161)):
        tube(f'support{i}','fixed','y',a-2.5,a+2.5,0,38,8,STEEL,2.5)
        tube(f'axle{i}','fixed','y',a-8,a+8,0,38,2.5,FIX)
        for j,t in enumerate((a-8,a+3)):
            box(f'stool{i}.{j}','fixed',-8,t,4,8,t+5,43,WOOD,drill=('y',2.55,38))
    # Belt represented at pitch line. Cut ends are anchored to the drive clamp.
    r=PITCH_R
    rim=r-.5  # 1 mm equivalent belt, centered on the pitch line
    for i,a in enumerate((-177,177)):
        if not i:
            box('X-pad','fixed',-194,80,4,-160,115,6,WOOD)
            tube('X-motor','fixed','z',6,25,a,105-8,14,FIX)
            tube('X-shaft','fixed','z',25,35,a,105,2.5)
        else:
            tube('X-post','fixed','z',4,39,a,105,2.5)
        tube('X-wheel'+str(i),'fixed','z',25.5,39.5,a,105,rim,DRIVE,2.5)
    for i,b in enumerate((105-r,105+r)):
        box(f'X-belt{i}','fixed',-177,b-.5,30,177,b+.5,36,INK)
    box('X-clamp','table',143-q,105+r+.5,30,157-q,105+r+5,46,DRIVE)
    for i,a in enumerate((-67,248)):
        box(f'pillar{i}','fixed',26.5,a,4,46.5,a+24,70,WOOD)
    box('electronics-keepout','fixed',-305,-65,4,-150,-33,36,FIX)
    box('bridge','fixed',26.5,-67,70,46.5,272,114,WOOD)
    for i,(a,b,h) in enumerate(((22,26.5,40),(18,22,34),(14,18,28))):
        box(f'Y.{i}',('fixed','halfY','head')[i],a,v*i/2-20,92-h/2,b,230+v*i/2,92+h/2,[FIX,STEEL,PEN][i])
    for i,a in enumerate((-48,254)):
        box(f'Y-bracket{i}','fixed',26.5,a-12,114,30,a+12,148,FIX,drill=('x',2.6,131))
        tube(f'Y-wheel{i}','fixed','x',12,26,a,131,rim,DRIVE,2.5)
        tube(f'Y-shaft{i}','fixed','x',20 if not i else 12,30,a,131,2.5)
        if not i:
            tube('Y-motor','fixed','x',30,49,a,131+8,14,FIX)
    for i,b in enumerate((131-r,131+r)):
        box(f'Y-belt{i}','fixed',14,-48,b-.5,20,254,b+.5,INK)
    # Set the entire Y drive outboard to clear the captured pressure slide.
    for i,p in enumerate(parts):
        if p.label.startswith(('pillar','bridge','Y.','Y-')):
            parts[i]=replace(p,lo=(p.lo[0]+7,*p.lo[1:]),hi=(p.hi[0]+7,*p.hi[1:]))
    box('plate','head',17,y-6,66,21,y+36,121,FIX)
    box('Y-clamp','head',17,y+2,121,27,y+16,130.5-r,DRIVE)
    for i,z in enumerate((68,114)):
        ring('guide'+str(i),'head',z,6,8,5+GUIDE_CLEARANCE/2,PEN)
        box('guide-ear'+str(i),'head',7,y-2,z,17,y+5,z+6,PEN)
    ring('up-stop','head',112.5,1.5,9,5.5,PEN)
    # Insulated root on the plate. The flush conductive patch is a finish on the seat.
    box('contact-root','head',-3,y+19.25,110,17,y+23,114,FIX)
    for i,a in enumerate((-1.6,1.6)):
        parts.append(Part(f'finger{i}','sense','leaf',(a-.6,y+7.25,max(110.5,108.1-d)),
                          (a+.6,y+19.25,112.43),'#d0a449'))
    # A lower stop ring and spine prevent the tray reaching the lower bushing.
    ring('stop','head',83.1-STOP-2,2,9,5.5,FIX)
    box('stop-ear','head',8,y-2,83.1-STOP-2,17,y+4,83.1-STOP,FIX)
    # Captive T-slide, open from above for assembly. 0.10 mm running gap each side.
    box('slider-back','head',15.1,y-4.1,80,17,y+4.1,112,FIX)
    for i,(side,lip) in enumerate(((-5.5,-4.1),(4.1,1.9))):
        box(f'slider-side{i}','head',9.5,y+side,80,17,y+side+1.4,112,FIX)
        box(f'slider-lip{i}','head',9.5,y+lip,80,10.9,y+lip+2.2,112,FIX)
    # SG90 lies on its side. Pivot at (-15,y-6,97), radius 6.
    box('Z-saddle','head',-35,y-32,87,-13,y+16,91,FIX)
    box('Z-lug','head',-13,y+11,87,17,y+16,91,FIX)
    box('servo','head',-32,y-33,91,-9,y-10,103,'#377bbb')
    tube('spline','head','y',y-10,y-8,-15,97,2.4)
    # Slot follower tab is on the lower half of the 19 mm tall cage.
    theta=(us-CENTER)*DEG_US
    end_x=-15+ARM*cos(radians(theta))
    box('horn','crank',(-15+end_x)/2-4,y-8,95.7-d/2,(-15+end_x)/2+4,y-5,98.3-d/2,DRIVE,theta)
    tube('pin','crank','y',y-5,y+2,end_x,97-d,1,DRIVE)
    for i,z in enumerate((94.5,98.1)):
        box('slot'+str(i),'cage',-13,y-4,z-d,-7.45,y+2.5,z+1.4-d,DRIVE)
    ring('lift','cage',83.1-d,3,9,5.5,DRIVE)
    ring('seat','cage',105.1-d,3,9,5.5,DRIVE)
    # Front loading throat for the collar and spring before inserting the pen.
    box('rear-tie','cage',-3,y+7.6,86.1-d,3,y+10,105.1-d,DRIVE)
    box('web','cage',7.65,y-1.8,83.1-d,11,y+1.8,108.1-d,DRIVE)
    box('shoe','cage',11,y-4,83.1-d,15,y+4,108.1-d,DRIVE)
    box('slot-spine','cage',-9.5,y+2.5,86.1-d,-7.45,y+5,105.1-d,DRIVE)
    ring('collar','nib',86.1-indent,3,7,5,PEN)
    ring('spring-envelope','spring',89.1-indent,16-d+indent,6.7,5.6,'#c99638')
    indent+=extension  # move the pen within the collar, not the spring or stops
    ring('barrel','nib',PAPER+9-indent,136,5,0,INK)
    ring('tip','nib',PAPER-min(indent,0),9-max(indent,0),1.35,0,PEN)
    assert len(set(a.label for a in parts))==len(parts) and all(min(a.size)>0 for a in parts)
    return parts
