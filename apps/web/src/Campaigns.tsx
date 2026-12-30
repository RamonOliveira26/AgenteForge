import './campaigns.css'
import {useEffect,useState} from 'react'
import {client} from './client'
import {result,failure,type Schema} from './studio'
import type {ViewProps} from './Organizations'

export function Campaigns({locale,access}:ViewProps){
  const pt=locale==='pt-BR'
  const [rows,setRows]=useState<Schema['CampaignReview'][]>([])
  const [error,fail]=useState('')
  const [selected,choose]=useState('')
  const [verdict,show]=useState('')
  const [busy,wait]=useState(false)
  const [nonce,reload]=useState(0)
  useEffect(()=>{
    let active=true
    result(client.GET('/api/v1/campaigns')).then(data=>{if(active)setRows(data)})
      .catch(e=>{if(active)fail(failure(e,pt))})
    return ()=>{active=false}
  },[nonce,pt])
  async function process(identifier:string,baseline?:string){
    wait(true);fail('');show('')
    try{
      if(baseline){
        const data=await result(client.GET('/api/v1/campaigns/{identifier}/compare',{params:{path:{identifier},query:{baseline}}}))
        const labels:Record<string,string>=pt
          ?{incomplete:'Comparação incompleta',regression:'Regressão detectada',tie:'Empate',improved:'Melhora detectada'}
          :{incomplete:'Incomplete comparison',regression:'Regression detected',tie:'Tie',improved:'Improvement detected'}
        show(labels[data.verdict??'']??'')
      }else{
        const res=await client.POST('/api/v1/campaigns/{identifier}/publish',{params:{path:{identifier}}})
        if(!res.response.ok)throw Error(String(res.response.status))
        reload(n=>n+1)
      }
    }catch(e){fail(failure(e,pt))}finally{wait(false)}
  }
  const rate=(n:number|null)=>n==null?'—':n.toLocaleString(locale,{style:'percent',maximumFractionDigits:1})
  return <section className="campaigns" aria-labelledby="campaign-title">
    <h2 id="campaign-title">{pt?'Campanhas de avaliação':'Evaluation campaigns'}</h2>
    {error&&<p role="alert">{error}</p>}
    {!rows.length&&!error&&<p>{pt?'Nenhuma campanha disponível.':'No campaigns available.'}</p>}
    {rows.map(({campaign:c,eligible,published})=>{
      const peers=rows.filter(({campaign:v})=>v.evidence!==c.evidence&&v.dataset===c.dataset&&v.version===c.version&&v.mode===c.mode&&v.model===c.model&&v.digest===c.digest)
      return <article key={c.evidence}>
        <h3>{c.model} · {c.version}</h3>
        <p>{c.mode==='local'?(pt?'Modelo local':'Local model'):(pt?'Simulação':'Simulation')} · {new Date(c.updated).toLocaleString(locale)} · {c.revision.slice(0,12)}</p>
        <p>{pt?'Conjunto':'Dataset'} · {c.dataset.slice(0,12)} · {pt?'Evidência':'Evidence'} · {c.evidence.slice(0,12)}</p>
        <p>{published?(pt?'Publicada':'Published'):!c.completed?(pt?'Incompleta':'Incomplete'):eligible?(pt?'Apta para publicação':'Eligible for publication'):(pt?'Publicação bloqueada':'Publication blocked')}</p>
        <div className="split">{c.arms.map(a=><div key={a.strategy}>
          <h4>{a.strategy==='single'?(pt?'Agente único':'Single agent'):(pt?'Equipe':'Team')} · {a.count}</h4>
          <dl>
            <dt>{pt?'Acerto de causa':'Cause accuracy'}</dt><dd>{rate(a.accuracy)}</dd>
            <dt>{pt?'Precisão das citações':'Citation precision'}</dt><dd>{rate(a.precision)}</dd>
            <dt>{pt?'Cobertura de fontes':'Source coverage'}</dt><dd>{rate(a.coverage)}</dd>
            <dt>{pt?'Abstenção':'Abstention'}</dt><dd>{rate(a.abstention)}</dd>
            <dt>p50 / p95</dt><dd>{a.p50_s?.toFixed(3)??'—'} / {a.p95_s?.toFixed(3)??'—'} s</dd>
            <dt>{pt?'Custo por resolução':'Cost per resolution'}</dt><dd>{a.cost_per_resolution==null?'—':a.currency+' '+a.cost_per_resolution}</dd>
            <dt>Tokens</dt><dd>{a.tokens??'—'}</dd>
            <dt>{pt?'Violações · inválidas · tempo esgotado · ausentes':'Violations · invalid · timeouts · missing'}</dt>
            <dd>{a.violations} · {a.invalid} · {a.timeouts} · {a.missing}</dd>
          </dl>
        </div>)}</div>
        {access.permissions.includes('audit')&&<div className="controls">
          {['md','json','csv'].map(ext=><a key={ext} href={'/api/v1/campaigns/'+c.evidence+'/export?format='+ext}>{ext.toUpperCase()} · {c.evidence.slice(0,8)}</a>)}
        </div>}
        {eligible&&!published&&access.permissions.includes('publish')&&<button disabled={busy} onClick={()=>void process(c.evidence)}>{pt?'Publicar resultado':'Publish result'}</button>}
        {peers.map(({campaign:v})=><button disabled={busy} key={v.evidence} onClick={()=>{choose(c.evidence);void process(c.evidence,v.evidence)}}>
          {pt?'Comparar com ':'Compare with '}{v.revision.slice(0,12)}
        </button>)}
        {selected===c.evidence&&verdict&&<p role="status">{verdict}</p>}
      </article>
    })}
  </section>
}
