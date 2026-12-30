import createClient from 'openapi-fetch'
import type { paths } from './schema'

export const client = createClient<paths>({baseUrl: location.origin})

client.use({
  async onRequest({request}) {
    if (request.method !== 'GET') {
      const proof = await fetch('/api/v1/csrf', {signal: AbortSignal.timeout(8000)})
      if (!proof.ok) throw Error('session')
      request.headers.set('X-CSRF-Token', (await proof.json()).token)
    }
    return request
  },
})

export async function readVersion(timeout = 6000) {
  const {data, response} = await client.GET('/version', {
    signal: AbortSignal.timeout(timeout),
  })
  if (!response.ok || !data?.version) throw Error('unavailable')
  return data.version
}
