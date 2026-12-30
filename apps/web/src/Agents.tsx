import {useEffect,useState} from 'react'
import {client} from './client'
import {result,failure,type Schema} from './studio'
import type {ViewProps} from './Organizations'
import './studio.css'

type Agent=Schema['Agent']
type Draft=Schema['Draft']
type Prompt=Schema['Prompt']
type History=Schema['History']

const initial:Draft={name:'',objective:'',tools:[],max_steps:5,max_tokens:512,
  input_schema:{type:'object',properties:{sources:{type:'string'}},required:['sources']},
  output_schema:{type:'object',properties:{finding:{type:'string'}},required:['finding']}}
const example:Prompt={system:'Review only supplied evidence. Return JSON.',template:'{{sources}}',parameters:{sources:'text'},example:{sources:'[]'},output:'json'}

export function Agents({locale,access}:ViewProps){
  const pt=locale==='pt-BR'
  const canEdit=access.permissions.includes('edit')
  const canPublish=access.permissions.includes('publish')
  const [list,populate]=useState<Agent[]>()
  const [query,search]=useState('')
  const [selected,choose]=useState<Agent>()
  const [draft,update]=useState<Draft>(initial)
  const [prompt,write]=useState(example)
  const [parameters,declare]=useState(JSON.stringify(example.parameters))
  const [sample,test]=useState(JSON.stringify(example.example))
  const [model,selectModel]=useState('investigator')
  const [tools,catalog]=useState<string[]>([])
  const [policy,setPolicy]=useState<Schema['Publish']['policy']>('lab-readonly')
  const [temperature,setTemperature]=useState(0)
  const [versions,history]=useState<History[]>([])
  const [preview,show]=useState('')
  const [busy,pending]=useState(false)
  const [error,fail]=useState('')
  const [notice,say]=useState('')
  const [confirm,setConfirm]=useState(false)
  const [refresh,again]=useState(0)
  useEffect(()=>{
    const abort=new AbortController()
    const timer=setTimeout(()=>void Promise.all([
      result(client.GET('/api/v1/agents',{params:{query:{q:query,limit:100}},signal:abort.signal})),
      result(client.GET('/api/v1/tools',{signal:abort.signal}))
    ]).then(([agents,available])=>{
      if(!abort.signal.aborted){
        populate(agents.items)
        catalog([...new Set(available.filter(a=>a.effect==='read').map(a=>a.name))])
      }
    }).catch(err=>{if(!abort.signal.aborted)fail(failure(err,pt))}),180)
    return ()=>{abort.abort();clearTimeout(timer)}
  },[query,refresh,pt])
  async function act(work:()=>Promise<void>){
    if(busy)return
    pending(true);fail('');say('');setConfirm(false)
    try{await work()}catch(err){fail(failure(err,pt))}finally{pending(false)}
  }
  async function load(id?:string){
    let snapshots:History[]=[],current:Agent|undefined
    if(id){
      const params={path:{agent_id:id}}
      current=await result(client.GET('/api/v1/agents/{agent_id}',{params}))
      snapshots=await result(client.GET('/api/v1/agents/{agent_id}/versions',{params}))
    }
    choose(current);update(current?.draft??initial);history(snapshots);show('')
    const source=snapshots[0]?.content
    const body=source?.prompt??example
    write(body);declare(JSON.stringify(body.parameters));test(JSON.stringify(body.example))
    setPolicy(source?.settings.policy??'lab-readonly')
    selectModel(source?.settings.model??'investigator');setTemperature(source?.settings.temperature??0)
  }
  function definition():Prompt{
    try{return {...prompt,parameters:JSON.parse(parameters),example:JSON.parse(sample)}}catch{throw Error('422')}
  }
  async function save(){
    const current=selected?
      await result(client.PUT('/api/v1/agents/{agent_id}',{params:{path:{agent_id:selected.id}},body:{draft,expected_revision:selected.revision}})):
      await result(client.POST('/api/v1/agents',{body:draft}))
    choose(current);update(current.draft);again(v=>v+1)
    say(pt?'Rascunho salvo.':'Draft saved.')
  }
  async function check(){
    const rendered=await result(client.POST('/api/v1/prompts/preview',{body:definition()}))
    show(JSON.stringify(rendered,null,2))
  }
  async function publish(){
    if(!selected||!preview||dirty)return
    const template=await result(client.POST('/api/v1/prompts',{body:{
      name:'studio.'+crypto.randomUUID(),expected_revision:0,definition:definition()}}))
    await result(client.POST('/api/v1/agents/{agent_id}/versions',{params:{path:{agent_id:selected.id}},
      body:{expected_revision:selected.revision,prompt_id:template.id,model,temperature,policy}}))
    await load(selected.id);say(pt?'Versão publicada.':'Version published.')
  }
  async function activate(id:string){
    if(!selected)return
    await result(client.PUT('/api/v1/agents/{agent_id}/active',{params:{path:{agent_id:selected.id}},body:{version_id:id}}))
    history(rows=>rows.map(v=>({...v,active:v.id===id})))
    say(pt?'Versão ativa alterada.':'Active version changed.')
  }
  const dirty=JSON.stringify(selected?.draft)!==JSON.stringify(draft)
  const chosen=draft.tools??[]
  const prior=versions[0]?.content
  const diff=Object.entries({...draft,template:prompt.template,system:prompt.system,model,temperature,policy})
    .flatMap(([key,value])=>{
      const previous:Record<string,unknown>={...prior?.draft,template:prior?.prompt.template,system:prior?.prompt.system,model:prior?.settings.model,temperature:prior?.settings.temperature,policy:prior?.settings.policy}
      return JSON.stringify(value)===JSON.stringify(previous[key])?[]:[key+'  '+JSON.stringify(previous[key]??'—')+' → '+JSON.stringify(value)]
    })
  return <div className="studio">
    <div className="shelf">
      {canEdit&&<button onClick={()=>void act(()=>load())} disabled={busy}>{pt?'Novo agente':'New agent'}</button>}
      <input aria-label={pt?'Pesquisar agentes':'Search agents'} placeholder={pt?'Pesquisar agentes':'Search agents'} value={query} onChange={e=>search(e.target.value)}/>
      {!list&&!error&&<p role="status">{pt?'Carregando…':'Loading…'}</p>}
      {list?.length===0&&<p>{pt?'Nenhum agente.':'No agents.'}</p>}
      {list?.map(a=><button className="secondary" key={a.id} disabled={busy} aria-pressed={a.id===selected?.id}
         onClick={()=>void act(()=>load(a.id))}>{a.draft.name} · r{a.revision}</button>)}
    </div>
    <div>
      {error&&<div role="alert">{error} {selected&&<button className="secondary" onClick={()=>void act(()=>load(selected.id))}>{pt?'Recarregar':'Reload'}</button>}</div>}
      {notice&&<p role="status">{notice}</p>}
      {(selected||canEdit)&&<article>
        <h2>{selected?selected.draft.name+' · r'+selected.revision:(pt?'Criar agente':'Create agent')}</h2>
        <form onSubmit={e=>{e.preventDefault();void act(save)}} onChange={()=>{show('');setConfirm(false)}}>
          <fieldset disabled={!canEdit||busy}>
            <legend>{pt?'Identidade e limites':'Identity and limits'}</legend>
            <label>{pt?'Nome':'Name'}<input required maxLength={100} value={draft.name} onChange={e=>update({...draft,name:e.target.value})}/></label>
            <label>{pt?'Objetivo':'Objective'}<textarea required maxLength={2000} value={draft.objective} onChange={e=>update({...draft,objective:e.target.value})}/></label>
            <div className="split">
              <label>{pt?'Passos':'Steps'}<input type="number" min="1" max="100" value={draft.max_steps} onChange={e=>update({...draft,max_steps:+e.target.value})}/></label>
              <label>{pt?'Tokens de saída':'Output tokens'}<input type="number" min="1" max="32768" value={draft.max_tokens} onChange={e=>update({...draft,max_tokens:+e.target.value})}/></label>
            </div>
            <strong>{pt?'Leitores autorizados':'Allowed readers'}</strong>
            {[...new Set([...tools,...chosen])].map(name=><label className="choice" key={name}>
              <input type="checkbox" checked={chosen.includes(name)} disabled={!tools.includes(name)&&!chosen.includes(name)}
                onChange={e=>update({...draft,tools:e.target.checked?[...chosen,name]:chosen.filter(t=>t!==name)})}/>{name}
            </label>)}
            {!tools.length&&<p>{pt?'Nenhum leitor registrado.':'No registered readers.'}</p>}
            {canEdit&&<button type="submit">{pt?'Salvar rascunho':'Save draft'}</button>}
          </fieldset>
          <fieldset disabled={!canEdit||busy}>
            <legend>Prompt</legend>
            <label>{pt?'Instruções de sistema':'System instructions'}<textarea value={prompt.system} onChange={e=>write({...prompt,system:e.target.value})}/></label>
            <label>{pt?'Mensagem do usuário':'User message'}<textarea value={prompt.template} onChange={e=>write({...prompt,template:e.target.value})}/></label>
            <label>{pt?'Parâmetros em JSON':'Parameters in JSON'}<input value={parameters} onChange={e=>declare(e.target.value)}/></label>
            <label>{pt?'Exemplo sintético em JSON':'Synthetic example in JSON'}<input value={sample} onChange={e=>test(e.target.value)}/></label>
            <div className="split">
              <label>{pt?'Modelo':'Model'}<select value={model} onChange={e=>selectModel(e.target.value)}>{[...new Set([model,'investigator'])].map(m=><option key={m}>{m}</option>)}</select></label>
              <label>{pt?'Temperatura':'Temperature'}<input type="number" min="0" max="2" step=".1" value={temperature} onChange={e=>setTemperature(+e.target.value)}/></label>
            </div>
            <label>{pt?'Política':'Policy'}<select value={policy} onChange={e=>setPolicy(e.target.value==='lab-review'?'lab-review':'lab-readonly')}>
              <option value="lab-readonly">{pt?'Somente leitura':'Read only'}</option>
              <option value="lab-review">{pt?'Revisão humana':'Human review'}</option>
            </select></label>
            <p>{pt?'Custo monetário indisponível no laboratório.':'Monetary cost unavailable in the lab.'}</p>
            {canEdit&&<button className="secondary" type="button" onClick={()=>void act(check)}>{pt?'Prévia sintética':'Synthetic preview'}</button>}
          </fieldset>
        </form>
        {preview&&<pre>{preview}</pre>}
        {preview&&<div><h3>{pt?'Alterações':'Changes'}</h3><pre>{diff.join('\n')||'—'}</pre>
        {canPublish&&selected&&!dirty&&<button disabled={busy} onClick={()=>confirm?void act(publish):setConfirm(true)}>
          {confirm?(pt?'Confirmar publicação':'Confirm publication'):(pt?'Publicar revisão':'Publish revision')}</button>}
        {dirty&&<p>{pt?'Salve o rascunho antes de publicar.':'Save the draft before publishing.'}</p>}</div>}
      </article>}
      {selected&&<article><h2>{pt?'Histórico de versões':'Version history'}</h2>
        {!versions.length&&<p>{pt?'Nenhuma publicação.':'No publications.'}</p>}
        {versions.map(v=><details key={v.id}><summary>r{v.content.settings.expected_revision} · {v.digest.slice(0,10)}
          {v.active&&(pt?' · Ativa':' · Active')}{v.disabled&&(pt?' · Desativada':' · Disabled')}</summary>
          <pre>{JSON.stringify(v.content,null,2)}</pre>
          {v.runs.map(r=><p key={r}><a href={'/runs#'+r}>{r}</a></p>)}
          {canPublish&&!v.active&&!v.disabled&&<button disabled={busy} onClick={()=>void act(()=>activate(v.id))}>{pt?'Usar esta revisão':'Use revision'}</button>}
        </details>)}
      </article>}
    </div>
  </div>
}
