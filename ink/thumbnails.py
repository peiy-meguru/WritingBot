"""Small, upright first pages of the built-in examples, outside the job queue."""
from functools import lru_cache
from io import BytesIO

from PIL import Image, ImageDraw

from .documents import compose_document
from .recipes import LIBRARY, expand


@lru_cache(maxsize=len(LIBRARY))
def thumbnail(name):
    if name not in LIBRARY:
        raise KeyError(name)
    preview = compose_document(expand({'name': name})).preview()
    sheet = preview['sheet']
    w,h = sheet['width'],sheet['height']
    scale = 320/max(w,h)
    size = round(w*scale),round(h*scale)
    image = Image.new('RGB',tuple(n*3 for n in size),'white')
    draw = ImageDraw.Draw(image)
    sx,sy = (image.width-1)/w,(image.height-1)/h
    for line in preview['guides']:
        draw.line([(x*sx,y*sy) for x,y in line],fill='#8faed3',width=3)
    # Preserve pen lifts and make fine lines legible at card size.
    stroke = []
    for x,y,pressure in preview['points']:
        if not pressure and stroke:
            draw.line(stroke,fill='#142743',width=3)
            stroke.clear()
        stroke.append((x*sx,y*sy))
    draw.line(stroke,fill='#142743',width=3)
    out = BytesIO()
    image.resize(size,Image.Resampling.LANCZOS).save(out,format='PNG')
    return out.getvalue()
