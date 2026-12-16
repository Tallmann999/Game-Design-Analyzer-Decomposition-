"""Native videokonverter manifest + local fallback for machines without ffprobe."""
import sys,re,math,subprocess
from pathlib import Path
from types import SimpleNamespace
from .common import VIDEO,load,inside,rows
sys.path.insert(0,str(VIDEO))
import video as vk

def ffmpeg():
    exe=vk.resolve_tools()['ffmpeg']
    if not exe:
        import imageio_ffmpeg
        exe=imageio_ffmpeg.get_ffmpeg_exe()
    return exe

def fallback(src,_):
    cp=subprocess.run([ffmpeg(),'-nostdin','-hide_banner','-i',str(src)],capture_output=True,encoding='utf8',errors='replace')
    m=re.search(r'Duration: (\d+:\d+:\d+\.\d+)',cp.stderr)
    v=re.search(r'Stream #0:(\d+).*?Video:.*? (\d+)x(\d+)[ ,]',cp.stderr)
    if not m or not v:raise ValueError('Не удалось определить длительность и размер. Установите FFprobe.')
    length=vk.seconds(m[1])
    aud=[dict(number=i,stream_index=int(a),tags={},default=not i)
         for i,a in enumerate(re.findall(r'Stream #0:(\d+).*?Audio:',cp.stderr))]
    st=src.stat()
    return dict(source=dict(path=str(src),bytes=st.st_size,mtime_ns=st.st_mtime_ns),duration=length,
        duration_timecode=vk.timecode(length),audio_tracks=aud,video=dict(stream_index=int(v[1]),
        width=int(v[2]),height=int(v[3]),duration=length,fps=None,last_sample=max(0,length-.15)))

def prepare(pr,args):
    src=args.video
    out=pr.out/'video'
    tools=vk.resolve_tools()
    tools['ffmpeg']=ffmpeg()
    probe=vk.probe
    if not tools['ffprobe']:vk.probe=fallback
    try:
        vk.prepare(SimpleNamespace(video=str(src),out=str(out),step=args.step,srt=str(args.srt) if args.srt else None,
            voice=str(args.voice) if args.voice else None,voice_offset=0,audio_track=args.audio_track,language=args.language,
            no_whisper=args.no_whisper),tools)
    finally:vk.probe=probe
    m=load(out/'manifest.json')
    if not m['frames']:raise ValueError('Не прочитан ни один кадр.')
    if m['audio_tracks'] and not args.no_audio:
        # Keep a mixed track separate from individual game sounds.
        f=out/'track.mp3'
        cp=subprocess.run([tools['ffmpeg'],'-nostdin','-v','error','-i',str(src),
            '-map','0:a:'+str(args.audio_track or 0),'-vn','-b:a','128k',str(f)],capture_output=True)
        if cp.returncode==0 and f.is_file():
            pr.asset('Звуки','Дорожка записи',src.name,pr.path(f),detail='Микс из видео',bytes=f.stat().st_size)
        else: pr.note('Экспорт аудиодорожки недоступен.')
    pr.source(src.name,'Видео',duration=m['duration_timecode'],frames=len(m['frames']))
    if m['transcript']['status'] not in ('supplied','no_audio','disabled') and not (out/'transcript.srt').exists():
        pr.note('Нет расшифровки. Принимается SRT или локальный Whisper.')
    pr.link('Расшифровка',out/'transcript.srt')

def timeline(data,folder):
    from PIL import Image,ImageStat,ImageChops
    m=load(folder/'manifest.json')
    caps=[]
    if (folder/'transcript.srt').is_file():
        for block in re.split(r'\n\s*\n',(folder/'transcript.srt').read_text(encoding='utf-8-sig')):
            t=re.search(r'(\d+:\d+:\d+[,.]\d+)\s+-->\s+(\d+:\d+:\d+[,.]\d+).*\n([\s\S]*)',block)
            if t:caps.append((vk.seconds(t[1]),vk.seconds(t[2]),t[3].strip()))
    evidence={}
    for e in rows(folder/'evidence.csv'):
        evidence.setdefault(e['frame'],[]).append(e)
    prev=None
    frames=sorted(m['frames'].items(),key=lambda z:z[1]['requested_seconds'])
    for j,(fid,f) in enumerate(frames):
        t=f['requested_seconds']
        path=inside(folder,f['file'])
        if not path.is_file():raise ValueError(f'Кадр отсутствует: {fid}')
        with Image.open(path) as im:
            small=im.convert('RGB').resize((48,27))
            color='#%02x%02x%02x'%small.resize((1,1)).getpixel((0,0))
        diff=round(sum(ImageStat.Stat(ImageChops.difference(small,prev)).mean)/7.65,1) if prev else 0
        prev=small
        reason='Начало записи' if not j else 'Последний образец' if j==len(frames)-1 else 'Смена изображения' if diff>=12 else ''
        ev=evidence.get(fid,[])
        voice=' '.join(s for a,b,s in caps if a<=t<b)
        data['frames'].append(dict(id=fid,time=vk.timecode(t),sec=t,file='video/'+f['file'],
            caption=' · '.join(e['statement'] for e in ev if e['kind']=='screen'),evidence=ev,
            voice=voice,reason=reason,key=bool(reason or ev),color=color,change=diff))
    if not data['frames']:raise ValueError('Манифест не содержит кадров.')
    for src in data['sources']:
        if src['kind'] in ('Видео','videokonverter'):src['frames']=len(data['frames'])
    if caps:
        from bisect import bisect_right
        timing=[x[1]['requested_seconds']for x in frames]
        data['tables'].append(dict(title='Реплики',source='SRT',rows=[
            {'Начало':vk.timecode(a),'Конец':vk.timecode(b),'Текст':s,
             'Кадр':frames[max(0,bisect_right(timing,a)-1)][0]}for a,b,s in caps]))
    for title,fn in [('Доказательства','evidence.csv'),('Просмотр по минутам','coverage.csv')]:
        if rr:=rows(folder/fn):data['tables'].append(dict(title=title,source='Видео',rows=rr))
    for f in sorted((folder/'tables').glob('*.csv')):
        if rr:=rows(f):data['tables'].append(dict(title=f.stem,source='Видео',rows=rr))
    if (folder/'report.md').exists():
        data['story'].append(dict(title='Разбор видеозаписи',source='Наблюдения',text=(folder/'report.md').read_text(encoding='utf-8-sig')))
    for name in ['report.docx','report.md','hud.png','level.png','palette.png']:
        if (folder/name).is_file():data['links'].append(dict(name=name,file='video/'+name))
