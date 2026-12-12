"""Bounded orthographic rasterization for flat Unity floor plans. No 3-D export."""
import math
import re
from time import monotonic

import numpy as np
from PIL import Image, ImageDraw

PALETTE = [
    (r'wall|fence|gate|partition|barrier|barricad|стен|забор|перегород', (224, 199, 144)),
    (r'water|lake|river|sea\b|pond|pool|вода|озер|рек[аи]', (65, 145, 165)),
    (r'grass|tree|garden|forest|bush|plant|nature|дерев|трав|лес', (96, 142, 93)),
    (r'stair|ladder|ramp|лестниц', (222, 150, 87)),
    (r'road|rail|bridge|асфальт|дорог|мост', (131, 146, 154)),
    (r'floor|tile|slab|ground|terrain|land|плит|пол\b|земл', (113, 144, 131)),
    (r'door|entry|entrance|exit|вход|выход|дверь', (216, 104, 76)),
]
SWATCHES = [(re.compile(k, re.I), c) for k,c in PALETTE]

def tint(name):
    return next((color for match,color in SWATCHES if match.search(name)), (160, 169, 147))

def _raster(points, faces, colors, uv, texture_id, images, width, height, end):
    """Vectorize batches of triangles without allocating nTriangles × nPixels."""
    tri=points[faces]
    lo=np.maximum(0,np.ceil(tri[:,:,:2].min(axis=1)-.5)).astype('i4')
    hi=np.minimum([width-1,height-1],np.floor(tri[:,:,:2].max(axis=1)-.5)).astype('i4')
    size=(hi-lo)+1
    dx=tri[:,1]-tri[:,0]
    dy=tri[:,2]-tri[:,0]
    normal=np.cross(dx,dy)
    area=normal[:,2]
    lit=np.sign(area)*(normal[:,0]*-.31+normal[:,1]*-.33+area*.87)/np.maximum(np.linalg.norm(normal,axis=1),.00001)
    light=np.clip(.76+.33*lit,.55,1.08)
    mask=(np.abs(area)>.001)&(size[:,0]>0)&(size[:,1]>0)
    # The per-pixel owner is the triangle with the greatest height, not merely
    # the last mesh in the prefab. Use shared indices for color and depth.
    depth=np.full(width*height,-np.inf,dtype='f4')
    rgba=np.zeros((width*height,3),dtype='u1')
    work=0
    task=np.flatnonzero(mask)
    bins=np.ceil(np.log2(np.maximum(1,size[task].astype('f4')))).astype('i4')
    groups=bins[:,0]*32+bins[:,1]
    capped=False
    for g in np.unique(groups):
        block=task[groups==g]
        step_x=1<<int(g//32)
        step_y=1<<int(g%32)
        count=max(1,140000//(step_x*step_y))
        def tiles():
            for start in range(0,len(block),count):
                group=block[start:start+count]
                tw=int(max(size[group,0]));th=int(max(size[group,1]))
                band=max(1,140000//(tw*len(group)))
                for off in range(0,th,band):yield group,tw,min(band,th-off),off
        for idx,tw,th,off in tiles():
            if work>42_000_000 or monotonic()>end:
                capped=True
                break
            work+=tw*th*len(idx)
            xx=np.arange(tw,dtype='i4')[None,None,:]+lo[idx,0,None,None]
            yy=np.arange(off,off+th,dtype='i4')[None,:,None]+lo[idx,1,None,None]
            sx=xx.astype('f4')+.5-tri[idx,0,0,None,None]
            sy=yy.astype('f4')+.5-tri[idx,0,1,None,None]
            inv=1./area[idx,None,None]
            b=(sx*dy[idx,1,None,None]-sy*dy[idx,0,None,None])*inv
            c=(sy*dx[idx,0,None,None]-sx*dx[idx,1,None,None])*inv
            keep=((b>=-.00001)&(c>=-.00001)&(b+c<=1.00001)&
                  (xx<=hi[idx,0,None,None])&(yy<=hi[idx,1,None,None]))
            q,r,s=np.nonzero(keep)
            if not len(q):continue
            t=idx[q]
            pix=(lo[t,1]+r+off)*width+lo[t,0]+s
            a=b[q,r,s];d=c[q,r,s]
            z=tri[t,0,2]+dx[t,2]*a+dy[t,2]*d
            rgb=colors[t].copy()
            material=texture_id[t]
            visible=np.ones(len(t),dtype=bool)
            if images is not None:
                m=np.flatnonzero(material>=0)
                if len(m):
                    tex=uv[faces[t[m]]]
                    coord=tex[:,0]+a[m,None]*(tex[:,1]-tex[:,0])+d[m,None]*(tex[:,2]-tex[:,0])
                    xy=np.floor((coord%1.)*images.shape[1]).astype('i4')%images.shape[1]
                    sample=images[material[m],xy[:,1],xy[:,0]]
                    rgb[m]=sample[:,:3]
                    visible[m]=sample[:,3]>32
            chosen=visible & (z>=depth[pix])
            if not chosen.any():continue
            np.maximum.at(depth,pix[chosen],z[chosen])
            top=chosen & (z>=depth[pix])
            rgba[pix[top]]=np.clip(rgb[top]*light[t[top],None],0,255).astype('u1')
        if capped:break
    return depth.reshape(height,width),rgba.reshape(height,width,3),capped

def project(parts, textures, resolution, end, axis='XZ'):
    """Parts contain world-space arrays. Return a flat image and projection data."""
    if not parts or monotonic()>=end:return None
    xyz=np.concatenate([p[0] for p in parts])
    uv=np.concatenate([p[2] if p[2] is not None else np.zeros((len(p[0]),2),dtype='f4') for p in parts])
    many=[];colors=[];ids=[];offset=0
    for v,f,u,color,texture in parts:
        many.append(f+offset)
        offset+=len(v)
        colors.append(np.broadcast_to(np.asarray(color,'u1'),(len(f),3)))
        ids.append(np.full(len(f),texture,'i2'))
    faces=np.concatenate(many)
    colors=np.concatenate(colors)
    texture_id=np.concatenate(ids)
    if axis=='XY':
        xyz=xyz[:,[0,1,2]]
    else:xyz=xyz[:,[0,2,1]]
    low=xyz.min(axis=0)
    high=xyz.max(axis=0)
    span=high-low
    sx,sy=float(span[0]),float(span[1])
    if not 1e-4<min(sx,sy)<=max(sx,sy)<1e7:return None
    if max(sx,sy)/min(sx,sy)>16:return None
    scale=(resolution-56)/max(sx,sy)
    w=max(250,round(sx*scale)+56);h=max(210,round(sy*scale)+56)
    xyz[:,0]=(xyz[:,0]-low[0])*scale+(w-sx*scale)/2
    xyz[:,1]=(high[1]-xyz[:,1])*scale+(h-sy*scale)/2
    xyz[:,2]=(xyz[:,2]-low[2])*scale
    imagebank=np.stack(textures) if textures else None
    z,rgb,partial=_raster(xyz.astype('f4'),faces,colors,uv,texture_id,imagebank,w,h,end)
    if partial:return None  # never publish a half-rendered floor plan
    filled=np.isfinite(z)
    if filled.sum()<max(70,w*h*.0015):return None
    # Relief, shadows and edge lines use screen-space distances at this scale.
    shadow=np.zeros_like(z)
    edge=np.zeros_like(z)
    for k in (3,7,12):
        shadow=np.maximum(shadow,np.roll(z,(k,k),(0,1))>z+k*1.1)
    for d in (-2,2):
        for axisn in (0,1):
            edge+=(np.roll(z,d,axis=axisn)>z+2.)
    rgb=np.clip(rgb*(1-.16*shadow-.065*edge)[:,:,None],0,255).astype('u1')
    sheet=np.full((h,w,3),(20,44,43),dtype='u1')
    unit=10**math.floor(math.log10(95/scale))
    unit*=next((n for n in (1,2,5,10) if n*unit*scale>=55),10)
    step=max(1,int(round(unit*scale)))
    x0=round((w-sx*scale)/2);y0=round((h-sy*scale)/2)
    sheet[y0::step,:]=[30,57,54];sheet[:,x0::step]=[30,57,54]
    sheet[filled]=rgb[filled]
    im=Image.fromarray(sheet)
    pen=ImageDraw.Draw(im)
    col=(205,224,183)
    pen.line((14,h-14,14+step,h-14),fill=col,width=2)
    for x in (14,14+step):pen.line((x,h-17,x,h-11),fill=col,width=2)
    pen.text((20+step,h-21),f'{unit:g} u',fill=col)
    pen.text((w-43,h-21),f'+{axis[1]} ^',fill=col)
    return im,dict(span=[round(sx,3),round(sy,3)],axis=axis,coverage=round(float(filled.mean()),4),
                   triangles=len(faces),scale=round(scale,4),grid=unit)

