"""Build, check, sign locally with consent, upload to a previously authorized MoneyAgent host, and publish."""
import argparse, subprocess as sp, json, hashlib, tempfile, os, stat, urllib.request, plistlib, re, sys
from pathlib import Path
if not __debug__:sys.exit(64)
os.umask(0o077)
root=Path(__file__).resolve().parents[1]
os.chdir(root)
ap=argparse.ArgumentParser()
mode=ap.add_mutually_exclusive_group(required=True)
mode.add_argument('--socket',type=Path)
mode.add_argument('--sign-only',action='store_true',help='Scan and approve on the Mac before logging in to the remote server')
ap.add_argument('--verified-dmg',help='Only reuse the exact accepted release by SHA-256')
ap.add_argument('--archived-version',choices=['0.16.0','0.16.1','0.17.0','0.17.1'],help='Verify the retained personal bundle again even after the next build')
args=ap.parse_args()
v=args.archived_version or json.loads(Path('src-tauri/tauri.conf.json').read_bytes())['version']
if args.archived_version:assert args.verified_dmg and re.fullmatch('[0-9a-f]{64}',args.verified_dmg)
assert re.fullmatch(r'0\.(16\.[01]|17\.[01])',v)
dmg=root/f'dist/personal/MoneyAgent_{v}_aarch64.dmg'
if not args.verified_dmg:
 assert not dmg.exists()
 sp.run([sys.executable,'-B','scripts/build.py','--cached','--personal'],check=True,timeout=550)
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1<<20),b''):h.update(b)
 return h.hexdigest()
assert not dmg.is_symlink()
digest=sha(dmg)
if args.verified_dmg:assert digest==args.verified_dmg
app=root/Path('target/aarch64-apple-darwin/release/bundle/macos/MoneyAgent.app')
scan=[]
if args.archived_version:
 app=root/'.build/archived-release'/digest/'MoneyAgent.app'
 assert app.resolve()==app and app.stat().st_uid==os.getuid()
 scan=['--archived',v,digest]
sp.run([sys.executable,'-B','scripts/check-trade-package.py',*scan],check=True,timeout=200)
from deployment import verify_program
mounted=plistlib.loads(sp.check_output(['hdiutil','attach','-readonly','-noautoopen','-nobrowse','-plist',dmg]))
points=[Path(m['mount-point']) for m in mounted['system-entities'] if 'mount-point' in m]
try:
 assert len(points)==1 and sha(dmg)==digest
 verify_program(app,points[0]/app.name)
 sp.run(['codesign','--verify',points[0]/app.name],check=True)
finally:
 for p in points:sp.run(['hdiutil','detach',p],check=True)
with tempfile.TemporaryDirectory() as td:
 meta=root/'.build/pinned-helpers'/('approved-'+digest+'.json')
 if not meta.exists():
  with tempfile.NamedTemporaryFile(dir=meta.parent) as f:
   print('Waiting for approval of',v,flush=True)
   sp.run(['.build/pinned-helpers/ma-release-v3','sign',v,dmg],stdout=f,check=True,timeout=510)
   f.flush();os.fsync(f.fileno())
   approved=json.loads(Path(f.name).read_bytes())
   assert approved['version']==v and approved['sha']==digest and approved['size']==dmg.stat().st_size
   os.link(f.name,meta)
 assert not meta.is_symlink() and meta.stat().st_uid==os.getuid() and not meta.stat().st_mode&0o077
 m=json.loads(meta.read_bytes())
 assert m['version']==v and m['sha']==digest and m['size']==dmg.stat().st_size
 if args.sign_only:
  print('Approved locally',v);sys.exit(0)
 link=args.socket
 assert link.is_socket() and link.stat().st_uid==os.getuid() and link.parent.stat().st_mode&0o077==0
 ssh=['/usr/bin/ssh','-F','/dev/null','-o','BatchMode=yes','-o','ForwardAgent=no','-o','StrictHostKeyChecking=yes','-o','ProxyCommand=/usr/bin/false','-S',str(link),'-T','ubuntu@43.156.207.26']
 def cmd(c,stream=None):
  sp.run([*ssh,'set -eu; cd /srv/moneyagent-production; '+c],stdin=stream or sp.DEVNULL,check=True,timeout=550)
 cmd('test -s current/ops/apex/publish.mjs && test -s current/ops/apex/update.pub')
 for path,suffix in [(meta,'.json'),(dmg,'.dmg')]:
  remote='releases/.incoming-'+v+suffix
  # Receive to a separate root-only file and never overwrite a published image.
  with path.open('rb') as src:
   cmd("sudo -n sh -ec 'umask 077; t=$(mktemp releases/.upload.XXXXXXXX); cat > \"$t\"; test \"$(sha256sum < \"$t\"|cut -d \" \" -f1)\" = "+sha(path)+"; mv -T \"$t\" "+remote+"'",src)
 cmd("sudo -n ./node/bin/node current/ops/apex/publish.mjs "+v)
with urllib.request.urlopen('https://aitrading1000.com/api/public-release',timeout=15) as res:
 result=json.load(res)
 assert result['version']==v and result['hash']==digest
with urllib.request.urlopen(urllib.request.Request('https://aitrading1000.com/api/download',headers={'Range':'bytes=0-4095'}),timeout=20) as res,dmg.open('rb') as f:
 assert res.status==206 and res.read(4096)==f.read(4096)
print('Verified',v,digest)
