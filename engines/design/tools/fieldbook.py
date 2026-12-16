"""Offline PDF companion for screen coordinates and orthographic level plans."""
from __future__ import annotations

from io import BytesIO
from pathlib import Path
import math
import os
import re

from PIL import Image, ImageChops
from reportlab.lib.colors import HexColor
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

W,H=1000,700
INK='#123432'
DARK='#0D2B2C'
PALE='#F5F5EF'
LINE='#CAD7D1'
MUTED='#516B66'
TEAL='#12695F'
LIME='#D6ED87'
ICE='#C5DED6'
AMBER='#FFBF6B'
REG='AtlasSegoe'
BOLD='AtlasSegoeBold'

def _fonts():
    roots=[Path(os.getenv('WINDIR','C:/Windows'))/'Fonts',Path('/usr/share/fonts/truetype/dejavu')]
    for face,files in ((REG,['segoeui.ttf','arial.ttf','DejaVuSans.ttf']),(BOLD,['segoeuib.ttf','arialbd.ttf','DejaVuSans-Bold.ttf'])):
        if face in pdfmetrics.getRegisteredFontNames():continue
        path=next((d/f for d in roots for f in files if (d/f).is_file()),None)
        if path is None:raise FileNotFoundError('Не найден шрифт с поддержкой кириллицы.')
        pdfmetrics.registerFont(TTFont(face,str(path)))

def clean(s):
    return ' '.join(str(s or '').replace('\u200b','').split())[:1100]

def fmt(x,n=1):
    return f'{float(x):.{n}f}'.rstrip('0').rstrip('.').replace('.',',') if n else f'{float(x):.0f}'

def short(text,w,font,size):
    text=clean(text)
    if pdfmetrics.stringWidth(text,font,size)<=w:return text
    lo,hi=0,len(text)
    while hi-lo>1:
        m=(lo+hi)//2
        if pdfmetrics.stringWidth(text[:m]+'…',font,size)<=w:lo=m
        else:hi=m
    return text[:lo]+'…'

def picture(out,row):
    p=Path(str(row.get('file') or ''))
    for dest in (out/p,out/'Ресурсы'/p):
        target=dest.resolve()
        if target.is_relative_to(out) and target.is_file() and target.stat().st_size<64*1024**2:
            try:
                with Image.open(target,formats=['PNG','JPEG','WEBP']) as src:
                    if 0<src.width*src.height<=24000000:
                        return target
            except Exception:continue
    return None

def loaded(file,side=1650):
    with Image.open(file) as im:
        im.thumbnail((side,side),Image.Resampling.LANCZOS)
        source=im.convert('RGBA')
        base=Image.new('RGB',source.size,DARK)
        base.paste(source,mask=source.getchannel('A'))
        return base

def fit(iw,ih,x,y,w,h):
    scale=min(w/iw,h/ih)
    dw,dh=iw*scale,ih*scale
    return x+(w-dw)/2,y+(h-dh)/2,dw,dh

def contrast(image):
    """Four comparable visual measurements, independent of walkability."""
    im=image.convert('L').resize((256,256),Image.Resampling.BOX)
    block=im.crop((0,0,255,255))
    dx=ImageChops.difference(block,im.crop((1,0,256,255)))
    dy=ImageChops.difference(block,im.crop((0,1,255,256)))
    img=ImageChops.lighter(dx,dy)
    values=[]
    for a,b in ((0,0),(128,0),(0,128),(128,128)):
        hist=img.crop((a,b,a+127,b+127)).histogram()
        values.append(sum(hist[24:])*100/(127*127))
    return values

def points(row,w,h):
    result=[]
    for i,c in enumerate((row.get('controls') or [])[:500],1):
        try:
            x,y=float(c['x']),float(c['y'])
            if 0<=x<w and 0<=y<h:
                result.append((i,x,y,c))
        except (KeyError,ValueError,TypeError):pass
    return result

class Book:
    def __init__(self,out,summary,total):
        self.target=out/'Экран и зоны.pdf'
        if self.target.resolve().parent!=out or self.target.is_symlink():raise ValueError('Недопустимый путь PDF')
        self.canvas=Canvas(str(self.target),pagesize=(W,H),pageCompression=1)
        self.canvas.setTitle('Экран и зоны')
        self.canvas.setAuthor('Атлас игровых ресурсов')
        self.filename=clean(summary.get('file') or 'Локальные ресурсы')
        self.version=clean(summary.get('toolVersion') or '2')
        self.total=total;self.page=0

    def text(self,x,y,s,size=12,color=INK,bold=False,width=0,right=False):
        font=BOLD if bold else REG
        s=short(s,width,font,size) if width else clean(s)
        c=self.canvas;c.setFillColor(HexColor(color));c.setFont(font,size)
        (c.drawRightString if right else c.drawString)(x,H-y,s)

    def para(self,x,y,s,w,size=12,lead=17,lines=3,color=MUTED):
        text=clean(s);chunks=[]
        while text and len(chunks)<lines:
            ln=short(text,w,REG,size)
            if ln==text or len(chunks)==lines-1:chunks.append(ln);break
            n=max(1,len(ln)-1);p=text.rfind(' ',0,n+1)
            if p>n//2:n=p
            chunks.append(text[:n].strip());text=text[n:].strip()
        for j,t in enumerate(chunks):self.text(x,y+j*lead,t,size,color)
        return y+len(chunks)*lead

    def box(self,x,y,w,h,color):
        c=self.canvas;c.setFillColor(HexColor(color));c.rect(x,H-y-h,w,h,stroke=0,fill=1)

    def line(self,x,y,x2,y2,color=LINE,width=.7):
        c=self.canvas;c.setStrokeColor(HexColor(color));c.setLineWidth(width)
        c.line(x,H-y,x2,H-y2)

    def image(self,img,x,y,w,h):
        rect=fit(*img.size,x,y,w,h)
        a,b,d,e=rect
        data=BytesIO();img.save(data,'JPEG',quality=92,subsampling=0)
        data.seek(0)
        self.canvas.drawImage(ImageReader(data),a,H-b-e,width=d,height=e)
        return rect

    def start(self,label,title,hint):
        self.page+=1;self.box(0,0,W,H,PALE)
        self.canvas.bookmarkPage('page'+str(self.page))
        self.canvas.addOutlineEntry(clean(title)[:110],'page'+str(self.page))
        self.box(34,28,12,12,TEAL)
        self.text(55,39,label.upper(),11,TEAL,True,width=420)
        self.text(966,39,self.filename,11,MUTED,width=460,right=True)
        self.line(34,54,966,54)
        self.text(34,94,title,28,INK,True,width=930)
        self.text(35,119,hint,12,MUTED,width=926)
        self.line(34,650,966,650)
        self.text(34,675,'К обзору',11,TEAL,True)
        self.canvas.linkRect('', 'page1',(30,16,101,41),relative=0,thickness=0)
        self.text(128,675,'Атлас игровых ресурсов   /   '+self.version,10,MUTED,width=535)
        self.text(966,675,f'{self.page:02d}   /   {self.total:02d}',11,INK,True,right=True)

    def end(self):self.canvas.showPage()

    def cover(self,summary,ss,ps,firstplan,alls,allp):
        self.page=1;c=self.canvas;c.bookmarkPage('page1');c.addOutlineEntry('Обзор','page1')
        self.box(0,0,W,H,INK)
        self.box(38,35,16,16,LIME)
        self.text(65,49,'АТЛАС ИГРОВЫХ РЕСУРСОВ    /    '+self.version,12,LIME,True,width=440)
        self.text(38,138,'Экран и зоны',49,PALE,True)
        self.text(40,175,self.filename,16,ICE,False,442)
        self.line(40,199,471,199,'#47716A')
        if not (ss or ps):
            self.para(40,245,'В этом разборе нет доступных кадров или планов зон.',425,19,27,3,PALE)
            self.para(40,330,'В архиве могут быть отдельные текстуры без связей с интерфейсом. Расположение объектов также может задаваться во время игры или храниться в загружаемых данных.',420,14,21,6,ICE)
            self.box(512,73,447,474,DARK)
            self.text(540,120,'Как добавить свой экран',23,LIME,True)
            for i,s in enumerate(('Сохраните кадр игры в PNG, JPEG или WebP. Не обрезайте его после измерения кнопок.',
                                  'Перетащите кадр вместе с архивом на «Разобрать игру.cmd». В командной строке для этого есть параметр --screenshot.',
                                  'Для номеров кнопок добавьте JSON или CSV с центрами X и Y от верхнего левого угла. Используйте --layout для пути к таблице.')):
                y=177+i*119;self.text(540,y,str(i+1).zfill(2),15,LIME,True)
                self.para(580,y,s,350,14,20,5,PALE)
            self.text(40,559,'Доступные данные',13,LIME,True)
            previews=summary.get('previews',0)
            extra=f'В индексе есть миниатюры ({previews}). ' if isinstance(previews,int) and previews>0 else ''
            self.para(40,588,extra+'Имена файлов и найденные параметры можно проверить в index.html. После добавления кадра пересоберите отчёт.',880,14,20,2,ICE)
        else:
            lead=('Номера на кадрах связывают кнопки с координатами. На планах можно сравнить форму зон и распределение визуальных деталей.' if ss and ps else
                  'Для каждой зоны показаны границы доступной геометрии или изображения карты. Сравните форму зон и распределение визуальных деталей.' if ps else
                  'Кадры показывают расположение элементов интерфейса. Номера связывают видимые кнопки с таблицей координат, если есть разметка.')
            self.para(40,240,lead,425,15,22,5,PALE)
            counts=((len(ss),'Экраны и панели',2),(len(ps),'Планы зон',firstplan))
            for j,(num,label,target) in enumerate(counts):
                x=40+j*214
                self.text(x,385,f'{num:02d}',49,LIME,True)
                self.text(x,411,label,14,PALE,True)
                if num:
                    self.text(x,435,f'Перейти на стр. {target}',12,ICE)
                    c.linkRect('',f'page{target}',(x,H-445,x+185,H-335),relative=0,thickness=0)
            self.text(40,500,'ПОЛНЫЙ КАТАЛОГ',11,LIME,True)
            self.para(40,526,f'В «Экран и зоны.html» доступны все разделы. Экранов и панелей в каталоге {alls}, планов зон {allp}. Координаты собраны в «Координаты кнопок.csv».',410,13,19,5,ICE)
            row,path=max(ps,key=lambda p:(p[0].get('textures',0),p[0].get('placements',0))) if ps else ss[0][:2]
            self.box(504,81,455,455,DARK)
            self.image(loaded(path,1080),510,87,443,443)
            self.text(505,567,clean(row.get('name') or 'Обзор'),16,PALE,True,width=445)
            self.text(505,592,clean(row.get('method') or row.get('mode') or 'Материалы архива'),12,ICE,width=450)
        self.line(40,631,959,631,'#47716A')
        self.text(40,664,'Статический анализ файлов. Поведение в игре требует проверки на устройстве.',12,ICE)
        self.text(959,664,f'01   /   {self.total:02d}',11,LIME,True,right=True)
        self.end()

    def dots(self,rect,rows,w,h):
        x,y,d,e=rect;c=self.canvas
        reserved=[];marks=[]
        targets=[(x+d*px/w,y+e*py/h) for _,px,py,_ in rows]
        for i,px,py,control in rows:
            a=x+d*px/w;b=y+e*py/h;radius=12.0
            tx,ty=a,b
            dense=sum((a-u)**2+(b-v)**2<18**2 for u,v in targets)>1
            for dist in ([30,45,62,82,108,140] if dense else [0,27,40,56,75,92,115,142]):
                found=False
                for theta in range(0,360,30):
                    tx=min(573,max(49,a+dist*math.cos(math.radians(theta))))
                    ty=min(524,max(154,b+dist*math.sin(math.radians(theta))))
                    if all((tx-s)**2+(ty-t)**2>=26**2 for s,t in reserved) and (not dense or all((tx-u)**2+(ty-v)**2>=14**2 for u,v in targets)):
                        found=True;break
                if found:break
            reserved.append((tx,ty))
            col=AMBER if control.get('confidence')=='name' else LIME
            marks.append((tx,ty,col,i))
            if math.hypot(tx-a,ty-b)>11:
                self.line(a,b,tx,ty,INK,3)
                self.line(a,b,tx,ty,col,1.3)
                c.setFillColor(HexColor(col));c.circle(a,H-b,2.4,stroke=0,fill=1)
        for tx,ty,col,i in marks:
            c.setFillColor(HexColor(col));c.setStrokeColor(HexColor(DARK));c.setLineWidth(1.7)
            c.circle(tx,H-ty,radius,fill=1,stroke=1)
            c.setFillColor(HexColor(INK));c.setFont(BOLD,11)
            c.drawCentredString(tx,H-ty-3.9,str(i))

    def screen(self,spec,number,part):
        row,path,w,h,allpoints=spec
        batch=allpoints[part*11:part*11+11]
        scope='Панель' if row.get('scope')=='panel' else 'Экран'
        mode=clean(row.get('mode',''))
        title=clean(row.get('name') or path.stem)
        self.start(f'Интерфейс    /    {number:02d}'+('    /    продолжение' if part else ''),title,
                   f'{scope}    /    {mode}    /    {w} × {h} px    /    Отмечено элементов {len(allpoints)}')
        self.box(34,139,554,402,DARK)
        rect=self.image(loaded(path),44,149,534,382)
        self.dots(rect,batch,w,h)
        self.text(34,568,'Как читать координаты',14,INK,True)
        frame='панели' if scope=='Панель' else 'кадра'
        key='Оранжевый номер означает, что кнопку определили только по имени объекта.' if any(p[3].get('confidence')=='name' for p in batch) else 'Выноска указывает на центр элемента. У нескольких узлов центр может совпадать.'
        self.para(34,590,f'Начало отсчёта в левом верхнем углу {frame}. X растёт вправо, Y вниз. Проценты даны от ширины и высоты изображения. '+key,554,11,16,3)
        self.text(34,637,row.get('path') or row.get('file'),9,MUTED,width=545)
        x=610
        self.box(x,139,356,32,INK)
        self.text(x+10,160,'Элемент',10,PALE,True)
        for r,v in zip((812,854,904,954),('X, px','Y, px','X, %','Y, %')):
            self.text(r,160,v,10,PALE,True,right=True)
        for j,(i,u,v,ctrl) in enumerate(batch):
            y=171+31*j;self.box(x,y,356,31,'#E6EDE6' if j%2==0 else '#FFFFFF')
            self.text(x+9,y+20,str(i),10,TEAL,True)
            self.text(x+30,y+14,ctrl.get('name') or 'Элемент',10,INK,True,width=126)
            method=ctrl.get('method') or 'Центр на изображении'
            self.text(x+30,y+25,method,8,MUTED,width=126)
            for r,t in zip((812,854,904,954),(fmt(u),fmt(v),fmt(100*u/w,2),fmt(100*v/h,2))):
                self.text(r,y+19,t,10,INK,width=40,right=True)
        if not batch:
            self.para(x,208,'Разметка кнопок отсутствует. Для измерения центров приложите JSON или CSV того же размера, что и кадр.',340,13,19,5)
        self.text(x,541,'Проверка на устройстве',14,TEAL,True)
        note=('На статическом макете положение элементов может отличаться из-за анимации, шрифтов и адаптации к устройству. Название узла лишь подсказывает его назначение.' if mode.startswith('Unity') or mode in ('Схема','Макет','Детали') else
              'Центры на изображении помогают проверить расположение кнопок. Фактическая область касания может быть шире или уже.')
        if len(allpoints)>22:note='В PDF показаны первые 22 элемента. Все точки есть в CSV. '+note
        self.para(x,563,note,350,11,15,5)
        self.end()

    def plan(self,row,path,no):
        title=clean(row.get('name') or path.stem)
        self.start(f'Планы зон    /    {no:02d}',title,clean(row.get('method') or 'Изображение карты'))
        img=loaded(path,1750)
        self.box(34,139,548,474,DARK)
        self.image(img,41,146,534,460)
        self.text(35,635,row.get('source') or row.get('file'),9,MUTED,width=545)
        x=606;span=row.get('span')
        if isinstance(span,(list,tuple)) and len(span)==2 and all(isinstance(s,(float,int)) and s>0 for s in span):
            a,b=span;scale=f'{fmt(a,2)} × {fmt(b,2)} ед. Unity'
        else:
            a,b=row.get('w') or img.width,row.get('h') or img.height
            scale=f'{a} × {b} px'
        ratio=max(a,b)/min(a,b)
        name='Вытянутая форма' if ratio>=1.55 else ('Близко к квадрату' if ratio<=1.12 else 'Прямоугольная форма')
        self.text(x,159,name,17,INK,True,width=350)
        self.text(x,185,f'{scale}    /    Отношение сторон {fmt(ratio,2)}',11,TEAL,True,width=360)
        note=row.get('note') or 'Границы изображения показывают охват карты. Масштаб и доступность проходов требуют проверки в игре.'
        self.para(x,210,note,354,11.3,15.7,5)
        values=contrast(img)
        self.text(x,305,'Где больше контрастных деталей',15,INK,True,width=355)
        labels=('Слева вверху','Справа вверху','Слева внизу','Справа внизу')
        for j,(lab,val) in enumerate(zip(labels,values)):
            y=331+23*j;self.text(x,y,lab,11,MUTED)
            self.box(723,y-8,176,7,'#D6E4DC')
            if val>0:self.box(723,y-8,176*val/max(.001,max(values)),7,TEAL if val==max(values) else '#7EA59B')
            self.text(960,y,fmt(val)+' %',11,INK,True,right=True)
        self.para(x,429,'Доля пикселей с перепадом яркости от 24 из 255 по соседству. Для сравнения четвертей картинка уменьшена до 256 × 256 px.',355,10.3,14,3)
        self.line(x,480,962,480)
        self.text(x,506,'Что проверить в прототипе',15,TEAL,True)
        hot=labels[values.index(max(values))]
        if max(values)-min(values)<1:
            first='Контраст распределён сравнительно равномерно. Проверьте, легко ли отличить место входа от других участков.'
        else:
            first=f'{hot} больше контрастных границ. Проверьте, замечает ли игрок ориентир в этой части карты среди мелких деталей.'
        if 'мини-карт' in title.lower() or 'мини-карт' in str(row.get('method','')).lower():
            second='Уменьшите план до размера мини-карты на телефоне. Какие проходы впервые сливаются со стенами?'
        elif ratio>1.55:
            second='На длинной оси сравните время пути с ориентиром в середине и без него.'
        elif max(values)>18:
            second='Сравните время поиска цели до и после приглушения второстепенных деталей.'
        else:
            second='Дайте пройти участок без указателя и отметьте места, где игрок возвращается к уже знакомой развилке.'
        self.para(x,530,first+' '+second,355,11.6,16.3,6,INK)
        self.end()

def build(out:Path, summary:dict, screens:list, plans:list):
    out=Path(out).resolve()
    _fonts()
    ss=[];ps=[]
    def rank(row):
        return (0 if row.get('mode')=='Скриншот пользователя' else 1,
                not bool(row.get('controls')),row.get('scope')!='screen',
                {'Макет':0,'Схема по таблице':0,'Схема':1}.get(str(row.get('mode','')).removeprefix('Unity · '),2))
    for row in sorted(screens,key=rank):
        if len(ss)>=8:break
        if not row.get('controls') and ss and row.get('mode')!='Скриншот пользователя':continue
        path=picture(out,row)
        if not path:continue
        with Image.open(path) as im:w,h=im.size
        ss.append((row,path,w,h,points(row,w,h)))
    for row in plans:
        if len(ps)>=24:break
        path=picture(out,row)
        if path:ps.append((row,path))
    firstplan=2+sum(1+int(len(s[-1])>11) for s in ss)
    book=Book(out,summary,firstplan-1+len(ps))
    book.cover(summary,ss,ps,firstplan,len(screens),len(plans))
    for j,spec in enumerate(ss,1):
        book.screen(spec,j,0)
        if len(spec[-1])>11:book.screen(spec,j,1)
    for j,(row,path) in enumerate(ps,1):
        book.plan(row,path,j)
    book.canvas.save()
    return book.target

