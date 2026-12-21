"""Tessellated view generated directly from the same dimensions as the CAD model."""
import json
from math import cos,sin,radians,pi,atan2
from pathlib import Path
from .geometry import assembly, LIFT, LEVELS
from .contact import equilibrium
from .envelope import FLOW


def mesh(p):
    vertices=[]; faces=[]
    if p.kind=='leaf':
        section=p.finger_profile(); n=len(section)
        vertices=[[x,y,z] for x in (p.lo[0],p.hi[0]) for y,z in section]
        faces=[list(reversed(range(n))),list(range(n,2*n))]
        faces.extend([i,(i+1)%n,(i+1)%n+n,i+n] for i in range(n))
        return vertices,faces
    if p.kind=='box' and not p.drill:
        a=radians(p.angle)
        for i in range(8):
            x,y,z=(v*(.5 if i&(1<<k) else -.5) for k,v in enumerate(p.size))
            vertices.append((x*cos(a)+z*sin(a),y,-x*sin(a)+z*cos(a)))
        faces=[[0,2,3,1],[4,5,7,6],[0,1,5,4],[2,6,7,3],[0,4,6,2],[1,3,7,5]]
    else:
        # For drilled brackets the outer section is rectangular and the bore off-center.
        axis,inner,z=p.drill or (p.kind,p.hole,p.mid[2])
        i='xyz'.index(axis); n=24
        r=p.size[(i+1)%3]/2
        section=[(cos(2*pi*j/n),sin(2*pi*j/n)) for j in range(n)]
        rim=[(r*x,r*y) for x,y in section]
        if p.drill:
            half=p.size[1-i]/2
            a,b=p.lo[2]-z,p.hi[2]-z
            corners=[(-half,a),(half,a),(half,b),(-half,b)]
            if i==1: corners=[(v,-u) for u,v in corners]
            # Subdivide the bore uniformly in angle between consecutive rectangular corners.
            angles=[atan2(y,x) for x,y in corners]
            section=[]
            for u,v in zip(angles,angles[1:]+angles[:1]):
                for j in range(6):
                    t=u+((v-u)%(2*pi))*j/6
                    section.append((cos(t),sin(t)))
            # Match the radial direction on both caps to avoid folded triangles.
            rim=[]
            for u,v in section:
                h,k=(u,v) if i==0 else (-v,u)
                scale=min(half/max(abs(h),1e-12), b/k if k>0 else a/k if k<0 else float('inf'))
                rim.append((scale*u,scale*v))
        for curve in ([rim,[(inner*x,inner*y) for x,y in section]] if inner else [rim]):
            for end in (-.5,.5):
                for x,y in curve:
                    pt=[x,y,end*p.size[i]]
                    local=pt[(2-i):]+pt[:(2-i)]
                    local[2]+=z-p.mid[2]
                    vertices.append(local)
        for j in range(n):
            k=(j+1)%n
            faces.append([j,k,k+n,j+n])
            if inner:
                faces.extend([[j+n,k+n,k+3*n,j+3*n],[j,j+2*n,k+2*n,k],
                              [j+2*n,j+3*n,k+3*n,k+2*n]])
        if not inner: faces.extend([list(reversed(range(n))),list(range(n,2*n))])
    return [[round(a+b,5) for a,b in zip(v,p.mid)] for v in vertices],faces


def export(out,profiles):
    objs=[]; offset=1
    with (out/'R1.obj').open('w') as f,(out/'R1.mtl').open('w') as mtl:
        f.write('# R1 dimensional study, millimetres\nmtllib R1.mtl\n')
        colors=set()
        for part in assembly():
            vs,fs=mesh(part)
            color=part.color[1:]
            if color not in colors:
                rgb=' '.join(f'{int(color[i:i+2],16)/255:.4f}' for i in (0,2,4))
                mtl.write(f'newmtl c{color}\nKd {rgb}\n')
                colors.add(color)
            f.write(f'o {part.label}\nusemtl c{color}\n')
            for v in vs: f.write('v '+' '.join(map(str,v))+'\n')
            for face in fs: f.write('f '+' '.join(str(i+offset) for i in face)+'\n')
            offset+=len(vs)
    # XYZ are independent: reuse stationary vertices, solve the Z poses once.
    poses={}
    for us in [LIFT,*range(1550,1901,50)]:
        _,d,z,force,_=equilibrium(us)
        update={}
        for p in assembly(0,0,us,z):
            vs,fs=mesh(p)
            if us==LIFT:
                objs.append(dict(name=p.label,group=p.group,color=p.color,flow=FLOW[p.group],v=vs,f=fs))
            if p.group in ('spring','cage','crank','nib','sense'): update[p.label]=vs
        poses[us]=dict(update=update,force=force,z=z,d=d)
    html=Path(__file__).with_name('viewer.html').read_text(encoding='utf8')
    (out/'review.html').write_text(html.replace('__DATA__',json.dumps([objs,poses,profiles],separators=(',',':'))),encoding='utf8')
