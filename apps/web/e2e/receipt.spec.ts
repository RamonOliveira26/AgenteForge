import {expect,test} from './browser'
import {resolve} from 'node:path'
import {mkdirSync} from 'node:fs'
import {login} from './login'

test('record a synthetic investigation after authentication',async({page,browser,browserName})=>{
  test.setTimeout(240000)
  const output=resolve('../../.agentforge/evidence/060',browserName,process.env.AF_TEST_ROUND==='2'?'second':'first')
  mkdirSync(output,{recursive:true})
  await login(page,'operator')
  const context=await browser.newContext({
    storageState:await page.context().storageState(),baseURL:'http://127.0.0.1:5173',
    viewport:{width:1280,height:840},recordVideo:{dir:output,size:{width:1280,height:840}}
  })
  const screen=await context.newPage()
  const errors:string[]=[]
  screen.on('console',entry=>{if(entry.type()==='error')errors.push('console')})
  screen.on('pageerror',()=>errors.push('page'))
  try {
    await screen.goto('/runs')
    await screen.getByLabel('Fluxo',{exact:true}).selectOption({label:'lab · r1'})
    await screen.getByRole('button',{name:'Iniciar investigação'}).click()
    await expect(screen.getByRole('button',{name:'Reexecutar'})).toBeVisible({timeout:90000})
    const id=screen.url().split('#')[1]!
    const report=await (await screen.request.get('/api/v1/runs/'+id+'/report')).json()
    expect(report.finding).toBe('schema_mismatch')
    await screen.reload()
    await expect(screen.getByRole('button',{name:'Reexecutar'})).toBeVisible()
    await expect(screen.getByText(report.citations.join(' · '),{exact:false})).toBeVisible()
    await screen.getByText(report.citations.join(' · '),{exact:false}).scrollIntoViewIfNeeded()
    await screen.screenshot({path:resolve(output,'investigation.png'),fullPage:true})
    expect(errors).toEqual([])
  }finally{
    await context.close()
  }
})
