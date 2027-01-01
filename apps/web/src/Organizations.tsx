import {useEffect, useState, type ReactNode} from 'react'
import {client} from './client'
import {Dashboard} from './Dashboard'
import {Approvals} from './Approvals'
import {Runs} from './Runs'
import {Flows} from './Flows'
import {Governance} from './Governance'
import {Campaigns} from './Campaigns'
import {Compare} from './Compare'
import {Agents} from './Agents'
import {Investigation} from './Investigation'
import type {components} from './schema'

export type Access = components['schemas']['Workspace']
export type Locale = 'pt-BR'|'en'
const tabs = [
  ['overview','Visão geral','Overview','M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z'],
  ['agents','Agentes','Agents','M5 7h14a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V9a2 2 0 0 1 2-2z M9 12v3m6-3v3 M12 7V3h3'],
  ['workflows','Fluxos','Workflows','M3 4h6v5H3z M15 15h6v5h-6z M9 6h6a3 3 0 0 1 3 3v6 M6 9v6a3 3 0 0 0 3 3h6'],
  ['runs','Execuções','Runs','M9 7l8 5-8 5z M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0'],
  ['approvals','Aprovações','Approvals','M5 4h14v17H5z M9 3h6v3H9z M8 13l3 3 5-6'],
  ['evaluations','Avaliações','Evaluations','M3 3v18h18 M7 16v-4m5 4V7m5 9V4'],
  ['admin','Administração','Administration','M3 6h8m4 0h6 M3 12h2m4 0h12 M3 18h12m4 0h2 M11 4h4v4h-4z M5 10h4v4H5z M15 16h4v4h-4z'],
] as const

export function Workspace({locale,logout,version,language}:{locale:Locale;logout:()=>void;version:string;language:ReactNode}) {
  const pt = locale==='pt-BR'
  const [access,setAccess]=useState<Access>()
  const [orgs,setOrgs]=useState<{id:string;name:string}[]>([])
  const [error,setError]=useState(false)
  const [changing,setChanging]=useState(false)
  const [route,setRoute]=useState(location.pathname.slice(1)||'overview')
  const visible=tabs.filter(([id])=>{
    if(id==='approvals') return access?.ticket_enabled
    return id!=='admin'||access?.permissions.includes('manage')||access?.permissions.includes('audit')
  })
  const selected=visible.find(item=>item[0]===route)
  const title=selected?.[pt?1:2]??(pt?'Acesso indisponível':'Unavailable')
  useEffect(()=>{document.title=title+' · AgentForge'},[title])
  useEffect(()=>{
    let active=true
    const channel=new BroadcastChannel('af-session')
    channel.onmessage=()=>location.replace('/')
    async function refresh() {
      try {
        const [rights,choices]=await Promise.all([client.GET('/api/v1/workspace'),client.GET('/api/v1/organizations')])
        if(!active) return
        if(rights.response.status===401){location.replace('/');return}
        if(!rights.data || !choices.data) throw Error()
        const current=rights.data
        setAccess(previous=>{
          if(previous && JSON.stringify(previous)!==JSON.stringify(current))location.replace('/')
          return current
        })
        setOrgs(choices.data.map(o=>({id:o.id!,name:o.name!})))
        setError(false)
      } catch { if(active){setAccess(undefined);setError(true)} }
    }
    void refresh()
    const back=()=>setRoute(location.pathname.slice(1)||'overview')
    window.addEventListener('focus',refresh)
    window.addEventListener('popstate',back)
    return ()=>{active=false;channel.close();window.removeEventListener('focus',refresh);window.removeEventListener('popstate',back)}
  },[])
  function go(id:string) {
    history.pushState(null,'','/'+id)
    setRoute(id)
    document.getElementById('content')?.focus()
  }
  useEffect(()=>{
    function shortcut(e:KeyboardEvent) {
      if(e.altKey && !e.ctrlKey && !e.metaKey && /^[1-7]$/.test(e.key)){
        const tab=visible[Number(e.key)-1]
        if(tab){e.preventDefault();go(tab[0])}
      }
    }
    window.addEventListener('keydown',shortcut)
    return ()=>window.removeEventListener('keydown',shortcut)
  },[visible])
  async function choose(id:string){
    setChanging(true)
    try {
      const {response}=await client.POST('/api/v1/organizations/{tenant_id}/select',{params:{path:{tenant_id:id}}})
      if(!response.ok) throw Error()
      const channel=new BroadcastChannel('af-session')
      channel.postMessage('reset')
      channel.close()
      location.replace('/')
    } catch {setAccess(undefined);setError(true);setChanging(false)}
  }
  return <div className="shell">
    <a className="jump" href="#content">{pt?'Ir ao conteúdo':'Skip to content'}</a>
    <aside>
      <a className="brand" href="/"><svg width="30" height="30" viewBox="0 0 28 28" fill="currentColor" aria-hidden="true">
        <path d="M1 24 12 4h4l11 20h-6L14 11 7 24zM11 24l3-6 3 6z"/>
      </svg>AgentForge</a>
      <nav aria-label={pt?'Principal':'Main'}>
        {visible.map(([id,br,en,icon],index)=><a key={id} href={'/'+id} aria-current={route===id?'page':undefined}
          aria-keyshortcuts={'Alt+'+(index+1)} onClick={e=>{
            if(!e.ctrlKey&&!e.shiftKey&&!e.metaKey){e.preventDefault();go(id)}
          }}><svg aria-hidden="true" viewBox="0 0 24 24"><path d={icon}/></svg>{pt?br:en}<kbd>Alt {index+1}</kbd></a>)}
      </nav>
      <footer>{pt?'Atalhos':'Shortcuts'} · Alt + 1–{visible.length}</footer>
    </aside>
    <div className="surface">
      <header>
        <select aria-label={pt?'Organização':'Organization'} value={access?.tenant_id??''} disabled={!access||changing}
          onChange={e=>void choose(e.target.value)}>{orgs.map(o=><option value={o.id} key={o.id}>{o.name}</option>)}</select>
        <span className="profile">{access?.profile==='lab'?(pt?'Laboratório':'Local lab'):access?.profile} · {version||'…'}</span>
        {language}
        <button type="button" onClick={logout}>{pt?'Sair':'Sign out'}</button>
      </header>
      <main id="content" tabIndex={-1}>
        <h1>{title}</h1>
        {error?<div role="alert">{pt?'Não foi possível verificar o acesso.':'Unable to check permissions.'}
          <button onClick={()=>location.reload()}>{pt?'Tentar novamente':'Retry'}</button></div>
        :!access||changing?<p role="status">{pt?'Carregando…':'Loading…'}</p>
        :!selected?<p role="alert">{pt?'Página indisponível nesta organização.':'Page unavailable in this organization.'}</p>
        :<Area key={route+access.tenant_id} route={route} access={access} locale={locale}/>}
      </main>
    </div>
  </div>
}

export type ViewProps={locale:Locale;access:Access}
function Area({route,access,locale}:ViewProps&{route:string}) {
  const pt=locale==='pt-BR'
  if(route==='workflows')return <Flows locale={locale} access={access}/>
  if(route==='approvals')return <Approvals locale={locale} access={access}/>
  if(route==='admin')return <Governance locale={locale} access={access}/>
  if(route==='evaluations')return <><Compare locale={locale} access={access}/><Campaigns locale={locale} access={access}/></>
  if(route==='agents')return <Agents access={access} locale={locale}/>
  if(route==='overview')return <><Dashboard locale={locale} access={access}/><Investigation locale={locale} execute={access.permissions.includes('execute')}/></>
  if(route==='runs')return <Runs locale={locale} access={access}/>
  return <div className="empty">{pt?'Nenhum item para exibir nesta seção.':'No items to show in this section.'}</div>
}
