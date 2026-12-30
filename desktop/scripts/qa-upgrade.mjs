// Exercise actual ad-hoc macOS signatures and the watchdog on disposable stand-ins only.
import {generateKeyPairSync,sign} from 'node:crypto'
import {fileURLToPath} from 'node:url'
import {join} from 'node:path'
import {tmpdir} from 'node:os'
import {spawn,execFileSync} from 'node:child_process'
import {once} from 'node:events'
import {existsSync,mkdirSync,mkdtempSync,readFileSync,writeFileSync,realpathSync,rmSync} from 'node:fs'
import {Transaction,proof,hash,inventory} from '../license/recovery.mjs'
import assert from 'node:assert/strict'
process.umask(0o077)
const appId=JSON.parse(readFileSync(new URL('../src-tauri/tauri.conf.json',import.meta.url),'utf8')).identifier
assert.match(appId,/^([a-zA-Z0-9-]+\.)+licensetest$/)
const dir=mkdtempSync(join(realpathSync(tmpdir()),'moneyagent-upgrade-'))
const at=(...p)=>join(dir,...p)
writeFileSync(at('.synthetic'),'')
const signer=generateKeyPairSync('ed25519')
function make(name,v,exit){
 const bin=at(name,'Contents/MacOS')
 mkdirSync(bin,{recursive:true})
 writeFileSync(at(name,'Contents/Info.plist'),'<plist version="1.0"><dict><key>CFBundlePackageType</key><string>APPL</string><key>CFBundleExecutable</key><string>probe</string><key>CFBundleIdentifier</key><string>'+appId+'</string><key>CFBundleShortVersionString</key><string>'+v+'</string></dict></plist>')
 execFileSync('/usr/bin/xcrun',['clang','-x','c','-','-o',join(bin,'probe')],{input:'int main(){return '+exit+';}'})
 execFileSync('/usr/bin/codesign',['--sign','-','--force','--timestamp=none',at(name)],{stdio:'pipe'})
 execFileSync('/usr/bin/codesign',['--verify','--strict',at(name)])
}
let done=false
try{
 make('app','0.13.0',0);make('broken','0.13.1',19)
 mkdirSync(at('data'))
 writeFileSync(at('data/orders'),JSON.stringify({protected:true,fills:['first'],position:1}))
 const before=['app','data'].map(n=>inventory(at(n)))
 const data=execFileSync('/usr/bin/tar',['-C',at('broken'),'-cf','-','.'],{env:{COPYFILE_DISABLE:'1'}})
 const m={bundle:appId,version:'0.13.1',size:data.length,sha:hash(data)}
 m.signature=sign(null,proof(m),signer.privateKey).toString('base64url')
 const old={bundle:appId,version:'0.13.0'},tx=new Transaction(dir)
 let offset=0
 await assert.rejects(tx.acquire(m,old,signer.publicKey,n=>{if(n)throw Error('模拟中断');return {start:0,total:m.size,bytes:data.subarray(0,100)}}))
 await tx.acquire(m,old,signer.publicKey,n=>{offset=n;return {start:n,total:m.size,bytes:data.subarray(n)}})
 assert.equal(offset,100)
 const verify=(p,v)=>{
  execFileSync('/usr/bin/codesign',['--verify','--strict',p])
  for(const [k,val] of [['CFBundleIdentifier',appId],['CFBundleShortVersionString',v]]){
   assert.equal(execFileSync('/usr/bin/plutil',['-extract',k,'raw','-o','-',join(p,'Contents/Info.plist')],{encoding:'utf8'}).trim(),val)
  }
  return true
 }
 await tx.apply(m,old,signer.publicKey,{
  apple:b=>b.equals(data)&&verify(at('broken'),m.version),
  consent:()=>true,expanded:1024000,current:1024000,data:2048,
  pauseAndReconcile:()=>inventory(at('data'))===before[1],
  unpack:(b,out)=>{mkdirSync(out);execFileSync('/usr/bin/tar',['-C',out,'-xf','-'],{input:b})},
  installedSignature:p=>verify(p,m.version)
 })
 const start=performance.now()
 const helper=spawn(process.execPath,[fileURLToPath(new URL('../license/watchdog.mjs',import.meta.url)),dir],{stdio:['ignore','inherit','inherit']})
 const ended=once(helper,'exit')
 writeFileSync(at('data/orders'),'unfinished')
 const bad=spawn(at('app/Contents/MacOS/probe'),[],{stdio:'ignore'})
 assert.equal((await once(bad,'exit'))[0],19)
 assert.equal((await ended)[0],0)
 const elapsed=performance.now()-start
 assert.ok(elapsed>=119900&&elapsed<125000)
 assert.equal(tx.state().stage,'restored')
 verify(at('app'),'0.13.0')
 assert.deepEqual(['app','data'].map(n=>inventory(at(n))),before)
 execFileSync(at('app/Contents/MacOS/probe'))
 assert.ok(existsSync(at('failed-data')))
 console.log('PASS stand-in local signature, resume, independent watchdog and old image restart',Math.round(elapsed),'ms')
 done=true
}finally{if(done)rmSync(dir,{recursive:true})}
