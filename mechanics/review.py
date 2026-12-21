"""Generate a reproducible engineering review and refuse silent budget or geometry failures."""
import csv,json
from pathlib import Path
from decimal import Decimal
from .geometry import assembly,LEVELS
from .contact import study,sweep
from .envelope import audit,load
from .mesh import export
from .plots import sheet,coupon


def budget(src):
    with src.open(encoding='utf-8-sig') as f: rows=list(csv.DictReader(f))
    if not rows or any(int(r['qty'])<1 or r['retail_yuan'] and (r['status']!='listing' or not r['record'] or Decimal(r['retail_yuan'])<0) for r in rows):
        raise ValueError('Missing retail evidence or invalid quantity')
    known=sum(Decimal(r['retail_yuan'])*int(r['qty']) for r in rows if r['retail_yuan'])
    missing=[r['item'] for r in rows if not r['retail_yuan']]
    allocated=sum(Decimal(r['allocation_yuan']) for r in rows)
    return dict(listed_subtotal=str(known),remaining_for_unquoted=str(100-known),
                allocation=str(allocated),unquoted=missing,within_100=False if known>100 else (None if missing else True))


def run():
    out=Path('results');out.mkdir(exist_ok=True)
    rows=study()
    with (out/'levels.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader()
        for row in rows: writer.writerow({k:round(float(v),6) for k,v in row.items()})
    with (out/'parts.csv').open('w',newline='') as f:
        writer=csv.writer(f);writer.writerow('part group shape X Y Z dx dy dz bore_dia y_rotation_deg drill_axis drill_dia drill_z'.split())
        for p in assembly():
            writer.writerow([p.label,p.group,p.kind,*[round(v,5) for v in (*p.mid,*p.size,p.hole*2,p.angle)],*([p.drill[0],p.drill[1]*2,p.drill[2]] if p.drill else ['','',''])])
    levels=[r for r in rows if r['us'] in LEVELS]
    ratio=levels[2]['w50_mm']/levels[0]['w50_mm']
    geom=audit();trace=sweep(out/'stroke.csv')
    peak=max(trace['peak_N'],max(r['hi_N'] for r in levels))
    flat_loads=load(peak)
    stress={}
    profiles={}
    for height,angle in [(.2,1.3),(.5,1.3),(.2,3.0),(.5,3.0)]:
        sample=rows if (height,angle)==(.2,1.3) else study(height=height,angle_error=angle)
        if height==.2 or angle==1.3:
            pulses=LEVELS if (height,angle)==(.2,1.3) else (1600,1750,1900)
            selected=[r for r in sample if r['us'] in pulses]
            name='loose' if angle>1.3 else ('flat' if height==.2 else 'uneven')
            profiles[name]=dict(us=pulses,height_mm=height,angle_deg=angle,
                clearance_mm=sample[0]['min_clear_mm'],max_extra_mm=max(r['max_spring_extra_mm'] for r in selected),
                max_force_N=max(r['hi_N'] for r in selected),
                widths_mm=[[r['w05_mm'],r['w50_mm'],r['w95_mm']] for r in selected],
                valid=bool(all(a['w95_mm']<b['w05_mm'] for a,b in zip(selected,selected[1:]))
                      and selected[-1]['w50_mm']>=1.8*selected[0]['w50_mm']
                      and all(.08<=r['lo_N'] and r['hi_N']<=1.05 for r in selected)))
        stress[f'{height}mm_{angle}deg']={str(r['us']):[r['lo_N'],r['hi_N']] for r in sample if r['us'] in (1550,1600,1700,1750,1900)}
    loads=load(max(peak,max(p['max_force_N'] for p in profiles.values())))
    gates=dict(slide=loads['stop_margin_mm']>=.2 and loads['min_servo_Nm']<=.030,
        profiles=all(p['valid'] for p in profiles.values()),reach=min(geom['margins_mm'])>=1,overlap=geom['hits']==0,
        lift=min(p['clearance_mm'] for p in profiles.values())>=1.5,force=all(.08<=r['lo_N'] and r['hi_N']<=1.05 for r in levels),
        compression=max(p['max_extra_mm'] for p in profiles.values())<5,
        widths=ratio>=1.8 and all(a['w95_mm']<b['w05_mm'] for a,b in zip(levels,levels[1:])),
        sweep=trace['peak_N']<=1.05 and trace['dropout_ms']==0 and trace['final_clear_mm']>=1.5,
        pull=min(a['margin'] for a in loads['axes'].values())>=1.5)
    gates={k:bool(v) for k,v in gates.items()}
    results=dict(scope='R1 reduced mechanical model; NOT real measurements, STEP or firmware validation',
                 gates=gates,profiles=profiles,stress_force_N=stress,geometry=geom,flat_loads=flat_loads,loads=loads,sweep=trace,width_ratio=ratio,
                 budget=budget(Path('docs/r1-bom.csv')))
    (out/'audit.json').write_text(json.dumps(results,indent=2,ensure_ascii=False,default=float),encoding='utf8')
    print(results['budget']);print(gates)
    if not all(gates.values()): raise SystemExit('design gate failed')
    export(out,profiles)
    sheet()
    coupon()


if __name__=='__main__': run()
