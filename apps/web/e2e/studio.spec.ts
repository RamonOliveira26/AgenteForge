import {test,expect,type Page} from '@playwright/test'
import {login} from './login'

async function publish(page:Page){
  await page.getByRole('button',{name:'Prévia sintética'}).click()
  await page.getByRole('button',{name:'Publicar revisão'}).click()
  await page.getByRole('button',{name:'Confirmar publicação'}).click()
  await expect(page.getByText('Versão publicada.')).toBeVisible()
}

test('draft conflict, prompt validation, history and alias rollback',async({page,browser})=>{
  test.setTimeout(240000)
  await login(page,'admin')
  await page.goto('/agents')
  await page.getByLabel('Nome',{exact:true}).fill('Estúdio Aurora')
  await page.getByLabel('Objetivo').fill('Analisar as fontes sintéticas')
  await page.getByRole('button',{name:'Salvar rascunho'}).click()
  await expect(page.getByText('Rascunho salvo.')).toBeVisible()
  await page.getByLabel('Mensagem do usuário').fill('{{invalido}}')
  await page.getByRole('button',{name:'Prévia sintética'}).click()
  await expect(page.getByRole('alert')).toContainText('parâmetros')
  await page.getByLabel('Mensagem do usuário').fill('{{sources}}')
  await publish(page)
  const second=await browser.newPage({baseURL:'http://127.0.0.1:5173'})
  try{
    await login(second,'admin')
    await second.goto('/agents')
    await second.getByRole('button',{name:/Estúdio Aurora/}).click()
    await expect(second.getByLabel('Objetivo')).toHaveValue('Analisar as fontes sintéticas')
    await page.getByLabel('Objetivo').fill('Versão dois')
    await page.getByRole('button',{name:'Salvar rascunho'}).click()
    await expect(page.getByText('Rascunho salvo.')).toBeVisible()
    await second.getByRole('button',{name:'Salvar rascunho'}).click()
    await expect(second.getByRole('alert')).toContainText('Conflito')
    await publish(page)
    const original=page.locator('details').filter({hasText:'Analisar as fontes sintéticas'})
    await original.locator('summary').click()
    await original.getByRole('button',{name:'Usar esta revisão'}).click()
    await expect(original.locator('summary')).toContainText('Ativa')
    await expect(page.getByLabel('Objetivo')).toHaveValue('Versão dois')
    await page.goto('/')
    await page.getByRole('button',{name:'Investigar'}).click()
    await expect(page.getByText(/Mudança de esquema/)).toBeVisible()
    const pinned=page.url().split('#')[1]!
    await page.goto('/agents')
    await page.getByRole('button',{name:/Reference investigator/}).click()
    await page.locator('details summary').first().click()
    await expect(page.getByRole('link',{name:pinned})).toBeVisible()
    await expect(page.locator('details pre').first()).toContainText('Review supplied evidence')
  } finally{await second.close()}
})
