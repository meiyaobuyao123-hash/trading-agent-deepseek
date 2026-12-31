"""Short failure-injection and notification delivery check. Only an isolated QA bundle."""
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
def until(fn,limit):
 end=time.monotonic()+limit
 while time.monotonic()<end:
  assert proc.poll() is None,'test app exited'
  if fn():return True
  time.sleep(.25)
 return False
def child(pid):
 v=subprocess.run(['/bin/ps','-p',str(pid),'-o','ppid=,comm='],capture_output=True,text=True).stdout.split()
 return v and int(v[0])==proc.pid and v[-1].endswith('/node')
def ids():
 try:return tuple(map(int,(data/'runtime/observed-pids').read_text().split()))
 except FileNotFoundError:return ()
def observed():
 try:return tuple(map(int,(data/'runtime/observed').read_text().split()))
 except FileNotFoundError:return ()
def count():
 f=data/'runtime/feed-count'
 return int(f.read_text() or '0') if f.is_file() else 0
notify_only = sys.argv[2:]==['--notification']
def health():
 with sqlite3.connect((data/'strategy/paper.sqlite').as_uri()+'?mode=ro',uri=True) as db:
  items={k:json.loads(v) for k,v in db.execute('select id,value from strategies')}
  running=all(items[k]['state']=='运行中' for k in (['watch'] if notify_only else ['grid','watch']))
  alerts=db.execute("SELECT COUNT(*) FROM inbox WHERE id='watch'").fetchone()[0]
  return running,alerts
if __name__=='__main__':
 app_id=__import__('plistlib').loads((app/'Info.plist').read_bytes())['CFBundleIdentifier']
 assert app_id.endswith('.licensetest')
 payload=dict(op='activate',version='0.14.1',code=json.loads((q/'trial.json').read_bytes())['forever'])
 result=subprocess.run([helper,lic],input=json.dumps(payload).encode(),env=env,capture_output=True,timeout=15)
 assert result.returncode==0 and json.loads(result.stdout)['state']=='ACTIVE'
 subprocess.run(['node',q/'seed.mjs',data,'--notification' if notify_only else '--recovery'],check=True)
 # LaunchServices registration is needed for user notification delivery.
 class Application:
  @staticmethod
  def find():
   entries=subprocess.check_output(['/bin/ps','-axo','pid=,comm='],text=True).splitlines()
   return [int(parts[0]) for s in entries if len(parts:=s.split(maxsplit=1))==2 and parts[1]==str(bin)]
  def __init__(self):
   assert not self.find(),'another isolated app at test path'
   subprocess.run(['/usr/bin/open','-n','--env','MA_ISOLATED_TRIAL='+str(data),app.parent],env=env,check=True,timeout=10)
   for _ in range(100):
    found=self.find()
    if found:
     self.pid,=found
     return
    time.sleep(.1)
   raise RuntimeError('isolated launch failed')
  def poll(self):return None if self.pid in self.find() else 0
  def wait(self,timeout):
   until_time=time.monotonic()+timeout
   while self.poll() is None and time.monotonic()<until_time:time.sleep(.25)
   assert self.poll() is not None,'isolated app still active'
 proc=Application() if notify_only else subprocess.Popen([bin],env=env,start_new_session=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 try:
  assert until(lambda:len(ids())==2,48),'initialization'
  initial,broker=ids()
  assert child(initial) and child(broker) and initial!=broker,'ownership'
  hidden=until(lambda:observed()==(1,0,0),6)
  print('hidden, zero badge and zero delivered',hidden,flush=True)
  before=count()
  start=time.monotonic()
  if not notify_only:os.kill(initial,signal.SIGKILL)
  ready=until(lambda:len(ids())==2 and (notify_only or ids()[0]!=initial) and child(ids()[0]),60)
  print('recovered',ready,'seconds',round(time.monotonic()-start,2),'same broker',ids()[1]==broker and bool(child(broker)),flush=True)
  seen=until(lambda:health()[1]>0,44)
  delivered=notify_only and until(lambda:observed()==(1,1,1),22)
  time.sleep(4)
  print('active, events',health(),'badge observation',observed(),'quotes',before,count(),'persisted',(data/'trading/last-alert.seq').is_file(),flush=True)
  assert ready and ids()[1]==broker and child(broker) and health()[0] and seen and count()>before,'recovery'
  if notify_only:assert hidden and delivered and observed()==(1,1,1) and health()[1]==1 and (data/'trading/last-alert.seq').is_file(),'one native delivery'
 finally:
  if proc.poll() is None:
   subprocess.run(['osascript','-l','JavaScript','-e',f"ObjC.import('AppKit'); $.NSRunningApplication.runningApplicationWithProcessIdentifier({proc.pid}).terminate"],capture_output=True,timeout=5)
   proc.wait(timeout=20)
