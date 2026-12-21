"""Measure actual contact against intended strokes, independent of client rendering."""
from dataclasses import dataclass
from hashlib import file_digest, sha256
from io import BytesIO
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image, ImageChops
from scipy.spatial import cKDTree

from mechanics import simulation as sim
from .raster import encode, rasterize, tile_keys
from mechanics.support import prepare


@dataclass(frozen=True)
class Impression:
    png: bytes
    report: dict


def strokes(trace):
    wet = trace.force > .055
    changes = np.diff(np.r_[False, wet, False].astype(int))
    return [slice(i,j) for i,j in zip(np.flatnonzero(changes==1),np.flatnonzero(changes==-1))]


def check_cancel(cancel):
    if cancel and cancel.is_set():
        raise InterruptedError


def deviations(points, trace, spans, cancel=None):
    """Symmetric sampled Hausdorff distance per stroke; never join across a lift."""
    paths = []
    for x,y,p in points:
        if not p:
            paths.append([])
        paths[-1].append((x,y))
    if len(paths)!=len(spans):
        return []
    result = []
    for line, span in zip(paths,spans):
        check_cancel(cancel)
        samples = [np.linspace(a,b,1+int(np.ceil(np.linalg.norm(np.subtract(b,a))/.01)))
                   for a,b in zip(line,line[1:])]
        goal = np.vstack(samples)
        actual = np.c_[trace.tip_x[span], trace.tip_y[span]]
        result.append(float(max(cKDTree(a).query(b)[0].max()
                                for a,b in ((goal,actual),(actual,goal)))))
    return result


def checksum(path):
    with path.open('rb') as stream:
        return file_digest(stream,'sha256').hexdigest()


def combine(page, impressions):
    """Fold independent homing cycles into one proof, in packet order."""
    sheet = page.info['sheet']
    w,h = (round(sheet[k]*10) for k in ('width','height'))
    image = Image.new('L',(w,h),255)
    reports = []
    for impression in impressions:
        layer = Image.open(BytesIO(impression.png))
        if sheet['rotate']:
            layer = layer.crop((0,0,h,w)).transpose(Image.Transpose.ROTATE_90)
        else:
            layer = layer.crop((0,0,w,h))
        image = ImageChops.darker(image,layer)
        reports.append(impression.report)
    buf = BytesIO()
    image.save(buf,format='PNG',dpi=(254,254),compress_level=3)
    png = buf.getvalue()
    checks = {k:all(r['checks'][k] for r in reports) for k in reports[0]['checks']}
    checks['packet'] &= [r['digest'] for r in reports]==[p.info['digest'] for p in page.parts]
    report = dict(checks=checks, passed=all(checks.values()), digest=page.info['digest'],
                  png=sha256(png).hexdigest(), tiles=tile_keys(image),
                  packets=[{k:v for k,v in r.items() if k not in ('errors','tiles')} for r in reports])
    for key in ('trace','edges'):
        report[key] = sha256(b''.join(bytes.fromhex(r[key]) for r in reports)).hexdigest()
    for key in ('t_s','samples','strokes','expected','waypoints','dropout_samples','smear_samples'):
        report[key] = sum(r[key] for r in reports)
    for key in ('max_force_N','deviation','max_tip_endpoint_mm'):
        report[key] = max((r[key] for r in reports if r[key] is not None),default=None)
    return Impression(png,report)


class Bench:
    def __init__(self, root):
        self.root = Path(root)
        self.exe = sim.precompile()
        support = prepare(self.root,self.root,added_kg=.025)
        if support['max_interpolation_error_mm'] >= .005 or support['one_free'] or support['both_free']:
            raise RuntimeError('纸台支承标定失败。')
        self.drive = sim.drive_parameters()
        self.cache = sim.PreviewCache(self.root)
        self.frame = None
        sim.run('prefix',[(1,1,0),(2,2,1)],work=self.root,exe=self.exe,drive=self.drive,
                survey=True,binary='capture',origin=self.root)

    def imprint(self, page, cancel=None, *, preview=False, observe=None, gate=None, **conditions):
        conditions = page.info.get('conditions',{}) | conditions
        if page.parts:
            impressions = []
            for part in page.parts:
                check_cancel(cancel)
                impression = self.imprint(part,cancel,preview=preview,observe=observe,gate=gate,**conditions)
                impressions.append(impression)
                if not impression.report['passed']:
                    break
            return combine(page,impressions)
        mode = 'resume' if preview and not conditions and gate is None else 'full'
        cache = self.cache if mode=='resume' else None
        with TemporaryDirectory(dir=self.root) as temp:
            work = Path(temp)
            copyfile(self.root/'support.dat', work/'support.dat')
            conditions.setdefault('drive',self.drive)
            result, trace = sim.run('sheet',page.points,work=work,exe=self.exe,
                                    payload=page.payload,survey=True,cancel=cancel,
                                    binary=mode,origin=self.root,observe=observe,gate=gate,cache=cache,**conditions)
            check_cancel(cancel)
            sim.analyze(result,trace,page.points)
            spans = strokes(trace)
            errors = deviations(page.points,trace,spans,cancel)
            check_cancel(cancel)
            frame = rasterize(trace,preview=preview,previous=self.frame if preview else None)
            png = encode(frame[1])
            check_cancel(cancel)
            digest = checksum(work/'sheet.ink2')
            checks = dict(packet=digest==page.info['digest'], mechanical=bool(sim.passed(result)),
                          strokes=len(errors)==page.info['strokes'],
                          path=bool(errors) and max(errors)<=.25,
                          tension=min(result['min_tension_N'])>.25,
                          home=result['return_counts']==[0,0])
            report = dict(checks=checks, passed=all(checks.values()), digest=digest,
                          png=sha256(png).hexdigest(), tiles=tile_keys(frame[1]), edges=checksum(work/'sheet_edges.bin'),
                          trace=checksum(work/'sheet.bin'), errors=errors,
                          deviation=max(errors,default=None), samples=len(trace),
                          **{key:result[key] for key in (
                              'state','error','t_s','strokes','expected','waypoints','max_tip_endpoint_mm',
                              'transit_clear_mm','max_force_N','slip','dropout_samples','smear_samples')})
            if preview and report['passed']:
                check_cancel(cancel)
                self.frame = frame
            if cache and report['passed']:
                check_cancel(cancel)
                cache.publish(work/'sheet',page.payload)
                report['reused_points'] = result['resumed']
            return Impression(png,report)


def compare(preview, writing):
    equal = {k:preview.report[k]==writing.report[k] for k in ('digest','edges','trace','png')}
    equal['pixels'] = (Image.open(BytesIO(preview.png)).tobytes() ==
                       Image.open(BytesIO(writing.png)).tobytes())
    return dict(equal=equal, verified=all(equal.values()) and preview.report['passed']
                and writing.report['passed'])
