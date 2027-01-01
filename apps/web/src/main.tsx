import { useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { client, readVersion } from './client'
import './style.css'
import { Workspace } from './Organizations'
import './workspace.css'

const labels = {
  'pt-BR': {
    title: 'Estado do sistema', env: 'Console de operações', api: 'API de operações',
    ok: 'Conectada', wait: 'Conectando…', error: 'Não foi possível acessar a API.',
    retry: 'Tentar novamente', refresh: 'Verificar agora', version: 'Versão', locale: 'Idioma',
  },
  en: {
    title: 'System status', env: 'Operations console', api: 'Operations API',
    ok: 'Connected', wait: 'Connecting…', error: 'Could not reach the API.',
    retry: 'Try again', refresh: 'Check now', version: 'Version', locale: 'Language',
  }
}

function App() {
  const [locale, setLocale] = useState<'pt-BR' | 'en'>(localStorage.language === 'en' ? 'en' : 'pt-BR')
  const [access, setAccess] = useState<'pending'|'signed'|'guest'|'failure'>('pending')
  useEffect(() => {
    client.GET('/api/v1/auth/me', {signal:AbortSignal.timeout(12000)}).then(({data,response}) => {
      if (response.ok && data) setAccess(data.authenticated ? 'signed' : 'guest')
      else setAccess('failure')
    }).catch(() => setAccess('failure'))
  }, [])
  async function logout() {
    const {response} = await client.POST('/api/v1/auth/logout', {})
    if (!response.ok) {setAccess('failure');return}
    const channel=new BroadcastChannel('af-session')
    channel.postMessage('reset')
    channel.close()
    location.replace('/')
  }
  const t = labels[locale]
  const [state, setState] = useState<'wait' | 'ok' | 'error'>('wait')
  const [version, setVersion] = useState('')
  const [attempt, retry] = useState(0)
  useEffect(() => {
    document.documentElement.lang = locale
    localStorage.language = locale
    document.title = t.title + ' · AgentForge'
  }, [locale, t])
  useEffect(() => {
    let active = true
    setState('wait')
    readVersion().then(value => {
      if (active) { setVersion(value); setState('ok') }
    }).catch(() => { if (active) setState('error') })
    return () => { active = false }
  }, [attempt])
  const language = <select aria-label={t.locale} value={locale}
        onChange={event => setLocale(event.target.value === 'en' ? 'en' : 'pt-BR')}>
        <option value="pt-BR">Português</option><option value="en">English</option>
      </select>
  if(access==='signed') return <Workspace locale={locale} logout={logout} version={version} language={language}/>
  return <>
    <header><div className="wrap">
      <a className="brand" href="/"><svg width="28" height="28" viewBox="0 0 28 28" fill="none" aria-hidden="true">
        <path d="M2 24 13 4h3l10 20h-6l-6-12-6 12zM11 24l3-6 3 6z" fill="currentColor"/>
      </svg>AgentForge</a>
      {language}
    </div></header>
    <main className="wrap">
      <p className="env">{t.env}</p>
      <h1>{t.title}</h1>
      <section>
        <div><h2>{t.api}</h2>
          <div role="status" className={state}><i/>{t[state]}</div>
        </div>
        {state === 'ok' && <span>{t.version} <code>{version}</code></span>}
        <button disabled={state === 'wait'} onClick={() => retry(n => n + 1)}>
          {state === 'error' ? t.retry : t.refresh}
        </button>
      </section>
      {access === 'guest' && <article><a href="/api/v1/auth/login">{locale === 'en' ? 'Sign in' : 'Entrar'}</a></article>}
      {access === 'failure' && <p role="alert">{t.error}</p>}
    </main>
  </>
}

createRoot(document.getElementById('root')!).render(<App />)
