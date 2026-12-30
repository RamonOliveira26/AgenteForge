import { useEffect, useState } from 'react'
import { client } from './client'
import type { components } from './schema'

type Lab = components['schemas']['Lab']
type Report = components['schemas']['Grounded']

const words = {
  'pt-BR': {
    heading:'Investigação de incidente', mode:'Simulação local', start:'Investigar',
    case:'Incidente', pending:'Acompanhando execução…', error:'Não foi possível carregar o caso.',
    sources:'Fontes', schema_mismatch:'Mudança de esquema causou rejeições e aumento da fila.',
    insufficient_evidence:'Evidência insuficiente para determinar a causa.',
    transient_destination:'O destino ficou temporariamente indisponível.',
  },
  en: {
    heading:'Incident investigation', mode:'Local simulation', start:'Investigate',
    case:'Incident', pending:'Following run…', error:'Could not load the case.',
    sources:'Sources', schema_mismatch:'Schema change caused rejections and queue growth.',
    insufficient_evidence:'Insufficient evidence to determine a cause.',
    transient_destination:'The destination was temporarily unavailable.',
  }
}

export function Investigation({locale,execute}:{locale: keyof typeof words;execute:boolean}) {
  const t = words[locale]
  const [empty, setEmpty] = useState(false)
  const [lab, setLab] = useState<Lab>()
  const [selected, select] = useState('')
  const [run, setRun] = useState(/^#[\da-f-]{36}$/i.test(location.hash)?location.hash.slice(1):'')
  const [report, setReport] = useState<Report>()
  const [error, fail] = useState(false)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    client.GET('/api/v1/lab', {signal:AbortSignal.timeout(12000)}).then(({data}) => {
      if (!data) { setEmpty(true); return }
      setLab(data)
      select(prev => prev || data.incidents[0]?.incident_id || '')
    }).catch(() => fail(true))
  }, [])

  useEffect(() => {
    if (!run) return
    const abort = new AbortController()
    let timer = 0
    setBusy(true)
    async function refresh() {
      const params = {path:{run_id:run}}
      const signal = AbortSignal.any([abort.signal, AbortSignal.timeout(12000)])
      try {
        const {data} = await client.GET('/api/v1/runs/{run_id}', {params, signal})
        if (!data || ['failed','expired','cancelled'].includes(data.state)) throw Error()
        select(data.incident_id)
        if (data.state === 'succeeded') {
          const result = await client.GET('/api/v1/runs/{run_id}/report', {params, signal})
          if (!result.data) throw Error()
          setReport(result.data)
          setBusy(false)
        } else timer = window.setTimeout(refresh, 1300)
      } catch {
        if (!abort.signal.aborted) { fail(true); setBusy(false) }
      }
    }
    void refresh()
    return () => { abort.abort(); clearTimeout(timer) }
  }, [run])

  async function start() {
    if (!lab || busy) return
    setBusy(true)
    setReport(undefined)
    fail(false)
    try {
      const {data} = await client.POST('/api/v1/runs', {
        params:{header:{'idempotency-key':crypto.randomUUID()}},
        body:{incident_id:selected, request_ticket:false, strategy:'single', workflow_version_id:lab.workflow_version_id},
        signal:AbortSignal.timeout(12000),
      })
      if (!data) throw Error()
      history.replaceState(null, '', '#' + data.id)
      setRun(data.id)
    } catch { fail(true); setBusy(false) }
  }

  if (empty) return <p>{locale === 'en' ? 'No cases available.' : 'Nenhum caso disponível.'}</p>
  if (!lab) return error ? <p role="alert">{t.error}</p> : null
  return <article>
    <p className="env">{report?.mode === 'local' ? (locale === 'en' ? 'Local inference' : 'Inferência local') : t.mode}</p>
    <h2>{t.heading}</h2>
    <div className="controls">
      <select disabled={busy} aria-label={t.case} value={selected} onChange={e => {
        select(e.target.value)
        setReport(undefined)
        setRun('')
        history.replaceState(null, '', location.pathname+location.search)
      }}>
        {lab.incidents.map(item => <option key={item.incident_id} value={item.incident_id}>
          {item.incident_id} · {item.title}
        </option>)}
      </select>
      {execute && <button disabled={busy || !selected} onClick={start}>{t.start}</button>}
    </div>
    <div aria-live="polite">
      {busy && <p>{t.pending}</p>}
      {error && <p className="error">{t.error}</p>}
      {report && <>
        <h3>{t[report.finding]}</h3>
        <p>{locale === 'pt-BR' ? 'Confiança' : 'Confidence'} · {locale === 'en' ? report.confidence :
          ({unknown:'indeterminada', supported:'com evidências', tentative:'provisória'})[report.confidence]}</p>
        {report.mode === 'simulation' && locale === 'pt-BR' ? <p>{({
          insufficient_evidence:'As fontes disponíveis não sustentam uma causa. Reúna dados de implantação, erros e fila.',
          schema_mismatch:'A análise se limita aos dados fornecidos. Confira a compatibilidade do consumidor antes de propor o reprocessamento.',
          transient_destination:'A recuperação é visível apenas nesta amostra. Confira a saúde do destino e as pendências.'
        })[report.finding]}</p> : <><p>{report.limitations}</p><p>{report.next_action}</p></>}
        {!!report.citations.length && <p>{t.sources} · {report.citations.join(' · ')}</p>}
      </>}
    </div>
  </article>
}
