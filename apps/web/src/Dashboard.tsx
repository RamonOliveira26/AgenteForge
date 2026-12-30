import {useEffect,useState} from 'react'
import {client} from './client'
import type {components} from './schema'
import type {ViewProps} from './Organizations'

type Summary=components['schemas']['Summary']
type Run=components['schemas']['Run']
type Filter='all'|'finished'|'queue'|'waiting'|'tokens'|'spend'

function span(hours:number, end = new Date().toISOString()){
  return {start:new Date(Date.parse(end)-hours*3600000).toISOString(),end}
}
function shownDate(iso:string,locale:string){
  if(!Number.isFinite(Date.parse(iso)))return '—'
  return new Intl.DateTimeFormat(locale,{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'}).format(new Date(iso))
}

export function Dashboard({access,locale}:ViewProps) {
  const pt=locale==='pt-BR'
  const [hours,setHours]=useState(24)
  const [period,update]=useState(()=>span(24))
  const [summary,done]=useState<Summary>()
  const [failed,fail]=useState(false)
  useEffect(()=>{
    const abort=new AbortController()
    fail(false)
    done(undefined)
    client.GET('/api/v1/overview',{params:{query:period},signal:AbortSignal.any([abort.signal,AbortSignal.timeout(15000)])})
      .then(({data})=>{
        if(abort.signal.aborted)return
        if(!data||data.tenant_id!==access.tenant_id)throw Error()
        done(data)
      }).catch(()=>{if(!abort.signal.aborted)fail(true)})
    return ()=>abort.abort()
  },[access.tenant_id,period])
  const fmt=new Intl.NumberFormat(locale,{maximumFractionDigits:1})
  function link(view:Filter,label:string,value:string,detail:string){
    return <a className="indicator" href={'/runs?'+new URLSearchParams({...period,view})}>
      <span>{label}<svg width="16" viewBox="0 0 20 20" aria-hidden="true"><path d="M4 16 16 4 M5 4h11v11" fill="none" stroke="currentColor" strokeWidth="1.6"/></svg></span>
      <strong>{value}</strong><small>{detail}</small>
    </a>
  }
  const missing=pt?'Sem dados':'No data'
  const unknown=pt?'Desconhecido':'Unknown'
  const s=summary
  return <div>
    <div className="period">
      <div>
        <strong>{pt?'Atividade':'Activity'}</strong>
        <small>{shownDate(period.start,locale)} – {shownDate(period.end,locale)} · {Intl.DateTimeFormat().resolvedOptions().timeZone}</small>
      </div>
      <select aria-label={pt?'Intervalo':'Time range'} value={hours} onChange={e=>{setHours(+e.target.value);update(span(+e.target.value))}}>
        {[1,24,168,720].map(h=><option key={h} value={h}>{pt?'Últimas':'Last'} {h} h</option>)}
      </select>
      <button onClick={()=>update(span(hours))}>{pt?'Atualizar':'Refresh'}</button>
    </div>
    {failed?<p role="alert">{pt?'Métricas indisponíveis. Tente atualizar.':'Metrics unavailable. Try refreshing.'}</p>:!s?
      <p role="status">{pt?'Atualizando…':'Updating…'}</p>:<>
      <div className="metrics">
        {link('finished',pt?'Sucesso':'Success',s.finished?fmt.format(s.succeeded*100/s.finished)+'%':missing,
          s.succeeded+' / '+s.finished+(pt?' concluídas':' completed'))}
        {link('finished',pt?'Duração p95':'Duration p95',s.p95_ms===null?missing:fmt.format(s.p95_ms/1000)+' s',
          s.measured+(pt?' medições com espera':' samples including waits'))}
        {link('queue',pt?'Na fila':'Queued',fmt.format(s.queue),pt?'Inclui novas tentativas':'Includes retries')}
        {link('waiting',pt?'Em aprovação':'Pending approval',fmt.format(s.pending),pt?'Aguardam decisão':'Waiting for review')}
        {link('tokens','Tokens',s.tokens===null?missing:fmt.format(s.tokens),s.estimated?(pt?'Inclui estimativas':'Includes estimates'):(pt?'Dados de uso':'Usage records'))}
        {link('spend',pt?'Gasto pago':'Paid spend',s.amount===null?(s.total?unknown:missing):s.amount+' '+s.currency,
          (pt?'Limite diário ':'Daily limit ')+(s.org_limit===null?unknown:s.org_limit+' '+s.currency))}
      </div>
      <div className="caption">
        <a href={'/runs?'+new URLSearchParams({...period,view:'all'})}>{s.total} {pt?'execuções no período':'runs in range'}</a>
        <small>{pt?'Atualizado em ':'Updated '}{shownDate(s.updated,locale)}</small>
      </div>
    </>}
  </div>
}

export function List({locale}:ViewProps){
  const pt=locale==='pt-BR'
  const [query]=useState(()=>{
    const url=new URLSearchParams(location.search)
    const selected=url.get('view')
    const view:Filter=selected==='finished'||selected==='queue'||selected==='waiting'||selected==='tokens'||selected==='spend'?selected:'all'
    const fallback=span(24)
    return {start:url.get('start')||fallback.start,end:url.get('end')||fallback.end,view}
  })
  const [items,setItems]=useState<Run[]>()
  const [cursor,setCursor]=useState<string>()
  const [next,setNext]=useState<string>()
  const [error,fail]=useState(false)
  useEffect(()=>{
    const abort=new AbortController()
    setNext(undefined)
    client.GET('/api/v1/runs',{params:{query:{...query,...(cursor?{cursor}:{}),limit:20}},signal:abort.signal}).then(({data})=>{
      if(!data)throw Error()
      if(!abort.signal.aborted){
        setItems(previous=>cursor?[...(previous??[]),...data.items]:data.items)
        setNext(data.next_cursor||undefined)
      }
    }).catch(()=>{if(!abort.signal.aborted)fail(true)})
    return ()=>abort.abort()
  },[query,cursor])
  const filters={all:['Todas','All'],finished:['Finalizadas','Completed'],queue:['Na fila','Queued'],
    waiting:['Em aprovação','Pending'],tokens:['Tokens','Tokens'],spend:['Gasto pago','Paid spend']}
  return <article>
    <h2>{filters[query.view][pt?0:1]}</h2>
    <small>{shownDate(query.start,locale)} – {shownDate(query.end,locale)} · {Intl.DateTimeFormat().resolvedOptions().timeZone}</small>
    {error?<p role="alert">{pt?'Filtro indisponível.':'Filter unavailable.'}</p>:!items?
      <p role="status">{pt?'Carregando…':'Loading…'}</p>:items.length?
      items.map(r=><a className="run-link" href={'/runs?'+new URLSearchParams(query)+'#'+r.id} key={r.id}>
        <strong>{r.incident_id}</strong><span>{r.strategy}</span><span>{r.state}</span>
        <time dateTime={r.created_at}>{shownDate(r.created_at,locale)}</time>
      </a>):<p>{pt?'Nenhuma execução neste período.':'No runs in this range.'}</p>}
    {next&&<button onClick={()=>setCursor(next)}>{pt?'Mostrar mais':'Show more'}</button>}
  </article>
}
