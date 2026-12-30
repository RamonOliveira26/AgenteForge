import {useEffect,useState} from 'react'
import {client} from './client'
import {result,failure,type Schema} from './studio'
import type {ViewProps} from './Organizations'

export function Compare({locale}:ViewProps){
  const pt=locale==='pt-BR'
  const [runs,list]=useState<Schema['Run'][]>([])
  const [left,first]=useState('')
  const [right,second]=useState('')
  const [pair,compare]=useState<Schema['Comparison']>()
  const [error,fail]=useState('')
  const [ready,done]=useState(false)
  useEffect(()=>{
    const end=new Date()
    const start=new Date(end.getTime()-30*86400000)
    result(client.GET('/api/v1/runs',{params:{query:{view:'finished',start:start.toISOString(),end:end.toISOString(),limit:100}}}))
      .then(({items})=>{list(items.filter(r=>r.state==='succeeded'));done(true)})
      .catch(e=>fail(failure(e,pt)))
  },[pt])
  const incident=runs.find(r=>r.id===left)?.incident_id
  const options=(rows:Schema['Run'][])=>rows.map(r=><option key={r.id} value={r.id}>
    {r.incident_id} · {r.strategy} · {new Date(r.created_at).toLocaleString(locale)} · {r.id.slice(0,8)}
  </option>)
  useEffect(()=>{
    const abort=new AbortController()
    compare(undefined)
    if(!left||!right)return
    fail('')
    result(client.GET('/api/v1/compare',{params:{query:{left,right}},signal:abort.signal}))
      .then(data=>{if(!abort.signal.aborted)compare(data)})
      .catch(e=>{if(!abort.signal.aborted)fail(failure(e,pt))})
    return ()=>abort.abort()
  },[left,right,pt])
  const ms=(n?:number|null)=>n==null?'—':Math.round(n)+' ms'
  return <>
    <article>
      <h2>{pt?'Comparar execuções':'Compare runs'}</h2>
      <p>{pt?'Até 100 execuções recentes nos últimos 30 dias. Escolha duas do mesmo incidente.':'Up to 100 recent runs in 30 days. Choose two from one incident.'}</p>
      {error&&<p role="alert">{error}</p>}
      {!ready&&!error&&<p role="status">{pt?'Carregando…':'Loading…'}</p>}
      {ready&&runs.length<2&&<p>{pt?'Execute duas investigações para comparar.':'Run two investigations to compare.'}</p>}
      <div className="controls">
        <select aria-label={pt?'Referência':'Reference'} value={left} onChange={e=>{first(e.target.value);second('')}}>
          <option value="">—</option>{options(runs)}
        </select>
        <select aria-label={pt?'Comparação':'Comparison'} disabled={!left} value={right} onChange={e=>second(e.target.value)}>
          <option value="">—</option>{options(runs.filter(r=>r.id!==left&&r.incident_id===incident))}
        </select>
      </div>
    </article>
    {pair&&<>
      <div className="split">{[pair.left,pair.right].map(row=><article key={row.id}>
        <h2>{row.incident_id} · {row.strategy==='single'?(pt?'Agente único':'Single agent'):(pt?'Equipe':'Team')}</h2>
        <a href={'/runs#'+row.id}>{pt?'Ver execução':'View run'}</a>
        <dl>
          <dt>{pt?'Resultado':'Result'}</dt><dd>{row.finding}</dd>
          <dt>{pt?'Fontes':'Sources'}</dt><dd>{row.citations.join(' · ')||'—'}</dd>
          <dt>{pt?'Primeira resposta':'First response'}</dt><dd>{ms(row.first_ms)}</dd>
          <dt>{pt?'Duração sem espera humana':'Duration without review wait'}</dt><dd>{ms(row.duration_ms)}</dd>
          <dt>{pt?'Custo':'Cost'}</dt><dd>{row.amount===null?'—':row.currency+' '+row.amount}</dd>
          <dt>{pt?'Modelo':'Model'}</dt><dd>{row.model||'—'}</dd>
          <dt>{pt?'Agente':'Agent'}</dt><dd>{row.agent_version}</dd>
          <dt>{pt?'Fluxo':'Workflow'}</dt><dd>{row.workflow_version_id}</dd>
        </dl>
      </article>)}</div>
      <article>
        <p>{pair.cost_difference===null?(pt?'Custos indisponíveis ou incompatíveis.':'Costs unavailable or incompatible.'):
          (pt?'Diferença de custo ':'Cost difference ')+pair.cost_difference+' '+pair.left.currency}</p>
        <a href={'/api/v1/compare/export?'+new URLSearchParams({left,right,locale})}>{pt?'Exportar comparação':'Export comparison'}</a>
      </article>
    </>}
  </>
}
