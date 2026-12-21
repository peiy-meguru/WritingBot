"""Offline R1 switch/connector check. No position or pressure read from controller memory."""
import csv
from bisect import bisect_right
from .contact import sweep
import json
from pathlib import Path
import struct
import subprocess
import sys
import zlib
from .geometry import WIDTH,HEIGHT,LIMITS,X0,Y0


def compile_fixture(out):
    exe=out/('fixture.exe' if sys.platform=='win32' else 'fixture')
    subprocess.run(['gcc','-std=c11','-O2','-Wall','-Wextra','-Werror',
        'control/motion.c','control/fixture.c','-o',str(exe)],check=True)
    return exe


def packet(points, job_id=1):
    header=struct.pack('<4sII',b'INK2',job_id,len(points))
    data=b''.join(struct.pack('<HHB',round(128*x),round(128*y),p) for x,y,p in points)
    return header+struct.pack('<I',zlib.crc32(header+data))+data


def replay(exe,path,ratio,points,scale=4096):
    job=path.with_suffix('.ink2')
    job.write_bytes(packet(points))
    subprocess.run([str(exe),str(job),str(path),str(ratio),str(scale),str(scale)],check=True)
    rising=None; pwm=[]; last_pins=0; positions=set(); triggered=0; first_contact=None
    with path.open() as f:
        rows=csv.reader(f);next(rows)
        for row in rows:
            t,pins,inputs,x,y=map(int,row)
            positions.add((x,y));triggered|=inputs
            if (pins^last_pins)&256:
                if pins&256:
                    if rising is not None and t-rising!=20000: raise RuntimeError('bad PWM frame')
                    rising=t
                else:
                    width=t-rising
                    if not pwm or width!=pwm[-1][1]: pwm.append([rising,width])
                    if width>1050 and first_contact is None: first_contact=(x,y)
            last_pins=pins
    reached=[(int(.5+ratio*(x+X0-LIMITS[0][0])/32),int(.5+ratio*(y+Y0-LIMITS[1][0])/32)) in positions for x,y,p in points]
    return dict(half_steps_rev=ratio,calibration=scale,triggered_mask=triggered,points_seen=reached,
        last_counts=[x,y],first_press=first_contact,width_changes_us=pwm,
        travel_limit_mm=[max(p[i] for p in positions)*32/ratio+LIMITS[i][0] for i in (0,1)])


def contact_replay(path,run_info,dest):
    # The first measured pulse and winding changes define the replay clock and travel.
    times,us=zip(*run_info['width_changes_us'])
    origin=times[1]-200000
    duration=(times[-1]-origin)/1e6+.36
    edges=[]; x=[]
    with path.open() as stream:
        rows=csv.reader(stream); next(rows)
        for row in rows:
            t,_,_,count,_=map(int,row)
            if t>=times[1] and (not x or count!=x[-1]): edges.append(t); x.append(count)
    def sample(t):
        stamp=origin+round(1e6*t)
        count=x[max(0,bisect_right(edges,stamp)-1)]
        return (count-x[0])*32/run_info['half_steps_rev'],us[bisect_right(times,stamp)-1]
    # Ignore the subsequent pen-up reference check when measuring the coupon.
    stop=bisect_right(edges,times[-1]);edges=edges[:stop];x=x[:stop]
    moving=((edges[1]-origin)/1e6,(edges[-1]-origin)/1e6)
    model=sweep(dest/'pin_stroke.csv',sample,duration,moving)
    model['length_mm']=sample(duration)[0]
    if abs(model['length_mm']-12)>.02 or model['dropout_ms'] or model['peak_N']>1.05 or model['final_clear_mm']<1.5:
        raise RuntimeError(model)
    return model


def run():
    out=Path('out');out.mkdir(exist_ok=True)
    dest=Path('results');dest.mkdir(exist_ok=True)
    exe=compile_fixture(out)
    # Corners travelled with the pen up. Separate 12 mm pressure coupon inside the page.
    points=[(0,0,0),(WIDTH,0,0),(WIDTH,HEIGHT,0),(0,HEIGHT,0),(0,0,0),(10,10,0)]
    points.extend((10+1.5*p,10,p) for p in range(1,9))
    nominal=replay(exe,out/'corners.csv',4096,points)
    shifted=replay(exe,out/'offset.csv',4076,points)
    if nominal['triggered_mask']!=35 or not all(nominal['points_seen']): raise RuntimeError(nominal)
    expected=[1050,*range(1550,1901,50),1050]
    if [p for t,p in nominal['width_changes_us']]!=expected: raise RuntimeError(nominal)
    if nominal['first_press']!=(1408,3584) or nominal['last_counts']!=[0,0]: raise RuntimeError(nominal)
    if shifted['triggered_mask']!=7 or shifted['first_press'] or all(shifted['points_seen']): raise RuntimeError(shifted)
    calibrated=replay(exe,out/'calibrated.csv',4076,points,4076)
    if calibrated['triggered_mask']!=35 or not all(calibrated['points_seen']): raise RuntimeError(calibrated)
    if [p for t,p in calibrated['width_changes_us']]!=expected: raise RuntimeError(calibrated)
    trace=contact_replay(out/'calibrated.csv',calibrated,dest)
    report=dict(contact=trace,scope='GPIO level transitions; ideal step tracking and zero switch hysteresis',
        nominal=nominal,ratio_stress=shifted,recalibrated=calibrated)
    (dest/'pins.json').write_text(json.dumps(report,indent=2))
    print('4096: all corners and pressure codes observed; 4076: X+ switch opened before contact; calibrated: pass')

if __name__=='__main__': run()
