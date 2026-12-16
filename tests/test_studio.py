import json, tempfile, unittest, os, sys, struct, zipfile, subprocess, shutil
from pathlib import Path
from unittest.mock import patch
from demo import fixture,combined
from decompose import main
from studio.common import inside,load,save,ROOT,cell,rows,ROBLOX
from studio.places import attributes
from studio.package import mesh_glb
from studio.film import vk
import numpy as np

class Integration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # On Windows %TEMP% sits below hidden AppData. The folder scanner
        # deliberately excludes hidden trees. Use a visible project fixture.
        cls.temp=tempfile.TemporaryDirectory(dir=ROOT,prefix='test-gds-')
        cls.base=Path(cls.temp.name)/'Тест с пробелами'
        fixture(cls.base)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def build(self,name,*args):
        p=self.base
        return main([*map(str,args),'--out',str(p/name)])

    def verify(self,out):
        self.assertEqual({'index','audio','balance','assets'},{p.stem for p in out.glob('*.html')})
        for f in out.glob('*.html'):
            self.assertNotIn('@@',f.read_text(encoding='utf8'))
            self.assertTrue((out/'data'/(f.stem+'.js')).is_file())
        for table in load(out/'data/tables.json'):
            self.assertEqual(len(load(inside(out,table['json']))),table['count'])
            self.assertTrue(inside(out,table['csv']).is_file())
        for items in load(out/'data/catalog.json').values():
            for a in items:
                for k in ('preview','file'):
                    if a.get(k):self.assertTrue(inside(out,a[k]).is_file())
        data=load(out/'data/story.json')
        self.assertEqual(list(data['reader']),['concept','core','meta','topics'])
        self.assertEqual(len(data['reader']['concept']['chapters']),10)
        for file in ('reader.css','reader.js'):
            self.assertTrue((out/'web'/file).is_file())
            self.assertIn('web/'+file,(out/'index.html').read_text(encoding='utf8'))
        for key in ('concept','core','meta'):
            for pic in data['reader'][key]['images']:
                self.assertTrue(inside(out,pic['file']).is_file())
        for s in data['links']+data['frames']:
            self.assertTrue(inside(out,s['file']).is_file())
        return data

    def test_video_only_fallback_extra_sample_and_import(self):
        with patch.dict(os.environ,VIDEO_FFPROBE='no-ffprobe',VIDEO_FFMPEG='no-ffmpeg'):
            out=self.build('video',self.base/'film.mp4','--no-whisper','--no-audio','--step',1)
            data=self.verify(out)
            self.assertTrue(data['frames'][0]['key'])
            self.assertEqual(data['counts'][3],0)
            main(['--render',str(out),'--at','0.44'])
            data=self.verify(out)
            self.assertIn('F000000440',[x['id']for x in data['frames']])
            self.assertEqual(data['sources'][0]['frames'],len(data['frames']))
        imported=self.build('import','--video-report',out/'video')
        self.assertEqual(self.verify(imported)['frames'],data['frames'])

    def test_both_and_rerender(self):
        out=combined(self.base,self.base/'both')
        s=self.verify(out)
        self.assertIn('маяк',s['frames'][1]['voice'])
        self.assertTrue(s['frames'][1]['areas'])
        self.assertEqual(s['counts'][3],2)
        reader=s['reader']
        self.assertEqual([x['frame'] for x in reader['concept']['images']],['F000000000','F000002000'])
        self.assertEqual(reader['core']['steps'][1]['title'],'Готовность')
        self.assertIn('Перенос масла',reader['meta']['summary'])
        self.assertEqual(reader['topics'][0]['title'],'Запас масла')
        assets=load(out/'data/catalog.json')['assets']
        self.assertTrue({'Иконки','3D','Эффекты','UI и UX'}<={a['kind']for a in assets})
        self.assertTrue(any(x.get('preview') for x in assets))
        main(['--render',str(out)])
        self.assertEqual(self.verify(out),s)
        save(out/'review.json',{'frames':{'F000000000':{'areas':[dict(x=80,w=40,y=2,h=8)]}}})
        with self.assertRaises(ValueError):main(['--render',str(out)])

    def test_game_only_and_reuse(self):
        out=self.build('archive',self.base/'test.apk','--legacy')
        s=self.verify(out)
        self.assertEqual(s['counts'][0],0)
        self.assertTrue(s['reader']['concept']['images'])
        template=load(out/'review.json')
        self.assertEqual(len(template['concept']['chapters']),10)
        self.assertIn('steps',template['core'])
        self.assertIn('steps',template['meta'])
        self.assertTrue(any(t['title']=='Предметы, события и состояния'for t in load(out/'data/tables.json')))
        self.assertTrue(any(r.get('Значение')==3 for t in load(out/'data/tables.json')for r in load(out/t['json'])))
        reuse=self.build('reuse',out/'original/game')
        self.assertGreater(self.verify(reuse)['counts'][2],0)

    def test_media_and_paths(self):
        src=self.base/'resources'
        src.mkdir()
        (src/'panel.obj').write_text('v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n')
        shutil.copyfile(self.base/'oil.png',src/'item_icon.png')
        out=self.build('media','--media',src)
        self.assertEqual(self.verify(out)['counts'][2],2)
        with self.assertRaises(ValueError):inside(src,'../bad')
        self.assertEqual(cell('=1+1'),"'=1+1")
        self.assertEqual(cell('-4.3'),'-4.3')

    def test_nested_archive(self):
        z=self.base/'nested.xapk'
        with zipfile.ZipFile(z,'w')as f:
            f.write(self.base/'test.apk','base.apk')
            f.writestr('../outside.wav',b'test')
            f.writestr('assets/secret.wav',b'test')
        out=self.build('nested',z)
        self.verify(out)
        self.assertFalse((out.parent/'outside.wav').exists())
        self.assertFalse((out/'outside.wav').exists())
        self.assertFalse(any('secret' in a['name'] for a in load(out/'data/catalog.json')['audio']))

    def test_roblox(self):
        e=ROBLOX/'examples'
        out=self.build('place',e/'park-demo.rbxlx','--evidence',e/'park-demo.audit.json','--public-data',e/'park-demo.public.json')
        s=self.verify(out)
        self.assertEqual(s['reader']['concept']['passport'][1],['Жанр','Симулятор экспедиций'])
        self.assertTrue(s['reader']['core']['steps'])
        self.assertTrue(any(t['title']=='Основной цикл'for t in s['story']))
        self.assertGreater(s['counts'][1],4)
        self.assertTrue(list((out/'audit').glob('*.xlsx')))
        self.assertTrue(list((out/'audit').glob('*.docx')))
        self.assertTrue(all(not a['file']for a in load(out/'data/catalog.json')['assets']))

    def test_format(self):
        import base64
        raw=struct.pack('<II5sBd',1,5,b'Price',6,450.0)
        self.assertEqual(dict(attributes(base64.b64encode(raw))),{'Price':450})
        b=mesh_glb('test',(np.eye(3),np.zeros((3,2)),[(0,np.array([[0,1,2]]))]))
        self.assertEqual(struct.unpack_from('<4sII',b),(b'glTF',2,len(b)))
        doc=json.loads(b[20:20+struct.unpack_from('<I',b,12)[0]])
        self.assertEqual(doc['accessors'][0]['min'],[-1.0,0.0,0.0])

if __name__=='__main__':unittest.main()
