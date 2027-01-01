import {useEffect,useRef,useState} from 'react'
import {client} from './client'
import {failure,result,type Schema} from './studio'
import type {ViewProps} from './Organizations'
import {List} from './Dashboard'

const terminal=['succeeded','failed','expired','cancelled']
const translations:Record<string,[string,string]>={
  queued:['Na fila','Queued'],running:['Em execução','Running'],waiting_approval:['Aguardando aprovação','Awaiting approval'],
  succeeded:['Concluída','Completed'],failed:['Falha','Failed'],cancelled:['Cancelada','Cancelled'],
  expired:['Expirada','Expired'],retry_wait:['Nova tentativa','Retry pending'],report:['Relatório','Report']
}
export function stage(name:string,pt:boolean){return translations[name]?.[pt?0:1]??name}

export function Runs({locale,access}:ViewProps){
  const pt=locale==='pt-BR'
  const execute=access.permissions.includes('execute')
  const [plans,choices]=useState<Schema['Plan'][]>([])
  const [incidents,options]=useState<Schema['Incident'][]>([])
  const [caseId,selectCase]=useState('')
  const [plan,selectPlan]=useState('')
  const [strategy,mode]=useState<'single'|'multi'>(access.team_enabled?'multi':'single')
  const [ticket,request]=useState(false)
  const [id,inspect]=useState(/^#[\da-f-]{36}$/i.test(location.hash)?location.hash.slice(1):'')
  const [error,fail]=useState('')
  const [busy,wait]=useState(false)
  const lock=useRef(false)
  const pending=useRef<{body:string;key:string}|null>(null)
  const [refresh,reload]=useState(0)
  const [snapshot,changed]=useState('')
  useEffect(()=>{
    const hash=()=>{if(location.hash!=='#content')inspect(location.hash.slice(1))}
    window.addEventListener('hashchange',hash)
    Promise.all([client.GET('/api/v1/lab'),result(client.GET('/api/v1/plans'))]).then(([lab,available])=>{
      choices(available)
      selectPlan((available.find(p=>p.name==='triage-v1')??available[0])?.id??'')
      options(lab.data?.incidents??[]);selectCase(lab.data?.incidents[0]?.incident_id??'')
    }).catch(e=>fail(failure(e,pt)))
    return ()=>window.removeEventListener('hashchange',hash)
  },[pt])
  async function start(action:'start'|'cancel'|'replay'){
    if(!execute||lock.current)return
    lock.current=true;wait(true);fail('')
    const body={incident_id:caseId,strategy,workflow_version_id:plan,request_ticket:ticket}
    const intent=JSON.stringify({body,action,id})
    if(pending.current?.body!==intent)pending.current={body:intent,key:crypto.randomUUID()}
    const header={'idempotency-key':pending.current.key}
    const params={path:{run_id:id},header}
    try{
      const run=action==='start'?await result(client.POST('/api/v1/runs',{params:{header},body})):
        action==='cancel'?await result(client.POST('/api/v1/runs/{run_id}/cancel',{params})):
        await result(client.POST('/api/v1/runs/{run_id}/replay',{params}))
      pending.current=null
      location.hash=run.id;inspect(run.id);reload(n=>n+1)
    }catch(e){fail(failure(e,pt))}finally{lock.current=false;wait(false)}
  }
  return <>
    {error&&<p role="alert">{error}</p>}
    {execute&&plans.length>0&&<article className="studio-form">
      <h2>{pt?'Nova investigação':'New investigation'}</h2>
      <div className="controls">
        <select aria-label={pt?'Fluxo':'Workflow'} value={plan} onChange={e=>{selectPlan(e.target.value);request(false)}}>
          {plans.map(p=><option value={p.id} key={p.id}>{p.name} · r{p.revision}</option>)}
        </select>
        <select aria-label={pt?'Incidente':'Incident'} value={caseId} onChange={e=>selectCase(e.target.value)}>
          {incidents.map(c=><option key={c.incident_id}>{c.incident_id}</option>)}
        </select>
        <select aria-label={pt?'Estratégia':'Strategy'} value={strategy} onChange={e=>mode(e.target.value==='single'?'single':'multi')}>
          <option value="single">{pt?'Agente único':'Single agent'}</option>{access.team_enabled&&<option value="multi">{pt?'Equipe':'Team'}</option>}
        </select>
      </div>
      <div className="controls">
        {access.ticket_enabled&&plans.find(p=>p.id===plan)?.ticket&&<label className="choice"><input type="checkbox" checked={ticket} onChange={e=>request(e.target.checked)}/>
          {pt?'Pedir aprovação para ticket':'Request ticket approval'}</label>}
        <button disabled={busy||!caseId} onClick={()=>void start('start')}>{pt?'Iniciar investigação':'Start investigation'}</button>
      </div>
    </article>}
    {id&&<Trace key={id+refresh} id={id} access={access} locale={locale} action={start} busy={busy} changed={changed}/>}
    <List key={'list'+refresh+snapshot} locale={locale} access={access}/>
  </>
}

function Trace({locale,access,id,action,busy,changed}:ViewProps&{id:string;action:(kind:'cancel'|'replay')=>Promise<void>;busy:boolean;changed:(value:string)=>void}){
  const pt=locale==='pt-BR'
  const [events,publish]=useState<Schema['Event'][]>([])
  const [run,current]=useState<Schema['Run']>()
  const [report,display]=useState<Schema['Grounded']>()
  const [details,detailsFor]=useState<Schema['Details']>()
  const [usage,ledger]=useState<Schema['Subtotal'][]>([])
  const [error,fail]=useState(false)
  const [offline,reconnect]=useState(false)
  useEffect(()=>{
    const abort=new AbortController()
    const request={params:{path:{run_id:id}},signal:abort.signal}
    let latest=0
    let timer=0
    let stream:EventSource|undefined
    let finished=false
    async function sync(){
      if(!navigator.onLine||abort.signal.aborted)return
      const version=++latest
      try{
        const snapshot=await result(client.GET('/api/v1/runs/{run_id}',request))
        const history=await result(client.GET('/api/v1/runs/{run_id}/events',{...request,params:{...request.params,query:{limit:100}}}))
        const info=await result(client.GET('/api/v1/runs/{run_id}/details',request))
        const costs=await result(client.GET('/api/v1/runs/{run_id}/usage',request))
        const output=snapshot.state==='succeeded'?await result(client.GET('/api/v1/runs/{run_id}/report',request)):undefined
        if(latest!==version||abort.signal.aborted)return
        current(snapshot);detailsFor(info);display(output);publish(history.items);ledger(costs.items)
        changed(snapshot.id+'-'+snapshot.version)
        fail(false);reconnect(false)
        if(terminal.includes(snapshot.state)){finished=true;stream?.close()}
      }catch(e){
        if(latest!==version||abort.signal.aborted)return
        if(e instanceof Error&&['401','403','404','409','422'].includes(e.message)){
          finished=true;current(undefined);display(undefined);publish([]);fail(true);stream?.close()
        }else{
          reconnect(true);timer=window.setTimeout(sync,3000)
        }
      }
    }
    const schedule=()=>{clearTimeout(timer);timer=window.setTimeout(sync,180)}
    const disconnect=()=>{
      ++latest
      clearTimeout(timer)
      stream?.close()
      stream=undefined
      reconnect(true)
    }
    const connect=()=>{
      if(!navigator.onLine){disconnect();return}
      if(!finished&&(!stream||stream.readyState===EventSource.CLOSED)){
        const source=new EventSource('/api/v1/runs/'+encodeURIComponent(id)+'/stream')
        stream=source
        source.addEventListener('run',schedule)
        const end=()=>{source.close();if(source===stream)schedule()}
        source.addEventListener('end',end)
        source.addEventListener('closed',end)
        source.onerror=()=>{if(source===stream){reconnect(true);schedule()}}
      }
      void sync()
    }
    window.addEventListener('offline',disconnect)
    window.addEventListener('online',connect)
    window.addEventListener('focus',schedule)
    connect()
    return ()=>{
      abort.abort();clearTimeout(timer);stream?.close()
      window.removeEventListener('offline',disconnect)
      window.removeEventListener('online',connect)
      window.removeEventListener('focus',schedule)
    }
  },[id])
  if(error)return <p role="alert">{pt?'Execução indisponível.':'Run unavailable.'}</p>
  const paid=usage.filter(row=>row.amount!==null)
  return <article>
    {offline&&<p role="status">{pt?'Reconectando…':'Reconnecting…'}</p>}
    {!run||!details?<p>{pt?'Carregando…':'Loading…'}</p>:<>
      <h2>{run.incident_id} · <span role="status">{stage(run.state,pt)}</span></h2>
      <p>{pt?'Execução':'Run'} · {run.id}</p>
      {details.parent_id&&<a href={'#'+details.parent_id}>{pt?'Origem':'Parent'} · {details.parent_id}</a>}
      <p>{pt?'Fluxo':'Workflow'} · {run.workflow_version_id}</p>
      <p>{pt?'Versão do agente':'Agent version'} · {details.agent_version}</p>
      {access.permissions.includes('execute')&&<div className="controls">
        {terminal.includes(run.state)?<button disabled={busy} onClick={()=>void action('replay')}>{pt?'Reexecutar':'Replay'}</button>
        :<button className="secondary" disabled={busy} onClick={()=>void action('cancel')}>{pt?'Cancelar execução':'Cancel run'}</button>}
      </div>}
      <h3>{pt?'Linha do tempo':'Timeline'}</h3>
      <ol className="timeline">{events.map(e=><li key={e.sequence} data-event={e.sequence}>
        <time dateTime={e.occurred_at}>{new Date(e.occurred_at).toLocaleTimeString(locale)}</time> · {stage(e.kind,pt)}
      </li>)}</ol>
      <p>{pt?'Duração':'Duration'} · {details.duration_ms===null?'—':Math.round(details.duration_ms)+' ms'}</p>
      {details.legs.map(leg=><div key={leg.step+leg.model} className="run-link">
        <strong>{leg.step}</strong> {leg.model} · {leg.attempts} {pt?'tentativa(s)':'attempt(s)'} · {leg.units??'—'} tokens
      </div>)}
      <p>{pt?'Custo':'Cost'} · {paid.length?paid.map(x=>x.amount+' '+x.currency).join(' + '):(pt?'Indisponível':'Unavailable')}</p>
      {details.audit.length>0&&<p>{pt?'Auditoria':'Audit'} · {details.audit.join(' · ')}</p>}
      {details.decision&&<p>{pt?'Decisão':'Decision'} · {details.decision}</p>}
      {report&&<>
        <h3>{report.finding} · {report.confidence}</h3>
        <p>{pt?'Fontes':'Sources'} · {report.citations.join(' · ')||'—'}</p>
        <p>{report.recommendation}</p>
        <p>Ticket · {report.action}</p>
        <a href={'/api/v1/runs/'+id+'/report/export?format=md'}>{pt?'Baixar relatório':'Download report'}</a>
      </>}
    </>}
  </article>
}
