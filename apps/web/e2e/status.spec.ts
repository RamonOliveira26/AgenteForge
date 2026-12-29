import { expect, test } from '@playwright/test'

test('real API, outage and retry', async ({ page, request }) => {
  const response = await request.get('/version')
  expect(response.ok()).toBe(true)
  const {version} = await response.json()
  await page.goto('/')
  await expect(page.getByText(version, { exact:true })).toBeVisible()
  await page.route('**/version', route => route.abort(), {times:1})
  await page.getByRole('button',{name:'Verificar agora'}).click()
  await expect(page.getByRole('status')).toHaveText('Não foi possível acessar a API.')
  await page.getByRole('button',{name:'Tentar novamente'}).click()
  await expect(page.getByRole('status')).toHaveText('Conectada')
  await page.getByRole('combobox',{name:'Idioma'}).selectOption('en')
  await expect(page.getByRole('status')).toHaveText('Connected')
})
