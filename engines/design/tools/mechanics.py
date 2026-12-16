"""Static evidence for a concept and one independent document per mechanic."""
from collections import Counter, defaultdict
from pathlib import Path
import csv,html,io,json,re,hashlib
from mechanic_rules import RULES
import concept_book, concept_fields

MAX_EXPLICIT=600
MAX_RECORDS=190000
DANGEROUS=re.compile(r'passwo?rd|credentials?|keystore|secret|token|keychain|api.?key|\.env\b',re.I)
def clean(s,n=180):
    return ' '.join(str(s).replace('\0','').encode('utf-8','replace').decode().split())[:n]
def esc(s):
    return html.escape(str(s),quote=True)
def norm(s):
    s=re.sub(r'([A-ZА-ЯЁ])([A-ZА-ЯЁ][a-zа-яё])',r'\1 \2',s[:640])
    return re.sub(r'[\W_]+',' ',re.sub(r'([a-zа-яё0-9])([A-ZА-ЯЁ])',r'\1 \2',s)).lower().strip()
def cell(v):
    s=clean(v,800)
    return "'"+s if s.lstrip().startswith(('=','+','-','@')) else s
def simple(v):
    if isinstance(v,(str,float,int)):return clean(v,420)
    if isinstance(v,list):return ' → '.join(clean(x,120) for x in v[:8] if isinstance(x,(str,float,int)))
    if isinstance(v,dict):return ' · '.join(clean(k,40)+' = '+clean(x,90) for k,x in list(v.items())[:8] if isinstance(x,(str,float,int)) and not DANGEROUS.search(k))
    return ''

MECH_FIELDS={
 'description':('description','desc','описание','summary','effect description'),
 'action':('action','trigger','input','действие','ввод','триггер'),
 'response':('response','output','result','effect','результат','эффект','реакция'),
 'conditions':('requires','requirement','requirements','condition','conditions','unlock','условие','условия'),
 'cost':('cost','consume','цена','затраты','расход'),
 'reward':('rewards','reward','награда','награды'),
 'tuning':('parameters','balance','settings','настройки','параметры'),
 'failure':('failure','fail condition','on fail','ошибка','провал'),
 'layer':('layer','mechanic type','gameplay layer','слой','уровень механики'),
 'enabled':('enabled','active','активно','включено')}
MECH_KEYS={'mechanics','gameplay mechanics','game mechanics','gameplay systems','механики','игровые механики','механика','mechanic'}
def fields(d,spec):
    return {k:v for k,names in spec.items() for v in [next((simple(d[x]) for x in names if x in d and simple(d[x])),'')] if v}
class Study:
    def __init__(self):
        self.explicit={};self.concept={};self.custom={}
        self.cnt=Counter();self.sources=defaultdict(dict);self.totals=defaultdict(Counter)
        self.rules=[(r,re.compile(r['pattern'],re.I)) for r in RULES]
        self.direct=set()
        self.table_keys=set()
        self.quota=160000
    def add(self,category,value,desc,origin,ref=''):
        if not value or DANGEROUS.search(str(value)[:360]):return
        if self.cnt['seen']>=MAX_RECORDS:self.cnt['limit']+=1;return
        self.cnt['seen']+=1
        key=norm(str(value))
        if not key:return
        matched=False
        for rule,rx in self.rules:
            if not rx.search(key):continue
            matched=True
            uid=rule['id']
            self.totals[uid][category]+=1
            rows=self.sources[uid].setdefault(category,[])
            if len(rows)<4:
                row=dict(label=clean(desc,240),source=clean(origin,300),link=ref)
                if row not in rows:rows.append(row)
        if not matched and category in ('Файлы проекта','Объекты Unity','Имена Unity','Поля JSON'):
            # Retain mechanics with developer-defined names outside the vocabulary.
            raw=str(value).replace('\\','/').rsplit('/',1)[-1]
            stem=norm(Path(raw).stem)
            special=re.fullmatch(r'(.{2,90}?) (?:mechanic|механика)(?: controller| system| config)?',stem)
            lead=re.fullmatch(r'(?:mechanic|механика) (.{2,90})',stem)
            name=(special or lead).group(1) if special or lead else ''
            if not name or name in ('base','core','meta','main','primary','основная','главная','мета','базовая','game','gameplay','abstract','generic','common','test','manager','system','config'):return
            if len(self.custom)>=300 and name not in self.custom:
                self.cnt['custom_limit']+=1;return
            uid='custom_'+hashlib.sha256(name.encode()).hexdigest()[:14]
            self.custom[name]=uid
            self.totals[uid][category]+=1
            rows=self.sources[uid].setdefault(category,[])
            if len(rows)<4:rows.append(dict(label=clean(desc,240),source=clean(origin,300),link=ref))
    def stated(self,obj,fallback,where,ref):
        if len(self.explicit)>=MAX_EXPLICIT:
            self.cnt['explicit_limit']+=1;return
        if isinstance(obj,dict):d={norm(str(k)):v for k,v in obj.items() if not DANGEROUS.search(str(k))}
        else:d={'name':obj} if not fallback else {'description':obj}
        title=next((simple(d[k]) for k in ('mechanic','механика','name','title','название','id','key','type') if k in d and simple(d[k])),fallback)
        if not title or DANGEROUS.search(title):return
        title=clean(title,130)
        given=fields(d,MECH_FIELDS)
        for flag,layer in [('is core','core'),('is meta','meta')]:
            if str(d.get(flag,'')).lower() in ('true','1','да'):given['layer']=layer
        if not given.get('layer') and norm(str(d.get('type',''))) in ('core','meta','core mechanic','meta mechanic'):
            given['layer']=norm(str(d['type']))
        skip={k for group in MECH_FIELDS.values() for k in group}|{'is core','is meta'}
        extra=[clean(k,45)+' = '+simple(v) for k,v in d.items() if k not in skip|{'id'} and isinstance(v,(int,float))]
        if extra:given['tuning']=' · '.join(filter(None,[given.get('tuning'),*extra[:12]]))[:480]
        key=norm(title);identity=(key,clean(d.get('id','')),json.dumps(given,sort_keys=True,ensure_ascii=False))
        if identity in self.explicit:return
        matches=[rule for rule,rx in self.rules if rx.search(key)]
        code=norm(str(d.get('id',''))).replace(' ','_')
        if not matches:matches=[rule for rule,_ in self.rules if rule['id']==code]
        default=matches[0] if len(matches)==1 else {}
        if default:self.direct.add(default['id'])
        uid='m_'+hashlib.sha256(repr(identity).encode()).hexdigest()[:14]
        self.explicit[identity]=dict(id=uid,title=title,group=clean(d.get('group') or d.get('группа') or default.get('group') or 'Описано в проекте',80),
            status='Запись проекта',declared=True,given=given,source=clean(where,300),ref=ref,
            rule=default.get('id',''),key=clean(d.get('id',''),100))
    def parse(self,data,name,ref):
        doc=norm(Path(name).stem)
        def walk(v,path,depth):
            if depth>9 or self.quota<=0:return
            self.quota-=1
            if isinstance(v,dict):
                d={norm(k):value for k,value in v.items() if isinstance(k,str) and not DANGEROUS.search(k)}
                concept_fields.collect(self.concept,d,doc,name,ref,path,depth)
                for k,x in d.items():
                    q=path+'/'+k
                    if (len(self.table_keys)<30000 and (name,k) not in self.table_keys
                        and 2<len(k)<110 and k not in MECH_KEYS and not k.isdecimal()):
                        self.table_keys.add((name,k))
                        self.add('Поля JSON',k,clean(q,240),name,ref)
                    if k in MECH_KEYS:
                        extract(x,q)
                    elif isinstance(x,(dict,list)):
                        walk(x,q,depth+1)
            elif isinstance(v,list):
                for i,x in enumerate(v):
                    if self.quota<=0:break
                    if isinstance(x,(list,dict)):walk(x,path+'/'+str(i),depth+1)
        def extract(v,path):
            if isinstance(v,dict) and not any(norm(k) in ('name','id','title','название','type','механика','mechanic') for k in v):
                for k,x in list(v.items())[:MAX_EXPLICIT+1]:
                    if not DANGEROUS.search(k):self.stated(x,clean(k),name+path+'/'+k,ref)
            else:
                for i,x in enumerate((v if isinstance(v,list) else [v])[:MAX_EXPLICIT+1]):
                    self.stated(x,'',name+path+'/'+str(i),ref)
        if doc in MECH_KEYS and (isinstance(data,list) or isinstance(data,dict) and not MECH_KEYS.intersection(norm(k) for k in data)):extract(data,'')
        else:walk(data,'',0)
    def tables(self,out,files,rows):
        texts=[(r[0],r[2]) for r in files if len(r)>=3 and r[2].startswith('text/')]
        texts.extend((r[3] or r[2],r[4]) for r in rows if r[1]=='TextAsset' and r[4].startswith('text/'))
        budget=80*1024**2
        for name,ref in sorted(texts,key=lambda t:not bool(re.search(r'mechanic|concept|gameplay|механик|концепт',t[0],re.I))):
            if DANGEROUS.search(name):continue
            if not re.fullmatch(r'text/[\w-]+\.txt',ref):continue
            try:
                file=out/ref;size=file.stat().st_size
                if size>min(12*1024**2,budget):self.cnt['skipped']+=1;continue
                budget-=size
                text=file.read_text('utf-8-sig').strip()
                if text.startswith(('{','[')):
                    self.parse(json.loads(text),name,ref)
                elif '\n' in text and re.search(r'\.(?:csv|tsv)$|mechanic|механик',name,re.I):
                    sep=max(';\t,',key=text.partition('\n')[0].count)
                    for i,d in enumerate(csv.DictReader(io.StringIO(text),delimiter=sep)):
                        if i>=30000:break
                        if norm(Path(name).stem) in MECH_KEYS or any(norm(k) in ('mechanic','механика') for k in d if k):
                            self.stated({k:v for k,v in d.items() if k},'',name+' / '+str(i+2),ref)
                        if i==0:
                            for k in d:
                                if k and not DANGEROUS.search(k):self.add('Поля таблиц',k,k,name,ref)
            except (OSError,ValueError,TypeError,RecursionError,csv.Error,AttributeError):continue
    def finish(self):
        found=list(self.explicit.values())
        for rule,_ in self.rules:
            k=rule['id']
            if k in self.direct or not self.totals[k]:continue
            found.append(dict(id=k,group=rule['group'],title=rule['title'],rule=k,status='Гипотеза',declared=False,given={},source='',ref='',key=''))
        stated_names={norm(m['title']) for m in found}
        for name,k in self.custom.items():
            if name in stated_names:continue
            found.append(dict(id=k,group='Собственные механики проекта',title=name.capitalize(),rule=k,status='Гипотеза',declared=False,given={},source='',ref='',key=''))
        for m in found:
            rule=next((r for r,_ in self.rules if r['id']==m['rule']),{})
            m['examples']=self.sources.get(m['rule'],{})
            m['counts']=dict(self.totals.get(m['rule'],{}))
            m['template']={k:rule.get(k,'') for k in ('action','response','tuning','check')}
            m['file']='Механики/'+m['id']+'.html'
        return sorted(found,key=lambda m:(not m['declared'],-len(m['examples']),-sum(m['counts'].values()),m['title'].casefold()))

LABELS={'description':'Описание','action':'Действие или условие запуска','response':'Результат','conditions':'Условия','cost':'Расход','reward':'Награда','failure':'При неудаче','tuning':'Параметры','enabled':'Признак активности','layer':'Место в игровом цикле'}
def page(out,summary,filename,label,title,body,script=''):
    p='../' if '/' in filename else ''
    nav=[('Концепт.html','Концепт'),('index.html','Галерея' if summary['previewEnabled'] else 'Данные'),('Механики.html','Механики'),('design.html','Игровые системы')]
    if summary['previewEnabled']:nav.extend([('Экран и зоны.html','Экран и зоны'),('Данные.html','Данные')])
    menu='<nav>'+''.join(f'<a href="{p}{url}">{name}</a>' for url,name in nav)+'</nav>'
    css=Path(__file__).with_name('gamebook.css').read_text('utf8')
    content=f'''<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline';style-src 'unsafe-inline'; base-uri 'none'">
<title>{esc(title)} · {esc(summary["file"])}</title><style>{css}</style></head>
<body><header><div class="box">{menu}<div class="label">{esc(label)}</div><h1>{esc(title)}</h1><p>{esc(summary["file"])}</p></div></header>
<main>{body}<footer>{menu}<p><small>Атлас {summary["toolVersion"]} · SHA-256 {summary["sha256"][:16]}… · Локальный анализ без запуска игры</small></p></footer></main>{script}</body></html>'''
    (out/filename).write_text(content,encoding='utf-8',errors='replace')

def src(label,ref,up=''):
    if ref and re.fullmatch(r'text/[\w-]+\.(txt|json)',ref):return f'<a href="{up}{ref}">{esc(label)}</a>'
    return esc(label)
def badge(m):
    return '<span class="tag'+('' if m['declared'] else ' guess')+'">'+m['status']+'</span>'
def details(out,summary,m,index,found):
    given=m['given'];model=m['template']
    body=[f'<h2>{esc(m["group"])}</h2>',badge(m)]
    if m['declared']:
        body.append('<section><h3>Что записано в проекте</h3>')
        if m['key']:body.append('<p><strong>ID</strong>　'+esc(m['key'])+'</p>')
        for key,text in given.items():body.append(f'<p><strong>{LABELS[key]}</strong>　{esc(text)}</p>')
        if not given:body.append('<p>Найдено название. Условия и результат в этой записи не указаны.</p>')
        body.append('<small>Источник　'+src(m['source'],m['ref'],'../')+'</small></section>')
    if model['action']:
        body.append('<h2>Как может работать механика</h2><p class="wide">Ниже приведена типовая модель для проверки. Условия конкретной игры могут отличаться.</p><div class="grid">')
        for k,t in [('action','01　Действие'),('response','02　Ответ игры'),('tuning','03　Баланс')]:
            body.append(f'<article><h3>{t}</h3><p>{esc(model[k])}</p></article>')
        body.append('</div>')
    elif not m['declared']:
        body.append('<section><h3>Что удалось установить</h3><p>Имя файла или объекта содержит явное обозначение механики. Какие действия запускают её, что меняется и какие параметры влияют на результат, в найденных записях не указано.</p></section>')
    if m['examples']:
        body.append('<h2>Следы в данных</h2><p>Показано до четырёх примеров каждого типа. Совпадения по словам могут относиться к отключённым системам.</p>')
        for category,items in m['examples'].items():
            body.append(f'<section><h3>{esc(category)} · {m["counts"][category]}</h3>')
            for r in items:
                body.append('<div>'+esc(r['label'])+'<br><small>'+src(r['source'],r['link'],'../')+'</small></div>')
            body.append('</section>')
    check=model['check'] or 'Воспроизведите событие, записанное в источнике. Зафиксируйте состояние до и после. Повторите при невыполненном условии и сравните результат.'
    body.append(f'<div class="note"><h3>Проверка в игре</h3><p>{esc(check)}</p></div><nav>')
    if index:body.append(f'<a href="{found[index-1]["id"]}.html">← Предыдущая</a>')
    body.append('<a href="../Механики.html">Все механики</a>')
    if index+1<len(found):body.append(f'<a href="{found[index+1]["id"]}.html">Следующая →</a>')
    body.append('</nav>')
    page(out,summary,m['file'],f'Механика {index+1:02d} / {len(found)}',m['title'],''.join(body))

FILTER="""<script>
const q=document.querySelector('input'),[group,state]=document.querySelectorAll('select');
function draw(){let n=0;for(let e of document.querySelectorAll('article')){
e.hidden=!!((group.value&&group.value!==e.dataset.g)||(state.value&&state.value!==e.dataset.s)||!e.textContent.toLowerCase().includes(q.value.toLowerCase().trim()));if(!e.hidden)n++}
document.querySelector('output').textContent='Найдено '+n}
q.oninput=state.onchange=group.onchange=draw;draw()
</script>"""
def catalog(out,s,found):
    count=s['mechanics']['declared']
    body=[f'<h2>Записей проекта {count} · гипотез {len(found)-count}</h2>',
        '<p class="wide">Откройте название механики для разбора действий, результата, баланса и проверки в игре. Прямая запись означает наличие описания в файле. Работа механики в текущей версии требует проверки.</p>',
        '<nav><a href="Механики.csv">Сводная таблица · CSV</a><a href="Механики.json">Источники и описания · JSON</a></nav>']
    if found:
        body.append('<div class="tools"><input type="search" aria-label="Поиск механик" placeholder="Поиск по названию или действию"><select aria-label="Группа"><option value="">Все группы</option>')
        for g in sorted(set(r['group'] for r in found)):body.append('<option>'+esc(g)+'</option>')
        body.append('</select><select aria-label="Тип источника"><option value="">Все источники</option><option>Запись проекта</option><option>Гипотеза</option></select><output></output></div><div class="grid">')
        for m in found:
            preview=m['given'].get('description') or m['given'].get('action') or m['given'].get('response')
            if not preview:preview=('Возможное действие — '+m['template']['action']) if m['template']['action'] else 'Найдено название механики. Подробности и источник доступны в карточке.'
            body.append(f'<article data-g="{esc(m["group"])}" data-s="{m["status"]}">{badge(m)}<h3><a href="{m["file"]}">{esc(m["title"])}</a></h3><p>{esc(preview)}</p><small>{esc(m["group"])} · '+(esc(m['source']) if m['declared'] else f'совпадений {sum(m["counts"].values())}')+'</small></article>')
        body.append('</div>')
    else:body.append('<section><h3>Не удалось распознать механики</h3><p>Названия, параметры и локализация не дали достаточных признаков. Если есть таблица механик, включите её в папку проекта в формате JSON или CSV.</p></section>')
    page(out,s,'Механики.html','Геймдизайн / 02','Каталог механик',''.join(body),FILTER if found else '')

def build(out,s,rows,nums,localized,files,log):
    st=Study()
    st.tables(out,files,rows)
    for group,name,path,title,value in nums:
        st.add('Числа из таблиц',name+' '+path+' '+title,(title+' · ' if title else '')+path+' = '+str(value),name)
    for group,key,a,b,i in localized:
        st.add('Локализация',key+' '+str(a)[:96]+' '+str(b)[:96],str(a)+' / '+str(b),key,s['localization'][i][1])
    for f in files:
        if DANGEROUS.search(f[0]) or re.search(r'(?:^|/)(?:META-INF|kotlin|androidx|google)/',f[0],re.I):continue
        if re.fullmatch(r'[\da-f]{20,}',Path(f[0]).stem,re.I):continue
        ref=f[2] if len(f)>2 and f[2].startswith('text/') else ''
        st.add('Файлы проекта',f[0],Path(f[0]).name,f[0],ref)
    for _,kind,title,path,ref in rows:
        if kind in ('GameObject','TextAsset'):st.add('Объекты Unity',title+' '+path,title or kind,path or kind,ref if ref.startswith('text/') else '')
        else:st.add('Графика и геометрия',title+' '+path,title or kind,path or kind)
    with (out/'objects.jsonl').open(encoding='utf8') as fp:
        for line in fp:
            if st.cnt['seen']>=MAX_RECORDS:st.cnt['limit']+=1;break
            if line.startswith(('["Sprite"','["MonoBehaviour"','["AnimationClip"','["AudioClip"')):
                kind,name,path,i,pid,_=json.loads(line)
                if name:st.add('Имена Unity',name,name,f'{kind} · {i}_{pid}')
    if st.cnt['limit'] or st.cnt['explicit_limit'] or st.cnt['custom_limit'] or st.cnt['skipped'] or st.quota<=0:
        log.append(['Механики','Часть записей не попала в поиск из-за лимита числа или размера таблиц. Подробности в Механики.json.'])
    found=st.finish()
    s['mechanics']=dict(count=len(found),declared=len(st.explicit),rules=len(RULES),signals=st.cnt['seen'])
    (out/'Механики').mkdir(exist_ok=True)
    (out/'Механики.json').write_text(json.dumps(dict(concept=st.concept,mechanics=found,stats=dict(st.cnt)),ensure_ascii=False,indent=1),encoding='utf8',errors='replace')
    with (out/'Механики.csv').open('w',encoding='utf-8-sig',newline='') as fp:
        wr=csv.writer(fp,delimiter=';')
        wr.writerow(['Механика','Группа','Основание','Описание из файла','Действие из файла','Результат из файла','Условия','Расход','Награда','Параметры','Типовое действие','Возможный ответ','Что настраивать','Как проверить','Источник','Документ'])
        for i,m in enumerate(found):
            g=m['given'];t=m['template']
            source=m['source'] or ' / '.join(v[0]['source'] for v in m['examples'].values())
            wr.writerow(map(cell,[m['title'],m['group'],m['status'],*[g.get(k,'') for k in ('description','action','response','conditions','cost','reward','tuning')],t['action'],t['response'],t['tuning'],t['check'],source,m['file']]))
            details(out,s,m,i,found)
    catalog(out,s,found)
    concept_book.build(out,s,found,st.concept,localized)

