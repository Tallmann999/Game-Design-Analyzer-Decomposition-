"""Game Decomposition Studio — portable entry point."""
import argparse,sys,os,math,re,shutil,datetime
from pathlib import Path
from studio.common import ROOT,Project,save,load,inside,safe,IMG
from studio.publish import render

VIDEO={'.mp4','.mov','.avi','.webm','.mkv','.m4v','.wmv','.flv','.mpeg','.mpg'}
def parse(argv=None):
    p=argparse.ArgumentParser(description='Видео, Roblox и APK → четыре локальных HTML-раздела')
    p.add_argument('paths',nargs='*',type=Path,help='Запись или игра, в любом порядке')
    for a in ('game','video','srt','voice','screenshot','layout','snapshot','details','evidence','public-data','review','out','render','video-report'):
        p.add_argument('--'+a,type=Path)
    p.add_argument('--media',type=Path,action='append',default=[],help='Дополнительная папка готовых ресурсов')
    p.add_argument('--title')
    p.add_argument('--step',type=float,default=5,help='Интервал кадров в секундах, 1–30')
    p.add_argument('--at',action='append',default=[],help='Дополнительный кадр при --render, время в секундах или ЧЧ:ММ:СС.мс')
    p.add_argument('--language',default='auto')
    p.add_argument('--audio-track',type=int)
    p.add_argument('--roblox-url')
    for a in ('no-whisper','no-audio','fetch-public','legacy','open'):
        p.add_argument('--'+a,action='store_true')
    a=p.parse_args(argv)
    if a.render:
        if a.paths or any((a.game,a.video,a.out,a.review,a.snapshot,a.media,a.video_report)):
            p.error('--render принимает папку готового результата. Правьте review.json внутри неё.')
        return a
    if a.at:p.error('Используйте --at вместе с --render для уточнения кадров.')
    for src in a.paths:
        suffix=src.suffix.lower()
        key='video' if suffix in VIDEO else 'srt' if suffix=='.srt' else 'game'
        if getattr(a,key):p.error(f'Два источника одного типа: {key}. Для разных игр создайте разные отчёты.')
        setattr(a,key,src)
    if not any((a.game,a.video,a.snapshot,a.media,a.video_report)):p.error('Добавьте локальную игру, видео или --media ПАПКА.')
    if a.game and a.snapshot:p.error('Выберите один игровой вход.')
    if a.video and a.video_report:p.error('Укажите запись или подготовленный отчёт.')
    if sum(x is not None for x in (a.srt,a.voice,a.audio_track))>1:p.error('Выберите SRT, отдельный голос или номер дорожки.')
    if not 1<=a.step<=30:p.error('Допустимый шаг от 1 до 30 секунд.')
    for key,v in vars(a).items():
        if isinstance(v,Path):
            v=v.expanduser().resolve()
            if key!='out' and not v.exists():p.error('Не найден путь: '+str(v))
            setattr(a,key,v)
    a.media=[s.resolve()for s in a.media]
    if any(not x.is_dir() for x in a.media):p.error('--media ожидает папку.')
    if a.out is None:
        name=(a.game or a.video or a.snapshot or a.video_report or a.media[0]).stem
        a.out=ROOT/'output'/(safe(name)+'-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
    if a.out.exists():p.error('Укажите новую папку. Для обновления готового результата есть --render.')
    for s in [a.game,a.video_report,*a.media]:
        if s and s.is_dir() and a.out.is_relative_to(s):p.error('Выберите выход за пределами исходной папки.')
    if any((a.voice,a.srt,a.audio_track is not None)) and not a.video:p.error('Для аудио или SRT нужна запись.')
    return a

def import_video(pr,src):
    m=load(src/'manifest.json')
    if not m or not m.get('frames'):raise ValueError('Нужен manifest.json от videokonverter с кадрами.')
    paths=['manifest.json','report.md','report.docx','evidence.csv','coverage.csv','transcript.srt','hud.png','palette.png','level.png']
    for f in m['frames'].values():
        if Path(f['file']).suffix.lower() not in IMG:raise ValueError('Неверный тип кадра')
        paths.append(f['file'])
    paths.extend(x['contact_sheet'] for x in m.get('segments',[]) if x.get('contact_sheet') and Path(x['contact_sheet']).suffix.lower() in IMG)
    paths.extend('tables/'+q.name for q in (src/'tables').glob('*.csv'))
    for rel in paths:
        f=inside(src,rel)
        dest=inside(pr.out/'video',rel)
        if f.is_file():
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(f,dest)
    pr.source(src.name,'videokonverter',frames=len(m['frames']))

def main(argv=None):
    a=parse(argv)
    out=(a.render or a.out).resolve()
    if a.render and a.at:
        from studio.film import vk,ffmpeg
        from types import SimpleNamespace
        if not (out/'data/base.json').is_file():raise ValueError('Укажите результат анализа.')
        vk.exact_frames(SimpleNamespace(out=str(out/'video'),at=a.at,around=[]),{'ffmpeg':ffmpeg()})
    if not a.render:
        seed=a.game or a.video or a.snapshot or a.video_report or a.media[0]
        pr=Project(out,a.title or seed.stem)
        out.mkdir(parents=True,exist_ok=False)
        if a.snapshot or (a.game and a.game.suffix.lower() in ('.rbxl','.rbxlx')):
            from studio.places import collect
            collect(pr,a)
        elif a.game:
            from studio.package import collect
            collect(pr,a.game,a)
        if a.video:
            from studio.film import prepare
            prepare(pr,a)
        if a.video_report:import_video(pr,a.video_report)
        if a.screenshot and a.screenshot.suffix.lower() in IMG:
            target=out/('screen'+a.screenshot.suffix.lower())
            shutil.copyfile(a.screenshot,target)
            pr.data['screens'].append(dict(file=target.name,name=a.screenshot.name))
        for src in a.media:
            from studio.package import library
            library(pr,src)
        save(out/'data/base.json',pr.data)
        if a.review:shutil.copyfile(a.review,out/'review.json')
    render(out)
    if a.open:
        import webbrowser
        webbrowser.open((out/'index.html').as_uri())
    return out

if __name__=='__main__':
    try:main()
    except (ValueError,OSError) as exc:sys.exit('Ошибка: '+str(exc))
