// Run in a fresh Node process without inherited application pipes or credentials.
import {readFileSync} from 'node:fs'
import {strict as assert} from 'node:assert'
import {fileURLToPath,pathToFileURL} from 'node:url'
import {resolve,dirname} from 'node:path'
const root=resolve(dirname(fileURLToPath(import.meta.url)),'../target/aarch64-apple-darwin/release/bundle/macos/MoneyAgent.app/Contents/Resources/runtime')
const file=path=>pathToFileURL(resolve(root,path)).href
const inventory=JSON.parse(readFileSync(resolve(root,'trading/pinned/entrances.json'),'utf8'))
const {apply}=await import(file('harness/trading/trading-tools.mjs'))
const {baseTools}=await import(file('harness/trading/source-registry.mjs'))
const map=new Map(),hooks=new Map(),release=[]
let allow
const agent={ctx:{effect:f=>release.push(f()),tools:{restrict:r=>{allow=r.allow;return ()=>{}}}}}
const ctx=new Proxy({
 effect:f=>release.push(f()),on:(name,fn)=>hooks.set(name,fn),
 tools:{register:t=>{assert(!map.has(t.name));map.set(t.name,t)}}
},{get:(target,field)=>typeof field==='symbol'?agent:Reflect.get(target,field)})
try{
 await apply(ctx)
 await hooks.get('agent/created')({agent})
 const builtins=['web_search','web_fetch','ask_user_question']
 assert.deepEqual([...map.keys(),...builtins].sort(),inventory.tools)
 assert.deepEqual(allow,[...baseTools])
 for(const name of ['draft_fund_subscribe','draft_fund_redeem','trade_status','trade_orders','draft_plan','plan_status']){
  assert(map.has(name)&&allow.includes(name))
 }
 assert.equal(allow.length,34)
 assert.equal(inventory.tools.length,51)
 console.log('PASS 51 registered including 3 framework tools, 34 base, six read/draft tools available')
}finally{for(const stop of release.reverse())if(typeof stop==='function')stop()}
