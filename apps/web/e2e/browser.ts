import {test as base,expect} from '@playwright/test'
export {expect}
export type {Page,BrowserContext} from '@playwright/test'

// The negative scenarios deliberately abort /version or return a specific HTTP error.
// Keep only counts and status classes. Browser messages may contain a private query.
type Network={forcedOffline:boolean}
export const test=base.extend<{checkConsole:void;network:Network}>({
  network:async({},use)=>{await use({forcedOffline:false})},
  checkConsole:[async({context,network},use,info)=>{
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
        const text=message.text()
        // The browser may report an in-flight request aborted by setOffline.
        // Keep HTTP statuses, exceptions and any errors outside the outage fatal.
        if(file==='live.spec.ts'&&network.forcedOffline&&(
          /^Failed to load resource: net::ERR_INTERNET_DISCONNECTED$/.test(text)||
          /^(Firefox can.t establish a connection to the server at|The connection to) http:\/\/127\.0\.0\.1:5173\/api\/v1\/runs\/[a-f0-9-]{36}\/stream( was interrupted while the page was loading)?\.?$/.test(text)
        ))return
        const category= /\/api\/v1\/runs\/[a-f0-9-]{36}\/stream/.test(text)?'event-stream':
          /websocket|vite.*connection/i.test(text)?'dev-socket':
          /network|offline|connection/i.test(text)?'network':'console'
        errors.push(text.match(/\b[45]\d\d\b|ERR_[A-Z_]+/)?.[0]??category)
      }
    })
    await use()
    expect(errors,'Unexpected browser errors').toEqual([])
  },{auto:true}]
})
