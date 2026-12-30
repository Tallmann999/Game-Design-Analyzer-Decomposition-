"""Compile the CDD and game-specific navigation for the local index."""
from pathlib import Path
from .common import IMG

CHAPTERS = {
    'overview': ('Обзор игры', 'Game Overview'),
    'visual': ('Визуальный стиль', 'Visual Appeal'),
    'innovation': ('Отличительные механики', 'Innovation'),
    'features': ('Игровые возможности', 'Gameplay Features'),
    'dynamics': ('Динамика игры', 'Game Dynamics'),
    'controls': ('Управление и интерфейс', 'Controlled Method'),
    'structure': ('Структура и прогресс', 'Game Structure'),
    'network': ('Сетевая и социальная игра', 'Network'),
    'team': ('Команда и разработка', 'Team & Development'),
    'marketing': ('Аудитория и продвижение', 'Marketing Information'),
}
PASSPORT = {'platform': 'Платформа', 'genre': 'Жанр', 'audience': 'Аудитория', 'licenses': 'Лицензии'}
# Known headings emitted by the existing importers or earlier reviews.
LEGACY = {
    'overview': ('Концепт', 'Идея', 'Обзор игры', 'High concept'),
    'visual': ('Визуальный стиль', 'Арт', 'Визуальный ряд'),
    'innovation': ('Принципы', 'Особенности', 'USP'),
    'features': ('Механики', 'Баланс и обратная связь', 'Звук'),
    'dynamics': ('Динамика', 'Левел-дизайн', 'Взаимодействия'),
    'controls': ('Управление', 'Интерфейс', 'UI и UX', 'HUD'),
    'structure': ('Прогрессия', 'Экономика', 'Монетизация', 'Прогрессия и стоимость'),
    'network': ('Сеть', 'Кооператив', 'Сетевая игра'),
    'team': ('Разработка', 'Что есть в проекте', 'Структура сцены'),
    'marketing': ('Мотивация', 'Аудитория'),
    'core': ('Core', 'Основной цикл', 'Основная механика', 'Игровой цикл', 'Цикл сессии', 'Core-механика'),
    'meta': ('Meta', 'Мета', 'Метаигра', 'Мета-механика', 'Мета-игра'),
}


def obj(value, field):
    if not isinstance(value, dict):
        raise ValueError(f'{field} должен быть объектом')
    return value


def array(value, field):
    if not isinstance(value, list):
        raise ValueError(f'{field} должен быть массивом')
    return value


def text(value, field):
    if not isinstance(value, str):
        raise ValueError(f'{field} должен быть текстом')
    return value.strip()


def illustrations(d):
    """References resolve only to report images. A review cannot introduce a URL."""
    frames, screens = d['frames'], d['screens']
    refs = {}
    for a in d['assets']:
        path = a.get('file', '')
        if Path(path).suffix.lower() in IMG:
            refs[a['id']] = dict(file=path, caption=a['name'], asset=a['id'])
    for s in screens:
        if Path(s['file']).suffix.lower() in IMG:
            refs[s['file']] = dict(file=s['file'], caption=s['name'])
    for f in frames:
        refs[f['id']] = dict(file=f['file'], frame=f['id'], time=f['time'],
                             caption=f.get('caption') or 'Кадр записи')
    # Prefer authored key frames. Separate the two moments on the time line.
    candidates = []
    if frames:
        marked = [f for f in frames if f.get('key') and f.get('caption')]
        keys = [f for f in frames if f.get('key')]
        first = (marked or keys or frames)[0]
        last = next((f for group in (marked, keys, frames)
                     for f in reversed(group) if f['file'] != first['file']), None)
        candidates.append(first['id'])
        if last:
            candidates.append(last['id'])
    candidates.extend(s['file'] for s in screens if s['file'] in refs)
    # Do not mistake a texture or an icon for a screenshot.
    candidates.extend(a['id'] for a in d['assets'] if a['id'] in refs
                      and a['kind'] in ('Снимки Studio', 'Кадры', 'UI и UX', 'Скриншоты'))
    return refs, candidates


def choose_images(group, refs, fallback):
    if group.get('images') is False:
        return []
    items = array(group.get('images', []), 'images')
    if len(items) > 2:
        raise ValueError('В разделе допускаются одна или две иллюстрации')
    chosen = []
    for item in items or fallback:
        raw = {'id': item} if isinstance(item, str) else obj(item, 'images[]')
        key = text(raw.get('id', ''), 'images[].id')
        if key not in refs:
            raise ValueError('Нет такого кадра, снимка или локального изображения в отчёте: ' + key)
        pic = refs[key].copy()
        if any(c['file'] == pic['file'] for c in chosen):
            continue
        pic['caption'] = text(raw.get('caption', ''), 'images[].caption') or pic['caption']
        chosen.append(pic)
        if len(chosen) == 2:
            break
    return chosen


def topics(d, review, frames, refs):
    tables = {}
    for i, table in enumerate(d['tables'], 1):
        # Reviewed tables precede imports, including any with the same title.
        if table['rows']:
            tables.setdefault(table['title'], (i, table))
    requested = review.get('topics')
    if requested is None:
        requested = [name for name, rows in review.get('tables', {}).items() if rows]
    result = []
    for item in array(requested, 'topics'):
        spec = {'table': item} if isinstance(item, str) else obj(item, 'topics[]')
        name = text(spec.get('table', ''), 'topics[].table')
        if name not in tables:
            raise ValueError('Для вкладки нужна непустая таблица: ' + name)
        index, table = tables[name]
        title = text(spec.get('title', name), 'topics[].title') or name
        if not title or any(
                x['title'] == title for x in result):
            raise ValueError('Нужно уникальное название тематической вкладки: ' + title)
        # Keep big registries on the balance page. The preview is bounded.
        is_map = bool(review.get('design')) and name == 'Карта игровых решений'
        preview = table['rows'] if is_map else table['rows'][:24]
        images = {v: refs[v] for row in preview for v in row.values()
                  if isinstance(v, str) and v in refs and v not in frames}
        result.append(dict(title=title, table=index, count=len(table['rows']),
                           summary=text(spec.get('summary', ''), 'topics[].summary'),
                           rows=preview, images=images))
    return result


def build_reader(d, review):
    """Keep author input in review.json and regenerate derived links on every render."""
    frames = {f['id'] for f in d['frames']}
    refs, fallback = illustrations(d)
    mapped = bool(review.get('design'))
    old = {key: [s for s in d['story'] if s['title'] in names] for key, names in LEGACY.items()}

    def blocks(value, key):
        selected = array(value, key) or ([] if mapped else old[key])
        rows = []
        for v in selected:
            row = obj(v, key)
            if not value:
                # The old story format accepted numeric sources and arbitrary extra fields.
                row = {k: str(row.get(k, '')) for k in ('title', 'text', 'source')}
            fields = {k: text(row.get(k, ''), key + '.' + k) for k in ('title', 'text', 'source', 'frame')}
            if not fields['text'] or not fields['source']:
                raise ValueError(f'{key} требует text и source')
            if fields['frame'] and fields['frame'] not in frames:
                raise ValueError('Не найден кадр ' + fields['frame'])
            if mapped and key in ('core', 'meta'):
                fields['node'] = row['node']
                if row.get('ref'):
                    fields['ref'] = row['ref']
            rows.append(fields)
        return rows

    concept = obj(review.get('concept', {}), 'concept')
    supplied = obj(concept.get('passport', {}), 'concept.passport')
    chapters = obj(concept.get('chapters', {}), 'concept.chapters')
    for section, allowed in ((supplied, PASSPORT), (chapters, CHAPTERS)):
        for unknown in section.keys() - allowed.keys():
            raise ValueError('Неизвестное поле CDD: ' + unknown)
    auto = dict(d.get('passport', {}))
    if any(s['kind'].startswith('Roblox') for s in d['sources']):
        auto.setdefault('platform', 'Roblox')
    passport = [[name, text(supplied.get(k, ''), 'passport.' + k) or auto.get(k) or 'Нет данных']
                for k, name in PASSPORT.items()]
    sections = [dict(name=name, en=en, blocks=blocks(chapters.get(k, []), k))
                for k, (name, en) in CHAPTERS.items()]
    overview = sections[0]['blocks']
    summary = text(concept.get('summary', ''), 'concept.summary')
    if not summary and overview:
        summary = overview[0]['text'].splitlines()[0]
        if len(summary) > 320:
            summary = summary[:317].rsplit(' ', 1)[0] + '…'
    if not summary:
        summary = 'Цель и правила игры пока не подтверждены. В отчёте собраны доступные материалы.'
    reader = {'concept': dict(title='Концепт', en='Game Concept', passport=passport, chapters=sections,
                              lead=text(concept.get('lead', ''), 'concept.lead') or 'Суть игры',
                              summary=summary, images=choose_images(concept, refs, fallback))}
    for key, title, en, empty in [
        ('core', 'Core-механика', 'Core loop', 'Цикл действий внутри попытки пока не установлен.'),
        ('meta', 'Мета-механика', 'Meta loop', 'Перенос прогресса между попытками не подтверждён.'),
    ]:
        group = obj(review.get(key, {}), key)
        steps = blocks(group.get('steps', []), key)
        if not group.get('steps') and len(steps) == 1:
            # The Roblox importer combines ordered loop entries into one paragraph.
            step = steps[0]
            lines = [line.strip() for line in step['text'].splitlines() if line.strip()]
            if len(lines) > 1 and step['title'] in ('Основной цикл', 'Метаигра'):
                steps = [dict(step, title='', text=line) for line in lines]
        if key == 'core' and not steps and not mapped:
            steps = [dict(title=f.get('state') or f['time'], text=' → '.join(filter(None,
                     [f.get('action'), f.get('result')])), source=f['time'], frame=f['id'])
                     for f in d['frames'] if f.get('action') and f.get('result')][:8]
        images = [s['frame'] for s in steps if s['frame']]
        reader[key] = dict(title=title, en=en, steps=steps,
                           lead=text(group.get('lead', ''), key + '.lead') or title,
                           summary=text(group.get('summary', ''), key + '.summary') or ('' if steps else empty),
                           images=choose_images(group, refs, images))
    reader['topics'] = topics(d, review, frames, refs)
    return reader
