"""Build123d: public assembly at a solved pose. Units mm. No file input from other designs."""
import argparse
from pathlib import Path
from build123d import Face, Wire, Solid, Box, Cylinder, Pos, Rot, Compound, Color, export_step, import_step
from .geometry import assembly
from .contact import equilibrium


def solid(part):
    if part.kind=='leaf':
        path=[(-part.size[0]/2,y-part.mid[1],z-part.mid[2]) for y,z in part.finger_profile()]
        local=Solid.extrude(Face(Wire.make_polygon(path,close=True)),(part.size[0],0,0))
    elif part.kind=='box':
        local=Rot(0,part.angle,0)*Box(*part.size)
        if part.drill:
            axis,r,z=part.drill
            rotate=Rot(0,90,0) if axis=='x' else Rot(90,0,0)
            length=part.size['xy'.index(axis)]
            local-=Pos(0,0,z-part.mid[2])*rotate*Cylinder(r,length+1)
    else:
        i='xyz'.index(part.kind)
        length=part.size[i]
        local=Cylinder(part.size[(i+1)%3]/2,length)
        if part.hole:
            local-=Cylinder(part.hole,length+2.)
        local=[Rot(0,90,0),Rot(90,0,0),Rot(0,0,0)][i]*local
    obj=Pos(*part.mid)*local
    obj.label=part.label
    obj.color=Color(*(int(part.color[k:k+2],16)/255 for k in (1,3,5)))
    if not obj.is_valid or obj.volume<=0:
        raise ValueError('Invalid part: '+part.label)
    return obj


def components(parts):
    # Join the features of a single manufactured part before STEP export and collision tests.
    names={'guide-ear0':'guide0','guide-ear1':'guide1','up-stop':'guide1','stop-ear':'stop'}
    bodies={}
    for p in parts:
        name='carrier' if p.group=='cage' else names.get(p.label,p.label)
        bodies.setdefault((p.group,name),[]).append(solid(p))
    for (group,label),pieces in bodies.items():
        body=pieces[0] if len(pieces)==1 else pieces[0].fuse(*pieces[1:]).clean()
        if not body.is_valid or len(body.solids())!=1:
            raise ValueError('disconnected or invalid: '+label)
        body.label=label
        body.color=pieces[0].color
        yield group,body


def build(x,y,us):
    _,_,z,_,_=equilibrium(us)
    groups={}
    for group,body in components(assembly(x,y,us,z)):
        groups.setdefault(group,[]).append(body)
    nodes=[Compound(label=k,children=v) for k,v in groups.items()]
    return Compound(label='R1',children=nodes)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--x',type=float,default=148.5)
    parser.add_argument('--y',type=float,default=105.)
    parser.add_argument('--us',type=int,default=1700)
    parser.add_argument('--out',type=Path,default=Path('results/R1.step'))
    args=parser.parse_args()
    model=build(args.x,args.y,args.us)
    export_step(model,str(args.out))
    readback=import_step(str(args.out))
    if not readback.is_valid or len(readback.solids())!=len(model.solids()):
        raise RuntimeError('STEP round trip failed')
    print('STEP solids:',len(model.solids()))
