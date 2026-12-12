"""Схемы тайлов Tiled и сохранённые растровые карты без запуска игры."""
from __future__ import annotations

import base64
import hashlib
import io
import json
import ntpath
import re
import struct
import sys
import zlib
from array import array
from collections import Counter
from pathlib import Path

TOOLS=Path(__file__).resolve().parent
if str(TOOLS/"deps") not in sys.path:
    sys.path.insert(0,str(TOOLS/"deps"))
from PIL import Image,ImageDraw

MiB=1024**2
MAX_AREA=1_048_576
MAX_CELLS=4_194_304
PALETTE=("729f82","e5b878","68b7c8","be8661","aac46e","998cd1","e29184",
         "567997","87beac","ce8eaa","cccaa1","55948f","e9d79a","86a9d8","b19668")
RGB=[bytes.fromhex(color) for color in ("17312f",)+PALETTE]
RISK=re.compile(r"normal|roughness|_rough\b|smoothness|specular|metallic|metalness|"
                r"occlusion|albedo|emissi|displace|height|light_?map|bump|cube_?map|"
                r"mip_?map|shadow|distortion|reflection|gloss|diffuse|gradient|uv_?map|"
                r"mask|alpha|splat|terrain|atlas|radar|icon|marker|pointer|button|"
                r"symbol|font|reward|compass|(?:^|_)bg(?:_|$)|background|overlay|frame|sprite_?sheet|"
                r"texture_?sheet|_parts|paper_?texture|_chip|base_?color|offer|shop|chest|"
                r"карта_нормал|маск|знач[оа]к|кнопк|иконк|маркер|подложк",re.I)
STRONG=re.compile(r"mini_?map|world_?map|over_?world_?map|global_?map|"
                  r"(?:dungeon|floor|region|area|level|zone|city|island|camp|game|location)_?map|"
                  r"map_(?:dungeon|floor|region|area|level|zone|city|island|camp|location)|"
                  r"(?:floor|level|building)_?(?:plan|layout)|(?:миникарт|мини_карт|план_этажа)",re.I)
WEAK=re.compile(r"(?:^|_)(?:map[s]?|overview|blueprint|карта|карты|план)(?:_|[0-9]|$)",re.I)


def _safe(root,relative):
    p=root/relative
    if not p.resolve().is_relative_to(root.resolve()) or p.is_symlink():
        raise ValueError("Недопустимый путь к файлу")
    return p


def _decode(data,encoding,compression,n):
    if isinstance(data,list):
        if len(data)!=n or any(type(v) is not int or v<0 or v>0xffffffff for v in data):
            raise ValueError("Длина массива или значения тайлов не соответствуют размерам слоя")
        return data
    if not isinstance(data,str):
        raise ValueError("Нет данных тайлов")
    if encoding=="csv":
        return _decode([int(s) for s in data.strip().rstrip(",").split(",")],"","",n)
    if encoding!="base64":
        raise ValueError("Неизвестная кодировка Tiled")
    raw=base64.b64decode("".join(data.split()),validate=True)
    if compression:
        if compression not in ("gzip","zlib"):
            raise ValueError("Сжатие Tiled не поддерживается")
        inflater=zlib.decompressobj(31 if compression=="gzip" else 15)
        raw=inflater.decompress(raw,n*4+1)
        if not inflater.eof or inflater.unconsumed_tail or inflater.unused_data:
            raise ValueError("Неполный поток Tiled или превышение лимита")
    if len(raw)!=n*4:
        raise ValueError("Длина бинарного слоя не соответствует сетке")
    ids=array("I")
    ids.frombytes(raw)
    if sys.byteorder!="little":
        ids.byteswap()
    return ids


def _layers(items,ox=0,oy=0,depth=0):
    if depth>16:
        raise ValueError("Слишком много вложенных групп")
    for layer in items:
        if not isinstance(layer,dict) or not layer.get("visible",True) or not layer.get("opacity",1):
            continue
        x=ox+int(layer.get("x",0))
        y=oy+int(layer.get("y",0))
        if layer.get("type")=="group":
            yield from _layers(layer.get("layers",[]),x,y,depth+1)
        elif layer.get("type")=="tilelayer":
            yield layer,x,y


def _grid(doc,cap):
    """Верхний ненулевой GID каждой ячейки. Другие слои не считаем коллизиями."""
    w,h=int(doc.get("width",0)),int(doc.get("height",0))
    blocks=[]
    layers=total=0
    for layer,x,y in _layers(doc["layers"]):
        layers+=1
        if layers>512:
            raise ValueError("Больше 512 слоёв")
        for chunk in layer.get("chunks",[layer]):
            cw=int(chunk.get("width",w))
            ch=int(chunk.get("height",h))
            cx=x+(int(chunk.get("x",0)) if chunk is not layer else 0)
            cy=y+(int(chunk.get("y",0)) if chunk is not layer else 0)
            total+=cw*ch
            if cw<=0 or ch<=0 or total>MAX_CELLS or len(blocks)>=16384:
                raise ValueError("Лимит объёма или некорректный размер слоя")
            blocks.append((cx,cy,cw,ch,chunk.get("data"),layer.get("encoding"),layer.get("compression")))
    if not blocks:
        return None
    if doc.get("infinite") or w<=0 or h<=0:
        xmin=min(b[0] for b in blocks)
        ymin=min(b[1] for b in blocks)
        w=max(b[0]+b[2] for b in blocks)-xmin
        h=max(b[1]+b[3] for b in blocks)-ymin
    else:
        xmin=ymin=0
    if w*h>MAX_AREA or max(w,h)>8192:
        raise ValueError("Карта больше 1 048 576 клеток или 8192 по одной стороне")
    top=array("I",[0])*(w*h)
    for cx,cy,cw,ch,data,encoding,compression in blocks:
        ids=_decode(data,encoding,compression,cw*ch)
        cx-=xmin
        cy-=ymin
        for j in range(max(0,-cy),min(ch,h-cy)):
            for i in range(max(0,-cx),min(cw,w-cx)):
                # Четыре старших бита Tiled задают отражения и вращения.
                gid=ids[j*cw+i]&0x0fffffff
                if gid:
                    top[(j+cy)*w+i+cx]=gid
    occupied=sum(1 for gid in top if gid)
    unique=len(set(top)-{0})
    colors=bytearray(w*h*3)
    for idx,gid in enumerate(top):
        colors[idx*3:idx*3+3]=RGB[1+(gid-1)%len(PALETTE) if gid else 0]
    original=Image.frombytes("RGB",(w,h),bytes(colors))
    factor=min(96,max(1,cap//max(w,h)))
    size=(w*factor,h*factor) if max(w,h)<=cap else (max(1,round(w*cap/max(w,h))),max(1,round(h*cap/max(w,h))))
    picture=original.resize(size,Image.Resampling.NEAREST)
    if factor>=7:
        draw=ImageDraw.Draw(picture)
        for i in range(0,size[0],factor):
            draw.line((i,0,i,size[1]),fill="#294441",width=1)
        for j in range(0,size[1],factor):
            draw.line((0,j,size[0],j),fill="#294441",width=1)
        draw.rectangle((0,0,size[0]-1,size[1]-1),outline="#294441",width=1)
    note=(f"Сетка {w} × {h}. Видимых слоёв тайлов — {layers}. "
          f"Заполнено {occupied} из {w*h} клеток ({occupied*100/(w*h):.1f} %). "
          f"Разных видимых тайлов — {unique}. "
          "Цвет обозначает верхний тайл, тёмный фон — пустые клетки. "
          "Схема показывает индексы сетки без объектов, пиксельных смещений и проверки проходимости.")
    if unique>len(PALETTE):
        note+=" Цвета повторяются."
    if doc.get("orientation","orthogonal")!="orthogonal":
        note+=" Проекция исходной карты заменена прямоугольной сеткой."
    return picture,note


def _words(text):
    raw=re.sub(r"([a-z])([A-Z])",r"\1_\2",str(text))
    return re.sub(r"[^a-zA-Z0-9а-яА-ЯёЁ]+","_",raw).strip("_").lower()


def _score(row):
    if row.get("previewOnly") or row.get("type")=="Cubemap":
        return 0
    w,h=row.get("w",0),row.get("h",0)
    if not isinstance(w,int) or not isinstance(h,int) or min(w,h)<128 or max(w,h)>4*min(w,h):
        return 0
    name=_words(Path(ntpath.basename(row.get("name") or "")).stem)
    path=row.get("path") or ""
    basename=_words(Path(ntpath.basename(path)).stem)
    titles=name+"_"+basename
    if RISK.search(titles) or re.search(r"(?:^|[\\/])(?:materials?|mats|models?|shaders?|store[^\\/]*|icons?)[\\/]",path,re.I):
        return 0
    if (row.get("type")=="Texture2D" and not path and re.search(r"global_?map",name)
            and not re.fullmatch(r"(?:(?:image|ui)_)?global_?map(?:_\d+)?",name)):
        return 0
    if STRONG.search(titles):
        priority=4
    elif WEAK.search(titles) and max(w,h)>=256:
        priority=2
    elif re.search(r"(?:^|[\\/])(?:mini_?maps?|maps?|карты)[\\/]",path,re.I) and min(w,h)>=256:
        priority=1
    else:
        return 0
    return priority*10_000_000+min(w*h,9_999_999)


def build(out:Path, context:dict, images:list):
    out=Path(out).resolve()
    cap=min(2048,max(256,int(context.get("map_size",1200))))
    limit=min(100,max(0,int(context.get("max_levels",24))))
    plans=[]
    if not limit:
        return plans
    folder=_safe(out,"Планы зон")
    folder.mkdir(exist_ok=True,parents=True)
    problems=Counter()
    used=0
    index=_safe(out,"files.json")
    files=[]
    if index.is_file() and index.stat().st_size<=64*MiB:
        try:
            files=json.loads(index.read_text(encoding="utf-8"))
        except (ValueError,OSError):
            problems["индекс файлов"]+=1
    for item in files:
        if len(plans)>=limit:
            break
        if not isinstance(item,list) or len(item)<3:
            continue
        name,_,rel=item[:3]
        if not isinstance(name,str) or not name.lower().endswith((".tmj",".json")):
            continue
        if not isinstance(rel,str) or not re.fullmatch(r"text/file_[0-9]+\.txt",rel):
            continue
        try:
            file=_safe(out,rel)
            size=file.stat().st_size
            if size>24*MiB or used+size>256*MiB:
                problems["лимит JSON"]+=1
                continue
            used+=size
            raw=file.read_text(encoding="utf-8-sig")
            if '"tilelayer"' not in raw or '"layers"' not in raw:
                continue
            doc=json.loads(raw)
            if not isinstance(doc,dict) or not isinstance(doc.get("layers"),list):
                continue
            result=_grid(doc,cap)
            if not result:
                continue
            pic,note=result
            filename=f"grid_{len(plans)+1:03d}.png"
            _safe(folder,filename).write_bytes(_png(pic))
            plans.append(dict(name=Path(ntpath.basename(name)).stem[:180],file="Планы зон/"+filename,
                              w=pic.width,h=pic.height,method="Схема сетки Tiled",source=name[:1024],note=note))
        except Exception:
            problems["данные Tiled"]+=1
    # Приоритет у схем из исходных клеток. Остальные места занимают
    # изображения с явными признаками карты в имени или исходном каталоге.
    seen=set()
    number=used=0
    for score,i in sorted((-_score(row),i) for i,row in enumerate(images) if isinstance(row,dict)):
        if len(plans)>=limit or not score:
            break
        row=images[i]
        try:
            rel=row["file"]
            if not isinstance(rel,str) or not rel.lower().endswith(".png"):
                continue
            path=_safe(_safe(out,"Ресурсы"),rel)
            size=path.stat().st_size
            if size>64*MiB or used+size>384*MiB:
                problems["лимит PNG"]+=1
                continue
            used+=size
            data=path.read_bytes()
            digest=hashlib.sha256(data).digest()
            if digest in seen:
                continue
            with Image.open(io.BytesIO(data),formats=("PNG",)) as im:
                w,h=im.size
                if w*h>32_000_000 or min(w,h)<128 or max(w,h)>4*min(w,h):
                    continue
                if "A" in im.getbands() and not im.getchannel("A").getbbox():
                    continue
                im.load()
            seen.add(digest)
            number+=1
            filename=f"map_{number:03d}.png"
            _safe(folder,filename).write_bytes(data)
            plans.append(dict(name=str(row.get("name") or row["id"])[:180],file="Планы зон/"+filename,
                              w=w,h=h,method="Возможная карта из графики",
                              source=str(row.get("path") or row.get("id") or rel)[:1024],
                              note="Кандидат по названию или пути файла. Это может быть фон, часть карты или иллюстрация. Масштаб, геометрия зоны и доступность проходов не подтверждены."))
        except Exception:
            problems["чтение PNG"]+=1
    if problems:
        context.setdefault("issues",[]).append("Карты. Пропуски — "+", ".join(f"{k} ({v})" for k,v in problems.items())+".")
    return plans


def _png(image):
    data=io.BytesIO()
    image.save(data,format="PNG",compress_level=2)
    return data.getvalue()
