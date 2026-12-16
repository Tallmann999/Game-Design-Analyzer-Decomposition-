"""Roblox Game Audit v2 and additional non-executing XML inspection."""
from pathlib import Path
import base64,io,json,math,struct,sys,subprocess,re,shutil,os,collections
import xml.etree.ElementTree as ET
from .common import ROBLOX,SECRETS,load,rows,run,safe
sys.path.insert(0,str(ROBLOX))
import analyze_place as ap

def attributes(text):
    """Read known Roblox attribute encodings. Never infer offsets after an unknown tag."""
    stream=io.BytesIO(base64.b64decode(text))
    def take(fmt):
        fmt='<'+fmt
        v=struct.unpack(fmt,stream.read(struct.calcsize(fmt)))
        return v[0] if len(v)==1 else list(v)
    def string():
        length=take('I')
        if length>2**20:raise ValueError('Строка недопустимой длины')
        return stream.read(length).decode('utf8','replace')
    tags={3:'?',4:'i',5:'f',6:'d',9:'fi',10:'fifi',14:'I',15:'fff',16:'ff',17:'fff',27:'ff'}
    for _ in range(min(take('I'),4096)):
        name=string()
        tag=take('B')
        if tag==2:value=string()
        elif tag==20:
            value=take('fff')
            if take('B')==0:take('9f')
        else:value=take(tags[tag])
        if isinstance(value,list):
            if not all(math.isfinite(x) for x in value):continue
            value=', '.join(f'{x:.4g}'for x in value)
        if isinstance(value,float):
            if not math.isfinite(value):continue
            if value.is_integer():value=int(value)
        if not SECRETS.search(name) and not re.search('owner|userid|playerid|account|cookie',name,re.I) and len(str(value))<=320:
            yield name,value

def boxunion(a,b):
    if not b:return a
    if not a:return b
    return [[f(x,y) for x,y in zip(a[i],b[i])]for i,f in enumerate((min,max))]

def geometry(b):
    if not b:return {}
    return {f'{k}{a}':round(z-x if k else (x+z)/2,3)for x,z,a in zip(*b,'XYZ')for k in ('','Δ')}

def inspect(pr,src):
    if src.suffix.lower()=='.rbxl':
        exe=(ROBLOX/'runtime/windows-x64/lune.exe') if os.name=='nt' else shutil.which('lune')
        data=subprocess.run([exe,'run',str(ROBLOX/'read_binary_place.luau'),str(src)],capture_output=True,check=True,timeout=140).stdout
        root=ET.fromstring(data)
    else:root=ET.parse(src).getroot()
    balance=[];ui=[];events=[];craft=[];models=[];fx=[];sounds=[];refs={};patterns=collections.Counter()
    groups=collections.Counter()
    tools=[];spawns=[];classes=collections.Counter()
    def walk(el,parent='',depth=0):
        c=el.get('class','')
        classes[c]+=1
        props=el.find('Properties')
        fields={p.get('name'):p for p in props} if props is not None else {}
        def txt(k,default=''):
            return ''.join(fields[k].itertext())[:380] if k in fields else default
        name=txt('Name',c)
        path=(parent+'/' if parent else '')+name
        ref=el.get('referent','')
        a={}
        if 'AttributesSerialize' in fields:
            try:a.update(attributes(txt('AttributesSerialize') if len(fields['AttributesSerialize'].text or '')<380 else fields['AttributesSerialize'].text))
            except (ValueError,TypeError,KeyError,struct.error):patterns['attrs']+=1
        if c in ('NumberValue','IntValue','BoolValue') and not SECRETS.search(path):
            a['Value']=txt('Value')
        group=parent.rsplit('/',1)[-1]
        if a:
            for k,v in a.items():
                if str(v).startswith(('rbxasset','http')):continue
                if isinstance(v,(int,float,bool)) or re.search('state|condition|phase|type|description|interaction|status|weather|biome|name|event|cost|reward|currency|recipe|action',k,re.I):
                    balance.append({'Ветка':group,'Название':name,'Поле':k,'Значение':v,'Путь':path,'ID':ref})
            if any(re.search('price|cost|currency|recipe|^tier$',k,re.I) for k in a):
                craft.append({'Название':name,'Ветка':group,'ID':ref,**{k:v for k,v in a.items() if re.search('price|cost|currency|recipe|tier|sale|reward|description|limited|soldout',k,re.I)},'Путь':path})
        base={'Название':name,'Класс':c,'Путь':path,'ID':ref}
        if c=='Tool':
            tools.append({**base,'Подсказка':txt('ToolTip'),'Доступен':txt('Enabled'),
                          'Можно выбросить':txt('CanBeDropped'),'Нужен Handle':txt('RequiresHandle'),
                          'Только ручная активация':txt('ManualActivationOnly')})
        if c in ('SpawnLocation','Team'):
            spawns.append({**base,'Команда (цвет)':txt('TeamColor'),'Нейтральная':txt('Neutral'),
                           'Активна':txt('Enabled'),'Автовыбор команды':txt('AutoAssignable'),
                           'Смена команды':txt('AllowTeamChangeOnTouch'),'Защита, с':txt('Duration')})
        if c in ap.EVENTS or c in ('ProximityPrompt','ClickDetector'):
            events.append({**base,'Действие':txt('ActionText'),'Расстояние':txt('MaxActivationDistance'),'Удержание, с':txt('HoldDuration'),'Enabled':txt('Enabled')})
        if c in ('Frame','TextLabel','TextButton','TextBox','ImageButton','ImageLabel','BillboardGui','ScreenGui','SurfaceGui','ScrollingFrame','ViewportFrame'):
            def dims(k):
                return ' '.join(n.tag+'='+str(n.text)for n in fields.get(k,[]))
            obj={**base,'Текст':txt('Text')[:200],'Позиция':dims('Position'),'Размер':dims('Size'),'Привязка':dims('AnchorPoint'),'ZIndex':txt('ZIndex'),'Видим':txt('Visible')}
            ui.append(obj)
            pr.asset('UI и UX',name,path,detail=c,uid=ref,properties=obj)
        if c in ap.EFFECTS|ap.LIGHTS:
            obj={**base,**{k:txt(k) for k in ('Rate','Lifetime','Speed','Enabled','Brightness','Range','Texture') if k in fields}}
            fx.append(obj)
            pr.asset('Эффекты',name,path,detail=c,uid=ref,properties=obj)
        if c=='Sound':
            sounds.append({**base,'Ссылка':txt('SoundId') or txt('AudioContent'),'Громкость':txt('Volume'),'Цикл':txt('Looped'),'Скорость':txt('PlaybackSpeed')})
        if c in ('Sound','Animation','MeshPart','SpecialMesh','ImageLabel','ImageButton','Decal','Texture','SurfaceAppearance','ParticleEmitter','MaterialVariant','AudioPlayer','Beam','Trail'):
            for k in ['SoundId','AudioContent','AssetId','AnimationId','AnimationContent','MeshId','MeshContent','Image','ImageContent','Texture','TextureId','TextureID','TextureContent','ColorMap','NormalMap','RoughnessMap','MetalnessMap']:
                val=txt(k)
                if not val or val in ('null','0'):continue
                typ='Звуки' if c in ('Sound','AudioPlayer') else 'Анимации' if c=='Animation' else '3D' if k.startswith('Mesh') else 'Иконки' if c.startswith('Image') else 'Текстуры'
                ident=(typ,val)
                if ident not in refs:refs[ident]=[name,path,set()]
                refs[ident][2].add(ref or path)
        bounds=None;count=0
        if c in ap.PARTS:
            count=1
            p={key:ap.value(fields[key]) for key in ('CFrame','Size','size') if key in fields}
            bounds=ap.xyz_bounds(ap.Item(c,name,p))
            if bounds and not all(math.isfinite(w)for v in bounds for w in v):bounds=None
        for child in el.findall('Item'):
            b,n=walk(child,path,depth+1)
            bounds=boxunion(bounds,b);count+=n
        if c=='Model' or (depth<=2 and count):
            g=geometry(bounds)
            models.append({**base,'Деталей':count,**g})
            if c=='Model':
                size=' × '.join(str(g['Δ'+q])for q in 'XYZ') if g else 'Габариты неизвестны'
                pr.asset('3D',name,path,detail=f'Model · {count} дет. · {size}',uid=ref,properties=models[-1])
                groups[group]+=1
        return bounds,count
    for top in root.findall('Item'):walk(top)
    for (typ,value),(n,p,ids) in refs.items():
        pr.asset(typ,n,p,uid=value,detail=f'Ссылка Roblox · {len(ids)} объектов',ref=value)
    for t,rr in [('Крафт и цены',craft),('Атрибуты и состояния',balance),('События и взаимодействия',events),('Интерфейс и размещение',ui),('Модели и размеры',models),('Эффекты и свет',fx),('Звуковые узлы',sounds)]:
        pr.table(t,src.name,rr)
    pr.table('Предметы и инструменты',src.name,tools)
    pr.table('Команды и точки появления',src.name,spawns)
    pr.table('Состав проекта по классам',src.name,[{'Класс':k,'Количество':v} for k,v in classes.most_common()])
    if patterns['attrs']:pr.note(f"Часть атрибутов не прочитана у {patterns['attrs']} узлов. Проверьте их в Studio.")
    if not pr.data['story']:
        signals=[(label,len(values)) for label,values in [('модели',models),('предметы Tool',tools),
                   ('команды и точки появления',spawns),('события и взаимодействия',events),
                   ('элементы UI',ui),('эффекты и источники света',fx),('звуковые узлы',sounds)] if values]
        pr.story('Что есть в проекте',f'В сохранённой сцене {sum(classes.values())} объектов. '+
                 ', '.join(f'{label} — {n}' for label,n in signals)+('.' if signals else ''),src.name)
    if models:
        pr.story('Структура сцены',f'В XML найдено {sum(groups.values())} моделей. Крупные группы по числу прямых моделей: '+', '.join(f'{n} ({c})' for n,c in groups.most_common(5))+'. Габариты рассчитаны по CFrame и Size в мировых осях, включая невидимые зоны.',src.name)
    if craft:
        pr.story('Прогрессия и стоимость',f'{len(craft)} объектов с признаками цен или уровней. Примеры: '+', '.join(r['Название']for r in craft[:6])+'. Доступность проверяется по игре.',src.name)
    pr.note('Геометрия Model, события и внешние ссылки Roblox описывают сохранённое состояние. Для скачивания внешних медиа приложите их локальные файлы. Наличие события не доказывает его запуск.')

def collect(pr,args):
    src=args.game or args.snapshot
    out=pr.out/'audit'
    opts=['--snapshot' if args.snapshot else '--place',src,'--out',out]
    for k in ('details','public_data','evidence'):
        if p:=getattr(args,k):opts.extend(['--'+k.replace('_','-'),p])
    if args.roblox_url:opts.extend(['--game',args.roblox_url])
    if args.fetch_public:opts.append('--fetch-public')
    run(ROBLOX/'audit_game.py',*opts)
    result=load(out/'report.json')
    pr.source(src.name,'Roblox Studio' if args.snapshot else 'Roblox',sha=result['scene'].get('sha256',''))
    for f in sorted(out.rglob('*')):
        if f.suffix=='.csv':pr.table(f.stem,'Roblox Game Audit v2',rows(f))
        elif f.suffix in ('.xlsx','.docx','.md') or f.name=='report.json':pr.link(f.name,f)
    concept=result['game'].get('concept_document') or {}
    metadata=concept.get('metadata') or {}
    for key in ('platform','genre','audience','licenses'):
        field=metadata.get(key)
        value=field.get('text') if isinstance(field,dict) else field
        if isinstance(value,str) and value.strip():
            pr.data.setdefault('passport',{})[key]=value.strip()
    for k,title in [('high_concept','Концепт'),('loop','Основной цикл'),('meta_game','Метаигра'),
                    ('why_interesting','Мотивация'),('pillars','Принципы'),('mechanics','Механики'),
                    ('progression','Прогрессия'),('economy','Экономика'),('monetization','Монетизация')]:
        lines=[(r.get('title')+' · ' if r.get('title') else '')+r.get('text','')for r in concept.get(k,[])]
        ids=list(dict.fromkeys(str(s) for r in concept.get(k,[]) for s in r.get('sources',[])))
        if lines:pr.story(title,'\n'.join(lines),'Аудит · '+', '.join(ids) if ids else 'Roblox Game Audit v2')
    for x in result['game'].get('concept',[]):
        pr.story(x['topic'],x['description'],'Источники · '+', '.join(x['sources']) if x.get('sources') else 'Наблюдения проекта')
    sources=result['game'].get('sources',{})
    if isinstance(sources,dict):
        pr.table('Источники наблюдений','Roblox Game Audit v2',[{'ID':k,**v}for k,v in sources.items() if isinstance(v,dict)])
    if args.evidence:
        gaps=load(args.evidence,{}).get('gaps')
        if isinstance(gaps,dict):
            for value in gaps.values():
                if isinstance(value,str) and value:pr.note(value)
    if not args.snapshot:inspect(pr,src)
    else:
        known=set()
        details=result['scene'].get('details',{})
        for obj in details.get('objects',[])+details.get('map',[]):
            uid=obj.get('id')
            if uid in known:continue
            known.add(uid)
            if obj.get('class') in ap.PARTS|{'Model'} or obj.get('bounds'):
                pr.asset('3D',obj.get('name') or uid,uid,uid=uid,detail='Снимок Studio · '+obj.get('class',''),properties=obj)
        pr.note('Снимок Studio ограничен собранными страницами и свойствами. Текстуры, сетки и звук из облака не загружались.')
    if not result['game'].get('concept') and not concept:
        pr.note('Авторский концепт не приложен. Для вывода об игровом цикле сопоставьте индексы с доступными наблюдениями.')
