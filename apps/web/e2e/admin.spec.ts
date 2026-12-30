import {test,expect} from '@playwright/test'
import {accounts,login} from './login'
import {randomUUID} from 'node:crypto'

test('isolated administration, audited quotas and operator admission',async({page,browser})=>{
  test.setTimeout(240000)
  await login(page,'admin')
  const auditor=await browser.newPage({baseURL:'http://127.0.0.1:5173'})
  const operator=await browser.newPage({baseURL:'http://127.0.0.1:5173'})
  try{
    await login(auditor,'auditor')
    await login(operator,'operator')
    await operator.goto('/admin')
    await expect(operator.getByRole('alert')).toBeVisible()
    expect((await operator.request.get('/api/v1/admin/profile')).status()).toBe(403)
    await page.goto('/admin')
    const field=page.getByLabel('Limite de tokens')
    const value=await field.inputValue()
    const history=await (await page.request.get('/api/v1/audit/export')).json()
    await field.fill('1')
    await page.getByRole('button',{name:'Salvar limite'}).click()
    await expect(page.getByText('Alteração registrada.')).toBeVisible()
    const lab=await (await operator.request.get('/api/v1/lab')).json()
    const csrf=await (await operator.request.get('/api/v1/csrf')).json()
    const started=await operator.request.post('/api/v1/runs',{data:{workflow_version_id:lab.workflow_version_id,incident_id:'INC-001',strategy:'single'},
      headers:{Origin:'http://127.0.0.1:5173','X-CSRF-Token':csrf.token,'Idempotency-Key':randomUUID()}})
    expect(started.status()).toBe(429)
    await auditor.goto('/admin')
    await expect(auditor.getByText('budget.update').first()).toBeVisible()
    await expect(auditor.getByLabel('Limite de tokens')).toHaveCount(0)
    await expect(auditor.getByText('Membros e papéis')).toHaveCount(0)
    for(const user of [page,auditor])expect(await user.locator('body').innerText()).not.toMatch(/postgresql:|redis:\/\/|af_session|Bearer /i)
    for(const user of [page,auditor]){
      const html=await user.content()
      for(const account of Object.values(accounts()))expect(html.includes(account.credentials[0].value)).toBeFalsy()
    }
    const after=await (await page.request.get('/api/v1/audit/export')).json()
    expect(after.items.slice(0,history.items.length)).toEqual(history.items)
    await expect(page.getByRole('button',{name:'Salvar limite'})).toBeDisabled()
    await field.fill(value)
    await page.getByRole('button',{name:'Salvar limite'}).click()
    await expect.poll(async()=> (await (await page.request.get('/api/v1/admin/profile')).json()).token_limit).toBe(Number(value))
  }finally{await auditor.close();await operator.close()}
})
