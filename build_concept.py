"""Build the portable Studio panel from reviewed data and local A/B media."""
import argparse
import base64
import json
from pathlib import Path
import re
import sys
from check_design import check
from studio.common import ROOT, inside, load
from studio.design import require
from studio.recheck import add_checks


def encode(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(',', ':')).replace('<', r'\u003c')


def build(root, bundle, dest):
    check(root)
    package = load(bundle)
    db, files = package['db'], package['files']
    for k, item in files.items():
        require(re.fullmatch(r'[A-Za-z0-9_-]+', k) and k != '__proto__', 'Неверный ключ файла ' + k)
        mime, value = item
        require(mime in ('image/jpeg','image/webp','image/png','audio/wav','audio/mpeg','audio/ogg','video/mp4','video/webm'),
                f'Неизвестный формат {k}')
        if isinstance(value, dict):
            value = base64.b64encode(inside(bundle.parent, value['file']).read_bytes()).decode('ascii')
            files[k][1] = value
        require(value and base64.b64decode(value, validate=True), f'Нет данных {k}')
    db['design'] = load(root/'review.json')['design']
    db['reader'] = load(root/'data/story.json')['reader']
    db['reader'].pop('topics', None)
    for name in ('concept','core','meta'):
        db['reader'][name]['images'] = db['covers'].get(name, [])
    db['groupnames'] = list(dict.fromkeys(x['group'] for x in db['items']))
    for k in ('tables','report','extra','assets','frames'):
        db.setdefault(k, [])
    ids = {x['id'] for x in db['items']}
    nodes = {x['id'] for x in db['design']['nodes']}
    require(ids and ids == {c for n in db['design']['nodes'] for c in n.get('cards', [])}, 'Проверьте карту и ID карточек')
    for key in db.get('samples', {}).values():
        require(key in ids, f'Неизвестный пример {key}')
    def picture(p):
        require(p['img'] in files and files[p['img']][0].startswith('image/'), 'Нет изображения ' + p['img'])
    for item in db['items']:
        require(item.get('images') and item['frame'] in {f['id'] for f in db['frames']}, 'Проверьте кадр ' + item['id'])
        for key in item['images']:
            picture({'img':key})
    for p in db['frames'] + db['assets']:
        picture(p)
    for seq in [*db['covers'].values(), *db.get('stepPics',{}).values()]:
        for p in seq:
            if p: picture(p)
    for n in db['design']['nodes']:
        for p in n.get('pics', []): picture(p)
    add_checks(db, package.get('checks'))
    groups = set()
    for group in db['studies']:
        for row in group['entries']:
            if 'motion' in row:
                key = row['motion']['file']
                require(key in files and files[key][0].startswith('video/'), 'Нет видеоповтора '+key)
            for target, index in row.get('targets', []):
                require(any(t['id']==target and 0<=index<len(t['entries']) for t in db['studies']), 'Нет раздела или примера ' + target)
            for code in row.get('episodes', []):
                require(any(e.get('episode')==code for t in db['studies'] if t['id']=='episodes' for e in t['entries']), 'Нет эпизода ' + code)
    atlas = []
    for g in db['studies']:
        key = g['id']
        require(re.fullmatch('[a-z]+',key) and key not in groups and key != 'map' and g['entries'], 'Раздел ' + key)
        groups.add(key)
        for e in g['entries']:
            require(e['text'] and e['title'] and e['pics'], 'Нет наблюдения или иллюстрации')
            require(not e.get('node') or e['node'] in nodes, 'Узел ' + str(e.get('node')))
            require(set(e.get('refs',[])) <= ids, 'Неизвестная карточка ' + e['title'])
            for p in e['pics']: picture(p)
            if key == 'atlas':
                require(e.get('markers'), 'Нет разметки ' + e['title'])
            for x,y,w,h,title,meaning in e.get('markers', []):
                require(x>=0 and y>=0 and w>0 and h>0 and x+w<=100 and y+h<=100 and title and meaning,
                        'Неверная зона ' + e['title'])
                atlas.append({'Экран': e['title'], 'Момент': e['pics'][0]['t'], 'Элемент': title,
                              'Действие и отклик': meaning, 'x %':x, 'y %':y,'w %':w,'h %':h})
    require({'atlas','ui','systems'} <= groups, 'Проверьте разделы atlas, ui, systems')
    tables = {x['title']: x for x in db['tables']}
    for row in load(root/'data/tables.json'):
        if row['source'] == 'Анализ':
            tables[row['title']] = dict(title=row['title'], rows=load(inside(root,row['json'])))
    tables['Атлас интерфейса'] = dict(title='Атлас интерфейса', rows=atlas)
    if '15 вопросов об игре' in tables:
        tables['15 вопросов об игре']['rows'] = db['questions']
    db['tables'] = list(tables.values())
    start, tail = (ROOT/'web/concept.html').read_text(encoding='utf8').split('@@DB@@')
    html = start + encode(db) + tail.replace('@@FILES@@', encode(files))
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open('x', encoding='utf8') as fp:
        fp.write(html)
    check(root, dest)
    print(dest, '• экранов с разметкой', len(next(g for g in db['studies'] if g['id']=='atlas')['entries']),
          '• элементов', len(atlas))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('report',type=Path)
    parser.add_argument('bundle',type=Path)
    parser.add_argument('dest',type=Path)
    args = parser.parse_args()
    try:
        build(args.report,args.bundle,args.dest)
    except (ValueError, KeyError, TypeError, OSError) as exc:
        sys.exit('Ошибка сборки • ' + str(exc))
