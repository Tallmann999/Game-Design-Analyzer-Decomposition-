"""Build the design reading before presentation. All inference is local and labelled."""
from collections import defaultdict
import re
from concept_patterns import PATTERNS, META

def sentence(t):
    t=str(t).strip()
    return t+('.' if t and t[-1] not in '.!?…' else '')

def section(text,kind='project',links=(),sources=()):
    return dict(text=text,kind=kind,links=list(dict.fromkeys(links)),sources=list(dict.fromkeys(sources)))

def disabled(r):
    return str(r['given'].get('enabled','')).strip().casefold() in {'false','0','0.0','no','нет','выкл','выключено','off','disabled'}

def evidence(r):
    # A filename, its keys and its numerical fields are one source.
    if r['declared']:return {('record',r['id'])}
    sources=set()
    for category,rows in r.get('examples',{}).items():
        for sample in rows:
            src=sample.get('source','').casefold()
            if category=='Локализация':sources.add(('key',src))
            elif category in ('Имена Unity','Графика и геометрия','Объекты Unity'):
                sources.add(('unity',src if src not in ('gameobject','texture2d','mesh','sprite') else sample['label'].casefold()))
            elif src:sources.add(('file',src))
    return sources

def support(r):
    return (5 if r['declared'] else 0)+min(3,len(evidence(r)))+min(2,len(r['examples']))

def match(spec,index):
    items=[]
    for group in spec.split():
        valid=[index[key] for key in group.split('|') if key in index]
        if not valid:return None
        items.append(max(valid,key=support))
    sources=set().union(*(evidence(m) for m in items))
    if len(sources)<2:return None
    return (len(items)*3+sum(support(m) for m in items)/len(items),items)

def choose(index):
    matches=[]
    for p in PATTERNS:
        hit=match(p.needs,index)
        if hit:matches.append((p,hit[0],hit[1]))
    matches.sort(key=lambda hit:-hit[1])
    if not matches:return [],[]
    first=matches[0]
    keys={m['rule'] for m in first[2]}
    # Overlapping signals can describe adjacent stages in one loop.
    competitors=[m for m in matches[1:] if m[1]>=first[1]-1 and not keys.intersection(x['rule'] for x in m[2])]
    return [first],competitors[:1]

def authored(m):
    g=m['given']
    steps=[g[k] for k in ('action','response') if g.get(k)]
    return ' '.join(filter(None,[sentence(m['title']),sentence(g.get('description','')),sentence(' → '.join(steps))]))

def manual_role(r):
    v=str(r['given'].get('layer','')).casefold().replace('-',' ').replace('_',' ').strip()
    if v in ('core','core mechanic','core gameplay','основная','основная механика','ядро'):return 'core'
    if v in ('meta','meta mechanic','metagame','мета','мета механика','метаигра'):return 'meta'
    return ''

def bridge(direct,fields):
    if 'Связь циклов' in fields:
        return section(fields['Связь циклов']['text'],sources=['Связь циклов'])
    # Only use a shared, named resource from two separately assigned layers.
    # Matching the same number or generic action is not evidence of a transfer.
    for a in direct:
        if manual_role(a)!='core':continue
        reward=a['given'].get('reward','').strip()
        if len(reward)<3 or not any(c.isalpha() for c in reward):continue
        for b in direct:
            if manual_role(b)!='meta' or reward.casefold()!=b['given'].get('cost','').strip().casefold():continue
            text=(f'За действие «{a["title"]}» указана награда «{reward}». Тот же ресурс указан в расходах на «{b["title"]}». '
                  'Проверьте, можно ли потратить полученную награду на это улучшение и что после этого изменится в новой попытке.')
            return section(text,'inferred',[a['id'],b['id']])
    return None

def assemble(found,fields):
    rows=[r for r in found if not disabled(r)]
    direct=[r for r in rows if r['declared']]
    pair=[r for r in direct if r['given'].get('action') and r['given'].get('response')]
    catalog={r['id']:r for r in rows}
    idx={}
    for r in rows:
        key=r['rule']
        if key and (key not in idx or support(idx[key])<support(r)):idx[key]=r
    def val(k):return fields.get(k,{}).get('text','')
    def info(k):return section(val(k),sources=[k]) if val(k) else None
    def based(text,items,kind='inferred'):return section(text,kind,[m['id'] for m in items])
    def from_role(role):
        tagged=[m for m in direct if manual_role(m)==role]
        return based(' '.join(authored(m) for m in tagged[:3]),tagged[:3],'project') if tagged else None

    core=info('Основная механика') or from_role('core')
    cycle=info('Основной цикл')
    meta=info('Мета-механика') or from_role('meta')
    metacycle=info('Мета-цикл')
    concept=info('Замысел')
    choice=info('Выбор')
    tests=[];alternatives=[];trace=[]
    selected,competing=choose(idx)
    if core or cycle:
        selected=[];competing=[]
    if competing:
        for p,_,e in selected+competing:
            alternatives.append(based(p.title+'. '+p.idea,e))
        tests.append('Сравните два возможных цикла. Без какого из них невозможно выполнить обычную цель сессии? Отдельно проверьте, относятся ли они к разным режимам.')
    elif selected:
        p,_,items=selected[0]
        core=based(p.core,items)
        cycle=based(p.loop,items)
        if not concept and not any(val(k) for k in ('Роль игрока','Цель','Цель сессии')):concept=based(p.idea,items)
        if not choice:choice=based(p.choice,items)
        tests.append(p.test)
    if not core and cycle:
        steps=[x.strip() for x in cycle['text'].split('→') if x.strip()]
        # A recorded sequence alone does not identify a particular step as central.
        if len(steps)>1:
            core=section('В файле указан цикл из '+str(len(steps))+' шагов. Какой из них требует основного решения игрока, предстоит проверить.','open')
    if not core and not competing:
        playable=[m for m in pair if manual_role(m)!='meta' and m['rule'] not in
                  ('rewarded_ads','in_app_purchase','season_pass','login_streak','daily_reset','pity_counter','daily_tasks','merchant')]
        if len(playable)==1:
            m=playable[0]
            core=based(authored(m),[m])
            tests.append('Проверьте, повторяет ли игрок действие «'+m['title']+'» ради основной цели или оно встречается лишь в отдельном эпизоде.')
    if not cycle and core and core['links']:
        m=catalog[core['links'][0]]
        g=m['given']
        if g.get('action') and g.get('response'):
            cycle=based(g['action']+' → '+g['response'],[m],'fragment')
    if not concept:
        keys=[k for k in ('Роль игрока','Цель','Цель сессии','Особенность') if val(k)]
        if keys:
            starts={'Роль игрока':'Роль игрока — ','Цель':'Основная цель — ','Цель сессии':'За одну сессию нужно выполнить цель «','Особенность':'Игра выделяется следующей особенностью — '}
            concept=section(' '.join(sentence(starts[k]+val(k)+('»' if k=='Цель сессии' else '')) for k in keys),'summary',sources=keys)
        elif core and core['kind'] not in ('open','inferred'):
            concept=section('В центре игры — '+sentence(core['text']),'summary',core['links'],core['sources'])
        elif competing:concept=section('Найдены признаки нескольких игровых режимов. Чтобы определить главную задачу игрока, нужно сравнить их в обычной сессии.','open')
        elif cycle and cycle['kind']=='project':
            concept=section('Проект описывает такую последовательность действий. '+sentence(cycle['text']),'summary',sources=['Основной цикл'])
        elif core and core['kind']=='inferred':
            concept=section('Наиболее подробно описано действие «'+catalog[core['links'][0]]['title']+'». Его роль в общей цели игры требует проверки.','inferred',core['links'])
        else:concept=section('Файлы не объясняют, к какой цели стремится игрок. Определить главную идею по отдельным названиям ресурсов пока нельзя.','open')

    if not meta and not metacycle and not val('Сохраняется'):
        hits=[]
        for spec,title,explanation,loop,check in META:
            hit=match(spec,idx)
            if hit:hits.append((hit[0],hit[1],title,explanation,loop,check))
        if hits:
            _,items,title,explanation,loop,check=max(hits,key=lambda hit:hit[0])
            meta=based(title+'. '+explanation,items)
            metacycle=based(loop,items)
            tests.append(check)
    if not meta and val('Сохраняется'):
        meta=section('Между попытками сохраняется следующее. '+sentence(val('Сохраняется')),'summary',sources=['Сохраняется'])
    if not meta and metacycle:
        meta=section('В проекте описана последовательность развития между сессиями. Проверьте, какой её результат меняет условия следующей попытки.','summary',sources=['Мета-цикл'])
    if not meta:
        meta=section('Пока неизвестно, что переносится между сессиями. Наличие уровней, магазина или ежедневных наград само по себе этого не устанавливает.','open')
    if not core:
        core=section('Главное повторяемое действие не выделено. Сравните, какие решения игрок принимает несколько раз за обычную попытку.','open')

    focus=[*core['links'],*meta['links']]
    ordered=sorted(pair,key=lambda m:(m['id'] not in focus,not manual_role(m)))
    for m in ordered[:5]:
        g=m['given']
        trace.append(dict(id=m['id'],title=m['title'],parts={k:g[k] for k in ('conditions','action','cost','response','reward','failure') if g.get(k)}))
    if not any((choice,val('Вызов'),val('Последствия'))):
        tests.append('Остановитесь перед повторяемым действием. Назовите два возможных решения и сравните, что меняется сразу после каждого из них.')
    if not val('Завершение') or not val('Поражение'):
        tests.append('Сравните успешную и неудачную попытки. Запишите, когда игра подводит итог, куда возвращает игрока и что он теряет.')
    if meta['kind']!='inferred':
        tests.append('Завершите сессию и откройте игру снова. Сравните запас ресурсов, доступные действия и ближайшую цель. Какой прошлый выбор повлиял на новое решение?')
    return dict(idea=concept,core=core,loop=cycle,meta=meta,metaLoop=metacycle,connection=bridge(direct,fields),choice=choice,alternatives=alternatives,
                examples=trace,checks=tests,fields=fields,disabledCount=len(found)-len(rows))

