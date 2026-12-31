"""仅限模拟密钥与本地合成设备。禁止输出授权码和票据。"""
import json,sys,subprocess,os,tempfile
from pathlib import Path
d=Path(__file__).resolve().parents[1]
base=Path(sys.argv[1])
assert (base/'.moneyagent-local-v2').is_file()
codes=json.loads((base/'trial.json').read_bytes())
with tempfile.TemporaryDirectory(dir=base) as folder:
 def send(op,second=False,which='annual',invalid=False,skew=False):
  x={'op':op}
  if op=='activate':x['code']=codes[which]
  env={'PATH':'/usr/bin:/bin'}
  if skew:
   import time
   env['SIMULATE_WALL_MS']=str(int(time.time()*1000)+370*86400000)
  if second:env['FIXTURE_UUID']='00000000-0000-1000-8000-0123456789BC'
  r=subprocess.run([d/'.build/test-lease',folder],env=env,input=json.dumps(dict(x,version="0.14.1")).encode(),stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=15)
  assert (r.returncode!=0)==invalid,op
  return json.loads(r.stdout)
 assert send('status')['state']=='UNACTIVATED'
 assert send('activate')['state']=='ACTIVE'
 assert send('check')['online'] is True
 assert send('status',True)['state']=='OTHER_MAC'
 assert '其他设备' in send('activate',True,invalid=True)['error']
 path=Path(folder)/'pass.json'
 path.write_bytes(b'broken')
 assert send('status')['state']=='ACTIVE'
 assert send('updates')['versions']==[]
 assert send('status',skew=True)['state']=='EXPIRED_WINDDOWN'
 # A subsequent offline read must not silently reopen an expired license after rollback.
 assert send('status')['state']=='EXPIRED_WINDDOWN'
 fixed=send('check',skew=True)
 assert fixed['online'] and fixed['state']=='ACTIVE'
 before=path.read_bytes()
 assert send('updates',skew=True)['versions']==[]
 assert path.read_bytes()==before
 assert send('status')['state']=='ACTIVE'
 assert send('check')['state']=='ACTIVE'
 path.write_bytes(b'broken')
 next(Path(folder).glob('*-pass')).write_bytes(b'broken')
 assert send('status').get('recoverable') is True
 assert send('check')['state']=='ACTIVE'
 assert send('activate',which='forever')['deadline'] is None
 assert send('check')['online'] is True
 assert path.stat().st_mode&511==384
 print('PASS initial, activation, recheck, device copy, second device, repair, update query, permanent, permissions')
