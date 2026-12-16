"""Independent synthetic checks for the 2.1 concept generation."""
from pathlib import Path
import contextlib,io,json,sys,tempfile,unittest
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import atlas,options
from mechanics import Study
from concept_analysis import assemble

def study(doc,name='game.json',files=()):
    s=Study()
    s.parse(doc,name,'text/file_000001.txt')
    for f in files:s.add('Файлы проекта',f,f,f)
    return assemble(s.finish(),s.concept)

class Concept(unittest.TestCase):
    def test_nested_gdd(self):
        r=study({'concept':{'role':'Садовник','pitch':'Развести сад',
            'core':{'action':'Посадить росток','result':'Изменился участок','loop':['Выбрать','Посадить','Полить']},
            'meta':{'goal':'Собрать коллекцию','mechanic':'Новые семена','loop':['Получить семена','Открыть растение']}}},'settings.json')
        self.assertEqual(r['idea']['text'],'Развести сад')
        for s in ('Посадить росток','Изменился участок'):self.assertIn(s,r['core']['text'])
        self.assertEqual('Новые семена',r['meta']['text'])
        self.assertEqual('Выбрать → Посадить → Полить',r['loop']['text'])
        self.assertEqual('Получить семена → Открыть растение',r['metaLoop']['text'])

    def test_evidence_not_inferred_from_one_file(self):
        r=study({'crafting':{},'resourceGathering':{},'hungerBar':{}},'economy.json')
        self.assertEqual('open',r['core']['kind'])
        self.assertEqual('open',study({},files=['SeasonPass.cs','ShopPrice.cs','DailyReset.cs'])['meta']['kind'])

    def test_derived_and_distinct(self):
        r=study({},files=['ResourceGathering.cs','Crafting.cs','HungerBar.cs','BuildPlacement.cs','BuildingUpgrade.cs'])
        self.assertEqual('inferred',r['core']['kind'])
        self.assertIn('потребност',r['core']['text'])
        self.assertIn('постройк',r['meta']['text'])
        self.assertEqual('inferred',r['metaLoop']['kind'])
        c=study({},files=['CardDraw.cs','CardCost.cs'])
        self.assertIn('карт',c['core']['text'])
        self.assertEqual('open',c['meta']['kind'])
        self.assertEqual(2,len(study({},files=['CardDraw.cs','CardCost.cs','RaceLaps.cs','VehicleSteering.cs'])['alternatives']))

    def test_explicit_and_disabled(self):
        r=study({'Основная механика':'Сочинять музыку','Мета-механика':'Расширять оркестр',
                 'механики':[{'name':'Устаревший режим','enabled':False,'layer':'core','action':'a','response':'b'}]},
                'концепт.json',['CardDraw.cs','CardCost.cs'])
        self.assertEqual(r['disabledCount'],1)
        self.assertEqual(r['examples'],[])
        self.assertEqual(r['core']['text'],'Сочинять музыку')
        self.assertEqual(r['meta']['text'],'Расширять оркестр')

    def test_resource_bridge(self):
        inputs=[{'name':'Задание','layer':'core','reward':'Жетоны'},{'name':'Мастерская','layer':'meta','cost':'жетоны'}]
        self.assertEqual(study({'mechanics':inputs})['connection']['kind'],'inferred')
        inputs[1]['cost']='Камни'
        self.assertIsNone(study({'mechanics':inputs})['connection'])
        self.assertEqual(study({'coreMetaLink':'Вклад','mechanics':inputs})['connection']['text'],'Вклад')

    def test_provenance(self):
        self.assertEqual({},study({'name':'Предмет','description':'Только предмет','meta':{'author':'demo'}},'items.json')['fields'])
        self.assertNotIn('secret',str(study({'gameName':'Сад','concept':{'password':'secret'}})['fields']))
        data=study({'coreMechanic':'Выбрать ряд','metaMechanic':'Собрать набор'})
        self.assertEqual(data['core']['kind'],'project')
        self.assertEqual(data['meta']['kind'],'project')
        self.assertFalse(data['examples'])

    def test_outputs_and_cache(self):
        base=HERE.parent/'tmp'/'tests';base.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=base) as tmp:
            src=Path(tmp)/'game.json';out=Path(tmp)/'out'
            src.write_text(json.dumps({'gameName':'<test>','concept':'<script>test</script>','coreLoop':['A','B'],'metaLoop':['C','D']}),encoding='utf8')
            with contextlib.redirect_stdout(io.StringIO()):atlas.scan(src,out,False)
            for ext in ['html','md','json']:self.assertTrue((out/f'Концепт.{ext}').is_file())
            html=(out/'Концепт.html').read_text('utf8')
            self.assertNotIn('<script>',html)
            self.assertIn('Основная механика · Core',html)
            self.assertIn('Мета-механика · Meta',html)
            self.assertTrue(options.ready(out,atlas.filehash(src),options.signature(False,{})))
            summary=json.loads((out/'summary.json').read_text('utf8'))
            summary['toolVersion']='2.0.0'
            (out/'summary.json').write_text(json.dumps(summary),encoding='utf8')
            self.assertFalse(options.ready(out,atlas.filehash(src),options.signature(False,{})))

if __name__=='__main__':unittest.main()

