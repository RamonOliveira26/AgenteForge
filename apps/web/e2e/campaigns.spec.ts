import {test,expect} from './browser'
import {login} from './login'

test('campaign aggregates, protected exports and release decision',async({page,browser})=>{
  await login(page,'admin')
  await page.goto('/evaluations')
  await expect(page.getByRole('heading',{name:'Campanhas de avaliação'})).toBeVisible()
  await expect(page.getByRole('heading',{name:/rules-v1/})).toBeVisible()
  const rows=await (await page.request.get('/api/v1/campaigns')).json()
  expect(rows.length).toBeGreaterThanOrEqual(2)
  const run=rows.find((row:{campaign:{mode:string}})=>row.campaign.mode==='simulation').campaign
  const path='/api/v1/campaigns/'+run.evidence
  for(const format of ['csv','md','json']){
    const response=await page.request.get(path+'/export?format='+format)
    expect(response.status()).toBe(200)
    const text=await response.text()
    expect(text).toContain('single')
    expect(text).not.toMatch(/required|schema_mismatch|transient_destination|R001/)
  }
  const {token}=await (await page.request.get('/api/v1/csrf')).json()
  expect((await page.request.post(path+'/publish',{data:{},headers:{
    Origin:'http://127.0.0.1:5173','X-CSRF-Token':token}})).status()).toBe(409)
  const actual=rows.find((row:{campaign:{mode:string}})=>row.campaign.mode==='local')
  await expect(page.getByRole('heading',{name:new RegExp(actual.campaign.model.split(':')[0])})).toBeVisible()
  if(!actual.eligible){
    const gate=await page.request.post('/api/v1/campaigns/'+actual.campaign.evidence+'/publish',{data:{},headers:{
      Origin:'http://127.0.0.1:5173','X-CSRF-Token':token}})
    expect(gate.status()).toBe(409)
  }
  const other=await browser.newPage({baseURL:'http://127.0.0.1:5173'})
  try{
    await login(other,'viewer')
    expect(await (await other.request.get('/api/v1/campaigns')).json()).toEqual([])
    expect((await other.request.get(path+'/export?format=json')).status()).toBe(403)
  }finally{await other.close()}
})
