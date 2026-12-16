"""Общие параметры запуска, идентификатор и проверка готового отчёта."""
import hashlib
import json
from pathlib import Path
import re

VERSION="2.2.0"

def screen(value):
    m=re.fullmatch(r'(\d{3,4})[xх×X](\d{3,4})',value)
    if not m or not all(240<=int(n)<=4096 for n in m.groups()):
        raise ValueError('Размер экрана должен быть от 240 до 4096 по каждой оси.')
    return tuple(map(int,m.groups()))

def add(parser):
    parser.add_argument('--version',action='version',version='Атлас игровых ресурсов '+VERSION)
    parser.add_argument('--no-preview',action='store_true',help='Только таблицы и текст')
    parser.add_argument('--fresh',action='store_true',help='Создать отдельный разбор заново')
    parser.add_argument('--screen-size',type=screen,default=(1920,1080),metavar='1920x1080',help='Размер макета Unity')
    parser.add_argument('--screenshot',type=Path,help='Свой кадр игры PNG, JPEG или WebP')
    parser.add_argument('--layout',type=Path,help='Координаты кнопок JSON или CSV')
    parser.add_argument('--max-levels',type=int,default=24,metavar='N',help='До N проекций Unity и до N карт из файлов (1–100)')

def values(args):
    opts=dict(width=args.screen_size[0],height=args.screen_size[1],max_levels=args.max_levels)
    if not 1<=args.max_levels<=100:raise ValueError('Количество планов должно быть от 1 до 100.')
    for key,limit in [('screenshot',64),('layout',8)]:
        path=getattr(args,key)
        if path:
            if args.no_preview:raise ValueError('Для экрана и координат уберите --no-preview.')
            path=path.resolve()
            if not path.is_file() or not 0<path.stat().st_size<=limit*1024**2:
                raise ValueError(f'Проверьте файл {path.name}. Лимит {limit} МиБ.')
            opts[key]=path
    return opts

def signature(preview,opts):
    data=dict(version=VERSION,preview=preview,width=1920,height=1080,max_levels=24)
    for k in ('width','height','max_levels','screenshot','layout'):
        if k not in opts:continue
        v=opts[k]
        if isinstance(v,Path):
            with v.open('rb') as f:v=[v.name,hashlib.file_digest(f,'sha256').hexdigest()]
        data[k]=v
    return hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest()

def ready(out,digest,key):
    try:
        meta=json.loads((out/'summary.json').read_text(encoding='utf8'))
        if (meta.get('toolVersion'),meta.get('sha256'),meta.get('settings'))!=(VERSION,digest,key):return False
        files=['index.html','design.html','issues.json','objects.jsonl','parameters.json','Концепт.html','Концепт.md','Концепт.json','Механики.html','Механики.json','Механики.csv']
        if len(list((out/'Механики').glob('*.html')))!=meta['mechanics']['count']:return False
        if meta['previewEnabled']:
            files+=['Данные.html','Экран и зоны.html','Координаты кнопок.csv','visual.json','Ресурсы/images.json','Ресурсы/ui.json','Планы зон/index.json']
            if meta['visual']['pdf']:files+=['Экран и зоны.pdf']
            if meta['visual'].get('incomplete'):return False
        return all((out/name).is_file() for name in files)
    except (OSError,ValueError,TypeError,KeyError,AttributeError):return False

def target(source,digest,requested,args,opts,default_output):
    key=signature(not args.no_preview,opts)
    base=requested or default_output(source,digest,args.no_preview)
    if not requested and key!=signature(not args.no_preview,{}):
        base=base.parent.with_name(base.parent.name+'_'+key[:8])/base.name
    for i in range(1,10000):
        if i==1:out=base
        elif requested:out=base.with_name(base.name+'_'+str(i))
        else:out=base.parent.with_name(base.parent.name+'_'+str(i))/base.name
        if not requested and not out.resolve().is_relative_to(base.parent.parent.resolve()):
            raise ValueError('Папка разбора выходит за пределы проекта.')
        if not out.exists() or (out.is_dir() and not any(out.iterdir())):return out,False
        if not args.fresh:
            if ready(out,digest,key):return out,True
            if requested:raise ValueError('Папка уже занята. Задайте пустую через --out или добавьте --fresh.')
    raise ValueError('Не найдена свободная папка для отчёта.')

