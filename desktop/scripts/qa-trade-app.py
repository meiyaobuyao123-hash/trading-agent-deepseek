"""Native, signed .licensetest harness and isolated platform servers. No production switch."""
import contextlib, json, os, plistlib, re, select, shutil, socket, subprocess as sp, sys, tempfile, time, uuid
from pathlib import Path
from decimal import Decimal
mock_live='--mock-live' in sys.argv
matrix='--matrix' in sys.argv
spot='--spot' in sys.argv
okx='--okx' in sys.argv
hl='--hyperliquid' in sys.argv
local=hl and spot
venue='hyperliquid' if hl else 'okx' if okx else 'binance'
local_programs='--local-programs' in sys.argv
if mock_live and (matrix or spot and not local_programs):sys.exit(64)
if local_programs and not mock_live:sys.exit(64)
if not __debug__:sys.exit(64)
os.umask(0o077)
desktop=Path(__file__).resolve().parents[1]
core=desktop.parents[1]/'trading-core'
q,site=map(lambda s:Path(s).resolve(strict=True),sys.argv[1:3])
assert re.fullmatch(r'/private/tmp/ma12\.[a-zA-Z0-9]{6}',str(q)) and (q/'.moneyagent-local-v2').is_file() and not q.stat().st_mode&0o077
src=desktop/'target/aarch64-apple-darwin/release/bundle/macos/MoneyAgent.app'
ident='com.wenruiwei.tradingagent.deepseek.licensetest'
rotate='--test-renewal' in sys.argv
if rotate: assert okx and mock_live and not (hl or matrix or spot or local_programs)
funds=sys.argv[3:]==['--fund-cards']
native_venues=sys.argv[3:]==['--native-venues']
if funds and os.getenv('MA_TEST_ISOLATED_SEED'):
 # The regular target may already have been replaced by the personal build.
 # Accept only a previously signed disposable trial under this QA root.
 src=Path(os.environ['MA_TEST_ISOLATED_SEED']).resolve(strict=True)
 assert src.parent.parent==q and src.parent.name.startswith('bundle-') and src.name=='MoneyAgent.app'
 sp.run(['codesign','--verify',src],check=True)
 assert (src/'Contents/Resources/runtime/trading/pinned/revision').read_text().strip()==sp.check_output(['git','rev-parse','installed/0.15.1'],cwd=core,text=True).strip()
info=plistlib.loads((src/'Contents/Info.plist').read_bytes())
assert info['CFBundleIdentifier']==ident
assert info['CFBundleShortVersionString']==('0.15.1' if funds and os.getenv('MA_TEST_ISOLATED_SEED') else '0.18.1')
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
  if name in ('opend-demo.mjs','fund-demo.mjs'):
   p=sp.Popen([node,desktop/'scripts/qa-local-stock.mjs',name],cwd=core,stdin=sp.PIPE,stdout=sp.PIPE,bufsize=0,env={})
  else:p=sp.Popen([node,core/'scripts'/name]+(['--simulate-production'] if mock_live else []),stdin=sp.PIPE,stdout=sp.PIPE,bufsize=0,env={})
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
 if native_venues:
  futu,stock_port=serve('opend-demo.mjs')
  fund,fund_port=serve('fund-demo.mjs')
 servers={venue:(s,port)}
 if matrix:
  assert not spot and not okx and not hl
  for other in ['okx','hyperliquid']:servers[other]=serve(other+'-demo.mjs')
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
  if mock_live and source=='trade-drive-qa.js':
   assert js.count('/*QA_LIVE*/false')==1
   js=js.replace('/*QA_LIVE*/false','true')
  assert not re.search(r'(?:window|globalThis)\s*\.\s*\w+\s*=(?!=)|\.prototype\.\w+\s*=(?!=)',js)
  assert js.count('/*QA_SPOT*/false')==1 and js.count('/*QA_VENUE*/"binance"')==1
  if '--expiry' in sys.argv and source=='trade-drive-qa.js':js=js.replace('/*QA_EXPIRE*/false','true')
  if matrix:
   assert '/*QA_MULTI*/false' in js
   js=js.replace('/*QA_MULTI*/false','true')
  if rotate and source=='trade-drive-qa.js':
   anchor=" const run=()=>{"
   assert js.count(anchor)==1
   js=js.replace(anchor,anchor+"""
  if(action===51)return decision('实盘，使用真实资金 · 更换 Key',null,selected)
  if(action===52)return document.body.textContent.includes('已核对同一账户并更换凭证')
  if(action===53)return document.body.textContent.includes('未能完成更换')&&!!get('管理',selected)
  if(action===54){
   if(!all('#pref-交易').length)click('交易','.preferences74 .stn')
   return !!get('管理',selected)
  }
""")
  if funds or native_venues:
   assert js.count('/*QA_FUNDS*/false')==1
   js=js.replace('/*QA_FUNDS*/false','true')
  js=js.replace('/*QA_VENUE*/"binance"',json.dumps(venue))
  if native_venues and source=='trade-drive-qa.js':
   stockjs=(desktop/'scripts/qa-native-venues.js').read_text().replace('__PORT__',str(stock_port))
   js='((action)=>action>=20&&action<30?('+js+')(action):('+stockjs+')(action))'
  if local_programs and source=='trade-drive-qa.js':
   assert js.count('本金 300')==2 and js.count('10 格')==1
   js=js.replace('本金 300','本金 90').replace('10 格','6 格')
  if local_programs and source=='trade-chat-qa.mjs':
   assert js.count('/*QA_LOCAL_RUN*/false')==1
   js=js.replace('/*QA_LOCAL_RUN*/false','true')
  (app/'Resources'/name).write_text(js.replace('/*QA_SPOT*/false',json.dumps(spot)))
 binary=app/'MacOS/deepseek-harness-desktop'
 if '--incremental' in sys.argv:
  shutil.copy2(src.parents[2]/'deepseek-harness-desktop',binary)
 assert b'MA_ISOLATED_TRIAL' in binary.read_bytes() and b'runtime/gate-result' in binary.read_bytes() and b'qa-driver.js' in binary.read_bytes() and b'gateProgress' in (app/'Resources/qa-driver.js').read_bytes()
 runtime=app/'Resources/runtime'
 pin=runtime/'trading/pinned'
 helper=runtime/'license-helper'
 assert b'00000000-0000-1000-8000-0123456789AB' in helper.read_bytes() and b'SIMULATE_WALL_MS' in helper.read_bytes()
 assert not any(b in run(['/usr/bin/nm','-u',helper]) for b in (b'SecItem',b'IORegistryEntryCreateCFProperty'))
 mock=platform('fixture')
 if mock_live and venue=='binance':
  # Only the disposable mock server's synthetic seed, never a live signing key.
  import base64
  assert set(mock)=={'api','seed'} and len(base64.b64decode(mock['seed'],validate=True))==32
  mock_seed=mock.pop('seed')
  mock['secret']='0'*48
 if hl:
  assert re.fullmatch(r'0x[0-9a-f]{40}',mock['owner'])
  mock={'api':mock['owner'][2:],'secret':'0'*48}
 assert set(mock)==({'api','secret','passphrase'} if okx else {'api','secret'}) and all(re.fullmatch(r'[0-9a-f]{40,80}',v) for v in mock.values())
 if hl:mock['api']='0x'+mock['api']
 # Keep the packaged paper and quote engine intact in every UI test.
 if okx or matrix or local_programs:
  # Bind the external fixture in the isolated *copy* for pre-built QA apps.
  # Supply the same transport compiled into the next QA build. Keep broker bytes intact.
  import base64
  market_entry=pin/'public-broker.mjs'
  assert market_entry.resolve(strict=True).is_relative_to(trial) and market_entry.stat().st_nlink==1
  original_market=market_entry.read_bytes()
  stub=base64.b64encode((desktop/'scripts/qa-feed.mjs').read_bytes())
  market_entry.write_bytes(b'import "data:text/javascript;base64,'+stub+b'";\n'+original_market)
  assert market_entry.read_bytes().split(b'\n',1)[1]==original_market
 broker=pin/'trade-broker.mjs'
 if funds and os.getenv('MA_TEST_ISOLATED_SEED'):
  # Rebuild the unmodified bundled broker in the disposable clone before binding a fresh server.
  assert broker.resolve(strict=True).is_relative_to(trial) and broker.stat().st_nlink==1
  run(['node_modules/.bin/esbuild','integrations/trade-broker.ts','--bundle','--platform=node','--target=node24',
       '--format=esm','--minify-syntax','--outfile='+str(broker),'--define:LIVE_TRADING=true'],core)
 # Only the two TCP checks for the fixed OpenD peer may mention loopback.
 original=broker.read_bytes()
 if not os.getenv('MA_TEST_ISOLATED_SEED'):
  for literal in (b'connect(port, "127.0.0.1")',b'peer.remoteAddress === "127.0.0.1"'):
   assert original.count(literal)==1
   original=original.replace(literal,b'')
 assert b'127.0.0.1' not in original and b'http://127.' not in original
 run(['node_modules/.bin/esbuild','integrations/trade-broker.ts','--bundle','--platform=node','--target=node24',
      '--format=esm','--minify-syntax','--outfile='+str(broker),'--define:LIVE_TRADING=true',
      '--define:ISOLATED_MAINNET_MOCK='+json.dumps(mock_live),
      '--define:LOCAL_BINANCE_FIXTURE="http://127.0.0.1:'+str(port)+'"'],core)
 assert ('127.0.0.1:'+str(port)).encode() in broker.read_bytes()
 if matrix:
  # Three isolated loopback ports. The destination host guard above the fixture transport stays intact.
  pipes=(core/'integrations/trade-broker.ts').read_text()
  needle='return direct({...r,url:base+u.pathname+u.search},s)'
  assert pipes.count(needle)==1
  local={k:'http://127.0.0.1:'+str(pair[1]) for k,pair in servers.items()}
  pipes=pipes.replace(needle,"const local="+json.dumps(local)+";const server=u.hostname==='www.okx.com'?local.okx:u.hostname==='api.hyperliquid-testnet.xyz'?local.hyperliquid:base;return direct({...r,url:server+u.pathname+u.search},s)")
  sp.run([core/'node_modules/.bin/esbuild','--sourcefile=trade-broker.ts','--loader=ts','--bundle','--format=esm',
    '--platform=node','--target=node24','--minify-syntax','--outfile='+str(broker),'--define:LIVE_TRADING=true',
    '--define:LOCAL_BINANCE_FIXTURE='+json.dumps(local['binance'])],input=pipes.encode(),cwd=core/'integrations',check=True,capture_output=True,timeout=30)
  assert all(v.encode() in broker.read_bytes() for v in local.values())
 if native_venues:
  # Bind only the ticket and wire at the fixture boundary. FundDesktop, the
  # permission checks and the platform adapters are the same production sources.
  pipes=(core/'integrations/trade-broker.ts').read_text()
  a=pipes.index('const funds=demo');b=pipes.index('const connections=',a)
  pipes=pipes[:a]+'''const funds=new FundDesktop(db,()=>app.valid('fund'),work=>work(Buffer.from('demo-fund'),['buy','redeem','revoke']),(r,s)=>{
   const u=new URL(r.url)
   ensure(u.origin==='https://trade.5ifund.com')
   return direct({...r,url:'http://127.0.0.1:'''+str(fund_port)+''''+u.pathname+u.search},s)
  })
  '''+pipes[b:]
  sp.run([core/'node_modules/.bin/esbuild','--sourcefile=trade-broker.ts','--loader=ts','--bundle','--format=esm',
    '--platform=node','--target=node24','--minify-syntax','--outfile='+str(broker),'--define:LIVE_TRADING=true',
    '--define:LOCAL_BINANCE_FIXTURE='+json.dumps('http://127.0.0.1:'+str(port))],input=pipes.encode(),cwd=core/'integrations',check=True,capture_output=True,timeout=30)
  assert b'provider-helper' not in broker.read_bytes()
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
 if matrix:
  demo=rpc(servers['okx'][0],'fixture')
  address=rpc(servers['hyperliquid'][0],'fixture')['owner']
  assert re.fullmatch(r'0x[0-9a-f]{40}',address)
  assert all(re.fullmatch(r'[0-9a-f]{40,80}',v) for v in demo.values())
  assert text.count('input.stringValue=')==1
  text=text.replace('input.stringValue=', 'input.stringValue=venue=="hyperliquid" ? "'+address+'" : venue=="okx" ? (message.contains("口令") ? "'+demo['passphrase']+'" : message.contains("Secret") ? "'+demo['secret']+'" : "'+demo['api']+'") : ')
  text=text.replace('["binance.demo","parent-v1"]','["binance.demo","okx.demo","hyperliquid.demo","parent-v1"]')
 if mock_live:
  assert text.count(venue+'.demo')==1
  text=text.replace(venue+'.demo',venue+'.live')
  if venue=='binance':
   assert text.count('let key=Curve25519.Signing.PrivateKey()')==1
   text=text.replace('let key=Curve25519.Signing.PrivateKey()', 'guard let fixture=Data(base64Encoded:"'+mock_seed+'"),let key=try? Curve25519.Signing.PrivateKey(rawRepresentation:fixture) else{fail(67)}')
 if hl:
  # Generate two single-use test seeds in memory for the two simulated wallet enrollments.
  import base64
  qa_seeds=[base64.b64encode(os.urandom(32)).decode() for _ in range(2)]
  qa_round=data/'fixture-second'
  needle='guard bytes.withUnsafeMutableBytes({SecRandomCopyBytes(kSecRandomDefault,32,$0.baseAddress!)})==errSecSuccess else {fail(70)}'
  assert text.count(needle)==1
  text=text.replace(needle,'bytes=Data(base64Encoded:FileManager.default.fileExists(atPath:"'+str(qa_round)+'") ? "'+qa_seeds[1]+'" : "'+qa_seeds[0]+'")!')
 swift=trial/'QA.swift'
 swift.write_text(text)
 exe=pin/'trade-helper'
 run(['xcrun','swiftc','-D','PERSONAL','-module-cache-path',desktop/'.build/clang',swift,'-o',exe])
 run(['codesign','--force','--sign','-',exe])
 if rotate:
  synthetic=platform('replacement')
  assert set(synthetic)==set(mock) and synthetic!=mock and all(re.fullmatch(r'[0-9a-f]{40,80}',v) for v in synthetic.values())
  runtimehelper=(core/'native/renew-helper.swift').read_text()
  service=ident+'.trade.renewal.qa.'+qa_id
  runtimehelper=runtimehelper.replace('/Applications/MoneyAgent.app/Contents/',str(app).removeprefix('/private')+'/')
  runtimehelper=runtimehelper.replace('let ident = "com.wenruiwei.tradingagent.deepseek"',f'let ident = "{ident}"').replace('ident+".trade.renewal"',f'"{service}"')
  assert runtimehelper.count(service)==1 and '/Applications/MoneyAgent' not in runtimehelper
  injected=text[text.index('if CommandLine.arguments =='):text.index('guard CommandLine.arguments.count == 4')]
  injected=injected.replace(ident+'.trade.qa.'+qa_id,service).replace('"okx.live"','"okx.live.1","okx.live.2"')
  assert service in injected and 'okx.live.1' in injected
  runtimehelper=runtimehelper.replace("guard CommandLine.arguments.count == 5",injected+"guard CommandLine.arguments.count == 5")
  prompt=text[text.index('    DispatchQueue.main.asyncAfter'):text.index('    guard alert.runModal()')]
  for k in synthetic:prompt=prompt.replace(mock[k],synthetic[k])
  assert all(v in prompt for v in synthetic.values())
  prompt=prompt.replace('alert.buttons.last?.performClick(nil)','if FileManager.default.fileExists(atPath:"'+str(data)+'/cancel-renewal") { alert.buttons.first?.performClick(nil) } else { alert.buttons.last?.performClick(nil) }')
  runtimehelper=runtimehelper.replace('    guard alert.runModal()',prompt+'    guard alert.runModal()')
  renewed=pin/'renew-helper'
  src2=trial/'RenewQA.swift'
  src2.write_text(runtimehelper)
  run(['xcrun','swiftc','-D','PERSONAL','-module-cache-path',desktop/'.build/clang',src2,'-o',renewed])
  run(['codesign','--force','--sign','-',renewed])
  clean.callback(run,[renewed,'cleanup-'+qa_id])
 run(['codesign','--force','--sign','-',bundle])
 run(['codesign','--verify',bundle])
 clean.callback(run,[exe,'cleanup-'+qa_id])
 run(['/bin/bash','scripts/experience.sh','smoke',q],site)
 clean.callback(run,['/bin/bash','scripts/experience.sh','stop',q],site)
 lic=data/'license'
 env={'PATH':'/usr/bin:/bin','MA_ISOLATED_TRIAL':str(data),'LANG':'en_US.UTF-8'}
 expire_trade='--wind-position' in sys.argv or '--wind-limit' in sys.argv
 expiry='--expiry' in sys.argv or expire_trade
 if expiry:
  # Spin up a fresh synthetic annual sale, never modify an existing licence.
  before=set(q.glob('run-sale-*'))
  # Bind this run's synthetic licence helper. Never look for a production bundle.
  checkout=(site/'scripts/package-flow.ts').read_text()
  oldpath="join(root,'installed/MoneyAgent.app/Contents/Resources/runtime/license-helper')"
  assert checkout.count(oldpath)==1
  fixture=trial/'sale.mjs'
  assert checkout.count('JSON.stringify({op,code})')==1
  source=checkout.replace(oldpath,'process.argv[4]').replace('JSON.stringify({op,code})','JSON.stringify({op,code,version:process.argv[5]})')
  sp.run([site/'node_modules/.bin/esbuild','--bundle','--format=esm','--platform=node','--sourcefile=package-flow.ts','--loader=ts',
   '--banner:js=import {createRequire as saleRequire} from "node:module"; const require=saleRequire(import.meta.url);',
   '--outfile='+str(fixture)],cwd=site/'scripts',input=source.encode(),capture_output=True,timeout=15,check=True)
  sale=sp.Popen([node,fixture,q,'--supervised',helper,info['CFBundleShortVersionString']],cwd=site,stdin=sp.PIPE,stdout=sp.PIPE,stderr=sp.PIPE,bufsize=0)
  def close_sale():
   sale.stdin.close()
   try:sale.wait(timeout=5)
   except sp.TimeoutExpired:sale.terminate();sale.wait(timeout=4)
  clean.callback(close_sale)
  def stage(name):
   while select.select([sale.stdout],[],[],16)[0]:
    line=sale.stdout.readline()
    if not line:
     # Only structural diagnostics from the synthetic process.
     frames=sale.stderr.read(4096)
     log('fixture phase',name,'exception category',re.findall(rb'(?:AssertionError|TypeError|RangeError|ERR_[A-Z_]+|ENOENT)',frames)[:3])
     raise AssertionError('sale failed')
    if line.startswith(b'SYNC '):
     _,stepname,folder=line.decode().split()
     assert stepname==name and re.fullmatch(r'run-sale-[a-zA-Z0-9_-]+',folder)
     d=(q/folder).resolve(strict=True)
     assert d.parent==q and d not in before
     return d
   raise AssertionError('timeout waiting for sale')
  synthetic=stage('active')
  shutil.copytree(synthetic/'license',lic)
  seed=trial/'seed.mjs'
  run([core/'node_modules/.bin/esbuild',desktop/'scripts/qa-start.mjs','--bundle','--platform=node','--format=esm','--outfile='+str(seed)],core)
  if not expire_trade:run([node,seed,data,'--expiry'])
  payload=dict(op='status',version=info['CFBundleShortVersionString'])
 else:
  lic.mkdir(mode=0o700)
  payload=dict(op='activate',version=info['CFBundleShortVersionString'],code=json.loads((q/'trial.json').read_bytes())['forever'])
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
  log('TIMEOUT',n,'helper',read(data/'gate-helper'),'last step',read(rt/'gate-result'),'view',read(rt/'gate-status'),'model',read(rt/'mock-draft'),'chat',read(rt/'chat-status'),'stages',read(rt/'qa-transport')[-60:],
    'recent paths',[(e['method'],e['path'],e.get('type'),e.get('rate')) for e in platform()['events'][-7:]],'throttled',sum(e.get('rate')==429 for e in platform()['events']))
  if local_programs:
   import sqlite3
   dbpath=data/'trading/execution/trade.db'
   assert data.parent==q and data.name.startswith('run-') and data.resolve()==data
   if dbpath.is_file() and dbpath.resolve()==dbpath:
    with contextlib.closing(sqlite3.connect(dbpath.as_uri()+'?mode=ro',uri=True)) as conn:
     log('Simulated ledger states',list(conn.execute("select json_extract(body,'$.intent.purpose'),json_extract(body,'$.state') from orders order by stamp desc limit 9")))
     log('Simulated events',[r[0][:50] for r in conn.execute('select event from audit order by seq desc limit 8') if re.fullmatch('[a-zA-Z0-9 _.-]{1,60}',r[0])])
   log('Mock state',actual(),len(platform()['protected']))
  raise AssertionError('gate '+str(n))
 def verify_test_store():
  # Test directories only. Scan the synthetic broker databases AND logs after quitting.
  assert data.parent==q and data.name.startswith('run-') and data.resolve()==data
  values=[v.encode() for k,v in mock.items() if not hl and len(set(v))>1]
  if rotate:values.extend(v.encode() for v in synthetic.values())
  if native_venues:values.append(b'demo-fund')
  if hl:values.extend(v.encode() for v in qa_seeds)
  if mock_live and venue=='binance':values.append(mock_seed.encode())
  checked=0
  for path in data.rglob('*'):
   if not path.is_file() or path.is_symlink():continue
   assert data in path.resolve().parents
   if path.suffix not in ('.db','.log','.jsonl','.sqlite','.sqlite-wal','.sqlite-shm','.json','.txt') and 'logs' not in path.parts:continue
   checked+=1
   with path.open('rb') as f:
    prev=b''
    while part:=f.read(131072):
     assert not any(s in prev+part for s in values),'synthetic secret in test storage'
     prev=part[-128:]
  assert checked>0
  log('PASS storage leak scan',checked,'files,',len(values),'synthetic markers')
 def start():
  global proc
  cmd.write_text('0')
  pidfile=rt/'observed-pids'
  if pidfile.is_file():pidfile.rename(data/'before-restart')
  proc=sp.Popen([binary],cwd=trial,env=env,stdin=sp.DEVNULL,stdout=sp.DEVNULL,stderr=sp.DEVNULL)
  clean.callback(quit)
  wait(lambda:pidfile.exists(),'Harness',70)
  # A healthy shell can still have a dead quote/strategy subprocess.
  wait(lambda:(data/'strategy/paper.sqlite').is_file(),'paper broker',10)
  log('PASS isolated shell, harness and strategy ready')
 def quit():
  if proc.poll() is not None:return
  cmd.write_text('90')
  try:assert proc.wait(timeout=18)==0
  except sp.TimeoutExpired:
   proc.terminate();proc.wait(timeout=5);raise
  verify_test_store()
 def step(n):
  cmd.write_text(str(n))
  if n in range(20,30):wait(lambda:read(rt/'mock-draft')=='draft',n,30)
  else:wait(lambda:read(rt/'gate-result')==str(n),n,24)
  cmd.write_text('0')
  log('PASS UI',n)
 def cmdq():
  swift=trial/'command-q.swift'
  swift.write_text("""import Cocoa
let pid = pid_t(CommandLine.arguments[1])!
guard let app=NSRunningApplication(processIdentifier:pid),app.bundleIdentifier=="com.wenruiwei.tradingagent.deepseek.licensetest" else{exit(92)}
for down in [true,false]{
 let key=CGEvent(keyboardEventSource:nil,virtualKey:12,keyDown:down)!
 key.flags = .maskCommand
 key.postToPid(pid)
}
""")
  run(['xcrun','swift',swift,str(proc.pid)])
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
 if native_venues:
  start()
  for n in range(1,11):step(n)
  assert rpc(futu,'state')['inventory']==1
  rpc(futu,'move',mark=91)
  wait(lambda:rpc(futu,'state')['inventory']==0,'本机止损卖出',22)
  log('PASS trial, cancel, buy, local stop, sell')
  rpc(futu,'disconnect',unplug=True)
  step(1);step(11);step(7);step(8)
  log('PASS OpenD reconnect and refresh')
  quit();start()
  for n in (1,11,12,13,14):step(n)
  log('PASS stock restart and disable')
  for n in (15,16,17,35,20,36,37,38,31):step(n)
  assert rpc(fund,'state')['cash']==485
  rpc(fund,'state',settle='6001')
  quit();start();step(15);step(18)
  (rt/'mock-draft').rename(data/'before-redemption')
  step(35);step(41);step(42);step(21);step(36);step(39);step(40)
  wait(lambda:rpc(fund,'state')['shares']==5,'fund redeem')
  time.sleep(1.5);step(43);step(32);step(33)
  wait(lambda:rpc(fund,'state')['shares']==20,'fund revoke')
  time.sleep(1.5);quit();start();step(15);step(19)
  log('PASS subscription, confirmation, redemption, revoke, restart')
  quit();sys.exit(0)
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
 if matrix:
  step(1)
  for target in servers:
   for n in range(2,10):step(n)
  for idx,(target,(srv,_)) in enumerate(servers.items()):
   draft(22-idx)
   wait(lambda:len(rpc(srv,'status')['protected'])==1,'independent protection '+target,10)
   assert rpc(srv,'status')['positions']['ETHUSDT']>0
   if idx==0:platform('fault',kind='offline')
  log('PASS two independent venues opened and protected while binance offline')
  platform('fault',kind='')
  step(1);step(48);step(37)
  for target,(srv,_) in servers.items():
   state=rpc(srv,'status')
   assert state['positions']['ETHUSDT']>0 and state['protected']
  log('PASS three separate disables retain platform protection')
  quit()
  sys.exit(0)
 if '--quit-empty' in sys.argv:
  import sqlite3
  step(1)
  with contextlib.closing(sqlite3.connect((data/'strategy/paper.sqlite').as_uri()+'?mode=ro',uri=True)) as db:
   assert db.execute('select count(*) from strategies').fetchone()==(0,)
  zero=platform()
  assert zero['positions']=={} and not zero['open'] and not zero['protected'] and zero['trades']==0
  cmdq()
  assert proc.wait(timeout=9)==0
  log('PASS Cmd-Q no active strategy, no interaction')
  sys.exit(0)
 if expire_trade:
  for n in range(1,10):step(n)
  pending='--wind-limit' in sys.argv
  off=draft(20 if pending else 21)
  if pending:
   wait(lambda:platform()['open']>0,'resting before expiry')
   platform('fault',kind='holdCancel')
  else:protected(off)
  assert sale.stdin.write(b'next\n')==5 and stage('expired')==synthetic
  step(1);step(49);step(50);step(51)
  if pending:
   step(52)
   platform('fault',kind='')
   step(53)
   wait(lambda:not platform()['open'],'pending removed')
  else:
   step(16)
   wait(lambda:any(x['method']=='DELETE' and x['path'].endswith('/algoOrder') for x in platform()['events'][off:]),'replaced after expiry')
   wait(lambda:len(platform()['protected'])==1,'protected')
   step(19)
   wait(flat,'closed after expiry')
  step(54)
  log('PASS wind-down', 'expired limit' if pending else 'tighten then close')
  quit();sys.exit(0)
 if expiry:
  import sqlite3
  def qty():
   with contextlib.closing(sqlite3.connect((data/'strategy/paper.sqlite').as_uri()+'?mode=ro',uri=True)) as db:
    return Decimal(db.execute("select json_extract(value,'$.paper.qty') from strategies where id='11111111-1111-4111-8111-111111110015'").fetchone()[0])
  wait(lambda:qty()!=0,'paper fill',40)
  if '--quit-review' in sys.argv:
   step(1)
   cmdq()
   try:step(8)
   finally:log('native exit attempt',read(rt/'exit-attempt'),proc.poll())
   assert proc.poll() is None and qty()!=0
   log('PASS Cmd-Q and background, paper open')
   quit()
   sys.exit(0)
  step(1)
  assert sale.stdin.write(b'next\n')==5 and stage('expired')==synthetic
  for n in (2,3,4,5):step(n)
  assert qty()!=0
  step(6);step(7)
  wait(lambda:qty()==0,'confirmed paper close',32)
  log('PASS expired licence, cancel then confirm, paper flat')
  quit()
  sys.exit(0)
 if '--delete-pending' in sys.argv:
  for n in (1,2,3,4,47,46,45,37):step(n)
  wait(lambda:read(data/'gate-helper')=='forgotten','pending key removal')
  assert not platform()['trades']
  log('PASS deleted pending synthetic credential')
  sys.exit(0)
 if '--trial-crash' in sys.argv:
  assert mock_live and not spot and not matrix and bundle.is_relative_to(q)
  for n in range(1,8):step(n)
  platform('fault',kind='crashAfterBuy')
  cmd.write_text('8')
  wait(lambda:platform()['positions'].get('ETHUSDT',0)>0,'trial entered',12)
  assert proc.poll() is None
  # Only the launched app and its own packaged Node children belong to this
  # crash. Never signal an OS WebKit service, terminal or another process group.
  import signal
  children=sp.check_output(['/bin/ps','-ax','-o','pid=,ppid=,comm='],text=True)
  owned=[]
  for line in children.splitlines():
   fields=line.strip().split(None,2)
   if len(fields)!=3 or int(fields[1])!=proc.pid:continue
   name=Path(fields[2])
   if name.name=='node' and name.resolve()==(runtime/'node/bin/node').resolve():owned.append(int(fields[0]))
  assert proc.poll() is None
  for pid in owned:
   if sp.run(['/bin/ps','-p',str(pid),'-o','ppid='],capture_output=True,text=True).stdout.strip()==str(proc.pid):
    with contextlib.suppress(ProcessLookupError):os.kill(pid,signal.SIGKILL)
  proc.kill();proc.wait(timeout=5)
  assert platform()['positions'].get('ETHUSDT',0)>0
  start()
  wait(lambda:flat() and not platform()['protected'] and not platform()['open'],'recovered trial',30)
  assert read(data/'gate-helper')=='load'
  log('PASS mock-live trial crash and independent restart recovery',venue)
  quit()
  sys.exit(0)
 for n in range(1,10):step(n)
 assert read(data/'gate-helper')=='saved'
 assert platform()['positions']['ETHUSDT']==0
 if rotate:
  before=platform()['trades']
  (data/'cancel-renewal').touch()
  step(51);step(53)
  (data/'cancel-renewal').rename(data/'cancel-tested')
  step(51);step(52)
  assert platform()['trades']==before
  quit();start();step(1);step(54)
  assert platform()['trades']==before
  step(35);step(36);step(37)
  quit()
  log('PASS cancelled renewal, same-account replacement, restart, no trade replay, disable')
  sys.exit(0)
 if local_programs:
  assert mock_live and not matrix and not funds
  for n in ([24] if spot else [24,29,25]):
   change='price' if spot and hl else 'quote'
   platform(change,px=2500)
   def actual():
    st=platform()
    return Decimal(str(st['positions']['ETHUSDT']))
   def verify():
    st=platform()
    if spot and not local:
     # 损-1、损-2：现货先撤后挂。计时从平台收到成交或撤保护请求起，不能从 UI 轮询起算。
     events=st['events'][startidx:]
     changes=[e['when'] for e in events if
       (e['method']=='POST' and e['path'].endswith('/trade/order') and e.get('spot')) or
       (e['method']=='POST' and e['path'].endswith('/trade/cancel-algos')) or
       (e['path']=='/api/v3/order' and (e['method']=='DELETE' or e['method']=='POST' and e.get('type')=='LIMIT'))]
     assert changes,'未观察到现货成交请求'
     begin=changes[-1]
     while True:
      own=st['positions']['ETHUSDT']
      size=sum(Decimal(str(q)) for q in st['protected'])
      elapsed=int(time.time()*1000)-begin
      assert elapsed>=0
      if own>0 and st['protected'] and 0<=own-size<Decimal('0.00001'):
       placed=[e['when'] for e in st['events'][startidx:] if e['method']=='POST' and
        (e['path'].endswith('/trade/order-algo') or e['path']=='/api/v3/order' and str(e.get('type')).startswith('STOP_LOSS'))]
       assert placed and 0<=placed[-1]-begin<=5000,'现货止损超时'
       log('PASS spot protection quantity and latency ms',placed[-1]-begin)
       break
      assert elapsed<5000,'缺少足额平台保护'
      time.sleep(.03)
      st=platform()
    if st['positions']['ETHUSDT'] and not local:assert st['protected'], '缺少平台保护'
   startidx=draft(n)
   if n==29:platform(change,px=2425)
   wait(lambda:actual()>0,'本机触发首次成交',30)
   step(13);step(15)
   verify()
   initial=actual()
   platform(change,px=2410)
   if n!=29:wait(lambda:actual()>initial,'价格下行后加仓',30)
   else:time.sleep(5)
   verify()
   high=actual()
   log('Mock position',n,initial,high)
   platform(change,px=2495)
   if n!=25:wait(lambda:actual()<high,'价格上行后减仓',30)
   else:time.sleep(5)
   verify()
   platform(change,px=2460)
   wait(lambda:actual()>0,'停止前仍有持仓',25)
   step(40);step(41);wait(flat,'平仓并清理',30);step(42)
   wait(lambda:not platform()['protected'] and not platform()['open'],'无残单',25)
   log('PASS mocked-live UI',venue,'spot' if spot else 'perp',n,'fill decline rebound stop close')
  step(1);step(35);step(36);step(37)
  wait(lambda:read(data/'gate-helper')=='forgotten','清理随机试验凭据')
  quit()
  sys.exit(0)
 if '--programs' in sys.argv:
  assert not spot
  for n in ([24,25] if '--ladders' in sys.argv else range(23,29)):
   if '--from' in sys.argv and n<int(sys.argv[sys.argv.index('--from')+1]):continue
   if n==27:
    off=draft(21);protected(off)
   off=draft(n)
   if n in (24,25):
    protected(off)
    # Venue state from the server process, independent of the client view.
    expected=10 if n==24 else 3
    wait(lambda:platform()['open']==expected,'venue limits '+str(expected),55)
    log('PASS resting on venue',venue,n,expected)
   if n==24:
    time.sleep(4.3)
    before=platform()['positions']['ETHUSDT']
    state=platform('crossGrid')
    assert state['positions']['ETHUSDT']>before
    wait(lambda:platform()['open']==10 and len(platform()['protected'])==1,'grid replenished and protected',30)
   if n not in (24,25,27):protected(off)
   step(13);step(44 if n==27 else 15)
   step(38)
   if n in (24,25):wait(lambda:platform()['open']==(0 if n==24 else 1),'pause removes entry levels')
   step(39);step(40);step(41)
   wait(flat,'closed positions');step(42)
   assert not platform()['protected']
   platform('quote',px=2500)
   log('PASS program',venue,n,'confirmed run protected pause resume stop exit')
  step(1);step(35);step(36);step(37)
  wait(lambda:read(data/'gate-helper')=='forgotten','key removal')
  quit()
  sys.exit(0)
 if '--disruption' in sys.argv:
  assert not spot
  draft(20);step(13)
  platform('fault',kind='dropCancel')
  step(14);step(33)
  wait(lambda:platform()['open']==0,'cancel absent')
  log('PASS cancel absent')
  platform('fault',kind='dropProtect')
  draft(21);step(13)
  wait(lambda:len(platform()['protected'])==1,'protection absent',30)
  step(15)
  log('PASS protection absent')
  platform('dropStop')
  wait(lambda:len(platform()['protected'])==1,'restore stop',22)
  if hl:
   state=platform('trigger',px=2000)
   assert not flat() and len(state['protected'])==1
   log('PASS no fill below stop bound')
  platform('fault',kind='dropClose');step(19)
  wait(flat,'close absent',35)
  wait(lambda:not platform()['protected'],'removed protection',12)
  log('PASS close absent')
  for action in ('manualFlat','liquidate','halve'):
   startidx=draft(21 if action=='liquidate' else 22);protected(startidx);step(13);step(15)
   before=platform()['positions']['ETHUSDT']
   assert before>0
   platform(action)
   if action=='halve':
    step(30)
    assert 0<platform()['positions']['ETHUSDT']<before and platform()['protected']
    platform('manualFlat')
   wait(lambda:flat() and not platform()['protected'],'external close',25)
   step(45 if action=='liquidate' else 46)
   log('PASS verified',action)
  step(1);step(48);step(37)
  wait(lambda:read(data/'gate-helper')=='forgotten','remove all')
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
 step(40)
 wait(lambda:not flat() and bool(platform()['protected']),'stopped with protected position',10)
 step(41);step(34)
 assert flat() and not platform()['protected']
 step(31);step(32)
 if '--diagnostic-ui' in sys.argv:
  for n in [1,55,56,57,58]:step(n)
  log('PASS diagnosis UI actions')
 step(1);step(35);step(36);step(37)
 wait(lambda:read(data/'gate-helper')=='forgotten','key removal')
 log('PASS terminal state, no duplicate, credential removed')
 if hl:
  qa_round.touch(exist_ok=False)
  assert platform('rotateTestWallet')['rotated']
 for n in range(2,10):step(n)
 if hl:assert platform('walletRotated')['changed']
 step(48);step(37)
 wait(lambda:read(data/'gate-helper')=='forgotten','remove all')
 log('PASS re-enable and disable all by actual buttons')
