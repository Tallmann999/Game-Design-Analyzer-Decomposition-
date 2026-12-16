import unittest

from studio.common import initial
from studio.reader import build_reader


class Reader(unittest.TestCase):
    def setUp(self):
        self.data = initial('Example')

    def test_no_media_or_metadata(self):
        reader = build_reader(self.data, {})
        self.assertEqual(list(reader), ['concept', 'core', 'meta', 'topics'])
        self.assertEqual(reader['concept']['images'], [])
        self.assertEqual(len(reader['concept']['passport']), 4)
        self.assertEqual(reader['topics'], [])
        self.assertIn('не подтверждён', reader['meta']['summary'])

    def test_legacy_and_manual_priority(self):
        self.data.update(sources=[dict(kind='Roblox Studio')], passport={'genre': 'Test'},
                         story=[dict(title=title, text=body, source=1)
                                for title, body in [('Идея', 'Цель'), ('Цикл сессии', 'Ход'),
                                                    ('Метаигра', 'Между партиями')]])
        reader = build_reader(self.data, {})
        self.assertIn('Цель', reader['concept']['summary'])
        self.assertEqual(reader['concept']['passport'][:2], [['Платформа', 'Roblox'], ['Жанр', 'Test']])
        self.assertEqual(reader['core']['steps'][0]['text'], 'Ход')
        self.assertEqual(reader['meta']['steps'][0]['text'], 'Между партиями')
        new = build_reader(self.data, {'concept': {'passport': {'genre': 'Edited'}},
                                       'core': {'steps': [dict(text='Действие', source='A')]}})
        self.assertEqual(new['concept']['passport'][1][1], 'Edited')
        self.assertEqual([x['text'] for x in new['core']['steps']], ['Действие'])

    def test_local_screens_and_assets(self):
        self.data['assets'] = [dict(id='A000001', file='media/icon.png', name='Star', kind='Иконки'),
                               dict(id='A000002', file='media/menu.jpg', name='Menu', kind='UI и UX')]
        self.data['screens'] = [dict(file='screen.png', name='Shot')]
        images = build_reader(self.data, {})['concept']['images']
        self.assertEqual([x['file'] for x in images], ['screen.png', 'media/menu.jpg'])
        self.assertFalse(build_reader(self.data, {'concept': {'images': False}})['concept']['images'])
        review = {'concept': {'images': [dict(id='A000002', caption='Options'), 'A000002']}}
        self.assertEqual([x['caption'] for x in build_reader(self.data, review)['concept']['images']], ['Options'])

    def test_annotated_video_fallback(self):
        self.data['frames'] = [dict(file=f'{i}.jpg', time=str(i), id=f'F{i:09d}',
                                    caption='Start' if i == 1 else '', key=i < 2)
                               for i in range(3)]
        self.data['frames'][1].update(action='Collect', result='+1')
        reader = build_reader(self.data, {})
        self.assertEqual(reader['concept']['images'][0]['frame'], 'F000000001')
        self.assertEqual(len(reader['concept']['images']), 2)
        self.assertEqual(reader['core']['images'][0]['caption'], 'Start')
        self.assertEqual(reader['core']['steps'][0]['text'], 'Collect → +1')

    def test_topic_order_limit_and_links(self):
        rows = [dict(n=i) for i in range(30)]
        self.data['tables'] = [dict(title=name, rows=rows) for name in ['B', 'A']]
        review = {'tables': {'A': rows, 'B': rows, 'C': []}}
        topics = build_reader(self.data, review)['topics']
        self.assertEqual([(t['title'], t['table']) for t in topics], [('A', 2), ('B', 1)])
        self.assertEqual(len(topics[0]['rows']), 24)
        self.assertEqual(topics[0]['count'], 30)
        review['topics'] = ['B', {'table': 'A', 'title': 'New'}]
        self.assertEqual([t['title'] for t in build_reader(self.data, review)['topics']], ['B', 'New'])
        review['topics'] = []
        self.assertFalse(build_reader(self.data, review)['topics'])

    def test_invalid_references_and_fields(self):
        for review in [{'concept': {'images': ['https://example.org/a.png']}},
                       {'concept': {'images': ['x', 'y', 'z']}},
                       {'concept': {'chapters': {'typo': []}}},
                       {'core': {'steps': [dict(text='X', source='S', frame='F000000100')]}},
                       {'meta': {'steps': [dict(text='X')]}},
                       {'topics': ['Missing']}]:
            with self.subTest(review=review), self.assertRaises(ValueError):
                build_reader(self.data, review)
