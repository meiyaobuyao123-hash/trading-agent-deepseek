// Only in-memory copies of test code. Never write to the product or its packages.
import {build} from '../../../trading-core/node_modules/esbuild/lib/main.js'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {spawnSync} from 'node:child_process'
import {fileURLToPath} from 'node:url'
process.chdir(fileURLToPath(new URL('..',import.meta.url)))
const portfolio='scripts/check-license-portfolio.mjs'
async function run(entry,filter,mutate,expectFailure){
 let changed=0
 const plugin={name:'test-only',setup(b){b.onLoad({filter},({path})=>{
  const src=readFileSync(path,'utf8')
  const out=mutate(src)
  assert.notEqual(src,out);changed++
  return {contents:out,loader:path.endsWith('.ts')?'ts':'js'}
 })}}
 const result=await build({bundle:true,entryPoints:[entry],platform:'node',format:'esm',write:false,plugins:mutate?[plugin]:[]})
 assert.equal(changed,mutate?1:0)
 const args=['--input-type=module']
 if(entry!==portfolio)args.push('--test-name-pattern=更新包签名')
 const child=spawnSync(process.execPath,args,{input:result.outputFiles[0].text,encoding:'utf8',timeout:20000})
 const text=child.stdout+child.stderr
 assert.equal(child.status,expectFailure?1:0)
 if(expectFailure)assert.ok(text.includes(expectFailure))
 else assert.ok(text.includes(entry===portfolio?'PASS 20 hot/cold':'更新包签名'))
}
const cases=[
 ['Broker拒绝安全平仓',portfolio,/strategy\/engine\.ts$/,s=>s.replace('this.access?.require(input.op);',"if(input.op==='flatten')throw Error('test-only rejected exit');this.access?.require(input.op);"),'test-only rejected exit'],
 ['先撤后核对',portfolio,/strategy\/entitlement\.ts$/,s=>s.replace(/( +book.log\(r.id,'核对保护'.*\n)([^\n]*\n)( +p.orders=\[\];book.log[^\n]*\n)/,'$3$2$1'),'protection before cancellation'],
 ['更新验签拒绝有效包','scripts/test-recovery.mjs',/license\/recovery\.mjs$/,s=>s.replace('need(verify(null,proof(m),key,','need(verify(null,proof({...m,version:"mismatch"}),key,'),'更新签名或版本号无效']
]
for(const [name,entry,filter,mutation,reason] of cases){
 await run(entry);await run(entry,filter,mutation,reason);await run(entry)
 console.log('PASS green-red-green',name)
}
