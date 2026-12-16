"""Static package adapter. The engine handles archives, scenes, layout and mechanics."""
import json,sys,struct,tempfile,shutil,re
from pathlib import Path
from .common import DESIGN,EXT,IMG,SOUND,SECRETS,classify,safe,inside,load,rows

def mesh_glb(name,geometry):
    """Unity Y-up left-handed -> glTF right-handed. Material bindings are not inferred."""
    import numpy as np
    pos,uv,parts=geometry
    pos=np.array(pos,dtype='<f4',copy=True)
    pos[:,0]*=-1
    buf=bytearray()
    access=[];views=[];primitives=[]
    def add(a,t,n,component,bounds=False):
        a=np.ascontiguousarray(a)
        views.append(dict(buffer=0,byteOffset=len(buf),byteLength=a.nbytes))
        buf.extend(a.tobytes())
        val=dict(bufferView=len(views)-1,componentType=component,count=n,type=t)
        if bounds:val.update(min=a.min(axis=0).tolist(),max=a.max(axis=0).tolist())
        access.append(val)
        return len(access)-1
    attr={'POSITION':add(pos,'VEC3',len(pos),5126,True)}
    if uv is not None:
        uv=np.array(uv,dtype='<f4',copy=True)
        uv[:,1]=1-uv[:,1]
        attr['TEXCOORD_0']=add(uv,'VEC2',len(uv),5126)
    for _,tri in parts:
        indices=tri[:,[0,2,1]].astype('<u4').reshape(-1)
        primitives.append(dict(attributes=attr,indices=add(indices,'SCALAR',len(indices),5125)))
    doc=dict(asset=dict(version='2.0',generator='Game Decomposition Studio'),scene=0,
             scenes=[dict(nodes=[0])],nodes=[dict(mesh=0,name=name)],meshes=[dict(primitives=primitives)],
             accessors=access,bufferViews=views,buffers=[dict(byteLength=len(buf))])
    raw=json.dumps(doc,allow_nan=False).encode()
    raw+=b' '*(-len(raw)%4)
    return struct.pack('<4sIIII',b'glTF',2,len(buf)+len(raw)+28,len(raw),0x4e4f534a)+raw+struct.pack('<I4s',len(buf),b'BIN\0')+buf

def unity(pr,source,objects,issues):
    from levels_mesh import read_mesh
    for ob in objects:
        typ=ob.type.name
        if typ not in ('Mesh','AudioClip','ParticleSystem','AnimationClip','ParticleSystemRenderer','VisualEffect'):continue
        origin=f'{source} • {typ} {ob.path_id}'
        name=typ+'_'+str(ob.path_id)
        kind={'Mesh':'3D','AudioClip':'Звуки','AnimationClip':'Анимации'}.get(typ,'Эффекты')
        try:
            if typ=='Mesh':
                g=read_mesh(ob)
                name=ob.peek_name() or name
                pr.media(origin,safe(name)+'.glb',mesh_glb(name,g),'3D',
                         detail='Отдельная сетка Unity без привязки материалов',vertices=len(g[0]),triangles=sum(len(part) for _,part in g[2]))
            elif typ=='AudioClip':
                clip=ob.read()
                name=clip.m_Name or name
                samples=clip.samples
                if not samples:raise ValueError('Нет локальных отсчётов')
                for i,(label,b) in enumerate(samples.items()):
                    ext=Path(label).suffix.lower()
                    if ext not in SOUND:
                        ext={b'RIFF':'.wav',b'OggS':'.ogg',b'fLaC':'.flac'}.get(b[:4])
                    if not ext:raise ValueError('Неизвестный формат звука')
                    pr.media(origin,safe(name)+('_'+str(i) if i else '')+ext,b,'Звуки',detail='AudioClip Unity')
            else:
                pr.asset(kind,ob.peek_name() or name,origin,detail=typ+' • запись в контейнере')
        except Exception as exc:
            issues.append({'Объект':origin,'Причина':str(exc)[:230]})
            pr.asset(kind,name,origin,detail='Не удалось извлечь локальный файл')

def collect(pr,src,args):
    sys.path.insert(0,str(DESIGN))
    import atlas
    warns=[];design=[]
    def media(path,b):
        if not SECRETS.search(path):
            pr.media(path,Path(path).name,b)
    settings={k:getattr(args,k) for k in ('screenshot','layout') if getattr(args,k)}
    with tempfile.TemporaryDirectory(prefix='gds-') as td:
        tmp=pr.out/'original'/'game' if args.legacy else Path(td)/'game'
        if src.is_dir() and (src/'Концепт.json').exists() and (src/'summary.json').exists():
            tmp=src
            pr.note('Импорт ранее созданного отчёта. Для извлечения новых сеток и звуков нужен исходный пакет.')
        else:
            atlas.scan(src,tmp,settings=settings,media_hook=media,design=design,
                       unity_hook=lambda label,objs:unity(pr,label,objs,warns))
        unpack(pr,tmp,src)
    if design:
        pr.table('Предметы, события и состояния','Поля таблиц и конфигов',[
            dict(zip(('Источник','Путь','Контекст','Значение'),line)) for line in design])
        if len(design)>=50000:pr.note('В сводке предметов, событий и состояний показаны первые 50 000 записей.')
        pr.note('Группировка по названиям полей предварительная. Наличие параметра в конфиге не подтверждает его применение в текущей версии.')
    if warns:
        pr.table('Пропуски Unity','Контейнеры',warns)
        pr.note(f'Объекты Unity без локального файла: {len(warns)}. Подробности в таблице пропусков.')

def unpack(pr,tmp,src):
    summary=load(tmp/'summary.json')
    pr.source(src.name,'Пакет / проект',files=summary.get('files'),containers=summary.get('read'),sha=summary.get('sha256'))
    book=load(tmp/'Концепт.json',{})
    for k,title in [('idea','Концепт'),('core','Основная механика'),('loop','Цикл сессии'),('meta','Метаигра')]:
        x=book.get(k)
        if isinstance(x,dict) and x.get('kind')!='open':
            pr.story(title,x.get('text'),{'project':'Данные проекта','summary':'Описание проекта',
                'inferred':'Гипотеза','fragment':'Фрагмент данных'}.get(x.get('kind'),'Анализатор'))
    for fn in ['Концепт.md','Концепт.json','Механики.json','visual.json','summary.json','Экран и зоны.pdf','issues.json','Координаты кнопок.csv','files.json','containers.json']:
        f=tmp/fn
        if f.is_file() and not f.is_symlink():
            dst=pr.out/'data'/'design'/fn
            dst.parent.mkdir(exist_ok=True,parents=True)
            shutil.copyfile(f,dst)
            pr.link(fn,dst)
    pr.table('Механики','Файлы игры',[{k:v for k,v in x.items() if k!='Документ'} for x in rows(tmp/'Механики.csv',';')])
    pr.table('Числовые параметры','Файлы игры',[dict(zip(('Группа','Источник','Путь','Контекст','Значение'),q)) for q in load(tmp/'parameters.json',[])])
    pr.table('Состав Unity','Файлы игры',[{'Тип':t,'Количество':n}for t,n in summary.get('types',{}).items()])
    meta=load(tmp/'visual.json',{})
    for n in meta.get('notes',[])[:6]:pr.note(str(n))
    if summary.get('issues'):pr.note('Пропуски исходного анализатора: '+str(summary['issues'])+'. Подробности в issues.json.')
    def img(f,name,origin,kind,**props):
        if not f:return
        p=inside(tmp,f)
        if p.suffix.lower() not in IMG or not p.is_file():return
        if p.stat().st_size>256*1024**2:
            pr.note('Часть растров крупнее 256 МиБ пропущена.')
            return
        pr.media(str(origin),str(name).removesuffix(p.suffix)+p.suffix,p.read_bytes(),kind,**props)
    for a in load(tmp/'Ресурсы/images.json',[]):
        n=str(a.get('name') or a['id'])
        path=str(a.get('path') or a['id'])
        group=classify(path+' '+n,'.png')
        if a.get('type')=='Sprite' and group=='Текстуры':group='Иконки'
        img('Ресурсы/'+a['file'],n,path,group,detail='Миниатюра' if a.get('previewOnly') else a.get('type'),width=a.get('w'),height=a.get('h'),uid=a.get('id'))
    controls=[]
    for a in meta.get('ui',[]):
        n=a.get('name') or a.get('title') or a.get('id','Экран')
        img(a.get('file'),n,a.get('mode','Макет'),'UI и UX',detail='Экран',width=a.get('w'),height=a.get('h'))
        img(a.get('marked'),str(n)+' • разметка','Координаты','UI и UX',detail='Расположение элементов')
        controls.extend([{'Экран':n,**item} for item in a.get('controls',[]) if isinstance(item,dict)])
    pr.table('Координаты интерфейса','Разметка',controls)
    for a in meta.get('maps',[]):
        img(a['file'],a.get('name','Карта'),a.get('source','Проект'),'Планы',detail=a.get('method'))
    pr.table('Планы уровней','Проекции',[{k:v for k,v in a.items() if k!='file'} for a in meta.get('maps',[])])

def library(pr,src):
    sys.path.insert(0,str(DESIGN))
    from folder_input import list_files
    before=len(pr.data['assets'])
    for p,label in list_files(src):
        if p.suffix.lower() in EXT and not SECRETS.search(label):
            if p.stat().st_size<=min(pr.budget,256*1024**2):pr.media(label,p.name,p.read_bytes())
            else:pr.note('Часть медиа пропущена по лимиту размера.')
    pr.source(src.name,'Медиа',files=len(pr.data['assets'])-before)
