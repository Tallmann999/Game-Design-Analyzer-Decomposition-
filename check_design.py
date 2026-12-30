"""Read-only final check for a reviewed report and optional portable HTML."""
import argparse
import json
from pathlib import Path
import re
import sys

from studio.common import load, inside
from studio.design import compile_design, require, MAP, EDGES, FLOW
from studio.reader import CHAPTERS


def check_portable(page, reader, model):
    # Parse the literal only. Never run code from a report.
    html = page.read_text(encoding='utf-8-sig')
    match = re.search(r'\bconst\s+db\s*=\s*(?=\{)', html)
    require(match, 'Нужен формат Studio с const db = {…}. Проверьте другой формат вручную.')
    db = json.JSONDecoder().raw_decode(html, match.end())[0]
    items = {x['id']: x for x in db['items']}
    require(len(items) == len(db['items']), 'Повтор карточки в HTML')
    mapped = {c for n in model['nodes'] for c in n.get('cards', [])}
    require(mapped == items.keys(), 'Разные ID карточек в HTML и карте: ' + str(mapped ^ items.keys()))
    for key in ('concept', 'core', 'meta'):
        expected, actual = reader[key], db['reader'][key]
        for prop in ('summary', 'lead', 'steps', 'chapters', 'passport'):
            require(expected.get(prop) == actual.get(prop), f'HTML изменил {key}.{prop}')
        for step in actual.get('steps', []):
            if step.get('ref'):
                require(step['ref'] in items, f"Нет карточки {step['ref']}")
    by_name = {t['title']: t['rows'] for t in db['tables']}
    for name in (MAP, EDGES, FLOW):
        if name in model['tables']:
            require(by_name.get(name) == model['tables'][name], 'Пропала или обрезана таблица ' + name)
    require(len(db.get('questions', [])) == 15, 'Проверьте 15 вопросов о мотивации')
    media = dict(re.findall(r'"([\w-]+)"\s*:\s*\[\s*"(audio|video)/[^"]+"\s*,\s*"[A-Za-z0-9+/]{20}', html))
    missing = [f'{key}.{part}' for key, x in items.items() for part in ('video','a','b')
               if media.get(x.get(part)) != ('video' if part == 'video' else 'audio')]
    require(not missing, 'Нет встроенного видео или звука A/B: ' + ', '.join(missing))


def check(root, page=None):
    raw = load(root/'review.json')
    story = load(root/'data/story.json')
    require(raw and story, 'Нужны review.json и data/story.json после --render')
    require(raw.get('design'), 'Карта не заполнена. Это черновик или отчёт прежнего формата.')
    compiled = compile_design(raw, {f['id'] for f in story['frames']})
    reader = story['reader']
    concept = raw['concept']
    for key in ('lead','summary'):
        require(concept.get(key, '').strip() and concept[key].strip() == reader['concept'][key],
                'Проверьте concept.' + key)
    require(concept.get('chapters', {}).get('overview'), 'Нет обзора с источником')
    require(len(reader['concept']['chapters']) == len(CHAPTERS), 'Нарушена структура CDD')
    for key in ('core','meta'):
        group = compiled[key]
        steps = group['steps']
        require(group['summary'].strip() == reader[key]['summary'], f'Повторите сборку {key}')
        require(len(steps) == len(reader[key]['steps']), f'Другая длина {key}')
        for i, (src, dst) in enumerate(zip(steps, reader[key]['steps']), 1):
            for prop in ('title','node','source','text','frame','ref'):
                require(src.get(prop, '').strip() == dst.get(prop, ''), f'Расхождение {key} {i} • {prop}')
        if not steps:
            require(raw.get('limits'), f'Объясните пробел {key} в summary и limits')
    tables = {t['title']: t for t in load(root/'data/tables.json') if t['source'] == 'Анализ'}
    generated = {}
    for name, rows in compiled['tables'].items():
        if rows:
            require(name in tables and load(inside(root,tables[name]['json'])) == rows, 'Обновите таблицу ' + name)
            generated[name] = rows
    if page:
        check_portable(page, reader, dict(nodes=raw['design']['nodes'], tables=generated))
    return len(raw['design']['nodes']), len(generated.get(EDGES, [])), len(generated.get(FLOW, []))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('report', type=Path)
    parser.add_argument('--html', type=Path, help='Дополнительно сверить автономный Концепт.html Studio с A/B')
    args = parser.parse_args()
    try:
        counts = check(args.report, args.html)
    except (ValueError, KeyError, TypeError, OSError, AttributeError) as err:
        sys.exit('Проверка не пройдена • ' + str(err))
    print('Проверены узлы, связи и шаги •', *counts)
    print('Вручную проверьте смысл переходов, кадры, воспроизведение и ограничения источников.')


if __name__ == '__main__':
    main()
