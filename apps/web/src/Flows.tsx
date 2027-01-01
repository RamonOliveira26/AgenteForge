import {useEffect,useState} from 'react'
import {client} from './client'
import type {ViewProps} from './Organizations'
import {failure,result,type Schema} from './studio'

type Node=Schema['Node']
type Graph=Schema['Graph']
type Workflow=Schema['Workflow']
type Version={name:string;id:string;tools:string[]}
type Tool=Node['tools'][number]
const ports={
  source:['evidence','evidence'],agent:['evidence','diagnosis'],review:['reviews','diagnosis'],join:['diagnosis','reviews']
} as const
const blank:Graph={nodes:[],edges:[],entry:'',finish:'',step_limit:32,request_ticket:false}
const toolNames:Tool[]=['logs','deployments','metrics','procedures']

export function Flows({locale,access}:ViewProps){
  const pt=locale==='pt-BR'
  const edit=access.permissions.includes('edit')
  const [versions,setVersions]=useState<Version[]>([])
  const [drafts,list]=useState<Workflow[]>([])
  const [selected,set]=useState<Workflow>()
  const [graph,update]=useState<Graph>(blank)
  const [name,rename]=useState('')
  const [kind,mode]=useState<Node['kind']>('source')
  const [nodeName,identify]=useState('')
  const [id,reference]=useState('')
  const [from,start]=useState('')
  const [to,end]=useState('')
  const [condition,when]=useState<Schema['Edge']['condition']>('always')
  const [preview,show]=useState<Schema['Simulation']>()
  const [error,fail]=useState('')
  const [message,tell]=useState('')
  const [busy,wait]=useState(false)
  useEffect(()=>{
    let valid=true
    async function load(){
      const items=await result(client.GET('/api/v1/workflows'))
      const choices=await result(client.GET('/api/v1/agents',{params:{query:{limit:100}}}))
      const options:Version[]=[]
      for(const a of choices.items){
        const history=await result(client.GET('/api/v1/agents/{agent_id}/versions',{params:{path:{agent_id:a.id}}}))
        for(const v of history.filter(v=>!v.disabled)){
          options.push({name:v.content.draft.name+' · r'+v.content.settings.expected_revision,id:v.id,tools:v.content.draft.tools??[]})
        }
      }
      if(valid){list(items);setVersions(options)}
    }
    load().catch(err=>{if(valid)fail(failure(err,pt))})
    return ()=>{valid=false}
  },[pt])
  function change(value:Graph){
    update(value);fail('');tell('');show(undefined)
  }
  function open(flow?:Workflow){
    set(flow);rename(flow?.name??'');change(flow?.graph??blank)
    identify('');reference('');start('');end('')
  }
  function add(){
    const version=versions.find(v=>v.id===id)
    const needs=kind==='agent'||kind==='review'
    if(!/^[a-z][a-z0-9_]{0,39}$/.test(nodeName)||graph.nodes.some(n=>n.name===nodeName)||(needs&&!version)){
      fail((pt?'Verifique nome e versão do nó ':'Check node name and revision ')+nodeName)
      return
    }
    const [inputs,outputs]=ports[kind]
    const node:Node={name:nodeName,kind,inputs,outputs,max_iterations:1,version:needs?id:null,
      tools:needs?toolNames.filter(t=>version?.tools.includes(t)):[]}
    change({...graph,nodes:[...graph.nodes,node],entry:graph.entry||nodeName,finish:nodeName})
    identify('');reference('')
  }
  function remove(node:Node){
    const nodes=graph.nodes.filter(n=>n!==node)
    change({...graph,nodes,edges:graph.edges.filter(e=>e.source!==node.name&&e.target!==node.name),
      entry:node.name===graph.entry?nodes[0]?.name??'':graph.entry,
      finish:node.name===graph.finish?nodes.at(-1)?.name??'':graph.finish})
  }
  function link(){
    const parent=graph.nodes.find(n=>n.name===from)
    const child=graph.nodes.find(n=>n.name===to)
    if(!parent||!child||parent.outputs!==child.inputs||from===to||graph.edges.some(e=>e.source===from&&e.target===to)){
      fail((pt?'Conexão incompatível ':'Invalid edge ')+from+' → '+to)
      return
    }
    change({...graph,edges:[...graph.edges,{source:from,target:to,condition}]})
    start('');end('')
  }
  async function submit(operation:'save'|'simulate'|'publish'){
    if(busy)return
    wait(true);fail('');tell('')
    try{
      const invalid=graph.nodes.find(n=>n.kind==='join'&&graph.edges.filter(e=>e.target===n.name).length<2||
       n.name!==graph.entry&&!graph.edges.some(e=>e.target===n.name)||n.name!==graph.finish&&!graph.edges.some(e=>e.source===n.name))
      if(invalid){
        fail((pt?'Conexões incompletas no nó ':'Incomplete edges at node ')+invalid.name);return
      }
      if(operation==='simulate'){
        show(await result(client.POST('/api/v1/workflows/simulate',{body:{graph,name}})))
      }else if(operation==='save'){
        const updated=selected?await result(client.PUT('/api/v1/workflows/{workflow_id}',{
          params:{path:{workflow_id:selected.id}},body:{expected_revision:selected.revision,graph}
        })):await result(client.POST('/api/v1/workflows',{body:{graph,name}}))
        list(rows=>[updated,...rows.filter(r=>r.id!==updated.id)])
        open(updated);tell(pt?'Fluxo salvo.':'Workflow saved.')
      }else if(selected&&preview&&!dirty){
        const publication=await result(client.POST('/api/v1/workflows/{workflow_id}/versions',{
          params:{path:{workflow_id:selected.id}},body:{expected_revision:selected.revision}
        }))
        tell((pt?'Fluxo publicado · ':'Workflow published · ')+publication.digest.slice(0,12))
        show(undefined)
      }
    }catch(err){fail(failure(err,pt))}finally{wait(false)}
  }
  const dirty=JSON.stringify(graph)!==JSON.stringify(selected?.graph)
  const options=graph.nodes.map(n=><option key={n.name}>{n.name}</option>)
  return <div className="studio">
    <div className="shelf">
      {edit&&<button disabled={busy} onClick={()=>open()}>{pt?'Novo fluxo':'New workflow'}</button>}
      {drafts.map(d=><button disabled={busy} className="secondary" aria-pressed={selected?.id===d.id} key={d.id} onClick={()=>open(d)}>{d.name} · r{d.revision}</button>)}
      {!drafts.length&&<p>{pt?'Nenhum fluxo salvo.':'No saved workflows.'}</p>}
    </div>
    <article>
      <h2>{selected?.name??(pt?'Composição':'Composition')}</h2>
      <fieldset disabled={!edit||busy}>
        <legend>{pt?'Desenho do fluxo':'Workflow design'}</legend>
        <label>{pt?'Identificador':'Identifier'}<input disabled={!!selected} value={name} onChange={e=>{rename(e.target.value);show(undefined)}}/></label>
        <ol className="steps" aria-live="polite" aria-label={pt?'Nós do fluxo':'Workflow nodes'}>
          {graph.nodes.map(n=><li key={n.name}><strong>{n.name}</strong> · {n.kind}
            <p>{n.inputs} → {n.outputs} {n.version&&' · '+(versions.find(v=>v.id===n.version)?.name??n.version)}</p>
            {n.version&&<small>{n.tools.join(' · ')}</small>}
            {edit&&<button type="button" className="secondary" onClick={()=>remove(n)}>{pt?'Remover ':'Remove '}{n.name}</button>}
          </li>)}
        </ol>
        {edit&&<>
          <div className="split">
            <label>{pt?'Nome do nó':'Node name'}<input value={nodeName} onChange={e=>identify(e.target.value)}/></label>
            <label>{pt?'Tipo':'Type'}<select value={kind} onChange={e=>mode(e.target.value as Node['kind'])}>
              <option value="source">{pt?'Entrada':'Source'}</option><option value="agent">{pt?'Agente':'Agent'}</option>
              <option value="join">{pt?'Junção':'Join'}</option><option value="review">{pt?'Revisor':'Reviewer'}</option>
            </select></label>
          </div>
          {(kind==='agent'||kind==='review')&&<label>{pt?'Versão publicada':'Published version'}
            <select value={id} onChange={e=>reference(e.target.value)}>
              <option value="">—</option>{versions.map(v=><option key={v.id} value={v.id}>{v.name}</option>)}
            </select></label>}
          <button className="secondary" onClick={add}>{pt?'Adicionar nó':'Add node'}</button>
        </>}
        {graph.nodes.length>0&&<>
          <div className="split">
            <label>{pt?'Entrada do fluxo':'Entry'}<select value={graph.entry} onChange={e=>change({...graph,entry:e.target.value})}>{options}</select></label>
            <label>{pt?'Resultado do fluxo':'Finish'}<select value={graph.finish} onChange={e=>change({...graph,finish:e.target.value})}>{options}</select></label>
          </div>
          <h3>{pt?'Conexões':'Edges'}</h3>
          {graph.edges.map((e,i)=><div key={i} className="run-link">{e.source} → {e.target} · {e.condition}
            {edit&&<button className="secondary" aria-label={(pt?'Desconectar ':'Disconnect ')+e.source+' '+e.target}
              onClick={()=>change({...graph,edges:graph.edges.filter(edge=>edge!==e)})}>×</button>}</div>)}
          {edit&&<>
            <div className="split">
              <label>{pt?'Origem':'From'}<select value={from} onChange={e=>start(e.target.value)}><option value="">—</option>{options}</select></label>
              <label>{pt?'Destino':'To'}<select value={to} onChange={e=>end(e.target.value)}><option value="">—</option>{options}</select></label>
            </div>
            <label>{pt?'Condição':'Condition'}<select value={condition} onChange={e=>when(e.target.value as Schema['Edge']['condition'])}>
              <option value="always">{pt?'Sempre':'Always'}</option><option value="abstain">{pt?'Abstenção':'Abstention'}</option><option value="supported">{pt?'Com evidência':'Supported'}</option>
            </select></label>
            <button className="secondary" onClick={link}>{pt?'Conectar':'Connect'}</button>
          </>}
          {access.ticket_enabled&&<label className="choice"><input type="checkbox" checked={graph.request_ticket} onChange={e=>change({...graph,request_ticket:e.target.checked})}/>
            {pt?'Solicitar aprovação para o ticket':'Request approval for the ticket'}</label>}
        </>}
      </fieldset>
      {error&&<p role="alert">{error}</p>}
      {message&&<p role="status">{message}</p>}
      {preview&&<div role="status">{pt?'Simulação estrutural':'Structural simulation'} · {preview.steps.join(', ')}
        <p>{pt?'Permissões':'Permissions'} · {preview.permissions.join(', ')||'—'}</p></div>}
      {edit&&<div className="controls">
        <button disabled={busy||!dirty} onClick={()=>void submit('save')}>{pt?'Salvar fluxo':'Save workflow'}</button>
        <button disabled={busy} className="secondary" onClick={()=>void submit('simulate')}>{pt?'Simular':'Simulate'}</button>
        {access.permissions.includes('publish')&&preview&&!dirty&&<button disabled={busy} onClick={()=>void submit('publish')}>{pt?'Publicar fluxo':'Publish workflow'}</button>}
      </div>}
    </article>
  </div>
}
