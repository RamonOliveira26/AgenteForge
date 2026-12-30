import {expect,test} from '@playwright/test'
import {login} from './login'

test('workspace links, keyboard, language and responsive access',async({page})=>{
  await login(page,'operator')
  await page.goto('/agents')
  await expect(page.getByRole('heading',{level:1})).toHaveText('Agentes')
  await expect(page.getByRole('link',{name:/Administração/})).toHaveCount(0)
  await page.keyboard.press('Alt+3')
  await expect(page).toHaveURL(/\/workflows$/)
  await page.getByLabel('Idioma').selectOption('en')
  await expect(page.getByRole('heading',{level:1})).toHaveText('Workflows')
  await page.reload()
  await expect(page.getByRole('link',{name:/Approvals/})).toBeVisible()
  for(const width of [360,768,1440]){
    await page.setViewportSize({width,height:830})
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true)
  }
  await page.goto('/admin')
  await expect(page.getByRole('alert')).toContainText('unavailable')
})
