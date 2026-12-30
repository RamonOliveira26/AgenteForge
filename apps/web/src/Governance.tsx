import {useEffect,useState} from 'react'
import {client} from './client'
import {result,failure,type Schema} from './studio'
import type {ViewProps} from './Organizations'

type Roster=Schema['Roster']
const roles:Roster['roles']=['Admin','Operator','Builder','Approver','Auditor','Viewer']
export function Governance({locale,access}:ViewProps){
  const pt=locale==='pt-BR'
  const manage=access.permissions.includes('manage')
  const [profile,load]=useState<Schema['Profile']>()
  const [people,roster]=useState<Roster[]>([])
  const [limit,edit]=useState(0)
  const [log,records]=useState<Schema['Redacted'][]>([])
  const [search,filter]=useState('')
  const [revision,again]=useState(0)
  const [error,fail]=useState('')
  const [notice,say]=useState('')
  const [busy,wait]=useState(false)
  useEffect(()=>{
    let alive=true
    async function read(){
      const health=await result(client.GET('/api/v1/admin/profile'))
      const users=manage?await result(client.GET('/api/v1/admin/roster')):[]
      const changes:Schema['Redacted'][]=[]
      let cursor:string|undefined
      do{
        const page:Schema['Export']=await result(client.GET('/api/v1/audit/export',{params:{query:{limit:100,...(cursor?{cursor}:{})}}}))
        changes.push(...page.items)
        cursor=page.next_cursor??undefined
      }while(cursor&&alive)
      if(alive){load(health);edit(health.token_limit);roster(users);records(changes.reverse())}
    }
    read().catch(e=>{if(alive)fail(failure(e,pt))})
    return ()=>{alive=false}
  },[revision,pt,manage])
  async function save(user?:Roster){
    if(!profile||busy)return
    wait(true);fail('');say('')
    try{
      if(user){
        const {response}=await client.PUT('/api/v1/members/{user_id}',{
          params:{path:{user_id:user.user_id}},body:{roles:user.roles,active:user.status==='active'}})
        if(!response.ok)throw Error(String(response.status))
      }else{
        await result(client.PUT('/api/v1/admin/limit',{body:{token_limit:limit,expected:profile.token_limit}}))
      }
      say(pt?'Alteração registrada.':'Change recorded.');again(n=>n+1)
    }catch(e){fail(failure(e,pt))}finally{wait(false)}
  }
  function patch(current:Roster,alter:Partial<Roster>){
    roster(rows=>rows.map(r=>r===current?{...r,...alter}:r))
  }
  const matches=log.filter(row=>row.action.toLowerCase().includes(search.toLowerCase()))
  return <>
    {error&&<p role="alert">{error}</p>}
    {notice&&<p role="status">{notice}</p>}
    {!profile&&!error&&<p role="status">{pt?'Carregando…':'Loading…'}</p>}
    {profile&&<div className="split">
      <article>
        <h2>{pt?'Saúde e modelo':'Health and model'}</h2>
        <p>{profile.healthy?(pt?'Serviços prontos':'Services ready'):(pt?'Serviço indisponível':'Service unavailable')}</p>
        <p>{profile.provider} · {profile.model}</p>
        <p>{pt?'Escopos':'Scopes'} · {profile.scopes.join(' · ')||'—'}</p>
        <h3>{pt?'Referências configuradas':'Configured references'}</h3>
        {Object.entries(profile.configured).map(([name,available])=><p key={name}>{name} · {available?'OK':'—'}</p>)}
      </article>
      <article>
        <h2>{pt?'Orçamento diário':'Daily budget'}</h2>
        <p>{profile.estimated_tokens+profile.measured_tokens} / {profile.token_limit} tokens · UTC</p>
        <p>{profile.estimated_tokens} {pt?'estimados':'estimated'} · {profile.measured_tokens} {pt?'medidos':'measured'}</p>
        <p>{profile.amount==null?(pt?'Custo monetário indisponível.':'Monetary cost unavailable.'):
          (pt?'Custo estimado ':'Estimated cost ')+profile.currency+' '+profile.amount}</p>
        {access.permissions.includes('budget')&&<>
          <label>{pt?'Limite de tokens':'Token limit'}<input type="number" min={1} max={1000000000} value={limit} onChange={e=>edit(+e.target.value)}/></label>
          <button disabled={busy||!Number.isInteger(limit)||limit<1||limit===profile.token_limit} onClick={()=>void save()}>{pt?'Salvar limite':'Save limit'}</button>
        </>}
      </article>
    </div>}
    {manage&&<article>
      <h2>{pt?'Membros e papéis':'Members and roles'}</h2>
      {people.map(r=><fieldset key={r.user_id} disabled={busy||r.user_id===access.user_id}>
        <legend>{r.user_id}</legend>
        <div className="controls">{roles.map(role=><label key={role} className="choice">
          <input type="checkbox" checked={r.roles.includes(role)} onChange={e=>patch(r,{roles:e.target.checked?[...r.roles,role]:r.roles.filter(v=>v!==role)})}/>{role}
        </label>)}</div>
        <label className="choice"><input type="checkbox" checked={r.status==='active'} onChange={e=>patch(r,{status:e.target.checked?'active':'disabled'})}/>{pt?'Ativo':'Active'}</label>
        {r.user_id!==access.user_id&&<button disabled={!r.roles.length} onClick={()=>void save(r)}>{pt?'Aplicar papéis':'Apply roles'}</button>}
      </fieldset>)}
    </article>}
    <article>
      <h2>{pt?'Auditoria':'Audit log'}</h2>
      <div className="controls">
        <input type="search" aria-label={pt?'Filtrar ações':'Filter actions'} placeholder={pt?'Filtrar ações':'Filter actions'} value={search} onChange={e=>filter(e.target.value)}/>
        <a download="audit.json" href={'data:application/json;charset=utf-8,'+encodeURIComponent(JSON.stringify(matches))}>{pt?'Exportar eventos filtrados':'Export filtered events'}</a>
      </div>
      {!matches.length&&<p>{pt?'Nenhum evento.':'No events.'}</p>}
      {matches.map((item,i)=><div className="run-link" key={i}>
        <strong>{item.action}</strong><span>{item.result}</span><time>{new Date(item.occurred_at).toLocaleString(locale)}</time>
      </div>)}
    </article>
  </>
}
