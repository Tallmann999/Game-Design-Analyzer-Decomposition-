"""Create an offline first-pass design evidence report without executing game data."""
import collections,re,html
from pathlib import Path
sections=[
 ('Задания и сюжет','Основной цикл и обучение','Какая первая цель даёт предмет, где он понадобится дальше и как сообщают об ошибке?','tutor|quest|mission|story|chapter|task|learning|intro|обучен|задач'),
 ('Прогрессия','Уровни и доступ','Нужны порог опыта, предварительное задание и фактическое условие допуска. Проверить каждое отдельно.','experience|unlock|level|skill|perk|xp_|rank|reputation|уров|опыт|репутац'),
 ('База и крафт','Станки, база и крафт','Проследить путь от сырья до готового результата. Какой станок завершит заказ последним?','workbench|craft|recipe|building|furniture|shelter|foundation|рецепт|станок'),
 ('Зоны и рейды','Зоны, возврат и добыча','Разделить запуск таймера, обновление содержимого и закрытие доступа. С какой вероятностью появляется сам контейнер?','spawn|loot|drop|container|zone|raid|location|map_|cooldown|reset|обновле|зон|таймер'),
 ('Предметы и бой','Инвентарь и сложность','Сопоставить тип, стоимость, редкость и потерю предмета. Сравнить здоровье противников в разных местах.','inventory|item|weapon|damage|durabil|health|rarity|armor|monster|предмет|здоровье|урон'),
 ('Экономика','Валюты и магазин','Откуда берётся валюта и куда уходит? Отмечать регион, площадку и дату каждой цены.','shop|cost|offer|store|currency|price|product|vip|purchase|coin|магазин|покупк|цен[аы]'),
 ('Сезоны и события','Временные события','Что сохраняется после завершения события, когда начисляют заработанное и чем ограничены повторы?','season|schedule|calendar|event|battlepass|сезон|событ'),
 ('Совместная игра','Социальные системы','Что принадлежит игроку, что общему отряду и как учитывается уход участника?','clan|coop|party|guild|multiplayer|social|friend|pvp|клан|гильди'),
 ('Интерфейс и арт','Интерфейс и читаемость','Какие элементы видны постоянно? Отдельно проверить области касания и сигнал об изменении состояния.','button|icon|ui/|hud|sprite|texture|interface|dialog|window|panel|иконк|экран')]
def build(out,s,rows,nums,log,localized=None):
 def esc(t,n=150):return html.escape(' '.join(str(t).split())[:n],quote=True)
 def table(h,entries):
  return '<table><tr>'+''.join('<th>'+esc(x)+'</th>' for x in h)+'</tr>'+''.join('<tr>'+''.join('<td>'+esc(x,185)+'</td>' for x in row)+'</tr>' for row in entries)+'</table>'
 page=['''<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'"><title>Игровые системы и доступные данные</title><style>
 body{font:16px/1.48 "Segoe UI",sans-serif;max-width:1060px;margin:auto;background:#f4f4ed;color:#153a34;padding:3vw}header{background:#153a34;color:#fff;padding:22px;border-radius:9px}a{color:#11685b}header a{color:#d2ed9a}h1{font-size:clamp(23px,3vw,40px);margin:8px 0;overflow-wrap:anywhere}h2{font-size:22px;margin:26px 0 4px}p{margin:8px 0 12px}strong{color:#8f5217}nav{display:flex;flex-wrap:wrap;gap:12px}table{width:100%;border-collapse:collapse;table-layout:fixed}td,th{padding:10px;font-size:14px;overflow-wrap:anywhere;text-align:left;vertical-align:top}th{background:#245349;color:white}td{background:#fff;border-bottom:1px solid #dfe6dc}tr:nth-child(odd) td{background:#e8eee6}tr{break-inside:avoid}h2{break-after:avoid}@media print{body{padding:0}nav{display:none}header{background:#fff;color:#123}}</style><header><a href="index.html">К началу</a>　 <a href="Концепт.html">Концепт</a>　 <a href="Механики.html">Все механики</a><h1>''',esc(s['file']),'</h1>','<div>В индексе '+str(s['files'])+' файлов. Прочитано контейнеров Unity '+str(s['read'])+' из '+str(s['containers'])+'. Пропуски и ошибки — '+str(len(log))+'.</div></header>']
 page+=['<p><strong>Первичный анализ для геймдизайнера.</strong> Примеры сгруппированы по словам в путях и ключах. Одна строка может относиться к нескольким системам. Эти совпадения не доказывают, что правило активно, а величина измеряется в определённых единицах. Проверяйте версии и значения в игре.</p><nav>']
 page.extend(f'<a href="#s{i}">{name}</a>' for i,(_,name,_,_) in enumerate(sections,1));page.append('</nav>')
 localized=localized or []
 for j,(group,title,question,pat) in enumerate(sections,1):
  want=re.compile(pat,re.I).search
  loc=[x for x in localized if x[0]==group or want(x[1])]
  values=[x for x in nums if x[0]==group or want(str(x[1])+' '+str(x[2]))]
  art=[x for x in rows if x[0]==group or want(x[2]+' '+x[3])]
  page+=['<h2 id="s%d">%02d　%s</h2>'%(j,j,title),'<p>'+question+'</p>']
  page.append('<p><strong>Совпадений</strong>　Ключи '+str(len(loc))+'　Объекты и файлы '+str(len(art))+'　Числовые поля '+str(len(values))+'</p>')
  if loc:page.append(table(['Пример ключа','Текст 1','Текст 2'],[x[1:4] for x in loc[:4]]))
  if values:page.append(table(['Источник','Путь к полю','Значение'],[[x[1],x[2],x[4]] for x in values[:5]]))
  if art:
   examples=list(dict.fromkeys(x[2] or x[3] for x in art))[:5]
   page.append('<p>Примеры файлов и объектов — '+', '.join(esc(x,80) for x in examples)+'.</p>')
  if not values:page.append('<p>Числа для этой темы не найдены в доступных таблицах. Неизвестные параметры оставлены без оценки.</p>')
 if log:page+=['<h2>Что пропущено</h2>',table(['Запись','Причина'],[[r[0],' / '.join(map(str,r[1:]))] for r in log[:10]])]
 page.append('<p>Для личного исследования. Права на исходные материалы остаются у их владельцев.</p></html>')
 (Path(out)/'design.html').write_text(''.join(page),encoding='utf-8',errors='replace')
