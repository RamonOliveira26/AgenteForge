import {test,expect,type Page} from '@playwright/test'
import {login} from './login'
import {randomUUID} from 'node:crypto'

async function provision(page:Page){
  const {token}=await (await page.request.get('/api/v1/csrf')).json()
  const headers={Origin:'http://127.0.0.1:5173','X-CSRF-Token':token,'Idempotency-Key':randomUUID()}
  const reply=await page.request.post('/api/v1/showcase',{data:{},headers})
  expect(reply.ok()).toBeTruthy()
  const source=(await (await page.request.get('/api/v1/workflows')).json()).find((row:{name:string})=>row.name==='triage-v1')
  const incorrect=structuredClone(source.graph)
  incorrect.nodes[1].version=randomUUID()
  expect((await page.request.post('/api/v1/workflows/simulate',{data:{name:'invalid',graph:incorrect},headers})).status()).toBe(422)
}

test('branching workflow with pinned revisions, join and approval',async({page,browser})=>{
  test.setTimeout(240000)
  await login(page,'admin')
  await provision(page)
  await page.goto('/workflows')
  await page.getByLabel('Identificador').fill('case_fanout')
  async function node(name:string,type:string,agent?:string){
    await page.getByLabel('Nome do nó').fill(name)
    await page.getByRole('combobox',{name:'Tipo',exact:true}).selectOption(type)
    if(agent) await page.getByRole('combobox',{name:'Versão publicada'}).selectOption({label:'Triage '+agent+' · r1'})
    await page.getByRole('button',{name:'Adicionar nó'}).click()
  }
  await node('coordinator','source')
  await node('logs','agent','logs')
  await node('metrics','agent','metrics')
  await node('join_reviews','join')
  await node('reporter','review','reporter')
  await page.getByLabel('Solicitar aprovação').check()
  async function edge(a:string,b:string){
    await page.getByRole('combobox',{name:'Origem',exact:true}).selectOption(a)
    await page.getByRole('combobox',{name:'Destino',exact:true}).selectOption(b)
    await page.getByRole('button',{name:'Conectar',exact:true}).click()
  }
  await edge('coordinator','metrics')
  await edge('coordinator','logs')
  await edge('logs','join_reviews')
  await edge('join_reviews','reporter')
  await page.getByRole('button',{name:'Simular'}).click()
  await expect(page.getByRole('alert')).toContainText('incompletas')
  await edge('metrics','join_reviews')
  await page.getByRole('button',{name:'Salvar fluxo'}).click()
  await expect(page.getByText('Fluxo salvo.')).toBeVisible()
  const readGraph=async()=> (await (await page.request.get('/api/v1/workflows')).json()).find((w:{name:string})=>w.name==='case_fanout')
  const before=await readGraph()
  await page.reload()
  await page.getByRole('button',{name:/case_fanout/}).click()
  expect(await readGraph()).toEqual(before)
  await expect(page.locator('.steps li')).toHaveCount(5)
  await expect(page.getByLabel('Solicitar aprovação')).toBeChecked()
  await page.getByRole('button',{name:'Simular'}).click()
  await expect(page.getByText(/ticket:write/)).toBeVisible()
  await page.getByRole('button',{name:'Publicar fluxo'}).click()
  await expect(page.getByText(/Fluxo publicado/)).toBeVisible()
  const operator=await browser.newPage({baseURL:'http://127.0.0.1:5173'})
  try{
    await login(operator,'operator')
    await operator.goto('/workflows')
    await operator.getByRole('button',{name:/case_fanout/}).click()
    await expect(operator.getByRole('button',{name:'Publicar fluxo'})).toHaveCount(0)
    const {token}=await (await operator.request.get('/api/v1/csrf')).json()
    const res=await operator.request.post('/api/v1/workflows/'+before.id+'/versions',{
      data:{expected_revision:1},headers:{Origin:'http://127.0.0.1:5173','X-CSRF-Token':token,'Idempotency-Key':randomUUID()}})
    expect(res.status()).toBe(403)
  }finally{await operator.close()}
})
