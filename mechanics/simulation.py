"""Motor-in-the-loop scenarios. The reference drawing is never passed to plant.c."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import platform
import subprocess
import struct
from threading import Lock
from shutil import copyfile
import sys
import numpy as np
from scipy.spatial import cKDTree
from .pins import packet
from .support import prepare
from .contact import width

OUT=Path('out/dynamics')
DEST=Path('results')
EXE=OUT/('bench.exe' if sys.platform=='win32' else 'bench')
MOVE,DONE,FAULT=5,8,9

# Original five-stroke skeleton, in local Cartesian coordinates. Pressure ends a segment.
YONG=[[(5.7,14.6,0),(6.9,14.1,2),(8.0,13.3,5),(8.5,12.7,7)],
      [(4.4,11,0),(6.3,11.3,3),(8.25,11.7,5),(8.1,9,7),(8.1,3,6),
       (8,1.2,8),(7.5,.65,7),(5.4,2.4,2)],
      [(1.0,8,0),(3.6,8.35,3),(5.9,8.85,5),(5,6.85,7),(3.75,5,6),(2.25,3.6,4),(.4,2.5,1)],
      [(13.15,10.4,0),(12.2,9.35,7),(10.7,8.2,4),(8.6,7.15,1)],
      [(8.2,9.35,0),(9.1,7.45,2),(10.4,5.6,4),(12.2,3.8,6),(14.1,2.7,8),(15.65,2.55,2)]]


def writing():
    pts=[(12+x,14+y,p) for stroke in YONG for x,y,p in stroke]
    for row,p in enumerate((1,4,8)):
        y=26-row*3
        pts.extend([(32,y,0),(46,y,p)])
    pts.append((32,16,0))
    pts.extend((32+1.75*i,16,p) for i,p in enumerate((1,2,3,4,5,6,7,8),1))
    return pts


def field_test():
    pts=[]
    for x,y in [(5,5),(5,199),(141.5,102),(278,5),(278,199)]:
        for k,level in enumerate((1,4,8)):
            x0,x1=(x+14,x) if k==1 else (x,x+14)
            pts.extend([(x0,y+3*k,0),(x1,y+3*k,level)])
    return pts


def field_metrics(a,r,pts,filename='field.csv'):
    rows=[]
    for i in range(1,len(pts),2):
        x,y,pressure=pts[i]
        mask=(a['index']==i)&(a.state==MOVE)&(abs(a.vx)>2)&(abs(a.x-x)>1)&(abs(a.x-x)<13)
        if not mask.any(): raise ArithmeticError('missing pressure sample')
        rows.append([i//6+1,min(x,pts[i-1][0]),y,pressure,min(a.force[mask]),max(a.force[mask]),
                     *np.percentile(width(a.force[mask]),(5,50,95)),max(a['drop'][mask])])
    np.savetxt(DEST/filename,rows,delimiter=',',fmt='%.6f',comments='',
               header='site,left_mm,y_mm,level,min_N,max_N,q05_mm,q50_mm,q95_mm,max_drop_mm')
    groups=np.array(rows).reshape(5,3,-1)
    r['force_range_N']=[groups[:,:,4].min(),groups[:,:,5].max()]
    r['width_envelope_mm']=np.c_[groups[:,:,6].min(axis=0),groups[:,:,8].max(axis=0)].tolist()
    r['min_contrast']=float(np.min(groups[:,2,7]/groups[:,0,7]))
    r['site_medians_mm']=groups[:,:,7].tolist()
    lo,hi=r['force_range_N']; w=r['width_envelope_mm']
    return lo>=.08 and hi<=1.05 and r['min_contrast']>=1.8 and all(i[1]<j[0] for i,j in zip(w,w[1:]))


_SOURCES = ('control/motion.c','mechanics/plant.c','mechanics/bench.c')
_FLAGS = ('-std=c11','-O3','-fno-math-errno','-ffp-contract=off','-Wall','-Wextra','-Werror')


def compile_bench(exe=None):
    if exe is None:
        exe=EXE
        DEST.mkdir(parents=True,exist_ok=True)
    exe.parent.mkdir(exist_ok=True,parents=True)
    subprocess.run(['gcc',*_FLAGS,*_SOURCES,'-lm','-o',str(exe)],check=True)


def native_id():
    key = sha256(repr(_FLAGS).encode())
    for path in (*_SOURCES,'control/motion.h','mechanics/plant.h'):
        key.update(Path(path).read_bytes().replace(b'\r\n',b'\n'))
    arch = platform.machine().lower()
    return dict(system=sys.platform,arch='x86_64' if arch=='amd64' else arch,source=key.hexdigest())


def native_manifest(exe):
    return dict(**native_id(),sha256=sha256(exe.read_bytes()).hexdigest())


def precompile():
    """Use a matching release binary, otherwise cache a build for the local GCC."""
    bundled = Path('native')/EXE.name
    manifest = bundled.with_name('manifest.json')
    if bundled.is_file() and manifest.is_file():
        if json.loads(manifest.read_bytes()) == native_manifest(bundled):
            return bundled
        raise RuntimeError('台架与清单不一致，请重新解压发行包。')
    key = sha256(native_id()['source'].encode())
    for option in ('-dumpmachine','-dumpfullversion'):
        key.update(subprocess.check_output(['gcc',option]))
    folder = Path('out/native')/key.hexdigest()[:24]
    exe = folder/EXE.name
    if not exe.is_file():
        folder.mkdir(parents=True,exist_ok=True)
        with TemporaryDirectory(dir=folder) as tmp:
            built = Path(tmp)/exe.name
            compile_bench(built)
            try:
                built.replace(exe)
            except PermissionError:
                # Another launcher may already be executing this build on Windows.
                if not exe.is_file():
                    raise
    return exe


class PreviewCache:
    """One completed, default-condition trajectory, private to a single bench."""
    def __init__(self, root):
        self.lock = Lock()
        self.trace = root/'previous.bin'
        self.edges = root/'previous_edges.bin'
        self.marks = b''
        self.commands = b''

    @staticmethod
    def _copy(source, target, size):
        with source.open('rb') as src, target.open('wb') as dst:
            while size:
                chunk = src.read(min(size,1024*1024))
                if not chunk:
                    raise EOFError('Incomplete preview prefix')
                dst.write(chunk)
                size -= len(chunk)

    def seed(self, commands, trace, edges, marks):
        # INK2 header length, job id and CRC may change. load_job still validates
        # the entire new packet before the C observer accepts any snapshot.
        with self.lock:
            pos, end = 0, 16
            while pos<len(self.marks):
                index,rows,events,length = struct.unpack_from('=IIII',self.marks,pos)
                stop = 16+5*index
                if stop>len(commands) or self.commands[end:stop]!=commands[end:stop]:
                    break
                start = pos+16
                pos = start+length
                end = stop
                checkpoint = (start,rows,events)
            if not pos:
                return None
            start,rows,events = checkpoint
            self._copy(self.trace,trace,rows)
            self._copy(self.edges,edges,events)
            marks.write_bytes(self.marks[:pos])
            state = marks.with_suffix('.dat')
            state.write_bytes(self.marks[start:pos])
            return state

    def publish(self, stem, commands):
        marks = stem.with_suffix('.marks').read_bytes()
        if not marks:
            return
        with self.lock:
            self.marks = b''
            stem.with_suffix('.bin').replace(self.trace)
            stem.with_name(stem.name+'_edges.bin').replace(self.edges)
            self.commands = commands
            self.marks = marks


def run(name,points,ratio=4076,scale=4076,lash=(32,24),drag=.86,power=1.,wave=1.,mu=.15,
        ppm=40,abort_at=0,table='support',steps=1,obstruction=0,contact_fault=0,survey=False,drive=None,
        work=None,exe=None,payload=None,cancel=None,binary=None,origin=None,observe=None,gate=None,cache=None):
    if cache and (binary!='resume' or gate is not None or payload is None):
        raise ValueError('Only an ungated preview can resume from a packet checkpoint')
    work=work or OUT
    path=work/name
    path.with_suffix('.ink2').write_bytes(packet(points) if payload is None else payload)
    ext='.bin' if binary else '.csv'
    trace=path.with_suffix(ext);edges=work/(name+'_edges'+ext)
    args=[exe or EXE,work/(table+'.dat'),path.with_suffix('.ink2'),trace,edges,ratio,scale,*lash,
          drag,power,wave,mu,ppm,abort_at,steps,obstruction,contact_fault,int(survey)]
    if drive:
        args.extend(drive)
    if binary:
        state = origin/'origin.dat'
        if binary=='resume':
            marks = path.with_suffix('.marks')
            saved = cache.seed(payload,trace,edges,marks) if cache else None
            if saved:
                state = saved
            else:
                copyfile(origin/'prefix.bin',trace)
                copyfile(origin/'prefix_edges.bin',edges)
        args.extend(['player' if gate else binary,state])
        if cache:
            args.append(marks)
    names='t,x,y,tip_x,tip_y,force,clear,us,angle,slide,drop,vx,vy,index,state'.split(',')
    dtype=np.dtype([(key,'=f8') for key in names])
    # Replayed wet samples also belong to this page's live preview.
    offset=(origin/'prefix.bin').stat().st_size if binary=='resume' else 0
    with subprocess.Popen(list(map(str,args)), stdout=subprocess.PIPE, text=True,
                          stdin=subprocess.PIPE if gate else None) as proc:
        if gate:
            try:
                while (stdout:=proc.stdout.readline()).strip()=='@':
                    gate(lambda: np.fromfile(trace,dtype=dtype).view(np.recarray))
                    proc.stdin.write('+')
                    proc.stdin.flush()
                proc.wait()
            finally:
                if proc.poll() is None:
                    proc.kill()
        while not gate:
            try:
                stdout,_=proc.communicate(timeout=.016 if observe else .025 if cancel else .25)
                break
            except subprocess.TimeoutExpired:
                if cancel is not None and cancel.is_set():
                    proc.kill()
                    proc.wait()
                    raise InterruptedError
                if observe and trace.exists():
                    # Only inspect complete records already flushed by the native observer.
                    try:
                        count=(trace.stat().st_size-offset)//dtype.itemsize
                        if count>0:
                            rows=np.fromfile(trace,dtype=dtype,count=count,offset=offset)
                            offset+=rows.nbytes
                            observe(rows.view(np.recarray))
                    except (PermissionError,FileNotFoundError):
                        pass
        if proc.returncode:
            raise subprocess.CalledProcessError(proc.returncode,proc.args)
        if binary=='capture': return
        r=json.loads(stdout)
    r['inputs']=dict(ratio=ratio,scale=scale,lash=lash,drag=drag,power=power,wave=wave,mu=mu,
                     clock_ppm=ppm,abort_at_s=abort_at,table=table,substeps=steps,obstruction_N=obstruction,contact_fault=contact_fault,survey=survey)
    if drive:
        r['inputs']['omega']=dict(zip(('EA_N','preload_N','runout_mm','left_extra_mm','right_extra_mm','half_wrap_rad','station_N_per_mm','pen_offset_mm','X_left_arm','X_right_arm','Y_left_arm','Y_right_arm'),drive,strict=True))
    if binary:
        return r,np.fromfile(trace,dtype=dtype).view(np.recarray)
    a=np.loadtxt(trace,delimiter=',',skiprows=1)
    with trace.open() as f:a=np.rec.fromarrays(a.T,names=f.readline().strip())
    return r,a


def analyze(r,a,points):
    r['requested_points']=len(points)
    pts=np.array(points);idx=a['index'].astype(int)
    contact=a.force>.055
    starts=np.flatnonzero(np.diff(np.r_[False,contact].astype(int))==1)
    expected=np.count_nonzero(np.diff((pts[:,2]>0).astype(int))==1)
    landed=np.flatnonzero(np.diff(idx)>0)+1
    end=np.c_[a.x,a.y][landed];tip=np.c_[a.tip_x,a.tip_y][landed]
    err=np.linalg.norm(end-pts[:len(end),:2],axis=1)
    errtip=np.linalg.norm(tip-pts[:len(tip),:2],axis=1)
    drawing=pts[np.minimum(idx,len(pts)-1),2]>0
    moving=a.state==MOVE
    # Exclude the transition tick into SETTLE (and the snapshot after the last step).
    valid=moving & (np.r_[idx[1:],-1]==idx) & (np.r_[-1,idx[:-1]]==idx) & (idx<len(pts))
    dry=valid & ~drawing
    r.update(strokes=len(starts),expected=int(expected),waypoints=len(end),
             waypoint_errors_mm=err.tolist(),max_position_mm=float(err.max()) if len(err) else None,
             max_tip_endpoint_mm=float(errtip.max()) if len(err) else None,
             dropout_samples=int(np.count_nonzero(valid & drawing & ~contact)),
             smear_samples=int(np.count_nonzero(dry & contact)),
             transit_clear_mm=float(a.clear[dry].min()) if dry.any() else None)
    if len(end)==len(pts):
        r['final_position_mm']=end[-1].tolist()
        r['return_error_mm']=float(np.linalg.norm(end[0]-end[-1])) if np.all(pts[0,:2]==pts[-1,:2]) else None
    if contact.any():
        r['ink_range_mm']=[[float(min(v[contact])),float(max(v[contact]))] for v in (a.tip_x,a.tip_y)]
    return r


def evaluate_character(a,r):
    widths=[]
    for p in (1,4,8):
        mask=(abs(a.us-(1500+50*p))<1)&(a.x>33)&(a.x<45)&(a.y>18)&(a.vx>2)
        widths.append(np.percentile(width(a.force[mask]),(5,50,95)).tolist())
    r['width_q05_50_95_mm']=widths
    r['width_ratio']=widths[-1][1]/widths[0][1]
    errors=[]
    words=(a.force>.055)&(a.tip_x<30)
    intervals=np.flatnonzero(np.diff(np.r_[False,words,False].astype(int))).reshape((-1,2))
    if len(intervals)!=len(YONG):raise ArithmeticError('character has broken or merged strokes')
    for stroke,(start,end) in zip(YONG,intervals):
        goal=np.array(stroke)[:,:2]+[12,14]
        ref=np.vstack([np.linspace(u,v,1+int(np.ceil(np.linalg.norm(v-u)/.01))) for u,v in zip(goal,goal[1:])])
        measured=np.c_[a.tip_x[start:end],a.tip_y[start:end]]
        errors.append(float(max(cKDTree(u).query(v)[0].max() for u,v in ((measured,ref),(ref,measured)))))
    r['stroke_hausdorff_mm']=errors
    r['all_codes']=sorted(set((np.rint(a.us/50)*50).astype(int).tolist()))


def passed(r):
    return (r['state']==DONE and r['error']==0 and r['switch_mask']==(47 if r['inputs']['survey'] else 35) and not any(r['slip'])
            and r['max_force_N']<=1.05 and not r['hard_stop'] and r['max_spring_mm']<5
            and r['strokes']==r['expected'] and r['dropout_samples']==r['smear_samples']==0
            and r['final_clear_mm']>=1.5 and r['transit_clear_mm']>=1.5
            and r['max_position_mm']<=.25 and r['waypoints']==r['requested_points'] and r['max_tip_endpoint_mm']<=.25)


def drive_parameters(single=True,ea=6000.,preload=2.,runout=.025,station=65.,offset=None):
    from .omega import tangent, PEN_EXTENSION
    from .geometry import PITCH_R
    arms=(0.,0.,-30.,30.)
    if single:
        from .constraints import layout
        sol=layout()
        arms=(105-sol['x1'],sol['x2']-105,92-sol['z1'],sol['z2']-92)
    angle,extra=tangent(0,sol['h']) if single else tangent()
    # Split the arc at the middle of the driving sprocket's working contact.
    left=angle*PITCH_R/2 if single else extra
    right=extra-left if single else extra
    if offset is None:
        offset=PEN_EXTENSION if single else 0.
    return ea,preload,runout,left,right,angle/2 if single else angle,station,offset,*arms


def main(r2=False,single=False):
    global OUT,DEST,EXE
    if r2:
        from .omega import PEN_EXTENSION
        version='R2S' if single else 'R2'
        OUT=Path('out')/version.lower(); DEST=Path('results')/version.lower(); EXE=OUT/EXE.name
        from functools import partial
        fixture=partial(drive_parameters,single)
    compile_bench()
    extra_mass=.025 if r2 else 0.
    shim=prepare(OUT,DEST,added_kg=extra_mass)
    low=prepare(OUT,DEST,gaps=(0,.055),tag='low',added_kg=extra_mass)
    results={}
    def simulate(label,points,**kw):
        if r2:
            kw.setdefault('drive',fixture())
        r,a=run(label,points,**kw);results[label]=analyze(r,a,points)
        print(label,'state/error',r['state'],r['error'],'strokes',r['strokes'],'XY',r['max_position_mm'],
              'slip',r['slip'],'gap',r['transit_clear_mm'])
        return r,a
    word,a=simulate('writing',writing());evaluate_character(a,word)
    half,b=simulate('half_dt',writing(),steps=2);evaluate_character(b,half)
    compare=dict(peak_N=abs(half['max_force_N']-word['max_force_N']),
                 widths_mm=float(np.max(np.abs(np.array(half['width_q05_50_95_mm'])-word['width_q05_50_95_mm']))),
                 endpoint_mm=float(np.linalg.norm(np.subtract(half['final_position_mm'],word['final_position_mm']))))
    # Lifted perimeter, then a single ink check near home.
    corners=[(0,0,0),(297,0,0),(297,210,0),(0,210,0),(0,0,0),(10,10,0),(18,10,4)]
    page,_=simulate('page',corners)
    field,across=simulate('field',field_test(),survey=True)
    field_ok=field_metrics(across,field,field_test())
    # Smaller ratio errors can pass a return switch check: steps cancel on reversal.
    far=[(5,5,0),(286,5,0),(292,5,4)]
    unchecked,_=simulate('unchecked_scale',far,scale=4084)
    drift,_=simulate('scale_drift',far,scale=4084,survey=True)
    late,_=simulate('scale_short',far,scale=4068,survey=True)
    bad_scale,_=simulate('bad_scale',corners,scale=4096)
    box=[(10,10,0),(22,10,4),(22,22,4),(10,22,4),(10,10,4),
         (10,22,4),(22,22,4),(22,10,4),(10,10,4)]
    raw,_=simulate('raw',box,lash=(0,0))
    comp,_=simulate('compensated',box)
    stress,_=simulate('load',box,drag=1.04,power=.9,wave=1.6,table='low',ppm=-80)
    stuck,_=simulate('home_jam',box,drag=2.2,power=.53)
    obstruction,_=simulate('local_jam',box,obstruction=5.)
    wedge,_=simulate('wedge',box,mu=.45)
    broken,_=simulate('open_contact',box,contact_fault=1)
    short,_=simulate('short_contact',box,contact_fault=2)
    abort,stop_trace=simulate('stop',box,abort_at=14.5)
    lost,link_trace=simulate('disconnect',box,abort_at=-14.5)
    for case,trace in ((abort,stop_trace),(lost,link_trace)):
        j=np.flatnonzero(trace.state==FAULT)[0]
        case['contact_before_stop_N']=float(trace.force[j-1])
        case['coast_mm']=float(np.linalg.norm([trace.x[-1]-trace.x[j],trace.y[-1]-trace.y[j]]))
        case['lift_delay_ms']=float(1000*(trace.t[np.flatnonzero((trace.state==FAULT)&(trace.clear>=1.5))[0]]-trace.t[j]))
    widths=word['width_q05_50_95_mm']
    gates=dict(character=passed(word) and max(word['stroke_hausdorff_mm'])<.25,
               contrast=word['width_ratio']>=1.8 and all(u[2]<v[0] for u,v in zip(widths,widths[1:])),
               pulses=word['all_codes']==[1050,*range(1550,1901,50)],
               convergence=passed(half) and max(compare.values())<.02,
               compensated=passed(comp) and comp['return_error_mm']<.25 and comp['max_position_mm']<raw['max_position_mm'],
               support=not shim['one_free'] and not shim['both_free'] and shim['max_interpolation_error_mm']<.005,
               a4=passed(page) and page['waypoints']==len(corners),
               field=passed(field) and field_ok and field['strokes']==15,
               span_check=unchecked['max_position_mm']>.25 and unchecked['state']==DONE
                          and all(r['error']==11 and not r['strokes'] and not r['waypoints'] for r in (drift,late)),
               disturbed=passed(stress),
               wrong_scale_trips=bad_scale['error']==3 and bool(bad_scale['switch_mask']&4) and not bad_scale['strokes'],
               homing_fault=stuck['slip'][0]==1 and stuck['error']==4 and not stuck['strokes'],
               return_check=obstruction['error']==9 and obstruction['slip'][0]==1,
               lift_check=broken['error']==10 and not broken['waypoints'] and wedge['error']==10 and short['error']==10,
               abort=abort['error']==2 and lost['error']==6 and all(r['final_clear_mm']>=1.5 and r['contact_before_stop_N']>.055 for r in (abort,lost)))
    if r2:
        loose,_=simulate('slack',box,drive=fixture(preload=.4))
        economy,_=simulate('soft_belt',box,drive=fixture(ea=3000.,runout=.05))
        worn,_=simulate('bent_hub',box,drive=fixture(runout=.25))
        weak,weak_trace=simulate('rail_play',field_test(),survey=True,drive=fixture(station=12.))
        weak_ok=field_metrics(weak_trace,weak,field_test(),'rail_play.csv')
        ok=(word,half,page,field,comp,stress,economy)
        gates.update(taut=all(min(t['min_tension_N'])>.25 for t in ok),
                     under_tension_rejected=min(loose['min_tension_N'])==0.,
                     cheaper_belt=passed(economy),bent_hub_rejected=not passed(worn))
        if single:
            stock,unshimmed=simulate('stock_collar',field_test(),survey=True,drive=fixture(offset=0.))
            stock_ok=field_metrics(unshimmed,stock,field_test(),'stock_collar.csv')
            gates['collar_effect']=not stock_ok and stock['force_range_N'][0]<.08 and field_ok
            def corners_test(name,k,off):
                r,a=simulate(name,field_test(),survey=True,drive=fixture(station=k,offset=off))
                contact_ok=field_metrics(a,r,field_test(),name+'.csv')
                return passed(r) and contact_ok and min(r['min_tension_N'])>.25
            previous=corners_test('short_pen_weak',12.,.12)
            tolerance=[corners_test(f'collar_{k}_{side}',k,PEN_EXTENSION+d)
                       for k in (12,65) for side,d in [('low',-.06),('high',.06)]]
            gates.update(weak_rail=passed(weak) and weak_ok and not previous,
                         collar_tolerance=all(tolerance))
            # Conservative bound on a 44 mm high end tab with a 5 x 20 cross section.
            f=max(max(t['peak_tension_N']) for t in ok)
            deflection=f*44**3/(3*2600*(5*20**3/12))
            gates.update(tab=deflection<.05)
            compare['end_tab_deflection_mm']=deflection
    # These are unresolved operational failures, not positive gates for the design.
    blind_spots=[k for k in ('local_jam','wedge','scale_drift','scale_short') if results[k]['state']==DONE and not passed(results[k])]
    if single:
        if not stock_ok:blind_spots.append('stock_collar')
        if not previous and results['short_pen_weak']['state']==DONE:blind_spots.append('short_pen_weak')
    if r2:
        blind_spots.extend(k for k in ('slack','bent_hub','rail_play') if results[k]['state']==DONE
                           and (not passed(results[k]) or min(results[k]['min_tension_N'])<=.25))
    data=dict(scope='reduced model; assumptions only, not measured',gates=gates,unobserved_faults=blind_spots,
              ready_for_hardware=False,support=dict(shimmed=shim,low=low),step_comparison=compare,runs=results)
    (DEST/'simulation.json').write_text(json.dumps(data,indent=2,default=lambda x:x.item()))
    print('gates:',gates,'unobserved faults:',blind_spots)
    from .ink import draw
    draw(a,word,raw,comp,version if r2 else 'R1',DEST)
    if not all(gates.values()):raise SystemExit('simulation gate failed')


if __name__=='__main__':main('--r2' in sys.argv or '--single' in sys.argv,'--single' in sys.argv)
