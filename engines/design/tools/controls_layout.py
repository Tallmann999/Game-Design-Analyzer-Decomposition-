"""Bounded static Unity RectTransform renderer, independent of the Unity player."""
from __future__ import annotations

import math
import collections
from pathlib import Path
from PIL import Image, ImageDraw


def number(value, fallback=0., low=-100000, high=100000):
    try:
        n = float(value)
        return min(high,max(low,n)) if math.isfinite(n) else fallback
    except (TypeError, ValueError, OverflowError):
        return fallback


def vec(t, name, default=(0.,0.)):
    v = t.get(name) or {}
    return tuple(number(v.get(key),d) for key,d in zip(("x","y"),default)) if isinstance(v,dict) else default


def compose(p, q):
    a,b,c,d,x,y = p
    u,v,r,s,j,k = q
    return (a*u+c*v, b*u+d*v, a*r+c*s, b*r+d*s, a*j+c*k+x, b*j+d*k+y)


def child_frame(t, pw, ph):
    lo = vec(t,"m_AnchorMin")
    hi = vec(t,"m_AnchorMax",lo)
    size = vec(t,"m_SizeDelta")
    vx,vy = vec(t,"m_Pivot",(.5,.5))
    dx,dy = vec(t,"m_AnchoredPosition",vec(t,"m_LocalPosition"))
    sx,sy = vec(t,"m_LocalScale",(1,1))
    w = max(0.,pw*(hi[0]-lo[0])+size[0])
    h = max(0.,ph*(hi[1]-lo[1])+size[1])
    px = pw*(lo[0]+(hi[0]-lo[0])*vx)+dx
    py = ph*(lo[1]+(hi[1]-lo[1])*vy)+dy
    rot = t.get("m_LocalRotation") or {}
    angle = 2*math.atan2(number(rot.get("z")),number(rot.get("w"),1)) if isinstance(rot,dict) else 0
    cos, sin = math.cos(angle), math.sin(angle)
    a,b,c,d = cos*sx,sin*sx,-sin*sy,cos*sy
    return w,h,(a,b,c,d,px-vx*w*a-vy*h*c,py-vx*w*b-vy*h*d)


def box(m,w,h,clip):
    if w <= 0 or h <= 0:
        return None
    a,b,c,d,x,y = m
    xs = x, x+a*w, x+c*h, x+a*w+c*h
    ys = y, y+b*w, y+d*h, y+b*w+d*h
    l,t,r,bt = clip
    l,t = max(l,round(min(xs))), max(t,round(min(ys)))
    r,bt = min(r,round(max(xs))), min(bt,round(max(ys)))
    return (l,t,r,bt) if r>l and bt>t else None


def canvas(node, rank, width, height):
    t = node["transform"]
    dw,dh = vec(t,"m_SizeDelta")
    lo,hi = vec(t,"m_AnchorMin"),vec(t,"m_AnchorMax")
    stretches = (hi[0]-lo[0] >= .99 and hi[1]-lo[1] >= .99)
    is_screen = (node["canvas"] or (stretches and (dw <= 0 or dh <= 0))
                 or (rank <= 1 and (min(dw,dh)<=0 or (max(dw,dh)>=720 and min(dw,dh)>=380))))
    if is_screen:
        scaler = node.get("scaler") or {}
        ref = vec(scaler,"m_ReferenceResolution",(dw,dh))
        if min(ref)>1 and (scaler.get("m_UiScaleMode")==1 or not scaler):
            scale1,scale2 = width/ref[0], height/ref[1]
            match = number(scaler.get("m_MatchWidthOrHeight"),.5,0,1)
            mode = scaler.get("m_ScreenMatchMode",0)
            scale = min(scale1,scale2) if mode==1 else max(scale1,scale2) if mode==2 else scale1**(1-match)*scale2**match
        else:
            scale = 1.
        return "screen", width/scale, height/scale, width, height
    w = dw if dw>0 else width
    h = dh if dh>0 else height
    k = min(width/w, height/h, 3.)
    return "panel",w,h,max(1,round(w*k)),max(1,round(h*k))


def prepare(tree, rank, width, height):
    scope,w,h,W,H = canvas(tree[0][1],rank,width,height)
    frames, layers, links, controls, outlines = [], [], {}, [], []
    for parent,node in tree:
        for ref in node["links"]:
            if len(links)<1000:
                links.setdefault(ref,None)
        for ref,*_ in node["graphics"]:
            if len(links)<1000:
                links.setdefault(ref,None)
        if parent == -1:
            m = (W/w,0,0,-H/h,0,H)
            active,alpha,blocked,clip = True,1.,False,(0,0,W,H)
        else:
            pw,ph,pm,active,alpha,blocked,clip = frames[parent]
            active = active and node["active"]
            if node["rect"]:
                w,h,local = child_frame(node["transform"],pw,ph)
            else:
                w,h,local = pw,ph,(1,0,0,1,0,0)
            m = compose(pm,local)
            if not all(math.isfinite(n) and abs(n) <= 1e9 for n in (w,h,*m)):
                active=False
                w,h,m = 0,0,(1,0,0,1,0,0)
        alpha *= number(node["alpha"],1,0,1)
        blocked = blocked or node["blocked"]
        area = box(m,w,h,clip)
        if node["clip"]:
            clip = area or (0,0,0,0)
        frames.append((w,h,m,active,alpha,blocked,clip))
        if not area or not active or alpha < .01:
            continue
        if len(outlines)<2000:
            outlines.append(area)
        if node["control"] and not blocked and len(controls)<300:
            x,y,r,bottom = area
            if r-x>1 and bottom-y>1:
                controls.append(dict(name=node["name"] or "UI",x=(x+r)/2,y=(y+bottom)/2,
                                     w=r-x,h=bottom-y,**node["control"]))
        for ref,tint,keep in node["graphics"]:
            tint = [number(c,1,0,1) for c in tint]
            tint[3] *= alpha
            if tint[3] >= .01:
                layers.append((ref,m,w,h,clip,tint,keep))
    return scope, W, H, layers, list(links), controls, outlines


def write_path(root, filename):
    target = root / filename
    parent = target.parent
    if parent.resolve().parent!=root or parent.resolve()!=parent:
        raise ValueError("Недопустимый каталог UI")
    parent.mkdir(exist_ok=True)
    if target.resolve()!=target:
        raise ValueError("Недопустимый путь к макету")
    return target


class Renderer:
    def __init__(self, root, images, context, counters):
        self.root, self.images, self.counters = Path(root).resolve(), images, counters
        self.width = int(number(context.get("width"),1600,1,4096))
        self.height = int(number(context.get("height"),900,1,4096))
        if self.width*self.height > 8294400:
            k = math.sqrt(8294400/(self.width*self.height))
            self.width, self.height = int(self.width*k),int(self.height*k)
            counters["уменьшено разрешение"] += 1
        self.cache = collections.OrderedDict()
        self.bytes = self.pixels = self.work = 0
        self.rejected = set()

    def full(self):
        return self.pixels >= 3000000000 or self.work >= 5000000000

    def load(self, ref):
        if ref in self.cache:
            self.cache.move_to_end(ref)
            return self.cache[ref]
        if ref not in self.images or ref in self.rejected:
            return None
        try:
            file = str(self.images[ref]["file"])
            if not file or file.startswith(("\\","/")) or ":" in file or ".." in file.replace("\\","/").split("/"):
                raise ValueError()
            path = (self.root/file).resolve()
            if not path.is_relative_to(self.root) or path.stat().st_size>64*1024*1024:
                raise ValueError()
            with Image.open(path,formats=("PNG","WEBP","JPEG")) as img:
                if img.width*img.height > 16777216:
                    raise ValueError()
                img.thumbnail((1800,1800),Image.Resampling.LANCZOS)
                picture=img.convert("RGBA")
            self.cache[ref]=picture
            self.bytes+=picture.width*picture.height*4
            while self.bytes>96*1024*1024 or len(self.cache)>220:
                _,old=self.cache.popitem(last=False)
                self.bytes-=old.width*old.height*4
            return picture
        except (ValueError,OSError,RuntimeError,Image.DecompressionBombError):
            self.rejected.add(ref)
            self.counters["непрочитанные изображения UI"]+=1
            return None

    def paint(self, canvas_image, ref, m, w, h, clip, tint, keep):
        im = self.load(ref)
        if im is None:
            return False
        if keep:
            ratio = min(w/im.width,h/im.height)
            aw,ah = ratio*im.width, ratio*im.height
            m = compose(m,(1,0,0,1,(w-aw)/2,(h-ah)/2))
            w,h = aw,ah
        region = box(m,w,h,clip)
        a,b,c,d,x,y = m
        det = a*d-b*c
        if not region or abs(det)<1e-10:
            return False
        l,t,r,bottom = region
        # Sampling only the visible rectangle bounds even malicious scale values.
        u,v = im.width/(w*det),im.height/(h*det)
        transform = (d*u,-c*u,((l-x)*d-(t-y)*c)*u,
                     b*v,-a*v,im.height+((l-x)*b-(t-y)*a)*v)
        if not all(math.isfinite(q) and abs(q)<1e10 for q in transform):
            return False
        size = r-l,bottom-t
        piece = im.transform(size,Image.Transform.AFFINE,transform,resample=Image.Resampling.BILINEAR)
        if min(tint)<.999:
            piece=piece.point([round(i*factor) for factor in tint for i in range(256)])
        canvas_image.alpha_composite(piece,(l,t))
        self.work+=size[0]*size[1]
        return True

    def contact_sheet(self, refs):
        picks = []
        for ref in sorted(refs,key=lambda k:-number(self.images.get(k,{}).get("w"))):
            if len(picks)>=12:
                break
            im = self.load(ref)
            if im is not None and im.getbbox():
                picks.append(im)
        if not picks:
            return None
        cols=min(4,len(picks))
        sheet=Image.new("RGBA",(cols*148,math.ceil(len(picks)/cols)*148))
        for j,im in enumerate(picks):
            im=im.copy()
            im.thumbnail((140,140),Image.Resampling.LANCZOS)
            sheet.alpha_composite(im,(j%cols*148+74-im.width//2,j//cols*148+74-im.height//2))
        return sheet

    def make(self, sid, name, path, tree, rank):
        if not tree:
            return None
        scope,W,H,layers,refs,controls,outlines = prepare(tree,rank,self.width,self.height)
        im = Image.new("RGBA",(W,H))
        count,start = 0,self.work
        for index,layer in enumerate(layers):
            if index >= 1400 or self.work-start > 120000000:
                self.counters["превышен лимит слоёв макета"]+=1
                break
            count += int(self.paint(im,*layer))
        mode = "Макет"
        if not count or not im.getbbox():
            sheet = self.contact_sheet(refs) if refs and not controls else None
            if sheet:
                # A contact sheet cannot support screen coordinates.
                mode,scope,im,controls = "Детали","panel",sheet,[]
            else:
                mode = "Схема"
                if not controls and len(outlines)<=1:
                    self.counters["пустые макеты"]+=1
                    return None
                draw=ImageDraw.Draw(im)
                for x,y,r,b in outlines:
                    draw.rectangle((x,y,r-1,b-1),outline=(130,185,173,110),width=1)
                for c in controls:
                    x,y=round(c["x"]-c["w"]/2),round(c["y"]-c["h"]/2)
                    color=(173,226,137,255) if c["confidence"]=="component" else (249,184,99,225)
                    draw.rectangle((x,y,x+c["w"]-1,y+c["h"]-1),outline=color,width=2)
        fn,thumb = f"Интерфейс/{sid}.png", ""
        im.save(write_path(self.root,fn),format="PNG",compress_level=2)
        W,H=im.size
        self.pixels+=W*H
        if W>340 or H>240:
            thumb=f"Миниатюры/ui_{sid}.png"
            im.thumbnail((340,240),Image.Resampling.LANCZOS)
            im.save(write_path(self.root,thumb),format="PNG",compress_level=2)
        controls.sort(key=lambda c:(c["confidence"]!="component",c["y"],c["x"]))
        return dict(id=sid,name=name,type="UI",path=path,file=fn,thumb=thumb,w=W,h=H,mode=mode,
                    nodes=len(tree),layers=count,parts=refs,controls=controls,scope=scope,
                    note="Статическая реконструкция Unity. Центры видимой части элементов указаны в пикселях от левого верхнего угла PNG. Скрипты, анимация и динамическая вёрстка могут менять расположение.")
