import {afterEach, expect, test, vi} from 'vitest'

afterEach(() => { vi.unstubAllGlobals(); vi.resetModules() })

test('version from response', async () => {
  vi.stubGlobal('location', {origin:'http://localhost'})
  vi.stubGlobal('fetch', async () => Response.json({version:'test.4'}))
  const {readVersion} = await import('./client')
  await expect(readVersion()).resolves.toBe('test.4')
})

test('request has a deadline', async () => {
  vi.stubGlobal('location', {origin:'http://localhost'})
  vi.stubGlobal('fetch', (req: Request) => new Promise((_, reject) => {
    req.signal.addEventListener('abort', () => reject(req.signal.reason))
  }))
  const {readVersion} = await import('./client')
  await expect(readVersion(50)).rejects.toMatchObject({name:'TimeoutError'})
})
