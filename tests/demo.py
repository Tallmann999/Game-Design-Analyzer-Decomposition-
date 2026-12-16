"""A generated ZIP fixture with an .apk extension, a three-slide video and original media."""
import sys,math,wave,struct,json,zipfile,subprocess,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import numpy as np
from PIL import Image,ImageDraw,ImageFont
from studio.package import mesh_glb
from studio.film import ffmpeg
from studio.common import save
from decompose import main

def fixture(folder):
    folder.mkdir(exist_ok=True,parents=True)
    sound=folder/'beacon.wav'
    with wave.open(str(sound),'wb')as w:
        w.setparams((1,2,22050,0,'NONE',''))
        w.writeframes(b''.join(struct.pack('<h',int(2700*math.sin(2*math.pi*(330+110*(i//22050))*i/22050)*math.sin(math.pi*(i%22050)/22050)**4))for i in range(66150)))
    colors=['#73B5C9','#E69166','#264460']
    def font(n):
        for f in ['arialbd.ttf','DejaVuSans-Bold.ttf','/System/Library/Fonts/Supplemental/Arial Bold.ttf']:
            try:return ImageFont.truetype(f,n)
            except OSError:pass
        return ImageFont.load_default(size=n)
    for i,c in enumerate(colors):
        im=Image.new('RGB',(960,540),c);p=ImageDraw.Draw(im)
        p.ellipse((140,100+90*i,295,255+90*i),'#ffe7a4')
        p.polygon([(0,302),(90,224),(173,271),(286,194),(433,312),(786,284),(960,199),(960,475),(0,475)],fill='#366270')
        p.rectangle((0,311,960,540),'#124957')
        for j in range(104):
            x=(j*187)%960;y=320+(j*33)%220
            p.line((x,y,x+12+8*(j%5),y),'#35727a',3)
        p.polygon([(196,484),(371,371),(502,345),(675,358),(810,484)],fill='#092d3b')
        p.polygon([(196,484),(371,371),(502,345),(675,358),(442,408)],fill='#48656b')
        p.polygon([(476,385),(509,161),(611,161),(648,385)],fill='#ffeecf')
        p.polygon([(504,193),(618,193),(626,250),(495,250)],fill='#d2593c')
        p.polygon([(574,385),(575,161),(611,161),(648,385)],fill='#e8a680')
        p.rectangle((500,100,620,165),'#092d3b')
        p.rectangle((513,109,607,153),'#fff587' if i==2 else '#4c777a')
        p.polygon([(480,100),(560,50),(640,100)],fill='#d2593c')
        p.rectangle((539,322,582,385),'#082737')
        if i==2:p.polygon([(510,113),(0,44),(0,220),(510,149)],fill='#fff5b4')
        p.rounded_rectangle((24,23,214,78),10,'#092d3b')
        p.text((40,34),'OIL   '+str([1,3,0][i])+' / 3',font=font(26),fill='#e1ff9d')
        p.rounded_rectangle((688,436,933,509),12,'#dcf486')
        p.text((810,472),['COLLECT','LIGHT','ON'][i],anchor='mm',font=font(25),fill='#0a3445')
        im.save(folder/f'img{i}.png')
    icon=Image.new('RGBA',(128,128))
    ImageDraw.Draw(icon).polygon([(64,6),(108,73),(96,106),(64,121),(30,106),(17,73)],fill='#ffb633')
    icon.save(folder/'oil.png')
    mesh=mesh_glb('Marker',(np.array([[0,1.3,0],[-1,0,1],[1,0,1],[1,0,-1],[-1,0,-1],[0,-1.3,0]]),None,
        [(0,np.array([[0,1,2],[0,2,3],[0,3,4],[0,4,1],[5,2,1],[5,3,2],[5,4,3],[5,1,4]]))]))
    with zipfile.ZipFile(folder/'test.apk','w') as z:
        z.writestr('assets/balance.json',json.dumps({'items':[{'name':'oil','price':3,'capacity':3,'reward':2}],'level':1}))
        z.writestr('assets/models/marker.glb',mesh)
        z.write(sound,'assets/audio/beacon.wav')
        z.write(folder/'oil.png','assets/icons/oil.png')
        z.write(folder/'img1.png','assets/ui/hud.png')
        z.write(folder/'img2.png','assets/vfx/light.png')
    subprocess.run([ffmpeg(),'-y','-loglevel','error','-framerate','1','-i',str(folder/'img%d.png'),
                    '-i',str(sound),'-c:v','libx264','-r','25','-pix_fmt','yuv420p','-c:a','aac','-t','3',str(folder/'film.mp4')],check=True)
    (folder/'line.srt').write_text('1\n00:00:01,000 --> 00:00:01,900\nТеперь зажжём маяк!\n',encoding='utf8')
    review=dict(title='Маяк на мели',story=[
        dict(title='Идея',text='До темноты нужно собрать масло и зажечь маяк. Уровень запаса и доступное действие видны прямо на экране.',source='Учебный сценарий'),
        dict(title='Основная механика',text='Запас растёт с 1 до 3. После этого кнопка сбора меняется на включение. Луч появляется при нулевом остатке.',source='Кадры 00:00–00:02'),
        dict(title='Баланс и обратная связь',text='Порог и вместимость равны трём единицам. Одного сбора хватает для запуска с начального запаса. Повторный цикл не показан.',source='Сценарий и balance.json')],frames={},tables={'Переходы':[]},limits=['Тестовые иллюстрации и архив без исполняемого приложения. Названия и цифры придуманы для проверки инструмента.'])
    for i,(state,action,desc,reason) in enumerate([
        ('Сбор','Взять масло','В запасе одна единица масла. Маяк погашен.','Начальное состояние'),
        ('Готовность','Зажечь маяк','Шкала заполнена. Вместо COLLECT появилась кнопка LIGHT.','Доступно новое действие'),
        ('Свет','Проверить результат','Лампа светится, счётчик показывает ноль.','Видимый итог')]):
        fid='F%09d'%(i*1000)
        review['frames'][fid]=dict(caption=desc,key=True,reason=reason,state=state,action=action,result=['Запас 3 / 3','Луч включён','Дальше не показано'][i],areas=[
            dict(x=2.5,y=4,w=20,h=11,label='Запас масла'),dict(x=71.5,y=80.5,w=26,h=14,label='Действие')])
        review['tables']['Переходы'].append({'Кадр':fid,'Состояние':state,'Масло':[1,3,0][i],'Действие':action,'Кнопка':['COLLECT','LIGHT','ON'][i]})
    review['concept']=dict(
        lead='Успеть зажечь маяк до темноты',
        summary='Игрок собирает масло и следит за закатом. Когда запас полон, вместо сбора можно включить маяк. Появившийся луч показывает, что задача выполнена.',
        passport=dict(genre='Игра на управление ресурсом',platform='Учебная запись'),
        images=['F000000000',dict(id='F000002000',caption='В сумерках загорается лампа. Запас масла исчерпан.')],
        chapters={
            'overview':[dict(text='В начале у игрока одна единица масла из трёх. На экране доступен только сбор. Что произойдёт при опоздании, в записи не показано.',source='Учебный сценарий',frame='F000000000')],
            'visual':[dict(text='Башня остаётся в центре кадра. Небо темнеет, и на его фоне хорошо виден жёлтый луч.',source='Кадры 00:00–00:02',frame='F000002000')],
            'controls':[dict(text='В левом верхнем углу показан запас. Кнопка внизу справа меняется с COLLECT на LIGHT.',source='Смена состояния HUD',frame='F000001000')]
        })
    review['core']=dict(lead='Сбор и расход масла',
        summary='По мере заполнения шкалы меняется доступное действие.',
        steps=[dict(title=f['state'],text=f['action']+'. '+f['result']+'.',frame=k,source='Учебная запись')
               for k,f in review['frames'].items()],images=['F000001000','F000002000'])
    review['meta']=dict(lead='Что остаётся после включения маяка',
                        summary='Запись заканчивается на первом включении. Перенос масла и наград в следующую попытку не подтверждён.')
    review['topics']=[dict(table='Переходы',title='Запас масла',summary='Сравните показания счётчика с подписью на кнопке.')]
    save(folder/'review.json',review)

def combined(p,dest):
    return main([str(p/'test.apk'),str(p/'film.mp4'),str(p/'line.srt'),'--step','1','--review',str(p/'review.json'),'--out',str(dest)])

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as t:
        p=Path(t);fixture(p)
        combined(p,Path(sys.argv[1]) if len(sys.argv)>1 else Path('output/demo'))
