"""Offline top-down plans from Unity scene data. Entry point: build(out, context).

All geometry remains in RAM. The only files written are numbered PNGs below
«Планы зон». Limits in context: max_levels, level_seconds, map_size.
"""
from __future__ import annotations
from collections import Counter, defaultdict, OrderedDict
from pathlib import Path
import gc, json, re, sys, time, warnings

HERE=Path(__file__).resolve().parent
for root in (HERE,HERE/'deps'):
    if str(root) not in sys.path:sys.path.insert(0,str(root))
MB=1024**2
ZONE=re.compile(r'^(?:(?:prefab|pf|env|scn|geo)[-_ .]+)?(?:locations?|zones?|levels?|scenes?|rooms?|regions?|islands?|village|arena|city|world|area|environment|battlefield|terrain|cityblock|dungeon|map|stage|town|sector|district|landscape|castle|settlement|camp|forest|valley|hub|interior|локация|уровень|местность|город|база|карта|лес|замок|зона|关卡|场景|地图)(?:$|[_ .:/\d-]|(?<=[a-z])(?-i:[A-Z]))',re.I)
PATH_ZONE=re.compile(r'/(?:maps|levels|locations|worlds|scenes|dungeons|zones|окружение|локации|карты)/',re.I)
NOT_ROOT=re.compile(r'^(?:location|zone|level|world|area|map|scene)[ _.-]?(?:object|prop|item|marker|icon|button|widget|trigger|icon|controller|screen|hud|manager|loader|settings?|select|bounds?|reward|effect|poi)',re.I)
UTILITY=re.compile(r'wave(?:s|map)|distort|_mask(?:$|[_.])|(?:^|[_ .-])(?:noise\d*|roughness|normal|specular|flowmap|metallic|particle|depth|splat|occlusion)(?:$|[_. -])|default.particle|_nrm\b',re.I)
def _zone(name):
    return bool(ZONE.search(name) and not NOT_ROOT.search(name) and
                not re.search(r'door|marker|chest|pointer|fixture|switch|ladder|shortcut|barricade|furniture|collider|fence|pickup|prop[._-]',name,re.I))

MINI=re.compile(r'mini[ _-]?map|map[ _-]?(?:floor|walls?|ground|terrain)|floor[ _-]?plan|мини.?карт|план.этаж',re.I)
MINI_SKIP=re.compile(r'icon|cursor|pointer|arrow|blip|player|us[a-z]*item|marker|pickup|effect|loot|container|objectplacement|_glow|(?:^|_)ui_',re.I)
STATIC=re.compile(r'chunk[_ -]?ground|(?:combined|baked|static|merged)[ _-]*(?:mesh|ground|geometry|floor|walls?|room|environment)|(?:ground|terrain|level|world|map)[ _-]*(?:chunk|combined|static|baked)',re.I)
PART=re.compile(r'floor|wall|ground|terrain|building|road|stairs|corridor|room|gate|bridge|landscape|street|пол\b|стена|дорога|здание',re.I)
SKIP=re.compile(r'collid|collision|trigger|lightmap|ceiling|shadow|navmesh|occlusion|blocker|(?:^|[ /_.-])(?:roofs?|skybox|particle|fx|volume|fog|mask|cloud|reflection|invisible|waterplane|крыша|потолок)(?:$|[ /_.\d-])',re.I)

def _json(path,limit):
    if path.stat().st_size>limit:raise ValueError('Превышен размер индекса')
    with path.open(encoding='utf-8-sig') as f:return json.load(f)

def _label(name):
    return str(name).replace('\\','/').rsplit('/',1)[-1].lower()

def _safe(root,part):
    root=root.resolve()
    target=(root/part).resolve()
    if not target.is_relative_to(root):raise ValueError('Путь вне каталога разбора')
    return target

def _limit(context,key,default,maximum):
    try:return max(0,min(maximum,int(context.get(key,default))))
    except (ValueError,TypeError):return default

class _Budget(Exception):pass

class _Study:
    def __init__(self,out,context,stats):
        self.out=out
        self.end=time.monotonic()+_limit(context,'level_seconds',200,400)
        self.limit=_limit(context,'max_levels',24,100)
        self.res=max(320,_limit(context,'map_size',1600,2000))
        self.stats=stats;self.plans=[]
        self.containers=_json(out/'containers.json',24*MB)
        self.folder=_safe(out,'Планы зон')
        self.ids=defaultdict(list)
        self.cabs={};self.envs=OrderedDict();self.geom=OrderedDict()
        self.texfiles={};self.materials={};self.fails=set();self.utility=set()
        self.geom_bytes=0;self.loads=0;self.bytes_read=0;self.bytes_written=0
        self.candidates=defaultdict(Counter)
        self.events=Counter()

    def check(self):
        if len(self.plans)>=self.limit:raise _Budget('Достигнут лимит планов')
        if time.monotonic()>self.end:raise _Budget('Достигнут лимит времени')
        if self.bytes_written>95*MB:raise _Budget('Достигнут лимит изображений')

    def index(self):
        path=self.out/'objects.jsonl'
        if path.is_file():
            with path.open('rb') as f:
                for j,line in enumerate(f):
                    if j%1024==0:self.check()
                    if j>=1400000 or len(self.ids)>240000 or len(line)>MB:
                        self.events['Лимит записей индекса']+=1;break
                    if line[:2]==b'["' and not line.startswith((b'["Mesh"',b'["Material"',b'["Texture2D"',b'["GameObject"')):continue
                    try:
                        k,n,p,i,id,*_=json.loads(line)
                        i=int(i);pid=int(id)
                        if not 0<=i<len(self.containers):continue
                        if k in ('Mesh','Material','Texture2D'):
                            idx=self.ids[k,pid]
                            if len(idx)<20 and i not in idx:idx.append(i)
                        if k=='Mesh':
                            c=self.candidates[i]
                            c['mesh']+=1
                            c['mini']+=bool(MINI.search(n) and not MINI_SKIP.search(n))
                            c['part']+=bool(PART.search(n));c['static']+=bool(STATIC.search(n))
                        elif k=='GameObject':
                            c=self.candidates[i];c['objects']+=1
                            if p.lower().endswith(('.prefab','.unity')):
                                c['prefabs']+=1
                                if _zone(n):c['roots']+=1
                                elif PATH_ZONE.search(p):c['potential']+=1
                    except (ValueError,TypeError,AttributeError):continue
        for i,row in enumerate(self.containers):
            if not isinstance(row,list) or len(row)<2:continue
            base=_label(row[0])
            if re.fullmatch(r'level\d+|.+\.unity',base):
                self.candidates[i]['scene']+=1
            if len(self.containers)<=24:self.candidates[i]['small']+=1
        images=self.out/'Ресурсы/images.json'
        if images.is_file():
            try:
                for im in _json(images,42*MB):
                    if im.get('type')=='Texture2D':
                        self.texfiles[im['id']]=im.get('file') or im.get('thumb')
                        if UTILITY.search(im.get('name') or ''):self.utility.add(im['id'])
            except Exception:self.events['Нет индекса текстур']+=1

    def env(self,i):
        if i in self.envs:
            self.envs.move_to_end(i);return self.envs[i]
        if i in self.fails:return None
        self.check()
        if self.loads>=950 or self.bytes_read>600*MB:raise _Budget('Лимит чтения Unity')
        self.loads+=1
        try:
            row=self.containers[i]
            p=_safe(self.out,Path('raw')/row[1])
            size=p.stat().st_size
            if not 0<size<=40*MB or not p.is_relative_to((self.out/'raw').resolve()):
                raise ValueError('Недопустимый размер файла')
            self.bytes_read+=size
            env=UnityPy.load(p.read_bytes(),path=str(self.out/'empty'))
            env.find_file=lambda *a,**kw:None
            if not env.assets or sum(len(a.objects) for a in env.assets)>170000:raise ValueError('Превышен лимит объектов')
            for af in env.assets:self.cabs[_label(af.name)]=i
            if len(env.assets)==1:self.cabs[_label(row[0])]=i
            self.envs[i]=env
            while len(self.envs)>6 or (len(self.envs)>1 and sum(sum(len(a.objects) for a in e.assets) for e in self.envs.values())>75000):
                self.envs.popitem(last=False)
            if self.loads%10==0:gc.collect()
            return env
        except Exception:
            self.fails.add(i);self.events['Пропущенные контейнеры']+=1
            return None

    def ptr(self,af,i,p):
        if p is None or not p.m_PathID:return None
        f=int(p.m_FileID)
        if f==0:return i,_label(af.name),int(p.m_PathID)
        if not 0<f<=len(af.externals):return None
        return None,_label(af.externals[f-1].path),int(p.m_PathID)

    def locate(self,ref,kind):
        if not ref:return None,None
        i,cab,pid=ref
        known=i if i is not None else self.cabs.get(cab)
        choices=[known] if known is not None else self.ids.get((kind,pid),())
        for n in choices:
            env=self.env(n)
            if not env:continue
            for af in env.assets:
                if i is None and _label(af.name)!=cab and not (len(env.assets)==1 and _label(self.containers[n][0])==cab):continue
                obj=af.objects.get(pid)
                if obj and obj.type.name==kind:return n,obj
        return None,None

    def geometry(self,ref):
        if ref in self.geom:
            self.geom.move_to_end(ref);return self.geom[ref][0]
        i,reader=self.locate(ref,'Mesh')
        value=None;size=0
        if reader:
            try:
                name=reader.peek_name() or ''
                v,uv,f=read_mesh(reader)
                size=v.nbytes+(uv.nbytes if uv is not None else 0)+sum(x.nbytes for _,x in f)
                value=(name,v,uv,f)
            except Exception:self.events['Сетки без доступных треугольников']+=1
        else:self.events['Не найден Mesh по ссылке']+=1
        self.geom[ref]=(value,size);self.geom_bytes+=size
        while len(self.geom)>6000 or self.geom_bytes>78*MB:
            _,(_,size)=self.geom.popitem(last=False);self.geom_bytes-=size
        return value

    def material(self,ref):
        if ref in self.materials:return self.materials[ref]
        result=None,None,(1,1,0,0)
        if ref and len(self.materials)<5000:
            try:
                i,obj=self.locate(ref,'Material')
                if obj:
                    p=obj.read().m_SavedProperties
                    c=dict(p.m_Colors or [])
                    color=c.get('_BaseColor') or c.get('_Color')
                    rgb=None
                    if color is not None:
                        a=np.array([color.r,color.g,color.b])
                        if np.isfinite(a).all() and .07<float(a.mean())<.96:rgb=tuple(np.clip(a*255,0,255).astype('u1'))
                    tex=dict(p.m_TexEnvs or [])
                    uid=None;st=(1,1,0,0)
                    for key in ('_BaseMap','_MainTex','_BaseColorMap','_Diffuse','_AlbedoTex'):
                        if key not in tex or not self.texfiles:continue
                        v=tex[key];pt=self.ptr(obj.assets_file,i,v.m_Texture)
                        if not pt:continue
                        n=pt[0] if pt[0] is not None else self.cabs.get(pt[1])
                        if n is None:n,_=self.locate(pt,'Texture2D')
                        name=f'{n}_{pt[2]}'
                        if name in self.texfiles:
                            uid=name
                            st=(v.m_Scale.x,v.m_Scale.y,v.m_Offset.x,v.m_Offset.y)
                            break
                    result=rgb,uid,st
            except _Budget:raise
            except Exception:self.events['Неполные материалы']+=1
        self.materials[ref]=result
        return result

    def image(self,uid):
        if not uid:return None
        try:
            rel=Path(self.texfiles[uid])
            file=_safe(self.out,rel if rel.parts[0]=='Ресурсы' else Path('Ресурсы')/rel)
            if not file.is_file() or file.stat().st_size>15*MB:return None
            with Image.open(file) as im:
                if im.width*im.height>8500000:return None
                return np.asarray(im.convert('RGBA').resize((256,256),Image.Resampling.BILINEAR))
        except Exception:return None

    def plan(self,title,source,entries,method,mini=False):
        self.check()
        textures=[];texids={};parts=[];count=missing=triangles=vertices=colored=0
        for ref,path,matrix,mats,batch in entries:
            self.check()
            geom=self.geometry(ref)
            if not geom:missing+=1;continue
            name,v,uv,subs=geom
            if not mini and (SKIP.search(name) or MINI.search(name)):continue
            placed=v@matrix[:3,:3].T+matrix[:3,3]
            if not np.isfinite(placed).all() or abs(placed).max()>1e7:
                missing+=1;continue
            has=False
            for j,faces in subs:
                if batch and not batch[0]<=j<batch[0]+batch[1]:continue
                if vertices+len(v)>1300000 or triangles+len(faces)>490000 or len(parts)>3000:
                    self.events['Превышена сложность плана']+=1;return
                base=j-batch[0] if batch else j
                material=mats[min(base,len(mats)-1)] if mats else None
                rgb,tid,st=self.material(material)
                k=-1;texcoord=None
                if tid in self.utility:
                    rgb=(62,118,136) if re.search(r'water|ocean|lake|sea\b|wave|вода',name+' '+path,re.I) else None
                    tid=None
                if uv is not None and tid and np.isfinite(st).all():
                    if tid not in texids and len(texids)<48:
                        img=self.image(tid)
                        texids[tid]=-1
                        if img is not None:texids[tid]=len(textures);textures.append(img)
                    k=texids.get(tid,-1)
                    if k>=0:
                        texcoord=uv*np.array(st[:2],dtype='f4')+np.array(st[2:],dtype='f4')
                        texcoord[:,1]=1-texcoord[:,1]
                        colored+=1
                parts.append((placed.astype('f4'),faces,texcoord,rgb or tint(name+' '+path),k))
                triangles+=len(faces);vertices+=len(v);has=True
            count+=int(has)
        if not parts or (not mini and triangles<10):return
        axis='XZ'
        if mini:
            span=np.ptp(np.concatenate([p[0] for p in parts]),axis=0)
            if span[2]<.02*span[1]:axis='XY'
        result=project(parts,textures,self.res,self.end,axis)
        if not result:
            self.events['Пустая или слишком сложная проекция']+=1;return
        img,data=result
        self.folder.mkdir(exist_ok=True,parents=True)
        index=len(self.plans)+1
        target=self.folder/f'zone_{index:03d}.png'
        if target.is_symlink():raise ValueError('Недопустимое имя файла плана')
        img.save(target,compress_level=3)
        self.bytes_written+=target.stat().st_size
        w,h=data['span']
        note=(f'{count} размещений. Габариты {w:g} × {h:g} ед. Unity. Шаг сетки {data["grid"]:g} ед. '
              f'Вверх по оси +{axis[1]}. ')
        note+=f'Текстурных карт {len(textures)}. ' if textures else 'Цвета условные. '
        if missing:note+=f'Без геометрии {missing}. '
        note+='Границы геометрии не определяют проходимость.'
        self.plans.append(dict(name=('Мини-карта · ' if mini else '')+str(title)[:180],file=target.relative_to(self.out).as_posix(),w=img.width,h=img.height,
                       method=method,source=str(source)[:480],note=note,placements=count,missing=missing,
                       textures=len(textures),texturedParts=colored,**data))

    def layers(self,i,af):
        maps=defaultdict(list);baked=[]
        for o in af.objects.values():
            if o.type.name!='Mesh':continue
            name=o.peek_name() or ''
            ref=(i,_label(af.name),o.path_id)
            if STATIC.search(name) and not SKIP.search(name):
                baked.append((ref,name,np.eye(4),[],None))
            if MINI.search(name) and not MINI_SKIP.search(name):
                base=re.split(r'mini[ _-]?map',name,flags=re.I,maxsplit=1)[0].strip('_. -')
                label=base if len(base)>2 and base.lower() not in ('mesh','map') else name+' #'+str(len(maps)+1)
                maps[label].append((ref,name,np.eye(4),[],None))
        return maps,baked

    def graph(self,i,af,scene):
        transforms={};go={};mesh={};renders={};prefabs={}
        for p,v in af.container.items():
            if not v.m_FileID and p.lower().endswith('.prefab'):prefabs[v.m_PathID]=p
        for j,o in enumerate(af.objects.values()):
            if j%512==0:self.check()
            try:
                kind=o.type.name
                if kind=='Transform':
                    d=o.read()
                    transforms[o.path_id]=(d.m_GameObject.m_PathID,d.m_Father.m_PathID,trs(d))
                elif kind=='GameObject':go[o.path_id]=o
                elif kind in ('MeshFilter','MeshRenderer','SkinnedMeshRenderer'):
                    d=o.read();gid=d.m_GameObject.m_PathID
                    if kind!='MeshRenderer':
                        p=self.ptr(af,i,d.m_Mesh)
                        if p:mesh[gid]=p
                    if kind!='MeshFilter':
                        b=getattr(d,'m_StaticBatchInfo',None)
                        batch=(b.firstSubMesh,b.subMeshCount) if b and b.subMeshCount else None
                        parent=getattr(d,'m_StaticBatchRoot',None)
                        renders[gid]=(bool(d.m_Enabled),[self.ptr(af,i,p) for p in d.m_Materials[:128]],batch,parent.m_PathID if parent else 0)
            except Exception:self.events['Пропущенные компоненты']+=1
        cache={}
        def world(t,depth=0):
            if t in cache:return cache[t]
            if depth>80 or t not in transforms:raise ValueError('Путь Transform')
            gid,parent,local=transforms[t]
            obj=go[gid].read()
            if parent:
                root,base,matrix,active=world(parent,depth+1)
                result=(root,(base+'/'+obj.m_Name[:100])[-650:],matrix@local,active and bool(obj.m_IsActive))
            else:result=(gid,obj.m_Name[:160],local,bool(obj.m_IsActive))
            cache[t]=result
            return result
        entries=defaultdict(list)
        for t,(gid,_,_) in transforms.items():
            if gid not in mesh or gid not in renders:continue
            try:
                enabled,mats,batch,parent=renders[gid]
                if not enabled:continue
                root,path,matrix,active=world(t)
                if not active or SKIP.search(path) or MINI.search(path):continue
                if batch:matrix=world(parent)[2] if parent in transforms else np.eye(4)
                entries[root].append((mesh[gid],path,matrix,mats,batch))
            except Exception:self.events['Пропущенные трансформации']+=1
        candidates=[]
        if scene and entries:
            rows=[row for rs in entries.values() for row in rs]
            if len(rows)>=2:candidates.append((scene,rows,scene))
        else:
            for r,rows in entries.items():
                name=go[r].peek_name() or ''
                path=prefabs.get(r,'')
                if _zone(name) or (path and PATH_ZONE.search(path) and len(rows)>=15 and sum(bool(PART.search(x[1])) for x in rows)>=4):
                    candidates.append((name,rows,path or self.containers[i][0]+' / '+name))
        return sorted(candidates,key=lambda x:-len(x[1]))

    def run(self):
        self.index()
        def score(item):
            i,c=item
            if c['scene']:return 120
            if c['static']>=8 and not c['prefabs'] and (c['objects']>100 or not c['objects'] or c['static']>=c['mesh']*.7):return 106
            if c['roots']:return 85+min(10,c['objects']//70)
            if c['mini']:return 68+min(12,c['mini'])
            if c['static']:return 60
            if c['potential'] and c['objects']>40:return 50
            if c['part']>=5 and c['objects']>=5:return 42
            return 15 if c['small'] else 0
        queue=[];mini_queue=[]
        for i,c in sorted(self.candidates.items(),key=lambda x:-score(x)):
            self.check()
            if not score((i,c)):break
            env=self.env(i)
            if not env:continue
            try:
                source=self.containers[i][0]
                scene=next((p for a in env.assets for p,_ in a.container.items() if p.lower().endswith('.unity')),None)
                if not scene and c['scene']:scene=source
                baked=[]
                for af in env.assets:
                    maps,static=self.layers(i,af)
                    for title,rows in maps.items():
                        if len(mini_queue)<120:mini_queue.append((title,source,rows,'Проекция слоёв мини-карты',True))
                    baked.extend(static)
                if len(baked)>=3 and scene:
                    # Combined scene chunks are already in world space. If a
                    # hierarchy exists, use its material bindings and placement.
                    wanted={(r[0][1],r[0][2]) for r in baked}
                    actual=[]
                    for af in env.assets:
                        for _,rows,_ in self.graph(i,af,scene):
                            actual.extend(r for r in rows if (r[0][1],r[0][2]) in wanted)
                    self.plan(Path(scene).stem,scene,actual or baked,'Объединённая геометрия сцены')
                    continue
                jobs=[]
                for af in env.assets:
                    for title,rows,path in self.graph(i,af,scene):
                        jobs.append((Path(title).stem if scene else title,path,rows,'Проекция сцены Unity' if scene else 'Размещение объектов по Transform'))
                if jobs:
                    self.plan(*jobs[0])
                    if len(queue)<40:queue.extend(jobs[1:6])
                elif len(baked)>=3 and not c['prefabs'] and (not c['objects'] or len(baked)>=.7*c['mesh']):
                    self.plan(Path(source).stem,source,baked,'Общие координаты статических частей')
                if mini_queue and self.plans and len(self.plans)%5==0:
                    self.plan(*mini_queue.pop(0))
                if score((i,c))<85 and len(self.plans)+len(queue)+len(mini_queue)>=self.limit:break
                if len(self.plans)+len(queue)>=self.limit*2:break
            except _Budget:raise
            except Exception:self.events['Пропущенные группы Unity']+=1
        for task in queue+mini_queue:
            try:self.plan(*task)
            except _Budget:raise
            except Exception:self.events['Пропущенные планы']+=1

def build(out:Path, context:dict):
    """Return dictionaries with PNG paths relative to out. Diagnostics in context."""
    global np, UnityPy, Image, trs, read_mesh, project, tint
    stats=context['level_stats']={'plans':0}
    out=Path(out).resolve()
    if not (out/'containers.json').is_file() or not (out/'raw').is_dir():
        stats['reason']='Нет контейнеров Unity';return []
    try:
        if (out/'summary.json').is_file():
            summary=_json(out/'summary.json',6*MB)
            if 'types' in summary and not summary['types'].get('Mesh'):
                stats['reason']='Нет сеток Unity';return []
        else:summary={}
        import numpy as np
        import UnityPy
        from PIL import Image
        from levels_mesh import trs,read_mesh
        from levels_render import project,tint
        study=_Study(out,context,stats)
    except Exception as exc:
        stats['reason']=str(exc)[:180];return []
    old=UnityPy.config.FALLBACK_UNITY_VERSION
    try:
        if summary.get('engine'):UnityPy.config.FALLBACK_UNITY_VERSION=summary['engine']
        with warnings.catch_warnings():
            warnings.filterwarnings('ignore',category=UserWarning,module='UnityPy')
            study.run()
    except _Budget as e:stats['reason']=str(e)
    except Exception as e:stats['reason']=str(e)[:180]
    finally:UnityPy.config.FALLBACK_UNITY_VERSION=old
    stats.update(plans=len(study.plans),loaded=study.loads,events=dict(study.events))
    if not study.plans and 'reason' not in stats:stats['reason']='Не удалось выделить геометрию зон.'
    return study.plans

