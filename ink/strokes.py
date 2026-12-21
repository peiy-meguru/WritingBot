"""Fit drawing strokes in final paper mm, before the controller's quantizer.

Complex numbers represent planar vectors: multiplication by 1j turns a tangent
into its normal. All shape edits happen on the centreline before widening.
"""
from bisect import bisect_left, bisect_right
from itertools import accumulate, pairwise
from math import ceil, sin, tanh, tau
from random import Random


PASS_STEP = .30  # mm between tracks; below the simulated light nib width
STRENGTH = (0, .36, .72, 1.2)
# Typical distance per oscillation (mm), peak change in transverse slope.
BANDS = ((41, .040), (21, .035), (11, .029), (6, .019))


def _dot(a, b):
    return a.real*b.real + a.imag*b.imag


def _directions(path):
    return [(b-a)/abs(b-a) for a,b in pairwise(path)]


def _normals(path, *, miter=False):
    directions = _directions(path)
    closed = abs(path[0]-path[-1]) < 1e-7
    before = [directions[-1 if closed else 0], *directions]
    after = [*directions, directions[0 if closed else -1]]
    for u,v in zip(before,after):
        mid = (u+v)/2
        if abs(mid)<1e-7:  # retracing a stroke
            yield 1j*v
        else:
            # A bounded miter keeps tracks parallel without spikes at acute turns.
            scale = max(.6,abs(mid)) if miter else 1
            yield 1j*mid/(abs(mid)*scale)


def _slope_integral(length, rng, loop):
    # Draw frequencies and phases once per smooth run. Integrate dy/ds =
    # sum(a*cos(k*s+phase)) analytically, subtracting its mean slope so both
    # anchors land exactly. A periodic fit also matches slopes at a loop seam.
    waves = []
    for pitch, amplitude in BANDS:
        cycles = length/(pitch*rng.uniform(.8,1.2))
        cycles = max(1,round(cycles)) if loop else max(.55,cycles)
        k = tau*cycles/length
        phase = rng.random()*tau
        waves.append((amplitude/k,k,phase,sin(phase)))

    def integral(s):
        return sum(a*(sin(k*s+phase)-start) for a,k,phase,start in waves)

    drift = integral(length)/length
    return lambda s: .5*tanh(2*(integral(s)-drift*s))


def _fit_run(path, rng, strength):
    length = sum(abs(b-a) for a,b in pairwise(path))
    if length<.8:
        yield from path[1:]
        return
    offset = _slope_integral(length,rng,abs(path[0]-path[-1])<1e-7)
    normals = list(_normals(path))
    s = 0.
    for i,(a,b) in enumerate(pairwise(path)):
        span = abs(b-a)
        steps = ceil(span/min(1.4,length/4))
        for j in range(1,steps+1):
            t = j/steps
            n = normals[i]*(1-t)+normals[i+1]*t
            if j==steps and i==len(path)-2:
                yield b
            else:
                yield a+(b-a)*t + n*strength*offset(s+span*t)
        s += span


def _fit(path, rng, strength, anchors):
    directions = _directions(path)
    start = 0
    yield path[0]
    # Hold deliberate corners (turns over ~35 degrees). Sampling vertices on
    # a curve share the slope process, rather than each restarting a wobble.
    for i,(u,v) in enumerate(pairwise(directions),1):
        if anchors or _dot(u,v)<.82:
            yield from _fit_run(path[start:i+1],rng,strength)
            start = i
    yield from _fit_run(path[start:],rng,strength)


def _dashes(path):
    distances = list(accumulate((abs(b-a) for a,b in pairwise(path)),initial=0.))
    length = distances[-1]
    if length<3:
        yield path
        return
    # Fit whole 4:2 dash/gap periods, ending open lines with ink. Carry the
    # phase through vertices. Closed contours need a final gap at the seam.
    closed = abs(path[0]-path[-1])<1e-7
    count = max(2,round((length+(0 if closed else 2))/6))
    unit = length/(3*count-(0 if closed else 1))

    def at(s):
        i = min(bisect_right(distances,s),len(path)-1)
        t = (s-distances[i-1])/(distances[i]-distances[i-1])
        return path[i-1]+t*(path[i]-path[i-1])

    for i in range(count):
        start,end = 3*i*unit,(3*i+2)*unit
        left,right = bisect_right(distances,start+1e-7),bisect_left(distances,end-1e-7)
        yield [at(start),*path[left:right],at(end)]


def _within(z, width, height, pad=0j):
    x,y = abs(pad.real),abs(pad.imag)
    return complex(min(width-x,max(x,z.real)),min(height-y,max(y,z.imag)))


def _widen(path, passes, width, height):
    # One uninterrupted back-and-forth stroke per dash: no ink crosses a gap,
    # and a dash remains a single selectable stroke in the player. At an edge,
    # shift the bundle inward instead of losing its outside passes.
    half = (passes-1)/2
    tracks = [[] for _ in range(passes)]
    for z,n in zip(path,_normals(path,miter=True)):
        step = PASS_STEP*n
        centre = _within(z,width,height,half*step)
        for i,track in enumerate(tracks):
            track.append(centre+(i-half)*step)
    for i,track in enumerate(tracks):
        yield from reversed(track) if i%2 else track


def _simplify(points, anchors=False):
    # Redundant collinear samples must not determine the hand's rhythm.
    path = []
    for z in points:
        if path and abs(z-path[-1])<1e-7:
            continue
        if not anchors and len(path)>1:
            a,b = path[-1]-path[-2],z-path[-1]
            if _dot(a,b)>0 and abs(_dot(a,1j*b))<1e-9*abs(a)*abs(b):
                path.pop()
        path.append(z)
    return path


def draw(points, style, seed, width, height, *, anchors=False):
    """Emit one paper-coordinate polyline per physical pen-down interval."""
    strength = STRENGTH[style.get('hand',0)]
    passes = style.get('thickness',1)
    dashed = style.get('lineStyle')=='dashed'
    if not strength and not dashed and passes==1:
        yield points
        return
    path = _simplify((complex(x,y) for x,y in points),anchors)
    if len(path)<2:
        raise ValueError('线条过短，请拉长线条。')
    if strength:
        fitted = _fit(path,Random(seed),strength,anchors)
        path = _simplify((_within(z,width,height) for z in fitted),anchors)
    for stroke in _dashes(path) if dashed else [path]:
        if passes>1:
            stroke = _widen(stroke,passes,width,height)
        yield [(z.real,z.imag) for z in stroke]
