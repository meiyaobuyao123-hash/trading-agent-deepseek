// 受限的离线更新事务。不会操作 /Applications 或读取当前用户的数据目录。
// 调用者必须单独完成 Apple 签名校验及原生授权；不能把服务器返回值当作执行命令。
import {constants,readFileSync,writeFileSync,lstatSync,mkdirSync,cpSync,realpathSync,renameSync,existsSync,openSync,closeSync,fsyncSync,statfsSync,readdirSync} from 'node:fs'
import {createHash,randomUUID,verify} from 'node:crypto'
import {join,resolve} from 'node:path'
const need=(ok,msg)=>{if(!ok)throw new Error(msg)}
export const hash=b=>createHash('sha256').update(b).digest('hex')
function ver(v){
 need(/^(?:0|[1-9]\d{0,4})(?:\.(?:0|[1-9]\d{0,4})){2}$/.test(v),'版本无效')
 return v.split('.').reduce((s,n)=>s*100000+Number(n),0)
}
export function proof(m){
 return Buffer.from(['MoneyAgent/update/v2',m.bundle,m.version,String(m.size),m.sha].join('\n'))
}
function target(m,expected,key){
 need(Number.isSafeInteger(m.size)&&m.size>0&&m.size<=1500000000&&/^[a-f0-9]{64}$/.test(m.sha),'大小或摘要无效')
 need(m.bundle===expected.bundle&&ver(m.version)>ver(expected.version),'拒绝其他产品或较旧版本')
 need(verify(null,proof(m),key,Buffer.from(m.signature,'base64url')),'更新签名或版本号无效')
}
function partial(file){
 const stat=lstatSync(file,{throwIfNoEntry:false})
 if(!stat)return Buffer.alloc(0)
 need(stat.isFile()&&stat.nlink===1&&stat.uid===process.getuid()&&stat.size<=1500000000,'拒绝异常分片')
 return readFileSync(file,{flag:constants.O_RDONLY | constants.O_NOFOLLOW})
}
export function validate(m,expected,key,b){
 target(m,expected,key)
 need(m.size===b.length&&hash(b)===m.sha,'文件校验错误')
}
export function checkSpace(free,download,expanded,current,data){
 need([free,download,expanded,current,data].every(x=>Number.isSafeInteger(x)&&x>=0),'大小无效')
 need(free>=download+expanded+current+data+1073741824,'磁盘空间不足，请保留至少 1 GB 余量')
}
export function inventory(dir){
 const list=[]
 function walk(p,n){
  const st=lstatSync(p)
  need(!st.isSymbolicLink(),'拒绝符号链接')
  if(st.isDirectory()){for(const child of readdirSync(p).sort())walk(join(p,child),n+'/'+child)}
  else{need(st.isFile()&&st.nlink===1,'文件类型不受支持');list.push([n,st.size,hash(readFileSync(p))])}
 }
 walk(dir,'')
 return JSON.stringify(list)
}
function persist(file,b){
 const tmp=file+'.'+randomUUID()
 writeFileSync(tmp,b,{flag:'wx',mode:0o600})
 const fd=openSync(tmp,'r')
 try{fsyncSync(fd)}finally{closeSync(fd)}
 renameSync(tmp,file)
}
export class Transaction {
 constructor(dir,hook=()=>{}){
  this.root=resolve(dir)
  need(this.root===realpathSync(dir)&&this.root.startsWith(realpathSync(process.env.TMPDIR||'/tmp')+'/moneyagent-upgrade-')&&
   lstatSync(dir).uid===process.getuid()&&(lstatSync(dir).mode&511)===448&&existsSync(join(dir,'.synthetic')),'仅允许本次隔离演练')
  this.hook=hook
 }
 path(n){return join(this.root,n)}
 stage(stage,fields={}){
  persist(this.path('progress'),JSON.stringify({stage,...fields}))
  this.hook(stage)
 }
 state(){return existsSync(this.path('progress'))?JSON.parse(readFileSync(this.path('progress'))):{stage:'idle'}}
 async acquire(m,expected,key,request){
  target(m,expected,key)
  const file=this.path(m.sha+'.part')
  let chunk=partial(file)
  need(chunk.length<=m.size,'分片长度异常')
  while(chunk.length<m.size){
   this.stage('download',{received:chunk.length,total:m.size})
   const r=await request(chunk.length)
   need(r.total===m.size&&r.start===chunk.length&&r.bytes.length>0&&r.bytes.length<=m.size-chunk.length,'续传范围不符')
   chunk=Buffer.concat([chunk,r.bytes]);persist(file,chunk);this.hook('chunk')
  }
  validate(m,expected,key,chunk)
  this.stage('verified',{sha:m.sha})
  return chunk
 }
 async apply(m,expected,key,checks){
  need(this.state().stage==='verified','尚未验签')
  target(m,expected,key)
  need(this.state().sha===m.sha,'更新包与已下载版本不一致')
  const b=partial(this.path(m.sha+'.part'))
  validate(m,expected,key,b)
  need(await checks.apple(b,m.bundle,m.version),'应用签名未通过')
  need(await checks.consent(),'未确认暂停策略')
  const free=statfsSync(this.root)
  checkSpace(free.bavail*free.bsize,m.size,checks.expanded,checks.current,checks.data)
  need(await checks.pauseAndReconcile(),'暂停或对账失败')
  this.stage('backup')
  const dir=this.path('snapshot')
  const manifest={}
  mkdirSync(dir,{mode:0o700})
  for(const n of ['app','data']){
   const path=this.path(n),copy=join(dir,n)
   const actual=inventory(path)
   cpSync(path,copy,{recursive:true,errorOnExist:true,force:false})
   need(inventory(copy)===actual,'备份核对失败')
   manifest[n]=actual
   this.hook('copied-'+n)
  }
  persist(this.path('snapshot-index'),JSON.stringify(manifest))
  const newApp=this.path('candidate')
  await checks.unpack(b,newApp)
  need(await checks.installedSignature(newApp,m),'签名和版本不一致')
  this.stage('replace')
  renameSync(this.path('app'),this.path('old'));this.hook('moved')
  renameSync(newApp,this.path('app'));this.hook('replaced')
  this.stage('first',{deadline:Date.now()+120000})
 }
 confirm({readable,migrated,broker,license,reconciled}){
  const s=this.state()
  need(s.stage==='first'&&Date.now()<=s.deadline&&[readable,migrated,broker,license,reconciled].every(x=>x===true),'新版自检未完成')
  this.stage('ready')
 }
 recover(now=Date.now()){
  const s=this.state()
  if(s.stage==='ready'||s.stage==='restored')return s.stage
  if(s.stage==='first'&&now<s.deadline)return 'waiting'
  if(s.stage==='backup'){
   for(const item of ['snapshot','candidate','snapshot-index']){
    const p=this.path(item)
    if(existsSync(p))renameSync(p,this.path('incomplete-'+randomUUID()))
   }
   this.stage('idle')
   return 'unchanged'
  }
  if(!['first','replace','recovering'].includes(s.stage))return 'unchanged'
  const expected=JSON.parse(readFileSync(this.path('snapshot-index'),'utf8'))
  for(const n of ['app','data'])need(inventory(this.path('snapshot/'+n))===expected[n],'拒绝从损坏的快照恢复')
  this.stage('recovering')
  for(const n of ['app','data']){
   const live=this.path(n),src=this.path('snapshot/'+n),fallback=this.path('failed-'+n)
   if(existsSync(live)&&inventory(live)===inventory(src))continue
   const copy=this.path(randomUUID())
   cpSync(src,copy,{recursive:true})
   need(inventory(copy)===inventory(src),'拒绝从损坏的快照恢复')
   if(existsSync(live)){need(!existsSync(fallback),'已有失败版本，保留现场');renameSync(live,fallback)}
   renameSync(copy,live)
   need(inventory(live)===inventory(src),'恢复核对失败')
  }
  this.stage('restored')
  return 'restored'
 }
}
