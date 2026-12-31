// Only preloaded in an isolated, unprivileged copy of the packaged broker by source-flow.py.
import cp from 'node:child_process'
import {readFileSync,existsSync} from 'node:fs'
import {join} from 'node:path'
import {syncBuiltinESMExports} from 'node:module'
import {PassThrough} from 'node:stream'
import {EventEmitter} from 'node:events'
import assert from 'node:assert/strict'
import './qa-egress.mjs'
const root=process.argv[2]
assert(existsSync(join(root,'.synthetic')))
const canary=readFileSync(5,'utf8')
assert(/^offline-[\da-f]{48}$/.test(canary))
let active='',check=false,quoted=false
cp.spawn=(executable,[action])=>{
 if(!executable.endsWith('/data-helper')||existsSync(executable))throw Error('unexpected helper')
 process.stderr.write('helper-'+action+'\n')
 const p=Object.assign(new EventEmitter(),{stdin:new PassThrough(),stdout:new PassThrough(),kill(){}})
 const response=state=>p.stdout.write(JSON.stringify({state,...(state==='candidate'?{value:canary}:{})})+'\n')
 const finish=state=>{response(state);p.stdout.end();p.emit('exit',0)}
 p.stdin.once('data',data=>queueMicrotask(()=>{
   const text=data.toString().trim()
   if(action==='prompt'){assert(text==='ok'&&active===canary&&check);finish('ok')}
   else if(action==='save'){assert(text===canary&&check);active=text;finish('ok')}
 }))
 queueMicrotask(()=>{
   if(action==='prompt')response('candidate')
   if(action==='read'||action==='import')finish('missing')
   if(action==='confirm')finish('confirmed')
   if(action==='remove'){assert(active===canary&&quoted);active='';finish('ok')}
 })
 return p
}
syncBuiltinESMExports()
globalThis.fetch=async(input,init)=>{
 const url=new URL(input)
 assert(init.method==='GET'&&url.origin==='https://fuyao.aicubes.cn'&&init.headers['X-api-key']===canary)
 process.stderr.write('fetch-mock\n')
 const path=url.pathname, item=[]
 if(path==='/api/meta/tickers/list'){
   check=true
   item.push({thscode:'600519.SH',name:'合成报价',asset_type:'a-share'})
 }else if(path==='/api/a-share/calendar/trading-days'){
   for(let i=2;i>=0;i--)item.push({date:new Date(Date.now()+28800000-86400000*i).toISOString().slice(0,10)})
 }else if(path==='/api/a-share/prices/snapshot'){
   assert(check);if(active===canary)quoted=true
   item.push({thscode:'600519.SH',name:'合成报价',last_price:1412.3,price_change:0,price_change_ratio_pct:0,volume:100,turnover:141230})
 }else return Response.json({code:2004})
 return Response.json({code:0,data:{item,total:item.length,timestamp:Date.now()}})
}
