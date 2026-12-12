"""Compose the v2 gallery, annotated mobile layouts, plan collection and PDF."""
import collections
import gc
import importlib
import json
from pathlib import Path
import re
import zipfile

HERE=Path(__file__).resolve().parent

def dump(path,obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,separators=(',',':'),allow_nan=False),encoding='utf8',errors='replace')

def category(row):
    title=row['name']+' '+row['path']+' '+str(row.get('atlas',''))
    if re.search(r'equip|armor|clothes|backpack|inventory|items?|weapons?|outfit|consumable|предмет|экипиров',title,re.I):return 'Предметы'
    if re.search(r'icon|иконк|pictogram',title,re.I):return 'Иконки'
    if re.search(r'[/_]ui[/_]|button|widget|panel|hud|interface|dialog|[\\/]gui|кнопк|интерфейс',title,re.I):return 'Интерфейс'
    return {'Sprite':'Спрайты','Texture2D':'Текстуры','Cubemap':'Кубические карты'}.get(row['type'],'Картинки')

def sprites(out,imgs):
    records=[]; table=[]
    for r in imgs:
        if r['type']!='Sprite':continue
        uid=r['id'];a,b,*_=uid.split('_');fn=uid+'.png'
        records.append([r['name'],r.get('atlas',''),int(a),b,fn,r['w'],r['h']])
        table.append([r.get('atlas') or '—',r['name'],f"{r['w']} × {r['h']}",'Ресурсы/'+(r['thumb'] or r['file']),'Ресурсы/'+r['file']])
    if records:
        dump(out/'sprites.json',records)
        with zipfile.ZipFile(out/'sprites.zip','w',allowZip64=True) as z:
            for rec,t in zip(records,table):z.write(out/t[3],rec[4])
    return table

def build(out,source,settings,summary,rows,log,files):
    ctx=dict(width=1920,height=1080,max_levels=24,issues=[],source=source)
    ctx.update(settings)
    root=out/'Ресурсы'
    root.mkdir(exist_ok=True)
    (out/'Планы зон').mkdir(exist_ok=True)
    broken=[]
    def stage(task,module,*args,default=None):
        print('Этап — '+task,flush=True)
        try:
            mod,_,entry=module.partition('.')
            return getattr(importlib.import_module(mod),entry or 'build')(*args)
        except Exception as exc:
            broken.append(task)
            ctx['issues'].append(f'{task}. {type(exc).__name__} — {str(exc)[:240]}')
            return [] if default is None else default
        finally:gc.collect()
    images=stage('Изображения и иконки','artwork',out,ctx)
    if not (root/'images.json').exists():dump(root/'images.json',images)
    for r in images:r['group']=category(r)
    summary['previews']=len(images)
    summary['sprites']=sum(1 for i in images if i['type']=='Sprite')
    sprite_rows=stage('Миниатюры спрайтов','visual.sprites',out,images)
    captures=stage('Скриншоты и разметка','captures',out,ctx,images,files)
    panels=stage('Экраны Unity и кнопки','controls',out,ctx)
    for r in panels:
        r['mode']='Unity · '+r['mode']
    all_ui=captures+panels
    # Keep raw UI indices relative to the resources directory.
    dump(root/'ui.json',all_ui)
    screens=[dict(r,file='Ресурсы/'+r['file'],thumb=('Ресурсы/'+r['thumb'] if r.get('thumb') else '')) for r in all_ui]
    stage('Таблица координат','captures.output',out,screens)
    def mark():
        from captures import plot
        folder=out/'Экраны с номерами'
        for i,s in enumerate(screens,1):
            if not s['controls']:continue
            if s['w']*s['h']>24000000:continue
            folder.mkdir(exist_ok=True)
            file=f'Экраны с номерами/{i:04}.png'
            plot(out/file,s['w'],s['h'],s['controls'],None if s['mode']=='Схема по таблице' else out/s['file'])
            s['marked']=file
    stage('Нумерация кнопок','visual._run',mark)
    plans=stage('Планы зон сверху','levels',out,ctx)
    plans+=stage('Карты и сетки уровней','mapfiles',out,ctx,images)
    dump(out/'Планы зон'/'index.json',plans)
    by_id={r['id']:('Ресурсы/'+(r.get('thumb') or r['file']),'Ресурсы/'+r['file']) for r in images+panels}
    by_path={r['path']:by_id[r['id']] for r in images if r['type']=='Image'}
    for r in rows:
        if r[4].startswith('@'):r[4]=by_id.get(r[4][1:],'')
    for f in files:
        if len(f)==2 and f[0] in by_path:f.append(by_path[f[0]])
    notes=ctx['issues']
    info=dict(mechanics=summary['mechanics']['count'],images=len(images),screens=len(screens),plans=len(plans),buttons=sum(len(r['controls']) for r in screens),
              captures=len(captures),layouts=len(panels),groups=dict(collections.Counter(r['group'] for r in images)),
              levelStats=ctx.get('level_stats',{}),incomplete=broken)
    summary['visual']=info
    stage('Документ «Экран и зоны»','fieldbook',out,summary,screens,plans)
    info['pdf']=(out/'Экран и зоны.pdf').is_file() and 'Документ «Экран и зоны»' not in broken
    for note in notes:log.append(['Визуальный разбор',str(note)])
    dump(out/'visual.json',dict(**info,ui=screens,maps=plans,notes=notes))
    data=dict(title=summary['file'],version=summary['toolVersion'],digest=summary['sha256'],meta=info,
              ui=screens,maps=plans,issues=len(log),notes=notes,images=images)
    print('Этап — Локальная галерея',flush=True)
    page=(HERE/'viewer.html').read_text(encoding='utf8')
    def render(filename):
        body=json.dumps(data,ensure_ascii=False,separators=(',',':'),allow_nan=False).replace('<',r'\u003c').replace('\u2028',r'\u2028').replace('\u2029',r'\u2029')
        (out/filename).write_text(page.replace('%%PAYLOAD%%',body),encoding='utf8',errors='replace')
    render('index.html')
    data['book']=True
    data['images']=[]
    render('Экран и зоны.html')
    return sprite_rows

def _run(fn):return fn()

