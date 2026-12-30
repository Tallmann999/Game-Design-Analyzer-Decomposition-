'use strict'

// Uses only the validated report payload. All author and game text goes through DOM text nodes.
function openReader(){
  const {concept,core,meta,topics}=d.reader
  const nodeLink=k=>'#node-'+encodeURIComponent(k)
  const frames=new Map(d.frames.map(f=>[f.id,f]))
  const pages=new Map([['concept',concept],['core',core],['meta',meta]])
  topics.forEach((topic,i)=>pages.set('topic-'+(i+1),topic))
  if(frames.size||d.screens.length)pages.set('timeline',{title:frames.size?'Хронология':'Снимки'})
  const wrap=div('reader'),nav=el('div','readNav'),buttons=new Map()
  nav.setAttribute('role','navigation')
  nav.setAttribute('aria-label','Разделы разбора')
  for(const [key,section] of pages){
    const link=anchor(section.title,'#'+key)
    if(section.count)link.append(el('small','',fmt(section.count)))
    buttons.set(key,link)
    nav.append(link)
  }
  const doc=el('article','readPage'),gallery=div('column topicPage'),time=div('stack')
  time.id='timeline'
  let active='',timeBuilt=false
  wrap.append(nav,doc,gallery,time)
  main.append(wrap)

  function figure(pic){
    const img=image(pic.file,pic.caption)
    img.loading='eager'
    const url=pic.frame?'#'+pic.frame:pic.asset?'assets.html#'+pic.asset:pic.file
    const link=anchor(img,url,'readShot')
    const stamp=anchor((pic.time||'Открыть')+' ↗',url,'stamp')
    return el('figure','readFig',link,el('figcaption','',stamp,el('span','',pic.caption)))
  }

  function showDocument(id){
    const page=pages.get(id),[hero,second]=page.images
    const lead=div('readText',el('div','readLabel',page.en),head(page.lead))
    if(page.summary)lead.append(el('p','pitch',page.summary))
    if(page.passport){
      const table=el('table','passGrid')
      for(const [name,value] of page.passport){
        const th=el('th','',name);th.scope='row'
        table.append(el('tr','',th,el('td','',value)))
      }
      lead.append(table)
    }
    const cover=div('readCover',lead)
    if(hero)cover.append(figure(hero))
    else{
      cover.classList.add('plain')
      if(id==='concept')lead.append(sub('Для концепта нет подходящего снимка или игрового кадра.'))
    }
    const aside=el('aside','contents',el('h3','','Содержание'))
    const story=div('docChapters')
    const chapters=page.chapters||page.steps.map((step,i)=>({
      name:step.title||'Этап '+(i+1),en:page.en,blocks:[step]
    }))
    chapters.forEach((c,j)=>{
      const num=String(j+1).padStart(2,'0'),key=id+'-'+num
      const item=anchor('','#'+key,'tocLink')
      item.append(el('small','',num),el('span','',c.name));aside.append(item)
      const part=el('section','docSection')
      part.id=key
      part.append(el('div','readLabel',num+'   /   '+c.en),head(c.name))
      for(const block of c.blocks){
        const p=el('p','prose')
        if(block.title&&block.title!==c.name)p.append(el('strong','',block.title+' · '))
        p.append(block.text)
        part.append(p)
        const source=bar(sub(block.source))
        if(block.frame)source.append(frameLink(block.frame))
        if(block.node)source.append(anchor('Узел ' + block.node,nodeLink(block.node),'btn'))
        if(block.ref)source.append(sub('Карточка ' + block.ref))
        part.append(source)
      }
      if(!c.blocks.length){
        part.append(sub('По этому разделу нет подтверждённых данных.'))
      }
      if(second&&j===(id==='concept'?1:chapters.length-1))part.append(figure(second))
      story.append(part)
    })
    if(second&&!chapters.length)story.append(figure(second))
    const nextKey=[...pages.keys()][[...pages.keys()].indexOf(id)+1]
    if(nextKey){
      const next=anchor('','#'+nextKey,'nextPage')
      next.append(div('',el('small','','ДАЛЬШЕ'),el('strong','',pages.get(nextKey).title)),el('span','','→'))
      story.append(next)
    }
    const body=div('readBody')
    if(chapters.length)body.append(aside)
    else body.classList.add('plain')
    body.append(story)
    doc.replaceChildren(cover,body)
  }

  function showTopic(t){
    const open=anchor('Таблица и выгрузка ↗','balance.html#table-'+t.table,'btn primary')
    const grid=div('cards')
    gallery.replaceChildren(div('spread',head(t.title),open))
    if(t.summary)gallery.append(el('p','prose',t.summary))
    if(t.count>t.rows.length)gallery.append(sub('Первые '+t.rows.length+' из '+fmt(t.count)+' записей. Все строки и поиск доступны в таблице.'))
    for(const row of t.rows){
      const card=panel()
      if(t.title==='Карта игровых решений')card.id=nodeLink(row.ID).slice(1)
      const fields=div('meta')
      const pics=div('bar topicPics')
      for(const [name,v] of Object.entries(row)){
        if(str(v)==='')continue
        const frame=frames.get(v),pic=typeof v==='string'&&Object.hasOwn(t.images,v)?t.images[v]:null
        if(['Связи систем','Шаги и последствия'].includes(t.title)&&['Откуда','Куда','Узел'].includes(name)){
          fields.append(el('b','',name),anchor(str(v),nodeLink(v)))
        }else if(frame||pic){
          const href=frame?'#'+v:pic.asset?'assets.html#'+pic.asset:pic.file
          const a=anchor('',href)
          a.append(image((frame||pic).file,(frame||pic).caption||name),sub(name+' · '+(frame?.time||v)))
          pics.append(a)
        }else fields.append(el('b','',name),el('span','',str(v)))
      }
      if(pics.children.length)card.append(pics)
      card.append(fields);grid.append(card)
    }
    gallery.append(grid)
  }

  function route(first=false){
    const raw=location.hash.slice(1)
    const part=/^(concept|core|meta)-[0-9]+$/.exec(raw)
    const frame=frames.has(raw)
    const node=raw.startsWith('node-')&&topics[0]?.title==='Карта игровых решений'
    const key=node?'topic-1':frame?'timeline':part?part[1]:pages.has(raw)?raw:'concept'
    const changing=key!==active
    if(changing){
      active=key
      document.title=d.title+' · '+pages.get(key).title
      document.body.dataset.chapter=key
      for(const [k,b] of buttons){
        if(k===key)b.setAttribute('aria-current','page')
        else b.removeAttribute('aria-current')
      }
      doc.hidden=key==='timeline'||key.startsWith('topic-')
      gallery.hidden=!key.startsWith('topic-')
      time.hidden=key!=='timeline'
      if(!doc.hidden)showDocument(key)
      else if(!gallery.hidden)showTopic(pages.get(key))
      else if(!timeBuilt){
        if(frames.size)timeline(time)
        if(d.screens.length){
          const screens=div('cards')
          for(const s of d.screens)screens.append(panel(picture(s),dl('↓ '+s.name,s.file)))
          time.append(screens)
        }
        timeBuilt=true
      }
    }
    const aim=(part||node)&&document.getElementById(raw)
    for(const a of doc.querySelectorAll('.tocLink'))a.classList.toggle('chosen',a.hash===location.hash)
    if(aim)aim.scrollIntoView({block:node?'center':'start'})
    else if(frame&&changing)time.scrollIntoView({block:'start'})
    else if(!frame&&(!first||!raw))window.scrollTo(0,0)
    const button=buttons.get(key)
    if(button.offsetLeft<nav.scrollLeft||button.offsetLeft+button.offsetWidth>nav.scrollLeft+nav.clientWidth)
      nav.scrollLeft=Math.max(0,button.offsetLeft-16)
  }
  addEventListener('hashchange',()=>route())
  route(true)
}
