import {expect,test} from '@playwright/test'
import {login} from './login'

test('SSE, repeated clicks and independent replay',async({page,context})=>{
  await login(page,'operator')
  await page.goto('/runs')
  await page.getByLabel('Fluxo',{exact:true}).selectOption({label:'lab · r1'})
  let count=0
  page.on('request',r=>{if(r.method()==='POST'&&r.url().endsWith('/api/v1/runs'))count++})
  await page.getByRole('button',{name:'Iniciar investigação'}).evaluate(el=>{
    const button=el as HTMLButtonElement
    button.click();button.click()
  })
  await expect(page).toHaveURL(/#[a-f0-9-]{36}$/)
  const id=page.url().split('#')[1]!
  expect(count).toBe(1)
  await context.setOffline(true)
  await context.setOffline(false)
  await page.reload()
  await expect(page.getByRole('button',{name:'Reexecutar'})).toBeVisible({timeout:90000})
  await expect(page.getByRole('button',{name:'Cancelar execução'})).toHaveCount(0)
  const events=await (await page.request.get('/api/v1/runs/'+id+'/events')).json()
  expect(await page.locator('[data-event]').evaluateAll(items=>items.map(el=>Number(el.getAttribute('data-event')))))
    .toEqual(events.items.map((row:{sequence:number})=>row.sequence))
  await page.getByRole('button',{name:'Reexecutar'}).click()
  await expect(page.getByRole('link',{name:'Origem · '+id})).toBeVisible()
  expect(page.url().split('#')[1]).not.toBe(id)
})
