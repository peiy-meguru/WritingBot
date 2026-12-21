"""R2 A4 desk fixture. Geometry in mm; belt pitch and idler radii come from omega."""
from pathlib import Path
import json
import sys
from functools import partial
from build123d import Edge, Face, Wire, Solid, Compound, Color, export_step, import_step
from . import geometry as g, omega, envelope, clearance
from .cad import components
from .constraints import layout, report
from .contact import equilibrium

DEST=Path('results/r2')


def parts(x,y,us,indent=None,single=False):
    remove=('base','electronics','X-pad','X-motor','X-shaft','X-post','X-wheel','X-belt','X-clamp',
            'Y-bracket','Y-motor','Y-shaft','Y-wheel','Y-belt','Y-clamp')
    bodies=[p for p in g.assembly(x,y,us,indent,omega.PEN_EXTENSION if single else 0.) if not p.label.startswith(remove)]
    def block(name,lo,hi,group='fixed',color=g.WOOD,drill=()):
        bodies.append(g.Part(name,group,'box',lo,hi,color,drill=drill))
    def tube(name,axis,l,h,a,b,r,bore=0,color=g.STEEL):
        lo=[a-r,b-r];hi=[a+r,b+r]
        lo.insert('xyz'.index(axis),l);hi.insert('xyz'.index(axis),h)
        bodies.append(g.Part(name,'fixed',axis,tuple(lo),tuple(hi),color,bore))
    # Replace the large bed with an H frame clamped to the user's flat work surface.
    for j,t in enumerate((-70,238)):
        block(f'foot{j}',(-36,t,-1),(310,t+42,4))
    block('tie',(-36,-28,-1),(54,238,4))
    block('electronics-keepout',(65,-70,4),(220,-38,36),color=g.FIX)
    # A box beam instead of a solid 20 x 44 timber.
    bodies=[p for p in bodies if p.label!='bridge']
    for j,t in enumerate((33.5,48.5)):
        block(f'web{j}',(t,-67,70),(t+5,272,114))
    for j,t in enumerate((70,109)):
        block(f'flange{j}',(38.5,-67,t),(48.5,272,t+5))
    q=x+g.X0
    if single:
        sol=layout()
        block('X-rib',(-50-q,99,41),(350-q,111,46),'table')
        block('Y-neck',(21,y,106),(25,y+250,113),'head')
        block('Y-rib',(21,y-50,113),(33,y+300,121),'head')
        for j,(t,c) in enumerate(((-50-q,sol['x1']),(330-q,sol['x2']))):
            block(f'X-tab{j}',(t,min(c-5.5,99),36),(t+20,max(c+6.5,111),41),'table')
            # Mate cut-off belt teeth on the +Y side. The opposite cheek backs the belt.
            block(f'X-pad-teeth{j}',(t,c+.5,29),(t+20,c+1.5,35),'table',g.INK)
            block(f'X-jaw{j}',(t,c+1.5,28),(t+20,c+6.5,36),'table',g.DRIVE)
            block(f'X-back{j}',(t,c-5.5,28),(t+20,c-.5,36),'table',g.DRIVE)
        for j,(t,z) in enumerate(((y-50,sol['z1']),(y+280,sol['z2']))):
            block(f'Y-end{j}',(21,t,121),(26,t+20,z+5.5),'head',g.DRIVE)
            # At the low end the rib itself is the backing plate.
            block(f'Y-pad-teeth{j}',(26,t,z-1.5),(32,t+20,z-.5),'head',g.INK)
            if not j:block('Y-back',(26,t,z-6.5),(33,t+20,z-1.5),'head',g.DRIVE)
            block(f'Y-jaw{j}',(26,t,z+.5),(33,t+20,z+5.5),'head',g.DRIVE)
    else:
        block('X-rib',(-70-q,99,41),(370-q,111,46),'table')
        block('Y-neck',(21,y,106),(25,y+250,113),'head')
        block('Y-rib',(21,y-70,113),(33,y+320,121),'head')
        for j,t in enumerate((-70-q,350-q)):
            block(f'X-end{j}',(t,105.5,28),(t+20,110.5,41),'table',g.DRIVE)
        for j,t in enumerate((y-70,y+300)):
            block(f'Y-end{j}',(21,t,121),(26,t+20,127.5),'head',g.DRIVE)
            block(f'Y-jaw{j}',(26,t,122.5),(33,t+20,127.5),'head',g.DRIVE)
    cx,cz=(layout()['cx'],layout()['cz']) if single else (83,144)
    h=layout()['h'] if single else omega.H
    tube('X-motor','z',4,23,0,cx-8,14,color=g.FIX)
    tube('X-shaft','z',23,33,0,cx,2.5)
    tube('X-hub','z',23.5,28.5,0,cx,6,2.5,g.DRIVE)
    tube('X-pinion','z',28.5,35.5,0,cx,g.PITCH_R-.5,2.5,g.DRIVE)
    block('Y-mount',(33.5,199,114),(38.5,261,cz+20),color=g.FIX,drill=('x',6.6,cz))
    tube('Y-motor','x',38.5,57.5,230,cz+8,14,color=g.FIX)
    tube('Y-shaft','x',28.5,38.5,230,cz,2.5)
    tube('Y-hub','x',32.5,38,230,cz,6,2.5,g.DRIVE)
    tube('Y-pinion','x',25.5,32.5,230,cz,g.PITCH_R-.5,2.5,g.DRIVE)
    for j,t in enumerate((0,) if single else (-omega.D,omega.D)):
        b=cx+h
        block(f'X-block{j}',(t-6,b-6,4),(t+6,b+6,24))
        tube(f'X-idler-shaft{j}','z',24,37,t,b,4)
        tube(f'X-idler{j}','z',28.5,35.5,t,b,11,4)
        tube(f'Y-idler-shaft{j}','x',24.5,33.5,230+t,cz-h,4)
        tube(f'Y-idler{j}','x',25.5,32.5,230+t,cz-h,11,4)
    return bodies


def belt(axis,low,high,single=False):
    cx,cz=(layout()['cx'],layout()['cz']) if single else (83,144)
    def pose(u,n):return (u,cx-n,29) if axis=='X' else (26,230+u,cz+n)
    edges=[]
    for section in omega.contour(low,high,single):
        fn=Edge.make_line if len(section)==2 else Edge.make_three_point_arc
        edges.append(fn(*(pose(*p) for p in section)))
    s=Solid.extrude(Face(Wire(edges)),(0,0,6) if axis=='X' else (6,0,0))
    assert s.is_valid and abs(s.volume-6*(high-low+(omega.tangent(0,layout()['h'])[1] if single else 2*omega.tangent()[1])))<1e-5
    s.label=axis+'-belt';s.color=Color(.12,.19,.25)
    return s


def build(x,y,us,single=False):
    groups={}
    for group,body in components(parts(x,y,us,equilibrium(us,omega.PEN_EXTENSION if single else 0.)[2],single)):
        groups.setdefault(group,[]).append(body)
    q=x+g.X0
    e=50 if single else 70
    groups['belt']=[belt('X',-e-q,300+e-q,single),belt('Y',y-230-e,y+20+e,single)]
    return Compound(label='R2S' if single else 'R2',children=[Compound(label=k,children=v) for k,v in groups.items()])


def main():
    single='--single' in sys.argv
    builder=partial(build,single=single)
    dest=Path('results/r2s') if single else DEST
    dest.mkdir(parents=True,exist_ok=True)
    if single:report(dest)
    model=builder(148.5,105,1700)
    path=dest/('R2S.step' if single else 'R2.step')
    export_step(model,str(path))
    read=import_step(str(path))
    assert read.is_valid and len(read.solids())==len(model.solids())
    poses=[(x,y,u) for x,y in ((0,0),(297,0),(297,210),(0,210)) for u in (1050,1900)]
    poses.extend((148.5,105,u) for u in (1050,1500,*range(1550,1901,50)))
    checks=[clearance.check(*p,build=builder) for p in poses]
    path_checks=omega.audit(single)
    boxes=envelope.audit(partial(parts,single=single),path_checks['cut_mm'])
    passed=not boxes['hits'] and path_checks['passed'] and all(not r['hits'] and
        min(r['pin_mm'],r['slider_mm'])>=.099 and r['sleeve_mm']>=.049 and
        min(r['lower_mm'],r['upper_mm'])>=.2 and all(abs(z-max(0,2.4+g.throw(r['us'])))<1e-5
        for z in r['contact_mm']) for r in checks)
    data=dict(passed=passed,solids=len(read.solids()),rigid_envelopes=boxes,drive=path_checks,poses=checks)
    (dest/'interference.json').write_text(json.dumps(data,indent=2))
    print('STEP',data['solids'],'poses',len(poses),'pairs',sum(p['boolean_pairs'] for p in checks),
          'rigid sweep',boxes['first'],'BRep overlaps',[p['hits'] for p in checks if p['hits']],'passed',passed)
    if not passed:raise SystemExit(1)


if __name__=='__main__':main()
