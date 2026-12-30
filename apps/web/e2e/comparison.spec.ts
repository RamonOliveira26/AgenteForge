import {test,expect} from '@playwright/test'
import {login} from './login'
import {randomUUID} from 'node:crypto'

test('matching incident, redacted download and live permission checks',async({page})=>{
  await login(page,'operator')
  const lab=await (await page.request.get('/api/v1/lab')).json()
  const {token}=await (await page.request.get('/api/v1/csrf')).json()
  const ids:string[]=[]
  for(const strategy of ['single','multi']){
    const response=await page.request.post('/api/v1/runs',{data:{workflow_version_id:lab.workflow_version_id,incident_id:'INC-001',strategy},
      headers:{Origin:'http://127.0.0.1:5173','X-CSRF-Token':token,'Idempotency-Key':randomUUID()}})
    expect(response.status()).toBe(202)
    const {id}=await response.json()
    ids.push(id)
    await expect.poll(async()=> (await (await page.request.get('/api/v1/runs/'+id)).json()).state,{timeout:50000}).toBe('succeeded')
  }
  await page.goto('/evaluations')
  await page.getByLabel('Referência').selectOption(ids[0]!)
  await page.getByLabel('Comparação').selectOption(ids[1]!)
  await expect(page.getByText('Custos indisponíveis ou incompatíveis.')).toBeVisible()
  const link=await page.getByRole('link',{name:'Exportar comparação'}).getAttribute('href')
  expect(await (await page.request.get(link!)).text()).toContain('Comparação de execuções')
  await page.getByLabel('Idioma').selectOption('en')
  const en=await page.getByRole('link',{name:'Export comparison'}).getAttribute('href')
  expect(await (await page.request.get(en!)).text()).toContain('Run comparison')
  await page.getByRole('button',{name:'Sign out'}).click()
  await expect(page.getByRole('link',{name:'Sign in'})).toBeVisible()
  expect((await page.request.get(en!)).status()).toBe(401)
})
