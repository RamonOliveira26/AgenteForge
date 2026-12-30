import {useEffect, useState} from 'react'
import {client} from './client'
import {Investigation} from './Investigation'

export function Organizations({locale, logout}:{locale:'pt-BR'|'en', logout:()=>void}) {
  const [orgs, setOrgs] = useState<{id:string,name:string}[]>([])
  const [denied, deny] = useState(false)
  const pt = locale === 'pt-BR'
  useEffect(() => {
    client.GET('/api/v1/organizations').then(({data})=>{
      const items = data?.map(o=>({id:o.id!,name:o.name!})) ?? []
      setOrgs(items)
      deny(items.length === 0)
    }).catch(()=>deny(true))
    const refresh = async () => {
      const me = await client.GET('/api/v1/auth/me')
      if (!me.data?.authenticated) location.replace('/')
    }
    window.addEventListener('focus',refresh)
    return ()=>window.removeEventListener('focus',refresh)
  },[])
  async function choose(id:string) {
    const {response} = await client.POST('/api/v1/organizations/{tenant_id}/select',
      {params:{path:{tenant_id:id}}})
    if (response.ok) location.replace('/')
    else deny(true)
  }
  return <>
    <div className="controls">
      {orgs.length>0 && <select aria-label={pt?'Organização':'Organization'}
        value={orgs[0]?.id} onChange={e=>choose(e.target.value)}>
        {orgs.map(o=><option value={o.id} key={o.id}>{o.name}</option>)}
      </select>}
      <button onClick={logout}>{pt?'Sair':'Sign out'}</button>
    </div>
    {denied ? <p role="alert">{pt?'Acesso negado.':'Access denied.'}</p>
      : orgs.length>0 && <Investigation locale={locale}/>}
  </>
}
