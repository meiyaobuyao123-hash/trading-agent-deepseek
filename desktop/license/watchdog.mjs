// Separate process, offline transaction only. The directory guard is enforced by Transaction.
import {Transaction} from './recovery.mjs'
import {setTimeout as wait} from 'node:timers/promises'
import {performance} from 'node:perf_hooks'
const tx=new Transaction(process.argv[2])
const initial=tx.state()
if(initial.stage!=='first'||!Number.isSafeInteger(initial.deadline))throw Error('缺少启动交接记录')
const start=performance.now(),end=start+Math.min(120000,Math.max(0,initial.deadline-Date.now()))
while(performance.now()<end){
 const s=tx.state()
 if(s.stage==='ready')process.exit(0)
 if(s.stage!=='first'||s.deadline!==initial.deadline)throw Error('更新状态已变')
 await wait(Math.min(250,end-performance.now()))
}
const result=tx.recover(initial.deadline)
if(result!=='restored'&&result!=='ready')throw Error('自动恢复未完成')
console.log(result,Math.round(performance.now()-start))
