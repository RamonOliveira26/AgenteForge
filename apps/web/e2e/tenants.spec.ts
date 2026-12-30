import {expect, test, type BrowserContext} from '@playwright/test'
import {accounts, login} from './login'
import {randomUUID} from 'node:crypto'

async function mutation(context:BrowserContext, route:string, data:object, method='POST') {
  const {token} = await (await context.request.get('/api/v1/csrf')).json()
  return context.request.fetch('/api/v1/'+route, {method,data,headers:{
    'Origin':'http://127.0.0.1:5173','X-CSRF-Token':token,'Idempotency-Key':randomUUID(),
  }})
}

test('separate organizations and live revocation', async ({browser, page, context}) => {
  const other = await browser.newContext({baseURL:'http://127.0.0.1:5173'})
  try {
    const viewer = await other.newPage()
    await login(page,'admin')
    await login(viewer,'viewer')
    await expect(viewer.getByLabel('Organização')).toContainText('Boreal')
    await expect(viewer.getByText('Nenhum caso disponível.')).toBeVisible()
    await page.getByRole('button',{name:'Investigar'}).click()
    await expect(page.getByText(/Mudança de esquema/)).toBeVisible()
    const id = new URL(page.url()).hash.slice(1)
    expect(id.length).toBe(36)
    for (const path of ['incidents/INC-001','runs/'+id,'runs/'+id+'/events','runs/'+id+'/report','audit','audit/export','members']) {
      const res = await other.request.get('/api/v1/'+path)
      expect([403,404]).toContain(res.status())
      expect(await res.text()).not.toContain('deploy-17')
    }
    const orgs = await (await other.request.get('/api/v1/organizations')).json()
    expect(orgs).toHaveLength(1)
    const previous = await (await context.request.get('/api/v1/members')).json()
    const issued = await mutation(context, 'invitations', {roles:['Viewer'],subject:accounts().viewer.id})
    expect(issued.status()).toBe(201)
    const {local_token} = await issued.json()
    const accepted = await mutation(other,'invitations/redeem',{token:local_token})
    expect(accepted.status()).toBe(200)
    await viewer.reload()
    await viewer.getByLabel('Organização').selectOption({label:'Boreal'})
    await expect(viewer.getByText('Nenhum caso disponível.')).toBeVisible()
    await viewer.getByLabel('Organização').selectOption({label:'Aurora'})
    await expect(viewer.getByLabel('Incidente',{exact:true})).toBeVisible()
    expect((await other.request.get('/api/v1/audit')).status()).toBe(403)
    const updated = await (await context.request.get('/api/v1/members')).json()
    const target = updated.find((row:{id:string}) => !previous.some((r:{id:string})=>r.id===row.id))
    const revoked = await mutation(context,'members/'+target.id,{roles:['Viewer'],active:false},'PUT')
    expect(revoked.status()).toBe(204)
    await viewer.reload()
    await expect(viewer.getByRole('link',{name:'Entrar'})).toBeVisible()
    expect((await other.request.get('/api/v1/runs/'+id)).status()).toBe(401)
    expect((await context.request.get('/api/v1/runs/'+id)).status()).toBe(200)
    console.log('Zero cross-tenant disclosures in tested routes')
  } finally { await other.close() }
})
