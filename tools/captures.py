"""Import optional screen captures and measured controls. Never follow paths from a game."""
import csv
import json
import io
import re
import math
import os
from pathlib import Path
from PIL import Image,ImageOps,ImageDraw,ImageFont

HEADER=['Номер','Элемент','X от левого края, px','Y от верха, px','X, % ширины','Y, % высоты','Кадр','Функция','Ширина, px','Высота, px','Экран','Источник','Область','PNG']
def safe(x):
    s=str(x).replace('\0','').replace('\r',' ').replace('\n',' ')
    return "'"+s if s.lstrip().startswith(('=','+','-','@')) else s

def output(out,screens):
    with (out/'Координаты кнопок.csv').open('w',encoding='utf-8-sig',newline='') as fp:
        writer=csv.writer(fp,delimiter=';')
        writer.writerow(HEADER)
        for screen in screens:
            w,h=screen['w'],screen['h']
            for i,c in enumerate(screen['controls'],1):
                x,y=c['x'],c['y']
                writer.writerow(map(safe,[i,c['name'],x,y,f'{100*x/w:.2f}'.replace('.',','),f'{100*y/h:.2f}'.replace('.',','),
                    f'{w} × {h}',c.get('description',''),c.get('w','') or '',c.get('h','') or '',screen['name'],
                    c['method'],'Панель' if screen['scope']=='panel' else 'Экран',screen['file']]))

def numeric(x):
    if isinstance(x,bool):raise ValueError()
    v=float(str(x).strip().replace(',','.'))
    if not math.isfinite(v) or abs(v)>100000:raise ValueError()
    return v

def read_spec(text):
    if text.lstrip().startswith(('{','[')):
        data=json.loads(text)
        if isinstance(data,list):return {'buttons':data}
        if isinstance(data,dict):return data
        raise ValueError('Ожидается список buttons.')
    sep=max(';\t,',key=text.splitlines()[0].count)
    rows=list(csv.DictReader(io.StringIO(text),delimiter=sep))
    doc={'buttons':rows}
    if rows:
        if len({(r.get('Экран'),r.get('PNG')) for r in rows})>1:
            raise ValueError('Для одного кадра выберите строки только одного экрана.')
        m=re.fullmatch(r'(\d+) *[xх×X] *(\d+)',rows[0].get('Кадр') or '')
        if m:doc.update(screenWidth=int(m[1]),screenHeight=int(m[2]))
    return doc

def coordinates(doc,w,h,label,issues):
    entries=doc.get('buttons',doc.get('controls'))
    if not isinstance(entries,list):raise ValueError('Не найден массив buttons или controls.')
    result=[]
    for i,c in enumerate(entries[:500]):
        try:
            if not isinstance(c,dict):continue
            name=str(c.get('name') or c.get('Элемент') or c.get('id') or f'Элемент {i+1}')[:160]
            cw=numeric(c.get('width') or c.get('w') or c.get(HEADER[8]) or 0)
            ch=numeric(c.get('height') or c.get('h') or c.get(HEADER[9]) or 0)
            if 'left' in c or 'top' in c:
                if not cw or not ch:continue
                x,y=numeric(c['left'])+cw/2,numeric(c['top'])+ch/2
            else:
                x,y=numeric(c.get('x',c.get(HEADER[2]))),numeric(c.get('y',c.get(HEADER[3])))
            if not (0<=x<w and 0<=y<h and 0<=cw<=w and 0<=ch<=h):continue
            result.append(dict(name=name,x=round(x,2),y=round(y,2),w=round(cw,2),h=round(ch,2),method=label,
                               description=str(c.get('description') or c.get('Функция') or '')[:360]))
        except (ValueError,TypeError,KeyError):continue
    if len(result)!=len(entries):issues.append(f'{label}. Пропущено строк с координатами — {len(entries)-len(result)}. Проверьте размер кадра, поля и лимит 500.')
    return result

def plot(path,w,h,points,source=None):
    if source:
        with Image.open(source) as src:im=src.convert('RGBA')
    else:
        im=Image.new('RGBA',(w,h),'#173335')
        draw=ImageDraw.Draw(im)
        for i in range(1,10):
            draw.line((i*w/10,0,i*w/10,h),fill='#2d5050')
            draw.line((0,i*h/10,w,i*h/10),fill='#2d5050')
    draw=ImageDraw.Draw(im)
    r=max(9,min(40,round(min(w,h)*.023)))
    try:font=ImageFont.truetype(str(Path(os.getenv('WINDIR','C:/Windows'))/'Fonts'/'segoeuib.ttf'),round(r*.98))
    except OSError:font=ImageFont.load_default()
    for i,c in enumerate(points,1):
        x,y,a,b=(c.get(k,0) for k in ('x','y','w','h'))
        if a and b:draw.rounded_rectangle((x-a/2,y-b/2,x+a/2,y+b/2),radius=min(12,a/3,b/3),outline='#a5eac5',width=max(1,r//8))
        draw.ellipse((x-r,y-r,x+r,y+r),fill='#f4cd75',outline='#112e30',width=max(1,r//8))
        draw.text((x,y),str(i),font=font,anchor='mm',fill='#112e30')
    im.save(path)

def build(out,ctx,images,files):
    root=out/'Ресурсы'
    dest=root/'Экраны'
    dest.mkdir(exist_ok=True)
    screens=[]; used=set();issues=ctx['issues']
    def add(doc,source,title,user=None,candidate=None):
        n=len(screens)+1
        file=f'Экраны/screen_{n:03}.png'
        if user:
            with Image.open(user,formats=['PNG','JPEG','WEBP']) as raw:
                if raw.width*raw.height>24_000_000:raise ValueError('Кадр больше 24 мегапикселей.')
                im=ImageOps.exif_transpose(raw).convert('RGBA')
                w,h=im.size
                im.save(root/file)
            mode='Скриншот пользователя'
        elif candidate:
            file=candidate['file'];w,h=candidate['w'],candidate['h']
            mode='Возможный экран из архива'
        else:
            w=int(doc.get('screenWidth',ctx['width']));h=int(doc.get('screenHeight',ctx['height']))
            if not (128<=w<=4096 and 128<=h<=4096):raise ValueError('Недопустимый размер макета.')
            mode='Схема по таблице'
        points=[]
        if doc:
            try:
                if int(doc.get('screenWidth',w))!=w or int(doc.get('screenHeight',h))!=h:
                    raise ValueError(f'Размеры в таблице отличаются от кадра {w} × {h}. Привязка отключена.')
                points=coordinates(doc,w,h,source,issues)
            except (TypeError,ValueError) as exc:issues.append(f'{source}. {exc}')
        if not (user or candidate):
            if not points:return
            Image.new('RGB',(w,h),'#173335').save(root/file)
        if candidate:used.add(candidate['id'])
        screens.append(dict(file=file,id=f'capture_{n}',name=title,type='UI',scope='screen',mode=mode,path=source,parts=[],
                            w=w,h=h,controls=points,thumb=(candidate or {}).get('thumb','')))
    user=ctx.get('screenshot')
    if not user and ctx['source'].suffix.lower() in ('.png','.jpg','.jpeg','.webp'):user=ctx['source']
    layout=ctx.get('layout')
    if user or layout:
        data={}
        if layout:
            try:data=read_spec(layout.read_text(encoding='utf-8-sig'))
            except (ValueError,RecursionError,OSError,IndexError,csv.Error) as ex:issues.append(f'Разметка {layout.name}. {str(ex)[:140]}')
        try:add(data,' + '.join(p.name for p in (user,layout) if p),(user or layout).stem,user)
        except (ValueError,OSError,TypeError,Image.DecompressionBombError) as ex:issues.append('Файл экрана. '+str(ex)[:120])
    lookup={}
    for im in images:
        for key in {im['path'],im['name'],im['path'].rsplit('/',1)[-1]}-{''}:
            lookup[key]=None if key in lookup else im
    budget=48*1024**2
    for row in files:
        if len(screens)>=32:break
        if len(row)<3 or not row[2].startswith('text/') or row[1]>min(budget,4*1024**2):continue
        if not re.search(r'\.json$|(?:layout|hud|controls|buttons|кнопк|координат).*\.(csv|tsv)$',row[0],re.I):continue
        budget-=row[1]
        try:
            doc=read_spec((out/row[2]).read_text('utf-8-sig'))
            if not ('screenWidth' in doc and 'screenHeight' in doc and ('buttons' in doc or 'controls' in doc)):continue
            ref=str(doc.get('screenshot',''))
            add(doc,row[0],str(doc.get('name') or Path(row[0]).stem)[:140],candidate=lookup.get(ref))
        except (ValueError,TypeError,IndexError,OSError,RecursionError,csv.Error,OverflowError):continue
    for im in images:
        if len(screens)>=40:break
        if im['id'] in used or min(im['w'],im['h'])<320 or max(im['w'],im['h'])>4096:continue
        if re.search(r'(?:^|[/_ -])(screen[_ -]?shot|gameplay[_ -]?screen|скриншот|hud(?:[_ -]?screen)?)(?:\d|[/_ .-]|$)',im['path']+' '+im['name'],re.I):
            if user==ctx['source']:continue
            add({},im['path'],im['name'],candidate=im)
    return screens

