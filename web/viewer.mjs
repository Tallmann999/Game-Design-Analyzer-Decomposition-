import * as T from 'three'
import {OrbitControls} from 'three/addons/controls/OrbitControls.js'
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js'
import {OBJLoader} from 'three/addons/loaders/OBJLoader.js'

window.viewModel=async function(root,bytes,ext){
  const manager=new T.LoadingManager()
  manager.setURLModifier(url=>{
    if(!/^(blob:|data:)/i.test(url))throw Error('Для просмотра нужен автономный GLB')
    return url
  })
  const glb=ext==='glb'?await new GLTFLoader(manager).parseAsync(bytes,''):null
  const obj=glb?.scene||new OBJLoader(manager).parse(new TextDecoder().decode(bytes))
  if(!root.isConnected)return
  const box=new T.Box3().setFromObject(obj),size=box.getSize(new T.Vector3()),d=size.length()
  if(!d||!Number.isFinite(d))throw Error('Нет доступной геометрии')
  const target=box.getCenter(new T.Vector3())
  const scene=new T.Scene(),camera=new T.PerspectiveCamera(42,1,d/1000,d*100)
  const renderer=new T.WebGLRenderer({antialias:true,alpha:true})
  const canvas=renderer.domElement,stage=document.createElement('div')
  stage.className='stage';stage.append(canvas);root.replaceChildren(stage)
  renderer.setPixelRatio(Math.min(window.devicePixelRatio,2))
  renderer.localClippingEnabled=true
  renderer.outputColorSpace=T.SRGBColorSpace
  const orbit=new OrbitControls(camera,canvas)
  const key=new T.DirectionalLight(0xffefcf,2.4)
  key.position.set(4,8,6)
  scene.add(obj,new T.HemisphereLight(0xffffff,0x899ab5,1.9),key)
  const plane=new T.Plane(new T.Vector3(0,-1,0),box.max.y+d)
  const materials=new Set(),textures=new Set(),geometries=new Set()
  let tris=0
  obj.traverse(mesh=>{
    if(!mesh.isMesh)return
    const geo=mesh.geometry
    if(!geo.attributes.normal)geo.computeVertexNormals()
    geometries.add(geo)
    tris+=(geo.index||geo.attributes.position).count/3
    for(const m of [].concat(mesh.material)){
      m.clippingPlanes=[plane];m.side=T.DoubleSide;materials.add(m)
      Object.values(m).filter(t=>t?.isTexture).forEach(t=>textures.add(t))
    }
  })
  const draw=()=>renderer.render(scene,camera)
  function fit(x,y,z){
    orbit.target.copy(target)
    camera.position.copy(target).add(new T.Vector3(x,y,z).setLength(d*1.52/Math.min(camera.aspect,1)))
    orbit.update();draw()
  }
  const resize=()=>{
    const w=stage.clientWidth,h=stage.clientHeight
    if(!w||!h)return
    renderer.setSize(w,h,false);camera.aspect=w/h;camera.updateProjectionMatrix();draw()
  }
  resize();fit(1,.7,1.4)
  const ro=new ResizeObserver(resize);ro.observe(stage)
  orbit.addEventListener('change',draw)
  const bar=document.createElement('div');bar.className='bar'
  function button(label,fn){
    const b=document.createElement('button');b.textContent=label;b.onclick=fn;bar.append(b)
  }
  button('Общий',()=>fit(1,.7,1.4));button('Сверху',()=>fit(0,1,.0001));button('Сбоку',()=>fit(1,0,0))
  button('Сетка',e=>{for(const m of materials)m.wireframe=!m.wireframe;e.target.classList.toggle('on');draw()})
  const slider=document.createElement('input')
  slider.type='range';slider.value=100;slider.setAttribute('aria-label','Высота среза')
  slider.oninput=()=>{plane.constant=slider.value==100?box.max.y+d:box.min.y+size.y*slider.value/100;draw()}
  bar.append('Срез',slider)
  const detail=document.createElement('p');detail.className='sub'
  detail.textContent=Math.round(tris).toLocaleString('ru')+' треуг. · '+size.toArray().map(x=>+x.toPrecision(4)).join(' × ')+' · Поворот мышью, масштаб колесом'
  root.append(bar,detail)
  const urls=[]
  if(glb){
    const list=document.createElement('details'),head=document.createElement('summary'),grid=document.createElement('div')
    grid.className='bar';list.append(head,grid)
    const doc=glb.parser.json,offset=new DataView(bytes).getUint32(12,true)+28
    for(const [i,img] of (doc.images||[]).entries()){
      const view=doc.bufferViews?.[img.bufferView]
      if(!view||view.buffer!==0||!/^image\/(png|jpeg|webp)$/.test(img.mimeType))continue
      const start=offset+(view.byteOffset||0)
      const a=document.createElement('a')
      a.href=URL.createObjectURL(new Blob([bytes.slice(start,start+view.byteLength)],{type:img.mimeType}))
      urls.push(a.href);a.download='texture-'+(i+1)+'.'+img.mimeType.split('/')[1];a.className='btn';a.textContent='↓ '+a.download
      grid.append(a)
    }
    if(urls.length){head.textContent='Встроенные текстуры · '+urls.length;root.append(list)}
  }
  return ()=>{
    ro.disconnect();orbit.dispose()
    for(const x of [...geometries,...materials,...textures])x.dispose()
    urls.forEach(u=>URL.revokeObjectURL(u))
    renderer.dispose();renderer.forceContextLoss()
  }
}
