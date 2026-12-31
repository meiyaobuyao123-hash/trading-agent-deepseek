"""Offline 0.13.0 isolated run -> 0.14.0 offline broker -> restore. Never pass production sessions or secrets to the shell."""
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
from test_paths import RELEASE as new
src=Path(sys.argv[2]).resolve(strict=True)
assert src.parent==qa and re.fullmatch('run-[a-z0-9_]{8}',src.name)
old=qa/'installed/MoneyAgent.app'
ident,version=identity(new)
assert identity(old)==(ident+'.licensetest','0.13.0') and version=='0.14.0'
assert src.stat().st_uid==os.getuid()
def meta(p):
 result={}
 def fail(e):raise RuntimeError('incomplete')
 for d,dirs,files in os.walk(p,followlinks=False,onerror=fail):
  for f in dirs+files:
   x=Path(d)/f;s=x.lstat()
   result[x.relative_to(p)]=(stat.S_IFMT(s.st_mode),stat.S_IMODE(s.st_mode),0 if stat.S_ISDIR(s.st_mode) else s.st_size,0 if not stat.S_ISREG(s.st_mode) else s.st_mtime_ns)
 return result
def count(p):
 db=p/'strategy/paper.sqlite'
 if not db.exists():return [0]*4
 assert db.resolve(strict=True)==db and db.stat().st_nlink==1
 with contextlib.closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as c:
  c.execute('pragma trusted_schema=OFF')
  assert c.execute('pragma quick_check').fetchone()==('ok',)
  tables={a[0] for a in c.execute("select name from sqlite_master where type='table'")}
  def number(table):
   return c.execute("SELECT count(*) FROM "+table).fetchone()[0] if table in tables else 0
  alerts=c.execute("SELECT count(*) FROM strategies WHERE json_extract(value,'$.kind')='alert'").fetchone()[0]
  return dict(strategies=number('strategies')-alerts,alerts=alerts,records=number('journal'),fills=number('fills'),
              inbox=number('inbox'),settings=number('paper_settings'),drafts=number('drafts'))
def offline_init(p):
 folder=p/'strategy'
 assert folder.is_dir() and folder.resolve()==folder
 assert not any(x.is_symlink() for x in folder.rglob('*'))
 rt=new/'Contents/Resources/runtime'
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
with tempfile.TemporaryDirectory(prefix='ma-isolated-v14-') as d:
 p=Path(d).resolve()/'copy'
 original=meta(src)
 n,size=clone_verified(src,p)
 assert original==meta(src)==meta(p),'metadata changed during clone'
 sessions=sum('sessions' in f.parts and stat.S_ISREG(m[0]) for f,m in original.items())
 print('stable metadata, private clone, session files',sessions,flush=True)
 before=count(p)
 with contextlib.redirect_stdout(io.StringIO()):saved=backup(p)
 offline_init(p)
 assert {k:v for k,v in meta(p).items() if k.parts[0]!='strategy'}=={k:v for k,v in original.items() if k.parts[0]!='strategy'}
 assert count(p)==before
 assert sqlite3.connect((p/'strategy/paper.sqlite').as_uri()+'?mode=ro',uri=True).execute('PRAGMA user_version').fetchone()[0]==9
 assert original==meta(src)
 print('packaged book migration, quantities before and after',before,flush=True)
 with contextlib.redirect_stdout(io.StringIO()): kept=restore(p,saved)
 assert meta(p)==original and count(p)==before and kept.is_dir()
 print('PASS restore all file types, sizes, modes, regular file mtimes, table counts')
print('trial copies cleaned')
