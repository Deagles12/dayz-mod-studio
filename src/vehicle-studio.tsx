import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { open, save } from '@tauri-apps/plugin-dialog'
import { ArrowDownToLine, Box, Check, CircleAlert, FolderOpen, Grid2X2, Layers, RotateCcw, RotateCw, Search, Settings2, Sparkles, Upload, Wrench } from 'lucide-react'
import { call } from './backend'
import { VehicleViewport, type TransformMode } from './vehicle-viewport'
import type { Lang } from './locale'
import './vehicle-studio.css'

type Settings = Record<string, string>
type Part = {name: string; id?:string; parent?:string; group?:string; hidden?:boolean; socket?:boolean; triangles: number; faces: number; sizeM: number[]; centerM?:number[]; role: string; materials: string[]; review?: string; qa?: Record<string, number>}
type Card = {id: string; label: string; kind: string; role: string; style: string; family: string; bodyType?:string; preview?: string; previewTile?:{column:number;row:number}; dimensions?: number[]; rights?: string; review?: string; warnings?: string[]; fitDistance?: number;members?:number}
type Hint = {version: string; detail: string; textureCoverage: number; ambiguousPose: boolean; suggestions: {object: string; samples: number; roles: {role: string; score: number}[]}[]}
type Scene = {components: Part[]; operation: string; warnings: string[]; repairedSourceUVCorners: number; result: {
  overlap?: {object: string; trianglePairs: number}[]; reviewRequired?: boolean; adaptive?: {contacts_baseline_adaptive: Record<string, number[]>}
  body?:{vertices:number;movedRigid:number;mounts:number;contacts:{object:string;trianglePairs:number}[]}
  fit?:{placements:{replaced:string;sizeDeltaM:number[]}[];contacts:{object:string;trianglePairs:number}[];gapMM?:{min:number;median:number}}
}}
type State = {workspace: string; revision: string | null; settings: Settings; capability: {blender: string | null; mlod: boolean; vehicleSeg: Record<string, boolean>}; scene: Scene | null; canUndo: boolean; canRedo?:boolean; candidate?:{revision:string; scene:Scene;action:string}; journal: {action: string; status: string; date: string; detail?: string}[]; event?: Scene | Hint}
type Plan = {action: string; source: string}
const configFields=[
  ['blender','Blender executable','Виконуваний файл Blender','exe'],
  ['addon','DayZObjectBuilder parent folder','Папка, яка містить DZObjectBuilder','directory'],
  ['catalog','Vehicle catalog JSON','JSON каталогу автомобілів','json'],
  ['parts','VehicleParts manifest JSON','JSON маніфесту VehicleParts','json'],
  ['assets','Source asset root','Папка вихідних асетів','directory'],
  ['reference','Vehicle reference library','Бібліотека еталонів','directory'],
  ['research','VehicleSeg research workspace','Робоча папка VehicleSeg','directory'],
  ['localLibrary','Reusable modules folder','Папка власних модулів','directory'],
] as const
const categories=[
  ['body','Кузови','Bodies'],['chassis','Рами','Frames'],['engine','Двигуни','Engines'],
  ['cabin_assembly','Салони','Cabins'],['seat','Сидіння','Seats'],['dashboard_group','Торпеди','Dashboards'],
  ['steering','Керма','Steering'],['door','Двері','Doors'],['wheel','Колеса','Wheels'],
  ['lighting','Оптика','Lighting'],['accessories','Аксесуари','Accessories'],['material','Матеріали','Materials'],
] as const
const roles=[...categories.map(([role])=>role),'trim','wheel_disc','grille']
const categoryOf=(role:string)=>['wheel_disc','tyre'].includes(role)?'wheel':
  ['grille','trim','interior_trim','bumper','exhaust'].includes(role)?'accessories':role
const desktop=()=> '__TAURI_INTERNALS__' in window
const noneHidden:string[]=[]

function Thumbnail({card,src}:{card:Card;src?:string}) {
  if (!src)return <span className="vs-thumb vs-thumb-empty"><Box size={18}/></span>
  const tile=card.previewTile
  return tile?<span className="vs-thumb" style={{backgroundImage:'url("'+src+'")',backgroundSize:'400% 300%',
    backgroundPosition:(tile.column/3*100)+'% '+(tile.row/2*100)+'%'}}/>:<img className="vs-thumb" src={src} alt=""/>
}

function Components({parts,selection,disabled,select,t}:{parts:Part[];selection:string[];disabled:boolean;select:(name:string,extend?:boolean)=>void;t:(uk:string,en:string)=>string}) {
  const byName=new Map(parts.map(part=>[part.name,part]))
  const children=new Map<string,Part[]>()
  const groups=new Map<string,Part[]>()
  for(const part of parts){
    if(part.parent&&byName.has(part.parent)){children.set(part.parent,[...(children.get(part.parent)||[]),part]);continue}
    const identity=part.role+' '+part.name
    const group=part.group||(/wheel|tyre|rim/i.test(identity)?t('Колеса','Wheels'):/door/i.test(identity)?t('Двері','Doors'):
      /seat|dash|salon|cabin|steering|trim/i.test(identity)?t('Салон','Interior'):
      /body|chassis|shell|hood|trunk/i.test(identity)?t('Кузов і рама','Body and frame'):t('Інші','Other'))
    groups.set(group,[...(groups.get(group)||[]),part])
  }
  function row(part:Part,depth:number):ReactNode {
    return <div key={part.name}>
      <button disabled={disabled} aria-pressed={selection.includes(part.name)} title={part.name} onClick={e=>select(part.name,e.shiftKey||e.ctrlKey)}
        style={{paddingInlineStart:8+depth*12}} className={part.hidden?'vs-hidden':''}>{part.name}{part.socket?' ◇':''}</button>
      {children.get(part.name)?.map(p=>row(p,depth+1))}
    </div>
  }
  return <div className="vs-tree" aria-label={t('Дерево компонентів','Component tree')}>
    {[...groups].map(([name,items])=><details key={name} open>
      <summary>{name} <small>{items.length}</small></summary>{items.map(part=>row(part,0))}
    </details>)}
  </div>
}

async function pick(extension: string, title: string) {
  const path=await open(extension==='directory'?{directory:true,title}:{title,filters:[{name:title,extensions:extension.split(',')}]})
  return typeof path==='string'?path:null
}

export function VehicleStudio({language, onStatus}: {language:Lang;onStatus:(value:string)=>void}) {
  const t=(uk:string,en:string)=>language==='uk'?uk:en
  const [workspace,setWorkspace]=useState(()=>localStorage.getItem('ddm.vehicle.workspace')||'')
  const [state,setState]=useState<State>()
  const [preview,setPreview]=useState<ArrayBuffer>()
  const previewCache=useRef(new Map<string,ArrayBuffer>())
  const [loaded,setLoaded]=useState('')
  const [loading,setLoading]=useState(0)
  const [catalog,setCatalog]=useState<Card[]>([])
  const [card,setCard]=useState<Card>()
  const [picture,setPicture]=useState<string>()
  const [selection,setSelection]=useState<string[]>([])
  const selected=selection[0]||''
  const [isolate,setIsolate]=useState(false)
  const [mode,setMode]=useState<TransformMode>('translate')
  const [ortho,setOrtho]=useState(false)
  const [draft,setDraft]=useState<number[]>()
  const [reset,setReset]=useState(0)
  const [group,setGroup]=useState('')
  const [job,setJob]=useState('')
  const [seconds,setSeconds]=useState(0)
  const [orientation,setOrientation]=useState('keep')
  const [role,setRole]=useState('seat')
  const [filter,setFilter]=useState('')
  const [category,setCategory]=useState('')
  const [limits,setLimits]=useState(['','',''])
  const [page,setPage]=useState(0)
  const [thumbnails,setThumbnails]=useState<Record<string,string|null>>({})
  const [ranked,setRanked]=useState<Card[]|null>(null)
  const [settings,setSettings]=useState<Settings|null>(null)
  const [busy,setBusy]=useState('')
  const [error,setError]=useState('')
  const [section,setSection]=useState<'assembly'|'materials'|'checks'|'commands'|'body'>('assembly')
  const [inputs,setInputs]=useState(['1','1','1'])
  const [offset,setOffset]=useState(['0','0','0'])
  const [fitMode,setFitMode]=useState('uniform')
  const [color,setColor]=useState('#587987')
  const [rough,setRough]=useState('0.48')
  const [metal,setMetal]=useState('0')
  const [texture,setTexture]=useState('')
  const [surface,setSurface]=useState('solid')
  const [opacity,setOpacity]=useState('0.25')
  const [profile,setProfile]=useState('')
  const [version,setVersion]=useState('v5')
  const [text,setText]=useState('')
  const [model,setModel]=useState('')
  const [plan,setPlan]=useState<Plan>()
  const [qa,setQA]=useState<Scene>()
  const [hint,setHint]=useState<Hint>()
  const [partName,setPartName]=useState('')
  const [bodyMode,setBodyMode]=useState('wheelbase')
  const [amount,setAmount]=useState('.12')
  const [heading,setHeading]=useState('1')
  const [zone,setZone]=useState(['-.65','-.30','.42'])

  const displayed=state?.candidate?.scene||state?.scene
  const revision=state?.candidate?.revision||state?.revision
  const part=state?.scene?.components.find(o=>o.name===selected)
  const count=displayed?.components.length||0
  const active=Boolean(state?.revision)
  const disabled=Boolean(busy)||!workspace
  const capable=Boolean(state?.capability.blender)
  const blocked=disabled||Boolean(state?.candidate)
  const list=useMemo(()=>(ranked||catalog).filter(o=>{
    const text=[o.label,o.role,o.family,o.style,o.bodyType].join(' ').toLowerCase()
    return (!category||categoryOf(o.role)===category)&&filter.toLowerCase().trim().split(/\s+/).every(token=>text.includes(token))
      &&limits.every((max,i)=>!Number(max)||(o.dimensions?.[i]??Infinity)<=Number(max))
  }),[ranked,catalog,filter,category,limits])
  const cardPage=useMemo(()=>list.slice(page*8,page*8+8),[list,page])
  const tell=(message:string)=>{setBusy(message);onStatus(message)}
  const payload=(args:Record<string,unknown>={})=>({workspace,...args})
  function select(name:string,extend=false){
    setDraft(undefined)
    setSelection(old=>extend&&name?(old.includes(name)?old.filter(n=>n!==name):[...old,name]):name?[name]:[])
  }
  async function refreshCatalog(root:string) {
    try { setCatalog(await call<Card[]>(language,'vehicleCatalog',{workspace:root})) }
    catch (e) {setCatalog([]);setError(String(e))}
  }
  useEffect(()=>{
    if (!workspace||!desktop()) return
    let current=true
    setError('');tell(t('Читаю локальну збірку…','Loading workspace…'))
    call<State>(language,'vehicleStatus',{workspace}).then(result=>{
      if (!current)return
      setState(result)
      select(result.scene?.components.find(o=>!o.hidden)?.name||'')
      void refreshCatalog(workspace)
    }).catch(e=>{if(current)setError(String(e))}).finally(()=>{if(current)tell('')})
    return ()=>{current=false}
  },[workspace])
  useEffect(()=>{
    let current=true
    if (!revision||!state?.workspace){setPreview(undefined);setLoaded('');return}
    const root=state.workspace
    const cacheKey=root+'|'+revision
    const cached=previewCache.current.get(cacheKey)
    if(cached){setPreview(cached);setLoaded(revision);return}
    setLoading(0)
    void (async()=>{
      const size=await call<number>(language,'vehiclePreviewSize',{workspace:root,revision})
      if(!current)return
      const data=new Uint8Array(size)
      for(let offset=0;offset<size&&current;offset+=2*1024**2){
        const piece=atob(await call<string>(language,'vehiclePreviewChunk',{workspace:root,revision,offset}))
        for(let i=0;i<piece.length;i++)data[offset+i]=piece.charCodeAt(i)
        if(current)setLoading(Math.min(100,Math.round(100*(offset+piece.length)/size)))
      }
      if(current){
        const cache=previewCache.current
        if(data.byteLength<64*1024**2){
          if(cache.size>=2)cache.delete(cache.keys().next().value!)
          cache.set(cacheKey,data.buffer)
        }
        setPreview(data.buffer);setLoaded(revision)
      }
    })().catch(e=>{if(current)setError(String(e))})
    return ()=>{current=false}
  },[state?.workspace,revision])
  useEffect(()=>{
    let live=true
    setPicture(undefined)
    if (card) call<string|null>(language,'vehicleCard',payload({id:card.id})).then(image=>{if(live&&image)setPicture(image)}).catch(()=>{})
    return ()=>{live=false}
  },[card,workspace])
  useEffect(()=>{setPage(0)},[filter,category,ranked,limits])
  useEffect(()=>{
    if(!job)return
    const start=performance.now()
    const timer=setInterval(()=>setSeconds(Math.floor((performance.now()-start)/1000)),250)
    return ()=>clearInterval(timer)
  },[job])
  useEffect(()=>{
    if(!workspace||busy||!cardPage.length)return
    const ids=cardPage.filter(row=>row.preview&&thumbnails[row.id]===undefined).map(row=>row.id)
    if(!ids.length)return
    let live=true
    call<Record<string,string|null>>(language,'vehicleThumbnails',{workspace,ids}).then(images=>{
      if(live)setThumbnails(old=>({...old,...images}))
    }).catch(()=>{})
    return ()=>{live=false}
  },[workspace,busy,cardPage,thumbnails])
  async function ask(label:string, fn:()=>Promise<void>) {
    setError('');tell(label)
    try {await fn()} catch(e){setError(String(e))} finally {tell('')}
  }
  async function run(action:string, args:Record<string,unknown>={}) {
    if(blocked)return
    await ask(t('Виконую локальну операцію…','Running local operation…'),async()=>{
      const token=crypto.randomUUID()
      setJob(token);setSeconds(0)
      let s:State
      try {
        s=await call<State>(language,'vehicleRun',payload({action,selected,targets:selection,role,orientation,job:token,...args}),m=>{
          if(m.text)tell(m.text)
        })
      } catch(e) {
        setState(await call<State>(language,'vehicleStatus',payload()))
        throw e
      } finally {setJob('')}
      setState(s);setPlan(undefined)
      setDraft(undefined);setReset(x=>x+1)
      if(action==='savePart'){setPartName('');await refreshCatalog(workspace)}
      if (s.event&&'suggestions' in s.event) {setHint(s.event);setSection('commands')}
      else if (s.event&&'components' in s.event) {setQA(s.event);setSection('checks')}
      else if (s.revision!==state?.revision) {
        setQA(undefined);setHint(undefined);setRanked(null)
        if (!s.scene?.components.some(o=>o.name===selected))select(s.scene?.components.find(o=>!o.hidden)?.name||'')
      }
    })
  }
  function history(verb:string) {
    void ask(t('Перемикаю ревізію…','Switching revision…'),async()=>{
      const s=await call<State>(language,verb,payload())
      setState(s);setQA(undefined);setDraft(undefined);setReset(x=>x+1)
      if(!s.scene?.components.some(o=>o.name===selected))select(s.scene?.components.find(o=>!o.hidden)?.name||'')
    })
  }
  async function chooseWorkspace() {
    try {
      const root=await pick('directory',t('Локальна папка проєкту','Local workspace'))
      if (root) {setState(undefined);select('');setIsolate(false);setCard(undefined);setThumbnails({});setRanked(null);setQA(undefined);setHint(undefined);setSettings(null);localStorage.setItem('ddm.vehicle.workspace',root);setWorkspace(root)}
    } catch(e){setError(String(e))}
  }
  async function chooseAsset(action:string) {
    try {const path=await pick('glb,blend,p3d','GLB / BLEND / MLOD')
      if (path) await run(action,{source:path,fitMode,preview:action==='fit'})}
    catch(e){setError(String(e))}
  }
  async function exportFile(ext:string) {
    try {
      const destination=await save({defaultPath:'Vehicle.'+ext,filters:[{name:ext.toUpperCase(),extensions:[ext]}]})
      if (destination) await ask(t('Зберігаю файл…','Saving export…'),async()=>{
        setState(await call<State>(language,'vehicleExport',payload({destination})))
      })
    } catch(e){setError(String(e))}
  }
  const ops={validate:t('Перевірити геометрію','Validate geometry'),split:t('Розділити за островами','Split loose parts'),segment:'VehicleSeg'}
  function planName(action:string){return ops[action as keyof typeof ops]||t('Операцію не розпізнано','Unsupported operation')}
  const flags:ReactNode=<>
    <span className={'vs-signal '+(capable?'ok':'')}>{capable?'Blender':t('Потрібен Blender','Blender required')}</span>
    <span className={'vs-signal '+(state?.capability.mlod?'ok':'')}>MLOD</span>
    <span className={'vs-signal '+(Object.values(state?.capability.vehicleSeg||{}).some(Boolean)?'ok':'')}>VehicleSeg</span>
  </>
  return <div className="vs">
    <header className="vs-heading">
      <div><div className="vs-icon"><Box size={23}/></div><div><h1>DDM Vehicle Studio</h1><p>{workspace||t('Виберіть папку для локальних ревізій.','Choose a folder for local revisions.')}</p></div></div>
      <div className="vs-toolbar">
        <button onClick={()=>void chooseWorkspace()} disabled={Boolean(busy)}><FolderOpen size={16}/>{t('Папка','Workspace')}</button>
        <button onClick={()=>setSettings(settings?null:{...state?.settings})} disabled={disabled}><Settings2 size={16}/>{t('Параметри','Settings')}</button>
        <button className="vs-primary" disabled={blocked||!capable} onClick={()=>void chooseAsset('import')}><Upload size={16}/>{t('Імпорт','Import')}</button>
      </div>
    </header>
    {!desktop()&&<p className="vs-error">{t('Запустіть Windows-застосунок для локальних операцій.','Open the Windows app for local operations.')}</p>}
    {error&&<p className="vs-error" role="alert"><CircleAlert size={16}/>{error}</p>}
    {settings&&<div className="vs-modal"><section className="vs-panel vs-config" role="dialog" aria-modal="true" aria-label={t('Налаштування','Settings')}>
      <div className="vs-section-title"><Settings2 size={18}/><h2>{t('Локальні інструменти та бібліотеки','Local tools and libraries')}</h2>
        <button className="vs-close" onClick={()=>setSettings(null)}>{t('Закрити','Close')}</button></div>
      <div>{configFields.map(([key,en,uk,ext])=><label key={key}>{t(uk,en)}
        <div className="vs-field"><input value={settings[key]||''} onChange={e=>setSettings({...settings,[key]:e.target.value})}/>
          <button aria-label={t(uk,en)} type="button" onClick={()=>void pick(ext,t(uk,en)).then(v=>{if(v)setSettings({...settings,[key]:v})}).catch(e=>setError(String(e)))}><FolderOpen size={15}/></button></div></label>)}</div>
      <button className="vs-primary" disabled={disabled} onClick={()=>void ask(t('Зберігаю параметри…','Saving settings…'),async()=>{
        setState(await call<State>(language,'vehicleSettings',payload({settings})));setSettings(null);setRanked(null);setCard(undefined);setThumbnails({});await refreshCatalog(workspace)
      })}><Check size={16}/>{t('Зберегти','Save')}</button>
    </section></div>}
    <div className="vs-grid">
      <section className="vs-panel vs-library">
        <div className="vs-section-title"><Grid2X2 size={16}/><h2>{t('Бібліотека','Library')}</h2><span>{list.length}</span></div>
        <div className="vs-field vs-search"><Search size={15}/><input aria-label={t('Пошук деталей','Search parts')} value={filter} placeholder={t('Кузов, сімейство, деталь…','Body, family, part…')} onChange={e=>setFilter(e.target.value)}/></div>
        <div className="vs-catalog-filters">
          <select aria-label={t('Категорія','Category')} value={category} onChange={e=>setCategory(e.target.value)}>
            <option value="">{t('Усі категорії','All categories')}</option>
            {categories.map(([key,uk,en])=><option key={key} value={key}>{t(uk,en)}</option>)}
          </select>
          <details><summary>{t('Макс. габарити, м','Max. dimensions, m')}</summary><div className="vs-vector">
            {limits.map((value,i)=><input key={i} aria-label={'Maximum '+'XYZ'[i]} type="number" min="0" step=".1" placeholder={'XYZ'[i]}
              value={value} onChange={e=>setLimits(old=>old.map((v,k)=>k===i?e.target.value:v))}/>)}
          </div></details>
        </div>
        {!catalog.length&&<p className="vs-muted">{t('Підключіть локальний каталог або маніфест VehicleParts у параметрах.','Connect a local catalog or VehicleParts manifest in Settings.')}</p>}
        {ranked&&<button className="vs-chip" onClick={()=>setRanked(null)}>{t('Усі записи','All entries')}</button>}
        <div className="vs-cards">{cardPage.map(o=><button key={o.id} aria-pressed={card?.id===o.id} onClick={()=>setCard(o)}>
          <Thumbnail card={o} src={thumbnails[o.id]||undefined}/>
          <span>{o.label}</span><small>{o.fitDistance!==undefined?t('Відхилення ','Fit distance ')+o.fitDistance:o.kind==='vehicle'?t('Автомобіль','Vehicle'):o.role.replaceAll('_',' ')}</small>
        </button>)}</div>
        {list.length>8&&<div className="vs-pagination">
          <button disabled={!page} onClick={()=>setPage(p=>p-1)} aria-label={t('Попередня сторінка','Previous page')}>‹</button>
          <span>{page+1} / {Math.ceil(list.length/8)}</span>
          <button disabled={(page+1)*8>=list.length} onClick={()=>setPage(p=>p+1)} aria-label={t('Наступна сторінка','Next page')}>›</button>
        </div>}
        {card&&<div className="vs-card-detail">
          {picture&&<img src={picture} alt={card.label}/>}
          <strong>{card.label}</strong>
          {card.dimensions&&<small>{card.dimensions.map(x=>x.toFixed(2)).join(' × ')} m</small>}
          <p>{card.review||card.style}</p><small>{card.rights}</small>
          <div className="vs-toolbar">
            {card.kind==='material'? <button onClick={()=>setSection('materials')}>{t('Редактор матеріалів','Surface editor')}</button>:
             (card.kind==='vehicle'||(card.kind==='local'&&(card.members||0)>1))? <>
               <button disabled={blocked||!capable} onClick={()=>void run('import',{catalogId:card.id})}>{t('Відкрити','Open')}</button>
               {card.kind==='local'&&<button disabled={blocked||!active||!capable} onClick={()=>void run('add',{catalogId:card.id,preview:true})}>{t('Приміряти збірку','Preview assembly add')}</button>}
             </>:
              <><button disabled={blocked||!active||!capable} onClick={()=>void run('add',{catalogId:card.id,role:card.role,preview:true})}>{t('Приміряти','Preview add')}</button>
              <button disabled={blocked||!part||!capable} onClick={()=>void run('fit',{catalogId:card.id,role:card.role,fitMode,preview:true})}>{t('Приміряти заміну','Preview replacement')}</button></>}
          </div>
        </div>}
      </section>
      <section className="vs-panel vs-viewport">
        <div className="vs-section-title"><Box size={17}/><h2>{t('Збірка','Assembly')}</h2><div className="vs-flags">{flags}</div></div>
        <div className="vs-editorbar vs-toolbar">
          {([['translate','Рух','Move'],['rotate','Обертання','Rotate'],['scale','Масштаб','Scale']] as const).map(([m,uk,en])=>
            <button key={m} aria-pressed={mode===m} disabled={!active} onClick={()=>setMode(m)}>{t(uk,en)}</button>)}
          <button aria-pressed={ortho} disabled={!active} onClick={()=>setOrtho(!ortho)}>{ortho?t('Ортографічна','Orthographic'):t('Перспектива','Perspective')}</button>
          <button aria-pressed={isolate} disabled={!active||!selection.length} onClick={()=>{setDraft(undefined);setIsolate(!isolate)}}>{t('Ізолювати','Isolate')}</button>
        </div>
        <div className="vs-stage">
          {preview&&loaded===revision&&displayed?<VehicleViewport data={preview} components={displayed.components} selection={selection}
            hidden={noneHidden} isolate={isolate&&!state?.candidate} mode={mode} orthographic={ortho} locked={blocked} reset={reset}
            onSelect={select} onDraft={setDraft} message={t('WebGL не зміг відкрити перегляд.','WebGL could not open the preview.')}/>:<div className="vs-empty"><Box size={34}/><strong>{active?t('Завантажую 3D…','Loading 3D…'):t('Відкрийте автомобіль','Open a vehicle')}</strong>
            {active&&<progress value={loading} max={100}/>}
            <p>{t('GLB, BLEND або вихідний MLOD','GLB, BLEND or authored MLOD')}</p>
            {!workspace&&<button className="vs-primary" onClick={()=>void chooseWorkspace()}><FolderOpen size={16}/>{t('Обрати локальну папку','Choose local workspace')}</button>}
          </div>}
        </div>
        {(draft||state?.candidate)&&<div className="vs-editorbar vs-toolbar vs-review">
          <span>{state?.candidate?t('Попередня примірка','Preview revision'):t('Трансформація для перегляду','Transform preview')}</span>
          <button className="vs-primary" disabled={disabled} onClick={()=>state?.candidate?history('vehicleApplyCandidate'):void run('transform',{matrix:draft})}>{t('Застосувати','Apply')}</button>
          <button disabled={disabled} onClick={()=>state?.candidate?history('vehicleDiscardCandidate'):(setDraft(undefined),setReset(x=>x+1))}>{t('Відкинути','Discard')}</button>
        </div>}
        <div className="vs-stage-footer"><span>{count?count+' '+t('компонентів','components'):'—'}</span>
          <div className="vs-toolbar">
            <button title={t('Попередня ревізія','Previous revision')} disabled={disabled||!state?.canUndo}
              onClick={()=>history('vehicleUndo')}><RotateCcw size={15}/></button>
            <button title={t('Наступна ревізія','Next revision')} disabled={disabled||!state?.canRedo}
              onClick={()=>history('vehicleRedo')}><RotateCw size={15}/></button>
            <button disabled={blocked||!active} onClick={()=>void exportFile('blend')}><ArrowDownToLine size={15}/>BLEND</button>
            <button disabled={blocked||!active} onClick={()=>void exportFile('glb')}><ArrowDownToLine size={15}/>GLB</button>
          </div>
        </div>
        {!!displayed?.warnings.length&&<details className="vs-warnings"><summary>{displayed.warnings[0]}{displayed.warnings.length>1?' · +'+(displayed.warnings.length-1):''}</summary>{displayed.warnings.slice(1).map(w=><div key={w}>{w}</div>)}</details>}
      </section>
      <section className="vs-panel vs-inspector">
        <div className="vs-section-title"><Layers size={16}/><h2>{t('Компоненти','Components')}</h2></div>
        <Components parts={displayed?.components||[]} selection={selection} select={(name,extend)=>{select(name,extend);setRanked(null)}} disabled={blocked} t={t}/>
        <div className="vs-editorbar vs-toolbar">
          <button disabled={blocked||!selection.length} onClick={()=>void run('visibility',{visible:false})}>{t('Сховати','Hide')}</button>
          <button disabled={blocked||!selection.length} onClick={()=>void run('visibility',{visible:true})}>{t('Показати','Show')}</button>
          <small>{selection.length} {t('вибрано','selected')}</small>
        </div>
        {part&&<div className="vs-stats"><span>{part.triangles.toLocaleString()} {t('трикутників','triangles')}</span><span>{part.sizeM.map(n=>n.toFixed(2)).join(' × ')} m</span>{part.review&&<em>{part.review}</em>}</div>}
        <nav className="vs-modes">{([['assembly','Складання','Assembly'],['materials','Матеріали','Surface'],['body','Кузов','Body Designer'],['checks','Перевірка','Inspect'],['commands','Команди','Commands']] as const).map(([key,uk,en])=><button key={key} aria-pressed={section===key} onClick={()=>setSection(key)}>{t(uk,en)}</button>)}</nav>
        {section==='assembly'&&<div className="vs-controls">
          <label>{t('Роль донора','Donor role')}<select value={role} onChange={e=>setRole(e.target.value)}>{roles.map(r=><option key={r} value={r}>{r.replaceAll('_',' ')}</option>)}</select></label>
          <div className="vs-actions">
            <button disabled={disabled||!part} onClick={()=>void ask(t('Порівнюю габарити…','Comparing envelopes…'),async()=>{
              setRanked(await call<Card[]>(language,'vehicleDonors',payload({dimensions:part?.sizeM,role})));setFilter('');setCategory('');setLimits(['','',''])
            })}><Search size={15}/>{t('Підібрати донорів','Find donors')}</button>
            <button disabled={disabled||!active||!capable} onClick={()=>void chooseAsset('add')}>{t('Додати файл','Add file')}</button>
            <button disabled={blocked||!part||!capable} onClick={()=>void chooseAsset('fit')}>{t('Замінити з файла','Replace from file')}</button>
            <button disabled={blocked||selection.length!==1||!capable} onClick={()=>void run('split')}>{t('Розділити за островами','Split loose parts')}</button>
          </div>
          <label>{t('Примірка','Donor fitting')}<select value={fitMode} onChange={e=>setFitMode(e.target.value)}><option value="uniform">{t('Рівномірно','Uniform')}</option><option value="envelope">{t('За трьома осями','Per axis')}</option><option value="socket">{t('За авторськими кріпленнями','Match authored sockets')}</option></select></label>
          <label>{t('Сторона донора в системі кузова','Donor side in body coordinates')}<select value={orientation} onChange={e=>setOrientation(e.target.value)}>
            <option value="keep">{t('Зберегти орієнтацію','Keep orientation')}</option><option value="positiveX">+X → ±X</option><option value="negativeX">−X → ±X</option></select></label>
          <div className="vs-field"><input aria-label={t('Назва групи','Group name')} value={group} onChange={e=>setGroup(e.target.value)}/><button disabled={blocked||!part||!group.trim()} onClick={()=>void run('group',{group})}>{t('Групувати','Group')}</button></div>
          <div className="vs-field"><input aria-label={t('Назва нового модуля','New module name')} value={partName} onChange={e=>setPartName(e.target.value)}/>
            <button disabled={blocked||!part||!partName.trim()||!capable} onClick={()=>void run('savePart',{partName})}>{t('У бібліотеку','Save module')}</button></div>
          <label>{t('Масштаб компонента XYZ','Component scale XYZ')}<div className="vs-vector">{inputs.map((v,i)=><input key={i} aria-label={'Scale '+ 'XYZ'[i]} type="number" step=".01" min=".8" max="1.25" value={v} onChange={e=>setInputs(inputs.map((k,j)=>i===j?e.target.value:k))}/>)}</div></label>
          <label>{t('Зміщення XYZ, м','Offset XYZ, m')}<div className="vs-vector">{offset.map((v,i)=><input key={i} aria-label={'Offset '+ 'XYZ'[i]} type="number" step=".01" value={v} onChange={e=>setOffset(offset.map((k,j)=>i===j?e.target.value:k))}/>)}</div></label>
          <button disabled={blocked||!part||!capable} onClick={()=>void run('transform',{scale:inputs.map(Number),offset:offset.map(Number),preview:true})}><Wrench size={15}/>{t('Приміряти трансформацію','Preview transform')}</button>
          <details><summary>{t('Lattice торпеди · експериментально','Dashboard lattice · experimental')}</summary>
            <p>{t('Профіль JSON має вказувати штатну торпеду, обшивку й кузов поточної сцени. Перед прийняттям перевірте зазори.','The JSON profile must bind the native dashboard, liner and shell in this scene. Review clearances before acceptance.')}</p>
            <div className="vs-field"><input aria-label="Lattice profile" value={profile} onChange={e=>setProfile(e.target.value)} placeholder="profile.json"/><button onClick={()=>void pick('json','Lattice profile').then(p=>{if(p)setProfile(p)}).catch(e=>setError(String(e)))}><FolderOpen size={15}/></button></div>
            <button disabled={disabled||!profile||!part||!capable} onClick={()=>void run('adaptive',{profile})}>{t('Створити варіант для рев’ю','Create review candidate')}</button>
          </details>
        </div>}
        {section==='body'&&<div className="vs-controls">
          <label>{t('Секційна операція · експериментально','Section edit · experimental')}<select value={bodyMode} onChange={e=>setBodyMode(e.target.value)}>
            {([['wheelbase','Колісна база','Wheelbase'],['front','Передній звис','Front overhang'],['rear','Задній звис','Rear overhang'],
              ['roof','Висота даху','Roof height'],['width','Розширення секцій','Section width'],['arch','Колісні арки','Wheel arches']] as const)
              .map(([key,uk,en])=><option key={key} value={key}>{t(uk,en)}</option>)}
          </select></label>
          <p className="vs-muted">{t('Вибери оболонку та секції рами. X поперек, Z вгору. Для бази й звисів вводь межі відносно вибраного напряму вперед.','Select shell and frame sections. X across, Z up. For wheelbase and overhangs, use boundaries measured along the chosen forward direction.')}</p>
          <label>{t('Напрям уперед','Forward direction')}<select value={heading} onChange={e=>setHeading(e.target.value)}><option value="1">+Y</option><option value="-1">−Y</option></select></label>
          {part?.centerM&&<small>{t('Центр виділеного XYZ, м','Selected center XYZ, m')} · {part.centerM.join(' / ')}</small>}
          <label>{t('Зміна, м','Change, m')}<input type="number" value={amount} step=".01" onChange={e=>setAmount(e.target.value)}/></label>
          <label>{bodyMode==='arch'?t('Центр арки Y/Z і радіус, м','Arch center Y/Z and radius, m'):t('Межі переходу, м','Transition boundaries, m')}
            <div className="vs-vector">{zone.slice(0,bodyMode==='arch'?3:2).map((v,i)=><input key={i} aria-label={'Zone '+(i+1)} type="number" value={v} step=".01" onChange={e=>setZone(z=>z.map((x,k)=>k===i?e.target.value:x))}/>)}</div>
          </label>
          <button disabled={blocked||!part||!capable} onClick={()=>void run('body',{bodyMode,amount:Number(amount),zone:zone.map(Number),heading:Number(heading),preview:true})}>{t('Побудувати попередню версію','Build section preview')}</button>
          <details><summary>{t('Передні й задні модулі','Front and rear modules')}</summary>
            <p>{t('Вибери наявну знімну секцію та приміряй сумісного донора з каталогу.','Select a removable section, then preview a compatible donor from the library.')}</p>
          </details>
          <p className="vs-muted">{t('Автоконвертація SUV / Pickup / Hardtop / Soft-top / Open заблокована до перевірки сумісних шаблонів.','Automatic SUV / Pickup / Hardtop / Soft-top / Open conversion is gated on verified compatible templates.')}</p>
        </div>}
        {section==='materials'&&<div className="vs-controls">
          <label>{t('Поверхня','Surface type')}<select value={surface} onChange={e=>setSurface(e.target.value)}><option value="solid">{t('Непрозора','Opaque')}</option><option value="glass">{t('Скло','Glass')}</option></select></label>
          {surface==='glass'&&<label>{t('Непрозорість','Opacity')}<input type="number" min="0" max="1" step=".05" value={opacity} onChange={e=>setOpacity(e.target.value)}/></label>}
          <label>{t('Колір бази','Base color')}<input type="color" value={color} onChange={e=>setColor(e.target.value)}/></label>
          <label>{t('Шорсткість','Roughness')}<input type="number" min="0" max="1" step=".05" value={rough} onChange={e=>setRough(e.target.value)}/></label>
          <label>{t('Металічність','Metallic')}<input type="number" min="0" max="1" step=".05" value={metal} onChange={e=>setMetal(e.target.value)}/></label>
          <label>{t('Карта кольору PNG / JPG / TGA','PNG / JPG / TGA color map')}
            <div className="vs-field"><input value={texture} onChange={e=>setTexture(e.target.value)}/>
            <button aria-label={t('Відкрити текстуру','Open texture')} onClick={()=>void pick('png,jpg,jpeg,tga','Texture').then(p=>{if(p)setTexture(p)}).catch(e=>setError(String(e)))}><FolderOpen size={15}/></button></div></label>
          <button disabled={blocked||!part||!capable} onClick={()=>void run('material',{color,roughness:Number(rough),metallic:Number(metal),texture,surface,opacity:Number(opacity),preview:true})}>
            {t('Замінити матеріал компонента','Replace component material')}</button>
          {part?.materials.length?<p className="vs-muted">{part.materials.slice(0,9).join(' · ')}</p>:null}
        </div>}
        {section==='checks'&&<div className="vs-controls">
          <button disabled={blocked||!active||!capable} onClick={()=>void run('validate')}>{ops.validate}</button>
          {qa&&<>
            <strong>{t('Перевірено mesh-об’єктів','Mesh objects checked')} · {qa.components.length}</strong>
            {qa.components.filter(o=>Object.values(o.qa||{}).some(Boolean)).slice(0,10).map(o=><div className="vs-result" key={o.name}>
              <b>{o.name}</b><small>{Object.entries(o.qa||{}).filter(([,v])=>v).map(([k,v])=>k+' '+v).join(' · ')}</small></div>)}
            <small>{t('Статичні контакти. Для щільних мешів використовується вибірка.','Static contacts. Dense meshes use triangle sampling.')}</small>
            {qa.result.overlap?.slice(0,8).map((x,i)=><div className="vs-result" key={i}>{x.object}<small>{x.trianglePairs}</small></div>)}
          </>}
          {displayed?.result.adaptive&&<div className="vs-result"><b>{t('Експериментальна підгонка','Experimental fit')}</b>
            {Object.entries(displayed.result.adaptive.contacts_baseline_adaptive).map(([name,values])=><small key={name}>{name} · {values.join(' → ')}</small>)}</div>}
        </div>}
        {(displayed?.result.fit||displayed?.result.body)&&<div className="vs-controls vs-candidate-metrics">
          {displayed.result.fit&&<small>{displayed.result.fit.placements.length} {t('примірок','fits')}{displayed.result.fit.gapMM&&' · '+displayed.result.fit.gapMM.min+' mm'}</small>}
          {displayed.result.body&&<small>{displayed.result.body.vertices} {t('змінено вершин','vertices changed')} · {displayed.result.body.movedRigid} {t('переміщено деталей','rigid parts moved')}</small>}
          {(displayed.result.fit?.contacts||displayed.result.body?.contacts)?.slice(0,5).map((x,i)=><small key={i}>{x.object} · {x.trianglePairs}</small>)}
        </div>}
        {section==='commands'&&<div className="vs-controls">
          <label>{t('Операція текстом','Text operation')}<textarea rows={2} value={text} onChange={e=>{setText(e.target.value);setPlan(undefined)}} placeholder={t('Перевір геометрію','Validate the geometry')}/></label>
          <label>{t('Модель Ollama, необов’язково','Ollama model, optional')}<input value={model} onChange={e=>setModel(e.target.value)} placeholder="localhost"/></label>
          <button disabled={disabled||!text.trim()} onClick={()=>void ask(t('Готую команду…','Preparing operation…'),async()=>setPlan(await call<Plan>(language,'vehiclePlan',{text,model})))}>
            <Sparkles size={14}/>{t('Розпізнати команду','Interpret command')}</button>
          {plan&&<div className="vs-result"><b>{planName(plan.action)}</b><small>{plan.source}</small>
            <button disabled={disabled||!active||!capable||plan.action==='unsupported'||plan.action==='split'&&!part||plan.action==='segment'&&!state?.capability.vehicleSeg[version]}
              onClick={()=>void run(plan.action==='segment'?'sample':plan.action,{version})}>{t('Виконати','Run')}</button></div>}
          <label>VehicleSeg<select value={version} onChange={e=>setVersion(e.target.value)}><option value="v2">v2 · {t('великі збірки','coarse assemblies')}</option><option value="v5">v5 · {t('підказки деталей','component hints')}</option><option value="v6">v6 · {t('сидіння та кермо, пілот','seats and steering, pilot')}</option></select></label>
          <button disabled={disabled||!active||!state?.capability.vehicleSeg[version]} onClick={()=>void run('sample',{version})}>{t('Показати семантичні підказки','Show semantic suggestions')}</button>
          {!state?.capability.vehicleSeg[version]&&<p className="vs-muted">{t('Потрібні локальні ваги та сумісне середовище VehicleSeg.','Requires local checkpoint and compatible VehicleSeg runtime.')}</p>}
          {hint&&<><p className="vs-muted">{hint.detail}</p>{hint.suggestions.slice(0,12).map(h=><div className="vs-result" key={h.object}>{h.object}<small>{h.roles.map(x=>x.role+' '+x.score).join(' · ')}</small></div>)}</>}
        </div>}
      </section>
    </div>
    {busy&&<div className="vs-job" role="status"><progress/><span>{busy}{job&&' · '+seconds+' s'}</span>
      {job&&<button onClick={()=>void call(language,'vehicleCancel',{job}).catch(e=>setError(String(e)))}>{t('Скасувати','Cancel')}</button>}</div>}
    <details className="vs-panel vs-journal" open>
      <summary className="vs-section-title"><Wrench size={15}/><span>{t('Журнал операцій','Operations log')}</span></summary>
      {(state?.journal||[]).slice(-6).reverse().map((item,i)=><div className="vs-log-row" key={item.date+i}><time>{item.date.slice(11,19)}</time><span>{item.action}</span><span className={item.status==='failed'?'vs-bad':''}>{item.status}</span><small>{item.detail}</small></div>)}
    </details>
  </div>
}
