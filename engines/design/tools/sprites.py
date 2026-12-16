"""Resolve standard, linked Unity 2D atlases for the local study, in a single environment."""
from pathlib import Path
import sys,json,io,zipfile,warnings
sys.path.insert(0,str(Path(__file__).resolve().parent))
import atlas
import UnityPy
from PIL import Image

MAX_BUNDLE_BYTES=300*1024**2
MAX_SPRITES=50000

def make(out):
 with warnings.catch_warnings():
  warnings.filterwarnings('ignore',category=UserWarning,module="UnityPy")
  return _make(Path(out))

def _make(out):
 c=json.loads((out/'containers.json').read_text(encoding="utf-8"))
 summary=json.loads((out/'summary.json').read_text(encoding="utf-8"))
 refs=set();atl=set()
 with (out/'objects.jsonl').open(encoding="utf-8") as fo:
  for line in fo:
   k,t,p,i,j,w=json.loads(line)
   if k=='Sprite':refs.add(i)
   if k=='SpriteAtlas':atl.add(i)
 UnityPy.config.FALLBACK_UNITY_VERSION=summary.get('engine')
 a=UnityPy.Environment(path=str(out/'empty'));a.find_file=lambda n,*x,**k:a.get_cab(n.split('/')[-1])
 log=[];rec=[];loaded={};used=0;skipped=0
 # First reserve space for atlas metadata. Raw serialized files are not bundles.
 for i in sorted(atl)+sorted(refs-atl):
  fn=c[i][1]
  if not fn.endswith('.bundle'):
   skipped+=1
   continue
  try:
   path=out/'raw'/fn
   size=path.stat().st_size
   if used+size>MAX_BUNDLE_BYTES:
    log.append([i,'Лимит объёма связанных контейнеров',MAX_BUNDLE_BYTES])
    continue
   used+=size
   a.load_file(path.read_bytes(),name=str(i))
   children=getattr(a.files.get(str(i)),'files',None)
   if children:loaded[i]=children
   else:log.append([i,'Нет вложенных данных Unity'])
  except Exception as exc:log.append([i,'Ошибка загрузки контейнера',str(exc)[:160]])
 print('Атласы, загружено контейнеров',len(loaded),'байт',used,flush=True)
 cache={}
 class AtlasRef:
  def __init__(self,src):self.src=src
  def deref_parse_as_object(self):
   ptr=self.src.deref()
   key=(id(ptr.assets_file),ptr.path_id)
   if key not in cache:cache[key]=ptr.read()
   return cache[key]
 with zipfile.ZipFile(out/'sprites.zip','w') as z:
  for i,children in loaded.items():
   if len(rec)>=MAX_SPRITES:break
   for sf in children.values():
    if len(rec)>=MAX_SPRITES:break
    if not getattr(sf,'objects',None):continue
    for o in sf.objects.values():
     if len(rec)>=MAX_SPRITES:break
     if o.type.name!='Sprite':continue
     try:
      sprite=o.read();name=sprite.m_Name
      if sprite.m_SpriteAtlas:sprite.m_SpriteAtlas=AtlasRef(sprite.m_SpriteAtlas)
      im=sprite.image
      if im.width<1 or im.height<1:raise ValueError('empty')
      size=im.size
      im.thumbnail((144,144),Image.Resampling.LANCZOS)
      buf=io.BytesIO();im.save(buf,'PNG',compress_level=2)
      file=f'{i}_{o.path_id}.png';z.writestr(file,buf.getvalue())
      rec.append([name,(sprite.m_AtlasTags or [''])[0],i,str(o.path_id),file,*size])
     except Exception as e:
      log.append([i,str(o.path_id),str(e)[:120]])
 if len(rec)>=MAX_SPRITES:log.append(['Лимит миниатюр',MAX_SPRITES])
 atlas.emit(out/'sprites.json',rec);atlas.emit(out/'sprite_issues.json',log)
 info={'sprites':len(rec),'spriteContainers':len(loaded),'spriteInputBytes':used,
       'spriteRawSkipped':skipped,'spriteIssues':len(log)}
 if rec:
  info.update(spriteIndex='sprites.json',spriteArchive='sprites.zip')
  print('Миниатюр спрайтов',len(rec),'индекс',out/'sprites.json','архив',out/'sprites.zip',flush=True)
 return info
if __name__=='__main__':make(Path(sys.argv[1]))
