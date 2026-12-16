"""Local read-only index of ZIP/APK resources and Unity containers. No game code is executed."""
from __future__ import annotations
from pathlib import Path
import argparse, sys, json, zipfile, re, hashlib, collections, struct, warnings, io, gc, html, os, shutil
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT)) # Local companion modules when launch.py uses Python -I.
sys.path.insert(0,str(ROOT/'deps'))
import options
MB=1024**2
RULES={
 'Прогрессия':r'level|experience|quest|mission|tutorial|chapter|unlock|skills?|story|progress|reputation|уров|опыт',
 'Зоны и рейды':r'location|zone|spawn|raid|respawn|loot|region|bunker|map_|dungeon|таймер|зон|локац',
 'База и крафт':r'build|craft|recipe|workbench|furnace|construct|workshop|shelter|furniture|постро|рецепт',
 'Экономика':r'price|currency|monet|shop|offer|store|reward|product|purchase|payment|coins|валют|магазин',
 'Предметы и бой':r'item|equip|armor|weapon|damage|durabil|resource|food|consum|rarity|предмет|урон|редкост',
 'Интерфейс и арт':r'icons?|atlases|/ui/|hud|sprite|texture|model|interface|prefab|button|window|panel|икон',
}
REG=[(name,re.compile(rx,re.I)) for name,rx in RULES.items()]
def tag(n):
 return next((k for k,r in REG if r.search(n)),'Прочее')
def emit(path,data):
 path.write_text(json.dumps(data,ensure_ascii=False,indent=1,default=str),encoding='utf-8',errors='replace')
def term_group(key):
 # Use only the key. A quest that mentions an item still belongs with the quests.
 key=key.lower()
 head=re.split(r'[_./:-]',key,maxsplit=1)[0]
 if head in {'inventory','item','items','wpn','equipment','weapon','resource','outfit','backpack'}:return 'Предметы и бой'
 if head in {'shop','vip','premium','pack','subscription'}:return 'Экономика'
 if head in {'act','ch','tutor','tutorial','quest','story','chapter','mission','endgame'} or re.search(r'(^|[_.:/-])(quest|mission|task)s?([_.:/-]|$)',key):return 'Задания и сюжет'
 if head in {'season','calendar','event','midseason'}:return 'Сезоны и события'
 if head in {'ui','hud','interface','avatars'}:return 'Интерфейс и арт'
 if head in {'global','swamp','island','port','bunker','bunkers','raider','exploration','laboratory'}:return 'Зоны и рейды'
 if head in {'building','home','furniture','workbench','base'}:return 'База и крафт'
 if head in {'sync','coop','clan'}:return 'Совместная игра'
 return tag(key)
def localization_index(out,locs,log):
 rows=[];budget=18*MB
 for source,(name,link,count,langs) in enumerate(locs):
  try:
   terms=json.loads((out/link).read_text(encoding="utf-8"))['terms']
   for term in terms:
    key=term[0]
    texts=term[1:3]
    budget-=sum(len(x.encode('utf8')) for x in [key,*texts])
    if len(rows)>=80000 or budget<0:
     log.append(['Локализация','Достигнут лимит индекса HTML. Полные списки ключей сохранены в text.'])
     return sorted(rows,key=lambda x:(x[0],x[1]))
    rows.append([term_group(key),key,texts[0],texts[1] if len(texts)>1 else '',source])
  except (OSError,ValueError,TypeError,KeyError,IndexError) as ex:log.append([name,'Индекс локализации',str(ex)[:140]])
 return sorted(rows,key=lambda x:(x[0],x[1]))
def filehash(file):
 if file.is_dir():
  import folder_input
  return folder_input.digest(file)
 with file.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()

def default_output(source, digest, no_preview=False, workspace=ROOT.parents[1]):
 stem=re.sub(r'[^\w.-]','_',source.stem)[:40].strip('.') or 'Game'
 folder=stem+'_'+digest[:10]+('_text' if no_preview else '')
 output=workspace/folder/'Разборы'
 if not output.resolve().is_relative_to(workspace.resolve()):
  raise ValueError('Папка разбора выходит за пределы проекта.')
 return output

def i2(b):
 # Recognise a common serialized I2 LanguageSource layout, confirming EACH length.
 def num():
  nonlocal pos
  i=struct.unpack_from('<I',b,pos)[0];pos+=4;return i
 def string():
  nonlocal pos
  l=num()
  if l>4*MB or pos+l>len(b):raise ValueError('string bounds')
  s=b[pos:pos+l].decode('utf8');pos=(pos+l+3)&~3
  return s
 pos=28
 if string()!='I2Languages':raise ValueError('unrecognised source')
 pos+=12;cnt=num()
 if not 0<cnt<=250000:raise ValueError('term count')
 result=[]; langs=None
 for _ in range(cnt):
  key=string();typ=num();n=num()
  if n<1 or n>100 or not key or n!=(langs or n):raise ValueError(f'layout at {pos}, {len(result)}')
  langs=n; words=[string() for i in range(n)]
  count=num()
  if count>n:raise ValueError(f'flag count at {pos}')
  pos=(pos+count+3)&~3
  alt=num()
  if alt>n:raise ValueError('alt count')
  for j in range(alt):string()
  result.append([key,*words[:2]])
 return {'languages':langs,'terms':result,'bytes':pos}
def signals(data,label,dest,design=None):
 # Only store short numeric measurements from discoverable design tables.
 if len(data)>16*MB or len(dest)>=80000:return
 import csv
 def walk(obj,path,depth):
  if depth>16 or len(dest)>=80000:return
  if isinstance(obj,dict):
   hint=next((str(obj[k])[:80] for k in ['name','id','key','type','Name','Id'] if k in obj and isinstance(obj[k],(str,int))),'')
   for k,v in obj.items():
    if len(dest)>=80000:return
    q=path+'/'+k[:100]
    if re.search('password|secret|token|keychain|credential|api.?key',q,re.I):continue
    if design is not None and len(design)<50000 and isinstance(v,(str,int,float,bool)) and len(str(v))<=160:
     if re.search(r'event|trigger|phase|state|action|reward|recipe|item|currency|tool|quest|condition|require|capacity|duration|регион|условие|награда|событие|состояние|предмет|рецепт|вместимость',q,re.I) and not re.search(r'account|cookie|owner|playerid|userid|identifier|email|https?://|session|signature|analytics|installid|device',q+' '+label+' '+str(v),re.I):
      design.append([label,q,hint,str(v)])
    if isinstance(v,(list,dict)):walk(v,q,depth+1)
    elif re.search('level|xp|exp$|chance|weight|delay|cooldown|cost|price|damage|dps|health|durability|spawn|rarity|amount|count|timer|stack|unlock|time|speed|quantity|drop|урон|уровень|опыт|шанс|цена',k,re.I) and re.fullmatch(r'-?\d{1,12}(\.\d+)?%?',str(v)):dest.append([tag(q+' '+label),label,q,hint,v])
  elif isinstance(obj,list):
   for j,x in enumerate(obj):walk(x,path+'/'+str(j),depth+1)
 try:
  s=data.decode('utf-8-sig').strip()
  if s[:1] in ('[','{'):walk(json.loads(s),'',0)
  elif '\n' in s and max(s.splitlines()[0].count(c) for c in ',;\t'):
   first=s.splitlines()[0];sep=max(',;\t',key=first.count)
   for j,x in enumerate(csv.DictReader(io.StringIO(s),delimiter=sep)):
    if j>80000:break
    walk({k:v for k,v in x.items() if k},'/'+str(j),0)
 except (UnicodeError,ValueError,RecursionError,csv.Error) as ex:return type(ex).__name__
def scan(source,out,preview=True,settings=None,digest=None,media_hook=None,unity_hook=None,design=None):
 if source.is_dir() and out.resolve().is_relative_to(source.resolve()):
  raise ValueError('Укажите папку результата за пределами исходного проекта.')
 settings=settings or {}
 settings_key=options.signature(preview,settings)
 try:
  import UnityPy
  from PIL import Image
  warnings.filterwarnings('ignore',category=UserWarning,module="UnityPy")
 except ImportError: UnityPy=None
 sha=digest or filehash(source)
 out.mkdir(parents=True,exist_ok=True)
 if any(out.iterdir()):raise ValueError('Выберите новую пустую папку. Предыдущий разбор сохранён.')
 for d in ['raw','text','preview']:(out/d).mkdir()
 log=[];rows=[];files=[];nums=[];locs=[];paths=[];summary={'toolVersion':options.VERSION,'settings':settings_key,'file':source.name,'sha256':sha,'bytes':source.stat().st_size,'python':sys.version.split()[0],'UnityPy':getattr(UnityPy,'__version__',None)}
 budget=8*1024*MB;seen=set();parts={};count=0
 def inspect(name,sz,read,level):
  nonlocal budget,count
  count+=1
  if count>120000:raise ValueError('Лимит записей архива')
  files.append([name,sz]);suffix=Path(name.lower()).suffix
  if sz>512*MB or sz>budget:log.append([name,'Лимит объёма']);return
  # The only filesystem destinations are generated here. Never use a ZIP path to write.
  if re.search(r'password|credentials?|keystore|secret|\.dex$|\.so$|\.dll$|\.exe$|\.js$|\.cs$|\.gd$|\.tsx?$|\.lua[u]?$|\.cpp$|\.java$|\.bat$|\.cmd$|\.ps1$|\.class$|\.jar$|\.sh$|\.py$|\.html?$|\.vbs$',name,re.I):return
  if sz==0:return
  head=read(112)
  def full():
   nonlocal budget
   b=read(sz+1)
   if len(b)!=sz:raise ValueError('Размер не совпал')
   budget-=sz
   return b
  if head.startswith(b'PK\x03\x04') and suffix in ('.apk','.zip','.obb','.ipa','.apks','.xapk','.aab'):
   if level<2:
    with zipfile.ZipFile(io.BytesIO(full())) as z:unzip(z,name+'!/',level+1)
   else:log.append([name,'Лимит вложенности'])
   return
  if name.endswith('AndroidManifest.xml') and sz<4*MB:
   summary.setdefault('versionMarkers',re.findall(r'\b\d{1,3}\.\d{1,3}\.\d{1,4}\b',full().decode('utf-16le',errors='ignore'))[:10]);return
  if name.endswith('assets/build_info.txt') and sz<512:summary['build']=full().decode(errors='replace').strip()
  if media_hook and suffix in ('.glb','.obj','.gltf','.stl','.fbx','.dae','.blend','.mp3','.m4a','.opus','.flac','.wav','.oga','.ogg','.aac'):
   if sz<=256*MB:media_hook(name,full())
   else:log.append([name,'Лимит медиа 256 МиБ'])
   return
  magic=head.startswith((b'UnityFS\0',b'UnityWeb\0',b'UnityRaw\0'))
  version=re.match(rb'(\d{1,4}\.\d+\.\d+[abfpc]\d+)\0',head[48:]) or re.match(rb'(\d{1,4}\.\d+\.\d+[abfpc]\d+)\0',head[20:])
  if version:summary.setdefault('engine',version[1].decode())
  split=re.match(r'(.*)\.split(\d+)$',name)
  if split:
   parts.setdefault(split[1],{})[int(split[2])]=full();return
  if magic or version or suffix in ('.assets','.bundle','.unity3d','.assetbundle'):
   store_asset(name,full(),magic);return
  if suffix in ('.json','.csv','.tsv','.txt','.xml','.yaml','.yml','.bytes','.po','.properties','.ini','.toml','.cfg','.fnt','.atlas','.tres','.tmx','.tmj') and sz<32*MB and not re.search(r'^META-INF/|google-services|agconnect|appsflyer',name,re.I):
   b=full();err=signals(b,name,nums,design)
   if err and suffix in ('.json','.csv','.tsv'):log.append([name,'Ошибка чтения таблицы',err])
   (out/'text'/f'file_{count:06}.txt').write_bytes(b);files[-1].append(f'text/file_{count:06}.txt')
  elif suffix in ('.pak','.ucas','.utoc','.pck','.obb','.rpa','.zip','.apk','.exe','.unitypackage'):log.append([name,'Контейнер не распознан'])
 def store_asset(name,b,magic):
  key=hashlib.sha256(b).hexdigest()
  if key in seen:return
  seen.add(key);p=out/'raw'/(key[:24]+('.bundle' if magic else '.assets'))
  p.write_bytes(b);paths.append([name,p.name,key])
 def unzip(z,prefix,level):
  for info in z.infolist():
   if count>=120000:
    log.append([prefix,'Достигнут лимит записей'])
    break
   if info.is_dir():continue
   name=prefix+info.filename
   if info.flag_bits&1:log.append([name,'Зашифровано']);continue
   def read(n):
    with z.open(info) as f:return f.read(n)
   try:inspect(name,info.file_size,read,level)
   except (IOError,ValueError,RuntimeError,zipfile.BadZipFile,NotImplementedError) as ex:log.append([name,str(ex)[:160]])
 if source.is_dir():
  import folder_input
  for fp,name in folder_input.list_files(source):
   if count>=120000:log.append(['Папка','Достигнут лимит записей']);break
   def read(n):
    with fp.open('rb') as f:return f.read(n)
   try:inspect(name,fp.stat().st_size,read,0)
   except (IOError,ValueError,RuntimeError,zipfile.BadZipFile,NotImplementedError) as ex:log.append([name,str(ex)[:160]])
  summary['bytes']=sum(r[1] for r in files if '!/' not in r[0])
  summary['inputKind']='folder'
 elif zipfile.is_zipfile(source):
  with zipfile.ZipFile(source) as z:unzip(z,'',0)
 else:
  def read(n):
   with source.open('rb') as f:return f.read(n)
  inspect(source.name,source.stat().st_size,read,0)
 for k,v in parts.items():
  if sorted(v)!=list(range(len(v))) or sum(map(len,v.values()))>512*MB:log.append([k,'Неполные части или лимит']);continue
  b=b''.join(v[i] for i in range(len(v)))
  if b.startswith(b'UnityFS') or k.endswith('.assets'):store_asset(k,b,b.startswith(b'UnityFS'))
  else:log.append([k,'Неизвестный тип split'])
 emit(out/'files.json',files);emit(out/'containers.json',paths)
 print('Файлов',len(files),'Контейнеров',len(paths),'Unity',summary.get('engine'),flush=True)
 if not UnityPy and paths:log.append(['Unity','Установите зависимости в tools/deps'])
 if UnityPy:UnityPy.config.FALLBACK_UNITY_VERSION=summary.get('engine')
 kinds=collections.Counter();ok=0;pics=0
 with (out/'objects.jsonl').open('w',encoding='utf-8') as fp:
  for i,(name,fn,key) in enumerate(paths if UnityPy else []):
   if i%250==0:print(i,'/',len(paths),'превью',pics,flush=True);gc.collect()
   try:
    # Each bundle is self-contained. Suppress automatic lookup of neighbouring files.
    env=UnityPy.load((out/'raw'/fn).read_bytes(),path=str(out/'empty'))
    env.find_file=lambda *args,**kwargs: None
    objects=env.objects
    if unity_hook:unity_hook(name,objects)
    if not objects:log.append([name,'Пустой или нераспознанный контейнер']);continue
    ok+=1
    mapping={v.path_id:k for asset in env.assets for k,v in asset.container.items() if not v.file_id}
    for o in objects:
     kind=o.type.name;kinds[kind]+=1
     if kind not in ['Texture2D','Sprite','Cubemap','TextAsset','SpriteAtlas','Mesh','GameObject','AudioClip','AnimationClip','Material','MonoBehaviour','Font','VideoClip']:continue
     try:
      try:title=o.peek_name() or ''
      except Exception:
       if kind not in ('Texture2D','Sprite','SpriteAtlas','Cubemap'):raise
       title=''
      if kind=='MonoBehaviour' and not title:continue
      path=mapping.get(o.path_id,'');uid=f'{i}_{o.path_id}';link=''
      if kind=='TextAsset':
       dat=o.get_raw_data();off=(4+struct.unpack_from('<I',dat)[0]+3)&~3;size=struct.unpack_from('<I',dat,off)[0];dat=dat[off+4:off+4+size]
       if len(dat)!=size:raise ValueError('TextAsset size')
       signals(dat,path or title,nums,design)
       link='text/'+uid+'.txt';(out/link).write_bytes(dat)
      elif kind=='MonoBehaviour' and title=='I2Languages':
       obj=i2(o.get_raw_data());link='text/'+uid+'.json';emit(out/link,obj);locs.append([name,link,len(obj['terms']),obj['languages']])
      if title or path or link or kind in ('Texture2D','Sprite','SpriteAtlas','Cubemap'):
       rec=[kind,title,path,i,str(o.path_id),link]
       fp.write(json.dumps(rec,ensure_ascii=True)+'\n')
       if kind in ('Texture2D','Cubemap','TextAsset','Mesh','SpriteAtlas') or path.endswith('.prefab'):rows.append([tag(path or title),kind,title,path,link or ('@'+uid if preview else '')])
     except Exception as ex:log.append([name,kind,str(o.path_id),str(ex)[:140]])
   except Exception as ex:log.append([name,str(ex)[:190]])
 summary.update(files=len(files),containers=len(paths),read=ok,types=kinds,localization=locs,previews=pics,issues=len(log),parameters=len(nums),previewEnabled=preview)
 localized=localization_index(out,locs,log)
 summary.update(localizedTerms=sum(x[2] for x in locs),localizedIndexed=len(localized))
 sprite_rows=[]
 print('Этап — Концепт и каталог механик',flush=True)
 import mechanics
 mechanics.build(out,summary,rows,nums,localized,files,log)
 if preview:
  emit(out/'summary.json',summary)
  import visual
  sprite_rows=visual.build(out,source,settings,summary,rows,log,files)
 if not paths and not nums and not any(len(f)>2 for f in files) and not log and not summary.get('previews') and not summary['mechanics']['count']:
  log.append([source.name,'Нет поддерживаемых ресурсов. Нужен модуль формата или доступный архив данных.'])
 summary['issues']=len(log)
 emit(out/'issues.json',log);emit(out/'parameters.json',nums);emit(out/'summary.json',summary)
 print(json.dumps(summary,ensure_ascii=False)[:1500],flush=True)
 for f in files:
  if len(f)>2 or not paths: rows.append([tag(f[0]),'Файл',Path(f[0]).name,f[0],f[2] if len(f)>2 else ''])
 report(out,summary,rows,nums,log,localized,sprite_rows)
def report(out,summary,rows,nums,log,localized=None,sprite_rows=None):
 import brief
 brief.build(out,summary,rows,nums,log,localized)
 groups={}
 if localized:groups['Локализация']=localized
 if sprite_rows:groups['Спрайты']=sprite_rows
 for cat in RULES:
  groups[cat]=[r[1:] for r in rows if r[0]==cat]
 groups['Прочее']=[r[1:] for r in rows if r[0]=='Прочее']
 groups['Числа из таблиц']=[r[1:] for r in nums]
 groups['Пропуски']=log
 tpl=(ROOT/'report.html').read_text(encoding='utf8')
 (out/('Данные.html' if summary.get('visual') else 'index.html')).write_text(tpl.replace('%%DATA%%',json.dumps([summary,groups],ensure_ascii=True).replace('<',r'\u003c')),encoding='utf8')
if __name__=='__main__':
 p=argparse.ArgumentParser(description='Разбор игровых ресурсов без запуска игры')
 p.add_argument('source',type=Path);p.add_argument('-o','--out',type=Path);options.add(p)
 a=p.parse_args()
 try:
  settings=options.values(a)
  digest=filehash(a.source)
  target,cached=options.target(a.source,digest,a.out,a,settings,default_output)
  if not cached:scan(a.source,target,not a.no_preview,settings,digest)
  print('Готовый разбор' if cached else 'Откройте',target/'index.html')
 except (ValueError,OSError) as exc:p.error(str(exc))
