"""Editable objects in upright paper millimetres, before controller quantization."""
from dataclasses import dataclass
from math import cos, isfinite, radians, sin
import re


# Physical inputs to the plant, never firmware speed or PWM commands.
PLANT = {'drag': (.86,.5,1.2), 'power': (1.,.85,1.1), 'wave': (1.,0.,2.), 'ppm': (40,-150,150)}


def numeric(v, lo, hi):
    return type(v) in (int,float) and lo <= v <= hi and isfinite(v)


def on_sheet(x, y, width, height):
    # Inclusive pen-centre bounds. Allow only floating-point arithmetic noise.
    return -1e-7 <= x <= width+1e-7 and -1e-7 <= y <= height+1e-7


def conditions(data):
    machine = data.get('machine', {})
    if type(machine) is not dict or machine.keys()-PLANT.keys():
        raise ValueError('未知机器参数。')
    out = {}
    for key,(default,lo,hi) in PLANT.items():
        v = machine.get(key,default)
        if not numeric(v,lo,hi):
            raise ValueError(f'{key} 范围为 {lo} 至 {hi}。')
        if v != default:
            out[key] = v
    return out


OBJECT_KEYS = {'x','y','w','h','pressure','font','size','centerX','centerY',
               'hand','thickness','lineStyle','angle'}


def validate(data):
    conditions(data)
    for k in ('offsetX','offsetY'):
        if not numeric(data.get(k,0),-20,20):
            raise ValueError('整纸补偿限 ±20 mm。')
    changes = data.get('adjust',{})
    if type(changes) is not dict or len(changes)>1024:
        raise ValueError('请检查对象设置。')
    for key,values in changes.items():
        if (not isinstance(key,str) or not re.fullmatch(r'(?:[0-9]{1,4}:[0-9]{1,3}|o[0-9]{1,3})',key)
                or type(values) is not dict or values.keys()-OBJECT_KEYS):
            raise ValueError('对象属性无效。')
        for k,v in values.items():
            if k=='angle':
                if not numeric(v,-360,360):
                    raise ValueError('旋转角度应在 −360° 至 360°。')
            elif k=='pressure':
                if type(v) is not int or not 0<=v<=8:
                    raise ValueError('对象笔压应在 0–8。')
            elif k=='hand':
                if type(v) is not int or not 0<=v<=3:
                    raise ValueError('笔迹模仿应在 0–3。')
            elif k=='thickness':
                if type(v) is not int or not 1<=v<=4:
                    raise ValueError('线条厚度应为 1–4 遍。')
            elif k=='lineStyle':
                if v not in ('solid','dashed'):
                    raise ValueError('线形应为实线或虚线。')
            elif k in ('centerX','centerY'):
                if k[-1].lower() in values or not numeric(v,-20,20):
                    raise ValueError('同一方向只能选择绝对位置或居中。')
            elif k=='size':
                if not numeric(v,3,40):
                    raise ValueError('字号应在 3–40 mm 以内。')
            elif k=='font':
                if v not in ('brush','serif','sans'):
                    raise ValueError('未知字形。')
            elif not numeric(v,.1 if k in ('w','h') else -20,317):
                raise ValueError('请检查对象的位置和尺寸。')
    extras = data.get('extras',[])
    if type(extras) is not list or len(extras)>256:
        raise ValueError('最多可插入 256 个浮动对象。')
    for item in extras:
        if (type(item) is not dict or item.keys()!={'page','source'} or type(item['page']) is not int
                or not 1<=item['page']<=64 or type(item['source']) is not str):
            raise ValueError('浮动对象的页码或内容无效。')
        source = item['source']
        if source.startswith(('@图片 ','@SVG ')):
            if len(source)>48000 or source.count(';')>=512 or len(source.splitlines())!=1:
                raise ValueError('图形过于复杂，请降低细节或拆图。')
        elif source.startswith(('|','@列宽 ')):
            if len(source)>6000:
                raise ValueError('表格过长，请改用文稿插入。')
        elif (not source.startswith(('@线 ','@框 ','@圆 ','@填空 ','@居中 ','@柱图 ','@曲线 ','@折线 ','@流程 '))
                or len(source.splitlines())!=1 or len(source)>6000):
            raise ValueError('浮动对象的内容无效。')


EDITOR = {'offsetX','offsetY','adjust','extras','machine'}


@dataclass
class Placement:
    meta: dict
    font: str
    pressure: int | None
    a: float
    b: float
    c: float
    d: float
    dx: float
    dy: float

    def map(self, x, y):
        return self.a*x+self.c*y+self.dx, self.d*x+self.b*y+self.dy

    def weight(self, value):
        return self.pressure if value and self.pressure else value


def locate(data, key, kind, bounds, **meta):
    left,top,right,bottom = bounds
    base = dict(x=left,y=top,w=right-left,h=bottom-top)
    changes = data.get('adjust',{}).get(key,{})
    x,y,w,h = [changes.get(k,v) for k,v in base.items()]
    ox,oy = data.get('offsetX',0),data.get('offsetY',0)
    width,height = data.get('width',297),data.get('height',210)
    # In upright, Y-down paper coordinates positive angles turn clockwise.
    # Scale the local frame, then turn about its centre. X/Y always address
    # the top left of the resulting envelope, even on portrait paper.
    angle = (changes.get('angle',0)+180)%360-180
    co,si = round(cos(radians(angle)),14),round(sin(radians(angle)),14)
    bw,bh = abs(co)*w+abs(si)*h, abs(si)*w+abs(co)*h
    if angle and 'x' not in changes:
        x = max(0,min(width-bw,x+(w-bw)/2))
    if angle and 'y' not in changes:
        y = max(0,min(height-bh,y+(h-bh)/2))
    # Remember the compensation at the time of centring. Resizing stays centred,
    # and a subsequent calibration still moves all objects by the same delta.
    if 'centerX' in changes:
        x = (width-bw)/2 - changes['centerX']
    if 'centerY' in changes:
        y = (height-bh)/2 - changes['centerY']
    a = w/base['w'] if base['w'] else 1.
    b = h/base['h'] if base['h'] else 1.
    if not (.05<=a<=20 and .05<=b<=20):
        raise ValueError('缩放超出范围，请调整原内容。')
    if ('w' in changes and not base['w']) or ('h' in changes and not base['h']):
        raise ValueError('直线的零尺寸方向请通过端点调整。')
    if kind=='圆' and abs(a-b)>1e-5:
        raise ValueError('圆的宽高必须相同。')
    if not (on_sheet(x+ox,y+oy,width,height) and on_sheet(x+bw+ox,y+bh+oy,width,height)):
        raise ValueError(f'{kind}超出纸面，请减小位移或尺寸。')
    desc = dict(id=key,kind=kind,base=base,box=dict(x=x+ox,y=y+oy,w=bw,h=bh),
                angle=angle,local=dict(w=w,h=h),**meta)
    dx = x+ox+(bw-co*w+si*h)/2-co*a*left+si*b*top
    dy = y+oy+(bh-si*w-co*h)/2-si*a*left-co*b*top
    return Placement(desc,changes.get('font',data['font']),changes.get('pressure'),
                     co*a,co*b,-si*b,si*a,dx,dy)
