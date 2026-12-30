import {expect, type Page} from '@playwright/test'
import {readFileSync} from 'node:fs'

type Account = {id:string; username:string; credentials:[{value:string}]}

export function accounts(): Record<'admin'|'operator'|'viewer'|'approver'|'auditor',Account> {
  const path = process.env.REALM_PATH
  if (!path) throw new Error('Use make demo or the isolated browser suite')
  const users:Account[] = JSON.parse(readFileSync(path,'utf8')).users
  function account(name:string) {
    const user = users.find(item=>item.username===name)
    if (!user) throw Error('Missing lab user ' + name)
    return user
  }
  return {get auditor(){return account('auditor')},operator:account('operator'),admin:account('admin'),
    viewer:account('viewer'),approver:account('approver')}
}

export async function login(page:Page, name:keyof ReturnType<typeof accounts>) {
  const user = accounts()[name]
  await page.goto('/')
  await page.getByRole('link',{name:'Entrar'}).click()
  await page.locator('#username').fill(user.username)
  await page.locator('#password').fill(user.credentials[0].value)
  await page.locator('#kc-login').click()
  await expect(page.getByRole('button',{name:'Sair'})).toBeVisible()
}
