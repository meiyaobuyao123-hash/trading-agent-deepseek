// Runs outside both app bundles. The native host selects a signed release, never a user URL.
import fs from 'node:fs'
import path from 'node:path'
import {createHash} from 'node:crypto'
import {spawn,execFileSync} from 'node:child_process'
import {fileURLToPath} from 'node:url'
import {DatabaseSync} from 'node:sqlite'
import {setTimeout as wait} from 'node:timers/promises'
const id='com.wenruiwei.tradingagent.deepseek'
const app='/Applications/MoneyAgent.app'
const run=(exe,...args)=>execFileSync(exe,args,{encoding:'utf8',timeout:90000,stdio:['ignore','pipe','ignore']}).trim()
function check(ok){if(!ok)throw Error('校验未通过')}
function owned(p){const s=fs.lstatSync(p);check(s.uid===process.getuid()&&s.isDirectory()&&fs.realpathSync(p)===p&&!(s.mode&0o077))}
function inventory(p,files=[]){
 for(const d of fs.readdirSync(p,{withFileTypes:true})){
  const f=path.join(p,d.name)
  if(d.isDirectory())inventory(f,files)
  else if(d.isFile()||d.isSymbolicLink())files.push([f,fs.lstatSync(f).size])
 }
 return files
}
function copy(p,q){
 check(!fs.existsSync(q))
 run('/usr/bin/ditto',p,q)
 const list=f=>JSON.stringify(inventory(f).map(([n,s])=>[n.slice(f.length),s]).sort())
 check(list(p)===list(q))
}
function plist(p,k){return run('/usr/libexec/PlistBuddy','-c','Print '+k,p+'/Contents/Info.plist')}
function verify(p,v){
 check(!fs.lstatSync(p).isSymbolicLink()&&plist(p,'CFBundleIdentifier')===id&&plist(p,'CFBundleShortVersionString')===v)
 run('/usr/bin/codesign','--verify','--strict',p)
}
export function counters(root){
 const p=root+'/trading/execution/trade.db'
 if(!fs.existsSync(p))return [0,0,0]
 const st=fs.lstatSync(p)
 check(st.isFile()&&st.nlink===1&&st.uid===process.getuid()&&fs.realpathSync(p)===p)
 const db=new DatabaseSync(p,{readOnly:true})
 try{
  db.exec('PRAGMA trusted_schema=OFF;PRAGMA query_only=ON')
  check(db.prepare('PRAGMA quick_check').get().quick_check==='ok')
  for(const [table,columns] of Object.entries({grants:'id,body,stopped',orders:'id,strategy,stamp,body',fills:'id,cumulative,qty,cost,fee,at',audit:'seq,at,ref,event',prefs:'id,body',daily:'day,bucket,loss'}))db.prepare('SELECT '+columns+' FROM '+table+' LIMIT 0')
  return ['orders','fills','grants'].map(t=>db.prepare('SELECT count(*) n FROM '+t).get().n)
 }finally{db.close()}
}
export function restoreData(work,data){
 const old=counters(work+'/before'),latest=counters(data)
 check(latest.every((n,i)=>n>=old[i]))
 const restored=work+'/restored'
 copy(work+'/before',restored)
 const sub='/trading/execution'
 if(fs.existsSync(restored+sub))fs.renameSync(restored+sub,work+'/old-ledger')
 if(fs.existsSync(data+sub)){
  check(fs.realpathSync(data+sub)===data+sub)
  copy(data+sub,restored+sub)
 }
 check(String(counters(restored))===String(latest))
 fs.renameSync(data,work+'/after')
 try{fs.renameSync(restored,data)}catch(e){fs.renameSync(work+'/after',data);throw e}
}
export async function validateImage(dmg,sha,size){
 const s=fs.lstatSync(dmg)
 check(s.isFile()&&s.uid===process.getuid()&&s.size===size&&s.nlink===1&&fs.realpathSync(dmg)===dmg)
 const h=createHash('sha256')
 for await(const bytes of fs.createReadStream(dmg))h.update(bytes)
 check(h.digest('hex')===sha)
}
export async function watch({launch,probe,restore,timeout=120000}){
 const child=launch()
 let ended=false
 child.once('exit',()=>{ended=true});child.once('error',()=>{ended=true})
 const deadline=performance.now()+timeout
 while(!ended&&performance.now()<deadline){
  await wait(250)
  if(!ended&&probe()){child.unref();return true}
 }
 if(!ended){
  child.kill('SIGTERM')
  for(let n=0;n<120&&!ended;n++)await wait(250)
 }
 check(ended)
 await restore()
 return false
}
// Only completed private updater snapshots belong to this retention policy.
export function archiveOlder(parent,trash){
 const snapshots=fs.readdirSync(parent).flatMap(name=>{
  const prefix=id+'.update-'
  if(!name.startsWith(prefix)||!/^\d{13}-\d+$/.test(name.slice(prefix.length)))return []
  const dir=path.join(parent,name)
  try{
   owned(dir)
   for(const item of ['before','previous.app'])if(!fs.lstatSync(path.join(dir,item)).isDirectory())return []
   if(!fs.lstatSync(dir+'/accepted').isFile())return []
   return [name]
  }catch{return []}
 }).sort().reverse()
 for(const name of snapshots.slice(3)){
  const dest=path.join(trash,name)
  if(!fs.existsSync(dest))fs.renameSync(path.join(parent,name),dest)
 }
}
async function main(){
 process.umask(0o077)
 const [parent,v,old,sha,size]=process.argv.slice(2)
 const work=path.dirname(fileURLToPath(import.meta.url)),data=path.join(path.dirname(work),id)
 const flag=data+'/trading/install-pending',dmg=data+'/license-v3/'+sha+'.dmg'
 check(process.platform==='darwin'&&/^[1-9]\d+$/.test(parent)&&/^[a-f0-9]{64}$/.test(sha)&&/^\d+\.\d+\.\d+$/.test(v))
 check(v.localeCompare(old,'en',{numeric:true})>0&&/\.update-\d+-\d+$/.test(work))
 owned(work);owned(data);owned(data+'/trading')
 check(fs.realpathSync(process.execPath)===work+'/node')
 verify(app,old)
 await validateImage(dmg,sha,Number(size))
 const space=fs.statfsSync(work)
 const bytes=[app,data].flatMap(x=>inventory(x)).reduce((a,b)=>a+b[1],0)
 const short=Math.ceil((2*bytes+3*1024**3-space.bavail*space.bsize)/1024**2)
 if(short>0){process.stdout.write('space '+short+'\n');return}
 process.stdout.write('prepared\n')
 for(let i=0;i<120;i++){
  try{process.kill(+parent,0)}catch(e){check(e.code==='ESRCH');break}
  check(i<119);await wait(250)
 }
 check(fs.existsSync(work+'/go'))
 const prep=work+'/MoneyAgent.app', mnt=work+'/volume', backup=work+'/previous.app'
 let swapped=false
 const reopen=()=>run('/usr/bin/open',app)
 try{
  fs.mkdirSync(mnt)
  run('/usr/bin/hdiutil','attach','-nobrowse','-readonly','-mountpoint',mnt,dmg)
  try{verify(mnt+'/MoneyAgent.app',v);copy(mnt+'/MoneyAgent.app',prep);verify(prep,v)}
  finally{run('/usr/bin/hdiutil','detach',mnt)}
  verify(app,old)
  check(fs.statSync(work).dev===fs.statSync(app).dev)
  copy(data,work+'/before')
  check(String(counters(data))===String(counters(work+'/before')))
  fs.writeFileSync(flag,work,{flag:'wx'})
  try{
   fs.renameSync(app,backup)
   try{fs.renameSync(prep,app);swapped=true}catch(e){fs.renameSync(backup,app);throw e}
  }catch(e){fs.renameSync(flag,work+'/aborted');throw e}
  const binary=plist(app,'CFBundleExecutable')
  check(/^[\w.-]+$/.test(binary))
  const ok=await watch({
   launch:()=>spawn(app+'/Contents/MacOS/'+binary,[],{detached:true,stdio:'ignore',cwd:'/',env:process.env}),
   probe:()=>fs.existsSync(work+'/healthy'),
   restore:async()=>{
    restoreData(work,data)
    fs.renameSync(app,work+'/rejected.app')
    fs.renameSync(backup,app)
    verify(app,old)
    reopen()
   }
  })
  if(ok){
   fs.renameSync(flag,work+'/accepted')
   try{
    const trash=path.join(process.env.HOME,'.Trash')
    owned(trash)
    archiveOlder(path.dirname(work),trash)
   }catch{fs.writeFileSync(work+'/retention-pending','历史更新快照未移入废纸篓，请检查权限')}
  }
  fs.writeFileSync(work+'/result',ok?'更新成功':'已退回')
 }catch(e){if(!swapped&&fs.existsSync(app))reopen();throw e}
}
if(process.argv[1]===fileURLToPath(import.meta.url))main().catch(()=>{process.exitCode=1})

