import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
SKILL=ROOT/'.agents/skills/game-decomposition'

def call(path,*args,cwd,home):
    return subprocess.run([sys.executable,'-I','-X','utf8',str(path),*map(str,args)],
        env={**os.environ,'CODEX_HOME':str(home)},cwd=cwd,check=True,
        encoding='utf8',stdout=subprocess.PIPE).stdout

class Standalone(unittest.TestCase):
    def test_installed_in_another_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            home=Path(tmp)/'Codex test'
            work=Path(tmp)/'Проверка'
            work.mkdir()
            opts=dict(cwd=work,home=home)
            call(ROOT/'install_codex.py','--skip-setup',**opts)
            run=home/'skills/game-decomposition/run.py'
            self.assertEqual(Path(call(run,'--locate',**opts).strip()),ROOT)
            self.assertEqual(Path(call(SKILL/'run.py','--locate',**opts).strip()),ROOT)
            call(ROOT/'install_codex.py','--skip-setup','--update',**opts)
            scene=work/'City.rbxlx'
            scene.write_text('''<roblox version="4">
                <Item class="Workspace" referent="W"><Properties><string name="Name">Workspace</string></Properties>
                  <Item class="SpawnLocation" referent="S"><Properties><string name="Name">South</string></Properties></Item>
                </Item>
                <Item class="StarterPack" referent="P"><Properties><string name="Name">StarterPack</string></Properties>
                  <Item class="Tool" referent="T"><Properties><string name="Name">Map</string><string name="ToolTip">Open map</string></Properties></Item>
                </Item></roblox>''',encoding='utf8')
            call(run,scene.name,'--out','Мой разбор',**opts)
            result=work/'Мой разбор'
            self.assertEqual(len(list(result.glob('*.html'))),4)
            story=json.loads((result/'data/story.json').read_text(encoding='utf8'))
            self.assertEqual(story['title'],'City')
            self.assertNotIn('маяк',json.dumps(story,ensure_ascii=False).lower())
            tables=json.loads((result/'data/tables.json').read_text(encoding='utf8'))
            def read(title):
                file=next(t['json']for t in tables if t['title']==title)
                return json.loads((result/file).read_text(encoding='utf8'))
            self.assertEqual(read('Предметы и инструменты')[0]['Подсказка'],'Open map')
            self.assertEqual(read('Команды и точки появления')[0]['Название'],'South')
            blank=json.loads((result/'review.json').read_text(encoding='utf8'))
            self.assertFalse(any(blank['tables'].values()))
            self.assertFalse(any(p.suffix=='.html'for p in home.rglob('*')))

if __name__=='__main__':unittest.main()
