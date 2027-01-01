"""Native, signed .licensetest harness and isolated platform servers. No production switch."""
import contextlib, json, os, plistlib, re, select, shutil, socket, subprocess as sp, sys, tempfile, time, uuid
from pathlib import Path
from decimal import Decimal
spot='--spot' in sys.argv
okx='--okx' in sys.argv
hl='--hyperliquid' in sys.argv
local=hl and spot
venue='hyperliquid' if hl else 'okx' if okx else 'binance'
if not __debug__:sys.exit(64)
os.umask(0o077)
desktop=Path(__file__).resolve().parents[1]
core=desktop.parents[1]/'trading-core'
q,site=map(lambda s:Path(s).resolve(strict=True),sys.argv[1:3])
assert re.fullmatch(r'/private/tmp/ma12\.[a-zA-Z0-9]{6}',str(q)) and (q/'.moneyagent-local-v2').is_file() and not q.stat().st_mode&0o077
src=desktop/'target/aarch64-apple-darwin/release/bundle/macos/MoneyAgent.app'
ident='com.wenruiwei.tradingagent.deepseek.licensetest'
funds=sys.argv[3:]==['--fund-cards']
if funds and os.getenv('MA_TEST_ISOLATED_SEED'):
 # The regular target may already have been replaced by the personal build.
 # Accept only a previously signed disposable trial under this QA root.
 src=Path(os.environ['MA_TEST_ISOLATED_SEED']).resolve(strict=True)
 assert src.parent.parent==q and src.parent.name.startswith('bundle-') and src.name=='MoneyAgent.app'
 sp.run(['codesign','--verify',src],check=True)
 assert (src/'Contents/Resources/runtime/trading/pinned/revision').read_text().strip()==sp.check_output(['git','rev-parse','installed/0.15.1'],cwd=core,text=True).strip()
info=plistlib.loads((src/'Contents/Info.plist').read_bytes())
assert info['CFBundleIdentifier']==ident
if funds:assert info['CFBundleShortVersionString']=='0.15.1'
for port in [41871,41872]:
 with socket.socket() as s:s.bind(('127.0.0.1',port))
node=shutil.which('node')
def run(cmd,cwd=desktop,timeout=50):
 r=sp.run(cmd,cwd=cwd,capture_output=True,timeout=timeout)
 if r.returncode:raise RuntimeError((Path(cmd[0]).name,r.returncode))
 return r.stdout
def log(*a):print(*a,flush=True)
def receive(p):
 assert select.select([p.stdout],[],[],8)[0], 'no server response'
 return json.loads(p.stdout.readline())
with contextlib.ExitStack() as clean:
 def serve(name):
  p=sp.Popen([node,core/'scripts'/name],stdin=sp.PIPE,stdout=sp.PIPE,bufsize=0,env={})
  def stop():
   p.stdin.close()
   try:p.wait(timeout=5)
   except sp.TimeoutExpired:p.terminate();p.wait(timeout=3)
  clean.callback(stop)
  return p,receive(p)['port']
 def rpc(p,op,**kw):
  p.stdin.write(json.dumps(dict(op=op,**kw)).encode()+b'\n')
  return receive(p)
 s,port=serve(venue+'-demo.mjs')
 def platform(op='status',**kw):
  state=rpc(s,op,**kw)
  if spot and 'spot' in state:
   v=state['spot']
   state.update(positions={'ETHUSDT':Decimal(v['coin'])-Decimal('2.5')},open=v['active']-int(v['locked']!='0'),protected=v['protections'],trades=v['count'])
  return state
 def flat():
  state=platform()
  qty=state['positions']['ETHUSDT']
  if not spot:return qty==0
  v=state['spot']
  return 0<=qty<Decimal('0.00002') and v['locked']=='0' and v['active']==0
 data=Path(tempfile.mkdtemp(prefix='run-',dir=q))
 trial=Path(tempfile.mkdtemp(prefix='bundle-',dir=q))
 bundle=trial/'MoneyAgent.app'
 run(['/bin/cp','-cR',src,bundle])
 app=bundle/'Contents'
 for source,name in [('trade-drive-qa.js','qa-driver.js'),('trade-chat-qa.mjs','qa-chat.mjs')]:
  js=(desktop/'scripts'/source).read_text()
  assert js.count('/*QA_SPOT*/false')==1 and js.count('/*QA_VENUE*/"binance"')==1
  if funds:
   assert js.count('/*QA_FUNDS*/false')==1
   js=js.replace('/*QA_FUNDS*/false','true')
  js=js.replace('/*QA_VENUE*/"binance"',json.dumps(venue))
  (app/'Resources'/name).write_text(js.replace('/*QA_SPOT*/false',json.dumps(spot)))
 binary=app/'MacOS/deepseek-harness-desktop'
 if sys.argv[3:]==['--incremental']:
  shutil.copy2(src.parents[2]/'deepseek-harness-desktop',binary)
 assert b'MA_ISOLATED_TRIAL' in binary.read_bytes() and b'runtime/gate-result' in binary.read_bytes() and b'qa-driver.js' in binary.read_bytes() and b'gateProgress' in (app/'Resources/qa-driver.js').read_bytes()
 runtime=app/'Resources/runtime'
 pin=runtime/'trading/pinned'
 helper=runtime/'license-helper'
 assert b'00000000-0000-1000-8000-0123456789AB' in helper.read_bytes() and b'SIMULATE_WALL_MS' in helper.read_bytes()
 assert not any(b in run(['/usr/bin/nm','-u',helper]) for b in (b'SecItem',b'IORegistryEntryCreateCFProperty'))
 mock=platform('fixture')
 if hl:
  assert re.fullmatch(r'0x[0-9a-f]{40}',mock['owner'])
  mock={'api':mock['owner'][2:],'secret':'0'*48}
 assert set(mock)==({'api','secret','passphrase'} if okx else {'api','secret'}) and all(re.fullmatch(r'[0-9a-f]{40,80}',v) for v in mock.values())
 if hl:mock['api']='0x'+mock['api']
 if '--programs' in sys.argv or funds:
  # Incremental test copy: same esbuild settings as scripts/build.mjs, no test defines.
  run(['node_modules/.bin/esbuild','integrations/public-broker.ts','--bundle','--format=esm','--platform=node','--target=node24','--outfile='+str(pin/'public-broker.mjs')],core)
 broker=pin/'trade-broker.mjs'
 if funds and os.getenv('MA_TEST_ISOLATED_SEED'):
  # Rebuild the unmodified bundled broker in the disposable clone before binding a fresh server.
  assert broker.resolve(strict=True).is_relative_to(trial) and broker.stat().st_nlink==1
  run(['node_modules/.bin/esbuild','integrations/trade-broker.ts','--bundle','--platform=node','--target=node24',
       '--format=esm','--minify-syntax','--outfile='+str(broker),'--define:LIVE_TRADING=true'],core)
 assert b'127.0.0.1' not in broker.read_bytes()
 run(['node_modules/.bin/esbuild','integrations/trade-broker.ts','--bundle','--platform=node','--target=node24',
      '--format=esm','--minify-syntax','--outfile='+str(broker),'--define:LIVE_TRADING=true',
      '--define:LOCAL_BINANCE_FIXTURE="http://127.0.0.1:'+str(port)+'"'],core)
 assert ('127.0.0.1:'+str(port)).encode() in broker.read_bytes()
 qa_id=uuid.uuid4().hex
 text=(core/'native/trade-helper.swift').read_text().replace('/Applications/MoneyAgent.app/Contents/',str(app).removeprefix('/private')+'/')
 text=text.replace('let ident = "com.wenruiwei.tradingagent.deepseek"',f'let ident = "{ident}"')
 text=text.replace('ident+".trade"',f'ident+".trade.qa.{qa_id}"')
 assert text.count(qa_id)==1 and text.count(ident)==1 and '/Applications/MoneyAgent' not in text
 # Only fabricated venue fields ever enter this QA helper. The parent and ACL checks are unchanged.
 text=text.replace('    guard alert.runModal()', '''
    DispatchQueue.main.asyncAfter(deadline: .now()+0.25) {
        if let input = field as? NSSecureTextField {
            input.stringValue=message.contains("口令") ? "'''+mock.get('passphrase','')+'''" : message.contains("Secret") ? "'''+mock['secret']+'''" : "'''+mock['api']+'''"
        }
        guard alert.window.isVisible else { fail(76) }
        alert.buttons.last?.performClick(nil)
    }
    guard alert.runModal()''')
 text=text.replace('func fail(_ status: Int32 = 65) -> Never { exit(status) }',
   'func trace(_ s:String){try? s.write(toFile:"'+str(data)+'/gate-helper",atomically:true,encoding:.utf8)}\nfunc fail(_ status: Int32 = 65) -> Never { trace(String(status));exit(status) }')
 text=text.replace('let fingerprint=trustedParent()', 'let fingerprint=trustedParent(); trace(operation)')
 text=text.replace('    add(slot,data)','    add(slot,data);trace("saved")')
 text=text.replace('        guard SecItemDelete(selector(slot) as CFDictionary)==errSecSuccess else { fail(70) }',
  '        guard SecItemDelete(selector(slot) as CFDictionary)==errSecSuccess,read(slot)==nil else { fail(70) };trace("forgotten")')
 # Preserve every code identity check, but report a field number rather than paths.
 guard=text.index('    guard parent>1,')
 stop=text.index('    return cd',guard)
 lines=text[guard:stop].replace('    guard ','',1).split(' else { fail(77) }')[0].splitlines()
 assert len(lines)==10
 text=text[:guard]+''.join(f'    guard {line.strip().rstrip(",")} else {{ fail({80+i}) }}\n' for i,line in enumerate(lines))+text[stop:]
 # A test-only cleanup mode can address exactly two synthetic entries for this random service.
 text=text.replace('guard CommandLine.arguments.count == 4', '''if CommandLine.arguments == [CommandLine.arguments[0],"cleanup-'''+qa_id+'''"] {
     for slot in ["'''+venue+'''.demo","parent-v1"] {
       let remove:[String:Any]=[kSecClass as String:kSecClassGenericPassword,kSecAttrService as String:"'''+ident+'''.trade.qa.'''+qa_id+'''",kSecAttrAccount as String:slot,kSecAttrSynchronizable as String:false,kSecUseAuthenticationUI as String:kSecUseAuthenticationUIFail]
       let r=SecItemDelete(remove as CFDictionary)
       guard r==errSecSuccess||r==errSecItemNotFound else {exit(70)}
     }
     exit(0)
 }
 guard CommandLine.arguments.count == 4''')
 swift=trial/'QA.swift'
 swift.write_text(text)
 exe=pin/'trade-helper'
 run(['xcrun','swiftc','-D','PERSONAL','-module-cache-path',desktop/'.build/clang',swift,'-o',exe])
 run(['codesign','--force','--sign','-',exe])
 run(['codesign','--force','--sign','-',bundle])
 run(['codesign','--verify',bundle])
 clean.callback(run,[exe,'cleanup-'+qa_id])
 run(['/bin/bash','scripts/experience.sh','smoke',q],site)
 clean.callback(run,['/bin/bash','scripts/experience.sh','stop',q],site)
 lic=data/'license';lic.mkdir(mode=0o700)
 env={'PATH':'/usr/bin:/bin','MA_ISOLATED_TRIAL':str(data),'LANG':'en_US.UTF-8'}
 payload=dict(op='activate',version='0.15.1',code=json.loads((q/'trial.json').read_bytes())['forever'])
 r=sp.run([helper,lic],input=json.dumps(payload).encode(),env=env,capture_output=True,timeout=15)
 assert r.returncode==0 and json.loads(r.stdout)['state']=='ACTIVE','isolated licence'
 log('PASS test licence, separate executable, synthetic venue',data.name)
 (data/'gate-local').touch()
 rt=data/'runtime'
 cmd=data/'gate-step'
 def read(p):
  try:return p.read_text().strip()
  except FileNotFoundError:return ''
 def wait(f,n,timeout=16):
  end=time.monotonic()+timeout
  while time.monotonic()<end:
   assert proc.poll() is None,'QA process exited'
   if f():return
   if n==5 and read(data/'gate-helper').isnumeric():break
   time.sleep(.12)
  log('TIMEOUT',n,'helper',read(data/'gate-helper'),'last step',read(rt/'gate-result'),'view',read(rt/'gate-status'),'model',read(rt/'mock-draft'),'chat',read(rt/'chat-status'),
    'recent paths',[(e['method'],e['path']) for e in platform()['events'][-4:]])
  raise AssertionError('gate '+str(n))
 def start():
  global proc
  cmd.write_text('0')
  pidfile=rt/'observed-pids'
  if pidfile.is_file():pidfile.rename(data/'before-restart')
  proc=sp.Popen([binary],cwd=trial,env=env,stdin=sp.DEVNULL,stdout=sp.DEVNULL,stderr=sp.DEVNULL)
  clean.callback(quit)
  wait(lambda:pidfile.exists(),'Harness',70)
  log('PASS isolated shell, harness and strategy ready')
 def quit():
  if proc.poll() is not None:return
  cmd.write_text('90')
  try:assert proc.wait(timeout=18)==0
  except sp.TimeoutExpired:
   proc.terminate();proc.wait(timeout=5);raise
 def step(n):
  cmd.write_text(str(n))
  if n in range(20,30):wait(lambda:read(rt/'mock-draft')=='draft',n,30)
  else:wait(lambda:read(rt/'gate-result')==str(n),n,24)
  cmd.write_text('0')
  log('PASS UI',n)
 def draft(n):
  proof=rt/'mock-draft'
  if proof.is_file():proof.rename(data/f'prev-{n}')
  step(10);time.sleep(.45);step(n);step(11)
  before=len(platform()['events']);step(43 if n==27 else 12)
  return before
 def protected(offset):
  if local:
   step(13);step(15)
   state=platform()
   assert state['positions']['ETHUSDT']>0 and not state['protected']
   elapsed=int(time.time()*1000)-next(e['when'] for e in state['events'][offset:] if e['type']=='limit')
   assert 0<=elapsed<=5000,elapsed
   log('PASS elapsed ms to local protection observed in app',elapsed)
   return
  wait(lambda:len(platform()['protected'])==1,'platform protection',5)
  ev=platform()['events'][offset:]
  a=next(x['when'] for x in ev if (x['type']=='limit' if hl else x['method']=='POST' and x['path'].endswith('/order')) and not x['reduce'])
  b=next(x['when'] for x in ev if x.get('type')=='trigger' or not hl and x['method']=='POST' and x['path'].endswith('/order-algo' if okx else '/orderList/oco' if spot else '/algoOrder'))
  assert 0<=b-a<=5000
  log('PASS elapsed ms to venue stop',b-a)
 if funds:
  baseline=platform()['events']
  start()
  for action,check in [(20,11),(21,12)]:
   if (rt/'mock-draft').exists():(rt/'mock-draft').rename(data/'first-fund-response')
   step(10);time.sleep(.45);step(action);step(check)
   quit();start();step(10);step(check);step(13);step(14)
   import sqlite3
   db=data/'strategy/paper.sqlite'
   assert db.is_file() and not db.is_symlink() and db.resolve().is_relative_to(data)
   with contextlib.closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as checkdb:
    assert checkdb.execute("select count(*) from drafts where json_extract(value,'$.kind')='fund' and json_extract(value,'$.state')='已放弃'").fetchone()==(action-19,)
    assert checkdb.execute('select count(*) from strategies').fetchone()==(0,)
   assert not (data/'gate-helper').exists() and platform()['events']==baseline
   log('PASS fund card, submit disabled, restart, discard, no trade-helper or venue calls',action)
  quit()
  sys.exit(0)
 if '--notice' in sys.argv:
  import sqlite3
  (data/'gate-notice').touch()
  start()
  step(1)
  cmd.write_text('45')
  wait(lambda:read(rt/'check-panel')=='45 false 0','hidden, zero unread')
  cmd.write_text('0')
  db=data/'strategy/paper.sqlite'
  assert db.is_file() and not db.is_symlink() and db.resolve().is_relative_to(data)
  stamp=int(time.time()*1000)
  with contextlib.closing(sqlite3.connect(db)) as test:
   assert test.execute('SELECT COUNT(*) FROM inbox').fetchone()==(0,)
   with test:
    for symbol,id in [('ETH','qa-watch'),('BTC','qa-other')]:
     row=dict(id=id,kind='alert',rev=1,created=stamp,state='已暂停',preview=dict(kind='crypto'),fields=dict(symbol=symbol,source='hyperliquid',market='perp',metric='price',value=2100,compare='above'))
     test.execute('INSERT INTO strategies(id,rev,value) VALUES(?,1,?)',(id,json.dumps(row)))
    test.execute('INSERT INTO inbox(n,stamp,id,msg) VALUES(1,?,?,?)',(stamp,'qa-watch','ETH 条件已满足，仅发出提醒'))
  cursor=data/'trading/last-alert.seq'
  wait(lambda:read(rt/'panel-level')=='0' and read(cursor)=='1','native notification and cursor')
  cmd.write_text('46')
  wait(lambda:read(rt/'check-panel')=='46 false 1','hidden, one unread, native panel click',6)
  step(47)
  wait(lambda:read(rt/'check-panel')=='47 true 1','focused window and matching strategy',5)
  log('PASS native panel from synthetic inbox, hidden shell, text, dock and bell 0 to 1, cursor, click restores correct alert')
  quit()
  (rt/'panel-level').rename(data/'first-panel')
  start();step(1)
  cmd.write_text('48')
  wait(lambda:read(rt/'check-panel')=='48 true 1','restarted with badge, no new panel')
  time.sleep(7)
  assert read(cursor)=='1' and not (rt/'panel-level').exists() and read(rt/'check-panel')=='48 true 1'
  assert Path(sys.argv[sys.argv.index('--notice')+1]).resolve().parent.is_dir()
  shutil.copyfile(rt/'test-panel.png',sys.argv[sys.argv.index('--notice')+1])
  quit()
  log('PASS persisted native cursor, still one unread and no repeated panel across two more polls')
  sys.exit(0)
 start()
 for n in range(1,10):step(n)
 assert read(data/'gate-helper')=='saved'
 assert platform()['positions']['ETHUSDT']==0
 if '--programs' in sys.argv:
  assert not spot
  for n in range(23,29):
   if '--from' in sys.argv and n<int(sys.argv[sys.argv.index('--from')+1]):continue
   if n==27:
    off=draft(21);protected(off)
   off=draft(n)
   if n==24:
    time.sleep(4.3)
    platform('quote',px=2480)
   if n!=27:protected(off)
   step(13);step(44 if n==27 else 15)
   step(38);step(39);step(40);step(41)
   wait(flat,'closed positions');step(42)
   assert not platform()['protected']
   platform('quote',px=2500)
   log('PASS program',venue,n,'confirmed run protected pause resume stop exit')
  step(1);step(35);step(36);step(37)
  wait(lambda:read(data/'gate-helper')=='forgotten','key removal')
  quit()
  sys.exit(0)
 draft(20);step(13);step(14);step(33)
 assert platform()['open']==0
 off=draft(21);protected(off)
 if not local:step(13);step(15)
 assert read(rt/'panel-level')=='1'
 step(16)
 if local:
  step(30);platform('price',px=2419.9)
 else:
  wait(lambda:any((x['type']=='cancelByCloid' if hl else x['path'].endswith('/cancel-algos') and x['method']=='POST' if okx else x['path'].endswith('/orderList' if spot else '/algoOrder') and x['method']=='DELETE') for x in platform()['events'][off:]),'replace')
  wait(lambda:len(platform()['protected'])==1,'new protection')
  time.sleep(.6);platform('trigger')
 wait(flat,'flat')
 if local:platform('price',px=2500)
 step(17);step(18)
 off=draft(22);protected(off)
 count=platform()['trades']
 quit();start();step(13);step(15)
 assert read(data/'gate-helper')=='load' and platform()['trades']==count
 step(31);step(32);step(19);step(34)
 assert flat() and not platform()['protected']
 step(1);step(35);step(36);step(37)
 wait(lambda:read(data/'gate-helper')=='forgotten','key removal')
 log('PASS terminal state, no duplicate, credential removed')
