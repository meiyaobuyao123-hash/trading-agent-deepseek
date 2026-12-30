import test from 'node:test'
import a from 'node:assert/strict'
import {generateKeyPairSync,sign} from 'node:crypto'
import {join} from 'node:path'
import {spawnSync} from 'node:child_process'
import {tmpdir} from 'node:os'
import {fileURLToPath} from 'node:url'
import {mkdirSync,mkdtempSync,writeFileSync,readFileSync,realpathSync,rmSync} from 'node:fs'
import {Transaction,hash,validate,proof,checkSpace} from '../license/recovery.mjs'
const old={bundle:'test.licensetest',version:'0.12.0'}
const bytes=Buffer.from('simulated application')
const pair=generateKeyPairSync('ed25519')
function manifest(version='0.12.1'){
 const m={bundle:old.bundle,version,sha:hash(bytes),size:bytes.length}
 return {...m,signature:sign(null,proof(m),pair.privateKey).toString('base64url')}
}
function fixture(){
 const dir=mkdtempSync(join(realpathSync(tmpdir()),'moneyagent-upgrade-'))
 writeFileSync(join(dir,'.synthetic'),'')
 for(const n of ['app','data'])mkdirSync(join(dir,n))
 writeFileSync(join(dir,'app/version'),'0.12.0')
 writeFileSync(join(dir,'data/orders'),'one protected position')
 return dir
}
const read=start=>({start,total:bytes.length,bytes:bytes.subarray(start,start+5)})
const checks={apple:()=>true,consent:()=>true,pauseAndReconcile:()=>true,expanded:100,current:20,data:50,
 unpack:(_,dir)=>{mkdirSync(dir);writeFileSync(join(dir,'version'),'0.12.1')},installedSignature:(_,m)=>m.version==='0.12.1'}
async function upgrade(dir,point){
 const tx=new Transaction(dir,s=>{if(s===point)process.kill(process.pid,'SIGKILL')})
 const m=manifest()
 await tx.acquire(m,old,pair.publicKey,read)
 await tx.apply(m,old,pair.publicKey,checks)
 return tx
}
if(process.argv[2]==='--child'){
 await upgrade(process.argv[3],process.argv[4])
 process.exit(13)
}
test('更新包签名、版本绑定、完整性及磁盘水位',()=>{
 const m=manifest()
 validate(m,old,pair.publicKey,bytes)
 for(const wrong of [{...m,signature:'invalid'},{...m,version:'0.12.2'},manifest('0.11.0'),manifest('0.12.0'),{...m,bundle:'wrong'}])
  a.throws(()=>validate(wrong,old,pair.publicKey,bytes))
 const bad=Buffer.from(bytes);bad[2]^=1;a.throws(()=>validate(m,old,pair.publicKey,bad))
 a.throws(()=>checkSpace(1073741824,1,1,1,1))
})
test('网络中断、续传偏移与暂停失败不执行替换',async()=>{
 const dir=fixture(),tx=new Transaction(dir),m=manifest()
 try{
  await a.rejects(tx.acquire(m,old,pair.publicKey,n=>{if(n>5)throw Error('断线');return read(n)}))
  await a.rejects(tx.acquire(m,old,pair.publicKey,()=>read(0)))
  const seen=[];await tx.acquire(m,old,pair.publicKey,n=>{seen.push(n);return read(n)})
  a.equal(seen[0],10)
  for(const field of ['apple','consent','pauseAndReconcile'])await a.rejects(tx.apply(m,old,pair.publicKey,{...checks,[field]:()=>false}))
  a.equal(readFileSync(join(dir,'app/version'),'utf8'),old.version)
 }finally{rmSync(dir,{recursive:true})}
})
test('两分钟未就绪恢复，成功不退回',async()=>{
 for(const ready of [true,false]){
  const dir=fixture()
  try{const tx=await upgrade(dir)
   const flags={readable:true,migrated:true,broker:true,license:true,reconciled:true}
   a.throws(()=>tx.confirm({...flags,broker:false}))
   if(ready)tx.confirm(flags)
   else{writeFileSync(join(dir,'data/orders'),'failed migration');a.equal(tx.recover(),'waiting')}
   a.equal(tx.recover(Date.now()+120001),ready?'ready':'restored')
   a.equal(readFileSync(join(dir,'data/orders'),'utf8'),'one protected position')
   a.equal(readFileSync(join(dir,'app/version'),'utf8'),ready?'0.12.1':'0.12.0')
  }finally{rmSync(dir,{recursive:true})}
 }
})
test('更新 50 次随机强制中断 seed 20261230',()=>{
 const points=['download','chunk','verified','backup','copied-app','copied-data','replace','moved','replaced','first']
 let seed=20261230
 for(let i=0;i<50;i++){
  const dir=fixture()
  try{
   const point=points[i<points.length?i:(seed=seed*16807%2147483647)%points.length]
   const proc=spawnSync(process.execPath,[fileURLToPath(import.meta.url),'--child',dir,point],{timeout:12000})
   a.equal(proc.signal,'SIGKILL',point)
   const tx=new Transaction(dir);tx.recover(Date.now()+120001);tx.recover(Date.now()+120001)
   a.equal(readFileSync(join(dir,'app/version'),'utf8'),old.version)
   a.equal(readFileSync(join(dir,'data/orders'),'utf8'),'one protected position')
  }finally{rmSync(dir,{recursive:true})}
 }
})
test('中断于复制后可再次更新，快照损坏拒绝恢复',async()=>{
 const dir=fixture()
 const first=new Transaction(dir,s=>{if(s==='copied-app')throw Error('模拟断电')})
 const m=manifest()
 await first.acquire(m,old,pair.publicKey,read)
 await a.rejects(first.apply(m,old,pair.publicKey,checks),/模拟断电/)
 a.equal(first.recover(),'unchanged')
 const tx=await upgrade(dir)
 writeFileSync(join(dir,'snapshot/data/orders'),'damaged')
 a.throws(()=>tx.recover(Date.now()+121000),/损坏/)
 a.equal(readFileSync(join(dir,'data/orders'),'utf8'),'one protected position')
 rmSync(dir,{recursive:true})
})

test('模拟磁盘写满与重启，替换前保留原数据，恢复后可继续',async()=>{
 for(const step of ['chunk','copied-data','replace']){
  const dir=fixture()
  try{
   const tx=new Transaction(dir,phase=>{
    if(phase===step)throw Object.assign(new Error('disk full'),{code:'ENOSPC'})
   })
   const m=manifest()
   await a.rejects(async()=>{
    await tx.acquire(m,old,pair.publicKey,read)
    await tx.apply(m,old,pair.publicKey,checks)
   },{code:'ENOSPC'})
   const restarted=new Transaction(dir)
   restarted.recover()
   a.equal(readFileSync(join(dir,'app/version'),'utf8'),old.version)
   a.equal(readFileSync(join(dir,'data/orders'),'utf8'),'one protected position')
   if(step!=='replace'){
    const offsets=[]
    await restarted.acquire(m,old,pair.publicKey,n=>{offsets.push(n);return read(n)})
    if(step==='chunk')a.equal(offsets[0],5)
    await restarted.apply(m,old,pair.publicKey,checks)
    a.equal(restarted.state().stage,'first')
    a.equal(restarted.recover(restarted.state().deadline),'restored')
   }
  }finally{rmSync(dir,{recursive:true})}
 }
})
test('模拟关机后跨时区启动，睡眠超过两分钟不重复恢复',async()=>{
 const dir=fixture()
 try{
  const tx=await upgrade(dir)
  const deadline=tx.state().deadline
  a.equal(tx.recover(deadline-1),'waiting')
  const mod=new URL('../license/recovery.mjs',import.meta.url).href
  for(const zone of ['Pacific/Auckland','America/New_York']){
   const child=spawnSync(process.execPath,['--input-type=module','-e',
     'import {Transaction} from '+JSON.stringify(mod)+';const t=new Transaction(process.argv[1]);console.log(t.recover(Number(process.argv[2])))',
     dir,String(deadline+8*3600000)],{env:{PATH:'/usr/bin:/bin',TMPDIR:tmpdir(),LANG:'en_US.UTF-8',TZ:zone},timeout:6000})
   a.equal(child.status,0)
   a.equal(child.stdout.toString().trim(),'restored')
   a.equal(readFileSync(join(dir,'app/version'),'utf8'),old.version)
   a.equal(readFileSync(join(dir,'data/orders'),'utf8'),'one protected position')
  }
 }finally{rmSync(dir,{recursive:true})}
})
test('无效目标在第一次取分片前拒绝，不能保存旧版或其他产品',async()=>{
 const dir=fixture()
 try{
  const tx=new Transaction(dir)
  let requests=0
  for(const [m,exp] of [[manifest('0.12.0'),old],[manifest('00.12.1'),old],[manifest(),{...old,bundle:'other'}]]){
   await a.rejects(tx.acquire(m,exp,pair.publicKey,n=>{requests++;return read(n)}))
  }
  a.equal(requests,0)
  a.equal(tx.state().stage,'idle')
 }finally{rmSync(dir,{recursive:true})}
})
test('拒绝下载目录中的链接，不跟随或改写其他对象',async()=>{
 const dir=fixture()
 try{
  const m=manifest(),tx=new Transaction(dir)
  const {symlinkSync}=await import('node:fs')
  const p=join(dir,'existing')
  writeFileSync(p,bytes);symlinkSync(p,join(dir,m.sha+'.part'))
  await a.rejects(tx.acquire(m,old,pair.publicKey,read),/分片/)
  a.deepEqual(readFileSync(p),bytes)
 }finally{rmSync(dir,{recursive:true})}
})
