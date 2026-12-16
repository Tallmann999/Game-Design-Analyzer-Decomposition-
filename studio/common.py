"""Shared interchange model. All URLs in the report are relative to its root."""
import csv, io, json, os, re, shutil, subprocess, sys, hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROBLOX = ROOT/'engines/roblox'
DESIGN = ROOT/'engines/design/tools'
VIDEO = ROOT/'engines/video/scripts'
IMG = {'.png','.jpg','.jpeg','.gif','.webp','.bmp'}
SOUND = {'.ogg','.oga','.wav','.mp3','.flac','.opus','.m4a','.aac','.webm'}
MESH = {'.glb','.obj','.fbx','.stl','.dae','.blend','.gltf'}
EXT = IMG | SOUND | MESH
SECRETS = re.compile('password|secret|token|keychain|credential|api.?key|keystore|session.?id|private.?key|access.?key',re.I)

def load(p, default=None):
    if not p.is_file(): return default
    return json.loads(p.read_text(encoding="utf-8-sig"))

def save(p, data):
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(data,ensure_ascii=False,indent=1,allow_nan=False),encoding='utf8')

def safe(s):
    return re.sub(r'[^\w .-]+','_',str(s),flags=re.UNICODE).strip('. ')[:70] or 'file'

def inside(root,name):
    f=(root/name).resolve()
    if not f.is_relative_to(root.resolve()): raise ValueError(f'Внешний путь в данных: {name}')
    return f

def run(script, *args):
    print('→',script.name,flush=True)
    subprocess.run([sys.executable,'-B','-X','utf8',str(script),*map(str,args)],check=True,cwd=script.parent)

def rows(path,sep=','):
    if not path.is_file():return []
    with path.open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f,delimiter=sep))

def cell(x):
    if isinstance(x,(list,dict,tuple)):x=json.dumps(x,ensure_ascii=False)
    if isinstance(x,str) and x.lstrip().startswith(('=','+','-','@')) and not re.fullmatch(r'-?\d+(\.\d+)?',x):
        return "'"+x
    return x

def csvfile(p,items):
    keys=list(dict.fromkeys(k for row in items for k in row))
    with p.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f)
        w.writerow([cell(k) for k in keys])
        w.writerows([[cell(x.get(k)) for k in keys] for x in items])

def classify(name,ext):
    if ext in SOUND:return 'Звуки'
    if ext in MESH:return '3D'
    if re.search(r'vfx|particles?|effects?|эффект|(?:^|[/_. ])fx',name,re.I):return 'Эффекты'
    if re.search('icon|sprite|икон|спрайт|badge',name,re.I):return 'Иконки'
    if re.search(r'(^|[/_. ])ui|hud|screen|экран|кноп|button|интерф',name,re.I):return 'UI и UX'
    return 'Текстуры'

def initial(title):
    return dict(schema=1,title=title,sources=[],notes=[],story=[],frames=[],assets=[],tables=[],links=[],screens=[])

class Project:
    def __init__(self,out,title):
        self.out=Path(out)
        self.data=initial(title)
        self.n=0
        self.budget=8*1024**3
        self.files={}
    def path(self,p):return p.relative_to(self.out).as_posix()
    def note(self,text):
        if text not in self.data['notes']:self.data['notes'].append(text)
    def story(self,title,text,source):
        if text:self.data['story'].append(dict(title=title,text=text,source=source))
    def table(self,title,src,records):
        if records:self.data['tables'].append(dict(title=title,source=src,rows=records))
    def link(self,label,p):
        if p.is_file():self.data['links'].append(dict(name=label,file=self.path(p)))
    def asset(self,kind,name,src,file='',**attrs):
        self.data['assets'].append(dict(kind=kind,name=str(name),source=str(src),file=file,**attrs))
    def media(self,source,name,content,kind=None,**meta):
        ext=Path(name).suffix.lower()
        if ext not in EXT or not content:return
        if len(content)>min(256*1024**2,self.budget):
            self.note('Достигнут предел размера копируемых медиа. Часть файлов пропущена.')
            return
        sha=hashlib.sha256(content).hexdigest()
        if (sha,ext) not in self.files:
            rel='media/'+sha[:24]+ext
            (self.out/'media').mkdir(exist_ok=True)
            (self.out/rel).write_bytes(content)
            self.budget-=len(content)
            self.files[sha,ext]=rel
        self.asset(kind or classify(str(source)+'/'+name,ext),Path(name).name,source,
                   self.files[sha,ext],bytes=len(content),sha=sha,**meta)
    def source(self,name,kind,**k):
        self.data['sources'].append(dict(name=name,kind=kind,**k))
