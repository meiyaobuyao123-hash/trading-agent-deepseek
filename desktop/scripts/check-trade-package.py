"""Inspect only the personal release bundle and tracked product files. Print counts, never values."""
from pathlib import Path
import os,subprocess,re,hashlib,sys
if not __debug__:sys.exit(64)
desktop=Path(__file__).resolve().parents[1]
core=desktop.parents[1]/'trading-core'
app=desktop/'target/aarch64-apple-darwin/release/bundle/macos/MoneyAgent.app'
archived=None
if len(sys.argv)>1:
 assert len(sys.argv)==4 and sys.argv[1]=='--archived'
 archived,digest=sys.argv[2:]
 assert archived in ('0.16.0','0.16.1','0.17.0','0.17.1','0.17.2','0.18.0','0.18.1') and re.fullmatch('[a-f0-9]{64}',digest)
 app=desktop/'.build/archived-release'/digest/'MoneyAgent.app'
 assert app.resolve()==app and app.stat().st_uid==os.getuid()
 with (desktop/'dist/personal'/f'MoneyAgent_{archived}_aarch64.dmg').open('rb') as src:
  h=hashlib.sha256()
  for chunk in iter(lambda:src.read(1<<20),b''):h.update(chunk)
  assert h.hexdigest()==digest
assert app.is_dir() and not app.is_symlink()
import plistlib
info=plistlib.loads((app/'Contents/Info.plist').read_bytes())
cfg=__import__('json').loads((desktop/'src-tauri/tauri.conf.json').read_bytes())
assert info['CFBundleShortVersionString']==(archived or cfg['version']) and cfg['version'] in ('0.15.0','0.15.1','0.15.2','0.15.3','0.15.4','0.15.5','0.16.0','0.16.1','0.17.0','0.17.1','0.17.2','0.18.0','0.18.1')
assert info['CFBundleIdentifier']=='com.wenruiwei.tradingagent.deepseek'
pinned=app/'Contents/Resources/runtime/trading/pinned'
personal=(pinned/'trade-broker.mjs').read_bytes()
assert b'demo-fapi.binance.com' in personal and b'api.hyperliquid-testnet.xyz' in personal
assert not any(s in personal for s in [b'LOCAL_BINANCE_FIXTURE', b'http://127.',b'http://localhost',b'QA_SPOT',b'gate-local'])
assert hashlib.sha256((pinned/'trade-helper').read_bytes()).hexdigest()=='0b0f63b7ff4781139984bd11257a1dc5172757fc5d29df48a0383cba3d53d2dd'
assert not any(p.name in ('qa-chat.mjs','qa-driver.js','binance-demo.mjs','okx-demo.mjs','hyperliquid-demo.mjs') for p in app.rglob('*'))

# Keep the 0.14.1 auditor unchanged. Check specific 0.15 routes only in
# their individual adapters, and deny broader path families across own code.
adapters=core/'packages/core/src/trade/adapters'
permitted={
 adapters/'binance.ts':{b'/api/v3/order',b'/api/v3/order/test',b'/fapi/v1/order',b'/fapi/v1/order/test',b'/fapi/v1/algoOrder'},
 adapters/'okx.ts':{b'/api/v5/trade/order',b'/api/v5/trade/cancel-order',b'/api/v5/trade/order-algo',b'/api/v5/trade/cancel-algos'}
}
denied=re.compile(rb'/(?:[a-zA-Z0-9._-]+/)*(?:withdraw[a-z]*|[a-z]*transfer|borrow[a-z]*|[a-z]*loan|cancel[-_]?all[a-z]*|allOpenOrders|batchOrders?)\b',re.I)

codes=re.compile(rb'(?:\bsk-(?:ant-|proj-)?[a-zA-Z0-9_-]{35,}|\bgh[pousr]_[a-zA-Z0-9]{36,}|\bAKIA[A-Z0-9]{16}\b|-----BEGIN (?:EC |RSA |OPENSSH |)PRIVATE KEY-----[\s\w+=/]{90,}-----END (?:EC |RSA |OPENSSH |)PRIVATE KEY-----|(?i:(?:api[_-]?key|secret[_-]?key|access[_-]?token)\s*[:=]\s*["\x27][a-zA-Z0-9_-]{30,}["\x27]))')
names={'.credentials.yaml','connections.json','trial.json','.env','pass.json','lease.test','master.test','paper.sqlite','qa-feed.mjs','public-fixture.mjs','ths-fixture.mjs'}
flags=(b'qa-feed.mjs',b'feed-count',b'isolated feed',b'__testDataFeed',b'MA_ISOLATED_TRIAL',b'public-fixture.mjs')
bad_route=re.compile(rb'/(?:s?api/v[1-9]|fapi/v[1-9]|dapi/v[1-9])/(?:trade/)?(?:batchOrders?|allOpenOrders|order(?:/test)?|cancel-order|cancel-batch-orders|order-algo|capital/withdraw|asset/transfer)\b|(?:hyperliquid\.xyz|hyperliquid-testnet\.xyz)/exchange\b',re.I)
# Local request receivers assert the same exact route strings as the actual client.
# They must not issue requests or be present in the product.
receivers={
 core/'packages/core/test/protocol15.ts':{b'/fapi/v1/order',b'/api/v3/order/test'},
 core/'scripts/binance-demo.mjs':{b'/fapi/v1/order',b'/fapi/v1/order/test'}
}
def may_match(b):
 # Necessary literal prefixes only. Every potential hit is checked with the full expression.
 return (b'sk-' in b or b'gh' in b or b'AKIA' in b or b'-----BEGIN' in b or
     any(w in b.lower() for w in (b'api',b'secret',b'access')))
home_markers=(str(Path.home()).encode(),str(Path.home()).encode("utf-16-le"))
owner=Path.home().name.encode()
seen=0; own=0;issues=[]
for file in app.rglob('*'):
 if file.is_symlink() or not file.is_file():continue
 seen+=1
 if file.name in names:issues.append(('name',file))
 data=file.read_bytes()
 if any(b in data for b in home_markers):issues.append(('home path',file))
 # Account for a username coinciding with a reverse-DNS component in the mandated app identifier.
 if owner in data and owner in data.replace(b'com.'+owner+b'.tradingagent', b'').replace(b'com.'+owner+b'.moneyagent',b''):
  issues.append(('owner',file))
 for match in (codes.finditer(data) if may_match(data) else ()):
  # These pinned upstream declaration comments contain an AWS example identifier.
  docs={
   'AssumeRoleCommand.d.ts':'774d4ad9be9ac63139ad5c27b6a44d6d3bc4c576a1c93cc611a52dff9bdcc98a',
   'AssumeRoleWithWebIdentityCommand.d.ts':'56ae343e9ea638b55ce9084aa6ebfc59195a44ab9e557092a400ac36a62952a4'}
  if (file.parent==app/'Contents/Resources/runtime/harness/node_modules/@aws-sdk/nested-clients/dist-types/submodules/sts/commands'
   and b'EXAMPLE' in match[0] and data[:match.start()].splitlines()[-1].strip().startswith(b'*')
   and docs.get(file.name)==hashlib.sha256(data).hexdigest()):
   print('pinned example',file.name);continue
  issues.append(('pattern',file))
 if 'node_modules' not in file.parts and 'harness' not in file.parts and any(f in data for f in flags):issues.append(('fixture',file))
for repo in [desktop,core]:
 for name in subprocess.check_output(['git','ls-files','--cached','--others','--exclude-standard','-z'],cwd=repo).decode().split('\0'):
  file=repo/name
  if file.suffix not in {'.swift','.ts','.tsx','.mjs','.rs','.js','.m','.yaml','.yml','.json'} or 'docs' in file.parts or not file.is_file():continue
  own+=1
  body=file.read_bytes()
  routes=set(bad_route.findall(body))
  if file in receivers:
   assert routes==receivers[file] and not re.search(rb'\b(?:fetch|request|connect|execFile|spawn|XMLHttpRequest)\s*\(',body)
   assert not any(app.rglob(file.name))
   routes=routes-receivers[file]
  if routes-permitted.get(file,set()) or denied.search(body):issues.append(('trade route',file))
  if codes.search(body):issues.append(('source pattern',file))
print('bundle files',seen,'product sources',own,'review',len(issues))
for issue,file in issues[:12]:print(issue,file.name[:48])
assert not issues
