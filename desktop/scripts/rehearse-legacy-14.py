"""Offline 0.4.1 -> test package -> restore. Never pass production sessions or secrets to the shell."""
from pathlib import Path
import os, sys, tempfile, subprocess as sp, sqlite3, stat, plistlib, json, re, contextlib, io
from deployment import clone_verified, backup, restore
if not __debug__:sys.exit(64)
os.umask(0o077)
root=Path(__file__).resolve().parents[1]
qa=Path(sys.argv[1]).resolve(strict=True)
assert re.fullmatch(r'/private/tmp/ma12\.[A-Za-z0-9]{6}',str(qa)) and (qa/'.moneyagent-local-v2').is_file()
def identity(path):
 info=plistlib.loads((path/'Contents/Info.plist').read_bytes())
 return info['CFBundleIdentifier'], info['CFBundleShortVersionString']
old=Path('/Applications/MoneyAgent.app')
from test_paths import RELEASE as new
ident,version=identity(old)
assert old.resolve()==old and ident==identity(new)[0]=='com.wenruiwei.tradingagent.deepseek' and version=='0.4.1' and identity(new)[1]=='0.14.0'
src=Path.home()/'Library/Application Support'/ident
assert src.resolve(strict=True)==src and src.stat().st_uid==os.getuid()
def meta(p):
 result={}
 def fail(e):raise RuntimeError('incomplete')
 for d,dirs,files in os.walk(p,followlinks=False,onerror=fail):
  for f in dirs+files:
   x=Path(d)/f;s=x.lstat()
   result[x.relative_to(p)]=(stat.S_IFMT(s.st_mode),stat.S_IMODE(s.st_mode),0 if stat.S_ISDIR(s.st_mode) else s.st_size,0 if not stat.S_ISREG(s.st_mode) else s.st_mtime_ns)
 return result
assert not os.path.lexists(src/'strategy'),"cannot rehearse an active strategy book this way"
def count(p):
 db=p/'strategy/paper.sqlite'
 if not db.exists():return [0]*4
 assert db.resolve(strict=True)==db and db.stat().st_nlink==1
 with contextlib.closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as c:
  c.execute('pragma trusted_schema=OFF')
  assert c.execute('pragma quick_check').fetchone()==('ok',)
  tables={a[0] for a in c.execute("select name from sqlite_master where type='table'")}
  return [c.execute('select count(*) from '+t).fetchone()[0] if t in tables else 0 for t in ['strategies','inbox','journal','fills']]
def offline_init(p):
 # Only a new, empty book may be driven here. The active account directory, logs,
 # chats, model data and credentials are never opened by a running program.
 assert not os.path.lexists(p/'strategy')
 rt=new/'Contents/Resources/runtime'
 (p/'strategy').mkdir(mode=0o700)
 node=rt/'node/bin/node'
 entry=rt/'trading/pinned/public-broker.mjs'
 assert (rt/'trading/pinned/revision').read_text()==json.loads((root/'package.json').read_bytes())['dependencies']['@trading-agent/trading-core'].split('#')[-1]
 assert node.is_file() and entry.is_file()
 # Child sets up descriptor 3 and 4 in isolation and closes its own controls.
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
with tempfile.TemporaryDirectory(dir=qa,prefix='copy-') as d:
 p=Path(d)/'copy'
 original=meta(src)
 n,size=clone_verified(src,p)
 assert original==meta(src)==meta(p),'metadata changed during clone'
 sessions=sum('sessions' in f.parts and stat.S_ISREG(m[0]) for f,m in original.items())
 print('stable private clone with matching session count',flush=True)
 before=count(p)
 with contextlib.redirect_stdout(io.StringIO()):saved=backup(p)
 offline_init(p)
 assert {k:v for k,v in meta(p).items() if k.parts[0]!='strategy'}==original
 assert count(p)==before
 print('packaged book migration, quantities before and after',before,flush=True)
 with contextlib.redirect_stdout(io.StringIO()): kept=restore(p,saved)
 assert meta(p)==original and count(p)==before and kept.is_dir()
 print('PASS restore all file types, sizes, modes, regular file mtimes, table counts')
print('trial copies cleaned')
