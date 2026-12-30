import { expect, test } from './browser'
import { readFileSync } from 'node:fs'

test('OIDC server session, two tabs and logout', async ({page,context}) => {
  const path = process.env.REALM_PATH
  if (!path) throw new Error('Use scripts/check_identity.py')
  const operator = JSON.parse(readFileSync(path, 'utf8')).users[0]
  await page.goto('/')
  await page.getByRole('link',{name:'Entrar'}).click()
  await page.locator('#username').fill(operator.username)
  await page.locator('#password').fill(operator.credentials[0].value)
  await page.locator('#kc-login').click()
  await expect(page.getByRole('button',{name:'Sair'})).toBeVisible()
  await expect(page.getByLabel('Incidente', {exact:true})).toBeVisible()
  const session = (await context.cookies()).find(c => c.name === 'af_session')
  expect(session?.httpOnly).toBe(true)
  expect(session?.sameSite).toBe('Lax')
  const second = await context.newPage()
  await second.goto('/')
  await expect(second.getByRole('button',{name:'Sair'})).toBeVisible()
  await expect(second.getByLabel('Incidente',{exact:true})).toBeVisible()
  await expect(second.getByRole('link',{name:/execuções no período/})).toBeVisible()
  await page.getByRole('button',{name:'Sair'}).click()
  await expect(page.getByRole('link',{name:'Entrar'})).toBeVisible()
  await expect(second.getByRole('link',{name:'Entrar'})).toBeVisible()
  await second.reload()
  await expect(second.getByRole('link',{name:'Entrar'})).toBeVisible()
  const response = await context.request.get('/api/v1/lab')
  expect(response.status()).toBe(401)
  expect((await context.request.get('/api/v1/auth/callback?state=bad&code=x')).status()).toBe(400)
})
