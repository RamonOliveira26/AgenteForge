import {expect,test} from '@playwright/test'
import {login} from './login'

test('overview keeps UTC range and leaves independent operations available',async({page})=>{
  await login(page,'operator')
  await page.getByLabel('Intervalo').selectOption('168')
  await page.getByRole('link',{name:/Na fila/}).click()
  const range=new URL(page.url()).search
  expect(range).toContain('view=queue')
  await page.reload()
  expect(new URL(page.url()).search).toEqual(range)
  await page.route('**/api/v1/overview?*',r=>r.fulfill({status:503,body:'{}'}))
  await page.goto('/')
  await expect(page.getByRole('alert')).toContainText('Métricas indisponíveis')
  await expect(page.getByRole('button',{name:'Investigar'})).toBeEnabled()
})
