import {test as base,expect} from '@playwright/test'
export {expect}
export type {Page,BrowserContext} from '@playwright/test'

// The negative scenarios deliberately abort /version or return a specific HTTP error.
// Keep only counts and status classes. Browser messages may contain a private query.
export const test=base.extend<{checkConsole:void}>({
  checkConsole:[async({context},use,info)=>{
    const errors:string[]=[]
    const expected:Record<string,RegExp>={
      'dashboard.spec.ts':/Failed to load resource.*503/i,
      'status.spec.ts':/Failed to load resource.*ERR_FAILED/i,
      'studio.spec.ts':/Failed to load resource.*(409|422)/i,
      'decisions.spec.ts':/Failed to load resource.*409/i,
    }
    const file=info.file.split(/[\\/]/).pop()!
    context.on('weberror',()=>errors.push('exception'))
    context.on('console',message=>{
      if(message.type()==='error'&&!expected[file]?.test(message.text())){
        errors.push(message.text().match(/\b[45]\d\d\b|ERR_[A-Z_]+/)?.[0]??'console')
      }
    })
    await use()
    expect(errors,'Unexpected browser errors').toEqual([])
  },{auto:true}]
})
