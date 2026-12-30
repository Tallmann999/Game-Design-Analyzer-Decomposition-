"""Compile comparisons authored against identified video frames. No automatic inference."""
from .design import field, require

TITLE = 'Повторная проверка'


def add_checks(db, checks):
    if not checks:
        return
    require(isinstance(checks, list), 'checks должен быть списком')
    nodes = {n['id']: n for n in db['design']['nodes']}
    cards = {c['id'] for c in db['items']}
    groups = {g['id']: g for g in db['studies']}
    require('recheck' not in groups, 'Проверка уже добавлена')
    entries, rows, links = [], [], []
    for c in checks:
        require(isinstance(c, dict), 'Заполните проверку')
        title = field(c, 'title', TITLE)
        a, b = [field(c, k, title) for k in ('from','to')]
        require(a in nodes and b in nodes and a != b, title+' • укажите два разных узла')
        source = field(c, 'source', title)
        why, limit = [field(c, k, title) for k in ('why','limit')]
        pics = c.get('pics')
        require(isinstance(pics, list) and len(pics) >= 2, title+' • нужны два состояния')
        for p in pics:
            for k in ('img','t','caption'):
                field(p, k, title)
        require(len({p['img'] for p in pics}) >= 2, title+' • повтор кадра')
        require(len({p['caption'] for p in pics}) >= 2, title+' • одинаковые подписи')
        refs = c.get('refs', [])
        require(set(refs) <= cards, title+' • нет карточки')
        targets = c.get('targets', [])
        for k,j in targets:
            require(k in groups and isinstance(j,int) and 0 <= j < len(groups[k]['entries']), title+' • неверный переход')
        loc = source+' · '+' / '.join(p['t'] for p in pics)
        links.append({'from':a, 'to':b, 'why':why+' '+limit, 'source':loc})
        entries.append(dict(title=title, path=nodes[a]['title']+' → '+nodes[b]['title'],
                            text=why, limit=limit, source=loc, pics=pics, refs=refs,
                            node=a, related=b, targets=targets))
        if 'motion' in c:
            motion = c['motion']
            require(isinstance(motion,dict), title+' • укажите данные отрывка')
            for k in ('file','label'):
                field(motion,k,title)
            entries[-1]['motion'] = dict(motion)
        rows.append({'Проверка':title, 'Первое состояние':pics[0]['caption'],
                     'Последнее состояние':pics[-1]['caption'], 'Результат':why,
                     'Ограничение':limit, 'Источник':loc, 'Карточки':', '.join(refs)})
    db['design']['links'].extend(links)
    db['studies'].insert(0, dict(id='recheck',title=TITLE,entries=entries,
        lead='Сравните состояния по кадрам. Вывод ограничен указанным фрагментом записи.'))
    db['tables'].append(dict(title=TITLE,rows=rows))

