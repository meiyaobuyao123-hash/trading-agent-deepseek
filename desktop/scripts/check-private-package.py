"""Inspect only the personal release bundle and tracked product files. Print counts, never values."""
from pathlib import Path
import os,subprocess,re,hashlib,sys
if not __debug__:sys.exit(64)
desktop=Path(__file__).resolve().parents[1]
core=desktop.parents[1]/'trading-core'
app=desktop/'target/aarch64-apple-darwin/release/bundle/macos/MoneyAgent.app'
assert app.is_dir() and not app.is_symlink()
codes=re.compile(rb'(?:\bsk-(?:ant-|proj-)?[a-zA-Z0-9_-]{35,}|\bgh[pousr]_[a-zA-Z0-9]{36,}|\bAKIA[A-Z0-9]{16}\b|-----BEGIN (?:EC |RSA |OPENSSH |)PRIVATE KEY-----[\s\w+=/]{90,}-----END (?:EC |RSA |OPENSSH |)PRIVATE KEY-----|(?i:(?:api[_-]?key|secret[_-]?key|access[_-]?token)\s*[:=]\s*["\x27][a-zA-Z0-9_-]{30,}["\x27]))')
names={'.credentials.yaml','connections.json','trial.json','.env','pass.json','lease.test','master.test','paper.sqlite','qa-feed.mjs','public-fixture.mjs','ths-fixture.mjs'}
flags=(b'qa-feed.mjs',b'feed-count',b'isolated feed',b'__testDataFeed',b'MA_ISOLATED_TRIAL',b'public-fixture.mjs')
bad_route=re.compile(rb'/(?:s?api/v[1-9]|fapi/v[1-9]|dapi/v[1-9])/(?:trade/)?(?:batchOrders?|allOpenOrders|order(?:/test)?|cancel-order|cancel-batch-orders|order-algo|capital/withdraw|asset/transfer)\b|(?:hyperliquid\.xyz|hyperliquid-testnet\.xyz)/exchange\b',re.I)
seen=0; own=0;issues=[]
for file in app.rglob('*'):
 if file.is_symlink() or not file.is_file():continue
 seen+=1
 if file.name in names:issues.append(('name',file))
 data=file.read_bytes()
 for match in codes.finditer(data):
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
  if bad_route.search(file.read_bytes()):issues.append(('trade route',file))
print('bundle files',seen,'product sources',own,'review',len(issues))
for issue,file in issues[:12]:print(issue,file.name[:48])
assert not issues
