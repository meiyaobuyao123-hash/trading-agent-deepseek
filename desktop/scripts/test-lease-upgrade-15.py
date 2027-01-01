"""Local-only signed activation continuity. No access to any installed app or saved license."""
import json, os, pathlib, subprocess, tempfile, shutil, sys, socket, uuid
from pathlib import Path
if not __debug__:sys.exit(64)
os.umask(0o077)
desktop=Path(__file__).resolve().parents[1]
site=Path(sys.argv[1]).resolve(strict=True)
def run(cmd, **kw):
 return subprocess.run(cmd, check=True, capture_output=True, timeout=40, **kw).stdout
def issue(op,program,folder,other=False,term="annual",days=0):
 cmd={"op":op,"version":program.name}
 if op=="activate":
  cmd["code"]=json.loads((issuer/'trial.json').read_bytes())[term]
 env={"PATH":"/usr/bin:/bin"}
 if days:env["SIMULATE_WALL_MS"]=str(int(__import__("time").time()*1000)+days*86400000)
 if other:env["FIXTURE_UUID"]="00000000-0000-1000-8000-0123456789BC"
 raw=run([program,folder],input=json.dumps(cmd).encode(),env=env)
 return json.loads(raw)
def launch(mode):
 run(['/bin/bash','scripts/experience.sh',mode,issuer],cwd=site)
for port in [41871,41872]:
 with socket.socket() as s:s.bind(('127.0.0.1',port))
with tempfile.TemporaryDirectory(prefix='ma15-test-',dir='/private/tmp') as temp:
 root=Path(temp)
 issuer=root/'issuer'
 old=root/'previous';old.mkdir()
 new=root/'upgrade'
 fresh=root/'clean';fresh.mkdir()
 launch('prepare')
 pub=json.loads((issuer/'testing-public.json').read_bytes())
 assert sorted(pub)==['main','next','update']
 def compile_helper(legacy):
  ver=('0.15.5' if legacy else '0.16.0') if '--v42' in sys.argv else ('0.15.0' if legacy else '0.15.1')
  service='com.wenruiwei.tradingagent.deepseek.license-v2'
  pins=root/'Pins.swift'
  pins.write_text('let publicKeys:[String:String]=['+','.join(json.dumps(k)+':'+json.dumps(v) for k,v in pub.items())+']\nlet testService='+json.dumps(service)+'\n')
  swift=root/'License.swift'
  swift.write_bytes(run(['git','show',f'installed/{ver}:desktop/license/License.swift'],cwd=desktop) if legacy else (desktop/'license/License.swift').read_bytes())
  exe=root/ver
  run(['xcrun','swiftc','-parse-as-library','-D','FIXTURE','-module-cache-path',desktop/'.build/clang',swift,pins,'-o',exe])
  names=run(['/usr/bin/nm','-u',exe])
  assert b'SecItem' not in names and b'IORegistryEntryCreateCFProperty' not in names
  return exe
 a,b=compile_helper(True),compile_helper(False)
 launch('smoke')
 try:
  assert issue('status',a,old)['state']=='UNACTIVATED'
  first=issue('activate',a,old)
  assert first['state']=='ACTIVE' and first['online']
  shutil.copytree(old,new)
  incomplete=root/'interrupted'
  incomplete.mkdir()
  saved=shutil.copyfile(old/'pass.json',incomplete/'pass.json')
  meta=saved.stat()
  for op in ['status','activate']:
   try:issue(op,b,incomplete)
   except subprocess.CalledProcessError as err:
    assert err.returncode==1 and '钥匙串' in json.loads(err.stdout)['error']
   else:raise AssertionError('device record recreated or stale lease accepted')
   assert list(incomplete.iterdir())==[saved] and meta.st_mtime_ns==saved.stat().st_mtime_ns and meta.st_size==saved.stat().st_size
  print('PASS missing synthetic device does not reset or replace existing signed state')
  assert issue('status',b,new,True)['state']=='OTHER_MAC'
  assert issue('status',b,fresh)['state']=='UNACTIVATED'
  for op in ['status','check']:
   updated=issue(op,b,new)
   assert updated['state']=='ACTIVE' and all(first[k]==updated[k] for k in ('activatedAt','deadline','device','features'))
   if op=='check':assert updated['online']
  print('PASS same synthetic identity preserves signed state, new device denied, blank does not inherit')
  perpetual=root/'perpetual'
  perpetual.mkdir()
  assert issue('activate',b,perpetual,term='forever')['state']=='ACTIVE'
 finally:launch('stop')
 for day in (0,31,400):
  assert issue('status',b,perpetual,days=day)['state']=='ACTIVE'
  print('PASS perpetual offline day',day)
 assert issue('status',b,new)['state']=='ACTIVE'
 offline=issue('check',b,new)
 assert offline['state']=='ACTIVE' and not offline['online']
 assert issue('status',a,old)['state']=='ACTIVE'
 restored=root/'restored'
 shutil.copytree(old,restored)
 assert issue('status',a,restored)['state']=='ACTIVE'
 print('PASS signed offline restart, preserved previous identity restored')
