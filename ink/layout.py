"""Lay out one A4 sheet, then quantize once for both preview and INK2."""
from dataclasses import dataclass
from hashlib import sha256
from math import hypot
from random import Random

from mechanics.pins import packet
from .glyphs import glyph
from .placement import EDITOR, conditions, locate, on_sheet, validate

MAX_POINTS = 16000
MAX_PARTS = 20

DEFAULT = dict(text='山高水长', size=26, spacing=4, leading=8, margin=16,
               align='center', anchor='center', direction='rows', font='brush',
               pressure=0, jitter=1, seed=7)
RANGES = dict(size=(10,48), spacing=(0,20), leading=(0,32), margin=(0,50),
              pressure=(0,8), jitter=(0,3), seed=(0,9999))
CHOICES = dict(align=('start','center','end'), anchor=('start','center','end'),
               direction=('rows','columns'), font=('brush','serif','sans'))


@dataclass(frozen=True)
class Page:
    points: tuple
    payload: bytes
    info: dict
    parts: tuple = ()

    def preview(self):
        if 'sheet' not in self.info:
            return dict(self.info, points=self.points)
        sheet = self.info['sheet']
        return dict(self.info, points=[(*on_paper(x, 210-y, sheet), p) for x,y,p in self.points])


def on_paper(x, top, sheet):
    """Bed coordinates from top left to upright reader coordinates (mm)."""
    return (top, sheet['height']-x) if sheet['rotate'] else (x, top)


def settings(data):
    if type(data) is not dict or data.keys()-DEFAULT.keys()-EDITOR:
        raise ValueError('项目格式或字段不正确。')
    validate(data)
    s = DEFAULT | data
    for key, (lo,hi) in RANGES.items():
        if type(s[key]) is not int or not lo <= s[key] <= hi:
            raise ValueError(f'{key} 需要 {lo} 到 {hi} 的整数。')
    for key, choices in CHOICES.items():
        if s[key] not in choices:
            raise ValueError(f'{key} 选项无效。')
    if not isinstance(data.get('text'), str) or (not s['text'].strip() and not s.get('extras')):
        raise ValueError('请输入要写的文字。')
    text = s['text'].replace('\r\n','\n').replace('\r','\n').replace('\t','    ')
    if len(text)>240:
        raise ValueError('单张最多 240 个字符，请分张排版。')
    return s | {'text':text}


def compose(data):
    s = settings(data)
    size, gap, lead, margin = (s[k] for k in ('size','spacing','leading','margin'))
    vertical = s['direction']=='columns'
    width, height = (210,297) if vertical else (297,210)
    usable = width - 2*margin
    per_line = (usable+gap)//(size+gap)
    lines = []
    for row in s['text'].split('\n'):
        lines.extend([row[i:i+per_line] for i in range(0,len(row),per_line)] or [''])
    block = len(lines)*(size+lead)-lead
    if block > height-2*margin:
        raise ValueError(f'排版需要 {len(lines)} 行或列，超出 A4。请减小字号、边距或分张。')
    align = {'start':0, 'center':.5, 'end':1}
    top = margin + (height-2*margin-block)*align[s['anchor']]
    points, names = [], set()
    font = s.get('adjust',{}).get('1:1',{}).get('font',s['font'])
    rng = Random(s['seed'])
    for n, row in enumerate(lines):
        left = margin + (usable-len(row)*(size+gap)+gap)*align[s['align']]
        for i, ch in enumerate(row):
            if ch in ' 　':
                continue
            face, strokes = glyph(ch, font)
            names.add(face)
            a, b = left+i*(size+gap), top+n*(size+lead)
            x, y = (297-b-size,a) if vertical else (a,b)
            jitter = s['jitter']/100
            tilt, drop, shrink = (rng.uniform(-jitter,jitter) for _ in range(3))
            for stroke in strokes:
                for u,v,p in stroke:
                    dx = .5+(.94+shrink)*(u/16-.5)+tilt*(.5-v/16)
                    dy = .5+.92*(v/16-.5)+drop
                    X = round((x+dx*size)*128)/128
                    Y = round((210-y-dy*size)*128)/128
                    if not on_sheet(X,Y,297,210):
                        raise ValueError('排版越界，请增大边距。')
                    points.append((X,Y,(s['pressure'] or p) if p else 0))
    items, guides = [], []
    if points:
        xs,ys,_ = zip(*points)
        place = locate(s,'1:1','练字',(min(xs),210-max(ys),max(xs),210-min(ys)),spans=[[0,len(points)]])
        if s.get('adjust') or s.get('offsetX') or s.get('offsetY'):
            points = [(round(u*128)/128,round((210-v)*128)/128,place.weight(p))
                      for x,y,p in points for u,v in [place.map(x,210-y)]]
        items.append(place.meta)
    chars = sum(not c.isspace() for c in s['text'])
    if s.get('extras'):
        # Use the same fixed-field compiler for annotations in either paper mode.
        from .documents import compose_document
        layer = compose_document(dict(text='',width=297,height=210,ruling='blank',font=s['font'],
                                      **{k:s[k] for k in EDITOR if k in s}))
        for item in layer.info['items']:
            item['spans'] = [[a+len(points),b+len(points)] for a,b in item['spans']]
            items.append(item)
        points.extend(layer.points)
        guides = layer.info['guides']
        chars += layer.info['chars']
        names.update(layer.info['fonts'])
    return freeze(points, dict(lines=len(lines),chars=chars,items=items,guides=guides,
                               conditions=conditions(s),fonts=sorted(names)))


def freeze(points, meta):
    if not 2 <= len(points) <= MAX_POINTS:
        raise ValueError('轨迹为空或超过控制器容量，请分张。')
    strokes = sum(p==0 for x,y,p in points)
    distance = sum(hypot(x-u,y-v) for (x,y,_),(u,v,_) in zip(points,points[1:]))
    seconds = 220+(max(points[0][:2])+max(points[-1][:2])+distance)/4+.5*strokes+.12*len(points)
    if seconds > 3500:
        raise ValueError('预计超过控制器单任务时限，请分张。')
    raw = packet(points)
    job = int.from_bytes(sha256(raw).digest()[:4],'little') or 1
    payload = packet(points, job)
    xs, ys, _ = zip(*points)
    info = dict(digest=sha256(payload).hexdigest(), count=len(points), strokes=strokes,
                **meta,
                seconds=round(seconds), bounds=[min(xs),210-max(ys),max(xs),210-min(ys)])
    return Page(tuple(points), payload, info)


def partition(points, meta):
    """Separate sheet boundaries from controller resets. Never split a wet stroke."""
    sheet = meta['sheet']
    starts = [i for i,(_,_,p) in enumerate(points) if not p]
    if not starts or starts[0] != 0:
        raise ValueError('本页没有可书写内容。')
    parts, batch = [], []
    budget = 0
    for a,b in zip(starts, starts[1:]+[len(points)]):
        stroke = points[a:b]
        length = sum(hypot(x-u,y-v) for (x,y,_),(u,v,_) in zip(stroke,stroke[1:]))
        cost = .52 + len(stroke)*.19 + length/3.9
        jump = hypot(batch[-1][0]-stroke[0][0],batch[-1][1]-stroke[0][1])/3.9 if batch else 0
        if batch and (budget+cost+jump>3050 or len(batch)+len(stroke)>MAX_POINTS):
            parts.append(freeze(batch, {}))
            batch, budget, jump = [], 0, 0
        batch.extend(stroke)
        budget += cost+jump
    parts.append(freeze(batch, {}))
    if len(parts)>MAX_PARTS:
        raise ValueError('单页笔画过密，请增大字号或插入分页。')
    # The presentation transform is part of the preview cache key, even if
    # two different paper sizes happen to produce identical machine moves.
    h = sha256(f"{sheet['width']}:{sheet['height']}:{sheet['rotate']}:".encode())
    for part in parts:
        h.update(bytes.fromhex(part.info['digest']))
    coords = [on_paper(x,210-y,sheet) for x,y,p in points]
    xs,ys = zip(*coords)
    info = dict(meta, count=len(points), strokes=len(starts), packets=len(parts),
                bounds=[min(xs),min(ys),max(xs),max(ys)], digest=h.hexdigest(),
                seconds=sum(p.info['seconds'] for p in parts))
    return Page(tuple(points), parts[0].payload if len(parts)==1 else b'', info, tuple(parts))
