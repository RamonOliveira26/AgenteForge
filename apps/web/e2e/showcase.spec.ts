import {expect, test, type Page} from '@playwright/test'
import {randomUUID} from 'node:crypto'
import {login} from './login'

const base = 'http://127.0.0.1:5173'
async function post(page: Page, path:string, body:unknown) {
  const proof = await (await page.request.get('/api/v1/csrf')).json()
  const response = await page.request.post('/api/v1'+path, {
    headers: {Origin:base,'X-CSRF-Token':proof.token,'Idempotency-Key':randomUUID()},
    data: body
  })
  expect(response.ok(),path+' '+response.status()).toBeTruthy()
  return response.json()
}

test('published investigation with separate operator and approver', async ({browser,page})=>{
  test.setTimeout(300000)
  await login(page,'admin')
  const setup = await post(page,'/showcase',{})
  expect(await post(page,'/showcase',{})).toEqual(setup)
  const operator=await browser.newPage({baseURL:base})
  const reviewer=await browser.newPage({baseURL:base})
  const outsider=await browser.newPage({baseURL:base})
  try {
    await login(outsider,'viewer')
    await login(operator,'operator')
    await login(reviewer,'approver')
    for (const incident of ['INC-001','INC-002','INC-003']) {
      const run=await post(operator,'/runs',{
        incident_id:incident,workflow_version_id:setup.workflow_version_id,strategy:'multi',request_ticket:true
      })
      const path='/api/v1/runs/'+run.id
      expect((await outsider.request.get(path)).status()).toBe(404)
      const state=async()=> (await (await operator.request.get(path)).json()).state
      if(incident!=='INC-002') {
        await expect.poll(state,{timeout:60000}).toBe('waiting_approval')
        const choices=await (await reviewer.request.get('/api/v1/approvals')).json()
        const invitation=choices.find((item:{run_id:string})=>item.run_id===run.id)
        expect(invitation).toBeTruthy()
        await post(reviewer,'/approvals/'+invitation.id+'/decisions',{
          expected_version:invitation.version,digest:invitation.digest,
          verdict:incident==='INC-001'?'approved':'denied',reason:'Reviewed synthetic evidence'
        })
      }
      await expect.poll(state,{timeout:60000}).toBe('succeeded')
      const report = await (await operator.request.get(path+'/report')).json()
      expect(report.action).toBe(incident==='INC-001'?'created':'none')
      if(incident==='INC-001') expect(report.citations).toEqual(['deploy-17','log-042','metric-09'])
      if(incident==='INC-002') expect(report.finding).toBe('insufficient_evidence')
      if(incident==='INC-003') expect(report.finding).toBe('transient_destination')
      const ledger = await (await operator.request.get(path+'/usage')).json()
      expect(ledger.items).toHaveLength(6)
      const exported=await operator.request.get(path+'/report/export?format=md')
      expect(exported.ok()).toBeTruthy()
      expect(await exported.text()).toContain(report.finding)
      expect((await outsider.request.get(path+'/report/export?format=md')).status()).toBe(404)
      expect(ledger.items.every((row:{measurement:string;units:number})=>row.measurement==='estimated'&&row.units>0)).toBe(true)
    }
  } finally {
    await operator.close()
    await reviewer.close()
    await outsider.close()
  }
})
