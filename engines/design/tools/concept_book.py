"""Independent, printable design brief. All archive content is plain text."""
from collections import defaultdict
from html import escape as h
import json,re
from pathlib import Path
from concept_analysis import assemble,disabled

STATUS={'project':'Из проекта','summary':'По описанию проекта','inferred':'Гипотеза','open':'Нужно проверить','fragment':'Фрагмент из проекта'}
LABELS={'conditions':'Условие','action':'Действие игрока','response':'Ответ игры','reward':'Награда','cost':'Расход','failure':'При ошибке'}
def md(value):
    return re.sub(r'([\\\[\]_*\x60#|~])',r'\\\1',h(str(value),quote=False))
def src(text,url):
    return f'<a href="{url}">{h(text)}</a>' if re.fullmatch(r'text/[\w-]+\.(txt|json)',url or '') else h(text)

def build(out,s,found,fields,localized):
    book=assemble(found,fields)
    rows={r['id']:r for r in found}
    name=fields.get('Название',{}).get('text') or s['file']
    title=name[:160]+('…' if len(name)>160 else '')
    captions=[]
    for _,key,a,b,i in localized:
        if len(captions)==3:break
        if not re.search(r'(?:^|[_.-])(?:tutorial|tutor|onboarding|обучение|intro_quest)(?:[_.-]|$)',key,re.I):continue
        variants=[str(x).strip() for x in (a,b) if x and 14<len(str(x))<210 and not re.search(r'[<>{}]',str(x))]
        if not variants:continue
        line=max(variants,key=lambda x:bool(re.search('[а-яА-Я]',x)))
        if line not in {x['text'] for x in captions}:captions.append(dict(text=line,key=key,ref=s['localization'][i][1]))
    book['tutorial']=captions
    book['mechanics']={m['id']:dict(title=m['title'],file=m['file']) for m in found if not disabled(m)}
    s['concept']=dict(document='Концепт.html',idea=book['idea']['kind'],core=book['core']['kind'],meta=book['meta']['kind'])
    (out/'Концепт.json').write_text(json.dumps(book,ensure_ascii=False,indent=1),encoding='utf8',errors='replace')
    style=Path(__file__).with_name('concept.css').read_text('utf8')
    nav=[('index.html','Галерея' if s['previewEnabled'] else 'Данные'),('Механики.html','Механики'),('design.html','Игровые системы')]
    if s['previewEnabled']:nav.extend([('Экран и зоны.html#ui','Управление'),('Экран и зоны.html#maps','Планы зон'),('Данные.html','Данные')])
    menu='<nav>'+''.join(f'<a href="{url}">{text}</a>' for url,text in nav)+'</nav>'
    content=[f'''<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline';base-uri 'none'">
<title>Концепт игры · {h(title)}</title><style>{style}</style></head><body>
<header><div class="wrap"><div class="top"><b>АТЛАС ИГРОВЫХ РЕСУРСОВ　 /　 {h(s["toolVersion"])}</b>{menu}</div>
<div class="eyebrow">Концепт игры</div><h1>{h(title)}</h1>''']
    plain=['# Концепт игры · '+md(title),'','Исходный файл или папка — '+md(s['file']),'']
    def heading(n,t,anchor):
        content.append(f'<h2 id="{anchor}"><span>{n:02}</span>{h(t)}</h2>')
        plain.extend(['## '+t,''])
    def links(ids):
        return ' · '.join(f'<a href="{rows[k]["file"]}">{h(rows[k]["title"])}</a>' for k in ids)
    def paragraph(t):
        content.append('<p>'+h(t)+'</p>')
        plain.extend([md(t),''])
    def item(label,entry,mode='basic',mark=True):
        if not entry:return
        kind=entry['kind'];state=STATUS[kind]
        tag=f'<span class="status {kind}">{state}</span>' if mark else ''
        content.append(f'<article class="{mode}"><div class="line"><h3>{h(label)}</h3>{tag}</div>')
        plain.extend(['### '+label+(' · '+state if mark else ''),''])
        text=entry['text']
        steps=[x.strip() for x in re.split(r'\s*(?:→|->|⇒)\s*',text) if x.strip()] if mode=='cycle' else []
        if 2<=len(steps)<=12:
            content.append('<ol class="steps">')
            for n,x in enumerate(steps,1):
                content.append(f'<li><b>{n:02}</b>{h(x)}</li>')
                plain.append(f'{n}. {md(x)}')
            content.append('</ol>');plain.append('')
        else:paragraph(text)
        refs=[];raw=[]
        for key in entry['sources']:
            v=fields[key]
            if v['source'] not in raw:
                refs.append(src(v['source'],v['ref']));raw.append(v['source'])
        if entry['links']:
            refs.append(links(entry['links']))
            raw.extend(rows[k]['title'] for k in entry['links'])
        if refs:
            content.append('<small>'+' · '.join(refs)+'</small>')
            plain.extend(['Основание — '+' · '.join(map(md,raw)),''])
        content.append('</article>')
    def record(label):
        return dict(text=fields[label]['text'],kind='project',links=[],sources=[label])
    def group(labels):
        available=[k for k in labels if k in fields]
        if not available:return
        content.append('<div class="grid">')
        for k in available:item(k,record(k),mark=False)
        content.append('</div>')
    item('В чём суть игры',book['idea'],'lead')
    content.append('''<div class="top sub"><nav><a href="#session">Сессия</a><a href="#progress">Метаигра</a><a href="#systems">Системы</a><a href="#check">Проверка</a></nav>
    <a href="Концепт.md" download>Скачать текст для правок ↓</a></div></div></header><main class="wrap"><div class="grid priorities">''')
    item('Основная механика · Core',book['core'],'core')
    item('Мета-механика · Meta',book['meta'],'meta')
    content.append('</div>')
    if book['alternatives']:
        content.append('<h3 class="subhead">Два возможных игровых цикла</h3><div class="grid">')
        for i,v in enumerate(book['alternatives'],1):item('Вариант '+str(i),v)
        content.append('</div>')
    group(('Жанр','Роль игрока','Сеттинг','Аудитория','Цель','Особенность'))
    heading(1,'Как проходит игровая сессия','session')
    group(('Цель сессии','Вызов'))
    if book['loop']:
        item('Основной цикл · Core loop',book['loop'],'cycle')
    else:
        paragraph('Порядок действий в обычной сессии не установлен. Для проверки проследите один путь от первой цели до момента, когда игрок снова принимает похожее решение.')
    if book['choice']:item('Что решает игрок',book['choice'])
    group(('Последствия','Обратная связь','Завершение','Поражение','Пример сессии'))
    if book['examples']:
        content.append('<h3 class="subhead">Действия и последствия из проекта</h3>')
        plain.extend(['### Примеры из проекта',''])
        for record_data in book['examples']:
            content.append('<article><strong>'+links([record_data['id']])+'</strong><dl>')
            plain.extend(['**'+md(record_data['title'])+'**',''])
            for k,t in record_data['parts'].items():
                content.append(f'<dt>{LABELS[k]}</dt><dd>{h(t)}</dd>')
                plain.append('- '+LABELS[k]+' — '+md(t))
            content.append('</dl></article>');plain.append('')
    if captions:
        content.append('<article><h3>Подсказки из обучения</h3><p>Формулировки из локализации. Порядок их показа в игре не установлен.</p>')
        plain.extend(['### Подсказки из обучения',''])
        for v in captions:
            content.append('<blockquote>'+h(v['text'])+'<small>'+src(v['key'],v['ref'])+'</small></blockquote>')
            plain.append('- '+md(v['text'])+' ('+md(v['key'])+')')
        content.append('</article>');plain.append('')
    heading(2,'Что меняется между сессиями','progress')
    if book['connection']:item('Как связаны Core и Meta',book['connection'])
    if book['metaLoop']:item('Цикл развития · Meta loop',book['metaLoop'],'cycle')
    group(('Долгосрочная цель','Прогрессия','Сохраняется','Сбрасывается','Мотивация'))
    if not book['metaLoop'] and not any(k in fields for k in ('Долгосрочная цель','Прогрессия','Сохраняется','Сбрасывается','Мотивация')):
        paragraph('Проверьте связь между двумя попытками. Что игрок получает в конце первой, какое решение принимает с этой наградой и что затем может сделать по-другому?')
    heading(3,'Какие системы поддерживают игру','systems')
    grouped=defaultdict(list)
    for m in found:
        if not disabled(m):grouped[m['group']].append(m['id'])
    if grouped:
        content.append('<div class="grid">')
        for g,ids in grouped.items():
            direct=sum(rows[k]['declared'] for k in ids)
            content.append(f'<article><h3>{h(g)}</h3><p>{links(ids[:6])}</p><small>Записей проекта {direct} · Гипотез {len(ids)-direct}</small></article>')
            plain.extend(['**'+md(g)+'**','',', '.join(md(rows[k]['title']) for k in ids),''])
        content.append('</div>')
    else:paragraph('В доступных данных нет самостоятельных описаний механик или характерных сочетаний их имён.')
    if book['disabledCount']:paragraph('Из выводов исключены записи с признаком отключения. Их количество — '+str(book['disabledCount'])+'.')
    content.append('<p><a href="Механики.html">Открыть все карточки механик и источники →</a></p>')
    heading(4,'Что проверить в игре','check')
    content.append('<article class="checks"><ol>')
    for i,check in enumerate(book['checks'],1):
        content.append('<li>'+h(check)+'</li>');plain.append(f'{i}. '+md(check))
    content.append('</ol></article>')
    paragraph('Метки «Из проекта» указывают на записи в файлах. Гипотезы описывают возможные связи между найденными действиями. Их нужно сверить с игровым процессом.')
    content.append(f'''<footer>{menu}<nav><a href="Концепт.json">Основания выводов · JSON</a><a href="Концепт.md" download>Редактируемый текст · Markdown</a></nav>
    <small>{h(s['file'])}　/　SHA-256 {h(s['sha256'][:16])}…</small></footer></main></body></html>''')
    (out/'Концепт.html').write_text(''.join(content),encoding='utf8',errors='replace')
    (out/'Концепт.md').write_text('\n'.join(plain)+'\n',encoding='utf8',errors='replace')

