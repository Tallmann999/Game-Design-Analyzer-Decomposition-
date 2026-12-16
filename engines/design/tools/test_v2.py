"""Synthetic-only regression tests for the reusable, offline tool."""
from pathlib import Path
import contextlib,csv,io,json,sys,tempfile,unittest,zipfile,subprocess
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import atlas,options,folder_input,mechanics
from PIL import Image

def fixture(folder):
    folder.mkdir()
    (folder/'game.json').write_text(json.dumps({
        'gameName':'Синтетическая проверка','concept':'Тест структуры','coreLoop':['A','B','C'],
        'mechanics':[{'name':'Уникальный переключатель','action':'Ввод А','result':'Изменение Б','cost':2,'enabled':False},
                     {'name':'=3+2','description':'</script><img src=x>'}],
        'items':[{'name':'Test','price':40}]}),encoding='utf8')
    (folder/'mechanics.csv').write_text('name;trigger;result\nТестовая кнопка;клик;флаг\n',encoding='utf-8-sig')
    (folder/'hud.json').write_text(json.dumps({'screenWidth':960,'screenHeight':540,'screenshot':'hud.png','buttons':[
        dict(name='Тест',x=80,y=400),dict(name='Проверка',left=760,top=360,width=80,height=50),dict(name='Не включать',x=-1,y=45)]}),encoding='utf8')
    (folder/'stage.tmj').write_text(json.dumps({'type':'map','orientation':'orthogonal','width':16,'height':8,'tilewidth':32,'tileheight':32,'layers':[{'type':'tilelayer','name':'Ground','width':16,'height':8,'data':[int(i%5!=0) for i in range(128)]}]}),encoding='utf8')
    (folder/'InventoryPanel.cs').write_text('throw new Exception();',encoding='utf-8')
    (folder/'node_modules').mkdir()
    (folder/'node_modules'/'ignored.json').write_text('{}')
    for i in range(9):Image.new('RGBA',(40+i,50),(125,155+i*9,108,255)).save(folder/f'icon_{i}.png')
    Image.new('RGB',(960,540),(36,74,68)).save(folder/'hud.png')

class Tests(unittest.TestCase):
    def setUp(self):
        tmp=HERE.parent/'tmp'/'tests';tmp.mkdir(exist_ok=True,parents=True)
        self.temp=tempfile.TemporaryDirectory(dir=tmp)
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.folder=self.root/'Исходники'
        fixture(self.folder)
        self.out=self.root/'Результат'

    def read(self,name):return json.loads((self.out/name).read_text('utf-8'))

    def test_folder(self):
        before=atlas.filehash(self.folder)
        with contextlib.redirect_stdout(io.StringIO()):atlas.scan(self.folder,self.out)
        self.assertEqual(atlas.filehash(self.folder),before)
        s=self.read('summary.json')
        self.assertEqual(s['mechanics']['declared'],3)
        self.assertEqual(s['visual']['buttons'],2)
        self.assertEqual(s['visual']['images'],10)
        self.assertEqual(s['visual']['incomplete'],[],self.read('issues.json'))
        self.assertTrue(s['visual']['pdf'])
        self.assertGreaterEqual(s['visual']['plans'],1)
        self.assertNotIn('ignored.json',(self.out/'files.json').read_text('utf8'))
        data=self.read('Механики.json')
        self.assertEqual(data['concept']['Основной цикл']['text'],'A → B → C')
        self.assertTrue(any(not x['declared'] and 'Инвентар' in x['title'] for x in data['mechanics']))
        for row in data['mechanics']:
            body=(self.out/row['file']).read_text('utf8')
            self.assertNotIn('<img src=x>',body)
            if row['title']=='Уникальный переключатель':
                self.assertIn('Изменение Б',body);self.assertEqual(row['given']['cost'],'2')
        self.assertIn("'=3+2",(self.out/'Механики.csv').read_text('utf-8-sig'))
        screen=self.read('visual.json')['ui'][0]
        self.assertEqual(screen['controls'][1]['x'],800)
        self.assertEqual(screen['controls'][1]['y'],385)
        for r in [*self.read('visual.json')['maps'],screen]:
            with Image.open(self.out/r['file']) as im:self.assertEqual(im.size,(r['w'],r['h']))
        self.assertTrue((self.out/screen['marked']).is_file())
        self.assertTrue(options.ready(self.out,before,options.signature(True,{})))
        self.assertFalse(options.ready(self.out,before,options.signature(True,{'width':1000})))
        self.assertFalse(options.ready(self.out,before,options.signature(False,{})))
        (self.folder/'game.json').write_text('{}')
        self.assertNotEqual(before,atlas.filehash(self.folder))

    def test_text_without_visuals(self):
        src=self.root/'Проверка.zip'
        with zipfile.ZipFile(src,'w') as z:z.writestr('metadata.json',json.dumps({'mechanics':{'Свойство':{'trigger':'Касание'}}}))
        with contextlib.redirect_stdout(io.StringIO()):atlas.scan(src,self.out,False)
        self.assertEqual(self.read('summary.json')['mechanics']['declared'],1)
        self.assertTrue((self.out/'Механики.html').exists())
        self.assertFalse((self.out/'Экран и зоны.pdf').exists())
        self.assertFalse((self.out/'Ресурсы').exists())

    def test_no_signals(self):
        src=self.root/'x.json';src.write_text('{"id":"a"}')
        with contextlib.redirect_stdout(io.StringIO()):atlas.scan(src,self.out)
        self.assertEqual(self.read('summary.json')['mechanics']['count'],0)
        self.assertIn('Не удалось распознать',(self.out/'Механики.html').read_text('utf8'))
        self.assertEqual(self.read('visual.json')['maps'],[])
        self.assertEqual(self.read('visual.json')['ui'],[])

    def test_launcher(self):
        a=self.folder/'hud.png';b=self.folder/'hud.json';src=self.root/'Новый архив.zip'
        with zipfile.ZipFile(src,'w') as z:z.writestr('x.csv','name,price\nX,42')
        cmd=[sys.executable,'-I','-B','-X','utf8',str(HERE/'launch.py'),str(a),str(src),str(b),'--no-open','--out',str(self.out)]
        def run(*extra):
            r=subprocess.run(cmd+list(extra),capture_output=True,encoding='utf8',timeout=120)
            self.assertEqual(r.returncode,0,r.stdout+r.stderr)
            return r.stdout
        self.assertIn('Координат — 2',run())
        self.assertIn('сохранённый результат',run())
        self.assertIn('Результат_2',run('--fresh'))
        self.assertTrue((self.out/'index.html').is_file())
        self.assertTrue((self.root/'Результат_2'/'index.html').is_file())

    def test_independent_inputs(self):
        a=self.root/'a.json';a.write_text('{"mechanics":["UniqueA"]}')
        b=self.root/'b.json';b.write_text('{"mechanics":["UniqueB"]}')
        with contextlib.redirect_stdout(io.StringIO()):
            atlas.scan(a,self.out,False)
            atlas.scan(b,self.root/'second',False)
        self.assertNotIn('UniqueA',(self.root/'second'/'Механики.json').read_text('utf8'))
        self.assertNotIn('UniqueB',(self.out/'Механики.json').read_text('utf8'))

    def test_open_vocabulary_and_evidence(self):
        src=self.root/'signals.zip'
        with zipfile.ZipFile(src,'w') as z:
            z.writestr('scripts/ColorFluxMechanic.cs','')
            z.writestr('tables/crafting.json','{"crafting":{"recipeCost":12}}')
            z.writestr('input/DoubleJumpButton.png',b'')
            z.writestr('in/Механика_Слияние_облаков.gd','')
        with contextlib.redirect_stdout(io.StringIO()):atlas.scan(src,self.out,False)
        found={m['title']:m for m in self.read('Механики.json')['mechanics']}
        self.assertIn('Color flux',found)
        self.assertIn('Слияние облаков',found)
        ids={m['id'] for m in found.values()}
        self.assertIn('double_jump',ids)
        self.assertNotIn('jump',ids)
        self.assertTrue(all(not m['declared'] for m in found.values()))
        craft=next(m for m in found.values() if m['id']=='craft_recipe')
        self.assertIn('Числа из таблиц',craft['examples'])
        self.assertIn('Поля JSON',craft['examples'])
        self.assertEqual(len(mechanics.RULES),len(set(r['id'] for r in mechanics.RULES)))

if __name__=='__main__':unittest.main()

