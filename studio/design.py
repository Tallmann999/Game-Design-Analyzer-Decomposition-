"""Compile an authored design map into the ordinary reader and export tables."""
from collections import Counter

KINDS = {'feature': 'Игровая возможность', 'system': 'Система',
         'mechanic': 'Механика', 'technique': 'Приём'}
STATUS = {'observed': 'Наблюдение', 'partial': 'Частично', 'inferred': 'Гипотеза',
          'configured': 'Из проекта', 'calculated': 'Расчёт'}
SCOPE = {'core': 'Попытка', 'meta': 'Развитие', 'both': 'Связь циклов', 'context': 'Контекст'}
MAP, EDGES, FLOW = 'Карта игровых решений', 'Связи систем', 'Шаги и последствия'


def require(ok, message):
    if not ok:
        raise ValueError(message)


def field(obj, key, where):
    value = obj.get(key)
    require(isinstance(value, str) and value.strip(), f'{where} • требуется {key}')
    return value.strip()


def array(obj, key):
    value = obj.get(key, [])
    require(isinstance(value, list), f'{key} должен быть массивом')
    return value


def compile_design(review, frames):
    """No guessing from prose, list position or imported story. Leave legacy reports intact."""
    design = review.get('design')
    if design is None or design == {}:
        return review
    require(isinstance(design, dict), 'design должен быть объектом')
    nodes, cards, parents = {}, {}, {}
    rows, edges, flow = [], [], []
    for n in array(design, 'nodes'):
        require(isinstance(n, dict), 'Ожидался объект в design.nodes')
        key = field(n, 'id', 'design.nodes')
        require(key not in nodes, f'Повтор ID {key}')
        nodes[key] = n
        for prop, choices in [('kind', KINDS), ('scope', SCOPE), ('status', STATUS)]:
            require(field(n, prop, key) in choices, f'{key} • неверное поле {prop}')
        for prop in ('title', 'effect', 'source'):
            field(n, prop, key)
        for ref in array(n, 'cards'):
            require(isinstance(ref, str) and ref.strip() and ref not in cards,
                    f'{key} • неверный или повторный ID карточки {ref}')
            cards[ref] = key
        parents[key] = array(n, 'parents')
        frame = n.get('frame', '')
        require(not frame or frame in frames, f'{key} • неизвестный кадр {frame}')
        rows.append({'ID': key, 'Тип': KINDS[n['kind']], 'Название': n['title'],
                     'Масштаб': SCOPE[n['scope']], 'Что меняется': n['effect'],
                     'Основание': STATUS[n['status']], 'Источник': n['source'], 'Кадр': frame,
                     'Карточки': ', '.join(n.get('cards', []))})
    require(nodes, 'Заполните design.nodes или оставьте design пустым для черновика')
    done, stack = set(), set()

    def visit(key):
        require(key not in stack, f'Цикл вложенности у {key}')
        if key in done:
            return
        stack.add(key)
        for p in parents[key]:
            require(isinstance(p, str) and p in nodes, f'{key} • отсутствует родитель {p}')
            visit(p)
            edges.append({'Откуда': key, 'От': nodes[key]['title'], 'Связь': 'входит в',
                          'Куда': p, 'К': nodes[p]['title'], 'Источник': nodes[key]['source']})
        stack.remove(key)
        done.add(key)

    for key in nodes:
        visit(key)
    for link in array(design, 'links'):
        require(isinstance(link, dict), 'Ожидался объект в design.links')
        a, b = [field(link, k, 'design.links') for k in ('from', 'to')]
        require(a in nodes and b in nodes, f'Неизвестный узел в связи {a} → {b}')
        edges.append({'Откуда': a, 'От': nodes[a]['title'], 'Связь': field(link, 'why', a),
                      'Куда': b, 'К': nodes[b]['title'], 'Источник': field(link, 'source', a)})
    result = dict(review)
    for scope in ('core', 'meta'):
        group = review.get(scope, {})
        require(isinstance(group, dict), scope + ' должен быть объектом')
        steps = []
        field(group, 'summary', scope)
        for i, step in enumerate(array(group, 'steps'), 1):
            where = f'{scope} • шаг {i}'
            require(isinstance(step, dict), where)
            key = field(step, 'node', where)
            require(key in nodes, f'{where} • неизвестный узел {key}')
            node = nodes[key]
            require(node['scope'] in (scope, 'both'), f'{where} • неверный масштаб {key}')
            require(node['kind'] != 'technique', f'{where} • приём сам по себе не шаг цикла')
            ref = step.get('ref', '')
            if ref:
                require(isinstance(ref, str) and cards.get(ref) == key,
                        f'{where} • карточка {ref} не закреплена за {key}')
            title, before, action, after, why, source = [
                field(step, k, where) for k in ('title', 'before', 'action', 'result', 'next', 'source')]
            frame = step.get('frame', '')
            require(not frame or frame in frames, f'{where} • нет кадра {frame}')
            status = step.get('status', node['status'])
            require(status in STATUS, f'{where} • неизвестный статус')
            # Keep the entire argument in text so a single-file reader can display it too.
            body = f'{before} → {action} → {after}\n{why}'
            if step.get('text'):
                body += '\n' + field(step, 'text', where)
            steps.append(dict(step, text=body, source=STATUS[status] + ' · ' + source))
            flow.append({'Цикл': scope, '№': i, 'Шаг': title, 'Узел': key, 'До': before,
                         'Действие': action, 'После': after, 'Что дальше': why, 'Карточка': ref,
                         'Кадр': frame, 'Основание': STATUS[status], 'Источник': source})
        result[scope] = dict(group, steps=steps)
    counts = Counter(n['kind'] for n in nodes.values())
    summary = ' · '.join(f'{name} — {counts[k]}' for k, name in KINDS.items() if counts[k])
    generated = {k: v for k, v in [(MAP, rows), (EDGES, edges), (FLOW, flow)] if v}
    tables = review.get('tables', {})
    require(not generated.keys() & tables.keys(), 'Имена таблиц карты зарезервированы')
    result['tables'] = {**generated, **tables}
    original = review.get('topics', [k for k, v in tables.items() if v])
    result['topics'] = [dict(table=k, summary=summary if k == MAP else '') for k in generated] + original
    return result
