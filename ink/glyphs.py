"""Original pressure strokes and offline, single-centreline system font fallback."""
from functools import lru_cache
from math import hypot
from threading import Lock
import os

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from mechanics.simulation import YONG

# 16-unit square, y down. Each entry is one uninterrupted stroke.
BRUSH = {
    '永': [[(x, 16-y, p) for x, y, p in stroke] for stroke in YONG],
    '山': [[(8,1,0),(8.2,3,6),(8,13,5)],
           [(2,5,0),(2.3,7,5),(2,13.5,7),(7,13,4),(14,12.6,6)],
           [(14,4.5,0),(14.2,6,6),(14,14,7)]],
    '高': [[(7,1,0),(8.3,2.3,6)],[(1,3.4,0),(7,3,3),(15,2.7,6)],
           [(5,4.5,0),(5.2,7.4,6)],[(5,4.6,0),(11,4.2,4),(10.8,7,6)],
           [(5.2,7.1,0),(10.8,6.8,5)],[(2,8.5,0),(2.3,15,6)],
           [(2,8.7,0),(14,8.1,4),(13.8,14.5,6),(13.2,15,7),(11.6,14,2)],
           [(5.7,10.5,0),(5.9,13.5,6)],[(5.7,10.6,0),(10.3,10.2,4),(10,13,6)],
           [(5.9,13.2,0),(10,12.9,5)]],
    '水': [[(7.8,1,0),(8,3,5),(7.9,13.8,6),(7.4,15,8),(5,13.5,1)],
           [(1.5,6,0),(5.8,5.6,4),(4.7,8.5,7),(3.2,10.8,4),(.7,12.8,1)],
           [(13.5,4,0),(12,5.5,6),(9.6,7.2,2)],
           [(8,4.5,0),(9.7,8,2),(11.3,10.3,5),(14,12.4,8),(15.6,12.6,2)]],
    '长': [[(12.6,1.6,0),(10.6,3.5,6),(7.1,5.6,1)],
           [(.8,7.9,0),(7.8,7.4,3),(15,7,6)],
           [(5,1,0),(5.3,3,4),(5,14.6,7),(8.8,12,2)],
           [(7.4,7.4,0),(9,9.7,3),(12.6,12.8,7),(15.6,13.4,2)]],
}


@lru_cache(maxsize=1)
def fonts():
    os.environ.setdefault('MPLCONFIGDIR', 'out/mpl')
    from matplotlib import font_manager as fm
    from fontTools.ttLib import TTFont
    choices = ('KaiTi', 'FangSong', 'Noto Serif SC', 'Noto Serif CJK SC', 'SimSun',
               'Noto Sans SC', 'Noto Sans CJK SC', 'Microsoft YaHei', 'SimHei',
               'WenQuanYi Zen Hei', 'DejaVu Sans')
    regular = [f for f in fm.fontManager.ttflist if f.style == 'normal'
               and f.weight in (400, 'normal', 'regular')]
    paths = {f.name: (f.fname,0) for f in regular if f.name in choices}
    # Matplotlib may index only the first (Japanese) face of Ubuntu's
    # Noto CJK collections. Use the SC face for both coverage and drawing.
    for f in regular:
        if not f.fname.lower().endswith(('.ttc','.otc')) or 'Noto' not in f.name:
            continue
        for index in range(1,32):
            try:
                name,_ = ImageFont.truetype(f.fname,128,index=index).getname()
            except OSError:
                break
            if name in choices:
                paths.setdefault(name,(f.fname,index))
    pool = {}
    for name in choices:
        if name in paths:
            path,index = paths[name]
            with TTFont(path,fontNumber=index,lazy=True) as face:
                coverage = frozenset(face.getBestCmap() or ())
            pool[name] = ImageFont.truetype(path,128,index=index),coverage
    return pool


def thin(mask):
    """Two alternating deletion passes preserve endpoints and connectivity."""
    a = np.pad(mask.astype(np.uint8), 1)
    while True:
        changed = False
        for second in (False, True):
            ring = [a[y:y+mask.shape[0], x:x+mask.shape[1]] for y, x in
                    ((0,1),(0,2),(1,2),(2,2),(2,1),(2,0),(1,0),(0,0))]
            n, e, s, w = ring[::2]
            count = sum(ring)
            transitions = sum((u < v).astype(np.uint8) for u, v in zip(ring, ring[1:]+ring[:1]))
            keep = n*w*(e+s) if second else s*e*(n+w)
            remove = (transitions == 1) & (count >= 2) & (count <= 6) & (keep == 0)
            mid = a[1:-1, 1:-1]
            if mid[remove].any():
                mid[remove] = 0
                changed = True
        if not changed:
            return mid


def simplify(line, tol=1.45):
    if len(line) < 3:
        return line
    x, y = line[0]
    dx, dy = line[-1][0]-x, line[-1][1]-y
    def dist(p):
        u, v = p[0]-x, p[1]-y
        t = min(1, max(0, (u*dx+v*dy)/max(1, dx*dx+dy*dy)))
        return hypot(u-t*dx, v-t*dy)
    i = max(range(1,len(line)-1), key=lambda k: dist(line[k]))
    if dist(line[i]) <= tol:
        return [line[0], line[-1]]
    return simplify(line[:i+1])[:-1] + simplify(line[i:])


def paths(mask):
    # No diagonal shortcut around a pixel corner. Continue straight through junctions.
    pixels = {(int(x), int(y)) for y, x in zip(*np.nonzero(mask))}
    graph = {}
    for x, y in pixels:
        graph[x, y] = {(x+i, y+j) for i in (-1,0,1) for j in (-1,0,1)
                       if (i or j) and (x+i,y+j) in pixels and not
                       (i and j and ((x+i,y) in pixels or (x,y+j) in pixels))}
    def order(p):
        return p[1], p[0]
    starts = sorted(graph, key=order)
    for p in starts:
        if not graph[p]:
            yield [p, (p[0]+2,p[1]+2)]
    for endpoints in (True, False):
        for p in starts:
            while graph[p] and (not endpoints or len(graph[p]) == 1):
                line = [p]
                q = p
                while graph[q]:
                    a, b = line[-5] if len(line)>4 else p
                    x, y = q
                    def cost(r):
                        dx, dy = r[0]-x, r[1]-y
                        return (-((x-a)*dx+(y-b)*dy)/hypot(dx,dy), order(r))
                    v = min(graph[q],key=cost)
                    graph[v].remove(q)
                    graph[q].remove(v)
                    line.append(v)
                    q = v
                yield simplify(line)


# FreeType faces are shared by the request threads. Serialize face access only.
_font_lock = Lock()


@lru_cache(maxsize=2048)
def glyph(ch, family):
    if family == 'brush' and ch in BRUSH:
        return '手写', BRUSH[ch]
    with _font_lock:
        pool = fonts()
    names = list(pool)
    if family == 'sans':
        names.sort(key=lambda n: not any(s in n for s in ('Sans','Hei','YaHei')))
    for name in names:
        with _font_lock:
            font, coverage = pool[name]
            if ord(ch) not in coverage:
                continue
            canvas = Image.new('L', (160,160))
            # Common baseline, including punctuation and lowercase letters.
            pen = ImageDraw.Draw(canvas)
            pen.text((80,126),ch,font=font,anchor='ms',fill=255)
        skeleton = thin(np.asarray(canvas)>96)
        strokes = []
        for line in paths(skeleton):
            if line[0] == line[-1] and len(line)==2:
                continue
            strokes.append([(x/10,y/10,0 if i==0 else 4 if i<len(line)-1 else 5)
                            for i,(x,y) in enumerate(line)])
        if strokes:
            return name, strokes
    raise ValueError(f'没有可用字形 U+{ord(ch):04X}，请检查本机字体或更换字符。')
