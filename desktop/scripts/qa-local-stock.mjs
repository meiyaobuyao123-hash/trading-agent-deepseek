// Isolated synthetic counterpart. No network except loopback. Child exits on stdin close.
import {fork} from 'node:child_process'
import {once} from 'node:events'
import {createInterface} from 'node:readline'
const fund=process.argv[2]==='fund-demo.mjs'
const proc=fork('scripts/'+(fund?'fund-demo.mjs':'opend-demo.mjs'),fund?['--full']:['--loopback-sim','--flat'],{env:{},silent:true,execArgv:[]})
const send=v=>process.stdout.write(JSON.stringify(v)+'\n')
const [ready]=await once(proc,'message')
send({port:ready.port})
try{
 for await(const line of createInterface({input:process.stdin})){
  const wait=once(proc,'message')
  proc.send(JSON.parse(line))
  send((await wait)[0])
 }
}finally{if(proc.connected)proc.disconnect()}
