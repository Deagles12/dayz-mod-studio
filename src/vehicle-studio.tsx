import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { open, save } from '@tauri-apps/plugin-dialog'
import { ArrowDownToLine, Box, Check, CircleAlert, FolderOpen, Grid2X2, Layers, RotateCcw, Search, Settings2, Sparkles, Upload, Wrench } from 'lucide-react'
import { call } from './backend'
import { Preview } from './models'
import type { Lang } from './locale'
import './vehicle-studio.css'

type Settings = Record<string, string>
type Part = {name: string; triangles: number; faces: number; sizeM: number[]; role: string; materials: string[]; review?: string; qa?: Record<string, number>}
type Card = {id: string; label: string; kind: string; role: string; style: string; family: string; preview?: string; dimensions?: number[]; rights?: string; review?: string; warnings?: string[]; fitDistance?: number}
type Hint = {version: string; detail: string; textureCoverage: number; ambiguousPose: boolean; suggestions: {object: string; samples: number; roles: {role: string; score: number}[]}[]}
type Scene = {components: Part[]; operation: string; warnings: string[]; repairedSourceUVCorners: number; result: {
  overlap?: {object: string; trianglePairs: number}[]; reviewRequired?: boolean; adaptive?: {contacts_baseline_adaptive: Record<string, number[]>}
}}
type State = {workspace: string; revision: string | null; settings: Settings; capability: {blender: string | null; mlod: boolean; vehicleSeg: Record<string, boolean>}; scene: Scene | null; canUndo: boolean; journal: {action: string; status: string; date: string; detail?: string}[]; event?: Scene | Hint}
type Plan = {action: string; source: string}
const configFields=[
  ['blender','Blender executable','Виконуваний файл Blender','exe'],
  ['addon','DayZObjectBuilder parent folder','Папка, яка містить DZObjectBuilder','directory'],
  ['catalog','Vehicle catalog JSON','JSON каталогу автомобілів','json'],
  ['parts','VehicleParts manifest JSON','JSON маніфесту VehicleParts','json'],
  ['assets','Source asset root','Папка вихідних асетів','directory'],
  ['reference','Vehicle reference library','Бібліотека еталонів','directory'],
  ['research','VehicleSeg research workspace','Робоча папка VehicleSeg','directory'],
] as const
const roles=['seat','dashboard_group','steering','wheel','door','engine','trim','body','chassis','cabin_assembly','wheel_disc','grille']
const desktop=()=> '__TAURI_INTERNALS__' in window

async function pick(extension: string, title: string) {
  const path=await open(extension==='directory'?{directory:true,title}:{title,filters:[{name:title,extensions:extension.split(',')}]})
  return typeof path==='string'?path:null
}

export function VehicleStudio({language, onStatus}: {language:Lang;onStatus:(value:string)=>void}) {
  const t=(uk:string,en:string)=>language==='uk'?uk:en
  const [workspace,setWorkspace]=useState(()=>localStorage.getItem('ddm.vehicle.workspace')||'')
  const [state,setState]=useState<State>()
  const [preview,setPreview]=useState<string>()
  const [catalog,setCatalog]=useState<Card[]>([])
  const [card,setCard]=useState<Card>()
  const [picture,setPicture]=useState<string>()
  const [selected,setSelected]=useState('')
  const [role,setRole]=useState('seat')
  const [filter,setFilter]=useState('')
  const [ranked,setRanked]=useState<Card[]|null>(null)
  const [settings,setSettings]=useState<Settings|null>(null)
  const [busy,setBusy]=useState('')
  const [error,setError]=useState('')
  const [section,setSection]=useState<'assembly'|'materials'|'checks'|'commands'>('assembly')
  const [inputs,setInputs]=useState(['1','1','1'])
  const [offset,setOffset]=useState(['0','0','0'])
  const [fitMode,setFitMode]=useState('uniform')
  const [color,setColor]=useState('#587987')
  const [rough,setRough]=useState('0.48')
  const [metal,setMetal]=useState('0')
  const [texture,setTexture]=useState('')
  const [profile,setProfile]=useState('')
  const [version,setVersion]=useState('v5')
  const [text,setText]=useState('')
  const [model,setModel]=useState('')
  const [plan,setPlan]=useState<Plan>()
  const [qa,setQA]=useState<Scene>()
  const [hint,setHint]=useState<Hint>()

  const part=state?.scene?.components.find(o=>o.name===selected)
  const count=state?.scene?.components.length||0
  const active=Boolean(state?.revision)
  const disabled=Boolean(busy)||!workspace
  const capable=Boolean(state?.capability.blender)
  const list=useMemo(()=>(ranked||catalog).filter(o=>[o.label,o.role,o.family,o.style].join(' ').toLowerCase().includes(filter.toLowerCase())),[ranked,catalog,filter])
  const tell=(message:string)=>{setBusy(message);onStatus(message)}
  const payload=(args:Record<string,unknown>={})=>({workspace,...args})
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
      setSelected(result.scene?.components[0]?.name||'')
      void refreshCatalog(workspace)
    }).catch(e=>{if(current)setError(String(e))}).finally(()=>{if(current)tell('')})
    return ()=>{current=false}
  },[workspace])
  useEffect(()=>{
    let current=true
    setPreview(undefined)
    if (!state?.revision)return
    call<string>(language,'vehiclePreview',{workspace:state.workspace}).then(p=>{if(current)setPreview(p)})
      .catch(e=>{if(current)setError(String(e))})
    return ()=>{current=false}
  },[state?.workspace,state?.revision])
  useEffect(()=>{
    let live=true
    setPicture(undefined)
    if (card) call<string|null>(language,'vehicleCard',payload({id:card.id})).then(image=>{if(live&&image)setPicture(image)}).catch(()=>{})
    return ()=>{live=false}
  },[card,workspace])
  async function ask(label:string, fn:()=>Promise<void>) {
    setError('');tell(label)
    try {await fn()} catch(e){setError(String(e))} finally {tell('')}
  }
  async function run(action:string, args:Record<string,unknown>={}) {
    await ask(t('Виконую локальну операцію…','Running local operation…'),async()=>{
      const s=await call<State>(language,'vehicleRun',payload({action,selected,role,...args}),m=>m.text&&tell(m.text))
      setState(s);setPlan(undefined)
      if (s.event&&'suggestions' in s.event) {setHint(s.event);setSection('commands')}
      else if (s.event&&'components' in s.event) {setQA(s.event);setSection('checks')}
      else if (s.revision!==state?.revision) {
        setQA(undefined);setHint(undefined);setRanked(null)
        if (!s.scene?.components.some(o=>o.name===selected))setSelected(s.scene?.components[0]?.name||'')
      }
    })
  }
  async function chooseWorkspace() {
    try {
      const root=await pick('directory',t('Локальна папка проєкту','Local workspace'))
      if (root) {setState(undefined);setCard(undefined);setRanked(null);setQA(undefined);setHint(undefined);setSettings(null);localStorage.setItem('ddm.vehicle.workspace',root);setWorkspace(root)}
    } catch(e){setError(String(e))}
  }
  async function chooseAsset(action:string) {
    try {const path=await pick('glb,blend,p3d','GLB / BLEND / MLOD')
      if (path) await run(action,{source:path,fitMode})}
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
        <button className="vs-primary" disabled={disabled||!capable} onClick={()=>void chooseAsset('import')}><Upload size={16}/>{t('Імпорт','Import')}</button>
      </div>
    </header>
    {!desktop()&&<p className="vs-error">{t('Запустіть Windows-застосунок для локальних операцій.','Open the Windows app for local operations.')}</p>}
    {error&&<p className="vs-error" role="alert"><CircleAlert size={16}/>{error}</p>}
    {settings&&<section className="vs-panel vs-config" aria-label={t('Налаштування','Settings')}>
      <div className="vs-section-title"><Settings2 size={18}/><h2>{t('Локальні інструменти та бібліотеки','Local tools and libraries')}</h2></div>
      <div>{configFields.map(([key,en,uk,ext])=><label key={key}>{t(uk,en)}
        <div className="vs-field"><input value={settings[key]||''} onChange={e=>setSettings({...settings,[key]:e.target.value})}/>
          <button aria-label={t(uk,en)} type="button" onClick={()=>void pick(ext,t(uk,en)).then(v=>{if(v)setSettings({...settings,[key]:v})}).catch(e=>setError(String(e)))}><FolderOpen size={15}/></button></div></label>)}</div>
      <button className="vs-primary" disabled={disabled} onClick={()=>void ask(t('Зберігаю параметри…','Saving settings…'),async()=>{
        setState(await call<State>(language,'vehicleSettings',payload({settings})));setSettings(null);setRanked(null);setCard(undefined);await refreshCatalog(workspace)
      })}><Check size={16}/>{t('Зберегти','Save')}</button>
    </section>}
    <div className="vs-grid">
      <section className="vs-panel vs-library">
        <div className="vs-section-title"><Grid2X2 size={16}/><h2>{t('Бібліотека','Library')}</h2><span>{list.length}</span></div>
        <div className="vs-field vs-search"><Search size={15}/><input aria-label={t('Пошук деталей','Search parts')} value={filter} placeholder={t('Кузов, сімейство, деталь…','Body, family, part…')} onChange={e=>setFilter(e.target.value)}/></div>
        {!catalog.length&&<p className="vs-muted">{t('Підключіть локальний каталог або маніфест VehicleParts у параметрах.','Connect a local catalog or VehicleParts manifest in Settings.')}</p>}
        {ranked&&<button className="vs-chip" onClick={()=>setRanked(null)}>{t('Усі записи','All entries')}</button>}
        <div className="vs-cards">{list.map(o=><button key={o.id} aria-pressed={card?.id===o.id} onClick={()=>setCard(o)}>
          <span>{o.label}</span><small>{o.fitDistance!==undefined?t('Відхилення ','Fit distance ')+o.fitDistance:o.kind==='vehicle'?t('Автомобіль','Vehicle'):o.role.replaceAll('_',' ')}</small>
        </button>)}</div>
        {card&&<div className="vs-card-detail">
          {picture&&<img src={picture} alt={card.label}/>}
          <strong>{card.label}</strong>
          {card.dimensions&&<small>{card.dimensions.map(x=>x.toFixed(2)).join(' × ')} m</small>}
          <p>{card.review||card.style}</p><small>{card.rights}</small>
          <div className="vs-toolbar">
            {card.kind==='vehicle'? <button disabled={disabled||!capable} onClick={()=>void run('import',{catalogId:card.id})}>{t('Відкрити','Open')}</button>:
              <><button disabled={disabled||!active||!capable} onClick={()=>void run('add',{catalogId:card.id,role:card.role})}>{t('Додати','Add')}</button>
              <button disabled={disabled||!part||!capable} onClick={()=>void run('fit',{catalogId:card.id,role:card.role,fitMode})}>{t('Замінити','Replace')}</button></>}
          </div>
        </div>}
      </section>
      <section className="vs-panel vs-viewport">
        <div className="vs-section-title"><Box size={17}/><h2>{t('Збірка','Assembly')}</h2><div className="vs-flags">{flags}</div></div>
        <div className="vs-stage">
          {preview?<Preview data={preview} fallback={t('WebGL не зміг відкрити перегляд.','WebGL could not open the preview.')}/>:<div className="vs-empty"><Box size={34}/><strong>{active?t('Завантажую 3D…','Loading 3D…'):t('Відкрийте автомобіль','Open a vehicle')}</strong>
            <p>{t('GLB, BLEND або вихідний MLOD','GLB, BLEND or authored MLOD')}</p>
            {!workspace&&<button className="vs-primary" onClick={()=>void chooseWorkspace()}><FolderOpen size={16}/>{t('Обрати локальну папку','Choose local workspace')}</button>}
          </div>}
        </div>
        <div className="vs-stage-footer"><span>{count?count+' '+t('компонентів','components'):'—'}</span>
          <div className="vs-toolbar">
            <button title={t('Попередня ревізія','Previous revision')} disabled={disabled||!state?.canUndo}
              onClick={()=>void ask(t('Повертаю ревізію…','Restoring revision…'),async()=>{const s=await call<State>(language,'vehicleUndo',payload());setState(s);setSelected(s.scene?.components[0]?.name||'');setQA(undefined)})}><RotateCcw size={15}/></button>
            <button disabled={disabled||!active} onClick={()=>void exportFile('blend')}><ArrowDownToLine size={15}/>BLEND</button>
            <button disabled={disabled||!active} onClick={()=>void exportFile('glb')}><ArrowDownToLine size={15}/>GLB</button>
          </div>
        </div>
        {!!state?.scene?.warnings.length&&<p className="vs-warnings">{state.scene.warnings[0]}{state.scene.warnings.length>1?' · +'+(state.scene.warnings.length-1):''}</p>}
      </section>
      <section className="vs-panel vs-inspector">
        <div className="vs-section-title"><Layers size={16}/><h2>{t('Компоненти','Components')}</h2></div>
        <label className="vs-component"><select aria-label={t('Активний компонент','Active component')} value={selected} onChange={e=>{setSelected(e.target.value);setRanked(null)}}>
          <option value="">{t('Вибрати компонент','Choose component')}</option>
          {state?.scene?.components.map(o=><option key={o.name} value={o.name}>{o.name}</option>)}
        </select></label>
        {part&&<div className="vs-stats"><span>{part.triangles.toLocaleString()} {t('трикутників','triangles')}</span><span>{part.sizeM.map(n=>n.toFixed(2)).join(' × ')} m</span>{part.review&&<em>{part.review}</em>}</div>}
        <nav className="vs-modes">{([['assembly','Складання','Assembly'],['materials','Матеріали','Surface'],['checks','Перевірка','Inspect'],['commands','Команди','Commands']] as const).map(([key,uk,en])=><button key={key} aria-pressed={section===key} onClick={()=>setSection(key)}>{t(uk,en)}</button>)}</nav>
        {section==='assembly'&&<div className="vs-controls">
          <label>{t('Роль донора','Donor role')}<select value={role} onChange={e=>setRole(e.target.value)}>{roles.map(r=><option key={r} value={r}>{r.replaceAll('_',' ')}</option>)}</select></label>
          <div className="vs-actions">
            <button disabled={disabled||!part} onClick={()=>void ask(t('Порівнюю габарити…','Comparing envelopes…'),async()=>{
              setRanked(await call<Card[]>(language,'vehicleDonors',payload({dimensions:part?.sizeM,role})));setFilter('')
            })}><Search size={15}/>{t('Підібрати донорів','Find donors')}</button>
            <button disabled={disabled||!active||!capable} onClick={()=>void chooseAsset('add')}>{t('Додати файл','Add file')}</button>
            <button disabled={disabled||!part||!capable} onClick={()=>void chooseAsset('fit')}>{t('Замінити з файла','Replace from file')}</button>
            <button disabled={disabled||!part||!capable} onClick={()=>void run('split')}>{t('Розділити за островами','Split loose parts')}</button>
          </div>
          <label>{t('Примірка до габаритів','Envelope fitting')}<select value={fitMode} onChange={e=>setFitMode(e.target.value)}><option value="uniform">{t('Рівномірно','Uniform')}</option><option value="envelope">{t('За трьома осями','Per axis')}</option></select></label>
          <label>{t('Масштаб компонента XYZ','Component scale XYZ')}<div className="vs-vector">{inputs.map((v,i)=><input key={i} aria-label={'Scale '+ 'XYZ'[i]} type="number" step=".01" min=".8" max="1.25" value={v} onChange={e=>setInputs(inputs.map((k,j)=>i===j?e.target.value:k))}/>)}</div></label>
          <label>{t('Зміщення XYZ, м','Offset XYZ, m')}<div className="vs-vector">{offset.map((v,i)=><input key={i} aria-label={'Offset '+ 'XYZ'[i]} type="number" step=".01" value={v} onChange={e=>setOffset(offset.map((k,j)=>i===j?e.target.value:k))}/>)}</div></label>
          <button disabled={disabled||!part||!capable} onClick={()=>void run('transform',{scale:inputs.map(Number),offset:offset.map(Number)})}><Wrench size={15}/>{t('Застосувати','Apply transform')}</button>
          <details><summary>{t('Lattice торпеди · експериментально','Dashboard lattice · experimental')}</summary>
            <p>{t('Профіль JSON має вказувати штатну торпеду, обшивку й кузов поточної сцени. Перед прийняттям перевірте зазори.','The JSON profile must bind the native dashboard, liner and shell in this scene. Review clearances before acceptance.')}</p>
            <div className="vs-field"><input aria-label="Lattice profile" value={profile} onChange={e=>setProfile(e.target.value)} placeholder="profile.json"/><button onClick={()=>void pick('json','Lattice profile').then(p=>{if(p)setProfile(p)}).catch(e=>setError(String(e)))}><FolderOpen size={15}/></button></div>
            <button disabled={disabled||!profile||!part||!capable} onClick={()=>void run('adaptive',{profile})}>{t('Створити варіант для рев’ю','Create review candidate')}</button>
          </details>
        </div>}
        {section==='materials'&&<div className="vs-controls">
          <label>{t('Колір бази','Base color')}<input type="color" value={color} onChange={e=>setColor(e.target.value)}/></label>
          <label>{t('Шорсткість','Roughness')}<input type="number" min="0" max="1" step=".05" value={rough} onChange={e=>setRough(e.target.value)}/></label>
          <label>{t('Металічність','Metallic')}<input type="number" min="0" max="1" step=".05" value={metal} onChange={e=>setMetal(e.target.value)}/></label>
          <label>{t('Карта кольору PNG / JPG / TGA','PNG / JPG / TGA color map')}
            <div className="vs-field"><input value={texture} onChange={e=>setTexture(e.target.value)}/>
            <button aria-label={t('Відкрити текстуру','Open texture')} onClick={()=>void pick('png,jpg,jpeg,tga','Texture').then(p=>{if(p)setTexture(p)}).catch(e=>setError(String(e)))}><FolderOpen size={15}/></button></div></label>
          <button disabled={disabled||!part||!capable} onClick={()=>void run('material',{color,roughness:Number(rough),metallic:Number(metal),texture})}>
            {t('Замінити матеріал компонента','Replace component material')}</button>
          {part?.materials.length?<p className="vs-muted">{part.materials.slice(0,9).join(' · ')}</p>:null}
        </div>}
        {section==='checks'&&<div className="vs-controls">
          <button disabled={disabled||!active||!capable} onClick={()=>void run('validate')}>{ops.validate}</button>
          {qa&&<>
            <strong>{t('Перевірено mesh-об’єктів','Mesh objects checked')} · {qa.components.length}</strong>
            {qa.components.filter(o=>Object.values(o.qa||{}).some(Boolean)).slice(0,10).map(o=><div className="vs-result" key={o.name}>
              <b>{o.name}</b><small>{Object.entries(o.qa||{}).filter(([,v])=>v).map(([k,v])=>k+' '+v).join(' · ')}</small></div>)}
            <small>{t('Перетини виділеної деталі','Selected-component surface contacts')}</small>
            {qa.result.overlap?.slice(0,8).map(x=><div className="vs-result" key={x.object}>{x.object}<small>{x.trianglePairs}</small></div>)}
          </>}
          {state?.scene?.result.adaptive&&<div className="vs-result"><b>{t('Експериментальна підгонка','Experimental fit')}</b>
            {Object.entries(state.scene.result.adaptive.contacts_baseline_adaptive).map(([name,values])=><small key={name}>{name} · {values.join(' → ')}</small>)}</div>}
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
    <section className="vs-panel vs-journal">
      <div className="vs-section-title"><Wrench size={15}/><h2>{t('Журнал операцій','Operations log')}</h2>{busy&&<span role="status">{busy}</span>}</div>
      {(state?.journal||[]).slice(-6).reverse().map((item,i)=><div className="vs-log-row" key={item.date+i}><time>{item.date.slice(11,19)}</time><span>{item.action}</span><span className={item.status==='failed'?'vs-bad':''}>{item.status}</span><small>{item.detail}</small></div>)}
    </section>
  </div>
}
