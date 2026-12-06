import { useEffect, useRef, useState } from 'react'
import * as T from 'three'
import { OrbitControls } from 'three/addons/controls/OrbitControls.js'
import { TransformControls } from 'three/addons/controls/TransformControls.js'
import { loadPreview, disposePreview } from './models'

export type TransformMode = 'translate'|'rotate'|'scale'
type Component = {name:string; id?:string; hidden?:boolean}
type Props = {data:ArrayBuffer; components:Component[]; selection:string[]; hidden:string[]; isolate:boolean;
  mode:TransformMode; orthographic:boolean; locked:boolean; reset:number; message:string;
  onSelect:(name:string, extend:boolean)=>void; onDraft:(matrix:number[])=>void}
type Rig = {sync:()=>void}

export function VehicleViewport(props:Props) {
  const host=useRef<HTMLDivElement>(null)
  const rig=useRef<Rig|null>(null)
  const current=useRef(props)
  current.current=props
  const [failed,setFailed]=useState(false)
  useEffect(()=>{
    const element=host.current
    if(!element)return
    setFailed(false)
    let renderer:T.WebGLRenderer
    try { renderer=new T.WebGLRenderer({antialias:true,alpha:true}) } catch {setFailed(true);return}
    renderer.setPixelRatio(Math.min(1.5,window.devicePixelRatio))
    renderer.toneMapping=T.ACESFilmicToneMapping
    renderer.toneMappingExposure=1.18
    const canvas=renderer.domElement
    element.append(canvas)
    const scene=new T.Scene()
    scene.add(new T.HemisphereLight(0xffffff,0x8095aa,2.5))
    for(const [x,y,z,power] of [[4,6,3,3],[-5,4,-4,2]]) {
      const light=new T.DirectionalLight(0xffffff,power)
      light.position.set(x,y,z)
      scene.add(light)
    }
    const perspective=new T.PerspectiveCamera(36,1,.01,1000)
    const ortho=new T.OrthographicCamera(-1,1,1,-1,.01,1000)
    let camera:T.Camera=perspective
    const orbit=new OrbitControls(camera,canvas)
    const gizmo=new TransformControls(camera,canvas)
    gizmo.setSpace('world')
    gizmo.setSize(.8)
    scene.add(gizmo.getHelper())
    const pivot=new T.Object3D()
    scene.add(pivot)
    const ray=new T.Raycaster()
    const origin=new T.Matrix4()
    const toBlender=new T.Matrix4().makeRotationX(Math.PI/2)
    const fromBlender=toBlender.clone().invert()
    const highlight=new T.MeshBasicMaterial({color:0xb9e28d,opacity:.35,transparent:true,
      depthWrite:false,polygonOffset:true,polygonOffsetFactor:-2,polygonOffsetUnits:-2})
    let model:T.Object3D|undefined
    let live=true
    let radius=1
    let drag=false
    let blockingUntil=0
    let key=''
    const objects=new Map<string,T.Object3D>()
    const indexedMeshes=new Map<T.Mesh,string>()
    const baseline=new Map<T.Object3D,T.Matrix4>()
    const overlays:T.Mesh[]=[]
    const draw=()=>{if(live)renderer.render(scene,camera)}
    orbit.addEventListener('change',draw)
    const resize=()=>{
      const {clientWidth:w,clientHeight:h}=element
      if(!w||!h)return
      const a=w/h, half=radius*1.18/Math.min(1,a)
      perspective.aspect=a
      perspective.updateProjectionMatrix()
      ortho.left=-half*a;ortho.right=half*a;ortho.top=half;ortho.bottom=-half
      ortho.updateProjectionMatrix()
      renderer.setSize(w,h)
      draw()
    }
    const observer=new ResizeObserver(resize)
    observer.observe(element)
    function resetTransforms(){
      for(const [node,local] of baseline) {
        local.decompose(node.position,node.quaternion,node.scale)
        node.updateMatrixWorld(true)
      }
      baseline.clear()
    }
    function sync(){
      if(!model||drag)return
      const p=current.current
      const next=p.orthographic?ortho:perspective
      if(next!==camera) {
        next.position.copy(camera.position)
        next.quaternion.copy(camera.quaternion)
        if(next===ortho){
          const extent=2*camera.position.distanceTo(orbit.target)*Math.tan(T.MathUtils.degToRad(perspective.fov/2))
          ortho.zoom=(ortho.top-ortho.bottom)/Math.max(.01,extent)
          ortho.updateProjectionMatrix()
        }else{
          const distance=(ortho.top-ortho.bottom)/ortho.zoom/(2*Math.tan(T.MathUtils.degToRad(perspective.fov/2)))
          perspective.position.copy(orbit.target).addScaledVector(ortho.position.clone().sub(orbit.target).normalize(),distance)
        }
        camera=next;orbit.object=next;gizmo.camera=next;orbit.update()
      }
      const stamp=JSON.stringify([p.selection,p.hidden,p.isolate,p.reset])
      if(key!==stamp){
        key=stamp
        resetTransforms()
        overlays.splice(0).forEach(o=>o.removeFromParent())
        const selected=new Set(p.selection)
        const hidden=new Set([...p.components.filter(c=>c.hidden).map(c=>c.name),...p.hidden])
        const box=new T.Box3()
        for(const [mesh,name] of indexedMeshes) {
          mesh.visible=!hidden.has(name)&&(!p.isolate||selected.has(name))
          if(mesh.visible&&selected.has(name)){
            const overlay=new T.Mesh(mesh.geometry,highlight)
            overlay.renderOrder=3
            mesh.add(overlay);overlays.push(overlay)
            mesh.geometry.computeBoundingBox()
            if(mesh.geometry.boundingBox)box.union(mesh.geometry.boundingBox.clone().applyMatrix4(mesh.matrixWorld))
          }
        }
        gizmo.detach()
        if(!box.isEmpty()) {
          box.getCenter(pivot.position)
          pivot.quaternion.identity();pivot.scale.setScalar(1);pivot.updateMatrixWorld(true)
          origin.copy(pivot.matrixWorld)
          const chosen=new Set(p.selection.map(n=>objects.get(n)).filter((o):o is T.Object3D=>Boolean(o)))
          for(const node of chosen) {
            let parent=node.parent
            while(parent&&!chosen.has(parent))parent=parent.parent
            if(!parent)baseline.set(node,node.matrix.clone())
          }
          gizmo.attach(pivot)
        }
      }
      gizmo.enabled=!p.locked
      gizmo.setMode(p.mode)
      draw()
    }
    const delta=new T.Matrix4()
    gizmo.addEventListener('mouseDown',()=>{drag=true;delta.multiplyMatrices(pivot.matrixWorld,origin.clone().invert())})
    gizmo.addEventListener('dragging-changed',e=>{orbit.enabled=!e.value})
    gizmo.addEventListener('objectChange',()=>{
      if(!drag)return
      pivot.updateMatrixWorld(true)
      delta.multiplyMatrices(pivot.matrixWorld,origin.clone().invert())
      for(const [node,local] of baseline) {
        const parent=node.parent?.matrixWorld||new T.Matrix4()
        new T.Matrix4().copy(parent).invert().multiply(delta).multiply(parent).multiply(local)
          .decompose(node.position,node.quaternion,node.scale)
        node.updateMatrixWorld(true)
      }
      draw()
    })
    gizmo.addEventListener('mouseUp',()=>{
      drag=false
      blockingUntil=performance.now()+100
      const m=toBlender.clone().multiply(delta).multiply(fromBlender).transpose().toArray()
      current.current.onDraft(m.map(x=>Math.abs(x)<1e-7?0:x))
    })
    let start=[0,0]
    const down=(e:PointerEvent)=>{start=[e.clientX,e.clientY]}
    const up=(e:PointerEvent)=>{
      if(e.button!==0||drag||performance.now()<blockingUntil||Math.hypot(e.clientX-start[0],e.clientY-start[1])>5||current.current.locked)return
      const rect=canvas.getBoundingClientRect()
      ray.setFromCamera(new T.Vector2(2*(e.clientX-rect.left)/rect.width-1,1-2*(e.clientY-rect.top)/rect.height),camera)
      const hit=ray.intersectObjects([...indexedMeshes.keys()].filter(o=>o.visible),false)[0]
      current.current.onSelect(hit?indexedMeshes.get(hit.object as T.Mesh)||'':'',e.shiftKey||e.ctrlKey)
    }
    canvas.addEventListener('pointerdown',down)
    canvas.addEventListener('pointerup',up)
    rig.current={sync}
    void loadPreview(props.data).then(root=>{
      if(!live){disposePreview(root);return}
      model=root
      scene.add(root)
      root.updateMatrixWorld(true)
      const byId=new Map(current.current.components.filter(c=>c.id).map(c=>[c.id,c.name]))
      const byName=new Map(current.current.components.map(c=>[c.name,c.name]))
      const bySanitized=new Map<string,string|null>()
      for(const c of current.current.components) {
        const slug=T.PropertyBinding.sanitizeNodeName(c.name)
        bySanitized.set(slug,bySanitized.has(slug)?null:c.name)
      }
      const bindings=new Map<T.Object3D,string>()
      root.traverse(o=>{
        const name=byId.get(o.userData.ddm_editor_id)||byName.get(o.userData.name)||byName.get(o.name)||bySanitized.get(o.name)
        if(name){bindings.set(o,name);objects.set(name,o)}
      })
      root.traverse(o=>{
        if(!(o instanceof T.Mesh))return
        let node:T.Object3D|null=o
        while(node&&!bindings.has(node))node=node.parent
        if(node) indexedMeshes.set(o,bindings.get(node)!)
      })
      const box=new T.Box3().setFromObject(root)
      const center=box.getCenter(new T.Vector3())
      radius=box.getBoundingSphere(new T.Sphere()).radius||1
      perspective.near=ortho.near=Math.max(.001,radius/900)
      perspective.far=ortho.far=radius*250
      perspective.position.copy(center).addScaledVector(new T.Vector3(1,.54,1.5).normalize(),radius*3.65)
      orbit.target.copy(center);orbit.update()
      resize();sync()
    }).catch(()=>{if(live)setFailed(true)})
    return ()=>{
      live=false;rig.current=null
      observer.disconnect();orbit.dispose();gizmo.dispose()
      overlays.forEach(o=>o.removeFromParent())
      highlight.dispose()
      if(model)disposePreview(model)
      renderer.dispose();canvas.remove()
    }
  },[props.data])
  useEffect(()=>{rig.current?.sync()},[props.selection,props.hidden,props.isolate,props.mode,props.orthographic,props.locked,props.reset])
  return <div ref={host} className="model-preview">{failed&&<p role="status">{props.message}</p>}</div>
}
