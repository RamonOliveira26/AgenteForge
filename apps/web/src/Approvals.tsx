import {useEffect,useRef,useState} from 'react'
import {client} from './client'
import {result,failure,type Schema} from './studio'
import type {ViewProps} from './Organizations'

export function Approvals({locale,access}:ViewProps){
  const pt=locale==='pt-BR'
  const [rows,store]=useState<Schema['Review'][]>()
  const [error,fail]=useState('')
  const [notice,say]=useState('')
  const [revision,refresh]=useState(0)
  useEffect(()=>{
    let timer=0
    const abort=new AbortController()
    async function load(){
      try{
        const items=await result(client.GET('/api/v1/approvals',{signal:abort.signal}))
        if(!abort.signal.aborted){store(items);fail('')}
      }catch(e){
        if(!abort.signal.aborted){store([]);fail(failure(e,pt))}
      }
      if(!abort.signal.aborted)timer=window.setTimeout(load,3000)
    }
    void load()
    return ()=>{clearTimeout(timer);abort.abort()}
  },[pt,revision])
  return <>
    {error&&<p role="alert">{error}</p>}
    {notice&&<p role="status">{notice}</p>}
    {!rows?<p role="status">{pt?'Carregando…':'Loading…'}</p>:!rows.length&&!error?
      <p className="empty">{pt?'Nenhuma decisão pendente.':'No pending decisions.'}</p>:null}
    {rows?.map(row=><Proposal key={row.id} row={row} locale={locale} access={access}
      done={message=>{say(message);refresh(n=>n+1)}}/>)}
  </>
}

function Proposal({row,locale,access,done}:ViewProps&{row:Schema['Review'];done:(message:string)=>void}){
  const [reason,set]=useState('')
  const [busy,lock]=useState(false)
  const [error,fail]=useState('')
  const pending=useRef(false)
  const pt=locale==='pt-BR'
  const own=access.user_id===row.requester
  const remaining=Math.ceil((Date.parse(row.expires_at)-Date.parse(row.server_time))/1000)
  const can=access.permissions.includes('approve')&&!own&&remaining>0
  async function choose(verdict:'approved'|'denied'){
    if(!can||pending.current)return
    pending.current=true;lock(true);fail('')
    try{
      await result(client.POST('/api/v1/approvals/{request_id}/decisions',{
        params:{path:{request_id:row.id},header:{'idempotency-key':crypto.randomUUID()}},
        body:{verdict,reason:reason.trim(),expected_version:row.version,digest:row.digest}
      }))
      done(pt?'Decisão registrada.':'Decision recorded.')
    }catch(err){
      if(err instanceof Error&&['409','410','403'].includes(err.message))done(pt?'A solicitação mudou ou expirou.':'Request changed or expired.')
      else{fail(failure(err,pt));lock(false);pending.current=false}
    }
  }
  return <article data-review={row.run_id}>
    <h2>{row.args.incident_id} · {pt?'Ticket de reprocessamento':'Reprocessing ticket'}</h2>
    <p>{pt?'Revisar as evidências antes de criar um ticket simulado.':row.justification}</p>
    <p>{pt?'Risco moderado':'Moderate risk'} · {pt?'Solicitante':'Requester'} {row.requester}</p>
    <p>{pt?'Fontes':'Sources'} · {row.citations.join(' · ')||'—'}</p>
    <p>{pt?'Prazo':'Deadline'} · {new Date(row.expires_at).toLocaleString(locale)} · {Math.max(remaining,0)} s</p>
    <p>{row.unchanged?(pt?'Parâmetros preservados':'Parameters unchanged'):(pt?'Parâmetros alterados':'Parameters changed')}</p>
    <details><summary>{pt?'Conferir parâmetros':'Review arguments'}</summary>
      <pre>{JSON.stringify(row.args,null,2)}</pre><code>{row.digest}</code>
    </details>
    <a href={'/runs#'+row.run_id}>{pt?'Abrir execução':'Open run'}</a>
    {own&&<p>{pt?'Outra pessoa precisa decidir.':'A different reviewer must decide.'}</p>}
    {error&&<p role="alert">{error}</p>}
    {can&&<>
      <label style={{display:'block'}}>{pt?'Motivo':'Reason'}<textarea maxLength={300} disabled={busy} value={reason}
        onChange={e=>set(e.target.value.replace(/[\r\n]+/g,' '))}/></label>
      <div className="controls">
        <button disabled={busy||reason.trim().length<3||!row.unchanged||!row.citations.length} onClick={()=>void choose('approved')}>{pt?'Aprovar':'Approve'}</button>
        <button className="secondary" disabled={busy||reason.trim().length<3} onClick={()=>void choose('denied')}>{pt?'Negar':'Deny'}</button>
      </div>
    </>}
  </article>
}
