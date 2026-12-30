import {login} from './login'
import { expect, test } from '@playwright/test'

test('investigate, refresh, and abstain', async ({ page }) => {
  await login(page,'operator')
  await expect(page.getByText('Simulação local')).toBeVisible()
  await page.getByRole('button',{name:'Investigar'}).click()
  await expect(page.getByText(/Mudança de esquema/)).toBeVisible()
  await expect(page.getByText(/deploy-17 · log-042 · metric-09/)).toBeVisible()
  const first = page.url()
  await page.reload()
  await expect(page.getByText(/Mudança de esquema/)).toBeVisible()
  expect(page.url()).toBe(first)
  await page.getByLabel('Incidente', {exact:true}).selectOption('INC-002')
  await page.getByRole('button',{name:'Investigar'}).click()
  await expect(page.getByText(/Evidência insuficiente/)).toBeVisible()
  expect(page.url()).not.toBe(first)
  await expect(page.getByText(/deploy-17/)).toHaveCount(0)
  await page.reload()
  await expect(page.getByText(/Evidência insuficiente/)).toBeVisible()
})
