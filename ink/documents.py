"""Document front end. Paginate in reader millimetres, without rasterising any ink."""
from dataclasses import dataclass, field
from math import ceil, cos, floor, sin, tau
import re

from .glyphs import glyph
from .layout import MAX_PARTS, MAX_POINTS, partition
from .placement import EDITOR, conditions, locate, on_sheet, validate
from .strokes import draw
from .tables import cells, row_groups, segments


DEFAULTS = dict(mode='document', text='', page=1, width=210, height=297, left=15, right=15,
                top=21, bottom=16, pitch=12, cell=9, size=8.5, indent=2, pressure=1,
                font='brush', ruling='ruled', borders='draw')
LIMITS = dict(width=(70,297), height=(70,297), left=(0,290), right=(0,290), top=(0,290),
              bottom=(0,290), pitch=(6,40), cell=(6,30), size=(6,24), indent=(0,4),
              pressure=(0,8), page=(1,64))


def number(value, low, high):
    return (type(value) in (int,float) and low <= value <= high and
            abs(value*10 - round(value*10)) < 1e-7)


def settings(data):
    if type(data) is not dict or data.keys()-DEFAULTS.keys()-EDITOR:
        raise ValueError('文稿包含未知字段。')
    validate(data)
    s = DEFAULTS | data
    for key,(low,high) in LIMITS.items():
        if not number(s[key],low,high) or (key in ('indent','pressure','page') and type(s[key]) is not int):
            raise ValueError(f'{key} 应为 {low} 到 {high}，毫米值最多一位小数。')
    if (s['mode']!='document' or s['ruling'] not in ('blank','ruled','grid') or
            s['borders'] not in ('draw','printed','three') or s['font'] not in ('brush','serif','sans')):
        raise ValueError('文稿选项无效。')
    if not isinstance(s['text'],str) or (not s['text'].strip() and not s.get('extras')) or len(s['text'])>6000:
        raise ValueError('请输入 1 至 6000 个字符。')
    if min(s['width'],s['height'])>210:
        raise ValueError('纸张须能放入 297 × 210 mm 工作区。')
    if s['size']>min(s['pitch'],s['cell']):
        raise ValueError('字号不能超过行高或格宽。')
    return s


def advance(ch, grid=False):
    return .6 if not grid and ch.isascii() else 1


def measure(text, cell, grid=False):
    return cell*sum(advance(ch,grid) for ch in text)


def wrap(text, width, cell, grid=False, indent=0):
    """Return (first-line inset, text) without discarding intervening spaces."""
    i = 0
    while i<len(text):
        used = indent*cell
        j = i
        while j<len(text) and used+advance(text[j],grid)*cell <= width+1e-7:
            used += advance(text[j],grid)*cell
            j += 1
        if j==i:
            raise ValueError('行或单元格太窄，请调整列宽、缩进或格宽。')
        if j<len(text) and j-i>1 and (text[j] in '，。？！、；：）》】”’.,?!' or text[j-1] in '（《【“‘'):
            j -= 1
        yield indent*cell, text[i:j]
        i, indent = j, 0


@dataclass
class Draft:
    runs: list = field(default_factory=list)
    routes: list = field(default_factory=list)
    guides: list = field(default_factory=list)
    fields: list = field(default_factory=list)
    rows: int = 0
    block: dict | None = None
    body_rows: int = 0
    run_keys: list = field(default_factory=list)
    route_keys: list = field(default_factory=list)
    guide_keys: list = field(default_factory=list)
    blocks: dict = field(default_factory=dict)
    fragments: dict = field(default_factory=dict)

    def fragment(self, unit, begin, end):
        # Half-open offsets in the original paragraph or absolute source rows.
        # A repeated table header is shared and belongs to no single page.
        part = self.fragments.setdefault(self.block['key'], dict(unit=unit, begin=begin))
        part['end'] = end

    def tag(self, keys, vertices):
        if self.block is None:  # stationery, independent of the writer
            keys.append(None)
            return
        key = self.block['key']
        keys.append(key)
        entry = self.blocks.setdefault(key, (self.block, []))
        entry[1].extend(vertices)

    def placements(self, s):
        places = {}
        fields = []
        for key,(tag,vertices) in self.blocks.items():
            xs,ys = zip(*tag.get('circle',vertices))
            uid = key if isinstance(key,str) else f"{key}:{s['page']}"
            place = locate(s,uid,tag['kind'],(min(xs),min(ys),max(xs),max(ys)),
                           start=tag.get('start'),end=tag.get('end'),spans=[])
            if key in self.fragments:
                place.meta['fragment'] = self.fragments[key]
            if 'text_size' in tag:
                place.meta.update(textSize=tag['text_size'],maxSize=min(tag['cell'],s['pitch']))
            places[key] = place
            if tag['kind'] in ('填空','居中'):
                box = place.meta['box']
                x,y,w,h = (box[k] for k in 'xywh')
                if any(x<r and a<x+w and y<b and c<y+h for a,c,r,b in fields):
                    raise ValueError('填写框有重叠，请检查坐标。')
                fields.append((x,y,x+w,y+h))
        return places

    def label(self, text, x, y, span, cell, size, align='left', grid=False):
        self.block['text_size'] = size
        self.block['cell'] = min(cell,self.block.get('cell',cell))
        width = measure(text,cell,grid)
        if width>span+1e-6:
            raise ValueError('标注宽度不足，请精简标签或减少数据项。')
        if align=='center':
            gap = (span-width)/2
            x += floor(gap/cell+1e-7)*cell if grid else gap
        self.tag(self.run_keys, [(x,y-size/2),(x+width,y+size/2)])
        self.runs.append((text,x,y,cell,size,grid))

    def line(self, *points, guide=False):
        self.tag(self.guide_keys if guide else self.route_keys,points)
        (self.guides if guide else self.routes).append(points)

    def box(self, x,y,w,h,guide=False):
        self.line((x,y),(x+w,y),(x+w,y+h),(x,y+h),(x,y),guide=guide)

    def compile(self, s, total):
        w,h = s['width'],s['height']
        sheet = dict(width=w,height=h,rotate=h>w)
        points, names = [], set()

        places = self.placements(s)
        guides = [[places[key].map(x,y) for x,y in path] if key is not None else path
                  for key,path in zip(self.guide_keys,self.guides,strict=True)]

        def point(x,y,p):
            if not on_sheet(x,y,w,h):
                raise ValueError('轨迹超出纸面，请调整纸张或填空位置。')
            u,v = (h-y,210-x) if h>w else (x,210-y)
            points.append((round(u*128)/128, round(v*128)/128, place.weight(p)))

        ordinals = dict.fromkeys(places,0)
        for key,route in zip(self.route_keys,self.routes,strict=True):
            place = places[key]
            style = s.get('adjust',{}).get(place.meta['id'],{})
            place.meta['hasRoutes'] = True
            spans = place.meta['spans']
            # Seed from the original stroke, never from its edited position or
            # a page-wide index that would change when another item is removed.
            seed = f'{route[0]}:{route[-1]}:{ordinals[key]}'
            ordinals[key] += 1
            # Each data vertex is a measured value, even on a straight segment.
            anchors = place.meta['kind'] in ('折线','曲线')
            mapped = [place.map(x,y) for x,y in route]
            for stroke in draw(mapped,style,seed,w,h,anchors=anchors):
                start = len(points)
                if start+len(stroke)>MAX_PARTS*MAX_POINTS or len(stroke)>MAX_POINTS:
                    raise ValueError('线条过密，请降低细节、厚度或拆图。')
                for i,(x,y) in enumerate(stroke):
                    point(x,y,1 if i else 0)
                spans.append([start,len(points)])
        chars = 0
        for key,(text,x,y,cell,size,grid) in zip(self.run_keys,self.runs,strict=True):
            place = places[key]
            # Leave the cell centres fixed for ruled paper, even when changing type size.
            overrides = s.get('adjust',{}).get(place.meta['id'],{})
            if 'size' in overrides:
                size = overrides['size']
                if size>place.meta['maxSize']+1e-6:
                    raise ValueError('对象字号不能超过格宽或行高。')
            pressure = overrides.get('pressure',s['pressure'])
            start = len(points)
            for ch in text:
                step = cell*advance(ch,grid)
                cx = x+step/2
                x += step
                if ch.isspace():
                    continue
                chars += 1
                face, strokes = glyph(ch,place.font)
                names.add(face)
                for stroke in strokes:
                    for u,v,p in stroke:
                        point(*place.map(cx+(u-8)*size/16,y+(v-8)*size/16),(pressure or p) if p else 0)
            place.meta['spans'].append([start,len(points)])
        return partition(points,dict(sheet=sheet, page=s['page'], pages=total, guides=guides,
                                     items=[p.meta for p in places.values()],conditions=conditions(s),
                                     fonts=sorted(names), lines=self.rows, chars=chars))


class Layout:
    def __init__(self,s):
        self.s = s
        self.x, self.pitch, self.cell, self.size = s['left'],s['pitch'],s['cell'],s['size']
        self.span = s['width']-self.x-s['right']
        self.grid = s['ruling']=='grid'
        self.capacity = floor((s['height']-s['top']-s['bottom'])/self.pitch+1e-7)
        if self.grid:
            self.span = self.cell*floor(self.span/self.cell+1e-7)
        if self.span<self.cell or self.capacity<1:
            raise ValueError('页边距内至少需容纳一行一格。')
        self.block = None
        self.pages = []
        self.new()

    def new(self):
        if len(self.pages)>=64:
            raise ValueError('超过 64 页，请分成多份文稿。')
        self.page = Draft(block=self.block)
        self.pages.append(self.page)
        self.kind = None

    def reserve(self, rows):
        if self.kind=='form':
            raise ValueError('定位填空请单独成页，用 --- 和正文隔开。')
        if rows>self.capacity:
            raise ValueError('整块内容放不下一页，请缩短内容或调整行高、边距。')
        if self.page.rows+rows>self.capacity:
            self.new()
        self.kind = 'body'
        y = self.s['top'] + self.page.rows*self.pitch
        self.page.rows += rows
        self.page.body_rows += rows
        return y

    def paragraph(self, text):
        title, sub = text.startswith('# '), text.startswith('## ')
        text = text.removeprefix('\\')
        heading = title or sub
        if heading:
            text = text[2+int(sub):].strip()
            if not text:
                raise ValueError('标题不能为空。')
        factor = 1 if self.grid or not heading else min(1.35 if title else 1.12,self.pitch/self.size)
        cell, size = self.cell*factor, self.size*factor
        offset = 0
        for inset,line in wrap(text,self.span,cell,self.grid,0 if heading else self.s['indent']):
            y = self.reserve(1)
            self.page.fragment('chars',offset,offset+len(line))
            offset += len(line)
            self.page.label(line,self.x+inset,y+self.pitch/2,self.span-inset,cell,size,
                            'center' if title else 'left',self.grid)

    def shape(self, kind, spec):
        # Coordinates on a fixed sheet share the same origin as preprinted fields.
        if self.kind=='body':
            raise ValueError('定位图形与流式正文请用 --- 分页。')
        self.kind = 'form'
        args = list(map(float, spec.replace(',', ' ').split()))
        w,h = self.s['width'],self.s['height']
        if kind=='线' and 4<=len(args)<=1000 and len(args)%2==0:
            path = list(zip(args[::2],args[1::2]))
        elif kind=='框' and len(args)==4 and min(args[2:])>0:
            x,y,a,b = args
            path = [(x,y),(x+a,y),(x+a,y+b),(x,y+b),(x,y)]
        elif kind=='圆' and len(args)==3 and 1<=args[2]<=105:
            x,y,r = args
            if not (on_sheet(x-r,y-r,w,h) and on_sheet(x+r,y+r,w,h)):
                raise ValueError('圆超出纸面。')
            self.page.block['circle'] = [(x-r,y-r),(x+r,y+r)]
            n = max(24,ceil(tau*r/2))
            path = [(x+r*cos(tau*i/n),y+r*sin(tau*i/n)) for i in range(n+1)]
        else:
            raise ValueError('检查图形参数：线为至少两个坐标点，框为左上宽高，圆为圆心与半径。')
        if not all(on_sheet(x,y,w,h) for x,y in path):
            raise ValueError('图形超出纸面。')
        if any(abs(x-a)+abs(y-b)<.02 for (x,y),(a,b) in zip(path,path[1:])):
            raise ValueError('相邻点过近，请删除重复点。')
        self.page.line(*path)

    def field(self, spec, centered=False):
        args = spec.split(maxsplit=4)
        if self.kind=='body' or len(args)!=5:
            raise ValueError('填空需单独成页，格式：@填空 左 上 宽 高 文字。')
        x,y,w,h = map(float,args[:4])
        if not (w>0 and h>0 and on_sheet(x,y,self.s['width'],self.s['height'])
                and on_sheet(x+w,y+h,self.s['width'],self.s['height'])):
            raise ValueError('填写框超出纸面或宽高无效。')
        if not self.s.get('adjust') and any(x<r and a<x+w and y<b and c<y+h for a,c,r,b in self.page.fields):
            raise ValueError('填写框有重叠，请检查坐标。')
        self.kind = 'form'
        self.page.fields.append((x,y,x+w,y+h))
        # A resized text box changes wrapping. Position and paper compensation
        # still use the same placement transform as all other objects.
        key = self.page.block['key']
        uid = key if isinstance(key,str) else f'{key}:{len(self.pages)}'
        change = self.s.get('adjust',{}).get(uid,{})
        w,h,size = change.get('w',w),change.get('h',h),change.get('size',self.size)
        self.page.box(x,y,w,h,guide=True)
        lines = list(wrap(args[4],w-2,self.cell,self.grid))
        if (len(lines)-1)*self.pitch+size>h:
            raise ValueError('文字超出填写框高度，请增加高度或精简内容。')
        self.page.rows += len(lines)
        for i,(_,line) in enumerate(lines):
            cy = y+h/2+(i-(len(lines)-1)/2)*self.pitch
            self.page.label(line,x+1,cy,w-2,self.cell,size,
                            'center' if centered else 'left',self.grid)

    def table(self, lines, widths):
        rows = [[cell.strip() for cell in line[1:-1].split('|')] for line in lines]
        if any(not line.endswith('|') for line in lines):
            raise ValueError('每行表格请用 | 开头和结尾。')
        grid = cells(rows)
        n = len(grid[0])
        widths = widths if widths is not None else [self.span/n]*n
        if len(widths)!=n or any(not w>=self.cell+2 for w in widths) or sum(widths)>self.span+1e-6:
            raise ValueError('请检查列数、列宽（至少格宽加 2 mm）和总宽度。')
        printed = self.s['borders']=='printed'
        three = self.s['borders']=='three'
        xs = [self.x]
        for w in widths:
            xs.append(xs[-1]+w)

        # Resolve each height constraint at its last row, once the earlier
        # rows' contributions are known. A label is laid out only once.
        heights = [1]*len(grid)
        labels = [[] for _ in grid]
        for r,row in enumerate(grid):
            for c,cell in enumerate(row):
                if cell.col!=c or cell.bottom!=r+1:
                    continue
                width = xs[cell.right]-xs[c]-2
                lines = [line for _,line in wrap(cell.text,width,self.cell)]
                heights[r] = max(heights[r],len(lines)-sum(heights[cell.row:r]))
                labels[cell.row].append((c,cell.bottom-cell.row,width,lines))

        groups = row_groups(grid)
        header = next(groups)
        head_height = sum(heights[:header.stop])

        def draw(indices, height):
            ys = [self.reserve(height)]
            for r in indices:
                ys.append(ys[-1]+heights[r]*self.pitch)
            for k,y in enumerate(ys):
                if three and k not in (0,len(header),len(indices)):
                    continue
                visible = (k==0 or k==len(indices) or grid[indices[k-1]][c] is not grid[indices[k]][c]
                           for c in range(n))
                for a,b in segments(xs,visible):
                    if k%2 and (not three or k==len(header)):
                        a,b = b,a
                    self.page.line((a,y),(b,y),guide=printed)
            if not three:
                for c,x in enumerate(xs):
                    visible = (c==0 or c==n or grid[r][c-1] is not grid[r][c] for r in indices)
                    for a,b in segments(ys,visible):
                        if not c%2:
                            a,b = b,a
                        self.page.line((x,a),(x,b),guide=printed)
            for k,r in enumerate(indices):
                for c,h,width,lines in sorted(labels[r]):
                    center = (ys[k]+ys[k+h])/2
                    for i,line in enumerate(lines):
                        cy = center+(i-(len(lines)-1)/2)*self.pitch
                        self.page.label(line,xs[c]+1,cy,width,self.cell,self.size,'center')
                if r>=header.stop and 'end' in self.block:
                    number = self.block['end']-len(grid)+1+r
                    self.page.fragment('rows',number,number+1)

        indices, height = list(header),head_height
        for group in groups:
            needed = sum(heights[r] for r in group)
            if head_height+needed>self.capacity:
                raise ValueError('表头和一组数据行放不下一页，请拆分合并格或增加列宽。')
            if self.page.rows+height+needed>self.capacity:
                if len(indices)>len(header):
                    draw(indices,height)
                self.new()
                indices, height = list(header),head_height
            indices.extend(group)
            height += needed
        draw(indices,height)

    def chart(self, kind, spec):
        values = []
        for token in spec.split():
            match = re.fullmatch(r'([^:：]+)[:：]([+-]?\d{1,6}(?:\.\d{1,3})?)',token)
            if not match:
                raise ValueError('图表数据格式：周一:2 周二:3.5 周三:-1')
            label, raw = match.groups()
            values.append((label,raw,float(raw)))
        if not 2<=len(values)<=12:
            raise ValueError('图表需 2 至 12 项数据。')
        unit = min(self.cell,8)
        size = min(unit,self.size)
        step = (self.span-unit)/len(values)
        if step<unit*1.6:
            raise ValueError('数据项太多，请分图绘制。')
        count = max(5,round(72/self.pitch))
        y = self.reserve(count)
        x = self.x+unit
        bottom = y+count*self.pitch
        nums = [v for _,_,v in values]+[0]
        lo,hi = min(nums),max(nums)
        if hi==lo:
            hi = 1
        top,base = y+1.3*size,bottom-2.6*size
        scale = (base-top)/(hi-lo)
        zero = base+lo*scale
        page = self.page
        page.line((x,y+size*.5),(x,base+size*.4))
        page.line((x,zero),(self.x+self.span,zero))
        page.label('0',self.x,zero,unit,unit,size,'center')
        path = []
        for i,(label,raw,value) in enumerate(values):
            start = x+i*step
            cx,cy = start+step/2, zero-value*scale
            page.label(label,start+1,bottom-size*.65,step-2,unit,size,'center')
            # Keep labels outside the polyline's range, including steep segments.
            level = (top if value>=0 else base) if kind=='折线' else cy
            page.label(raw,start+1,level+(-.74 if value>=0 else .74)*size,step-2,unit,size,'center')
            if kind=='柱图':
                half = step*.24
                if value:
                    page.line((cx-half,zero),(cx-half,cy),(cx+half,cy),(cx+half,zero))
            else:
                path.append((cx,cy))
                page.box(cx-.85,cy-.85,1.7,1.7)
        if path:
            page.line(*path)

    def curve(self, spec):
        raw = [pair.split(',') for pair in spec.split()]
        if not 2<=len(raw)<=80 or any(len(pair)!=2 or any(not re.fullmatch(
                r'[+-]?\d{1,6}(?:\.\d{1,3})?',v) for v in pair) for pair in raw):
            raise ValueError('曲线需 2 到 80 对数字，如 0,0 1,2 3,6。')
        xy = [(float(a),float(b)) for a,b in raw]
        if any(x>=u for (x,_),(u,_) in zip(xy,xy[1:])):
            raise ValueError('曲线横坐标须严格递增。')
        xmin,xmax = xy[0][0],xy[-1][0]
        ymin,ymax = min(y for _,y in xy),max(y for _,y in xy)
        if ymin==ymax:
            ymin -= 1
            ymax += 1
        count = ceil(82/self.pitch)
        y = self.reserve(count)
        a,b = self.x+42, self.x+self.span-22
        if b-a<45:
            raise ValueError('数值曲线请至少留出 109 mm 行宽。')
        top,bottom = y+5,y+count*self.pitch-13
        page = self.page
        page.line((a,top),(a,bottom),(b,bottom))
        for i in range(5):
            x = a+(b-a)*i/4
            v = bottom-(bottom-top)*i/4
            page.line((x,bottom),(x,bottom+1.5))
            page.line((a-1.5,v),(a,v))
        for val,x in ((xmin,a),(xmax,b)):
            page.label(str(val).removesuffix('.0'),x-21,bottom+7,42,6,6,'center')
        for val,v in ((ymin,bottom),(ymax,top)):
            page.label(str(val).removesuffix('.0'),self.x,v,40,6,6,'center')
        path = [(a+(x-xmin)*(b-a)/(xmax-xmin),bottom-(v-ymin)*(bottom-top)/(ymax-ymin))
                for x,v in xy]
        page.line(*path)
        for x,v in path:
            page.box(x-.8,v-.8,1.6,1.6)

    def flow(self,spec):
        labels = [item.strip() for item in re.split('[>→]',spec)]
        if not 2<=len(labels)<=8 or not all(labels):
            raise ValueError('流程图用 > 分隔 2 至 8 个步骤。')
        gap = 10
        span = (self.span-gap*(len(labels)-1))/len(labels)
        lines = [list(wrap(text,span-4,self.cell)) for text in labels]
        count = max(map(len,lines))+1
        y = self.reserve(count)
        cy = y+count*self.pitch/2
        for i,items in enumerate(lines):
            x = self.x+i*(span+gap)
            self.page.box(x,y+2,span,count*self.pitch-4)
            for k,(_,line) in enumerate(items):
                self.page.label(line,x+2,cy+(k-(len(items)-1)/2)*self.pitch,span-4,
                                self.cell,self.size,'center')
            if i:
                self.page.line((x-gap+1,cy),(x-1,cy))
                self.page.line((x-4,cy-2),(x-1,cy),(x-4,cy+2))

    def paginate(self):
        lines = self.s['text'].rstrip().replace('\r\n','\n').replace('\r','\n').replace('\t','    ').split('\n')
        i = 0
        while i<len(lines):
            line = lines[i].rstrip()
            i += 1
            start = i
            kind = '标题' if line.startswith('# ') else '小标题' if line.startswith('## ') else '正文'
            self.block = self.page.block = dict(start=i,end=i,key=i,kind=kind)
            try:
                if line=='---':
                    self.new()
                elif not line:
                    if self.page.rows and self.page.rows<self.capacity and self.kind=='body':
                        self.page.rows += 1
                elif line.startswith(('|','@列宽 ')):
                    widths = None
                    if line.startswith('@列宽 '):
                        widths = [float(w) for w in line.split()[1:]]
                        if i==len(lines) or not lines[i].startswith('|'):
                            raise ValueError('列宽下一行应紧跟表格。')
                        i += 1
                    a = i-1
                    while i<len(lines) and lines[i].startswith('|'):
                        i += 1
                    if self.kind=='form':
                        raise ValueError('表格与填空需分页。')
                    self.block.update(kind='表格',end=i)
                    self.table([v.rstrip() for v in lines[a:i]],widths)
                elif line.startswith('@'):
                    op,_,spec = line[1:].partition(' ')
                    self.block.update(kind=op)
                    if op in ('柱图','折线'):
                        self.chart(op,spec)
                    elif op=='曲线':
                        self.curve(spec)
                    elif op=='流程':
                        self.flow(spec)
                    elif op in ('填空','居中'):
                        self.field(spec,op=='居中')
                    elif op in ('框','圆','线'):
                        self.shape(op,spec)
                    else:
                        raise ValueError('未知指令。要原样写出这些文字，请在行首加反斜杠。')
                else:
                    self.paragraph(line)
            except ValueError as error:
                raise ValueError(f'第 {start} 行：{error}') from None
        pages = [p for p in self.pages if p.routes or any(t.strip() for t,*_ in p.runs)]
        # Keep ranges only for blocks that actually span sheets. A normal
        # single-page delete includes the header, optional widths or prefix.
        owners = {}
        for page in pages:
            for key in page.fragments:
                owners.setdefault(key,[]).append(page)
        for key,group in owners.items():
            if len(group)==1:
                del group[0].fragments[key]
        # Floating annotations do not take a row or push the text to another page.
        if not pages and self.s.get('extras'):
            pages = [self.pages[0]]
        for i,extra in enumerate(self.s.get('extras',[])):
            if extra['page']>len(pages):
                raise ValueError('浮动对象的目标页不存在，请先恢复分页。')
            self.page = pages[extra['page']-1]
            self.kind = None
            self.overlay(f'o{i}', extra['source'])
        if not pages:
            raise ValueError('本稿没有可书写内容。')
        return pages

    def overlay(self, key, source):
        # Float a whole table, chart or collection of pen lifts as one editable object.
        table = source.startswith(('|','@列宽 '))
        op,spec = ('表格',source) if table else source[1:].split(' ',1)
        self.page.block = dict(key=key,kind=op)
        if op in ('填空','居中'):
            self.field(spec,op=='居中')
        elif op in ('图片','SVG'):
            for stroke in spec.split(';'):
                self.shape('线',stroke)
        elif op in ('线','框','圆'):
            self.shape(op,spec)
        else:
            # Reuse the normal flow compiler in a fresh frame. Do not consume
            # body rows or allow an overlay to create new document pages.
            frame = Layout(self.s)
            frame.page.block = frame.block = self.page.block
            if table:
                rows = spec.splitlines()
                widths = None
                if rows[0].startswith('@列宽 '):
                    widths = [float(w) for w in rows.pop(0).split()[1:]]
                if not rows or not all(row.startswith('|') for row in rows):
                    raise ValueError('请检查表格行。')
                frame.table(rows,widths)
            elif op in ('柱图','折线'):
                frame.chart(op,spec)
            elif op=='曲线':
                frame.curve(spec)
            else:
                frame.flow(spec)
            if len(frame.pages)>1:
                raise ValueError('浮动表格须放在一页内，请改用文稿的「插入」自动分页。')
            for attr in ('routes','route_keys','guides','guide_keys','runs','run_keys'):
                getattr(self.page,attr).extend(getattr(frame.page,attr))
            self.page.blocks.update(frame.page.blocks)

    def guides(self, page):
        page.block = None
        if self.s['ruling']=='blank' or not page.body_rows:
            return
        y = self.s['top']
        for i in range(self.capacity+1):
            h = y+i*self.pitch
            page.line((self.x,h),(self.x+self.span,h),guide=True)
        if self.grid:
            for j in range(round(self.span/self.cell)+1):
                x = self.x+j*self.cell
                page.line((x,y),(x,y+self.capacity*self.pitch),guide=True)


def compose_document(data):
    s = settings(data)
    layout = Layout(s)
    pages = layout.paginate()
    if s['page']>len(pages):
        raise ValueError(f'文稿只有 {len(pages)} 页，请检查页码。')
    page = pages[s['page']-1]
    layout.guides(page)
    return page.compile(s,len(pages))


def compose_book(data):
    """One pagination pass for all pages. Compile before the FIFO is changed."""
    s = settings(data)
    layout = Layout(s)
    pages = layout.paginate()
    if len(pages)>16:
        raise ValueError('整份模拟限 16 页，较长文稿请逐页提交。')
    results = []
    for i,page in enumerate(pages,1):
        layout.guides(page)
        try:
            results.append(page.compile(s | dict(page=i),len(pages)))
        except ValueError as error:
            raise ValueError(f'第 {i} 页：{error}') from None
    return results
