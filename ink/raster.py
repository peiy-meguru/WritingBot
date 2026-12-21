"""Rasterize force samples in work coordinates; only previews retain a prior frame."""
from hashlib import sha256
from io import BytesIO

import numpy as np
from PIL import Image, ImageDraw

from mechanics.contact import width


SIZE = (2970,2100)
TILE = 256
PAD = 6  # output pixels; larger than the Lanczos filter support


def tile_keys(image):
    """Hash the final grayscale pixels after filtering, rotation and compositing."""
    keys = []
    for y in range(0,image.height,TILE):
        for x in range(0,image.width,TILE):
            tile = image.crop((x,y,min(x+TILE,image.width),min(y+TILE,image.height)))
            keys.append(None if tile.getextrema()[0]==255 else sha256(tile.tobytes()).hexdigest())
    return keys


def _contacts(trace):
    wet = trace.force > .055
    # Draw at 20 samples/mm. Keep the same inclusive ellipse bounds and
    # absolute pixel phase in the full render and every potential crop.
    x = trace.tip_x[wet]*20
    y = (210-trace.tip_y[wet])*20
    r = width(trace.force[wet])*10
    boxes = np.rint(np.column_stack((x-r,y-r,x+r,y+r))).astype(np.int32)
    boxes[:,2:] -= 1
    if not len(boxes):
        return boxes
    changed = np.r_[True,np.any(boxes[1:]!=boxes[:-1],axis=1)]
    return boxes[changed]


def _draw(boxes, bounds):
    left,top,right,bottom = bounds
    w,h = int(right-left),int(bottom-top)
    sheet = Image.new('L',(2*w,2*h),255)
    draw = ImageDraw.Draw(sheet)
    for box in (boxes-(2*left,2*top,2*left,2*top)).tolist():
        draw.ellipse(box,fill=0)
    # Pillow may reverse the two passes for very tall images. The first
    # pass rounds to 8 bits, so enforce one order for all aspect ratios.
    horizontal = sheet.resize((w,2*h),Image.Resampling.LANCZOS)
    return horizontal.resize((w,h),Image.Resampling.LANCZOS)


def _full(boxes):
    image = Image.new('L',SIZE,255)
    if len(boxes):
        left,top = boxes[:,:2].min(axis=0)//2-PAD
        right,bottom = boxes[:,2:].max(axis=0)//2+PAD+1
        image.paste(_draw(boxes,(left,top,right,bottom)),(int(left),int(top)))
    return image


def _groups(boxes):
    # Include each disc in every tile its *filtered* footprint could touch.
    # Gather by tile in NumPy rather than visiting each wet sample in Python.
    if not len(boxes):
        return {}
    low = (boxes[:,:2]-2*PAD)//(2*TILE)
    high = (boxes[:,2:]+2*PAD)//(2*TILE)
    last = (np.array(SIZE)-1)//TILE
    low,high = low.clip(0,last),high.clip(0,last)
    span = (high-low).max(axis=0)
    ids,parts = [],[]
    for j in range(span[1]+1):
        for i in range(span[0]+1):
            x,y = low[:,0]+i,low[:,1]+j
            mask = (x<=high[:,0]) & (y<=high[:,1])
            ids.append(y[mask]*(last[0]+1)+x[mask])
            parts.append(boxes[mask])
    ids = np.concatenate(ids)
    order = ids.argsort(kind='stable')
    keys,offsets = np.unique(ids[order],return_index=True)
    groups = np.split(np.concatenate(parts)[order],offsets[1:])
    return {(int(k%(last[0]+1))*TILE,int(k//(last[0]+1))*TILE):v for k,v in zip(keys,groups,strict=True)}


def _update(previous, groups):
    old,image = previous
    dirty = [pos for pos in old.keys() | groups.keys() if not np.array_equal(old.get(pos),groups.get(pos))]
    if not dirty:
        return image
    # A previous frame can still be in use by a second preview worker.
    image = image.copy()
    for x,y in dirty:
        boxes = groups.get((x,y))
        if boxes is None:
            image.paste(255,(x,y,x+TILE,y+TILE))
        else:
            patch = _draw(boxes,(x-PAD,y-PAD,x+TILE+PAD,y+TILE+PAD))
            image.paste(patch.crop((PAD,PAD,TILE+PAD,TILE+PAD)),(x,y))
    return image


def rasterize(trace, *, preview=False, previous=None):
    boxes = _contacts(trace)
    groups = _groups(boxes) if preview else None
    image = _update(previous,groups) if preview and previous else _full(boxes)
    return groups,image


def encode(image):
    buf = BytesIO()
    image.save(buf,format='PNG',dpi=(254,254),compress_level=3)
    return buf.getvalue()
