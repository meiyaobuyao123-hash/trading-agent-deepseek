// Test only public data types on two fresh, synthetic copies. Never start a packaged broker.
import assert from 'node:assert/strict'
import {randomUUID} from 'node:crypto'
import {cpSync,mkdirSync,realpathSync} from 'node:fs'
import {join} from 'node:path'
import {pathToFileURL} from 'node:url'
import {isolatedRun,desktop,releaseRuntime} from '../../../trading-core/scripts/deepseek-run.mjs'

const root=isolatedRun(false,true)
assert.equal(realpathSync(process.cwd()),root)
const library=async runtime=>(await import(pathToFileURL(join(runtime,
  'trading/node_modules/@trading-agent/trading-core/dist/core.js')))).FileRepository
const Current=await library(releaseRuntime)
for(const version of ['0.2.0','0.2.2-task15']){
  const Legacy=await library(join(desktop,'dist',version,'DeepSeek Trading Agent.app/Contents/Resources/runtime'))
  const dir=join(root,'store-'+version)
  mkdirSync(dir,{mode:0o700})
  const saved=new Legacy(join(dir,'source'))
  const now=Date.now()
  const connection={id:randomUUID(),venue:'binance',environment:'test',kind:'spot',
    alias:'synthetic-'+version,state:'connected',createdAt:now,checkedAt:now,
    permission:{source:'binance_test_unverified',verified:false,withdraw:'unknown',checkedAt:now}}
  const expected={settings:{appearance:'dark'},connections:[connection],snapshots:[]}
  saved.save(expected)
  cpSync(join(dir,'source'),join(dir,'copy'),{recursive:true,errorOnExist:true,force:false})
  assert.deepEqual(new Current(join(dir,'copy')).load(),expected)
  console.log(version,'synthetic metadata and settings copy passed')
}
