import type {Reporter,TestCase,TestResult,TestStep,FullResult} from '@playwright/test/reporter'
import {mkdirSync,writeFileSync} from 'node:fs'
import {resolve,basename} from 'node:path'

// Record step metadata only. Never retain request bodies, cookies, titles or DOM snapshots.
export default class SanitizedTrace implements Reporter {
  private incomplete=false
  onTestEnd(test:TestCase,result:TestResult){
    if(result.status==='passed')return
    this.incomplete=true
    const base=resolve('../../.agentforge/evidence/060/failures')
    mkdirSync(base,{recursive:true})
    function step(s:TestStep):object{
      return {category:s.category,duration:s.duration,failed:!!s.error,children:s.steps.map(step)}
    }
    const summary={file:basename(test.location.file),line:test.location.line,status:result.status,duration:result.duration,steps:result.steps.map(step)}
    writeFileSync(resolve(base,test.id.replace(/[^a-zA-Z0-9_-]/g,'')+'.json'),JSON.stringify(summary))
  }
  async onEnd(result:FullResult):Promise<{status:FullResult['status']}>{
    return {status:this.incomplete?'failed':result.status}
  }
}
