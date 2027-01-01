import {Book} from '../../../trading-core/packages/core/src/strategy/book.ts'
import {Strategy} from '../../../trading-core/packages/core/src/strategy/engine.ts'
import {preview} from '../../../trading-core/packages/core/src/strategy/preview.ts'
import {existsSync,realpathSync} from 'node:fs'
import assert from 'node:assert/strict'
const dir=realpathSync(process.argv[2])
assert.match(dir,/^\/private\/tmp\/ma12\.[A-Za-z0-9]{6}\/run-[A-Za-z0-9_-]+$/)
assert.ok(!existsSync(dir+'/strategy'))
const session=['--notification','--recovery'].includes(process.argv[3])?'isolated-recovery':'qa'
const b=new Book(dir), s=new Strategy(b,async()=>{throw Error('no provider')})
const expiry=process.argv[3]==='--expiry'
const t={at:Date.now(),mark:expiry?'2500':'100',source:'hyperliquid',size:4,max:25,hourlyPct:'0.01'}
const fields={market:'perp',symbol:'ETH',leverage:1,lower:expiry?2000:80,upper:expiry?3000:120,amount:2400,grids:4,lowerStop:expiry?1750:70,direction:'long',spacing:'arithmetic'}
if(process.argv[3]!=='--notification')b.tx(()=>s.paper.activate({id:expiry?'11111111-1111-4111-8111-111111110015':'grid',kind:'grid',fields,session,rev:1,preview:preview('grid',fields,t)},t,'desktop'))
b.tx(()=>s.watch.activate({id:'watch',kind:'alert',fields:{symbol:'ETH',market:'perp',metric:'price',compare:'above',value:101,repeat:true},preview:{source:t.source},session,rev:1},t))
b.close()
if(process.argv[3]==='--self-test'){
 const verify=new Book(dir)
 const probe=new Strategy(verify,async()=>({...t,mark:'102',at:Date.now()}))
 await probe.watch.cycle()
 assert.ok(verify.db.prepare("SELECT 1 FROM inbox WHERE id='watch'").get())
 verify.close()
 console.log('PASS simulated threshold')
}
