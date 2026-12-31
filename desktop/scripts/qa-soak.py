"""Run only a freshly mounted, QA-compiled app against an isolated service. Never open production data."""
import json,sqlite3,subprocess,time,sys,os,tempfile,re,signal
from pathlib import Path
from decimal import Decimal
if not __debug__:sys.exit(64)
os.umask(0o077)
def living_processes():
 # Z records are terminated children waiting to be reaped, not running
 # services. Exclude them both from the minimum count and from signalling.
 table=subprocess.check_output(['/bin/ps','-axo','pid=,ppid=,rss=,stat='],text=True)
 for row in table.splitlines():
  if not row.strip():continue
  pid,parent,rss,status=row.split()
  if status.startswith('Z'):continue
  yield int(pid),int(parent),int(rss)
def sleep_isolated_app(proc, seconds):
 # Rust deliberately creates separate process groups. Pause individual members
 # of this test's new session, never a group inherited from the developer shell.
 leader=proc.pid
 def owned(pid):
  return (leader>1 and proc.poll() is None and os.getsid(0)!=leader
          and os.getsid(leader)==leader and os.getsid(pid)==leader)
 if not owned(leader):raise RuntimeError('fixture session not owned')
 def snapshot():
  tree=[(pid,parent) for pid,parent,_ in living_processes()]
  family=[leader]
  for _ in range(8):
   for child,parent in tree:
    if parent in family and child not in family:family.append(child)
  return family
 # Short-lived status helpers may finish between ps and getsid. Do not
 # signal a process from a stale list. Require a stable tree before pausing.
 paused=[]
 try:
  if not owned(leader):raise RuntimeError('fixture process changed')
  paused.append(leader)
  os.kill(leader,signal.SIGSTOP)
  until=time.monotonic()+4
  while time.monotonic()<until:
   family=snapshot()
   time.sleep(.30)
   if family!=snapshot():continue
   try:
    if len(family)>=5 and all(owned(pid) for pid in family):break
   except ProcessLookupError:
    continue
  else:raise RuntimeError('fixture tree not stable or not owned')
  for pid in family[1:]:
   if not owned(pid):raise RuntimeError('fixture process changed')
   paused.append(pid)
   os.kill(pid,signal.SIGSTOP)
  if set(snapshot())!=set(paused):raise RuntimeError('incomplete fixture pause')
  print('sleep simulation, isolated processes',len(paused),seconds,flush=True)
  time.sleep(seconds)
 finally:
  for pid in reversed(paused):
   try:
    if os.getsid(pid)==leader:os.kill(pid,signal.SIGCONT)
   except ProcessLookupError:pass
 if proc.poll() is not None:raise RuntimeError('unexpected exit after wake')

long_mode=sys.argv[2:]==['--eight-hours']
if sys.argv[2:] and not long_mode:sys.exit(64)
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
 r=subprocess.run([helper,d],input=json.dumps(dict(op='activate',version='0.14.1',code=json.loads((q/'trial.json').read_bytes())['annual'])).encode(),env=e,capture_output=True,timeout=25)
 a=json.loads(r.stdout)
 if second:assert r.returncode and '其他设备' in a.get('error','')
 else:assert r.returncode==0 and a['state']=='ACTIVE'
activate();activate(True)
print('PASS activate, second device denied',data.name,flush=True)
subprocess.run(['node',q/'seed.mjs',data],check=True)
def rss(pid):
 rows=list(living_processes())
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
p=subprocess.Popen([bin],env=env,start_new_session=long_mode,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
print('start',int(time.time()),p.pid,flush=True)
duration=28800 if long_mode else 7200
wake_plan=[180,14400] if long_mode else []
check_wake=False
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
  if check_wake:
   print('PASS wake and reconciliation',dt,flush=True)
   check_wake=False
  if dt>=duration:break
  prev=c
  if wake_plan and dt>=wake_plan[0]:
   wake_plan.pop(0)
   sleep_isolated_app(p,40)
   check_wake=True
   time.sleep(20)
  else:
   time.sleep(min(60,duration-dt) if duration-dt>25 else 26)
 assert not wake_plan and not check_wake
 print(f'PASS {duration}s',flush=True)
finally:
 if p.poll()==None:
  subprocess.run(['osascript','-l','JavaScript','-e',f"ObjC.import('AppKit'); $.NSRunningApplication.runningApplicationWithProcessIdentifier({p.pid}).terminate"],capture_output=True)
  p.wait(timeout=30)
