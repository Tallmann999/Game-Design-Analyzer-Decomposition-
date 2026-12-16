"""UnityPy. Индексация текстур и разрешение связанных SpriteAtlas по CAB."""
from __future__ import annotations

import gc
import json
import ntpath
import re
import struct
import warnings
from collections import Counter, defaultdict
from pathlib import Path

from artwork import Exhausted, MiB, clean, dimensions, inside
import UnityPy
from PIL import Image
from UnityPy.export.Texture2DConverter import parse_image_data
from UnityPy.streams import EndianBinaryReader

VISUAL = ("Texture2D","Sprite","SpriteAtlas","Cubemap")
MAX_CONTAINER = 256*MiB
MAX_GROUP = 384*MiB
MAX_LINKS = 96
MAX_STREAM = 16*1024*MiB
MAX_ATLAS_CACHE = 128*MiB


class AtlasCell:
    """UnityPy ищет запись линейно. После lookup по GUID передаём ровно её."""
    __slots__=("m_RenderDataMap",)
    def __init__(self,key,data):
        self.m_RenderDataMap=((key,data),)

    def deref_parse_as_object(self):
        return self


def atlas_key(key):
    try:
        hash(key)
        return key
    except TypeError:
        return repr(key)


def key(name):
    return ntpath.basename(name).lower()


def guard(data):
    # Ограничиваем расчётный объём распакованных блоков перед вызовом UnityPy.
    if not data.startswith(b"UnityFS\0"):
        if data.startswith(b"PK\x03\x04"):
            raise ValueError("ZIP вместо контейнера Unity")
        return len(data)
    version=struct.unpack_from(">I",data,8)[0]
    off=data.index(b"\0",12,512)+1
    version_text=data[off:data.index(b"\0",off,512)].decode("ascii","replace")
    off+=len(version_text)+1
    _,compressed,unpacked,flags=struct.unpack_from(">QIII",data,off)
    off+=20
    if not 0<compressed<=len(data) or not 1<=unpacked<=16*MiB:
        raise ValueError("Некорректный объём метаданных Unity")
    if version>=7 or re.match(r"2019\.4\.(?:1[5-9]|[2-9][0-9])",version_text):
        off=(off+15)&~15
    if flags&128:
        off=len(data)-compressed
    table=data[off:off+compressed]
    if flags&63 in (2,3):
        import lz4.block
        table=lz4.block.decompress(table,uncompressed_size=unpacked)
    elif flags&63:
        if flags&63!=1:
            raise ValueError("Неизвестный метод сжатия Unity")
        # LZMA с собственной таблицей декодирует UnityPy.
        return len(data)
    n=struct.unpack_from(">I",table,16)[0]
    if not 0<n<=100_000 or 24+n*10>len(table):
        raise ValueError("Повреждённая таблица блоков Unity")
    nodes=struct.unpack_from(">I",table,20+n*10)[0]
    if nodes>50_000:
        raise ValueError("Слишком много объектов в таблице файлов Unity")
    size=sum(struct.unpack_from(">I", table,20+j*10)[0] for j in range(n))
    if size>MAX_CONTAINER:
        raise ValueError("Контейнер Unity в распакованном виде больше 256 МиБ")
    return max(size,len(data))


def cubemap(t):
    raw=t.get_image_data()
    if t.m_ImageCount!=6 or len(raw)%6:
        raise ValueError("Некорректное число граней Cubemap")
    w,h=t.m_Width,t.m_Height
    dimensions(w*3,h*2)
    result=Image.new("RGBA",(w*3,h*2))
    block=len(raw)//6
    for k in range(6):
        tile=parse_image_data(raw[k*block:(k+1)*block],w,h,t.m_TextureFormat,
                              t.object_reader.version,t.object_reader.platform,t.m_PlatformBlob)
        result.paste(tile, ((k%3)*w,(k//3)*h))
    return result


def read_index(root,count):
    paths=defaultdict(dict)
    counts=Counter()
    objects=inside(root,"objects.jsonl")
    if objects.is_file():
        with objects.open(encoding="utf-8") as f:
            for line in f:
                if len(line)>64*1024:
                    continue
                if not line.startswith(('["Sprite"','["Texture2D"','["Cubemap"','["SpriteAtlas"')) and not any(k in line[:38] for k in VISUAL):
                    continue
                try:
                    kind,name,path,i,oid,*rest=json.loads(line)
                    if kind not in VISUAL or not isinstance(i,int) or not 0<=i<count:
                        continue
                    if sum(counts.values())>=200_000:
                        break
                    paths[i][int(oid)] = (kind,clean(name,300),clean(path))
                    counts[kind]+=1
                except (TypeError,ValueError):
                    continue
    return paths,counts


class Group:
    """Группа зависимостей живёт только на время одного контейнера спрайтов."""
    def __init__(self, source):
        self.src=source
        self.env=UnityPy.Environment(path=str(source.raw))
        self.load_bytes=self.env.load_file
        # Не разрешаем загрузку файлов ОС по ссылкам, полученным из ресурсов.
        self.env.load_file=self.sidecar
        self.env.find_file=self.resolve
        self.loaded=set()
        self.owners={}
        self.used=0
        self.atlases={}

    def sidecar(self, name, *args, **kwargs):
        if not isinstance(name,str):
            return None
        cab=self.env.get_cab(name)
        if cab is not None:
            return cab
        data=self.src.cat.sidecars.get(key(name))
        if data:
            self.reserve(len(data))
            reader=EndianBinaryReader(data)
            self.env.register_cab(name,reader)
            return reader
        return None

    def reserve(self, size):
        self.used+=size
        self.src.remaining-=size
        if self.src.remaining<0:
            raise Exhausted("Лимит чтения Unity вместе с зависимостями 16 ГиБ")
        if self.used>MAX_GROUP:
            raise ValueError("Зависимости одного контейнера превысили 384 МиБ")

    def load(self, i):
        if i in self.loaded:
            return
        if len(self.loaded)>=MAX_LINKS:
            raise ValueError("Превышено число связанных контейнеров")
        self.loaded.add(i)
        path,fn,*_=self.src.meta[i]
        if not isinstance(fn,str) or not re.fullmatch(r"[a-zA-Z0-9_.-]+",fn):
            raise ValueError("Некорректное имя контейнера")
        file=inside(self.src.raw,fn)
        if not 0<file.stat().st_size<=MAX_CONTAINER:
            raise ValueError("Контейнер пуст или больше 256 МиБ")
        data=file.read_bytes()
        self.reserve(guard(data))
        name=f"{i}.bundle" if data.startswith((b"UnityFS\0",b"UnityRaw\0",b"UnityWeb\0")) else (key(path) or fn)
        self.load_bytes(data,name=name)
        for sf in self.env.assets:
            if id(sf) in self.owners:
                continue
            self.owners[id(sf)]=i
            self.src.by_cab[key(sf.name)].add(i)

    def resolve(self,name,*args,**kwargs):
        partner=self.env.get_cab(name)
        if partner is not None:
            return partner
        owners=self.src.by_cab.get(key(name),set())
        if len(owners)==1:
            self.load(next(iter(owners)))
        return self.env.get_cab(name)

    def texture(self, ptr):
        obj=ptr.deref()
        owner=self.owners.get(id(obj.assets_file))
        uid=f"{owner}_{obj.path_id}"
        if uid not in self.src.cat.rows:
            raise ValueError(f"Недоступна связанная текстура {uid}")
        return uid

    def sprite(self, obj,uid,path):
        sprite=obj.read()
        sf=obj.assets_file
        data=sprite.m_RD
        atlas=(sprite.m_AtlasTags or [""])[0]
        ptr=sprite.m_SpriteAtlas
        if ptr:
            target=ptr.deref()
        else:
            target=next((x for x in sf.objects.values() if x.type.name=="SpriteAtlas" and x.peek_name()==atlas),None) if atlas else None
        if target:
            token=(id(target.assets_file),target.path_id)
            if token not in self.atlases:
                ref=target.read()
                entries={}
                for k,v in ref.m_RenderDataMap:
                    entries.setdefault(atlas_key(k),v)
                self.atlases[token]=(ref.m_Name,entries)
            atlas,entries=self.atlases[token]
            data=entries.get(atlas_key(sprite.m_RenderDataKey))
            if data is None:
                raise ValueError("Отсутствует запись в SpriteAtlas")
            sprite.m_SpriteAtlas=AtlasCell(sprite.m_RenderDataKey,data)
        rect=data.textureRect
        dimensions(rect.width,rect.height)
        original=self.texture(data.texture)
        if data.alphaTexture:
            self.texture(data.alphaTexture)
        # При чередовании спрайтов на разных листах по возможности оставляем
        # все листы в памяти. Резервируем четыре байта на каждый пиксель.
        cache=sf._cache
        cache_id=(data.texture.path_id,data.alphaTexture.path_id) if data.alphaTexture else data.texture.path_id
        if cache_id in cache:
            cache[cache_id]=cache.pop(cache_id)
        else:
            row=self.src.cat.rows[original]
            size=row["w"]*row["h"]*4
            buffers=[(k,v.width*v.height*4) for k,v in cache.items() if isinstance(v,Image.Image)]
            size+=sum(n for _,n in buffers)
            for k,n in buffers:
                if size<=MAX_ATLAS_CACHE:
                    break
                cache.pop(k)
                size-=n
        self.src.cat.save(sprite.image,uid,"Sprite",sprite.m_Name,
                          path or self.src.cat.rows[original]["path"],atlas=clean(atlas,300),texture=original)


class Reader:
    def __init__(self,cat,meta,summary):
        self.cat,self.meta,self.summary=cat,meta,summary
        self.raw=inside(cat.out,"raw")
        self.remaining=MAX_STREAM
        self.paths,self.known=read_index(cat.out,len(meta))
        self.by_cab=defaultdict(set)
        self.sprites=set()
        self.found=Counter()

    def container(self,i,second=False):
        group=Group(self)
        group.load(i)
        for sf in group.env.assets:
            for o in sf.objects.values():
                kind=o.type.name
                if kind not in VISUAL:
                    continue
                if not second:
                    self.found[kind]+=1
                    if kind=="Sprite":
                        self.sprites.add(i)
                if (kind=="Sprite")!=second or kind=="SpriteAtlas":
                    continue
                uid=f"{i}_{o.path_id}"
                _,name,path=self.paths.get(i,{}).get(o.path_id,("","",""))
                try:
                    if second:
                        group.sprite(o,uid,path)
                        continue
                    t=o.read()
                    name=t.m_Name
                    if not t.image_data and not (t.m_StreamData and t.m_StreamData.size):
                        raise ValueError("Нет записанных пикселей")
                    dimensions(t.m_Width,t.m_Height)
                    if t.m_StreamData and t.m_StreamData.size>MAX_CONTAINER:
                        raise ValueError("Слишком большой поток данных текстуры")
                    im=cubemap(t) if kind=="Cubemap" else t.image
                    self.cat.save(im,uid,kind,name,path,format=int(t.m_TextureFormat))
                except Exhausted:
                    raise
                except Exception as exc:
                    self.cat.issue(kind,uid+" "+clean(name,160),exc)
            sf._cache.clear()

    def scan(self,ids,second=False):
        for j,i in enumerate(ids,1):
            try:
                self.container(i,second)
            except Exhausted:
                raise
            except Exception as exc:
                self.cat.issue("Unity",f"Контейнер {i}",exc)
            if j%30==0:
                gc.collect()
            if j%250==0:
                print(j,"/",len(ids),"графика",len(self.cat.rows),flush=True)
        gc.collect()

    def run(self):
        # Старый индекс содержал только именованные записи и мог пропускать Cubemap.
        self.scan(sorted(self.paths))
        types=self.summary.get("types")
        if not isinstance(types,dict) or any(self.found[k]<types.get(k,0) for k in VISUAL):
            self.scan([i for i in range(len(self.meta)) if i not in self.paths])
        self.scan(sorted(self.sprites),second=True)
        previous=inside(self.cat.out,"preview")
        if previous.is_dir():
            for i,rec in self.paths.items():
                for oid,(kind,name,path) in rec.items():
                    if kind!="Texture2D":
                        continue
                    uid=f"{i}_{oid}"
                    if uid in self.cat.rows:
                        continue
                    try:
                        file=inside(previous,uid+".png")
                        if not file.is_file() or file.stat().st_size>MiB:
                            continue
                        with Image.open(file,formats=("PNG",)) as im:
                            dimensions(*im.size)
                            self.cat.save(im,uid,kind,name,path,previewOnly=True)
                    except Exhausted:
                        raise
                    except Exception as exc:
                        self.cat.issue("Миниатюры",uid,exc)


def extract(cat,meta):
    summary=inside(cat.out,"summary.json")
    data=json.loads(summary.read_text(encoding="utf-8")) if summary.is_file() else {}
    old=UnityPy.config.FALLBACK_UNITY_VERSION
    try:
        version=data.get("engine")
        if version:
            UnityPy.config.FALLBACK_UNITY_VERSION=version
        with warnings.catch_warnings():
            from UnityPy.exceptions import UnityVersionFallbackWarning
            warnings.simplefilter("ignore",UnityVersionFallbackWarning)
            Reader(cat,meta,data).run()
    finally:
        UnityPy.config.FALLBACK_UNITY_VERSION=old
