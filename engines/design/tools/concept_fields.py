"""Extract authored game-design statements, without classifying unrelated records.

The collector is independent of the report writer. Source labels include the
normalized field path so that the priority can be reconstructed after JSON
round-tripping, without adding private keys to the output schema.
"""
from __future__ import annotations

from itertools import islice
import re

_LIMIT = 2500
_BAD_KEY = re.compile(
    r'passw(?:or)?d|password|credential|keystore|secret|token|keychain|api.?key|'
    r'private.?key|access.?key|authorization|cookie|session.?id|парол|секрет|токен|'
    r'уч[её]тн.{0,8}данн|\.env\b', re.I)
_BAD_TEXT = re.compile(
    r'-----BEGIN [\w ]*PRIVATE KEY|(?:password|passwd|secret|api[_ -]?key|token|'
    r'пароль|токен|секрет)\s*[:=]\s*\S|bearer\s+[a-z0-9._+/=-]{8,}|'
    r'\bsk-[a-zA-Z0-9_-]{20,}|https?://[^\s/:]+:[^\s/]+@', re.I)

def _norm(s):
    s = re.sub(r'([A-ZА-ЯЁ])([A-ZА-ЯЁ][a-zа-яё])', r'\1 \2', s[:640])
    return re.sub(r'[\W_]+', ' ', re.sub(r'([a-zа-яё0-9])([A-ZА-ЯЁ])',
                  r'\1 \2', s)).casefold().replace('ё','е').strip()

def _words(spec):
    return frozenset(_norm(x) for x in spec.split('|'))

def _clean(value):
    if not isinstance(value, str):
        return ''
    text = ' '.join(value[:10000].replace('\0','').encode('utf-8','replace').decode().split())
    if not text or _BAD_TEXT.search(text) or text.lower() in (
            'null','none','undefined','true','false','n/a','tbd','todo','-','—','...'):
        return ''
    return text[:_LIMIT]

def _dictionary(value):
    result = {}
    for key, child in islice(value.items(), 160):
        if not isinstance(key,str) or len(key)>160 or _BAD_KEY.search(key):
            continue
        key = _norm(key)
        if key and not _BAD_KEY.search(key):
            result[key] = child
    return result

_FIELDS = {
    'Название':'game name|game title|project title|working title|название игры|рабочее название|название проекта|title|название|name|имя игры',
    'Замысел':'game concept|game pitch|high concept|elevator pitch|one liner|game idea|game description|concept|pitch|synopsis|premise|vision|main idea|idea|концепция игры|концепт игры|идея игры|замысел игры|основная идея|описание игры|замысел|концепция|концепт|питч|идея|суть|описание|description|summary',
    'Жанр':'game genre|genre|genres|жанр игры|жанр|жанры',
    'Роль игрока':'player role|player fantasy|player identity|who you play|role|роль игрока|роль|фантазия игрока|за кого играет игрок|кто игрок',
    'Цель':'game objective|game goal|main objective|main goal|player goal|player objective|objective|objectives|goal|goals|главная цель|основная цель|цель игры|цель игрока|цель|цели',
    'Основной цикл':'core loop|core game loop|core gameplay loop|primary loop|main loop|game loop|gameplay loop|main gameplay loop|core cycle|основной цикл|основной игровой цикл|базовый цикл|базовый игровой цикл|игровой цикл|главный цикл|ядро цикла|кор луп|корлуп',
    'Завершение':'win condition|win conditions|victory condition|victory conditions|end condition|ending condition|completion condition|session end|end state|victory|win|ending|completion|условие победы|условия победы|условие завершения|условия завершения|конец игры|завершение сессии|завершение|победа|финал',
    'Поражение':'lose condition|loss condition|failure condition|fail condition|defeat condition|lose conditions|failure conditions|loss conditions|failure state|fail state|game over|defeat|failure|loss|lose|поражение|проигрыш|условие поражения|условия поражения|условие проигрыша|условие провала|провал',
    'Основная механика':'core mechanic|core mechanics|core gameplay mechanic|primary mechanic|main mechanic|main mechanics|central mechanic|core action|основная механика|основные механики|главная механика|базовая механика|ключевая механика|основное действие|кор механика',
    'Мета-механика':'meta mechanic|meta mechanics|metagame mechanic|meta game mechanic|meta system|мета механика|метамеханика|мета механики|метамеханики|мета система',
    'Мета-цикл':'meta loop|meta game loop|metagame loop|meta cycle|long term loop|outer loop|мета цикл|метацикл|мета игровой цикл|мета луп|металуп|долгосрочный цикл',
    'Цель сессии':'session goal|session goals|session objective|session objectives|run goal|short term goal|цель сессии|цель игровой сессии|цель забега|краткосрочная цель|цель раунда',
    'Прогрессия':'progression|progression system|progression model|player progression|game progression|meta progression|metaprogression|advancement|прогрессия|прогресс|развитие|развитие игрока|прогрессия игрока|система прогрессии|мета прогрессия|метапрогрессия',
    'Выбор':'choice|choices|meaningful choice|meaningful choices|player choice|player choices|decision|decisions|player decisions|key decisions|trade offs|выбор|решение|решения|выбор игрока|решения игрока|ключевые решения|значимый выбор|дилемма',
    'Последствия':'consequence|consequences|choice consequences|outcomes|tradeoffs|последствие|последствия|последствия выбора|результат выбора|последствия решений|компромиссы',
    'Вызов':'challenge|challenges|core challenge|main challenge|obstacle|obstacles|difficulty|вызов|вызовы|главный вызов|основной вызов|сложность|препятствия|препятствие',
    'Обратная связь':'feedback|game feedback|player feedback|feedback loop|game response|feedback system|обратная связь|реакция игры|ответ игры|отклик|фидбек',
    'Мотивация':'motivation|player motivation|player motivations|player drivers|why play|why return|retention motivation|мотивация|мотивация игрока|зачем играть|причина возвращаться',
    'Аудитория':'target audience|audience|target players|target player|target demographic|целевая аудитория|аудитория|целевые игроки|ца',
    'Особенность':'unique selling point|unique selling proposition|unique feature|key feature|unique hook|hook|usp|differentiator|distinctive feature|особенность|ключевая особенность|отличительная черта|отличие|уникальность|уникальная особенность|фишка|утп',
    'Сеттинг':'game setting|setting|world setting|game world|world|сеттинг|мир игры|игровой мир|мир|место действия',
    'Долгосрочная цель':'long term goal|long term goals|long term objective|longterm goal|ultimate goal|meta goal|meta objective|долгосрочная цель|долгосрочные цели|глобальная цель|конечная цель|мета цель|метацель',
    'Сохраняется':'persists|persists between sessions|persisted|persistent|persistent progress|persistent items|persistent state|persistence|kept|keeps|what persists|what carries over|carry over|carries over|carryover|retained|saved between sessions|сохраняется|сохраняются|что сохраняется|что остается|остается|сохраняемый прогресс|сохраняется между сессиями|переносится',
    'Сбрасывается':'reset|resets|what resets|reset on death|resets on death|session reset|resets each session|lost on failure|lost on death|сброс|сбрасывается|сбрасываются|что сбрасывается|что теряется|теряется|сбрасывается между сессиями|обнуляется',
    'Пример сессии':'session example|example session|sample session|session scenario|session flow|session walkthrough|typical session|example run|пример сессии|пример игровой сессии|типичная сессия|сценарий сессии|пример забега|ход сессии',
}
_LABEL = {key:label for label,spec in _FIELDS.items() for key in _words(spec)}
_LABEL.update(dict.fromkeys(_words('core meta link|core to meta|core meta connection|loop connection|session impact|связь core и meta|связь циклов|влияние на следующую сессию'),'Связь циклов'))
for _field,_spec in (
    ('Название','working name|название проекта игры'),
    ('Замысел','one sentence pitch|short pitch|short description|short concept|game vision|краткое описание|краткий замысел|суть игры'),
    ('Основной цикл','core loop steps|gameplay cycle|main cycle|игровой процесс по шагам'),
    ('Мета-цикл','meta loop steps|metagame cycle|внешний цикл'),
    ('Цель сессии','session target|goal of session|цель на сессию'),
    ('Вызов','main obstacle|central challenge|основная сложность'),
    ('Поражение','fail conditions|loss condition|failure criteria|критерии поражения'),
    ('Особенность','selling point|unique selling points|отличительная особенность|уникальное предложение'),
    ('Сохраняется','permanent progress|persistent data|what is saved|saved progress|постоянный прогресс|что сохраняется между сессиями'),
    ('Сбрасывается','reset each session|what is reset|temporary progress|временный прогресс|что сбрасывается между сессиями'),
):
    _LABEL.update(dict.fromkeys(_words(_spec),_field))
_GENERIC = _words('name|title|название|description|описание|summary|role|роль|goal|цель|objective|idea|идея|world|мир|difficulty|reset|progress')
_CORE = _words('core|core gameplay|gameplay core|game core|core mechanic|core mechanics|main mechanic|primary mechanic|ядро|игровое ядро|ядро игры|основная механика|базовая механика|кор механика')
_META = _words('meta|metagame|meta game|meta gameplay|meta mechanic|meta mechanics|мета|мета игра|метаигра|мета механика|метамеханика')
_MAIN = _words('game concept|concept|game design|game design document|design document|gdd|concept document|game overview|design brief|game brief|концепт|концепт игры|концепция|концепция игры|дизайн игры|геймдизайн|дизайн документ|диздок')
_PARENT = _words('game|gameplay|design|project|overview|general|игра|геймплей|проект|обзор|описание игры|игровой процесс')
_SESSION = _words('session|run|game session|сессия|игровая сессия|забег')
_PLAYER = _words('player|игрок')
_MECHANICS = _words('mechanics|gameplay mechanics|game mechanics|игровые механики|механики')
_SECTIONS = _MAIN | _PARENT | _CORE | _META | _PLAYER | _SESSION | _words('progression|прогрессия|persistence|meta progression|мета прогрессия|game rules|правила игры')
_DOCS = _MAIN | _PARENT | _CORE | _META | _words('high concept|pitch|game mechanics|core loop|основной цикл|мета цикл|концепт проект')
_ANCHOR = _words('game name|game title|game concept|game description|high concept|core loop|gameplay loop|game loop|core gameplay loop|core mechanic|meta mechanic|meta loop|player role|game genre|название игры|замысел игры|концепт игры|основная механика|мета механика|мета цикл|метацикл|основной цикл|игровой цикл|роль игрока|жанр игры')
_BLOCK = _words('items|item|inventory|catalog|products|product|weapons|weapon|assets|weapons data|equipment|shop|offers|quests|tasks|recipes|characters|characters data|localization|translations|strings|locales|предмет|предметы|каталог|инвентарь|экипировка|товары|магазин|задания|рецепты|персонажи|локализация|переводы')
_LOOPS = {'Основной цикл','Мета-цикл','Пример сессии'}
_STEPS = ('steps','stages','sequence','actions','phases','flow','cycle','этапы','шаги','порядок','последовательность','действия','фазы')
_HEAD = ('title','name','label','название','имя','заголовок')
_TEXT = ('text','description','summary','value','details','overview','pitch','idea','what','текст','описание','суть','значение','подробности','идея')
_ACTION = ('action','player action','input','step','verb','действие','действие игрока','шаг','ввод','глагол')
_RESULT = ('response','outcome','result','effect','reward','ответ','результат','эффект','награда')
_LOOP = _words('loop|cycle|цикл|игровой цикл|фазы') | set(_STEPS)
_MECHANIC = _words('mechanic|mechanics|механика|механики|основное действие|действие|action')

def _render(value,field,depth=0,budget=None):
    """Render a small set of narrative structures, never serialize arbitrary dictionaries."""
    if budget is None:budget=[112]
    if budget[0]<=0 or depth>5:return ''
    budget[0]-=1
    if isinstance(value,str):return _clean(value)
    if isinstance(value,list):
        sep=' → ' if field in _LOOPS else ' · '
        pieces=[];length=0
        for item in value[:48]:
            text=_render(item,field,depth+1,budget)
            if text:pieces.append(text);length+=len(text)
            if length>=_LIMIT or budget[0]<=0:break
        return sep.join(pieces)[:_LIMIT]
    if not isinstance(value,dict):return ''
    d=_dictionary(value)
    def pick(keys):
        for key in keys:
            if key not in d:continue
            text=_render(d[key],field,depth+1,budget)
            if text:return text
        return ''
    if field in _LOOPS:
        steps=pick(_STEPS)
        if steps:return steps
    if field=='Название':return pick(_HEAD+_TEXT)
    if field=='Замысел':return pick(_TEXT+('premise','vision','замысел','описание игры'))
    title=pick(_HEAD)
    body=pick(_TEXT)
    action=pick(_ACTION)
    result=pick(_RESULT)
    if not any((body,title,action,result)):
        if field in ('Основная механика','Мета-механика'):
            return pick(('mechanic','механика','mechanics','механики'))
        return pick(('condition','conditions','criteria','условие','условия','критерии','points','пункты','examples','примеры')+_STEPS)
    unique=[]
    for piece in (title,body,action,result):
        if piece and piece not in unique:unique.append(piece)
    return (' → ' if field in _LOOPS else ' · ').join(unique)[:_LIMIT]

def _score(source):
    label=source.casefold()
    key=label.rsplit('/',1)[-1]
    score=0 if key in _GENERIC else 6
    if key in _ANCHOR:score+=4
    parts=label.split('/')
    if any(p in _MAIN for p in parts[:-1]):score+=4
    if any(p in _CORE|_META|_SESSION for p in parts[:-1]):score+=2
    if any(p.rsplit('.',1)[0] in _MAIN for p in parts):score+=3
    return score

def _put(target,field,text,source,ref):
    if not text:return
    source=_clean(source)
    if not source:return
    old=target.get(field)
    if old:
        before=_score(old.get('source',''))
        after=_score(source)
        if before>after or (before==after and len(old['text'])>=len(text)):return
    target[field]={'text':text[:_LIMIT],'source':source,'ref':ref}

def _special(scope,key):
    field=_LABEL.get(key)
    if scope in ('core loop','основной цикл') and key in _LOOP:return 'Основной цикл'
    if scope in ('meta loop','мета цикл') and key in _LOOP:return 'Мета-цикл'
    if scope in _CORE|_META:
        meta=scope in _META
        if key in _LOOP:return 'Мета-цикл' if meta else 'Основной цикл'
        if key in _ACTION:return None  # The full action + result pair was handled as a unit.
        if key in _MECHANIC:return 'Мета-механика' if meta else 'Основная механика'
        if field=='Цель':return 'Долгосрочная цель' if meta else 'Цель сессии'
        if field in ('Название','Замысел'):return None
    elif scope in _SESSION:
        if field=='Цель':return 'Цель сессии'
        if key in ('example','sample','scenario','пример','сценарий','flow'):return 'Пример сессии'
        if key in _LOOP:return 'Основной цикл'
        if field in ('Название','Замысел'):return None
    elif scope in _PLAYER:
        if field not in ('Роль игрока','Мотивация','Выбор','Последствия','Цель','Долгосрочная цель','Прогрессия'):return None
    elif scope in ('progression','прогрессия','persistence','meta progression','мета прогрессия'):
        if field=='Цель':return 'Долгосрочная цель'
        if field in ('Название','Замысел'):return None
    elif key in ('loop','цикл'):return 'Основной цикл'
    return field

def collect(target:dict,d:dict,doc:str,name:str,ref:str,path:str,depth:int):
    """Merge concept fields into target. The caller may also visit every nested node."""
    if not isinstance(d,dict) or not d or depth>6 or len(path)>1400:return
    if _BAD_KEY.search(name+path) or _BAD_KEY.search(str(ref)) or _BAD_TEXT.search(str(ref)):return
    doc=_norm(doc)
    parts=[_norm(p) for p in path.split('/') if p and not p.isdecimal()]
    if doc in _BLOCK or any(p in _BLOCK for p in parts):return
    scope=parts[-1] if parts else doc
    if depth and scope not in _SECTIONS:return
    record=_dictionary(d)
    strong=bool(_ANCHOR.intersection(record))
    dedicated=doc in _DOCS or any(p in _MAIN for p in parts)
    if depth and not dedicated and not strong and scope not in _MAIN|_CORE|_META:return
    if not depth and not dedicated and not strong and not (_MAIN|_META|_CORE|_PARENT).intersection(record):
        return
    quota=[36]
    def visit(data,owner,where,steps,known):
        if steps>4 or quota[0]<=0:return
        quota[0]-=1
        explicit=known or owner in _MAIN or bool(_ANCHOR.intersection(data))
        concept_record=any(k in _MAIN and isinstance(v,(str,dict)) for k,v in data.items())
        substantive=any(k in data for k in _MECHANIC|_LOOP|_ANCHOR|set(_ACTION))
        if owner in _CORE|_META and (explicit or substantive) and (owner not in ('meta','мета') or substantive):
            field='Мета-механика' if owner in _META else 'Основная механика'
            _put(target,field,_render(data,field),name+where,ref)
        for key,v in data.items():
            source=where+'/'+key
            if key in _MECHANICS and isinstance(v,dict):
                inner=_dictionary(v)
                inner={k:x for k,x in inner.items() if k in _CORE|_META}
                if inner:visit(inner,owner,source,steps+1,explicit)
                continue
            field=_special(owner,key)
            if key in _CORE|_META and not isinstance(v,dict):
                field='Мета-механика' if key in _META else 'Основная механика'
            if field and (explicit or concept_record or key in _ANCHOR):
                if field in ('Название','Замысел') and key in _GENERIC and not explicit:continue
                if key in ('meta','мета') and not isinstance(v,(dict,list)) and not dedicated:continue
                _put(target,field,_render(v,field),name+source,ref)
            if key not in _SECTIONS or not isinstance(v,(dict,list)):continue
            if key in _PARENT|_PLAYER|_SESSION and not explicit and key not in ('game','игра'):continue
            if key in _META|_CORE and not explicit and isinstance(v,dict):
                sub=_dictionary(v)
                if not any(k in sub for k in _LOOP|_MECHANIC|_ANCHOR):continue
            for idx,child in enumerate(v[:6] if isinstance(v,list) else [v]):
                if isinstance(child,dict) and quota[0]>0:
                    suffix='/'+str(idx) if isinstance(v,list) else ''
                    visit(_dictionary(child),key,source+suffix,steps+1,
                          explicit or key in _MAIN|_CORE|_META or key in ('game','игра'))
    visit(record,scope,path,0,dedicated or strong)
