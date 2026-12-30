import unittest

from studio.common import initial
from studio.design import compile_design, MAP, EDGES, FLOW
from studio.reader import build_reader
from studio.publish import add_review


class Design(unittest.TestCase):
    def setUp(self):
        self.rev = dict(design=dict(nodes=[
            dict(id='gate', kind='mechanic', scope='core', title='Ворота', effect='Открыты',
                 cards=['01'], source='A 00:01', status='observed'),
            dict(id='key', kind='system', scope='meta', title='Ключи', effect='Запас',
                 cards=['02'], source='B 00:04', status='partial')],
            links=[{'from':'key','to':'gate','why':'Ключи дают доступ','source':'A 00:01'}]),
            core=dict(summary='Вход', steps=[dict(node='gate', ref='01', title='Открыть',
                before='Закрыто', action='E', result='Открыто', next='Вход доступен', source='A 00:01')]),
            meta=dict(summary='Нет данных о следующем входе'), limits=['Конец записи'])

    def test_explicit_and_unconfirmed(self):
        data = initial('G')
        data['story'] = [dict(title='Метаигра',text='Удар',source='B')]
        model = compile_design(self.rev,set())
        add_review(data,model,None)
        result = build_reader(data,model)
        self.assertEqual(result['meta']['steps'], [])
        step = result['core']['steps'][0]
        self.assertEqual((step['node'],step['ref']), ('gate','01'))
        self.assertIn('Вход доступен',step['text'])
        self.assertEqual([x['title'] for x in result['topics']], [MAP,EDGES,FLOW])
        self.assertNotIn('text',self.rev['core']['steps'][0])

    def test_reject_incompatible_link(self):
        step = self.rev['core']['steps'][0]
        for patch in [dict(ref='02'),dict(node='key',ref='02'),dict(node='invalid'),
                      dict(result=''),dict(frame='F9')]:
            self.rev['core']['steps'][0] = dict(step, **patch)
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                compile_design(self.rev,set())

    def test_direction(self):
        a,b = self.rev['design']['nodes']
        self.rev['design']['links'].append({'from':'gate','to':'key','why':'Возврат','source':'B'})
        self.assertEqual(len(compile_design(self.rev,set())['tables'][EDGES]),2)
        a['parents']=['key']
        b['parents']=['gate']
        with self.assertRaises(ValueError):
            compile_design(self.rev,set())

    def test_invalid_nodes(self):
        a,b = self.rev['design']['nodes']
        for patch in [dict(cards=['01']),dict(parents=['X']),dict(id='gate'),dict(status='?')]:
            self.rev['design']['nodes'][1] = dict(b, **patch)
            with self.assertRaises(ValueError):
                compile_design(self.rev,set())
