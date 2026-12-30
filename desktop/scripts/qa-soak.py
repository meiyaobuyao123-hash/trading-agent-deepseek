"""Run only a freshly mounted, QA-compiled app against an isolated service. Never open production data."""
import json,sqlite3,subprocess,time,sys,os,tempfile,re,signal
from pathlib import Path
from decimal import Decimal
if not __debug__:sys.exit(64)
os.umask(0o077)
q=Path(sys.argv[1]).resolve(strict=True)
assert re.fullmatch(r'/private/tmp/ma12\.[a-zA-Z0-9]{6}',str(q)) and (q/'.moneyagent-local-v2').is_file()
app=q/'installed/MoneyAgent.app/Contents'
bin=app/'MacOS/deepseek-harness-desktop'
assert b'MA_ISOLATED_TRIAL' in bin.read_bytes()
helper=app/'Resources/runtime/license-helper'
assert b'00000000-0000-1000-8000-0123456789AB' in helper.read_bytes() and b'SIMULATE_WALL_MS' in helper.read_bytes()
symbols=subprocess.check_output(['/usr/bin/nm','-u',helper])
assert not any(sym in symbols for sym in (b'SecItem',b'IOServiceGetMatchingService',b'IORegistryEntryCreateCFProperty'))
data=Path(tempfile.mkdtemp(dir=q,prefix='run-'))
lic=data/'license';lic.mkdir(mode=0o700)
env={'PATH':'/usr/bin:/bin','MA_ISOLATED_TRIAL':str(data),'LANG':'en_US.UTF-8'}
def activate(second=False):
 e=env.copy()
 if second:e['FIXTURE_UUID']='00000000-0000-1000-8000-0123456789BC'
 d=lic
 if second:d=data/'peer';d.mkdir(mode=0o700)
 r=subprocess.run([helper,d],input=json.dumps(dict(op='activate',code=json.loads((q/'trial.json').read_bytes())['annual'])).encode(),env=e,capture_output=True,timeout=25)
 a=json.loads(r.stdout)
 if second:assert r.returncode and '其他设备' in a.get('error','')
 else:assert r.returncode==0 and a['state']=='ACTIVE'
activate();activate(True)
print('PASS activate, second device denied',data.name,flush=True)
subprocess.run(['node',q/'seed.mjs',data],check=True)
def rss(pid):
 rows=[list(map(int,x.split())) for x in subprocess.check_output(['ps','-axo','pid=,ppid=,rss='],text=True).splitlines() if x.strip()]
 tree={pid}
 for _ in range(8):tree.update(i for i,f,r in rows if f in tree)
 return sum(r for i,f,r in rows if i in tree),len(tree)
def sample():
 db=sqlite3.connect((data/'strategy/paper.sqlite').as_uri()+'?mode=ro',uri=True)
 try:
  db.execute('begin')
  rows=dict((k,json.loads(v)) for k,v in db.execute('select id,value from strategies'))
  p=rows['grid']['paper']
  fills=[json.loads(x[0]) for x in db.execute("select detail from fills where strategy='grid'")]
  orders=db.execute("select count(*) from orders where strategy='grid'").fetchone()[0]
  assert orders==len(fills) and db.execute('select count(*) from orders o left join fills f on o.id=f.id where f.id is null').fetchone()[0]==0
  assert sum(Decimal(f['qty'])*(1 if f['side']=='买入' else -1) for f in fills)==Decimal(p['qty'])
  assert sum(Decimal(f['fee']) for f in fills)==Decimal(p['fees'])
  assert rows['grid']['state']=='运行中' and (not Decimal(p['qty']) or Decimal(p['stop'])>0)
  alerts=db.execute("select count(*) from inbox where id='watch' and msg like '%条件已满足%'").fetchone()[0]
  if alerts or time.monotonic()-start>100:
   assert rows['watch'].get('lastTrigger') and rows['watch']['state']=='运行中'
   status=json.loads(db.execute("select value from alerts where id='watch'").fetchone()[0])
   assert not status.get('lost') and abs(time.time()*1000-status['last'])<15000
 finally:db.close()
 feed=data/'runtime/feed-count'
 return [len(fills),alerts,int(feed.read_text() or 0) if feed.exists() else 0]
start=time.monotonic()
p=subprocess.Popen([bin],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
print('start',int(time.time()),p.pid,flush=True)
duration=7200
base=None
prev=0
try:
 time.sleep(14)
 second=subprocess.run([bin],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=25)
 assert second.returncode==0 and p.poll()==None
 print('PASS single instance',flush=True)
 while True:
  dt=int(time.monotonic()-start)
  assert p.poll()==None,'unexpected exit'
  mem,count=rss(p.pid)
  n,a,c=sample()
  if dt>=1800 and base is None:base=mem
  print(json.dumps(dict(elapsed=dt,rssKiB=mem,processes=count,fills=n,alerts=a,feed=c,delta=0,growth=round(mem/base-1,5) if base else None)),flush=True)
  if dt>100:
   assert n and a and c>prev and count>=5,'missing fills, alert or heartbeat'
  if base:assert mem<=base*1.20,'memory growth'
  if dt>=duration:break
  prev=c
  time.sleep(min(60,duration-dt) if duration-dt>25 else 26)
 print('PASS 7200s',flush=True)
finally:
 if p.poll()==None:
  subprocess.run(['osascript','-l','JavaScript','-e',f"ObjC.import('AppKit'); $.NSRunningApplication.runningApplicationWithProcessIdentifier({p.pid}).terminate"],capture_output=True)
  p.wait(timeout=30)
