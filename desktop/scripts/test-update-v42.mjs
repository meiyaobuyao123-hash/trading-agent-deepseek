import test from 'node:test'
import assert from 'node:assert/strict'
import {readdirSync,mkdtempSync,realpathSync,mkdirSync,readFileSync,writeFileSync,rmSync,appendFileSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {DatabaseSync} from 'node:sqlite'
import {spawn} from 'node:child_process'
import {createHash} from 'node:crypto'
import {archiveOlder,validateImage,watch,counters,restoreData} from '../license/install-update.mjs'
function tmp(t){
 const dir=mkdtempSync(realpathSync(tmpdir())+'/ma17-')
 t.after(()=>rmSync(dir,{recursive:true,force:true}))
 return dir
}
function populate(p,rows){
 const dir=p+'/trading/execution'
 mkdirSync(dir,{recursive:true})
 const db=new DatabaseSync(dir+'/trade.db')
 db.exec('CREATE TABLE orders(id,strategy,stamp,body);CREATE TABLE fills(id,cumulative,qty,cost,fee,at);CREATE TABLE grants(id,body,stopped);CREATE TABLE audit(seq,at,ref,event);CREATE TABLE prefs(id,body);CREATE TABLE daily(day,bucket,loss)')
 for(let i=1;i<=rows;i++)db.prepare('INSERT INTO orders(id) VALUES(?)').run(i)
 db.close()
}
test('实际助手拒绝中断或被替换的文件，续传完整后才就绪',async t=>{
 const dir=tmp(t),file=dir+'/test.dmg',digest=createHash('sha256').update('firstsecond').digest('hex')
 writeFileSync(file,'first')
 await assert.rejects(validateImage(file,digest,11))
 appendFileSync(file,'second')
 await validateImage(file,digest,11)
 await assert.rejects(validateImage(file,'0'.repeat(64),11))
 writeFileSync(file,'firstSECOND')
 await assert.rejects(validateImage(file,digest,11))
})
test('新版启动后退出，旧设置恢复，新的交易账本前移，旧账本单独保留',async t=>{
 const dir=tmp(t),data=dir+'/active'
 populate(dir+'/before',1);populate(data,3)
 writeFileSync(dir+'/before/settings','old');writeFileSync(data+'/settings','new')
 const ok=await watch({launch:()=>spawn(process.execPath,['-e','process.exit(8)']),probe:()=>false,restore:()=>restoreData(dir,data),timeout:3000})
 assert.equal(ok,false)
 assert.deepEqual(counters(data),[3,0,0])
 assert.deepEqual(counters(dir+'/before'),[1,0,0])
 assert.equal(readFileSync(data+'/settings','utf8'),'old')
 assert.equal(readFileSync(dir+'/after/settings','utf8'),'new')
})
test('账本倒退时拒绝覆盖，不删除任一数据目录',t=>{
 const dir=tmp(t)
 populate(dir+'/before',4);populate(dir+'/active',2)
 assert.throws(()=>restoreData(dir,dir+'/active'))
 assert.deepEqual(counters(dir+'/active'),[2,0,0])
 assert.deepEqual(counters(dir+'/before'),[4,0,0])
})
test('就绪超时先等子进程退出，恢复且仅一次',async()=>{
 let n=0,child
 const ok=await watch({launch:()=>child=spawn(process.execPath,['-e','setTimeout(()=>{},5000)']),probe:()=>false,restore:()=>{assert.equal(child.signalCode,'SIGTERM');n++},timeout:380})
 assert.equal(ok,false);assert.equal(n,1)
})
test('健康检查通过，不触发恢复',async()=>{
 const ok=await watch({launch:()=>spawn(process.execPath,['-e','setTimeout(()=>{},600)'],{stdio:'ignore'}),probe:()=>true,restore:()=>assert.fail(),timeout:3000})
 assert.equal(ok,true)
})

test('只把已成功更新的第 4 份及之前的完整备份移入废纸篓，不碰其他目录',t=>{
 const parent=tmp(t),trash=parent+'/trash'
 mkdirSync(trash,{mode:0o700})
 const names=Array.from({length:6},(_,i)=>'com.wenruiwei.tradingagent.deepseek.update-'+(1800000000000+i)+'-1')
 for(const [i,n] of names.entries()){
  for(const s of ['','/previous.app','/before'])mkdirSync(parent+'/'+n+s,{mode:0o700})
  if(i!==0)writeFileSync(parent+'/'+n+'/accepted','ok')
 }
 archiveOlder(parent,trash)
 assert.deepEqual(readdirSync(trash).sort(),names.slice(1,3))
 assert.deepEqual(readdirSync(parent).sort(),[names[0],...names.slice(3),'trash'])
})
