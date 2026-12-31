"""仅新建的隔离体验库，用合成设备验证核对失败不能删除通行证或提前停用。"""
from http.server import BaseHTTPRequestHandler,HTTPServer
import tempfile,time,subprocess,os,sys,json,threading,random
from pathlib import Path
root=Path(sys.argv[1]).resolve(strict=True)
site=Path(sys.argv[2]).resolve(strict=True)
assert str(root).startswith(str(Path(tempfile.gettempdir()).resolve())+'/') and (root/'.moneyagent-local-v2').is_file()
assert root.name.startswith('net-test-') and not (root/'fault-device').exists()
app=Path(__file__).resolve().parents[1]/'.build/test-lease'
d=root/'fault-device';d.mkdir(mode=0o700)
class Chaos(BaseHTTPRequestHandler):
 def log_message(self,*args): pass
 def do_POST(self):
  assert self.path=='/api/check'
  self.rfile.read(int(self.headers['Content-Length']))
  self.server.observed+=1
  mode=self.server.fault
  if mode=='disconnect':self.close_connection=True;return
  if mode=='slow':time.sleep(3)
  self.send_response(mode if isinstance(mode,int) else 200)
  self.end_headers()
  self.wfile.write(b'\xff\x00')
class Loopback(HTTPServer):
 allow_reuse_address=True
def stage(action):
 subprocess.run(['bash','scripts/experience.sh',action,str(Path(sys.argv[1]).absolute())],cwd=site,check=True,stdout=subprocess.DEVNULL)
def call(op,offset=0):
 body={'op':op}
 if op=='activate':body['code']=json.loads((root/'trial.json').read_bytes())['annual']
 env={'PATH':'/usr/bin:/bin','TZ':'Pacific/Auckland','LANG':'en_US.UTF-8'}
 if offset:env['SIMULATE_WALL_MS']=str(int(time.time()*1000+offset*3600000))
 result=subprocess.run([app,d],env=env,input=json.dumps(dict(body,version="0.14.1")).encode(),capture_output=True,timeout=17)
 assert result.returncode==0,op
 return json.loads(result.stdout)
stage('smoke')
try:
 assert call('activate')['online']
finally:stage('stop')
assert call('check')['state']=='ACTIVE'
with Loopback(('127.0.0.1',41871),Chaos) as server:
 server.observed=0
 thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
 try:
  schedule=['disconnect']*3+[429,502,503,500,'garbage','slow','garbage']
  random.Random(20261230).shuffle(schedule)
  for mode in schedule:
   server.fault=mode
   before=time.monotonic()
   result=call('check')
   if mode=='slow':assert time.monotonic()-before>=3
   assert result['state']=='ACTIVE' and not result['online']
  assert server.observed>=10
  assert call('status',48)['state']=='ACTIVE'
  assert call('status',24*31)['state']=='STALE'
  assert call('status',370*24)['state']=='EXPIRED_WINDDOWN'
  assert call('status')['state']=='EXPIRED_WINDDOWN'
 finally:
  server.shutdown();thread.join()
stage('smoke')
try:
 assert call('check')['state']=='ACTIVE' and call('check')['online']
finally:stage('stop')
print('PASS 3/10 disconnects, 3s delay, malformed, 429, 500, 502, 503, timezone, 48h, 31d, 370d, rollback, online recovery')
