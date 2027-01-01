"""Offline inventory and table-count rehearsal. No app launch or network. Optional license-only status via installed pinned helper."""
import os, sys, tempfile, sqlite3, stat, subprocess as sp, contextlib, io, plistlib
from pathlib import Path
from deployment import APP, ROOT as root, VERSION, inventory, clone_verified, restore, backup
IDENT="com.wenruiwei.tradingagent.deepseek"
DATA=Path.home()/"Library/Application Support"/IDENT
if not __debug__:raise SystemExit(64)
os.umask(0o077)
new=root/'target/aarch64-apple-darwin/release/bundle/macos/MoneyAgent.app'
def bundle(base):
 info=plistlib.loads((base/'Contents/Info.plist').read_bytes())
 return info['CFBundleIdentifier'], info['CFBundleShortVersionString']
previous={'0.16.0':'0.15.5','0.16.1':'0.16.0','0.17.0':'0.16.1','0.17.1':'0.17.0'}[VERSION]
assert bundle(APP)==(IDENT,previous)
assert bundle(new) in ((IDENT,VERSION),(IDENT+'.licensetest',VERSION))
def active(p, version):
 if '--license-status' not in sys.argv:return
 import json
 helper=APP/'Contents/Resources/runtime/license-helper'
 assert helper.read_bytes()==(root/'.build/pinned-helpers/license-helper').read_bytes()
 assert (p/'license').is_dir() and (p/'license').resolve()==p/'license'
 # Only MoneyAgent itself handles its own lease. Never print the response.
 r=sp.run([helper,p/'license'],input=json.dumps({'op':'status','version':version}).encode(),
          env={'PATH':'/usr/bin:/bin'},stderr=sp.DEVNULL,stdout=sp.PIPE,timeout=10)
 assert r.returncode==0 and json.loads(r.stdout).get('state')=='ACTIVE','license not ACTIVE'
 print('PASS signed local authorization ACTIVE',version)
def counts(p):
 db=p/'strategy/paper.sqlite'
 assert db.resolve(strict=True)==db and db.stat().st_nlink==1
 with contextlib.closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as c:
  c.execute('pragma trusted_schema=OFF')
  c.execute('pragma query_only=1')
  assert c.execute('pragma quick_check').fetchone()==('ok',)
  tables={a[0] for a in c.execute("select name from sqlite_master where type='table'")}
  assert {'strategies','inbox','journal','fills'}<=tables
  return {t:c.execute('SELECT COUNT(*) FROM "' + t.replace('"','""') + '"').fetchone()[0] for t in tables if not t.startswith('sqlite_')}
def offline_init(p):
 rt=new/'Contents/Resources/runtime'
 node=rt/'node/bin/node'
 entry=rt/'trading/pinned/public-broker.mjs'
 assert node.is_file() and entry.is_file()
 code="""import os,sys,fcntl,subprocess,select,json
 def fifo():
  a,b=os.pipe()
  pair=[fcntl.fcntl(x,fcntl.F_DUPFD_CLOEXEC,32) for x in (a,b)]
  os.close(a);os.close(b);return pair
 a,b=fifo();c,d=fifo();i,j=fifo();o,l=fifo()
 pid=os.posix_spawn(sys.argv[1],sys.argv[1:],{},file_actions=[(os.POSIX_SPAWN_DUP2,x,y) for x,y in [(a,3),(d,4),(i,0),(l,1)]])
 for x in [a,d,i,l]:os.close(x)
 try:
  os.write(j,json.dumps({'seq':1,'input':{'op':'list'}}).encode()+bytes([10]))
  assert select.select([o],[],[],12)[0]
  assert 'result' in json.loads(os.read(o,8192))
 finally:
  for x in [b,c,j,o]:os.close(x)
  assert os.waitpid(pid,0)[1]==0""".replace(chr(10)+' ',chr(10))
 sb='(version 1)(allow default)(deny network*)(deny file-read-data file-write* (subpath "' +str(p)+'"))(allow file-read-data file-write* (subpath "'+str(p/'strategy')+'"))'
 r=sp.run([sys.executable,'-B','-c',code,'/usr/bin/sandbox-exec','-p',sb,node,'--import',root/'scripts/qa-egress.mjs',entry,p],env={},stdout=sp.DEVNULL,stderr=sp.DEVNULL,timeout=25)
 assert r.returncode==0 and (p/'strategy/paper.sqlite').is_file(),'packaged migration'

with tempfile.TemporaryDirectory(prefix='ma-rehearsal-',dir='/private/tmp') as td:
 p=Path(td)/'copy'
 assert DATA.stat().st_uid==os.getuid() and APP.resolve()==APP
 assert not any(k==stat.S_IFLNK for k,_ in inventory(DATA).values())
 clone_verified(DATA,p)
 before=counts(p)
 active(p,previous)
 with contextlib.redirect_stdout(io.StringIO()):saved=backup(p)
 def metadata(d):return {k:v for k,v in inventory(d).items() if k.split('/')[0] not in (('strategy','trading','license') if '--license-status' in sys.argv else ('strategy','trading'))}
 stable=metadata(p)
 offline_init(p)
 after=counts(p)
 active(p,VERSION)
 assert all(after.get(k)==v for k,v in before.items()) and metadata(p)==stable
 with contextlib.redirect_stdout(io.StringIO()):kept=restore(p,saved)
 assert counts(p)==before and metadata(p)==stable and kept.is_dir()
 active(p,previous)
 print('PASS offline snapshot, unchanged inventory, strategy table counts, restore')
