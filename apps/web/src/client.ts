import createClient from 'openapi-fetch'
import type { paths } from './schema'

export const client = createClient<paths>({baseUrl: location.origin})

export async function readVersion(timeout = 6000) {
  const {data, response} = await client.GET('/version', {
    signal: AbortSignal.timeout(timeout),
  })
  if (!response.ok || !data?.version) throw Error('unavailable')
  return data.version
}
