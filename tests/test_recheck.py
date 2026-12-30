import unittest
from studio.recheck import add_checks


class RecheckTests(unittest.TestCase):
    def setUp(self):
        self.db = dict(items=[dict(id='01')], tables=[], studies=[],
                       design=dict(nodes=[dict(id=x,title=x) for x in ('a','b')], links=[]))
        self.c = {'from':'a','to':'b','title':'Покупка','why':'Запас снизился.',
                  'limit':'Сохранение не видно.', 'source':'Запись A', 'refs':['01'],
                  'pics':[dict(img=k,t=k,caption=k) for k in ('10','12')]}

    def test_compare(self):
        add_checks(self.db, [self.c])
        self.assertEqual(self.db['studies'][0]['entries'][0]['related'],'b')
        self.assertIn('12', self.db['design']['links'][0]['source'])
        self.assertEqual(self.db['tables'][0]['rows'][0]['Карточки'],'01')

    def test_motion(self):
        add_checks(self.db, [dict(self.c, motion=dict(file="clip",label="A 10–12"))])
        self.assertEqual(self.db['studies'][0]['entries'][0]['motion']['file'],'clip')

    def test_missing_evidence(self):
        for bad in (dict(limit=''),dict(refs=['02']),dict(to='a'),dict(targets=[['atlas',0]]),
                    dict(pics=self.c['pics'][:1]*2)):
            with self.assertRaises(ValueError):
                add_checks(self.db,[self.c,dict(self.c,**bad)])
            self.assertFalse(self.db['design']['links'])

