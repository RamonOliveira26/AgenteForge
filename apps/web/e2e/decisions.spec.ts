import {test,expect} from '@playwright/test'
import {login} from './login'

test('three sessions, one effective decision and live operator update',async({page,browser})=>{
  test.setTimeout(300000)
  await login(page,'operator')
  await page.goto('/runs')
  await page.getByLabel('Fluxo',{exact:true}).selectOption({label:'lab · r1'})
  await page.getByLabel('Pedir aprovação').check()
  await page.getByRole('button',{name:'Iniciar investigação'}).click()
  const status=page.getByRole('heading').getByRole('status')
  await expect(status).toHaveText('Aguardando aprovação',{timeout:90000})
  const run=page.url().split('#')[1]!
  const own=await page.context().newPage()
  await own.goto('/approvals')
  await expect(own.getByText('Outra pessoa precisa decidir.')).toBeVisible()
  await expect(own.getByRole('button',{name:'Aprovar'})).toHaveCount(0)
  await own.close()
  const reviewer=await browser.newPage({baseURL:'http://127.0.0.1:5173'})
  const admin=await browser.newPage({baseURL:'http://127.0.0.1:5173'})
  try{
    await login(reviewer,'approver')
    await login(admin,'admin')
    for(const tab of [reviewer,admin]){
      await tab.goto('/approvals')
      await expect(tab.getByText(/deploy-17/)).toBeVisible()
      await tab.getByLabel('Motivo').fill('Evidências revisadas')
    }
    const responses:number[]=[]
    for(const tab of [reviewer,admin])tab.on('response',r=>{if(r.url().endsWith('/decisions'))responses.push(r.status())})
    await Promise.all([reviewer.getByRole('button',{name:'Aprovar'}).click(),admin.getByRole('button',{name:'Negar'}).click()])
    await expect.poll(()=>[...responses].sort()).toEqual([200,409])
    await expect(page.getByRole('button',{name:'Reexecutar'})).toBeVisible({timeout:90000})
    for(const tab of [reviewer,admin])await expect(tab.locator('[data-review="'+run+'"]')).toHaveCount(0)
    await page.getByRole('button',{name:'Iniciar investigação'}).click()
    await expect(status).toHaveText('Aguardando aprovação',{timeout:90000})
    await page.getByRole('button',{name:'Cancelar execução'}).click()
    await expect(status).toHaveText('Cancelada')
    await expect(reviewer.getByText('Nenhuma decisão pendente.')).toBeVisible()
  }finally{await reviewer.close();await admin.close()}
})
