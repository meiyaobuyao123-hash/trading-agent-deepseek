"""Mac-only resume entry point. No saved password, agent or SSH key."""
from pathlib import Path
import argparse,hashlib,subprocess as sp,sys,tempfile,time,os,json,urllib.request as http,urllib.error as he
if not __debug__:sys.exit(64)
os.umask(0o077)
root=Path(__file__).resolve().parents[1]
os.chdir(root)
host='ubuntu@43.156.207.26'
files={
 '0.16.0':'ce85ba480a65b442be978904b404129ca7ea19ca316c11bcf1cf4fd78e885cce',
 '0.16.1':'64f6ee3da4143378c019b0b04392ff6071b229e4b0044b85e16c32b4360e03ff',
 '0.17.0':'bf7a41dff2e272fc83032c132dba990e9387cadffc9c6f23d34b7cf3231cac54',
 '0.17.1':'a5daebcd53e21c2679f36790ee7c6b20113fb1bf4d730a56c5581bb10fb869f6',
}
def current():
 try:
  with http.urlopen('https://aitrading1000.com/api/public-release',timeout=12) as r:
   info=json.load(r)
   v=info['version']
   if v not in files or info['hash']!=files[v]:raise ValueError('公开版本未知，请人工核对。')
   return list(files).index(v)
 except he.HTTPError as e:
  if e.code==404:return -1
  raise
def invoke(v,sock=None):
 action=['--sign-only'] if sock is None else ['--socket',str(sock)]
 print('正在核对安装包',v,'指纹',files[v][:12],flush=True)
 cmd=[sys.executable,'-B','-u','scripts/publish-v42.py','--archived-version',v,'--verified-dmg',files[v],*action]
 sp.run(cmd,check=True)
def run():
 ap=argparse.ArgumentParser()
 ap.add_argument('--through',choices=list(files),default='0.17.1')
 ap.add_argument('--include-earlier',action='store_true',help='仅在需要补发早期版本且线上没有较新版本时使用')
 ap.add_argument('--check',action='store_true',help='仅核对本机归档，不登录，不签名，不发布')
 ap.add_argument('--signed-only',action='store_true',help='只推送已确认签名的版本')
 args=ap.parse_args()
 if args.check:
  for v,sha in files.items():
   dst=root/f'dist/personal/MoneyAgent_{v}_aarch64.dmg'
   h=hashlib.sha256()
   with dst.open('rb') as src:
    for b in iter(lambda:src.read(1<<20),b''):h.update(b)
   assert h.hexdigest()==sha
   assert (root/'.build/archived-release'/sha/'MoneyAgent.app').is_dir()
   print('本机归档',v,'摘要一致')
  return
 last=current()
 scope=list(files)[max(last+1,0 if args.include_earlier else 2):list(files).index(args.through)+1]
 if not scope:
  print('官网已有同版或新版，不重复发布。');return
 if args.signed_only:
  for v in scope:
   if not (root/'.build/pinned-helpers'/('approved-'+files[v]+'.json')).is_file():
    raise ValueError('有未确认的安装包，不登录服务器。')
 else:
  for v in scope:invoke(v)
 with tempfile.TemporaryDirectory(prefix='moneyagent-release.',dir='/private/tmp') as t:
  t=Path(t)
  sock=t/'link'
  ask=t/'confirm'
  ask.write_text("""#!/bin/sh
exec /usr/bin/osascript -e 'text returned of (display dialog "请输入 MoneyAgent 新加坡服务器的 ubuntu 登录密码。仅交给本次 SSH 登录，关闭连接后不保存。" with title "MoneyAgent 官网发布 · 43.156.207.26" default answer "" with hidden answer buttons {"取消", "登录"} default button "登录" cancel button "取消")'
""")
  ask.chmod(0o700)
  env={**os.environ,'SSH_ASKPASS':str(ask),'SSH_ASKPASS_REQUIRE':'force','DISPLAY':':0'}
  base=['/usr/bin/ssh','-F','/dev/null','-S',str(sock)]
  opts=['ControlPersist=no','StrictHostKeyChecking=yes','UpdateHostKeys=no','PasswordAuthentication=yes','KbdInteractiveAuthentication=no','PreferredAuthentications=password','PubkeyAuthentication=no','IdentityAgent=none','UseKeychain=no','NumberOfPasswordPrompts=1','ForwardAgent=no','ForwardX11=no','ClearAllForwardings=yes','ConnectionAttempts=1','ConnectTimeout=15','ServerAliveInterval=15','ServerAliveCountMax=4']
  proc=sp.Popen([*base,'-T','-M','-N',*['-o'+x for x in opts],host],env=env,stdin=sp.DEVNULL,stdout=sp.DEVNULL)
  try:
   end=time.monotonic()+600
   while time.monotonic()<end and proc.poll() is None and not sock.is_socket():time.sleep(.4)
   if not sock.is_socket() or proc.poll() is not None:raise RuntimeError('服务器登录未完成')
   for v in scope:
    if current()<list(files).index(v):invoke(v,sock)
  finally:
   if sock.is_socket():sp.run([*base,'-oBatchMode=yes','-oProxyCommand=/usr/bin/false','-O','exit',host],timeout=10)
   if proc.poll() is None:
    proc.terminate()
    proc.wait(timeout=10)
if __name__=='__main__':
 try:run()
 except Exception as e:
  print('操作未完成。请保留已核对的安装包。错误类型',type(e).__name__,file=sys.stderr)
  sys.exit(1)
