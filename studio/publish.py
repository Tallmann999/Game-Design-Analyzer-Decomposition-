import json,re,shutil,base64,os,hashlib
from pathlib import Path
from .common import ROOT,load,save,inside,csvfile
from .film import timeline
from .reader import build_reader
from .design import compile_design

PAGES=[('index','Концепт и хронология'),('balance','Баланс и события'),('assets','3D, графика и UI'),('audio','Звуки')]
def checked(out,name):
    f=inside(out,name)
    if not f.is_file() or f.is_symlink():raise ValueError(f'Нет локального файла {name}')
    return f

def add_review(d,review,out):
    frame_ids={f['id']:f for f in d['frames']}
    for k,item in review.get('frames',{}).items():
        if k not in frame_ids:raise ValueError('Не найден кадр '+k)
        if not isinstance(item,dict):raise ValueError('Нужны поля caption, reason, key')
        f=frame_ids[k]
        for prop in ('caption','reason','key','state','action','result','areas'):
            if prop in item:f[prop]=item[prop]
        for box in f.get('areas',[]):
            x,y,w,h=[float(box[z])for z in ('x','y','w','h')]
            if not (x>=0 and y>=0 and w>0 and h>0 and x+w<=100 and y+h<=100):
                raise ValueError(f'{k}: прямоугольник вне кадра')
    if 'story' in review:
        for v in review['story']:
            for key in ('title','text','source'):
                if not str(v.get(key,'')).strip():raise ValueError('В разделе наблюдений отсутствует '+key)
        d['story']=review['story']+d['story']
    for title,rr in review.get('tables',{}).items():
        if rr:
            if not all(isinstance(r,dict)for r in rr):raise ValueError('Ожидался массив строк '+title)
            d['tables'].insert(0,dict(title=title,source='Анализ',rows=rr))
    for f in d['frames']:
        if f.get('areas'):
            d['assets'].append(dict(kind='UI и UX',name=f['time']+' · '+(f.get('state')or f['id']),source=f['id'],file=f['file'],areas=f['areas'],detail='Разметка кадра'))
        elif f['key']:
            d['assets'].append(dict(kind='Кадры',name=f['time']+' · '+(f.get('caption')or f.get('reason')or f['id'])[:100],source=f['id'],file=f['file'],detail=f.get('caption')or 'Кадр из видео'))
    if d['frames']:
        d['tables'].append(dict(title='Хронология',source='Видео',rows=[
            {'Кадр':f['id'],'Время':f['time'],'Важный':f['key'],'Описание':f.get('caption'),'Реплика':f.get('voice'),'Причина':f['reason'],
             'Состояние':f.get('state'),'Действие':f.get('action'),'Результат':f.get('result'),'Изменение, %':f['change'],'Средний цвет':f['color']} for f in d['frames']]))
        boxes=[{'Кадр':f['id'],**b} for f in d['frames']for b in f.get('areas',[])]
        if boxes:d['tables'].append(dict(title='Зоны HUD, %',source='Видео',rows=boxes))
        if not any(f.get('caption') for f in d['frames']):
            d['notes'].append('Автовыборка по времени и разнице пикселей. Смысл действий ещё не проверен по кадрам.')
    d['notes']+=review.get('limits',[])

def script(path,data):
    val=json.dumps(data,ensure_ascii=False,separators=(',',':'),allow_nan=False).replace('<',r'\u003c')
    path.write_text('window.ATLAS='+val+';\n',encoding='utf8')

def download_cache(out,d,meta):
    # file:// has opaque origins. Chromium ignores download names and opens
    # images inline, so serve local blob bytes via demand-loaded scripts.
    budget=512*1024**2
    cache={}
    previews={a['file']:a['preview'] for a in d['assets'] if a.get('preview')}
    paths=['data/story.json','data/tables.json','data/catalog.json','tables/assets.csv','tables/audio.csv']
    paths.extend(x[k] for x in meta for k in ('csv','json'))
    paths.extend(x['file'] for x in d['links']+d['assets']+d['screens']+d['frames'] if x.get('file'))
    for name in dict.fromkeys(paths):
        if name in previews:
            cache[name]=previews[name]
            continue
        p=checked(out,name)
        if p.stat().st_size>min(budget,64*1024**2):continue
        b=p.read_bytes()
        key=hashlib.sha256(b).hexdigest()[:24]
        side='preview/'+key+'.js'
        inside(out,side).write_bytes(b'window.modelBytes("'+key.encode()+b'","'+base64.b64encode(b)+b'");')
        cache[name]=side
        budget-=len(b)
    (out/'data/downloads.js').write_text('window.DOWNLOADS='+json.dumps(cache)+';',encoding='ascii')

def render(out):
    d=load(out/'data/base.json')
    if not d or d.get('schema')!=1: raise ValueError('Не найдена сборка data/base.json')
    for f in ['data','web','tables','preview']:
        target=inside(out,f)
        target.mkdir(exist_ok=True)
    if (out/'video/manifest.json').exists():timeline(d,out/'video')
    review=load(out/'review.json',{})
    review=compile_design(review,{f['id'] for f in d['frames']})
    add_review(d,review,out)
    if review.get('title'):d['title']=review['title']
    if not (out/'review.json').exists():
        template=load(ROOT/'templates/review.json')
        template['frames']={f['id']:{} for f in d['frames']}
        save(out/'review.json',template)
    for x in d['links']+d['assets']+d['frames']+d['screens']:
        if x.get('file'):checked(out,x['file'])
    models=[];audio=[];budget=256*1024**2
    for i,a in enumerate(d['assets']):
        a['id']=f'A{i+1:06}'
        f=a.get('file','')
        if a['kind']=='3D' and f.lower().endswith(('.glb','.obj')):
            p=checked(out,f)
            side='preview/'+p.stem+'.js'
            if re.fullmatch('media/[a-f0-9]{24}[.](glb|obj)',f) and p.stat().st_size<=min(budget,24*1024**2):
                inside(out,side).write_text('window.modelBytes("'+p.stem+'","'+base64.b64encode(p.read_bytes()).decode('ascii')+'");',encoding='ascii')
                a['preview']=side
                budget-=p.stat().st_size
        (audio if a['kind']=='Звуки' else models).append(a)
    reader=build_reader(d,review)
    for name,lst in [('assets',models),('audio',audio)]:
        csvfile(out/'tables'/(name+'.csv'),[{k:v for k,v in x.items()if k not in ('preview','sha','properties')} for x in lst])
    meta=[]
    for i,t in enumerate(d['tables']):
        base=f'tables/{i+1:03}'
        t.update(file=base+'.csv',json=base+'.json')
        csvfile(out/t['file'],t['rows'])
        save(out/t['json'],t['rows'])
        meta.append(dict(title=t['title'],source=t['source'],count=len(t['rows']),csv=t['file'],json=t['json']))
    save(out/'data/tables.json',meta)
    save(out/'data/catalog.json',dict(assets=models,audio=audio))
    head={k:v for k,v in d.items() if k not in ('assets','tables','frames','screens','story')}
    head.update(counts=[len(d['frames']),len(d['tables']),len(models),len(audio)])
    for fn in ['atlas.css','app.js','reader.css','reader.js','viewer.js','THREE-LICENSE.txt']:
        shutil.copyfile(ROOT/'web'/fn,out/'web'/fn)
    html=(ROOT/'web/shell.html').read_text(encoding='utf8')
    pages=[''.join(f'<a href="{slug}.html"'+(' aria-current="page"' if i==j else '')+f'><b>0{j+1}</b>{label}</a>'for j,(slug,label) in enumerate(PAGES))for i in range(4)]
    for i,((slug,title),payload) in enumerate(zip(PAGES,[dict(story=d['story'],frames=d['frames'],screens=d['screens'],reader=reader),dict(tables=d['tables']),dict(items=models),dict(items=audio)])):
        page=html.replace('@@TITLE@@',title).replace('@@NAV@@',pages[i]).replace('@@ID@@',slug)
        (out/(slug+'.html')).write_text(page,encoding='utf8')
        script(out/'data'/(slug+'.js'),dict(**head,**payload))
    save(out/'data/story.json',dict(**head,story=d['story'],frames=d['frames'],screens=d['screens'],reader=reader))
    download_cache(out,d,meta)
    print('Готово:',out/'index.html')
    print('Кадры / таблицы / визуальные объекты / звук:',head['counts'])
