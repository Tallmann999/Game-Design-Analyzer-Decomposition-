'use strict'
const d=window.ATLAS,page=document.body.dataset.page,main=document.querySelector('#content'),actions=document.querySelector('#actions')
function el(tag,cls='',...kids){
  const n=document.createElement(tag);if(cls)n.className=cls;n.append(...kids);return n
}
const div=(cls,...args)=>el('div',cls,...args),sub=t=>el('p','sub',t),fmt=n=>n.toLocaleString('ru-RU'),label=t=>el('span','pill',t)
const head=t=>el('h2','',t),bar=(...a)=>div('bar',...a),panel=(...a)=>div('panel column',...a)
const str=v=>v==null?'':typeof v==='object'?JSON.stringify(v):String(v)
function btn(t,click,cls=''){const b=el('button',cls,t);b.onclick=click;return b}
function anchor(title,url,cls=''){const a=el('a',cls,title);a.href=url;return a}
function dl(title,url,name='',cls=''){
  const a=anchor(title,url,'btn '+cls)
  a.download=(name||url.split('/').pop()).replace(/[\\/:*?"<>|]/g,'_')
  if(location.protocol==='file:'){
    const preview=window.DOWNLOADS?.[url]
    if(preview)a.onclick=async e=>{
      e.preventDefault()
      try{download(await getBytes({preview}),a.download,'application/octet-stream')}
      catch{location.href=a.href}
    }
    else if(!url.startsWith('blob:')){
      a.title='Если файл откроется в браузере, нажмите Ctrl+S'
      a.target='_blank'
    }
  }
  return a
}
function download(data,name,type='application/json'){
  const url=URL.createObjectURL(new Blob([data],{type})),a=dl('',url,name)
  a.click();setTimeout(()=>URL.revokeObjectURL(url),5000)
}
const keys=rows=>[...new Set(rows.flatMap(r=>Object.keys(r)))]
function csv(rows,name){
  const fields=keys(rows)
  function quote(v){
    let s=str(v)
    if(/^\s*[+=@-]/.test(s)&&!/^-\d+(\.\d+)?$/.test(s))s="'"+s
    return '"'+s.replaceAll('"','""')+'"'
  }
  const lines=[fields.map(quote).join(','),...rows.map(r=>fields.map(k=>quote(r[k])).join(','))]
  download('\ufeff'+lines.join('\r\n'),name+'.csv','text/csv;charset=utf-8')
}
function meta(obj){
  const m=div('meta')
  for(const [k,v] of Object.entries(obj))if(str(v)!=='')m.append(el('b','',k),el('span','',str(v)))
  return m
}
function search(hint,run){
  const s=el('input');s.type='search';s.placeholder=hint;s.setAttribute('aria-label',hint)
  let timer;s.oninput=()=>{clearTimeout(timer);timer=setTimeout(run,140)};return s
}
const contains=(obj,q)=>!q||JSON.stringify(obj).toLowerCase().includes(q.trim().toLowerCase())
function menu(title,pairs,change){
  const s=el('select');s.setAttribute('aria-label',title)
  for(const [value,text] of pairs)s.add(new Option(text,value))
  s.onchange=change;return s
}
function pager(total,p,n,go){
  const last=Math.max(0,Math.ceil(total/n)-1)
  const l=btn('←',()=>go(p-1)),r=btn('→',()=>go(p+1))
  l.disabled=p===0;r.disabled=p>=last;l.title='Назад';r.title='Далее'
  return div('spread',sub('Найдено '+fmt(total)),bar(l,sub((p+1)+' / '+(last+1)),r))
}
function image(url,text){
  const img=el('img');img.alt=text;img.src=url;img.loading='lazy';return img
}
function picture(f){
  const wrap=div('column'),pic=div('picture',image(f.file,f.caption||f.name||f.id))
  wrap.append(pic)
  if(f.areas?.length){
    pic.classList.add('marked')
    const names=bar(btn('Зоны UI',e=>{pic.classList.toggle('hidden');e.target.classList.toggle('on')},'on'))
    f.areas.forEach(({x,y,w,h,label:l},i)=>{
      const box=div('box',el('b','',String(i+1)));box.title=l||''
      Object.assign(box.style,{top:y+'%',left:x+'%',width:w+'%',height:h+'%'})
      pic.append(box);names.append(sub((i+1)+' · '+(l||'Область')))
    })
    wrap.append(names)
  }
  return wrap
}
function frameLink(v){
  return /^F\d{9,}$/.test(str(v))?anchor(v,'index.html#'+v):str(v)
}
document.title=d.title+' · '+document.title
document.querySelector('h1').textContent=d.title
document.querySelector('#source').textContent=d.sources.map(s=>s.kind).join('  /  ')+'   ·   '+document.querySelector('nav [aria-current]').lastChild.textContent
if(page==='index')overview()
else if(page==='balance')balance()
else catalog(page==='audio')

function overview(){
  actions.append(dl('↓ Данные JSON','data/story.json'),btn('Печать / PDF',()=>print()))
  const stats=div('stats')
  ;['Кадры','Таблицы','Визуальные объекты','Звук'].forEach((name,i)=>{
    const a=anchor(name,['#timeline','balance.html','assets.html','audio.html'][i],'stat panel')
    a.append(el('strong','',fmt(d.counts[i])));stats.append(a)
  })
  main.append(stats)
  const cards=div('cards'),more=div('cards')
  for(const [i,s] of d.story.entries())(i<3?cards:more).append(panel(div('spread',el('h3','',s.title),label(s.source)),el('p','prose',s.text)))
  if(!d.story.length)cards.append(panel(head('Что можно установить'),el('p','',d.frames.length?'Доступна хронология записи. Выводы о целях и правилах добавляются после просмотра кадров.':'Сводка построена по файлам. Для описания игрового цикла нужны подтверждённые наблюдения или описание проекта.')))
  main.append(cards)
  if(more.children.length){
    const extra=el('details','',el('summary','','Подробнее об игре · '+more.children.length+' разделов'),more)
    if(!d.frames.length)extra.open=true
    main.append(extra)
  }
  const section=div('stack');section.id='timeline';main.append(section)
  if(d.frames.length)timeline(section)
  if(d.screens.length){
    const screens=div('cards')
    for(const s of d.screens)screens.append(panel(picture(s),dl('↓ '+s.name,s.file)))
    section.append(screens)
  }
  if(!d.frames.length)section.append(sub('Видеозапись не приложена. Данные игры доступны в отдельных разделах.'))
  const sources=el('details','',el('summary','', 'Источники и приложения · '+(d.sources.length+d.links.length)))
  const list=div('column')
  for(const s of d.sources)list.append(meta({'Файл':s.name,'Тип':s.kind,'Длительность':s.duration,'Кадры':s.frames,'Файлы':s.files,'SHA-256':s.sha}))
  list.append(bar(...d.links.map(x=>dl('↓ '+x.name,x.file))))
  sources.append(list);main.append(sources)
  if(d.notes.length)main.append(div('note column',el('h3','','Границы анализа'),...d.notes.map(n=>el('p','',n))))
}
function timeline(root){
  const q=search('Время, описание или реплика',()=>show())
  const mode=menu('Отбор кадров',[['all','Все кадры'],['key','Важные'],['caption','С описанием'],['areas','С разметкой UI']],()=>show())
  const target=div('column'),strip=div('strip'),counter=label(''),toPrint=div('printonly')
  root.append(div('spread',bar(head('Хронология'),counter),bar(q,mode)),target,strip,toPrint)
  let index=0,frames=[]
  function move(i,hash=true){
    if(i<0||i>=frames.length)return
    index=i;const f=frames[i]
    if(hash)location.hash=f.id
    const l=btn('←',()=>move(i-1)),r=btn('→',()=>move(i+1))
    l.disabled=i===0;r.disabled=i===frames.length-1
    const text=div('column',div('spread',el('h2','code',f.time),bar(l,r)),bar(label(f.key?'Важный':'Выборка'),sub(f.reason||f.id)))
    text.append(el('h3','',f.caption||'Без описания кадра'))
    text.append(meta({'Состояние':f.state,'Действие':f.action,'Результат':f.result,'Реплика':f.voice,'Изменение':f.change+' % пиксельной разницы'}))
    for(const e of f.evidence||[])if(e.kind!=='screen')text.append(sub(e.kind+' · '+e.statement))
    text.append(bar(dl('↓ Кадр',f.file,f.id+'.png'),anchor('В полном размере ↗',f.file)))
    target.replaceChildren(div('panel viewer',picture(f),text))
    counter.textContent=fmt(i+1)+' / '+fmt(frames.length)
    strip.replaceChildren()
    const first=Math.max(0,Math.min(i-6,frames.length-18))
    frames.slice(first,first+18).forEach((a,j)=>{
      const b=btn((a.key?'◆ ':'')+a.time,()=>move(first+j),a===f?'on':'')
      b.prepend(image(a.file,a.caption||a.id));strip.append(b)
      b.title=a.caption||a.reason||a.id
    })
    const b=strip.querySelector('.on')
    if(b)strip.scrollLeft=b.offsetLeft-strip.offsetLeft-strip.clientWidth/2+68
  }
  function show(fid){
    frames=d.frames.filter(f=>(mode.value==='all'||(mode.value==='areas'?f.areas?.length:f[mode.value]))&&contains(f,q.value))
    if(!frames.length){target.replaceChildren(sub('Кадры не найдены.'));strip.replaceChildren();counter.textContent='0';return}
    move(Math.max(0,frames.findIndex(x=>x.id===fid)),false)
  }
  function jump(){
    const id=location.hash.slice(1)
    if(!/^F\d+$/.test(id))return
    if(frames[index]?.id!==id||!target.children.length){mode.value='all';q.value='';show(id)}
  }
  show(location.hash.slice(1))
  if(location.hash.startsWith('#F'))root.scrollIntoView()
  addEventListener('hashchange',jump)
  addEventListener('keydown',e=>{if(e.target.tagName.match(/INPUT|SELECT/))return
    if(e.key==='ArrowRight')move(index+1)
    if(e.key==='ArrowLeft')move(index-1)
  })
  addEventListener('beforeprint',()=>{
    toPrint.replaceChildren()
    for(const f of frames.filter(x=>x.key)){
      const img=image(f.file,f.id);img.loading='eager'
      toPrint.append(el('figure','',img,el('figcaption','',[f.time,f.caption,f.action,f.result,f.reason].filter(Boolean).join(' · '))))
    }
  })
}
function balance(){
  actions.append(dl('↓ Список таблиц','data/tables.json'))
  if(!d.tables.length){main.append(panel(head('Пока нет таблиц'),sub('Добавьте игровые параметры или наблюдения в review.json.')));return}
  let idx=0,p=0,sort='',dir=1,filtered=[]
  const n=80,box=div('column'),q=search('Поиск по строкам',reset)
  const choose=menu('Таблица',d.tables.map((t,i)=>[i,t.title+' · '+fmt(t.rows.length)]),()=>{idx=+choose.value;sort='';q.value='';reset()})
  function reset(){p=0;update()}
  function update(){
    const t=d.tables[idx],terms=q.value
    filtered=t.rows.filter(r=>contains(r,terms))
    if(sort)filtered.sort((a,b)=>{
      const x=str(a[sort]),y=str(b[sort]),numeric=/^-?\d+(\.\d+)?$/
      return dir*(numeric.test(x)&&numeric.test(y)?Number(x)-Number(y):x.localeCompare(y,'ru',{numeric:true}))
    })
    const columns=keys(t.rows),table=el('table'),top=el('tr'),body=el('tbody')
    for(const k of columns)top.append(el('th','',btn(k+(sort===k?(dir===1?' ↑':' ↓'):''),()=>{dir=sort===k?-dir:1;sort=k;reset()})))
    table.append(el('thead','',top),body)
    for(const r of filtered.slice(n*p,n*p+n)){
      const tr=el('tr');for(const k of columns)tr.append(el('td','',frameLink(r[k])));body.append(tr)
    }
    const nav=pager(filtered.length,p,n,i=>{p=i;update()})
    box.replaceChildren(div('spread',bar(head(t.title),label(t.source)),bar(dl('↓ CSV',t.file,t.title+'.csv','primary'),dl('↓ JSON',t.json,t.title+'.json'),btn('↓ Выборка CSV',()=>csv(filtered,t.title)))),nav,div('scroll',table))
  }
  main.append(bar(choose,q),panel(box));update()
}

function catalog(audio){
  let items=[],p=0,cleanup,selected
  const n=55
  const files=d.items.filter(x=>x.file).length
  actions.append(dl('↓ Реестр CSV','tables/'+(audio?'audio':'assets')+'.csv'),dl('↓ Каталог JSON','data/catalog.json'))
  if(!d.items.length){
    main.append(panel(head(audio?'Нет записей звука':'Визуальных ресурсов нет'),sub(audio?'Если исходник без звука, к сборке можно приложить локальные файлы через --media.':'Добавьте локальную папку ресурсов или разметку экранов в review.json.')))
    return
  }
  const q=search('Название, ID, ссылка или путь',filter)
  const type=menu('Категория',[['','Все категории'],...[...new Set(d.items.map(a=>a.kind))].sort().map(k=>[k,k+' · '+fmt(d.items.filter(a=>a.kind===k).length)])],filter)
  const mode=menu('Наличие файла',[['','Все записи'],['yes','С файлом · '+fmt(files)],['no','Только описание · '+fmt(d.items.length-files)]],filter)
  const left=div('panel column'),right=div('panel column')
  const save=btn('↓ Выборка CSV',()=>csv(items.map(({preview,properties,...rest})=>rest),audio?'audio':'assets'))
  const tools=bar(q);if(!audio)tools.append(type)
  tools.append(mode,save);main.append(tools,div('split',left,right))
  function clear(){
    if(cleanup){cleanup();cleanup=null}
    const a=right.querySelector('audio');if(a)a.pause()
    right.replaceChildren()
  }
  function filter(){
    items=d.items.filter(a=>(!type.value||type.value===a.kind)&&(!mode.value||!!a.file===(mode.value==='yes'))&&contains(a,q.value))
    p=0;list()
  }
  function list(init){
    const shelf=div('column shelf'),nav=pager(items.length,p,n,i=>{p=i;list()})
    left.replaceChildren(nav,shelf)
    if(!items.length){clear();right.append(sub('Ничего не найдено. Измените условия поиска.'));return}
    const chunk=items.slice(p*n,p*n+n)
    for(const a of chunk){
      const ext=a.file?.split('.').pop()
      const thumb=pictureFile(a)?image(a.file,''):div('tile',a.file?ext.toUpperCase():a.kind==='3D'?'3D':'ID')
      const b=btn('',()=>select(a,true),'pick')
      b.dataset.id=a.id;b.title=a.name+' · '+a.source
      b.append(thumb,el('span','',el('strong','',a.name),el('small','',a.id+' · '+a.kind+' · '+(a.file?ext.toUpperCase():'Описание'))))
      shelf.append(b)
    }
    select(chunk.find(a=>a.id===init)||chunk[0])
  }
  function pictureFile(a){return /\.(png|jpe?g|bmp|gif|webp)$/i.test(a.file)}
  function select(a,byUser=false){
    clear();selected=a
    for(const b of left.querySelectorAll('button.pick'))b.classList.toggle('on',b.dataset.id===a.id)
    if(byUser)location.hash=a.id
    const buttons=bar()
    if(a.file){
      const ext='.'+a.file.split('.').pop()
      buttons.append(dl('↓ Скачать '+ext.toUpperCase(),a.file,a.name.toLowerCase().endsWith(ext)?a.name:a.name+ext,'primary'))
    }
    buttons.append(btn('↓ Карточка JSON',()=>download(JSON.stringify(a,null,2),a.id+'.json')))
    right.append(div('spread',bar(label(a.kind),sub(a.id)),buttons),head(a.name))
    if(a.detail)right.append(sub(a.detail))
    if(!a.file)right.append(div('note','Сохранены свойства или ссылка. Локального файла в источнике нет.'))
    else if(audio){
      const player=el('audio');player.controls=true;player.preload='metadata';player.src=a.file
      right.append(div('sound','♫',player))
      player.onerror=()=>{if(player.isConnected)right.append(sub('Браузер не поддерживает эту запись. Скачайте файл для прослушивания.'))}
    }else if(pictureFile(a)){
      const pic=picture(a)
      pic.firstChild.classList.add('assetpic')
      right.append(pic,anchor('Полный размер ↗',a.file))
    }else if(/\.(glb|obj)$/i.test(a.file)){
      const holder=div('column');right.append(holder);preview(a,holder)
    }else right.append(sub('Для этого формата доступно скачивание. Интерактивный просмотр поддерживает автономные GLB и геометрию OBJ.'))
    if(/^F\d+$/.test(a.source))right.append(anchor('Открыть в хронологии →','index.html#'+a.source))
    right.append(meta({'Источник':a.source,'ID источника':a.uid,'Размер файла':a.bytes?fmt(a.bytes)+' байт':'','Пиксели':a.width&&a.height?a.width+' × '+a.height:'','Вершины':a.vertices,'Треугольники':a.triangles,...a.properties}))
  }
  function go(){
    const idx=d.items.findIndex(x=>x.id===location.hash.slice(1))
    if(idx<0||selected===d.items[idx])return
    items=d.items;mode.value=type.value=q.value='';p=Math.floor(idx/n);list(items[idx].id)
  }
  addEventListener('hashchange',go)
  if(d.items.some(x=>x.id===location.hash.slice(1)))go();else filter()
  async function preview(a,holder){
    const ext=a.file.split('.').pop()
    const file=el('input');file.type='file';file.accept='.'+ext
    const load=async data=>{
      if(!window.viewModel)await script('web/viewer.js')
      if(!holder.isConnected)return
      const stop=await window.viewModel(holder,data,ext)
      if(!holder.isConnected)stop?.();else cleanup=stop
    }
    const fail=e=>holder.replaceChildren(sub('Предпросмотр недоступен. '+e.message+' Можно скачать исходный файл.'))
    file.onchange=async()=>{try{if(file.files[0])await load(await file.files[0].arrayBuffer())}catch(e){fail(e)}}
    if(!a.preview){holder.append(sub('Модель вне лимита автопросмотра. Выберите '+a.file+' из отчёта.'),file);return}
    holder.append(sub('Открываем модель…'))
    try{
      const data=await getBytes(a)
      if(holder.isConnected)await load(data)
    }catch(e){fail(e)}
  }
}
function script(src){
  return new Promise((ok,fail)=>{
    const s=el('script');s.src=src;s.onload=()=>{s.remove();ok()};s.onerror=()=>fail(Error('Не найден '+src))
    document.head.append(s)
  })
}
async function getBytes(a){
  const key=a.preview.split('/').pop().split('.')[0]
  if(!/^[a-f0-9]{24}$/.test(key))throw Error('Неверный ID')
  const wait=window.modelQueue??=new Map()
  window.modelBytes=(k,value)=>{wait.get(k)?.(value)}
  if(!wait.has(key)){
    let resolve
    const p=new Promise(r=>resolve=r)
    resolve.promise=p;wait.set(key,resolve)
    script(a.preview).then(()=>resolve(null),()=>resolve(null)).finally(()=>wait.delete(key))
  }
  const code=await wait.get(key).promise
  if(!code)throw Error('Нет данных модели')
  const raw=atob(code),b=new Uint8Array(raw.length)
  for(let i=0;i<raw.length;i++)b[i]=raw.charCodeAt(i)
  return b.buffer
}
