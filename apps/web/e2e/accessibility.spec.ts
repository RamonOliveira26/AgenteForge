import {test,expect} from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import {login} from './login'
import {mkdirSync} from 'node:fs'
import {resolve} from 'node:path'

test('keyboard, accessible names, reduced motion and narrow screens',async({page},testInfo)=>{
  test.setTimeout(360000)
  const folder=resolve('../../.agentforge/evidence/059/layout',testInfo.project.name||'chromium')
  mkdirSync(folder,{recursive:true})
  await page.emulateMedia({reducedMotion:'reduce'})
  await login(page,'admin')
  await page.goto('/overview')
  await expect(page.getByRole('navigation')).toBeVisible()
  await page.keyboard.press('Tab')
  await expect(page.getByRole('link',{name:'Ir ao conteúdo'})).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('main')).toBeFocused()
  const issues:string[]=[]
  for(const route of ['overview','agents','workflows','runs','approvals','evaluations','admin']){
    await page.goto('/'+route)
    await expect(page.getByRole('navigation')).toBeVisible()
    await expect(page.getByRole('heading',{level:1})).toBeVisible()
    await expect(page.getByRole('link',{name:/Administração/})).toBeVisible()
    await expect(page.getByText(/Carregando…|Atualizando…/)).toHaveCount(0)
    if(route==='workflows'){
      const name=page.getByLabel('Nome do nó')
      await name.focus()
      await page.keyboard.type('origem')
      await page.keyboard.press('Tab')
      await page.keyboard.press('Tab')
      await expect(page.getByRole('button',{name:'Adicionar nó'})).toBeFocused()
      await page.keyboard.press('Enter')
      await expect(page.getByRole('list',{name:'Nós do fluxo'})).toContainText('origem')
      await name.focus()
      await page.keyboard.press('Shift+Tab')
      await expect(page.getByRole('button',{name:'Remover origem'})).toBeFocused()
    }
    for(const width of [360,768,1440]){
      await page.setViewportSize({width,height:width===360?800:940})
      const overflow=await page.evaluate(()=>document.documentElement.scrollWidth-window.innerWidth)
      expect(overflow,route+' '+width).toBeLessThanOrEqual(1)
      await page.screenshot({path:resolve(folder,route+'-'+width+'.png'),fullPage:true,animations:'disabled'})
    }
    const report=await new AxeBuilder({page}).withTags(['wcag2a','wcag2aa','wcag21a','wcag21aa']).analyze()
    for(const issue of report.violations){
      issues.push(route+' '+issue.id+' '+issue.nodes.map(n=>n.target.join(' ')).join(', '))
    }
    await page.setViewportSize({width:720,height:450})
    await page.addStyleTag({content:':root{font-size:200%!important}'})
    expect(await page.evaluate(()=>document.documentElement.scrollWidth-window.innerWidth),route+' zoom').toBeLessThanOrEqual(1)
  }
  expect(issues).toEqual([])
})
