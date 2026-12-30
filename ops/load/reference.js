// Only a loopback lab created by scripts/check_load.py can supply sessions.
import http from 'k6/http'
import {sleep} from 'k6'
import {Trend} from 'k6/metrics'
import exec from 'k6/execution'

const cfg = JSON.parse(open(__ENV.AF_FIXTURE))
if (cfg.profile !== 'lab' || !/^http:\/\/127\.0\.0\.1:[1-9]\d{0,4}$/.test(cfg.url)
    || cfg.sessions.length !== 25 || ![45,750].includes(cfg.duration)) {
  throw new Error('Expected a fresh loopback fixture')
}
const latency = new Trend('af_latency', true)
const baseline = cfg.duration === 750
export const options = {
  scenarios: {lab: {executor:'constant-vus',vus:25,duration:cfg.duration+'s',gracefulStop:'20s'}},
  maxRedirects:0,
  systemTags:['status','method','name','scenario','expected_response']
}

let csrf,previous
export default function(){
  if (__ITER === 0) sleep((__VU-1)*13.5/25)
  const started = Date.now()
  const age = (started-exec.scenario.startTime)/1000
  const phase = !baseline?'pilot':age<120?'warmup':age<720?'steady':'peak'
  const pace = phase==='peak'?4.5:13.5
  const cookie = cfg.sessions[__VU-1]
  function call(name,path,data){
    const headers={Cookie:'af_session='+cookie}
    if (data) Object.assign(headers,{'Content-Type':'application/json',Origin:'http://127.0.0.1:5173',
      'X-CSRF-Token':csrf,'Idempotency-Key':phase+'-user-'+__VU+'-pass-'+__ITER})
    const params={timeout:'10s',headers,tags:{name},redirects:0}
    const before = Date.now()
    const response = http.request(data?'POST':'GET',cfg.url+'/api/v1/'+path,data?JSON.stringify(data):null,params)
    let ok = response.status === (data?202:200)
    let body
    if (ok){
      try {
        if (name==='sse') ok=response.body.includes('event: end')
        else {
          body=response.json()
          if(name==='read') ok=body.id===previous && body.state==='succeeded'
          if(name==='admit') ok=body.state==='queued' && !!body.id
          if(name==='queue') ok=typeof body.pending==='number'
        }
      } catch {ok=false}
    }
    const ms=Date.now()-before
    latency.add(ms,{route:name,phase,started:String(exec.scenario.startTime),code:String(response.status),ok:String(ok),
      finished:name==='read'?String(body?.state==='succeeded'):'na'})
    return ok?body:null
  }
  if(!csrf) csrf=call('csrf','csrf')?.token
  const item=csrf?call('admit','runs',{incident_id:'INC-001',strategy:'single',workflow_version_id:cfg.workflow}):null
  call('queue','queue')
  if(previous){
    call('read','runs/'+previous)
    call('sse','runs/'+previous+'/stream')
  }
  previous=item?.id
  sleep(Math.max(0,pace-(Date.now()-started)/1000))
}
